"""The profile fields shared by the eval token endpoint and real accounts."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.services.policy import normalise_allergens


class ProfileIn(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = []
    city: str
    budget: int = Field(gt=0, le=100_000)

    @field_validator("allergens")
    @classmethod
    def normalise(cls, values):
        return normalise_allergens(values)
