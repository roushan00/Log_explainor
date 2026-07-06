from pydantic import BaseModel
from typing import Any


class FieldEntry(BaseModel):
    key: str
    value: Any
    type: int | None = None
    action: int | None = None


class Condition(BaseModel):
    condition_type: int | None = None
    data: list[FieldEntry] = []


class LogOperation(BaseModel):
    operation: int
    entity: str
    fields: list[FieldEntry] = []
    conditions: list[Condition] = []
