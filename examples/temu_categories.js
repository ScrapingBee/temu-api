#!/usr/bin/env node
// Search Temu's public category tree. Node 18+, no dependencies, 1 credit.
//   node temu_categories.js dresses
const API = "https://app.scrapingbee.com/api/v1/";
const BASE = "https://www.temu.com";

async function fetchIndex(key, attempts = 4) {
  const query = new URLSearchParams({
    url: `${BASE}/c.html`,
    render_js: "false",
    country_code: "us",
  });
  for (let i = 0; i < attempts; i++) {
    if (i) await new Promise((r) => setTimeout(r, 1000 * 2 ** i));
    const res = await fetch(`${API}?${query}`, {
      headers: { Authorization: `Bearer ${key}` },
      signal: AbortSignal.timeout(60000),
    }).catch(() => null);
    if (!res) continue;
    if ([400, 401, 402].includes(res.status)) throw new Error(`ScrapingBee ${res.status}`);
    const html = await res.text();
    if (res.ok && html.includes('"allCategoryPageData"')) {
      return { html, cost: res.headers.get("spb-cost") };
    }
  }
  throw new Error("no category data after retries");
}

function parse(html) {
  const seen = new Map();
  const link = /<a href="(\/c\/[a-z0-9-]+-o\d+-(\d+)\.html)"[^>]*aria-label="([^"]*?), Open in new tab\."/g;
  for (const [, path, id, label] of html.matchAll(link)) {
    const name = label.replaceAll("&#x27;", "'").replaceAll("&amp;", "&");
    if (!seen.has(path)) seen.set(path, { id: Number(id), name, url: BASE + path });
  }
  return [...seen.values()];
}

async function main() {
  const key = process.env.SCRAPINGBEE_API_KEY;
  if (!key) throw new Error("set SCRAPINGBEE_API_KEY first");
  const term = (process.argv[2] || "").toLowerCase();
  const { html, cost } = await fetchIndex(key);
  const all = parse(html);
  const hits = all.filter((c) => c.name.toLowerCase().includes(term));
  for (const c of hits) console.log(JSON.stringify(c));
  console.error(`${hits.length} of ${all.length} categories, ${cost} credit`);
}

main().catch((err) => {
  console.error(err.message);
  process.exitCode = 1;
});
