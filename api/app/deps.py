from typing import Annotated

from fastapi import Depends

from app.db import SessionDep
from app.services.events import EventService
from app.services.registrations import RegistrationService
from app.services.users import UserService
from app.uow import UnitOfWork


def get_uow(session: SessionDep) -> UnitOfWork:
    return UnitOfWork(session)


UowDep = Annotated[UnitOfWork, Depends(get_uow)]


def get_event_service(uow: UowDep) -> EventService:
    return EventService(uow)


def get_registration_service(uow: UowDep) -> RegistrationService:
    return RegistrationService(uow)


def get_user_service(uow: UowDep) -> UserService:
    return UserService(uow)


EventServiceDep = Annotated[EventService, Depends(get_event_service)]
RegistrationServiceDep = Annotated[RegistrationService, Depends(get_registration_service)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
