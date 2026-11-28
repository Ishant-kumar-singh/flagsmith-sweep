# Flagsmith Sweep — demo & dev entrypoints.
# See README.md for the full story. `make demo` runs the whole loop from a
# clean machine (Phase 7). Phase 0 targets are minimal.

.PHONY: up down seed scan fix retire demo status

# --- self-hosted Flagsmith (Phase 0) ---
up:
	docker compose up -d --wait

down:
	docker compose down -v

seed:
	python seed/seed.py

# --- Sweep CLI (Phase 2+) ---
scan:
	python -m sweep.cli scan

fix:
	python -m sweep.cli fix

retire:
	python -m sweep.cli retire

# --- end-to-end local demo (uses a simulated GitHub remote) ---
demo:
	python scripts/demo.py
