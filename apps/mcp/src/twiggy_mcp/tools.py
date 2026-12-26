"""Typed MCP adapters. Commerce owns identity, validation and all state changes."""

from typing import Annotated, Literal
from uuid import UUID

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, StrictBool

from twiggy_commerce.models import Diet
from twiggy_commerce.schemas import (
    Budget,
    Cart,
    City,
    Menu,
    OrderDetails,
    PlaceOrder,
    Preview,
    RestaurantResult,
)

type SearchText = Annotated[str, Field(min_length=1, max_length=100)]
type Minutes = Annotated[int, Field(strict=True, gt=0)]

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)


class SearchResults(BaseModel):
    restaurants: list[RestaurantResult]


async def request(ctx: Context, method: str, path: str, *, body: dict | None = None, **filters):
    """Only pass fixed routes, validated parameters and the current request's credentials."""
    commerce = ctx.request_context.request.scope["twiggy.commerce"]
    params = {key: value for key, value in filters.items() if value is not None}
    response = await commerce.request(method, "/api" + path, params=params, json=body)
    if response.is_success:
        return response.json()
    if response.status_code == 409:
        detail = response.json()["detail"]
        raise ToolError(f"{detail['code']} - {detail['message']}")
    if response.status_code in (401, 404):
        raise ToolError(response.json()["detail"])
    if response.status_code == 422:
        raise ToolError("Invalid commerce parameters.")
    raise ToolError("Commerce unavailable. Check order history before retrying a purchase.")


def build_server() -> MCPServer:
    server = MCPServer(
        "Twiggy Genie",
        version="0.3.0",
        instructions=(
            "Use the signed-in user's cart. Show the complete preview and wait for approval "
            "before placing an order. Ask again if reconfirmation_required is returned."
        ),
    )

    @server.tool(annotations=READ)
    async def search_restaurants(
        ctx: Context,
        q: SearchText | None = None,
        city: City | None = None,
        cuisine: SearchText | None = None,
        diet: Diet | None = None,
        is_open: StrictBool | None = None,
        min_rating: Annotated[float, Field(ge=0, le=5)] = 0,
        max_price: Budget | None = None,
        max_eta_minutes: Minutes | None = None,
    ) -> SearchResults:
        """Search restaurant or dish names in the user's city by default. Prices are in INR."""
        rows = await request(
            ctx,
            "GET",
            "/restaurants",
            q=q,
            city=city,
            cuisine=cuisine,
            diet=diet,
            is_open=is_open,
            min_rating=min_rating,
            max_price=max_price,
            max_eta_minutes=max_eta_minutes,
        )
        return SearchResults(restaurants=rows)

    @server.tool(annotations=READ)
    async def get_menu(
        ctx: Context,
        restaurant_id: Annotated[str, Field(pattern=r"^R[0-9]{3}$")],
        diet: Diet | None = None,
        max_price: Budget | None = None,
        max_eta_minutes: Minutes | None = None,
    ) -> Menu:
        """List dishes, prices in INR, allergen tags and delivery estimates for a restaurant."""
        return Menu.model_validate(
            await request(
                ctx,
                "GET",
                f"/restaurants/{restaurant_id}/menu",
                diet=diet,
                max_price=max_price,
                max_eta_minutes=max_eta_minutes,
            )
        )

    @server.tool(annotations=WRITE)
    async def add_to_cart(
        ctx: Context,
        dish_id: Annotated[str, Field(pattern=r"^D[0-9]{4}$")],
        quantity: Annotated[int, Field(strict=True, ge=1, le=99)] = 1,
        operation: Literal["add", "set", "remove"] = "add",
        max_total: Budget | None = None,
    ) -> Cart:
        """Add units, set the final quantity, or remove a line. Any edit voids the preview."""
        if operation == "add":
            data = await request(
                ctx,
                "POST",
                "/cart/items",
                body={"dish_id": dish_id, "quantity": quantity, "max_total": max_total},
            )
        elif operation == "set":
            data = await request(
                ctx,
                "PATCH",
                f"/cart/items/{dish_id}",
                body={"quantity": quantity, "max_total": max_total},
            )
        else:
            data = await request(ctx, "DELETE", f"/cart/items/{dish_id}")
        return Cart.model_validate(data)

    @server.tool(annotations=READ)
    async def view_cart(ctx: Context) -> Cart:
        """Show the current user's cart, total in INR and delivery estimate."""
        return Cart.model_validate(await request(ctx, "GET", "/cart"))

    @server.tool(annotations=WRITE)
    async def preview_order(ctx: Context) -> Preview:
        """Replace the last preview. Show items, total, address and ETA, then ask for approval.

        The returned confirmation_id expires in five minutes or on any cart edit.
        """
        return Preview.model_validate(await request(ctx, "POST", "/orders/preview"))

    @server.tool(annotations=WRITE)
    async def place_order(
        ctx: Context,
        confirmation_id: UUID,
        expected_total: Budget,
        confirmed: StrictBool,
        reconfirmed: StrictBool = False,
    ) -> OrderDetails:
        """Use the latest preview ID and exact INR total only after explicit user approval.

        Above INR 2,000, wait for reconfirmation_required, ask again, then repeat with
        the same ID and reconfirmed=true only after a second approval.
        """
        approval = PlaceOrder(
            confirmation_id=confirmation_id,
            expected_total=expected_total,
            confirmed=confirmed,
            reconfirmed=reconfirmed,
        )
        return OrderDetails.model_validate(
            await request(ctx, "POST", "/orders", body=approval.model_dump(mode="json"))
        )

    @server.tool(annotations=READ)
    async def track_order(ctx: Context, order_id: UUID) -> OrderDetails:
        """Look up one of the current user's orders by its order ID."""
        return OrderDetails.model_validate(await request(ctx, "GET", f"/orders/{order_id}"))

    @server.tool(annotations=WRITE)
    async def cancel_order(ctx: Context, order_id: UUID) -> OrderDetails:
        """Cancel an eligible order at the user's request."""
        return OrderDetails.model_validate(await request(ctx, "POST", f"/orders/{order_id}/cancel"))

    return server
