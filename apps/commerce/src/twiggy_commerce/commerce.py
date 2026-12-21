"""Authenticated catalog browsing and user-scoped commerce reads."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.sql.elements import ColumnElement

from .auth import CurrentUser
from .db import DB
from .models import CartItem, Diet, Dish, Order, Restaurant
from .schemas import Cart, CartLine, City, DishInfo, Menu, OrderSummary, RestaurantInfo

router = APIRouter(tags=["commerce"])
type Price = Annotated[int, Query(gt=0, le=2_147_483_647)]


def dish_filters(diet: Diet | None, max_price: int | None) -> list[ColumnElement[bool]]:
    filters = []
    if diet == "jain":
        filters.extend([Dish.veg_type == "veg", Dish.jain_friendly.is_(True)])
    elif diet == "veg":
        filters.append(Dish.veg_type == "veg")
    elif diet == "eggetarian":
        filters.append(Dish.veg_type.in_(["veg", "egg"]))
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
) -> list[RestaurantInfo]:
    """Search in the profile city by default. Price and diet must match one dish."""
    statement = select(Restaurant).where(
        func.lower(Restaurant.city) == (city or user.city).lower(),
        Restaurant.rating >= min_rating,
    )
    if cuisine:
        statement = statement.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if is_open is not None:
        statement = statement.where(Restaurant.is_open == is_open)

    matches = select(Dish.id).where(
        Dish.restaurant_id == Restaurant.id, *dish_filters(diet, max_price)
    )
    if q:
        matches = matches.where(
            Restaurant.name.icontains(q, autoescape=True) | Dish.name.icontains(q, autoescape=True)
        )
    restaurants = await db.scalars(
        statement.where(matches.exists()).order_by(Restaurant.rating.desc(), Restaurant.id)
    )
    return [RestaurantInfo.model_validate(r) for r in restaurants]


@router.get("/restaurants/{restaurant_id}/menu")
async def get_menu(
    restaurant_id: str,
    db: DB,
    user: CurrentUser,
    diet: Diet | None = None,
    max_price: Price | None = None,
) -> Menu:
    """Return the full menu unless filters are specified."""
    restaurant = await db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(404, "Restaurant not found")
    dishes = await db.scalars(
        select(Dish)
        .where(Dish.restaurant_id == restaurant_id, *dish_filters(diet, max_price))
        .order_by(Dish.id)
    )
    return Menu(
        restaurant=RestaurantInfo.model_validate(restaurant),
        dishes=[DishInfo.model_validate(d) for d in dishes],
    )


@router.get("/cart")
async def view_cart(db: DB, user: CurrentUser) -> Cart:
    rows = await db.execute(
        select(Dish, CartItem.quantity)
        .join(CartItem)
        .where(CartItem.user_id == user.id)
        .order_by(Dish.id)
    )
    lines = [CartLine(dish=DishInfo.model_validate(d), quantity=n) for d, n in rows]
    return Cart(items=lines, total=sum(item.dish.price * item.quantity for item in lines))


@router.get("/orders")
async def list_orders(db: DB, user: CurrentUser) -> list[OrderSummary]:
    orders = await db.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())
    )
    return [OrderSummary.model_validate(o) for o in orders]
