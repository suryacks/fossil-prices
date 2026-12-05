# Price table schema ("Fossil Prices"), as of 2026-12-05

One file per product: `catalog/prices/<slug>.json`. Snapshots in `catalog/snapshots/<slug>/`:
`current.html` + `current.txt` (official page today) and `wayback_<YYYYMMDDhhmmss>.html/.txt` per archived snapshot used.

```json
{
  "product": "Spotify",
  "slug": "spotify",
  "category": "streaming | productivity_storage | software_tools",
  "aliases": ["Spotify", "Spotify Premium"],
  "domains": ["spotify.com"],
  "pricing_url": "https://www.spotify.com/us/premium/",
  "as_of": "2026-12-05",
  "current": {
    "snapshot_html": "catalog/snapshots/spotify/current.html",
    "snapshot_txt": "catalog/snapshots/spotify/current.txt",
    "fetched_at": "2026-12-05T17:30:00Z",
    "fetch_method": "curl | jina-reader | help-page",
    "source_url": "the exact URL fetched (official domain)",
    "plans": [
      {"plan": "Premium Individual", "plan_aliases": ["Individual"], "period": "month",
       "price_usd": 12.99, "seats": 1, "with_ads": false,
       "verified": true, "evidence": "verbatim string from current.txt, e.g. '$12.99 / month'"}
    ]
  },
  "history": [
    {"plan": "Premium Individual", "period": "month", "price_usd": 10.99,
     "first_seen": "2023-08-01", "last_seen": "2024-05-30",
     "wayback_urls": ["https://web.archive.org/web/20230801000000/https://www.spotify.com/us/premium/"],
     "snapshot_txt": "catalog/snapshots/spotify/wayback_20230801000000.txt",
     "evidence": "verbatim string from that snapshot text",
     "verified": true}
  ],
  "notes": "promos, ad tiers, regional quirks, anything unverified"
}
```

Rules
- `period`: "month" or "year" (the billing period as sold). Annual plans: record the yearly price with period "year"; do not divide.
- Plan names: use the official name; put common short names in `plan_aliases` (e.g. "Family", "Duo", "Basic with ads").
- CURRENT: every consumer plan x billing period on the official US page today. `verified: true` only if `evidence` appears verbatim in current.txt.
- HISTORY: prices for the same plans that differ from today's, from Wayback Machine snapshots of the official US pricing page (or official help page), 2022-01 onward.
  CDX: `http://web.archive.org/cdx/search/cdx?url=<url>&output=json&from=2022&collapse=timestamp:6&filter=statuscode:200`
  (one snapshot per month; fetch with the `id_` suffix for raw page: `https://web.archive.org/web/<ts>id_/<url>`).
  Group consecutive snapshots with the same price into one entry with first_seen/last_seen = snapshot dates (YYYY-MM-DD).
  Record only prices that DIFFER from the current price of that plan+period; one entry per distinct (plan, period, price).
  Sample enough snapshots (e.g. every 3-6 months, then bisect around changes) to bracket each change.
- Also include historical entries for plans that no longer exist (e.g. "Basic (no ads)" retired) with `"retired": true`.
- Never invent a price. If you know of a price change but cannot find it in a saved snapshot, omit it or set verified false with a note.
- Prices in USD for a US visitor, before tax.
