import logging

from app.models import User
from app.schemas import RegisterRequest
from app.security import hash_password
from app.uow import UnitOfWork

logger = logging.getLogger("app.auth")


class UserService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    def register(self, payload: RegisterRequest) -> User:
        user = User(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
        )
        self.uow.users.add(user)
        self.uow.commit()
        logger.info("Регистрация: %s", user.email,
                    extra={"action": "register_user", "user_id": user.id})
        return user
