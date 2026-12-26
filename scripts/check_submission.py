"""Check one deployed origin without existing cookies or saved credentials."""

import argparse
import json

import httpx

TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def require(ok, description):
    if not ok:
        raise SystemExit("Failed: " + description)
    print("OK", description)


def check(client, health_only):
    require("text/html" in client.get("/").raise_for_status().headers["content-type"], "web")
    require(client.get("/health").raise_for_status().json()["status"] == "ok", "database")
    mode = client.get("/genie/mode").raise_for_status().json()["mode"]
    require(mode in {"Local demo", "Groq"}, "agent (" + mode + ")")
    require(client.post("/mcp", json={}).status_code == 401, "MCP requires authentication")
    if health_only:
        return
    profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=500)
    token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
    client.headers["Authorization"] = "Bearer " + token
    require(
        client.get("/api/me").raise_for_status().json()["city"] == profile["city"], "test login"
    )
    headers = {
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-11-25",
    }

    def rpc(method, params):
        data = dict(jsonrpc="2.0", id=1, method=method, params=params)
        response = client.post("/mcp", headers=headers, json=data).raise_for_status()
        return response.json()["result"]

    rpc(
        "initialize",
        dict(
            protocolVersion="2025-11-25",
            capabilities={},
            clientInfo=dict(name="submission-check", version="1"),
        ),
    )
    names = [tool["name"] for tool in rpc("tools/list", {})["tools"]]
    require(len(names) == 8 and set(names) == TOOLS, "eight exact MCP tool names")
    cart = rpc("tools/call", dict(name="view_cart", arguments={}))
    require(cart["structuredContent"]["items"] == [], "fresh empty cart")
    response = client.post("/genie/chat", json={"text": "menu R001"}).raise_for_status()
    events = [json.loads(line) for line in response.iter_lines() if line]
    require(
        any(e["type"] == "results" and e["rows"] for e in events)
        and not any(e["type"] == "error" for e in events),
        "chat returned menu items",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--health-only", action="store_true", help="Skip account and chat creation")
    args = parser.parse_args()
    url = httpx.URL(args.origin)
    local = url.host in {"localhost", "127.0.0.1", "::1"}
    if (url.scheme != "https" and not (local and url.scheme == "http")) or (
        not url.host or url.userinfo or url.raw_path != b"/" or url.fragment
    ):
        parser.error("Provide a single HTTPS origin or a loopback HTTP origin")
    with httpx.Client(base_url=url, timeout=60, trust_env=False) as client:
        check(client, args.health_only)
