"""Request, response and import types for Twiggy Commerce."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
)

from .models import Diet, VegType

type Budget = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]
type Address = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]
type Allergen = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=64)
]
type City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Preferences(Input):
    city: City
    diet: Diet
    allergens: list[Allergen] = Field(default_factory=list, max_length=100)

    @field_validator("allergens")
    @classmethod
    def unique_allergens(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(values))


class EvalProfile(Preferences):
    budget: Budget = 500


class Credentials(Input):
    email: EmailStr
    password: SecretStr = Field(min_length=8, max_length=256)


class Signup(Credentials, Preferences):
    address: Address
    default_budget: Budget = 500


class Token(BaseModel):
    token: str


class Profile(Preferences):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr | None
    address: Address
    default_budget: Budget


class Record(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class RestaurantInfo(Record):
    id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    city: City
    cuisine: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: float = Field(ge=0, le=5)
    open_hours: str
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishInfo(Record):
    id: str = Field(pattern=r"^D[0-9]{4}$")
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[Allergen]
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: float = Field(ge=0, le=5)


class Menu(BaseModel):
    restaurant: RestaurantInfo
    dishes: list[DishInfo]


class CartLine(BaseModel):
    dish: DishInfo
    quantity: int


class Cart(BaseModel):
    items: list[CartLine]
    total: int


class OrderSummary(Record):
    id: UUID
    restaurant_id: str
    status: str
    total: int
    created_at: datetime
