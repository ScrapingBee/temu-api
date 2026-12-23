#!/usr/bin/env python3
"""Read Temu's public, logged out pages through ScrapingBee.

    python temu_client.py deals [--storefront uk] [--csv deals.csv]
    python temu_client.py product 606264763511426 [more ids or URLs]
    python temu_client.py categories [--csv categories.csv]

Every request uses render_js=false on the classic proxies, 1 credit each.
Needs: pip install requests beautifulsoup4, and SCRAPINGBEE_API_KEY set.
"""
import argparse
import csv
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass
from typing import Callable, List, Optional

import requests
from bs4 import BeautifulSoup

API = "https://app.scrapingbee.com/api/v1/"
BASE = "https://www.temu.com"


class NoData(RuntimeError):
    """Temu answered, but never with a page that holds the data we want."""


@dataclass
class Deal:
    goods_id: str
    title: str
    price: Optional[float]
    original_price: Optional[float]
    price_text: str
    sold: Optional[str]
    rating: Optional[float]
    discount: Optional[str]
    is_ad: bool
    image: Optional[str]
    url: str
    storefront: str


@dataclass
class Product:
    goods_id: str
    title: str
    description: str
    url: str


@dataclass
class Category:
    id: int
    name: str
    parent_id: Optional[int]
    parent: Optional[str]
    url: str


def to_number(text: Optional[str]) -> Optional[float]:
    """'$1,013.97' -> 1013.97. Dot decimal storefronts only (US, UK)."""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", text or "")
    return float(m.group().replace(",", "")) if m else None


class TemuClient:
    def __init__(self, api_key: str, country_code: str = "us", attempts: int = 5):
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {api_key}"
        self.country_code = country_code
        self.attempts = attempts
        self.credits = 0

    def fetch(self, url: str, has_data: Callable[[str], bool]) -> str:
        """Return the first response that passes has_data.

        Temu sends HTTP 200 for its challenge page and for home pages with no
        products, so the status code alone proves nothing.
        """
        last = "no attempt made"
        for attempt in range(self.attempts):
            if attempt:
                time.sleep(min(2 ** attempt, 10))
            try:
                r = self.session.get(API, params={
                    "url": url,
                    "render_js": "false",
                    "country_code": self.country_code,
                }, timeout=60)
            except requests.RequestException as exc:
                last = type(exc).__name__
                continue
            self.credits += int(r.headers.get("spb-cost", 0))
            if r.status_code in (400, 401, 402):
                raise RuntimeError(f"ScrapingBee {r.status_code}: {r.text[:200]}")
            html = r.content.decode("utf-8", "replace")
            if r.status_code == 200 and has_data(html):
                return html
            last = f"HTTP {r.status_code}, {len(html)} characters, data marker missing"
        raise NoData(f"{url}: {last} after {self.attempts} attempts")

    def deals(self, storefront: str = "") -> List[Deal]:
        html = self.fetch(f"{BASE}/{storefront}", lambda h: "goodContainer-" in h)
        soup = BeautifulSoup(html, "html.parser")
        shop = soup.title.get_text().split("|")[0].strip() if soup.title else ""
        rows = {}
        for box in soup.select('[data-tooltip^="goodContainer-"]'):
            goods_id = box["data-tooltip"].split("-", 1)[1]
            card = box.find_parent(attrs={"role": "group"}) or box
            price = card.select_one('[data-type="price"]')
            market = card.select_one('[data-type="marketPrice"]')
            sold = card.select_one('[data-type="saleTips"] [aria-hidden="true"]')
            stars = card.select_one('[aria-label*="out of five stars"]')
            image = card.select_one('img[src*="img.kwcdn.com/product"]')
            off = card.find(string=re.compile(r"-\d+%"))
            price_text = price.get_text() if price else ""
            rows[goods_id] = Deal(
                goods_id=goods_id,
                title=box.get("data-tooltip-title", ""),
                price=to_number(price_text),
                original_price=to_number(market.get_text(" ")) if market else None,
                price_text=price_text,
                sold=sold.get_text() if sold else None,
                rating=to_number(stars["aria-label"]) if stars else None,
                discount=re.search(r"-\d+%", off).group() if off else None,
                is_ad=card.find(string="AD") is not None,
                image=image["src"].split("?")[0] if image else None,
                url=f"{BASE}/-g-{goods_id}.html",
                storefront=shop,
            )
        return list(rows.values())

    def product(self, id_or_url: str) -> Product:
        m = re.search(r"(?:-g-)?(\d{9,})(?:\.html)?", id_or_url)
        if not m:
            raise ValueError(f"no Temu goods id in {id_or_url!r}")
        url = f"{BASE}/-g-{m.group(1)}.html"
        html = self.fetch(url, lambda h: 'property="og:type" content="product"' in h)
        soup = BeautifulSoup(html, "html.parser")

        def meta(prop: str) -> str:
            tag = soup.find("meta", property=prop)
            return " ".join(tag["content"].split()) if tag else ""

        title = re.sub(r"\s*- Temu$", "", meta("og:title"))
        return Product(m.group(1), title, meta("og:description"), url)

    def categories(self) -> List[Category]:
        html = self.fetch(f"{BASE}/c.html", lambda h: '"allCategoryPageData"' in h)
        start = html.index("{", html.index("window.rawData"))
        state, _ = json.JSONDecoder().raw_decode(html, start)
        out = []
        for group in state["store"]["allCategoryPageData"]["categoryInfos"]:
            top = group["opt1Info"]
            out.append(Category(top["optId1"], top["optName"], None, None, BASE + top["jumpUrl"]))
            for sub in group.get("opt2Infos") or []:
                out.append(Category(sub["optId2"], sub["optName"], top["optId1"],
                                    top["optName"], BASE + sub["jumpUrl"]))
        return out


def export(rows: list, csv_path: Optional[str]) -> None:
    dicts = [asdict(r) for r in rows]
    if csv_path and dicts:
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(dicts[0]))
            writer.writeheader()
            writer.writerows(dicts)
        print(f"wrote {len(dicts)} rows to {csv_path}", file=sys.stderr)
    else:
        print(json.dumps(dicts, ensure_ascii=False, indent=2))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Temu public pages through ScrapingBee")
    ap.add_argument("--country", default="us", help="ScrapingBee country_code (default us)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("deals", help="home page deal cards")
    p.add_argument("--storefront", default="", help="path of a regional shop, for example uk")
    p.add_argument("--csv")
    p = sub.add_parser("product", help="name and description for goods ids")
    p.add_argument("ids", nargs="+")
    p.add_argument("--csv")
    p = sub.add_parser("categories", help="the public category tree")
    p.add_argument("--csv")
    args = ap.parse_args()

    key = os.environ.get("SCRAPINGBEE_API_KEY")
    if not key:
        ap.error("set SCRAPINGBEE_API_KEY first")
    client = TemuClient(key, country_code=args.country)
    try:
        if args.cmd == "deals":
            rows = client.deals(args.storefront)
        elif args.cmd == "product":
            rows = [client.product(i) for i in args.ids]
        else:
            rows = client.categories()
        export(rows, args.csv)
    except (RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        print(f"credits used: {client.credits}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
