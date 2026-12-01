# Developed By Ernest Manamela
PYTHON ?= python3
COMPOSE ?= docker compose

.PHONY: setup test validate compile config compose check

setup:
	$(PYTHON) -m pip install -r requirements-dev.txt

test:
	$(PYTHON) -m pytest -q tests/conviflow

validate:
	$(PYTHON) scripts/validate_conviflow.py

compile:
	$(PYTHON) -m compileall -q conviflow main.py scripts/validate_conviflow.py

config:
	$(PYTHON) -m conviflow --config config/convi-flow.example.yaml --check-config

compose:
	$(COMPOSE) config --quiet

check: validate test compile config compose
	git diff --check
