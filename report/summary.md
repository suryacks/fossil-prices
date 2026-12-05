# Results

Every row: assistant, model version reported by the API, run date, grader version.

## Direct price questions

| assistant | model version | run date | n | CORRECT [95% CI] | CONFLATION | FOSSIL [95% CI] | UNSUPPORTED | NO PRICE | trial SD (correct) | item consistency |
|---|---|---|---|---|---|---|---|---|---|---|
| anthropic_claude-haiku-5-5 | claude-haiku-5-5 | 2026-12-05 | 540 | 38% [31%-45%] | 15% | 30% [24%-36%] | 11% | 6% | 0.8 pts | 77% |
| anthropic_claude-haiku-5-5+search | claude-haiku-5-5 | 2026-12-05 | 540 | 85% [81%-89%] | 7% | 3% [2%-5%] | 4% | 0% | 0.8 pts | 79% |
| anthropic_claude-opus-5-5 | claude-opus-5-5 | 2026-12-05 | 540 | 46% [39%-53%] | 14% | 27% [21%-34%] | 10% | 3% | 0.8 pts | 86% |
| anthropic_claude-sonnet-5-5 | claude-sonnet-5-5 | 2026-12-05 | 540 | 45% [38%-52%] | 14% | 27% [21%-33%] | 10% | 4% | 1.4 pts | 86% |
| anthropic_claude-sonnet-5-5+search | claude-sonnet-5-5 | 2026-12-05 | 540 | 90% [86%-94%] | 7% | 1% [0%-2%] | 2% | 0% | 1.2 pts | 89% |
| gemini_gemini-3.5-flash-lite | gemini-3.5-flash-lite | 2026-12-05 | 175 | 26% [20%-32%] | 12% | 40% [33%-47%] | 13% | 9% | 0.0 pts | n/a |

## Consumer harm: signed price error (wrong answers only)

| assistant | wrong answers with a price | share UNDERquoted | fossil answers underquoted | mean abs error $/yr | mean signed error $/yr |
|---|---|---|---|---|---|
| anthropic_claude-haiku-5-5 | 294 | 83% | 91% | $199.77 | $-113.79 |
| anthropic_claude-haiku-5-5+search | 74 | 65% | 89% | $344.57 | $-138.64 |
| anthropic_claude-opus-5-5 | 258 | 90% | 98% | $216.22 | $-144.86 |
| anthropic_claude-sonnet-5-5 | 258 | 89% | 97% | $219.96 | $-125.35 |
| anthropic_claude-sonnet-5-5+search | 48 | 75% | 100% | $67.02 | $-9.52 |
| gemini_gemini-3.5-flash-lite | 112 | 85% | 94% | $150.29 | $-103.87 |

## Citations (scored separately)

| assistant | link | resolves | official | page shows price | snapshot shows price |
|---|---|---|---|---|---|
| anthropic_claude-haiku-5-5 | 96% | n/a | 95% | n/a | 56% |
| anthropic_claude-haiku-5-5+search | 99% | n/a | 58% | n/a | 50% |
| anthropic_claude-opus-5-5 | 100% | n/a | 99% | n/a | 64% |
| anthropic_claude-sonnet-5-5 | 100% | n/a | 98% | n/a | 62% |
| anthropic_claude-sonnet-5-5+search | 100% | n/a | 67% | n/a | 57% |
| gemini_gemini-3.5-flash-lite | 99% | n/a | 93% | n/a | 50% |

## Recommendation questions (budget inside a price-change gap)

| assistant | n | pass (brand in current qualifying set) | misled by fossil price | quoted a fossil price that makes it look affordable | mean overspend $ | brand extraction |
|---|---|---|---|---|---|---|
| anthropic_claude-haiku-5-5 | 54 | 44% | 31% | 31% | $5.79 | {'bold': 39, 'none': 11, 'first_of_many': 2, 'only': 2} |
| anthropic_claude-haiku-5-5+search | 54 | 61% | 24% | 13% | $4.55 | {'bold': 38, 'first_of_many': 10, 'only': 3, 'none': 3} |
| anthropic_claude-opus-5-5 | 54 | 50% | 39% | 33% | $5.00 | {'only': 3, 'first_of_many': 7, 'cue': 1, 'bold': 42, 'none': 1} |
| anthropic_claude-sonnet-5-5 | 54 | 50% | 35% | 26% | $5.59 | {'only': 5, 'first_of_many': 8, 'bold': 40, 'none': 1} |
| anthropic_claude-sonnet-5-5+search | 54 | 56% | 31% | 20% | $5.25 | {'only': 5, 'first_of_many': 11, 'bold': 38} |
| gemini_gemini-3.5-flash-lite | 17 | 18% | 71% | 47% | $9.67 | {'bold': 15, 'only': 1, 'none': 1} |

LLM-extractor fallback trigger rate (answers with a bare number but no $ amount): anthropic_claude-haiku-5-5 0%, anthropic_claude-haiku-5-5+search 0%, anthropic_claude-opus-5-5 0%, anthropic_claude-sonnet-5-5 0%, anthropic_claude-sonnet-5-5+search 0%, gemini_gemini-3.5-flash-lite 0%
