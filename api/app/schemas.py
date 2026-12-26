from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class Club(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(examples=[1])
    name: str = Field(examples=["IT-клуб"])


class ClubCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Название клуба (от 2 до 100 символов, пробелы по краям обрезаются)",
        examples=["Клуб настольных игр"],
    )

    @field_validator("name")
    @classmethod
    def validate_name_not_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Название клуба не может быть пустым")
        return value


class ClubUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Новое название клуба (от 2 до 100 символов, пробелы по краям обрезаются)",
        examples=["IT-клуб и алгоритмы"],
    )

    @field_validator("name")
    @classmethod
    def validate_name_not_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Название клуба не может быть пустым")
        return value


class Room(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    building: str
    capacity: int


class EventBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    title: str = Field(min_length=3, max_length=200, examples=["Как устроен поиск Яндекса"])
    description: str = Field(default="", max_length=5000, examples=["Лекция о поиске"])
    club_id: int = Field(examples=[1])
    room_id: int = Field(examples=[1])
    starts_at: AwareDatetime = Field(examples=["2026-11-27T18:00:00+07:00"])
    ends_at: AwareDatetime = Field(examples=["2026-11-27T20:00:00+07:00"])
    capacity: int = Field(gt=0, le=1000, examples=[30])


class EventCreate(EventBase):
    @model_validator(mode="after")
    def check_time_order(self):
        # BR-7: окончание позже начала
        if self.ends_at <= self.starts_at:
            raise ValueError("Время окончания должно быть позже времени начала")
        return self


class EventUpdate(BaseModel):
    """Все поля необязательны: меняется только то, что прислали."""

    title: str | None = Field(default=None, min_length=3, max_length=200, examples=["Новый заголовок"])
    description: str | None = Field(default=None, max_length=5000, examples=["Обновлённое описание"])
    room_id: int | None = Field(default=None, examples=[2])
    starts_at: AwareDatetime | None = Field(default=None, examples=["2026-11-27T18:30:00+07:00"])
    ends_at: AwareDatetime | None = Field(default=None, examples=["2026-11-27T20:30:00+07:00"])
    capacity: int | None = Field(default=None, gt=0, le=1000, examples=[25])


class EventRead(EventBase):
    id: int
    free_seats: int = Field(examples=[38])


class EventPage(BaseModel):
    items: list[EventRead]
    total: int
    page: int
    size: int


class ErrorResponse(BaseModel):
    detail: str = Field(examples=["Мероприятие не найдено"])


class RegistrationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    user_id: int
    status: str
    created_at: AwareDatetime


class Participant(BaseModel):
    user_id: int
    full_name: str
    email: str
    created_at: AwareDatetime


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str


class RegisterRequest(BaseModel):
    email: EmailStr = Field(examples=["new.student@tsu.ru"])
    full_name: str = Field(min_length=2, max_length=200, examples=["Иванов Иван"])
    password: str = Field(min_length=15, max_length=128, examples=["correct password"])


class LoginRequest(BaseModel):
    email: str = Field(examples=["new.student@tsu.ru"])
    password: str = Field(examples=["correct password"])


class MyRegistration(BaseModel):
    event_id: int
    title: str
    starts_at: AwareDatetime
    room_name: str


class PasswordChange(BaseModel):
    old_password: str = Field(examples=["correct password"])
    new_password: str = Field(min_length=15, max_length=128, examples=["a new correct password"])
