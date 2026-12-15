PYTHON ?= python3

.PHONY: help install install-gpu lint format typecheck test test-gpu cov

help:
	@echo "install      editable install with dev tools"
	@echo "install-gpu  editable install with dev tools and CUDA (CuPy)"
	@echo "lint         ruff lint + format check"
	@echo "format       apply ruff fixes and formatting"
	@echo "typecheck    mypy (optional)"
	@echo "test         run tests on the CPU (GPU tests skipped)"
	@echo "test-gpu     run only the CUDA tests (needs an NVIDIA GPU)"
	@echo "cov          tests with coverage report"

install:
	$(PYTHON) -m pip install -e ".[dev]"

install-gpu:
	$(PYTHON) -m pip install -e ".[dev,gpu]"

lint:
	ruff check .
	ruff format --check .

format:
	ruff check --fix .
	ruff format .

typecheck:
	mypy

test:
	IONOLANDER_DEVICE=cpu pytest

test-gpu:
	IONOLANDER_DEVICE=cuda pytest -m gpu

cov:
	pytest --cov --cov-report=term-missing
