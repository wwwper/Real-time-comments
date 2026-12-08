from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.db.schema import MAX_X, MAX_Y


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Credentials(Input):
    username: Annotated[str, StringConstraints(min_length=1, max_length=64, strip_whitespace=True)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class TextInput(Input):
    content: Annotated[str, StringConstraints(min_length=1, max_length=500, strip_whitespace=True)]

    @field_validator("content")
    @classmethod
    def valid_text(cls, value):
        if "\x00" in value:
            raise ValueError("NUL is not allowed")
        value.encode("utf-8")
        return value


class Coordinates(Input):
    x: Annotated[int, Field(ge=0, le=MAX_X)]
    y: Annotated[int, Field(ge=0, le=MAX_Y)]


Version = Annotated[int, Field(ge=0, le=2**53 - 1)]


class NewCard(TextInput, Coordinates):
    pass


class ContentChange(TextInput):
    expectedContentVersion: Version


class PositionChange(Coordinates):
    expectedPositionVersion: Version


class LikeChange(Input):
    liked: bool


class LayoutChange(Input):
    mode: Literal["free", "grouped"]
    expectedLayoutVersion: Version
