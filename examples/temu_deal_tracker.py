#!/usr/bin/env python3
"""Keep a price history of the deals on Temu's home page.

    python temu_deal_tracker.py --db temu.sqlite --samples 3
    python temu_deal_tracker.py --db temu.sqlite --history 606264763511426

Each sample is one home page read, normally 1 credit. Run it from cron: the
strip holds a handful of products and rotates, so coverage comes from
repetition. Prices are only compared within the same storefront.
"""
import argparse
import os
import sqlite3
import sys
from datetime import datetime, timezone

from temu_client import NoData, TemuClient

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    seen_at TEXT, storefront TEXT, goods_id TEXT, title TEXT, price REAL,
    original_price REAL, price_text TEXT, sold TEXT, rating REAL, is_ad INTEGER
)"""


def record(db: sqlite3.Connection, deal, seen_at: str) -> str:
    last = db.execute(
        "SELECT price FROM prices WHERE goods_id = ? AND storefront = ? "
        "ORDER BY seen_at DESC, rowid DESC LIMIT 1", (deal.goods_id, deal.storefront)).fetchone()
    db.execute("INSERT INTO prices VALUES (?,?,?,?,?,?,?,?,?,?)", (
        seen_at, deal.storefront, deal.goods_id, deal.title, deal.price,
        deal.original_price, deal.price_text, deal.sold, deal.rating, int(deal.is_ad)))
    if last is None:
        return "new"
    if last[0] is None or deal.price is None or last[0] == deal.price:
        return "same"
    return f"was {last[0]:.2f}"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Track Temu home page deals in SQLite")
    ap.add_argument("--db", default="temu.sqlite")
    ap.add_argument("--samples", type=int, default=1)
    ap.add_argument("--storefront", default="")
    ap.add_argument("--country", default="us")
    ap.add_argument("--history", metavar="GOODS_ID", help="print stored prices, no requests")
    args = ap.parse_args()

    db = sqlite3.connect(args.db)
    db.execute(SCHEMA)
    if args.history:
        for row in db.execute("SELECT seen_at, storefront, price_text, sold FROM prices "
                              "WHERE goods_id = ? ORDER BY seen_at", (args.history,)):
            print("  ".join(str(c) for c in row))
        return 0

    key = os.environ.get("SCRAPINGBEE_API_KEY")
    if not key:
        ap.error("set SCRAPINGBEE_API_KEY first")
    client = TemuClient(key, country_code=args.country)
    failed = 0
    for n in range(1, args.samples + 1):
        try:
            deals = client.deals(args.storefront)
        except NoData as exc:
            failed += 1
            print(f"sample {n}: {exc}", file=sys.stderr)
            continue
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for d in deals:
            status = record(db, d, now)
            print(f"{n}  {d.goods_id}  {d.price_text:>9}  {status:<10}  {d.title[:52]}")
        db.commit()
    total = db.execute("SELECT COUNT(DISTINCT goods_id) FROM prices").fetchone()[0]
    print(f"{total} products in {args.db}, {client.credits} credits used")
    return 1 if failed == args.samples else 0


if __name__ == "__main__":
    raise SystemExit(main())
