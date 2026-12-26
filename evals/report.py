"""Build a local, offline report without recording credentials or raw transcripts."""

import json
from pathlib import Path


def write_report(target, report, cases):
    template = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    intents = {
        c["id"]: {"text": c["text"], "city": c["profile"]["city"], "checks": c["expect"]}
        for c in cases
    }
    rows = [{**r, **intents[r["id"]]} for r in report["cases"]]
    payload = json.dumps({**report, "cases": rows}, ensure_ascii=False).replace("<", r"\u003c")
    target.with_suffix(".html").write_text(template.replace("@@DATA@@", payload), encoding="utf8")
