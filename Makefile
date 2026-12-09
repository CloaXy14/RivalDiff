.PHONY: dev lint test golden diagram replay-record measure

dev:
	@trap 'kill 0' EXIT; \
	(cd backend && uv run uvicorn app.main:app --reload --port 8000) & \
	(cd frontend && npm run dev) & \
	wait

lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && npm run lint

test:
	cd backend && uv run pytest
	cd frontend && npm run test

golden:
	cd backend && uv run pytest tests/golden

diagram:
	@if [ -f scripts/export_diagram.sh ]; then \
		bash scripts/export_diagram.sh; \
	else \
		echo "scripts/export_diagram.sh not present yet (scheduled for Phase 8)."; \
	fi

replay-record:
	@if [ -f scripts/record_replay.py ]; then \
		cd backend && uv run python ../scripts/record_replay.py; \
	else \
		echo "scripts/record_replay.py not present yet (scheduled for Phase 5)."; \
	fi

measure:
	@if [ -f scripts/measure_runs.py ]; then \
		cd backend && uv run python ../scripts/measure_runs.py --scenarios s1 s2 s3 --repeats 5 --stances canonical; \
	else \
		echo "scripts/measure_runs.py not present yet (scheduled for Phase 8)."; \
	fi
