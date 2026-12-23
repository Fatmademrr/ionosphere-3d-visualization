PYTHON ?= python3

.PHONY: help install install-gpu install-metal lint format typecheck test test-gpu test-metal cov

help:
	@echo "install      editable install with dev tools"
	@echo "install-gpu  editable install with dev tools and CUDA (CuPy)"
	@echo "install-metal editable install with dev tools and Metal (MLX, Apple silicon)"
	@echo "lint         ruff lint + format check"
	@echo "format       apply ruff fixes and formatting"
	@echo "typecheck    mypy (optional)"
	@echo "test         run tests on the CPU (GPU tests skipped)"
	@echo "test-gpu     run only the CUDA tests (needs an NVIDIA GPU)"
	@echo "test-metal   run only the Metal tests (needs an Apple silicon Mac)"
	@echo "cov          tests with coverage report"

install:
	$(PYTHON) -m pip install -e ".[dev]"

install-gpu:
	$(PYTHON) -m pip install -e ".[dev,gpu]"

install-metal:
	$(PYTHON) -m pip install -e ".[dev,metal]"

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

test-metal:
	IONOLANDER_DEVICE=metal pytest -m metal

cov:
	pytest --cov --cov-report=term-missing
