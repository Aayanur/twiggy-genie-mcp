"""Checkout, tracking and cancellation over an authenticated user's cart."""

from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import CurrentUser
from .cart import CartOwner, discard_cart, read_cart
from .db import DB
from .guardrails import reject
from .models import CheckoutReview, Order, OrderItem, User
from .schemas import Cart, OrderDetails, OrderedDish, OrderSummary, PlaceOrder, Preview

router = APIRouter(prefix="/orders", tags=["orders"])
REVIEW_LIFETIME = timedelta(minutes=5)


async def checkout_cart(db: AsyncSession, user: User) -> Cart:
    cart = await read_cart(db, user, validate=True)
    if not cart.items:
        reject("empty_cart", "Add a dish before checking out.")
    if cart.delivery is None or cart.delivery.eta_minutes is None:
        reject("unknown_destination", "Provide delivery coordinates or a supported city.")
    return cart


def snapshot(cart: Cart, user: User) -> dict:
    return {
        "cart": cart.model_dump(mode="json"),
        "address": user.address,
        "city": user.city,
        "lat": user.lat,
        "lng": user.lng,
    }


@router.post("/preview")
async def preview_order(db: DB, user: CartOwner) -> Preview:
    """Replace any previous review and reset high-value confirmation."""
    cart = await checkout_cart(db, user)
    confirmation_id = uuid4()
    expires = await db.scalar(select(func.clock_timestamp())) + REVIEW_LIFETIME
    await db.merge(
        CheckoutReview(
            user_id=user.id,
            confirmation_id=confirmation_id,
            snapshot=snapshot(cart, user),
            expires_at=expires,
            awaiting_reconfirmation=False,
        )
    )
    await db.commit()
    return Preview(
        confirmation_id=confirmation_id, cart=cart, address=user.address, expires_at=expires
    )


async def check_confirmation(db: AsyncSession, user: User, cart: Cart, data: PlaceOrder) -> None:
    review = await db.scalar(
        select(CheckoutReview).where(
            CheckoutReview.user_id == user.id,
            CheckoutReview.confirmation_id == data.confirmation_id,
            CheckoutReview.expires_at > func.clock_timestamp(),
        )
    )
    if (
        review is None
        or review.snapshot != snapshot(cart, user)
        or data.expected_total != cart.total
    ):
        reject("preview_required", "Preview the current cart and verify its total before ordering.")
    if not data.confirmed:
        reject("confirmation_required", "Confirm the reviewed order first.")

    if data.reconfirmed and not review.awaiting_reconfirmation:
        reject("unexpected_reconfirmation", "No second confirmation has been requested.")
    if cart.requires_reconfirmation and not data.reconfirmed:
        # A first request cannot supply both approvals. Record only the first decision.
        review.awaiting_reconfirmation = True
        await db.commit()
        reject("reconfirmation_required", f"Confirm the ₹{cart.total} total a second time.")


@router.post("", status_code=201)
async def place_order(data: PlaceOrder, db: DB, user: CartOwner, request: Request) -> OrderDetails:
    """Validate again under lock and consume the cart and review in the order transaction."""
    cart = await checkout_cart(db, user)
    await check_confirmation(db, user, cart, data)
    now = await db.scalar(select(func.clock_timestamp()))
    step = timedelta(seconds=request.app.state.settings.order_step_seconds)
    order = Order(
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        address=user.address,
        total=cart.total,
        eta_minutes=cart.delivery.eta_minutes,
        created_at=now,
        next_transition_at=now + step,
    )
    db.add(order)
    await db.flush()  # Generate order.id before inserting its line items.
    db.add_all(
        [
            OrderItem(
                order_id=order.id,
                dish_id=line.dish.id,
                quantity=line.quantity,
                unit_price=line.dish.price,
            )
            for line in cart.items
        ]
    )
    await discard_cart(db, user.id)
    result = await details(db, order)
    await db.commit()
    request.app.state.order_wake.set()
    return result


async def details(db: AsyncSession, order: Order) -> OrderDetails:
    items = await db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.dish_id)
    )
    return OrderDetails(
        **OrderSummary.model_validate(order).model_dump(),
        address=order.address,
        items=[OrderedDish.model_validate(item) for item in items],
    )


async def find_order(
    db: AsyncSession, user_id: UUID, order_id: UUID, *, lock: bool = False
) -> Order:
    stmt = select(Order).where(Order.id == order_id, Order.user_id == user_id)
    order = await db.scalar(stmt.with_for_update() if lock else stmt)
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


@router.get("")
async def list_orders(db: DB, user: CurrentUser) -> list[OrderSummary]:
    orders = await db.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())
    )
    return [OrderSummary.model_validate(o) for o in orders]


@router.get("/{order_id}")
async def track_order(order_id: UUID, db: DB, user: CurrentUser) -> OrderDetails:
    order = await find_order(db, user.id, order_id)
    return await details(db, order)


@router.post("/{order_id}/cancel")
async def cancel_order(order_id: UUID, db: DB, user: CurrentUser) -> OrderDetails:
    order = await find_order(db, user.id, order_id, lock=True)
    if order.status not in {"PLACED", "ACCEPTED"}:
        reject("cannot_cancel", "Cancellation is only available before preparation starts.")
    order.status = "CANCELLED"
    order.next_transition_at = None
    result = await details(db, order)
    await db.commit()
    return result
