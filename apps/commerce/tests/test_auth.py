from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from twiggy_commerce.db import Settings
from twiggy_commerce.main import create_app
from twiggy_commerce.models import AccessToken, User

CREDENTIALS = {"email": "Sam@example.com", "password": "sufficiently long password"}
SIGNUP = {
    **CREDENTIALS,
    "city": "Pune",
    "address": "21 Park Road",
    "diet": "eggetarian",
    "allergens": [" Soy ", "soy"],
    "default_budget": 600,
}


async def test_signup_and_login(client, db):
    result = await client.post("/api/auth/signup", json=SIGNUP)
    assert result.status_code == 201
    token = result.json()["token"]
    stored = await db.scalar(select(User.password_hash))
    assert stored.startswith("$argon2id$")
    assert await db.scalar(select(AccessToken.digest)) != token.encode()

    duplicate = await client.post("/api/auth/signup", json=SIGNUP | {"email": "sam@example.com"})
    assert duplicate.status_code == 409
    login = await client.post("/api/auth/login", json=CREDENTIALS)
    assert login.status_code == 200
    assert token != login.json()["token"]
    profiles = []
    for value in [token, login.json()["token"]]:
        response = await client.get("/api/me", headers={"Authorization": f"Bearer {value}"})
        assert response.status_code == 200
        profiles.append(response.json())
    assert profiles[0] == profiles[1]
    assert profiles[0]["email"] == "sam@example.com"
    assert profiles[0]["allergens"] == ["soy"]
    assert profiles[0]["address"] == SIGNUP["address"]
    assert profiles[0]["default_budget"] == 600
    assert "password_hash" not in profiles[0]

    wrong = await client.post("/api/auth/login", json=CREDENTIALS | {"password": "wrong-password"})
    assert wrong.status_code == 401
    invalid = await client.post("/api/auth/signup", json=SIGNUP | {"password": "tiny"})
    assert invalid.status_code == 422
    assert "tiny" not in invalid.text


async def test_eval_users_are_fresh_and_profile_bound(client, authorize):
    first, second = await authorize(), await authorize()
    assert first != second
    one = (await client.get("/api/me", headers=first)).json()
    two = (await client.get("/api/me", headers=second)).json()
    assert one["id"] != two["id"]
    assert one["email"] is None
    assert one["city"] == one["address"] == "Bengaluru"
    assert one["allergens"] == ["peanut"]
    assert one["diet"] == "veg"
    assert one["default_budget"] == 500


async def test_missing_unknown_and_expired_tokens(client, authorize, db):
    for route in [
        "/api/me",
        "/api/cart",
        "/api/orders",
        "/api/restaurants",
        "/api/restaurants/R001/menu",
    ]:
        response = await client.get(route)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
    unknown = await client.get("/api/me", headers={"Authorization": "Bearer badtoken"})
    assert unknown.status_code == 401
    headers = await authorize()
    await db.execute(update(AccessToken).values(expires_at=datetime.now(UTC) - timedelta(days=1)))
    assert (await client.get("/api/me", headers=headers)).status_code == 401


@pytest.mark.parametrize(
    "change",
    [{"diet": "fish"}, {"budget": -1}, {"city": " "}, {"allergens": [""]}, {"user_id": "other"}],
)
async def test_invalid_eval_profiles(client, change):
    response = await client.post(
        "/api/eval/token", json={"city": "Mumbai", "diet": "jain"} | change
    )
    assert response.status_code == 422


def test_eval_can_be_disabled():
    app = create_app(Settings(enable_eval_token=False))
    assert "/api/eval/token" not in app.openapi()["paths"]
