UV ?= uv
PROFILE ?= smoke
SEED ?= 20260816
ABLATION_SEEDS ?= --seed 20260812 --seed 20260813 --seed 20260814 --seed 20260815 --seed 20260816
RUN ?=
CANDIDATE ?=

.PHONY: help doctor setup fetch-data audit-baseline baseline test test-numerical test-coupling benchmark smoke optimize verify ablations report demo live-challenge reproduce clean-room-test frontend-build frontend-test frontend-e2e license-audit citation-audit

help:
	@echo "Concordia-Lite targets: doctor setup fetch-data audit-baseline baseline test benchmark smoke optimize verify ablations report demo reproduce"

doctor:
	$(UV) run concordia doctor

setup:
	$(UV) sync --extra dev --frozen
	npm --prefix frontend ci

fetch-data:
	$(UV) run concordia fetch-data

audit-baseline:
	$(UV) run concordia audit-baseline

baseline:
	$(UV) run concordia baseline

test:
	$(UV) run pytest

test-numerical:
	$(UV) run pytest -m numerical

test-coupling:
	$(UV) run pytest -m coupling

license-audit:
	$(UV) run python scripts/audit_dependency_licenses.py

citation-audit:
	$(UV)x --from cffconvert==2.0.0 cffconvert --validate -i CITATION.cff

benchmark:
	$(UV) run concordia benchmark --seed $(SEED)

smoke:
	$(UV) run concordia optimize --profile smoke --seed $(SEED)

optimize:
	$(UV) run concordia optimize --profile $(PROFILE) --seed $(SEED)

verify:
	$(UV) run concordia verify --run $(RUN) --candidate $(CANDIDATE)

ablations:
	$(UV) run concordia ablations --profile $(PROFILE) $(ABLATION_SEEDS)

report:
	$(UV) run concordia report --run $(RUN)

frontend-build:
	npm --prefix frontend run build

frontend-test:
	npm --prefix frontend test

frontend-e2e: frontend-build
	npm --prefix frontend exec -- playwright install chromium
	npm --prefix frontend run test:e2e

demo: frontend-build
	$(UV) run concordia demo --run $(RUN)

live-challenge:
	$(UV) run concordia live-challenge --seed $(SEED)

reproduce:
	$(UV) sync --extra dev --frozen
	npm --prefix frontend ci
	$(UV) run ruff format --check .
	$(UV) run ruff check .
	$(UV) run mypy src/concordia
	$(UV) run python scripts/audit_dependency_licenses.py
	$(UV)x --from cffconvert==2.0.0 cffconvert --validate -i CITATION.cff
	$(UV) run pytest
	$(UV) run concordia benchmark --seed $(SEED)
	npm --prefix frontend test
	npm --prefix frontend run build
	npm --prefix frontend exec -- playwright install chromium
	npm --prefix frontend run test:e2e

clean-room-test:
	$(UV) run concordia clean-room-test
