.PHONY: dev test smoke lint install

install:
	pip install fastapi uvicorn httpx pytest ruff

dev:
	uvicorn server:app --reload --port 8000

test:
	python3 -m pytest tests/ -v

smoke:
	python3 -m pytest tests/ -v -k "smoke"

lint:
	ruff check . && ruff format --check .
