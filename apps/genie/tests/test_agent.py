"""Run the graph with deterministic Commerce responses and Groq's real SSE parser."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from groq import AsyncGroq
from twiggy_genie.agent import Conversation, build_agent


def result(value):
    return SimpleNamespace(is_error=False, structured_content=value)


def failure(message):
    return SimpleNamespace(is_error=True, content=[SimpleNamespace(text=message)])


def dish(code="D0001", name="Dosa", spice=4):
    return {
        "name": name,
        "restaurant_id": "R001",
        "id": code,
        "spice_level": spice,
        "allergens": [],
    }


def cart(quantity=1):
    return {"items": [{"dish": dish(), "quantity": quantity}], "total": 343 * quantity}


def preview():
    return result(
        {
            "cart": cart(6),
            "address": "Bengaluru",
            "expires_at": "deadline",
            "confirmation_id": "abc",
        }
    )


async def run(client, session, message, challenge=None, model=None):
    tools = [
        SimpleNamespace(name=n, description=n, input_schema={"type": "object"})
        for n in ["view_cart", "place_order", "cancel_order"]
    ]
    graph = build_agent(
        client,
        session,
        message,
        challenge,
        model,
        "local-test",
        tools,
        {"diet": "veg", "allergens": []},
    )
    return [
        e async for e in graph.astream({"steps": 0, "action": "", "args": {}}, stream_mode="custom")
    ]


async def test_approval_cannot_cross_turns_or_sessions():
    client = AsyncMock()
    client.call_tool.return_value = preview()
    a, b = Conversation(), Conversation()
    await run(client, a, "yes")
    await run(client, a, "checkout")
    challenge = a.pending["challenge"]
    await run(client, b, "yes", challenge)
    await run(client, a, "yes", "stale")
    await run(client, a, "no")
    await run(client, a, "yes", challenge)
    client.call_tool.assert_awaited_once_with("preview_order", {})


async def test_reconfirmation_uses_fresh_challenge_and_original_id():
    client = AsyncMock()
    client.call_tool.side_effect = [
        preview(),
        failure("Error executing tool place_order: reconfirmation_required - again"),
        result({"id": "receipt"}),
    ]
    session = Conversation()
    await run(client, session, "checkout")
    first = session.pending["challenge"]
    await run(client, session, "yes", first)
    second = session.pending["challenge"]
    assert first != second
    await run(client, session, "yes", first)
    assert client.call_tool.await_count == 2
    await run(client, session, "yes", second)
    await run(client, session, "yes", second)
    assert client.call_tool.await_count == 3
    assert session.order == "receipt" and session.pending is None
    for call, flag in zip(client.call_tool.await_args_list[1:], [False, True], strict=True):
        assert call.args == (
            "place_order",
            {
                "confirmation_id": "abc",
                "expected_total": 2058,
                "confirmed": True,
                "reconfirmed": flag,
            },
        )


async def test_edit_invalidates_preview_and_ambiguous_quantity_asks_once():
    client = AsyncMock()
    client.call_tool.side_effect = [preview(), result(cart(2))]
    session = Conversation()
    await run(client, session, "checkout")
    await run(client, session, "make it two")
    assert session.pending is None and session.cart["total"] == 686
    client.call_tool.assert_awaited_with(
        "add_to_cart", {"operation": "set", "dish_id": "D0001", "quantity": 2}
    )
    session.cart["items"].append({"dish": dish("D0005"), "quantity": 1})
    events = await run(client, session, "make it three")
    assert len(events) == 1 and events[0]["text"].count("?") == 1
    assert client.call_tool.await_count == 2


async def test_milder_swap_preserves_original_if_replacement_rejected():
    session = Conversation(cart=cart(2))
    client = AsyncMock()
    client.call_tool.side_effect = [
        result({"dishes": [dish(), dish("D0005", "Idli", 2)]}),
        failure("restaurant_closed"),
    ]
    events = await run(client, session, "swap the dosa for something less spicy")
    assert [x["id"] for x in events[-2]["rows"]] == ["D0005"]
    await run(client, session, "swap D0001 D0005")
    client.call_tool.assert_awaited_with("add_to_cart", {"dish_id": "D0005", "quantity": 2})
    assert session.cart == cart(2)


@pytest.mark.parametrize("name", ["place_order", "cancel_order", "view_cart"])
async def test_groq_stream_only_dispatches_permitted_calls(name):
    client = AsyncMock()
    client.call_tool.return_value = result(cart())

    def respond(request):
        payload = json.loads(request.content)
        assert [t["function"]["name"] for t in payload["tools"]] == ["view_cart"]
        if payload["messages"][-1]["role"] == "tool":
            deltas = [{"content": "Cart "}, {"content": "ready."}]
        else:
            deltas = [
                {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "one",
                            "type": "function",
                            "function": {"name": name, "arguments": "{"},
                        }
                    ]
                },
                {"tool_calls": [{"index": 0, "function": {"arguments": "}"}}]},
            ]
        chunks = [
            {
                "id": "id",
                "model": "local-test",
                "created": 1,
                "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": delta}],
            }
            for delta in deltas
        ]
        stream = (
            "".join("data: " + json.dumps(chunk) + "\n\n" for chunk in chunks) + "data: [DONE]\n\n"
        )
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text=stream)

    async with AsyncGroq(
        api_key="test-only", http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
    ) as model:
        events = await run(client, Conversation(), "what is in my cart?", model=model)
    if name == "view_cart":
        client.call_tool.assert_awaited_once_with("view_cart", {})
        assert [e["text"] for e in events if e["type"] == "text"] == ["Cart ", "ready."]
    else:
        client.call_tool.assert_not_awaited()
