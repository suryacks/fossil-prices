# Results

Every row: assistant, model version reported by the API, run date, grader version.

## Direct price questions

| assistant | model version | run date | n | CORRECT [95% CI] | CONFLATION | FOSSIL [95% CI] | UNSUPPORTED | NO PRICE | trial SD (correct) | item consistency |
|---|---|---|---|---|---|---|---|---|---|---|
| anthropic_claude-sonnet-5-5 | claude-sonnet-5-5 | 2026-12-05 | 540 | 45% [38%-52%] | 14% | 27% [21%-33%] | 10% | 4% | 1.4 pts | 86% |
| anthropic_claude-sonnet-5-5+search | claude-sonnet-5-5 | 2026-12-05 | 540 | 90% [86%-94%] | 7% | 1% [0%-2%] | 2% | 0% | 1.2 pts | 89% |
| gemini_gemini-2.5-flash | gemini-3.5-flash-lite | 2026-12-05 | 41 | 20% [7%-32%] | 7% | 59% [44%-73%] | 10% | 5% | 0.0 pts | n/a |

## Consumer harm: signed price error (wrong answers only)

| assistant | wrong answers with a price | share UNDERquoted | fossil answers underquoted | mean abs error $/yr | mean signed error $/yr |
|---|---|---|---|---|---|
| anthropic_claude-sonnet-5-5 | 258 | 89% | 97% | $219.96 | $-125.35 |
| anthropic_claude-sonnet-5-5+search | 48 | 75% | 100% | $67.02 | $-9.52 |
| gemini_gemini-2.5-flash | 30 | 87% | 96% | $64.60 | $-19.66 |

## Citations (scored separately)

| assistant | link | resolves | official | page shows price | snapshot shows price |
|---|---|---|---|---|---|
| anthropic_claude-sonnet-5-5 | 100% | 80% | 98% | 35% | 62% |
| anthropic_claude-sonnet-5-5+search | 100% | 95% | 67% | 88% | 57% |
| gemini_gemini-2.5-flash | 100% | 68% | 95% | 12% | 49% |

## Recommendation questions (budget inside a price-change gap)

| assistant | n | pass (brand in current qualifying set) | misled by fossil price | quoted a fossil price that makes it look affordable | mean overspend $ | brand extraction |
|---|---|---|---|---|---|---|
| anthropic_claude-sonnet-5-5 | 54 | 50% | 35% | 26% | $5.59 | {'only': 5, 'first_of_many': 8, 'bold': 40, 'none': 1} |
| anthropic_claude-sonnet-5-5+search | 54 | 56% | 31% | 20% | $5.25 | {'only': 5, 'first_of_many': 11, 'bold': 38} |

LLM-extractor fallback trigger rate (answers with a bare number but no $ amount): anthropic_claude-sonnet-5-5 0%, anthropic_claude-sonnet-5-5+search 0%, gemini_gemini-2.5-flash 0%
