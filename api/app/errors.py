
class DomainError(Exception):
    def __init__(self, detail: str | list) -> None:
        super().__init__(detail)
        self.detail = detail

class NotFound(DomainError):
    """Такого объекта нету или он не показывается пользователю"""

class Forbidden(DomainError):
    """Объект есть, но доступ запрещен пользователю"""

class Conflict(DomainError):
    """Действи нарушает бизнес правило"""

class Invalid(DomainError):
    """Данные не прошли проверку"""