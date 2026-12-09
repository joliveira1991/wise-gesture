from datetime import date as Date
from pydantic import BaseModel, ConfigDict, Field, field_validator


class PersonInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    preferences: list[str] = Field(default_factory=list, max_length=20)
    brands: list[str] = Field(default_factory=list, max_length=20)
    notes: str = Field(default="", max_length=5000)
    age: int | None = Field(default=None, ge=0, le=120)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Name is required")
        return value

    @field_validator("preferences", "brands")
    @classmethod
    def clean_list(cls, values):
        cleaned = [v.strip() for v in values if v.strip()]
        if any(len(v) > 100 for v in cleaned):
            raise ValueError("Each item must be at most 100 characters")
        return cleaned


class PersonOut(PersonInput):
    model_config = ConfigDict(from_attributes=True)
    id: int


class OccasionInput(BaseModel):
    person_id: int
    title: str = Field(min_length=1, max_length=120)
    date: Date | None = None
    budget_cents: int | None = Field(default=None, ge=0, le=100000000)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Title is required")
        return value


class OccasionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    person_id: int
    title: str
    date: Date | None
    budget_cents: int | None
    completed: bool


class CandidateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    url: str
    image_url: str | None = None
    price: str | None = None


class GiftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    purchased: bool
    candidate: CandidateOut


class SearchInput(BaseModel):
    include_amazon: bool = False
    focus: str | None = Field(default=None, max_length=200)


class PreviewInput(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class GiftFromUrlInput(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    title: str = Field(min_length=1, max_length=300)
    price: str | None = Field(default=None, max_length=40)
    image_url: str | None = Field(default=None, max_length=2048)


class GiftInput(BaseModel):
    candidate_id: int


class PurchasedInput(BaseModel):
    purchased: bool
