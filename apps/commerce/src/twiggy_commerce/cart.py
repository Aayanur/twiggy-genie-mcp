"""One restaurant per cart. The authenticated user's row serializes all cart mutations."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import CurrentUser
from .db import DB
from .delivery import destination, estimate
from .guardrails import RECONFIRM_ABOVE, check_dish, reject
from .models import CartItem, CheckoutReview, Dish, Restaurant, User
from .schemas import AddItem, Cart, CartLine, DishInfo, SetQuantity

router = APIRouter(prefix="/cart", tags=["cart"])


async def lock_cart(db: DB, user: CurrentUser) -> User:
    # Even an empty cart has a user row to lock. Refresh preferences after waiting.
    await db.refresh(user, with_for_update=True)
    return user


CartOwner = Annotated[User, Depends(lock_cart)]


async def read_cart(db: AsyncSession, user: User, *, validate: bool = False) -> Cart:
    stmt = (
        select(Dish, Restaurant, CartItem.quantity)
        .select_from(CartItem)
        .join(Dish)
        .join(Restaurant)
        .where(CartItem.user_id == user.id)
        .order_by(Dish.id)
    )
    if validate:
        # Hold prices and availability stable until checkout commits.
        stmt = stmt.with_for_update(read=True, of=[Dish, Restaurant])
    rows = (await db.execute(stmt)).all()
    if not rows:
        return Cart(items=[], total=0)

    restaurant = rows[0].Restaurant
    lines = []
    for dish, source, quantity in rows:
        if validate:
            check_dish(user, dish, source)
            if source.id != restaurant.id:
                reject("mixed_restaurants", "Choose dishes from one restaurant per order.")
        lines.append(CartLine(dish=DishInfo.model_validate(dish), quantity=quantity))

    total = sum(line.quantity * line.dish.price for line in lines)
    # Parallel preparation means the slowest item determines kitchen time.
    prep = max(line.dish.prep_minutes for line in lines)
    return Cart(
        restaurant_id=restaurant.id,
        items=lines,
        total=total,
        delivery=estimate(restaurant, await destination(db, user), prep),
        over_budget=total > user.default_budget,
        requires_reconfirmation=total > RECONFIRM_ABOVE,
    )


async def discard_cart(db: AsyncSession, user_id: UUID) -> None:
    await db.execute(delete(CartItem).where(CartItem.user_id == user_id))
    await db.execute(delete(CheckoutReview).where(CheckoutReview.user_id == user_id))


async def save_cart(db: AsyncSession, user: User, max_total: int | None = None) -> Cart:
    await db.execute(delete(CheckoutReview).where(CheckoutReview.user_id == user.id))
    cart = await read_cart(db, user)
    if max_total is not None and cart.total > max_total:
        await db.rollback()
        reject("budget_exceeded", "That change would exceed your requested total.")
    await db.commit()
    return cart


async def write_item(
    db: AsyncSession,
    user: User,
    dish_id: str,
    quantity: int,
    *,
    increment: bool,
    max_total: int | None = None,
) -> Cart:
    result = await db.execute(
        select(Dish, Restaurant)
        .join(Restaurant)
        .where(Dish.id == dish_id)
        .with_for_update(read=True)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(404, "Dish not found")
    dish, restaurant = row
    check_dish(user, dish, restaurant)
    existing = await db.get(CartItem, (user.id, dish_id))
    if existing is None:
        if not increment:
            raise HTTPException(404, "Cart item not found")
        other = await db.scalar(
            select(CartItem.dish_id)
            .join(Dish)
            .where(CartItem.user_id == user.id, Dish.restaurant_id != restaurant.id)
            .limit(1)
        )
        if other:
            reject("mixed_restaurants", "Clear your cart before changing restaurants.")
        db.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))
    else:
        new_quantity = existing.quantity + quantity if increment else quantity
        if new_quantity > 99:
            reject("quantity_limit", "The maximum quantity per dish is 99.")
        existing.quantity = new_quantity
    return await save_cart(db, user, max_total)


@router.get("", response_model_exclude_unset=True)
async def view_cart(db: DB, user: CurrentUser) -> Cart:
    return await read_cart(db, user)


@router.post("/items")
async def add_to_cart(data: AddItem, db: DB, user: CartOwner) -> Cart:
    return await write_item(
        db, user, data.dish_id, data.quantity, increment=True, max_total=data.max_total
    )


@router.patch("/items/{dish_id}")
async def set_quantity(dish_id: str, data: SetQuantity, db: DB, user: CartOwner) -> Cart:
    return await write_item(
        db, user, dish_id, data.quantity, increment=False, max_total=data.max_total
    )


@router.delete("/items/{dish_id}", response_model_exclude_unset=True)
async def remove_item(dish_id: str, db: DB, user: CartOwner) -> Cart:
    item = await db.get(CartItem, (user.id, dish_id))
    if item is None:
        raise HTTPException(404, "Cart item not found")
    await db.delete(item)
    return await save_cart(db, user)


@router.delete("", response_model_exclude_unset=True)
async def clear_cart(db: DB, user: CartOwner) -> Cart:
    await discard_cart(db, user.id)
    await db.commit()
    return Cart(items=[], total=0)
