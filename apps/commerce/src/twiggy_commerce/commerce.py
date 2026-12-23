"""Authenticated catalog browsing."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.sql.elements import ColumnElement

from .auth import CurrentUser
from .db import DB
from .delivery import destination, estimate
from .guardrails import ALLOWED_TYPES
from .models import Diet, Dish, Restaurant
from .schemas import (
    City,
    DeliveryEstimate,
    DishInfo,
    Menu,
    MenuDish,
    RestaurantInfo,
    RestaurantResult,
)

router = APIRouter(tags=["commerce"])
type Price = Annotated[int, Query(gt=0, le=2_147_483_647)]
type MaxETA = Annotated[int, Query(gt=0)]


def restaurant_result(restaurant: Restaurant, eta: DeliveryEstimate) -> RestaurantResult:
    return RestaurantResult(
        **RestaurantInfo.model_validate(restaurant).model_dump(), **eta.model_dump()
    )


def dish_filters(diet: Diet | None, max_price: int | None) -> list[ColumnElement[bool]]:
    filters = []
    if diet:
        filters.append(Dish.veg_type.in_(ALLOWED_TYPES[diet]))
    if diet == "jain":
        filters.append(Dish.jain_friendly.is_(True))
    if max_price is not None:
        filters.append(Dish.price <= max_price)
    return filters


@router.get("/restaurants")
async def search_restaurants(
    db: DB,
    user: CurrentUser,
    city: City | None = None,
    cuisine: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    min_rating: Annotated[float, Query(ge=0, le=5)] = 0,
    is_open: bool | None = None,
    diet: Diet | None = None,
    max_price: Price | None = None,
    max_eta_minutes: MaxETA | None = None,
) -> list[RestaurantResult]:
    """Show the fastest dish satisfying all filters at each restaurant."""
    statement = (
        select(Restaurant, func.min(Dish.prep_minutes))
        .join(Dish)
        .where(
            func.lower(Restaurant.city) == (city or user.city).lower(),
            Restaurant.rating >= min_rating,
            *dish_filters(diet, max_price),
        )
    )
    if cuisine:
        statement = statement.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if is_open is not None:
        statement = statement.where(Restaurant.is_open == is_open)

    if q:
        statement = statement.where(
            Restaurant.name.icontains(q, autoescape=True) | Dish.name.icontains(q, autoescape=True)
        )
    target = await destination(db, user)
    restaurants = await db.execute(
        statement.group_by(Restaurant.id).order_by(Restaurant.rating.desc(), Restaurant.id)
    )
    results = []
    for restaurant, prep in restaurants:
        eta = estimate(restaurant, target, prep)
        if max_eta_minutes is None or (
            eta.eta_minutes is not None and eta.eta_minutes <= max_eta_minutes
        ):
            results.append(restaurant_result(restaurant, eta))
    return results


@router.get("/restaurants/{restaurant_id}/menu")
async def get_menu(
    restaurant_id: str,
    db: DB,
    user: CurrentUser,
    diet: Diet | None = None,
    max_price: Price | None = None,
    max_eta_minutes: MaxETA | None = None,
) -> Menu:
    """Return the full menu unless filters are specified."""
    restaurant = await db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(404, "Restaurant not found")
    eta = estimate(restaurant, await destination(db, user), None)
    travel = eta.travel_minutes
    statement = select(Dish).where(
        Dish.restaurant_id == restaurant_id, *dish_filters(diet, max_price)
    )
    if max_eta_minutes is not None:
        if travel is None:
            return Menu(restaurant=restaurant_result(restaurant, eta), dishes=[])
        statement = statement.where(Dish.prep_minutes <= max_eta_minutes - travel)
    dishes = await db.scalars(statement.order_by(Dish.id))
    menu = [
        MenuDish(
            **DishInfo.model_validate(d).model_dump(),
            eta_minutes=None if travel is None else travel + d.prep_minutes,
        )
        for d in dishes
    ]
    eta.eta_minutes = min((d.eta_minutes for d in menu if d.eta_minutes is not None), default=None)
    return Menu(restaurant=restaurant_result(restaurant, eta), dishes=menu)
