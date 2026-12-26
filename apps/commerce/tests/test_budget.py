async def test_explicit_limit_blocks_total_and_rolls_back_review(client, seeded, authorize):
    owner = await authorize()
    path = "/api/cart/items"
    item = {"dish_id": "D0001", "max_total": 343}
    assert (await client.post(path, headers=owner, json=item)).json()["total"] == 343
    preview = (await client.post("/api/orders/preview", headers=owner)).json()
    for response in [
        await client.post(path, headers=owner, json=item),
        await client.patch(path + "/D0001", headers=owner, json={"quantity": 2, "max_total": 500}),
    ]:
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "budget_exceeded"
    assert (await client.get("/api/cart", headers=owner)).json()["total"] == 343
    purchase = await client.post(
        "/api/orders",
        headers=owner,
        json={
            "confirmation_id": preview["confirmation_id"],
            "expected_total": 343,
            "confirmed": True,
        },
    )
    assert purchase.status_code == 201
