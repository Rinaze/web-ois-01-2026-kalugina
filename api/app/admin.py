import logging
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from sqladmin import Admin, ModelView, action
from sqladmin.audit import DBAuditBackend
from sqladmin.authentication import AuthenticationBackend, get_current_user_id
from sqladmin.flash import Flash
from sqlalchemy import func, select
from starlette.requests import Request
from starlette.responses import RedirectResponse
from wtforms import SelectField

from app.db import SessionLocal, engine
from app.domain_events import EventRescheduled, SeatsChanged
from app.errors import Conflict, DomainError
from app.models import AuditLog, AuthSession, Club, Event, OutboxMessage, Registration, Room, User
from app.security import SESSION_TTL, new_session_token, token_digest, verify_password
from app.services.events import EventService
from app.settings import settings
from app.uow import UnitOfWork

SECRET_KEY = settings.secret_key

TOMSK = timezone(timedelta(hours=7))
STATUSES = [
    ("pending", "на модерации"),
    ("published", "опубликовано"),
    ("rejected", "отклонено"),
    ("cancelled", "отменено"),
]
ROLES = [("student", "студент"), ("organizer", "организатор"), ("admin", "администратор")]

audit_log = logging.getLogger("sqladmin.audit")
audit_log.setLevel(logging.INFO)


class DatabaseAuditBackend(DBAuditBackend):
    """Пишет журнал действий sqladmin в таблицу audit_log."""

    def build_row(self, entry, actor, request):
        return AuditLog(
            action=entry.action,
            section=entry.identity,
            object_id=entry.pk,
            changes=entry.changes,
            user_id=actor,
            created_at=entry.timestamp,
        )


class AdminAuth(AuthenticationBackend):
    async def login(self, request: Request) -> bool:
        form = await request.form()
        email = str(form.get("username", "")).strip().lower()
        password = str(form.get("password", ""))
        with SessionLocal() as session:
            user = session.scalars(select(User).where(func.lower(User.email) == email)).first()
            if not verify_password(user.password_hash if user else None, password):
                return False
            if not user.is_active or user.role != "admin":
                return False
            token = new_session_token()
            session.add(
                AuthSession(
                    token_hash=token_digest(token),
                    user=user,
                    expires_at=datetime.now(timezone.utc) + SESSION_TTL,
                )
            )
            session.commit()
            request.session.update({"token": token, "user_id": user.id})
        return True

    async def logout(self, request: Request) -> bool:
        token = request.session.get("token", "")
        with SessionLocal() as session:
            auth = session.scalars(
                select(AuthSession).where(AuthSession.token_hash == token_digest(token))
            ).first()
            if auth is not None:
                session.delete(auth)
                session.commit()
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        token = request.session.get("token")
        if not token:
            return False
        with SessionLocal() as session:
            auth = session.scalars(
                select(AuthSession).where(
                    AuthSession.token_hash == token_digest(token),
                    AuthSession.expires_at > datetime.now(timezone.utc),
                    )
            ).first()
            return auth is not None and auth.user.is_active and auth.user.role == "admin"


class EventAdmin(ModelView, model=Event):
    name = "Мероприятие"
    name_plural = "Мероприятия"
    icon = "fa-solid fa-calendar"
    column_list = [Event.id, Event.title, Event.club, Event.room, Event.starts_at, Event.status]
    column_searchable_list = [Event.title]
    column_sortable_list = [Event.id, Event.starts_at, Event.status]
    column_default_sort = [(Event.starts_at, False)]
    form_excluded_columns = [Event.created_at]
    form_overrides = {"status": SelectField}
    form_args = {
        "status": {"choices": STATUSES},
        "starts_at": {"display_timezone": TOMSK},
        "ends_at": {"display_timezone": TOMSK},
    }
    column_formatters = {
        Event.starts_at: lambda event, _: event.starts_at.astimezone(TOMSK).strftime("%d.%m.%Y %H:%M"),
    }
    column_labels = {
        Event.title: "Название",
        Event.club: "Клуб",
        Event.room: "Аудитория",
        Event.starts_at: "Начало",
        Event.ends_at: "Окончание",
        Event.status: "Статус",
        Event.reject_reason: "Причина отклонения",
    }

    def _audit(self, session, request, action_name: str, event: Event) -> None:
        session.add(
            AuditLog(
                action=action_name,
                section="event",
                object_id=str(event.id),
                changes={"status": event.status},
                user_id=get_current_user_id(request),
            )
        )

    async def on_model_change(self, data: dict, model: Event, is_created: bool, request: Request) -> None:
        fields = {
            "club_id": int(data["club"]),
            "room_id": int(data["room"]),
            "starts_at": data["starts_at"],
            "ends_at": data["ends_at"],
            "capacity": data["capacity"],
        }
        with SessionLocal() as session:
            EventService(UnitOfWork(session)).check_rules(fields, event_id=None if is_created else model.id)
        becomes_published = data.get("status") == "published" and (
            is_created or getattr(model, "status", None) != "published"
        )
        if becomes_published:
            starts_at = fields["starts_at"]
            if starts_at.tzinfo is None:
                starts_at = starts_at.replace(tzinfo=timezone.utc)
            if starts_at <= datetime.now(timezone.utc):
                raise Conflict("Нельзя опубликовать мероприятие, которое уже началось (BR-11)")
        if not is_created:
            request.state.event_before = (model.starts_at, model.ends_at, model.capacity)

    async def after_model_change(
        self, data: dict, model: Event, is_created: bool, request: Request
    ) -> None:
        """Форма админки идёт мимо EventService.update, поэтому доменные события
        записываем здесь — после коммита, в отдельной транзакции. Письма участникам
        формирует обычный обработчик EventRescheduled, логика не дублируется."""
        before = getattr(request.state, "event_before", None)
        if is_created or before is None:
            return
        old_start, old_end, old_capacity = before
        with SessionLocal() as session:
            uow = UnitOfWork(session)
            if (model.starts_at, model.ends_at) != (old_start, old_end):
                uow.record(EventRescheduled(model.id, model.starts_at, model.ends_at))
            if model.capacity != old_capacity:
                uow.record(SeatsChanged(model.id))
            if uow.recorded:
                uow.commit()

    async def _set_status(self, request: Request, new_status: str) -> RedirectResponse:
        pks = [pk for pk in request.query_params.get("pks", "").split(",") if pk]
        done = 0
        for pk in pks:
            with SessionLocal() as session:
                try:
                    event = EventService(UnitOfWork(session)).moderate(int(pk), new_status)
                except DomainError as exc:
                    Flash.error(request, f"Мероприятие {pk}: {exc.detail}")
                    continue
                self._audit(session, request, "publish" if new_status == "published" else "reject", event)
                session.commit()
                done += 1
        if done:
            Flash.success(request, f"Обновлено мероприятий: {done}")
        return RedirectResponse(request.url_for("admin:list", identity=self.identity), status_code=302)

    @action(name="publish", label="Опубликовать", confirmation_message="Опубликовать выбранные мероприятия?")
    async def publish(self, request: Request) -> RedirectResponse:
        return await self._set_status(request, "published")

    @action(name="reject", label="Отклонить", confirmation_message="Отклонить выбранные мероприятия?")
    async def reject(self, request: Request) -> RedirectResponse:
        return await self._set_status(request, "rejected")


class ClubAdmin(ModelView, model=Club):
    name = "Клуб"
    name_plural = "Клубы"
    icon = "fa-solid fa-users"
    column_list = [Club.id, Club.name, Club.slug, Club.organizers]
    column_searchable_list = [Club.name]


class RoomAdmin(ModelView, model=Room):
    name = "Аудитория"
    name_plural = "Аудитории"
    icon = "fa-solid fa-door-open"
    column_list = [Room.id, Room.name, Room.building, Room.capacity]


class UserAdmin(ModelView, model=User):
    name = "Пользователь"
    name_plural = "Пользователи"
    icon = "fa-solid fa-user"
    can_create = False
    can_delete = False
    column_list = [User.id, User.email, User.full_name, User.role, User.is_active]
    column_searchable_list = [User.email, User.full_name]
    column_details_exclude_list = [User.password_hash]
    form_columns = [User.full_name, User.role, User.is_active, User.clubs]
    form_overrides = {"role": SelectField}
    form_args = {"role": {"choices": ROLES}}


class RegistrationAdmin(ModelView, model=Registration):
    name = "Запись"
    name_plural = "Записи"
    icon = "fa-solid fa-ticket"
    can_create = False
    can_edit = False
    column_list = [Registration.id, Registration.event, Registration.user, Registration.status, Registration.created_at]


class OutboxAdmin(ModelView, model=OutboxMessage):
    name = "Исходящее"
    name_plural = "Исходящие"
    icon = "fa-solid fa-envelope"
    can_create = False
    can_edit = False
    column_list = [OutboxMessage.id, OutboxMessage.recipient, OutboxMessage.subject,
                   OutboxMessage.attempts, OutboxMessage.sent_at, OutboxMessage.last_error]
    column_default_sort = [(OutboxMessage.id, True)]


class AuditLogAdmin(ModelView, model=AuditLog):
    name = "Запись журнала"
    name_plural = "Журнал"
    icon = "fa-solid fa-scroll"
    can_create = False
    can_edit = False
    can_delete = False
    column_list = [AuditLog.id, AuditLog.created_at, AuditLog.user, AuditLog.action, AuditLog.section, AuditLog.object_id]
    column_sortable_list = [AuditLog.id, AuditLog.created_at, AuditLog.action, AuditLog.section]
    column_default_sort = [(AuditLog.created_at, True)]
    column_labels = {
        AuditLog.created_at: "Время",
        AuditLog.user: "Администратор",
        AuditLog.action: "Действие",
        AuditLog.section: "Раздел",
        AuditLog.object_id: "ID объекта",
        AuditLog.changes: "Изменения",
    }


def setup_admin(app: FastAPI) -> Admin:
    admin = Admin(
        app,
        engine,
        title="WEB-ОИС: администрирование",
        authentication_backend=AdminAuth(secret_key=SECRET_KEY),
        audit_backend=DatabaseAuditBackend(SessionLocal),
    )
    for view in (EventAdmin, ClubAdmin, RoomAdmin, UserAdmin, RegistrationAdmin, OutboxAdmin, AuditLogAdmin):
        admin.add_view(view)
    return admin
