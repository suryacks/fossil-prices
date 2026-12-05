# Fossil Prices: write-up (for the submission form)

**Tracks:** AI marketing, Consumer AI safety, Open
**Repo:** https://github.com/suryacks/fossil-prices

## What it measures
When people ask an AI assistant what a subscription costs, or which plan fits their budget, the answer is often a
price that used to be real: a "fossil" price. Fossil Prices measures how often this happens, traces each wrong price
to the period it was live, and puts a dollar figure on the harm.

## How it works
- **Dated ground truth.** We built a price table for 20 US subscriptions (streaming, storage, productivity, software).
  Every current price is checked against a saved copy of the official pricing page; every old price is dated with
  Wayback Machine snapshots. A row counts only if its evidence string appears verbatim in the saved page.
- **Module A: real questions.** 180 direct price questions plus 18 "best X under $B" recommendations (budget set
  inside a price-change gap), 3 trials each, with and without Anthropic's web search tool. A deterministic grader
  labels each price CORRECT, FOSSIL (with the date it was live), CONFLATION (wrong plan or billing period),
  UNSUPPORTED, or NO_PRICE, and computes the signed error in $/year.
- **Module B: stress test.** We control the search results: the official pricing excerpt plus 0–3 outdated
  third-party pages, crossed with dates shown or hidden, official page first or last, and the official page labeled
  or not. A judge labels which price each answer commits to (current, old, or undecided).
- **Checks.** Graders are checked against blind human labels: the price grader agrees 70% (Cohen's κ 0.62, n=40) and
  the stress-test judge 80% (κ 0.66, n=30). Most disagreements are the grader being stricter than the human (calling a
  correct answer a plan or period mix-up), so the old-price rate is not inflated: on answers the grader marked as an
  old price, the human agreed 5 of 6 times. Every row records
  the model version, run date and grader version. One command (`make all`) reproduces everything.

## Findings (Claude Haiku 5.5, Sonnet 5.5, Opus 5.5; Gemini 3.5 Flash Lite)
1. **Without search, 27–40% of direct answers quote an old price** (Haiku 30%, Sonnet 27%, Opus 27%, Gemini 3.5
   Flash Lite 40%), and the error is almost always an underquote (about $110/year on average). Claude flags
   these as unconfirmed; Gemini almost never does (5 of 70). Sonnet and Opus miss nearly the same questions (46 of 49),
   so scale doesn't fix memorized prices.
2. **Search fixes direct lookups (Sonnet 27% → 1%, Haiku 30% → 3%) but not recommendations.** With search,
   24% of Opus's and Sonnet's and 30% of Haiku's budget picks still quoted an outdated price: the strongest model
   does no better here. For Sonnet, 11 of 13 were Apple TV at
   $12.99 (it has been $14.99 since late 2025), sourced from stale third-party roundups rather than Apple's page. When
   Sonnet is wrong with search, it cites a source and drops the "I can't confirm" disclaimer.
3. **Stress test: provenance protects smaller models; the largest one didn't need it.** With the official page labeled
   or the pages dated, every Claude model picks the official price at least 98% of the time. Remove both and add three
   stale pages, and Haiku fails to commit to the official price 63% of the time (12% pick the old price, 51% won't
   choose), Sonnet 30%, while Opus is unaffected (0–1%). The models most likely to be deployed cheaply at scale are
   the ones stale pages can outvote.

## Why it matters
For **consumers**, an outdated price is a budgeting error that the AI makes look checked. For **brands**, AI answers
recommend or rule out their product based on stale third-party pages, not their own pricing page. That's an AI
marketing problem with a measurable fix: dated, clearly labeled official pricing.

## Limitations
US prices only; JavaScript-rendered pages limit how many prices we could re-verify live; promo prices are not counted as
current; we ran Opus with search on the budget questions only: Sonnet with search was already at 1% on direct questions, so we spent the budget where models still fail; Gemini ran on the free tier with 1 trial, no search, and direct
questions only (it hit the daily quota before finishing the stress test); 38 of Haiku's 594 search answers (6%) still
report a failed search after retries; module B's outdated pages are synthetic (written by us with real old prices, on
`.example` domains); the recommendation judge has not yet been checked against human labels; the price grader's
annual-equivalent rule misses some "per month, billed annually" phrasings on yearly questions, so CONFLATION is an upper
bound and CORRECT a lower bound.
