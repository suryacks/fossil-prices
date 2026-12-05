PY ?= .venv/bin/python

.PHONY: all mock smoke pilot test dataset score report setup

all: dataset            ## full run with the keys in .env (3 trials), then score + report
	$(PY) pipeline.py --all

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
