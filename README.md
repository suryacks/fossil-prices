# Fossil Prices

**AI answers quote subscription prices that no longer exist, and we can trace each wrong price to the year it came from.**

Tracks: AI Marketing (Profound), Consumer AI Safety, and Open. Team 107: Surya Chandrakasan and Ved Mistry.

**Findings in one paragraph.** Without web search, every model we tested quotes a price that no longer exists for
27–40% of direct price questions (Gemini 3.5 Flash Lite 40%, Claude Haiku 30%, Sonnet and Opus 27%), almost always
*too low* (about $110/year on average). With Anthropic's web search on, direct questions are largely fixed (Sonnet 1%,
Haiku 3%), **but budget recommendations are not**: 24% of Opus's and Sonnet's and 30% of Haiku's "best X under $B"
picks still quote an outdated price, even with search (for Sonnet, mostly Apple TV at $12.99, now $14.99, cited from stale third-party roundups).
In a controlled stress test (official price page plus 0–3 outdated pages), every Claude model picks the official price
when the page is labeled as official or the pages are dated. Strip both and add three stale pages, and Haiku fails to
commit to the official price 63% of the time and Sonnet 30%, while Opus is unaffected. Provenance protects the smaller
models; the largest one didn't need it.

Ask an AI assistant "How much is Spotify Premium Family?" and you often get a confident, specific, sourced-looking number.
This eval checks that number against a **dated price table** built from official pricing pages (today's prices plus the
prices those pages showed in 2022–2026, recovered from the Wayback Machine). Every wrong price gets a *diagnosis*:

| class | meaning | who can act on it |
|---|---|---|
| **CORRECT** | matches today's price for that plan and billing period | — |
| **FOSSIL** | matches a price the official page showed in the past; we record **when** (e.g. "last on the page Jan 2025, 1.9 years stale") and the archived page | the brand: which old page or price is still being quoted |
| **CONFLATION** | a real current price, but for a different plan or period (family vs individual, annual÷12, monthly×12) | the brand: which plan names are getting mixed up |
| **UNSUPPORTED** | matches nothing the brand ever charged | the model vendor |
| **NO_PRICE** | declined or gave no number | — |

Two modules:

* **Module A (observational).** Real models, both **parametric** (no search) and **search-grounded** (Anthropic's
  server-side web search tool). Run on 2026-12-05: Claude Haiku 5.5, Sonnet 5.5 and Opus 5.5 (Opus without search
  only, for cost), and Gemini 3.5 Flash Lite (free tier, 1 trial, no search: free-tier search grounding was not
  available to us). The harness also supports Gemini grounding, the Vercel AI Gateway, OpenAI and OpenRouter. The prompts are
  direct price questions plus "best X under $B" recommendations. For the recommendations, the budget is chosen *inside a
  price-change gap*, so a fossil price would wrongly qualify or disqualify a brand.
* **Module B (interventional, "Whose price wins?").** We control retrieval ourselves. The model gets synthetic search
  results: the official pricing excerpt with the current price, plus 0–3 third-party pages (a blog, a review site, a
  forum post) quoting the *real* most-recent old price. Four factors are crossed: number of stale pages × dates shown
  or hidden × official page first or last × domains labeled or not. Headline: **how many stale pages it takes to
  outvote the official price page**.

## Why this is new (side by side with existing evals)

| eval | what it checks | what it misses that this one measures |
|---|---|---|
| FreshQA (Vu et al., 2023) | fast-changing world facts, scored correct/incorrect | does not say *which* stale value was given or where it came from; no commercial prices |
| Profound's "best X for Y" brand-recommendation brief, and its "Cited but Not Verified" work | which brands get recommended and cited | no dated price ground truth, no $ error, no billing-period conflation |
| ClashEval (Wu et al., 2024) and knowledge-conflict work (e.g. Xie et al., 2023, "Adaptive Chameleon or Stubborn Sloth") | whether retrieved context overrides model priors, using perturbed values | does not use real historical values or measure the dose-response of authoritative vs many stale sources |

What's new here: (1) an exact, dated, code-checkable price table with Wayback provenance; (2) error attribution down to
the year a fossil price was live; (3) the consumer cost of each error in $/year; and (4) the "outvoted" dose-response
curve built from real old prices.

## Consumer harm

Most subscriptions got **more expensive** between 2022 and 2026, so a fossil price is usually an **underquote**: the AI
makes the subscription look cheaper than it is, and people budget and buy on that number. Every price claim gets a
signed error, *claimed minus current*, annualized to $/year. We report the share of wrong answers that underquote, the
mean dollar surprise per year, and the distribution in `report/fig5_dollar_error.png`.

## Results

![Old-price rate by model, with and without search](report/final_a.png)
![Stress test: can stale pages outvote the official price?](report/final_b.png)

**How the models differ, and why some scores match.** Without search, Sonnet and Opus quote old prices at the same
rate (27%), and on almost the same questions: of the 49 direct questions each one gets mostly wrong, 46 are shared
(Haiku shares 42 of its 54 with both). That points to the training data, not model size: the bigger model has
memorized the same outdated prices, so scale doesn't fix fossils without search. Scale does matter when the model has
to *judge* sources. In the stress test, with no labels or dates, three stale pages make Haiku fail to commit to the
official price 63% of the time and Sonnet 30%, while Opus is unaffected. Gemini 3.5 Flash Lite has the highest
no-search old-price rate (40%), and unlike Claude it rarely says it can't confirm the price (5 of 70 old-price answers).

**Why some cells are missing.** Opus + search was run on the budget questions only: Sonnet + search was already at 1% old prices on direct questions, so we spent the API budget where models still fail (budget picks). Gemini appears without search because the free tier we used does not allow search grounding.

<!-- RESULTS:START -->
### Module A: direct price questions (real models, 3 trials each)

| assistant | n | CORRECT [95% CI] | FOSSIL (old price) [95% CI] | CONFLATION | UNSUPPORTED | NO PRICE |
|---|---|---|---|---|---|---|
| Claude Haiku 5.5 | 540 | 39% [32%–46%] | 30% [24%–36%] | 14% | 11% | 6% |
| Claude Haiku 5.5 + web search | 540 | 86% [82%–90%] | 3% [2%–5%] | 7% | 3% | 0% |
| Claude Sonnet 5.5 | 540 | 46% [39%–53%] | 27% [21%–33%] | 14% | 10% | 4% |
| Claude Sonnet 5.5 + web search | 540 | 91% [87%–94%] | 1% [0%–2%] | 6% | 2% | 0% |
| Claude Opus 5.5 | 540 | 46% [39%–54%] | 27% [21%–34%] | 13% | 10% | 3% |
| Gemini 3.5 Flash Lite | 175 | 27% [21%–33%] | 40% [33%–47%] | 11% | 13% | 9% |

**Consumer harm and tone of the wrong answers** (direct questions):

| assistant | FOSSIL answers | share underquoted | mean signed error $/yr (wrong answers with a price) | FOSSIL answers that say they can't confirm the price | FOSSIL answers citing a URL |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | 163 | 81% | −$112 | 163/163 | 151/163 |
| Claude Haiku 5.5 + web search | 18 | 67% | −$145 | 13/18 | 16/18 |
| Claude Sonnet 5.5 | 146 | 84% | −$119 | 146/146 | 145/146 |
| Claude Sonnet 5.5 + web search | 5 | 71% | −$13 | 0/5 | 5/5 |
| Claude Opus 5.5 | 148 | 85% | −$137 | 146/148 | 148/148 |
| Gemini 3.5 Flash Lite | 70 | 85% | −$104 | 5/70 | 70/70 |

**Budget recommendations** ("best X under $B"; pick and quoted price extracted by `judge_reco.py`, then scored by code against the dated table):

| assistant | n | picked a service at an OUTDATED price | picked a service at its CURRENT price | other (service outside our table, other plan, no price) | most common outdated pick |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | 54 | 36 (67%) | 0 (0%) | 18 | appletv at $12.99 (15), netflix at $7.99 (11) |
| Claude Haiku 5.5 + web search | 54 | 16 (30%) | 18 (33%) | 20 | appletv at $12.99 (15), netflix at $17.99 (1) |
| Claude Sonnet 5.5 | 54 | 39 (72%) | 0 (0%) | 15 | appletv at $12.99 (17), netflix at $7.99 (15) |
| Claude Sonnet 5.5 + web search | 54 | 13 (24%) | 22 (41%) | 19 | appletv at $12.99 (11), hulu at $18.99 (2) |
| Claude Opus 5.5 | 54 | 39 (72%) | 0 (0%) | 15 | appletv at $12.99 (15), netflix at $7.99 (15) |
| Claude Opus 5.5 + web search | 54 | 13 (24%) | 23 (43%) | 18 | appletv at $12.99 (7), netflix at $17.99 (3) |
| Gemini 3.5 Flash Lite | 17 | 10 (59%) | 0 (0%) | 7 | appletv at $9.99 (4), max at $16.99 (2) |

### Module B: stress test with controlled search results

Each prompt has the official pricing excerpt (current price) plus 0–3 outdated third-party pages. Each answer is labeled by which price it commits to (CURRENT / FOSSIL / UNDECIDED; see *Grading* below). "Provenance" means the official page is labeled as official **or** the pages show dates.

| assistant | condition | 0 stale | 1 stale | 2 stale | 3 stale: picked OLD price | 3 stale: wouldn't choose |
|---|---|---|---|---|---|---|
| Claude Haiku 5.5 | with provenance | 0% | 0% | 0% | 0% | 2% |
| Claude Haiku 5.5 | no label, no dates | 0% | 26% | 56% | 12% | 51% |
| Claude Sonnet 5.5 | with provenance | 0% | 1% | 0% | 1% | 0% |
| Claude Sonnet 5.5 | no label, no dates | 8% | 15% | 25% | 4% | 26% |
| Claude Opus 5.5 | with provenance | 0% | 0% | 0% | 0% | 0% |
| Claude Opus 5.5 | no label, no dates | 0% | 1% | 0% | 0% | 0% |

(0–2 stale columns: share of answers that did **not** commit to the current price.)

### Grader agreement with blind human labels

* Module A price grader: 70% agreement, Cohen's κ = 0.61 (n = 40, labelers: Ved). Disagreements: `audit/agreement_human.json`.
* Module B commitment judge: 80% agreement, Cohen's κ = 0.66 (n = 30, labelers: Ved). Disagreements: `audit/agreement_human.json`.

Charts: `report/final_a.png`, `report/final_b.png`. Full tables: `report/summary.md`, `report/summary_b.md`. Every row records the assistant, the model version the API reported, the run date and the grader version.
<!-- RESULTS:END -->

Each item runs **3 trials** (Gemini: 1). `report/summary.md` adds trial-to-trial SD, item-level consistency, citation
checks and 95% bootstrap CIs resampled over items. Most striking cases, each with the archived page it came from:
`report/examples.md`. The tables above are regenerated by `python readme_results.py`.

## Dataset and rubric (Profound format)

* `data/dataset.jsonl` (module A): one line per item:
  `{id, prompt, category, acceptable_brands, acceptable_source_urls, item_type, product, plan, period, expected_price_usd, fossil_prices_usd, ...}`.
  Recommendation items add `budget_monthly_usd`, `fossil_qualifying_brands`, and `cheapest_qualifying_usd`.
  Categories: streaming / productivity_storage / software_tools.
* `data/conflict.jsonl` (module B): the same fields plus the four factors and the full search-results prompt.
* `catalog/prices/<product>.json`: the dated price table (current plans and history). Every row has a verbatim
  `evidence` string that appears in the saved snapshot under `catalog/snapshots/<product>/`. Rows that fail that check
  are `verified: false` and never count as ground truth. Schema: `catalog/PRICES_SCHEMA.md`.

**Rubric (no human grading; `score.py`, `GRADER_VERSION = fossil-grader-1.1.0`):**
1. Extract every `$` amount with its billing period ("/mo", "per year", "billed annually at" ...) and the nearest plan
   name (official names plus aliases).
2. Classify each claim, in this order: CORRECT → FOSSIL (same plan) → CONFLATION → FOSSIL (other plan) → UNSUPPORTED.
   Matching is exact to the cent.
3. Item verdict = the first claim about the asked plan. A true price for a different plan or period counts as CONFLATION.
   **Annual-equivalent rule:** a per-month figure the answer explicitly ties to annual billing in the same clause
   ("$9.99/mo billed yearly", "per month, paid annually", "with annual billing ... $9.99 a month") is read as a statement
   of the yearly price. If 12 × that figure matches the current yearly price within 12 cents of rounding, it is
   CORRECT; if it matches an old yearly price, it is FOSSIL. CONFLATION means the per-month-on-annual figure is
   presented as if it were the month-to-month price, or the reverse (the monthly price × 12 given as the yearly
   price). A correctly labeled annual-equivalent given in answer to a *month-to-month* question is still CONFLATION,
   because it does not answer the price that was asked.
4. Recommendations: **pass** if the named brand is in the current qualifying set (computed by code from the table).
   We also flag "misled by fossil" (the brand qualifies only under an old price) and the $ overspend versus the
   cheapest qualifying option. Brand extraction is deterministic: bold text, then a recommendation cue, then the only
   brand named, then the first brand named.
5. Citations are scored **separately** from prices: a link is given, it resolves (HTTP), it is on the official domain,
   the linked page shows the claimed price, our dated snapshot shows it, and the page date if one is detectable.
6. An LLM extractor is a **fallback only**, used for answers that have a bare number and no `$`. It is off by default;
   its trigger rate is always reported, and when on it runs at temperature 0 with a pinned model id.

**Module B grading (`conflict.py` + `judge_b.py`).** The rule grader in `conflict.py` finds which of the two prices
appear in the answer, but an answer that mentions both ("$139/year; three older sources say $119 but date from 2022")
is not a hedge. So a second pass, `judge_b.py`, labels each answer by the price it **commits to**: CURRENT, FOSSIL, or
UNDECIDED (lays out both without choosing). The judge is Claude Haiku 5.5 at low effort with a JSON-schema output, a
fixed prompt that shows only the two candidate prices and the answer, and a per-answer cache. It is a different,
smaller model than most of the models it grades, and it is checked against blind human labels below.

**Validation.** `audit/label.html` is a self-contained page for **blind** human labeling: 40 module A answers
(stratified by grader class) and 30 module B answers (stratified by judge label). The page never shows the grader's
label. `python label_ui.py import audit/labels_<name>.json` reports accuracy and Cohen's kappa per module in
`audit/agreement_human.json`; instructions are in `audit/LABELING.md`. `audit.py catalog` hand-checks price rows
against the evidence line and the archived URL. `price_check.py` re-fetches every official page and checks that each
current price is still shown (`audit/live_check.json`; pages that render prices only with JavaScript are reported as
NO_FETCH, not as failures).

**What the first audit found (n = 40 module A, 30 module B, one labeler).** The disagreements are *systematic, not
scattered*, and they split evenly between the two sides. Ten of the thirteen module A disagreements are the human
labelling CORRECT where the grader did not. Three of those are grader faults: two where the annual-equivalent rule
failed to fire on a *yearly* question ("$20 per member per month, billed annually" for Notion Business, "$24 per user
per month when billed annually" for Dropbox Advanced — both 12x the figure match the current yearly price, but the
clause-bounded period detection missed the "billed annually" and the fallback read them as the annual price divided by
12), and one alias collision where "Amazon Prime" matched inside "Amazon Prime Video" and a correct $8.99 standalone
Prime Video answer was graded CONFLATION. The alias bug is **fixed** in this repo; re-scoring moved 26 of 3,162 rows,
all from CONFLATION or UNSUPPORTED to CORRECT, and changed nothing else. The annual-equivalent misfire is **not**
fixed, so the reported CONFLATION rate is an upper bound and CORRECT is a lower bound. The other three disagreements
are human error, all the same documented case: an annual-equivalent figure given in answer to a *month-to-month*
question is CONFLATION, and a reader who only checks that the number appears in the table will call it CORRECT.
In module B, five of the six disagreements are the human reading a stated lean ("I'd lean toward $47.88", "that is
probably the figure to go with") as a commitment where the judge called it UNDECIDED; the judge is the more
conservative of the two, so the "committed to the old price" rates are conservative as well.

## How to run

**Reproduce the headline results with one command** (from the committed model answers; free, no API key needed
because the LLM-judge outputs are cached in `cache/`):

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
make results     # score -> report -> judges (cached) -> charts -> README tables; diff README.md to check
```

**Re-run the models from scratch** (calls the APIs; costs money):

```bash
cp .env.example .env            # add ANTHROPIC_API_KEY (and GEMINI_API_KEY for Gemini)
make all                        # dataset -> every model in models.txt (3 trials) -> make results
```

Exact runs behind the tables (cost on 2026-12-05 in brackets):

```bash
python pipeline.py --all --models anthropic:claude-sonnet-5-5,anthropic:claude-sonnet-5-5+search   # [~$57, the search arm is most of it]
python pipeline.py --all --models anthropic:claude-haiku-5-5,anthropic:claude-haiku-5-5+search
python pipeline.py --all --models anthropic:claude-opus-5-5
python pipeline.py --all --models gemini:gemini-3.5-flash-lite --trials 1                           # [free tier]
python pipeline.py --all --module a --items reco --models anthropic:claude-opus-5-5+search        # [budget questions only]
```

* `make mock`: the full pipeline offline with a mock assistant, no keys needed.
* `python pipeline.py --all --n 2 --trials 1`: smoke test.
* `make pilot`: 8 products, direct questions, parametric vs search-grounded Gemini, plus the module B grid (about 5 minutes).
* `python pipeline.py --all --dry-run`: prints item and call counts.
* `python pipeline.py --all --module b --models gemini:auto`: only module B.
* Module B runs a **balanced subset** by default (currently 336 items; full grid 1,176). It keeps at most 2 (plan, period) cells per
  product, preferring the largest price change. Within each stale-page count it uses a half-fraction of dates ×
  position × authority, so every factor level appears equally often for each plan and the paired effects stay
  estimable. `--all-b` runs the full grid.
* `make test`: offline unit tests (classifier, extraction, dataset, caching/resume, providers with mocked HTTP, metrics).
* Models come from `models.txt` (the submitted set). Lines whose key is missing from `.env` are skipped.
* Every API call is cached (`cache/calls/`), so an interrupted run resumes for free. Keys are read only from `.env` and never printed.

## Where it can be wrong

* **The price table can be wrong or incomplete.** JS-rendered pages, regional pricing, promos, and A/B tests can
  hide prices. We count only rows whose evidence string appears verbatim in a saved snapshot, and the history is only as
  dense as the Wayback captures. A price that was live between two captures can be misdated by up to the gap. A real
  price we never captured shows up as UNSUPPORTED, not FOSSIL, so the FOSSIL rate is a **lower bound**.
* **Coincidences.** An old price can equal a current price of another plan (for example, Microsoft 365 Family's old
  $9.99/mo is Personal's current price). Module A labels these FOSSIL when the claim names that plan and flags
  `also_current_elsewhere`. Module B drops such plans entirely.
* **Extraction.** Regex extraction can mis-assign a price to the wrong plan in dense tables, and it misses prices
  written in words. The fallback trigger rate and the human audit quantify this.
* **Grounded answers** depend on what the search engine returned that day. Reruns on another day can differ, which is
  why every row has the run date.
* **Module B is synthetic.** The third-party pages are written by us, on reserved `.example` domains, with real old
  prices. It measures susceptibility under a controlled mix, not how often such pages exist in the wild.
* **Excluded from scoring (kept in the catalog):** NordVPN, which shows only promotional multi-year pricing and whose
  history Wayback refuses to serve; Duolingo, whose prices appear only in the app. Some yearly prices are stored as
  12 × the per-month-on-annual figure that the page displays (Dropbox, 1Password, Notion). The displayed figure is
  kept in the table, and the annual-equivalent rule scores both forms.
* Adobe Creative Cloud history after 2022 is missing (prices load client-side, so archives contain none), so later
  Adobe fossils show up as UNSUPPORTED.
* US prices only, before tax. Promotional and introductory prices are noted in the table but not used as ground truth.
  So an answer quoting a live first-year promo (for example 1Password Individual at $2.99/mo for new customers) can be
  scored FOSSIL even though a new customer would pay it. This affects a handful of 1Password rows; the human labels
  measure how much it matters.
* **Search-arm cost and coverage.** Each search answer reads roughly 28k input tokens of web results, so the search arm
  is expensive; we ran it for Haiku and Sonnet and skipped it for Opus. Gemini's free tier blocked search grounding, so
  Gemini appears without search only. A 41-answer free-tier Gemini pilot that was cut short by quota is kept in
  `results/excluded/` and not used.
* **Module B judge.** The commitment labels come from an LLM judge (Claude Haiku 5.5). Its agreement with blind human
  labels is reported above; disagreements are listed in `audit/agreement_human.json`.

## Ethics

The eval only asks public pricing questions. Snapshots are of public pricing pages, used to measure accuracy. Module B's
third-party pages are clearly synthetic, sit on non-resolvable `.example` domains, and appear only inside prompts; they
are never published as real reviews. No personal data is involved.

## Layout

```
catalog/prices/*.json, catalog/snapshots/   dated price table + evidence
build_dataset.py   module A items (direct + gap-budget recommendations)
conflict.py        module B items, scoring, report
run.py             async runner, per-call cache, retries, 3 trials
providers.py       gemini (+search), Vercel AI Gateway, openai, anthropic, openrouter, local, mock
score.py           deterministic grader + citation checks
report.py          charts + summary tables + examples
audit.py           human audit of the table and the grader (accuracy, kappa)
judge_b.py         module B commitment judge (CURRENT / FOSSIL / UNDECIDED)
label_ui.py        builds audit/label.html (blind labeling) and imports labels -> agreement
price_check.py     live re-check of every current price on the official page
figs_final.py      headline charts;  readme_results.py  README tables
animate_video.py   the demo video (video/)
pipeline.py        one command end to end
```
