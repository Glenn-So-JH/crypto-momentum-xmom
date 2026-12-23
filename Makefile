# Market-neutral crypto strategy: every number in the report comes from these commands.
PY := .venv/bin/python
.PHONY: setup data costs strategy placebo report forward test all

setup:            ## virtual environment and dependencies
	python3 -m venv .venv && $(PY) -m pip install -q -r requirements.txt

data:             ## public Binance archive, ~15 minutes, no account or keys
	$(PY) perp_fetch.py
	$(PY) perp_build.py

costs:            ## measure spreads and adverse selection from tick data, ~1 minute
	$(PY) microstructure.py

strategy:         ## the backtest, sensitivities and attribution, ~20 seconds
	$(PY) run_strategy.py

placebo:          ## 120 scrambled-signal runs, ~1 minute
	$(PY) run_strategy.py --placebo

report:           ## charts, web page and PDF
	$(PY) make_report.py

forward:          ## save today's target book and score every saved one
	$(PY) forward.py

test:
	$(PY) -m pytest tests -q

all: data costs strategy placebo report
