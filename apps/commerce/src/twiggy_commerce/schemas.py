"""Request, response and import types for Twiggy Commerce."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from .models import Diet, OrderStatus, VegType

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
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: Diet
    allergens: list[Allergen] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def both_coordinates(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Supply lat and lng together")
        return self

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


class DeliveryEstimate(BaseModel):
    eta_minutes: int | None
    travel_minutes: int | None
    eta_basis: Literal["coordinates", "city_estimate", "unavailable"]


class RestaurantResult(RestaurantInfo, DeliveryEstimate):
    pass


class MenuDish(DishInfo):
    eta_minutes: int | None


class Menu(BaseModel):
    restaurant: RestaurantResult
    dishes: list[MenuDish]


class CartLine(BaseModel):
    dish: DishInfo
    quantity: int


class AddItem(Input):
    max_total: Budget | None = None
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(default=1, strict=True, ge=1, le=99)


class SetQuantity(Input):
    max_total: Budget | None = None
    quantity: int = Field(strict=True, ge=1, le=99)


class Cart(BaseModel):
    items: list[CartLine]
    total: int
    delivery: DeliveryEstimate | None = None
    restaurant_id: str | None = None
    over_budget: bool = False
    requires_reconfirmation: bool = False


class Preview(BaseModel):
    confirmation_id: UUID
    cart: Cart
    address: str
    expires_at: datetime


class PlaceOrder(Input):
    confirmation_id: UUID
    expected_total: Budget
    confirmed: StrictBool
    reconfirmed: StrictBool = False


class OrderSummary(Record):
    id: UUID
    restaurant_id: str
    status: OrderStatus
    eta_minutes: int | None
    total: int
    created_at: datetime


class OrderedDish(Record):
    dish_id: str
    quantity: int
    unit_price: int


class OrderDetails(OrderSummary):
    address: str
    items: list[OrderedDish]
