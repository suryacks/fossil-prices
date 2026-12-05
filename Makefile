PY ?= .venv/bin/python

.PHONY: all results run judge mock smoke pilot test dataset score report setup

all: dataset run results  ## full live run of models.txt (needs keys in .env, costs money), then everything below

results:                ## headline results from the committed raw answers: no model calls when the judge caches are present
	$(PY) score.py
	$(PY) report.py
	$(MAKE) judge
	$(PY) figs_final.py
	$(PY) readme_results.py

run:                    ## call every model in models.txt (3 trials), modules A and B
	$(PY) pipeline.py --all

judge:                  ## LLM judges (Claude Haiku 5.5): module B commitment + budget-pick extraction; cached in cache/
	for f in results/scored_b/*.jsonl; do case $$f in *.judged.jsonl) ;; *) $(PY) judge_b.py $$f ;; esac; done
	$(PY) judge_reco.py

mock:                   ## offline end-to-end run, no keys
	$(PY) pipeline.py --all --mock

smoke:                  ## first 2 items, 1 trial, real keys
	$(PY) pipeline.py --all --n 2 --trials 1

pilot:                  ## 8 products x direct questions x parametric vs search-grounded Gemini
	$(PY) pipeline.py --pilot

dataset:
	$(PY) build_dataset.py

score:
	$(PY) score.py

report:
	$(PY) report.py

test:
	$(PY) -m pytest -q tests

setup:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
