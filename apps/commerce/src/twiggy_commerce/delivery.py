"""Deterministic delivery estimates for the v1 catalog, independent of demo playback."""

from dataclasses import dataclass
from math import asin, ceil, cos, radians, sin, sqrt
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Restaurant, User
from .schemas import DeliveryEstimate

SPEED_KMH = 25
EARTH_RADIUS_KM = 6371


@dataclass(frozen=True)
class Destination:
    lat: float
    lng: float
    basis: Literal["coordinates", "city_estimate"]


async def destination(db: AsyncSession, user: User) -> Destination | None:
    if user.lat is not None and user.lng is not None:
        return Destination(user.lat, user.lng, "coordinates")
    # City-only evaluation profiles have no street coordinates. Use the local catalog centroid.
    lat, lng = (
        await db.execute(
            select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(
                func.lower(Restaurant.city) == user.city.lower()
            )
        )
    ).one()
    if lat is None:
        return None
    return Destination(lat, lng, "city_estimate")


def travel_time(restaurant: Restaurant, target: Destination) -> int:
    """Haversine distance in km, converted to whole minutes and rounded up."""
    lat1, lat2 = radians(restaurant.lat), radians(target.lat)
    delta_lng = radians(target.lng - restaurant.lng)
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta_lng / 2) ** 2
    km = 2 * EARTH_RADIUS_KM * asin(sqrt(min(1.0, a)))
    return ceil(km * 60 / SPEED_KMH)


def estimate(
    restaurant: Restaurant, target: Destination | None, prep_minutes: int | None
) -> DeliveryEstimate:
    if target is None:
        return DeliveryEstimate(eta_minutes=None, travel_minutes=None, eta_basis="unavailable")
    travel = travel_time(restaurant, target)
    return DeliveryEstimate(
        eta_minutes=None if prep_minutes is None else travel + prep_minutes,
        travel_minutes=travel,
        eta_basis=target.basis,
    )
