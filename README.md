# Temu API

<p align="center">
  <a href="https://www.scrapingbee.com/">
    <img src="REPLACE_WITH_SCREENSHOT_URL" alt="temu-api" />
  </a>
</p>

[![checks](https://github.com/ScrapingBee/temu-api/workflows/checks/badge.svg)](https://github.com/ScrapingBee/temu-api/actions)
[![license](https://img.shields.io/github/license/ScrapingBee/temu-api.svg)](LICENSE)

This repo is a small [Temu API](https://www.scrapingbee.com/scrapers/temu-api/) client in Python and Node, written around a budget of ten [ScrapingBee](https://www.scrapingbee.com/) credits. That is enough to read the priced deals on Temu's home page, name the products behind them, and download the category tree, all without an account. It is also enough to learn where Temu stops answering logged out visitors.

Everything below was measured on 2026-12-23.

| Spend | Buys | Command |
|---|---|---|
| 1 credit | 5 home page deals with price, list price, units sold and rating | `temu_client.py deals` |
| 1 credit | name and description of one product, from its numeric id | `temu_client.py product <id>` |
| 1 credit | 727 categories with ids, parents and URLs | `temu_client.py categories` |
| 3 credits | three price samples stored in SQLite | `temu_deal_tracker.py --samples 3` |

```bash
pip install requests beautifulsoup4
export SCRAPINGBEE_API_KEY=your_key
python examples/temu_client.py deals --csv deals.csv
```

## Before spending anything: robots.txt

Temu's `robots.txt` has a short group for general clients and long ones for named crawlers. The group that applies to an unnamed client reads, in full:

```
User-agent: *
Allow: /.well-known/
```

Search and AI crawlers such as Googlebot get a list of closed paths instead. A few of them:

```
DisAllow: /shopping_cart.html
DisAllow: /bgt_orders.html
DisAllow: /bgn_verification.html
DisAllow: /m/
DisAllow: /k/
```

The scripts request three kinds of URL: the home page, `/c.html` and `/-g-<id>.html`. None of them is on either list. Cart, order, profile and verification pages are never requested.

## Credit 1: priced deals from the home page

The home page is server rendered, and its deals strip arrives in the first HTML response. JavaScript rendering is not needed. One card, trimmed:

```html
<div class="goods-container" role="group" aria-label="">
  <a href="/attendance/lightning-deals-us-73277-7-a-psurl.html">Portable Tyre Inflator with Digital Pressure Gauge...</a>
  <div data-tooltip="goodContainer-606264763511426"
       data-tooltip-title="Portable Tyre Inflator with Digital Pressure Gauge...">
    <div data-type="price"><span>$</span><span>13</span><span>.97</span></div>
    <div data-type="marketPrice"><span>Original price $106.34</span></div>
    <div data-type="saleTips"><span aria-hidden="true">6.3K+</span><span aria-hidden="true">sold</span></div>
  </div>
  <div>-83% limited time</div>
  <div role="img" aria-label="4.8 out of five stars"></div>
</div>
```

Class names on the page are hashed (`_382YgpSF`, `_2de9ERAH`), so the parser ignores them. It relies on `data-tooltip`, `data-type` and `aria-label`, which describe the content.

`python examples/temu_client.py deals` prints one object per card:

```json
{
  "goods_id": "606264763511426",
  "title": "Portable Tyre Inflator with Digital Pressure Gauge, Car Tyre Pump, 180PSI, ...",
  "price": 13.97,
  "original_price": 106.34,
  "price_text": "$13.97",
  "sold": "6.3K+",
  "rating": 4.8,
  "discount": "-83%",
  "is_ad": true,
  "image": "https://img.kwcdn.com/product/fancy/fba64f41-5dc2-4b58-a6a4-210d3f012acf.jpg",
  "url": "https://www.temu.com/-g-606264763511426.html",
  "storefront": "Temu"
}
```

Three details to know before you store this:

- **The discount label is not arithmetic.** 13.97 against 106.34 is 87% off, while the card says 83%. Keep both and compute your own.
- **`is_ad` marks sponsored cards.** Temu prints `AD` on the image, and a price study should probably exclude those rows.
- **`country_code=us` does not guarantee the US shop.** Some US requests came back titled `Temu Canada`. The `storefront` field keeps that title, so prices in different dollars do not get mixed.

### The same request with extract_rules

If you would rather receive JSON than parse HTML, ScrapingBee's [extraction rules](https://www.scrapingbee.com/documentation/data-extraction/) read the same attributes, still for 1 credit:

```python
import json, os, requests

rules = {
    "deals": {
        "selector": '[data-tooltip^="goodContainer-"]',
        "type": "list",
        "output": {
            "id": {"selector": '[data-tooltip^="FlashL-GoodsImage-"]', "output": "@data-tooltip"},
            "title": {"selector": '[data-tooltip^="FlashL-GoodsImage-"]', "output": "@data-tooltip-title"},
            "price": "[data-type=price]",
            "was": "[data-type=marketPrice] [aria-hidden=true]",
        },
    }
}
r = requests.get(
    "https://app.scrapingbee.com/api/v1/",
    headers={"Authorization": f"Bearer {os.environ['SCRAPINGBEE_API_KEY']}"},
    params={"url": "https://www.temu.com/", "render_js": "false",
            "country_code": "us", "extract_rules": json.dumps(rules)},
    timeout=60,
)
print(r.json()["deals"][0])
```

```
{'id': 'FlashL-GoodsImage-606264763511426-0', 'title': 'Portable Tyre Inflator with ...', 'price': '$ 13 .97', 'was': '$106.34'}
```

The price is split across three `span` elements, so remove the spaces before converting it. An empty `deals` list means the response had no cards and the request should be repeated.

## Credit 2: a product name from an id

A Temu product URL ends in `-g-<goods id>.html`. The words in front are optional: `/-g-606264763511426.html` resolves on its own. The HTML that comes back for 1 credit carries Open Graph tags and nothing else worth parsing:

```html
<meta property="og:title" content="portable tyre inflator digital pressure gauge car tyre pump - Temu"/>
<meta property="og:type" content="product"/>
```

That works for turning ids from an old export back into names, or for checking which product an id refers to. The price, the reviews and the SKU table are absent from this HTML, and there is no `Product` JSON-LD block either.

## Credit 3: the category tree

`/c.html` is the public "Shop All Categories" page. Its state object holds two levels, 33 top categories and 694 below them:

```json
{"opt1Info": {"optId1": 28, "optName": "Women's Clothing", "jumpUrl": "/c/womens-clothing-o4-28.html"},
 "opt2Infos": [{"optId1": 28, "optId2": 31, "optName": "Women's Dresses", "jumpUrl": "/c/womens-dresses-o4-31.html"}]}
```

The client finds `window.rawData` in the page and decodes from the first brace with `json.JSONDecoder().raw_decode`, which stops at the end of the object without needing a regex for it:

```python
start = html.index("{", html.index("window.rawData"))
state, _ = json.JSONDecoder().raw_decode(html, start)
groups = state["store"]["allCategoryPageData"]["categoryInfos"]
```

```
id,name,parent_id,parent,url
28,Women's Clothing,,,https://www.temu.com/c/womens-clothing-o4-28.html
31,Women's Dresses,28,Women's Clothing,https://www.temu.com/c/womens-dresses-o4-31.html
```

The Node version reads the links instead of the state object and filters by a word:

```bash
node examples/temu_categories.js dresses
```

```
{"id":31,"name":"Women's Dresses","url":"https://www.temu.com/c/womens-dresses-o4-31.html"}
{"id":592,"name":"Curve Dresses","url":"https://www.temu.com/c/curve-dresses-o4-592.html"}
{"id":1084,"name":"Girls' Dresses","url":"https://www.temu.com/c/girls-dresses-o4-1084.html"}
{"id":1917,"name":"Baby Dresses","url":"https://www.temu.com/c/baby-dresses-o4-1917.html"}
4 of 726 categories, 1 credit
```

## The other seven credits: a price history

The strip shows five products at a time and changes, so a useful dataset comes from repeating the 1 credit request. `temu_deal_tracker.py` stores every sample in SQLite and compares each price with the last one seen for that product in the same storefront:

```bash
python examples/temu_deal_tracker.py --db temu.sqlite --samples 3
```

```
1  606264763511426     $13.97  new         Portable Tyre Inflator with Digital Pressure Gauge,
1  607691648898118     $19.89  new         ELHIVE Reading Pillow for Bed, 3pcs Adjustable Wedge
...
3  606636395610650     $16.96  same        21V Cordless Impact Wrench Combo Kit, 1/2" Brushless
5 products in temu.sqlite, 3 credits used
```

Back to back samples return the same five products, as they did here. A run about a minute later had swapped one of them. Space the runs out with cron. When a price moves, the `same` column reads `was 13.97`. To print what is stored for one product, without a request, use `--history 606264763511426`.

## What a Temu scraper API cannot read logged out

We tried each page type on several tiers. Temu answers almost everything with HTTP 200, so the result column describes the page body.

| Page | Tier (credits) | Result |
|---|---|---|
| Home, US | classic, no JS (1) | **deals in 14 of 15 requests** |
| Home, US | premium, no JS (10) | Canadian home page, no cards |
| Home, US | classic + JS (5), premium + JS (25) | verification page |
| Home, US | stealth (75) | 30 cards once, no cards in 3 other completed requests |
| `/c.html` | classic, no JS (1) | **full tree in 6 of 6 requests** |
| `/-g-<id>.html` | classic, no JS (1) | **name and description in 9 of 9 requests** |
| `/-g-<id>.html` | stealth (75) | page shell with an `api_biz_error` in its state, no price, 4 of 4 |
| One category, `/c/womens-dresses-o4-31.html` | classic, no JS (1) | title only, no products |
| Same category | classic + JS (5), premium + JS (25) | redirect to `/login.html` |
| `/search_result.html?search_key=...` | premium + JS (25) | redirect to `/login.html` |
| `/channel/best-sellers.html` | classic + JS (5), premium + JS (25) | redirect to `/login.html` |

Paying more did not help. The 1 credit tier was both the cheapest and the most dependable one, because Temu puts the public data in the first response and its scripts are what send the visitor to a login or a check.

So per product prices, review text, SKU variants, search results and category listings are outside this repo. ScrapingBee's terms prohibit scraping with login credentials, and nothing here signs in, reuses a session or answers a verification prompt. Temu changes often, so rerun the table before you design around it. A short sample from one day is evidence, not a guarantee.

Regional shops are less predictable. `/uk` with `country_code=gb` returned deals in 2 of 9 requests, and the rest were a page of about 2.9 KB holding only a script. The client has a `--storefront uk` option for it, makes up to five attempts, then exits with an error. UK cards carried no list price, so `original_price` is `null` there.

## Telling a real page from an empty one

A challenge page and a home page with no products both arrive as HTTP 200 and are billed. `TemuClient.fetch` therefore takes a test for the data itself:

```python
html = self.fetch(f"{BASE}/{storefront}", lambda h: "goodContainer-" in h)
```

| Page | Marker |
|---|---|
| Home | `goodContainer-` |
| Product | `property="og:type" content="product"` |
| Categories | `"allCategoryPageData"` |

If the marker is missing, the client waits and repeats the request up to five times, then raises `NoData`. A ScrapingBee HTTP 500 is not billed and goes through the same loop. The running total comes from the `spb-cost` response header, so the number printed at the end is what you were charged.

## Temu API documentation: the official one

Temu runs an official API, for a different job. The [Temu Partner Platform](https://partner.temu.com/documentation) publishes a Partner Guide, a Developer Guide and an API Reference, with separate US, EU and global sites. It has its own sign up, and it links to the Seller Center. The search box suggests `temu.local.goods.v3.add`, an operation name that points at adding goods to a shop.

| You want to | Use |
|---|---|
| Integrate with your own Temu shop | the Partner Platform |
| Watch public deals or map the category tree | this repo |

The guides load after the page does, and their text did not render in our logged out requests. We have not tested the official endpoints, so check scopes and limits there.

## Files

| File | Job |
|---|---|
| [`examples/temu_client.py`](examples/temu_client.py) | `TemuClient`, the `Deal`, `Product` and `Category` dataclasses, CSV and JSON export |
| [`examples/temu_deal_tracker.py`](examples/temu_deal_tracker.py) | SQLite price history |
| [`examples/temu_categories.js`](examples/temu_categories.js) | category search in Node 18+, no dependencies |

The client also works as a module:

```python
import os
from temu_client import TemuClient

temu = TemuClient(os.environ["SCRAPINGBEE_API_KEY"])
for deal in temu.deals():
    if not deal.is_ad:
        print(deal.goods_id, deal.price_text, temu.product(deal.goods_id).title)
print(temu.credits, "credits")
```

## Related ScrapingBee pages

- [Web scraping API documentation](https://www.scrapingbee.com/documentation/) and [pricing](https://www.scrapingbee.com/pricing/)
- Marketplaces: [AliExpress](https://www.scrapingbee.com/scrapers/aliexpress-api/), [Alibaba](https://www.scrapingbee.com/scrapers/alibaba-api/), [Shein](https://www.scrapingbee.com/scrapers/shein-scraper-api/), [Taobao](https://www.scrapingbee.com/scrapers/taobao-api/), [Etsy](https://www.scrapingbee.com/scrapers/etsy-api/), [Vinted](https://www.scrapingbee.com/scrapers/vinted-api/)

## FAQ

### Is there a Temu developer API?

Yes, on the Temu Partner Platform, which has a developer guide, an API reference and its own sign up. This repo is not affiliated with it. It reads public web pages.

### Where is the Temu API documentation?

The official documentation is at `partner.temu.com/documentation`, with US and EU versions on their own subdomains. For the client in this repo, this README is the documentation.

### What does a Temu scraper API cost to run?

Each request in this repo costs 1 ScrapingBee credit, including the ones that come back empty. New accounts get 1,000 free credits.

### Can I get Temu prices by product id?

Not from the public product page: it returned a name and description but no price in every test. Prices come from the home page deals, so you can only track products that appear there.

### Can I scrape Temu reviews or search results?

Not with this code. Search redirected to the login page, and product pages came back without reviews. We do not scrape behind a login.

### Do I need a headless browser?

No. Every script sends `render_js=false`, and turning JavaScript on made the results worse.

## License

MIT. See [LICENSE](LICENSE).
