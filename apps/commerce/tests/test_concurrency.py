import asyncio

from httpx import ASGITransport, AsyncClient


async def test_concurrent_writes_and_worker_restart(multi_session_app):
    app = multi_session_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        async with app.router.lifespan_context(app):
            token = await http.post("/api/eval/token", json={"diet": "veg", "city": "Bengaluru"})
            http.headers["Authorization"] = "Bearer " + token.json()["token"]
            additions = await asyncio.gather(
                *[http.post("/api/cart/items", json={"dish_id": "D0001"}) for _ in range(2)]
            )
            assert sorted(r.json()["total"] for r in additions) == [343, 686]
            preview = await http.post("/api/orders/preview")
            assert preview.json()["cart"]["total"] == 686
            approval = {
                "confirmation_id": preview.json()["confirmation_id"],
                "confirmed": True,
                "expected_total": 686,
            }
            results = await asyncio.gather(
                *[http.post("/api/orders", json=approval) for _ in range(2)]
            )
            assert sorted(r.status_code for r in results) == [201, 409]
            order = next(r.json() for r in results if r.status_code == 201)
            assert order["status"] == "PLACED"
            assert len((await http.get("/api/orders")).json()) == 1

        # While the app is stopped, missing the next deadline must not lose the order.
        await asyncio.sleep(0.3)
        async with app.router.lifespan_context(app):
            async with asyncio.timeout(6):
                while True:
                    res = await http.get("/api/orders/" + order["id"])
                    if res.json()["status"] == "DELIVERED":
                        break
                    await asyncio.sleep(0.1)
            assert (await http.get("/api/cart")).json()["total"] == 0
