import math
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, status, HTTPException, Response, Request
from sqlalchemy import select, func, delete
from sqlalchemy.exc import IntegrityError

from app.auth import CurrentUser
from app.schemas import ErrorResponse, UserRead, RegisterRequest, LoginRequest, PasswordChange
from app.db import SessionDep, violated_constraint
from app.models import User, AuthSession, LoginAttempt
from app.security import (
    hash_password,
    verify_password,
    new_session_token,
    token_digest,
    SESSION_TTL, SESSION_COOKIE, COOKIE_SECURE
)

router = APIRouter(prefix="/api/auth", tags=["Вход"])
logger = logging.getLogger("app.auth")

UNAUTHORIZED = {401: {"model": ErrorResponse, "description": "Не выполнен вход"}}

@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse, "description": "Email уже зарегистрирован"}},
    summary="Регистрация студента",
)
def register(payload: RegisterRequest, session: SessionDep):
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if violated_constraint(exc) == "users_email_key":
            raise HTTPException(status.HTTP_409_CONFLICT, "Этот email уже зарегистрирован") from exc
        raise
    return user

MAX_FAILED_ATTEMPTS = 5
ATTEMPT_WINDOW = timedelta(minutes=15)


def _too_many_attempts(session, email: str) -> int | None:
    """Сколько минут осталось ждать, если неудачных попыток уже MAX_FAILED_ATTEMPTS."""
    since = datetime.now(timezone.utc) - ATTEMPT_WINDOW
    fails = session.scalars(
        select(LoginAttempt)
        .where(LoginAttempt.email == email, LoginAttempt.attempted_at > since)
        .order_by(LoginAttempt.attempted_at.desc())
    ).all()
    if len(fails) < MAX_FAILED_ATTEMPTS:
        return None
    retry_at = fails[MAX_FAILED_ATTEMPTS - 1].attempted_at + ATTEMPT_WINDOW
    return max(1, math.ceil((retry_at - datetime.now(timezone.utc)).total_seconds() / 60))


def _record_failed_attempt(session, email: str) -> None:
    session.add(LoginAttempt(email=email))
    session.commit()


@router.post(
    "/login",
    response_model=UserRead,
    responses={
        401: {"model": ErrorResponse, "description": "Неверный логин или пароль"},
        429: {"model": ErrorResponse, "description": "Слишком много попыток входа"},
    },
    summary="Вход",
)
def login(payload: LoginRequest, response: Response, session: SessionDep):
    email = payload.email.strip().lower()

    wait = _too_many_attempts(session, email)
    if wait is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Слишком много попыток, попробуйте через {wait} минут",
        )

    user = session.scalars(
        select(User).where(func.lower(User.email) == email)
    ).first()
    if not verify_password(user.password_hash if user else None, payload.password):
        _record_failed_attempt(session, email)
        logger.warning("Неудачный вход: %s", email,
                       extra={"action": "login_failed", "email": email})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный email или пароль")
    if not user.is_active:
        _record_failed_attempt(session, email)
        logger.warning("Неудачный вход: %s", email,
                       extra={"action": "login_failed", "email": email})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный email или пароль")

    token = new_session_token()
    session.add(
        AuthSession(
            token_hash=token_digest(token),
            user=user,
            expires_at=datetime.now(timezone.utc) + SESSION_TTL,
        )
    )
    session.commit()

    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax"
    )

    return user

@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=UNAUTHORIZED,
    summary="Выход"
)
def logout(request: Request, response: Response, user: CurrentUser, session: SessionDep):
    token = request.cookies.get(SESSION_COOKIE, "")
    session.execute(delete(AuthSession).where(AuthSession.token_hash == token_digest(token)))
    session.commit()
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=COOKIE_SECURE, samesite="lax")

@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **UNAUTHORIZED,
        400: {"model": ErrorResponse, "description": "Старый пароль неверен"},
    },
    summary="Смена пароля",
)
def change_password(payload: PasswordChange, request: Request, user: CurrentUser, session: SessionDep):
    if not verify_password(user.password_hash, payload.old_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Старый пароль неверен")

    user.password_hash = hash_password(payload.new_password)

    current_token = request.cookies.get(SESSION_COOKIE, "")
    session.execute(
        delete(AuthSession).where(
            AuthSession.user_id == user.id,
            AuthSession.token_hash != token_digest(current_token),
        )
    )
    session.commit()


@router.get("/me", response_model=UserRead, responses=UNAUTHORIZED, summary="Кто я")
def me(user: CurrentUser):
    return user
