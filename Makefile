# Standard entry points: make setup | dev | test | lint | deploy.
.PHONY: setup dev test lint deploy

# The accessibility test drives the app in Playwright's Chromium. On CI (GitHub Actions
# sets CI=true) its system libraries are installed too; GitHub's machines don't have them.
PLAYWRIGHT_DEPS := $(if $(CI),--with-deps,)

setup:
	uv sync
	uv run playwright install $(PLAYWRIGHT_DEPS) chromium

dev:
	uv run streamlit run src/roofsense/app.py

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run pyright src

deploy:
	@echo "not deployed yet"
