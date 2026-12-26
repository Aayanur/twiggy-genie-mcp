from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from twiggy_genie.agent import Conversation, build_agent
from twiggy_genie.browse import safe_dishes
from twiggy_genie.main import recent_restaurants


def test_memory_only_uses_distinct_non_cancelled_restaurants():
    orders = [
        {"restaurant_id": "R001", "status": "CANCELLED"},
        {"restaurant_id": "R002", "status": "DELIVERED", "address": "private"},
    ]
    assert recent_restaurants(orders * 2) == ["R002"]


def test_menu_filters_synonyms_and_egg():
    rows = [{"allergens": ["peanut"]}, {"allergens": [], "veg_type": "egg"}, {"allergens": []}]
    assert safe_dishes(rows, {"allergens": ["groundnuts", "eggs"]}) == [rows[-1]]


async def turn(client, session, msg, profile):
    graph = build_agent(client, session, msg, None, None, "local", [], profile)
    return [
        evt
        async for evt in graph.astream({"action": "", "args": {}, "steps": 0}, stream_mode="custom")
    ]


async def test_multi_turn_explicit_budget_and_reset():
    client = AsyncMock()
    client.call_tool.return_value = SimpleNamespace(
        is_error=False, structured_content={"restaurants": []}
    )
    session = Conversation()
    await turn(client, session, "delivery under 30 minutes", {})
    assert session.max_total is None
    await turn(client, session, "dinner under ₹350", {"diet": "veg"})
    assert session.max_total == 349
    client.call_tool.return_value = SimpleNamespace(
        is_error=True, content=[SimpleNamespace(text="budget_exceeded")]
    )
    await turn(client, session, "add D0001 2", {})
    assert client.call_tool.await_args.args[1]["max_total"] == 349
    await turn(client, session, "clear budget", {})
    assert session.max_total is None


@pytest.mark.parametrize(("msg", "avoid"), [("prawn curry", "shellfish"), ("egg rice", "egg")])
async def test_direct_conflict_does_not_mutate(msg, avoid):
    client = AsyncMock()
    events = await turn(client, Conversation(), msg, {"allergens": [avoid]})
    assert "allergy" in events[0]["text"]
    client.call_tool.assert_not_awaited()
