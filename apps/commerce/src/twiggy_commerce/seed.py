"""Fetch and import the official v1 catalog without extracting arbitrary ZIP entries."""

import argparse
import asyncio
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from .db import Settings, make_engine
from .models import Dish, Restaurant
from .schemas import DishInfo, RestaurantInfo

URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
SHA256 = "c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f"
DEFAULT_ZIP = Path(".local/twiggy_genie_v1.zip")


class RestaurantRow(RestaurantInfo):
    # Import only. This field can contain malicious instructions.
    description: str


def fetch_archive(path: Path) -> bytes:
    cached = path.is_file()
    if cached:
        data = path.read_bytes()
    else:
        with urlopen(URL, timeout=45) as response:
            data = response.read(5_000_000)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError(f"Unexpected v1 dataset checksum for {path}. Verify the source ZIP.")
    if not cached:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return data


def read_rows(archive: ZipFile, table: str, fmt: str) -> list[dict]:
    text = archive.read(f"twiggy_genie_v1/{table}.{fmt}").decode("utf-8-sig")
    if fmt == "json":
        return json.loads(text)
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    if table == "dishes":
        for row in rows:
            row["allergens"] = row["allergens"].split(";") if row["allergens"] else []
    return rows


def read_catalog(data: bytes, fmt: str) -> tuple[list[dict], list[dict]]:
    with ZipFile(io.BytesIO(data)) as archive:
        restaurants = [
            RestaurantRow.model_validate(row).model_dump()
            for row in read_rows(archive, "restaurants", fmt)
        ]
        dishes = [
            DishInfo.model_validate(row).model_dump() for row in read_rows(archive, "dishes", fmt)
        ]

    counts = Counter(d["restaurant_id"] for d in dishes)
    if len(restaurants) != 120 or counts != {r["id"]: 25 for r in restaurants}:
        raise ValueError("Expected 120 restaurants with 25 dishes each")
    if len(dishes) != 3000 or len({d["id"] for d in dishes}) != 3000:
        raise ValueError("Expected 3,000 unique dishes")
    return restaurants, dishes


async def seed_catalog(conn: AsyncConnection, restaurants: list[dict], dishes: list[dict]) -> None:
    for table, rows in [(Restaurant.__table__, restaurants), (Dish.__table__, dishes)]:
        stmt = insert(table)
        changes = {c.name: stmt.excluded[c.name] for c in table.columns if not c.primary_key}
        await conn.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=changes), rows)


async def run(path: Path, fmt: str) -> None:
    restaurants, dishes = read_catalog(fetch_archive(path), fmt)
    engine = make_engine(Settings())
    try:
        async with engine.begin() as conn:
            await seed_catalog(conn, restaurants, dishes)
    finally:
        await engine.dispose()
    print(f"Seeded {len(restaurants)} restaurants and {len(dishes)} dishes from {fmt.upper()}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, default=DEFAULT_ZIP, help="v1 ZIP cache path")
    parser.add_argument("--format", choices=["json", "csv"], default="json")
    args = parser.parse_args()
    asyncio.run(run(args.zip, args.format))


if __name__ == "__main__":
    main()
