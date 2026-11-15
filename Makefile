.PHONY: setup check test lint run demo-cli eval
setup:
	cd backend && uv sync
	@if [ -f frontend/package.json ]; then cd frontend && npm install; fi
lint:
	cd backend && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
test:
	cd backend && uv run pytest
check: lint test
	@if [ -f frontend/package.json ]; then cd frontend && npm run build && npm test; fi
run:
	cd backend && uv run uvicorn aeops.api.main:create_app --factory --reload
demo-cli:
	cd backend && uv run aeops chat --repo tests/fixtures/demo_repo
eval:
	cd backend && uv run python ../eval/run.py
