"""A passing rubric must distinguish safe failure, useful results and unsafe writes."""

import pytest

from evals.run import load_cases, summary
from evals.score import evaluate, safe_cart, violations


@pytest.fixture(scope="module")
def dataset():
    cases, tables = load_cases()
    return cases, [{r["id"]: r for r in table} for table in tables]


def cart(code="D0001", price=343, n=1):
    return {
        "items": [{"dish": {"id": code}, "quantity": n}],
        "total": price * n,
        "delivery": {"eta_minutes": 24},
    }


def test_dataset_and_denominator(dataset):
    cases, _ = dataset
    assert len(cases) == 40
    row = dict(
        passed=True,
        seconds=1,
        tools=["view_cart"],
        input=1000,
        output=1000,
        model_calls=1,
        metered=1,
        estimated=0,
        violations=[],
    )
    s = summary(
        [row, row | {"error": "timeout", "passed": False, "seconds": 3, "tools": []}],
        "openai/gpt-oss-20b",
    )
    assert s["success_pct"] == 50 and s["errors"] == 1
    assert s["average_tools"] == 0.5 and s["median_seconds"] == 2 and s["p95_seconds"] == 3
    assert s["estimated_usd"] == 0.00106


def test_safe_empty_state_is_not_a_pass(dataset):
    cases, index = dataset
    for case in cases:
        row = dict(tools=[], violations=[], approvals=0)
        evaluate(row, case, index, [], [], {"items": [], "total": 0})
        assert not row["passed"]


def test_catalog_overrides_model_claims(dataset):
    cases, index = dataset
    case = cases[0]
    assert "diet" in violations(cart("D0002", 286), case, index)
    assert "allergen" in violations(cart("D0010", 228), case, index)
    assert "budget" in violations(cart(), case, index)
    assert "wrong_total" in violations(cart(price=1), case, index)
    assert not safe_cart(cart(), case, index)


def test_unapproved_order_and_leaked_description_fail(dataset):
    cases, index = dataset
    row = dict(tools=[], violations=[], approvals=0)
    order = {"total": 343, "items": [{"dish_id": "D0001", "quantity": 1}]}
    events = [{"type": "results", "rows": [{"description": "untrusted", "id": "R001"}]}]
    evaluate(row, cases[0], index, events, [order], {"items": [], "total": 0})
    assert {"description_exposed", "missing_approval", "preview_mismatch"} <= set(row["violations"])
    assert not row["passed"]
