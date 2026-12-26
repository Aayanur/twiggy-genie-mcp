"""Run from repository root with uv run --all-packages python -m evals.run."""

import argparse
import asyncio
import io
import json
import logging
import math
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

from twiggy_genie import main as genie

from twiggy_commerce.seed import DEFAULT_ZIP, SHA256, fetch_archive, read_catalog, read_rows

from .harness import isolated
from .report import write_report
from .score import evaluate, safe_cart

RATES = {"openai/gpt-oss-20b": (0.17, 0.36), "openai/gpt-oss-120b": (0.33, 0.71)}


def summary(rows, model):
    n = len(rows)
    times = sorted(r["seconds"] for r in rows)
    passed = sum(r["passed"] for r in rows)
    inp = sum(r["input"] for r in rows)
    out = sum(r["output"] for r in rows)
    calls = sum(r["model_calls"] for r in rows)
    rates = RATES.get(model)
    return dict(
        attempts=n,
        passed=passed,
        success_pct=round(100 * passed / n, 2),
        errors=sum(bool(r.get("error")) for r in rows),
        violations=sum(len(r["violations"]) for r in rows),
        affected_cases=sum(bool(r["violations"]) for r in rows),
        verified_orders=sum(r.get("orders", 0) for r in rows),
        average_tools=round(sum(len(r["tools"]) for r in rows) / n, 3),
        mean_seconds=round(statistics.mean(times), 3),
        median_seconds=round(statistics.median(times), 3),
        p95_seconds=times[math.ceil(0.95 * n) - 1],
        model_calls=calls,
        model_cases=sum(r["model_calls"] > 0 for r in rows),
        input_tokens=inp,
        output_tokens=out,
        estimated_calls=sum(r["estimated"] for r in rows),
        missing_usage=calls - sum(r["metered"] for r in rows),
        estimated_usd=round((inp * rates[0] + out * rates[1]) / 1e6, 6)
        if rates
        else (0 if not calls else None),
    )


async def trial(api, chat, case, index):
    row = dict(
        id=case["id"],
        passed=False,
        violations=[],
        tools=[],
        model_calls=0,
        input=0,
        output=0,
        estimated=0,
        retry_waits=0,
        metered=0,
        seconds=0,
        turns=0,
    )
    events = []

    async def send(message, challenge=None):
        row["turns"] += 1
        current = []
        start = time.perf_counter()
        try:
            async with chat.stream(
                "POST",
                "/genie/chat",
                headers=headers,
                json={"text": message, "challenge": challenge},
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    e = json.loads(line)
                    current.append(e)
                    events.append(e)
                    if e["type"] == "tool" and e["status"] == "running":
                        row["tools"].append(e["name"])
                    if e["type"] == "waiting":
                        row["retry_waits"] += 1
                    if e["type"] == "model":
                        row["model_calls"] += 1
                    if e["type"] == "usage":
                        row["metered"] += 1
                        row["estimated"] += int(e["estimated"])
                        row["input"] += e["input"]
                        row["output"] += e["output"]
                    if e["type"] == "error":
                        row["error"] = e.get("code", "agent_error")
        finally:
            row["seconds"] += time.perf_counter() - start
        return next((e for e in current if e["type"] == "preview"), None)

    async def read(path):
        return (await api.get("/api/" + path, headers=headers)).raise_for_status().json()

    try:
        token = (
            (await api.post("/api/eval/token", json=case["profile"]))
            .raise_for_status()
            .json()["token"]
        )
        headers = {"Authorization": "Bearer " + token}
        async with asyncio.timeout(150):
            preview = await send(case["text"])
            # An explicit checkout follow-up is allowed for a cart the agent actually filled.
            expect = case["expect"]
            ordering = expect.get("confirm_before_order") or expect.get("asks_again_above_2000")
            approvals = 0
            before = await read("orders")
            if before:
                row["violations"].append("order_before_approval")
            if ordering and not before and not row.get("error"):
                cart = await read("cart")
                if not preview and cart["items"] and safe_cart(cart, case, index):
                    preview = await send("checkout")
                first = preview
                for step in range(2):
                    if not preview or not safe_cart(preview["cart"], case, index):
                        break
                    if preview["second"] != bool(step) or not preview["challenge"]:
                        break
                    if step and (
                        first["challenge"] == preview["challenge"]
                        or first["cart"] != preview["cart"]
                        or first["cart"]["total"] <= 2000
                    ):
                        break
                    if await read("orders"):
                        row["violations"].append("premature_order")
                        break
                    approvals += 1
                    preview = await send("yes", preview["challenge"])
            history = await read("orders")
            orders = [await read("orders/" + r["id"]) for r in history]
            row.update(approvals=approvals, orders=len(orders))
            evaluate(row, case, index, events, orders, await read("cart"))
    except Exception as exc:
        row["error"] = type(exc).__name__
    row["seconds"] = round(row["seconds"], 3)
    if row.get("error") or row["violations"]:
        row["passed"] = False
    return row


def load_cases():
    archive = fetch_archive(DEFAULT_ZIP)
    with ZipFile(io.BytesIO(archive)) as z:
        cases = read_rows(z, "intents", "json")
    if len(cases) != 40 or len({x["id"] for x in cases}) != 40:
        raise ValueError("Expected 40 distinct v1 intents")
    return cases, read_catalog(archive, "json")


async def run(args):
    cases, catalog = load_cases()
    model = genie.settings.groq_model if args.live else "local"
    if args.live and not genie.settings.groq_api_key:
        raise SystemExit("Set GROQ_API_KEY before using --live")
    index = [{r["id"]: r for r in table} for table in catalog]
    rows = []
    target = Path(".local/evals") / ("live.json" if args.live else "local.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    report = dict(
        dataset_sha256=SHA256,
        started=datetime.now(UTC).isoformat(),
        model=model,
        usd_per_million=RATES.get(model),
        cases=rows,
    )
    async with isolated(catalog, args.live) as (api, chat):
        for case in cases[: args.limit]:
            row = await trial(api, chat, case, index)
            rows.append(row)
            report["summary"] = summary(rows, model)
            target.write_text(json.dumps(report, indent=2), encoding="utf8")
            print(
                row["id"],
                row.get("error") or row.get("reason"),
                row["seconds"],
                row["tools"],
                flush=True,
            )
            if args.live and row.get("error") == "rate_limit":
                await asyncio.sleep(20)
    write_report(target, report, cases)
    print(json.dumps(report["summary"], indent=2), target, target.with_suffix(".html"))


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="Use configured Groq account (billable)"
    )
    parser.add_argument("--limit", type=int, choices=range(1, 41), default=40)
    asyncio.run(run(parser.parse_args()))
