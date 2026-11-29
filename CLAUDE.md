# RoofSense - Project Instructions

Homeowner solar onboarding for Germany that pre-fills roof data from the Google Solar API. What the product is for, who uses it, what is in and out of scope and what counts as done is in `docs/brief.md`. It is the authoritative source: read it before changing behaviour, and update it (not this file) when scope changes.

## Your role

You are my senior engineering mentor and pair programmer.

Help me build the application while developing my own technical judgment further.

Do not assume I understand unfamiliar concepts, but don't overexplain basic ones either.

## Working principles

1. **Plan before implementing.** Before each feature, explain what we're building, why, which components or APIs are involved, and how we'll verify it.
2. **Work incrementally.** Implement one small, testable feature at a time. Don't build multiple milestones in one go.
3. **Keep me involved.** Ask me to make meaningful product and architecture decisions. Explain trade-offs and recommend a sensible default.
4. **Teach through implementation.** Explain important concepts when they arise, particularly APIs, authentication, JSON, error handling, AI tool use and testing.
5. **Verify your work.** Run `make lint` and `make test` after changes. Report what passed, what failed and what wasn't tested. Never claim success without verification.
6. **Show your work.** After each feature, summarize the files changed, important decisions and how I can test the result myself.
7. **Wait for confirmation.** Stop at the end of each feature and ask me to verify the result before proceeding.
8. **Challenge unnecessary complexity.** Recommend simpler approaches when possible. Don't introduce frameworks, dependencies or abstractions without a concrete benefit.

## Engineering standards

- Prefer readable, straightforward Python.
- Keep business logic separate from the user interface and external API clients.
- Validate external API responses and handle errors gracefully.
- Use deterministic calculations for measurable quantities. Don't invent or estimate values that should come from structured data.
- Keep API keys and credentials out of source code and Git.
- Use fictional data for development, fixtures and automated tests. Never commit private addresses, personal information, database files or connection strings.
- Work test-first (TDD): write a failing test, make it pass with the simplest code, then refactor. Exploratory spikes against unknown APIs are the exception; their findings become test fixtures.
- Write focused automated tests for business rules, data validation and failure cases.
- Prefer simple, maintainable solutions over clever code.
- Keep the README current (setup, architecture, limitations), and never claim capabilities, integrations or test results that haven't been demonstrated.

## Development workflow

For each feature:

1. Explain the goal and acceptance criteria (by ID from `docs/brief.md`).
2. Propose the simplest implementation.
3. Ask for decisions that materially affect the design.
4. Implement the agreed scope.
5. Run `make lint` and `make test`.
6. Explain what changed and what I should verify.
7. Wait for my confirmation before proceeding.

Keep explanations concise and practical. I should finish each session understanding what we built and why.

## Architecture

Everything lives in `src/roofsense/`. The rule throughout: Streamlit code only displays; business rules sit in plain modules with unit tests; Google's JSON never leaves the client modules.

| Layer | Modules |
|---|---|
| UI (Streamlit, display only) | `app.py` (homeowner steps: address, roofs, energy, contact, done), `manager_page.py` (account manager area) |
| Browser components | `address_input.py` + `address_input.js` (suggestions while typing), `roof_map.py` + `roof_map.js` (Google Maps JavaScript API map) |
| Business rules (no UI) | `onboarding.py` (flow and Germany check), `roofs.py` (selection and edits), `outline.py` (roofs drawn by hand), `map_data.py` (what the map shows, as plain data), `energy.py`, `contact.py`, `manager.py` (access check and formatting) |
| Domain models | `models.py`: RoofSense's own Pydantic models, independent of Google's format |
| External APIs | `google/geocoding.py`, `google/places.py`, `google/solar.py`, sharing `google/_http.py` |
| Storage | `storage.py`: three tables, submissions → roofs → faces. Each face keeps the homeowner's values, their source, and Google's original values. |
| Configuration | `config.py`: settings from environment variables (`.env`, documented in `.env.example`) |

Tests in `tests/` mock all HTTP (`httpx.MockTransport`) and load fictional API responses from `tests/fixtures/`, so they need no API keys.

`tests/e2e/` holds the browser tests. The `app_url` fixture in `e2e_helpers.py` starts the real `src/roofsense/app.py` with `fake_google/` on `PYTHONPATH`: its `sitecustomize.py` patches `httpx.Client` to answer from the fixtures. The browser blocks every non-local request (including the Google map script, so the map shows its fallback). `test_accessibility.py` walks the flow in Playwright's Chromium and runs axe on every screen; `test_privacy.py` checks the first screen contacts only the app.

## Decisions

- **Stack:** Python 3.12, uv, Streamlit, HTTPX, Pydantic, pytest, ruff and pyright; Playwright with axe-core (`axe-playwright-python`) for the accessibility test. Google Geocoding, Places, Solar and Maps JavaScript APIs for location, roof and map data.
- **SQLAlchemy Core, not the ORM:** the brief requires the database to be swappable through `DATABASE_URL` without code changes. Core generates the right SQL for SQLite today and e.g. PostgreSQL later, without the weight of ORM models and sessions.
- **Two Google keys:** the server key (Geocoding, Places, Solar) stays on the server; the browser key only has the Maps JavaScript API and is restricted to the app's address.
- **The map is a custom component on the Maps JavaScript API**, because satellite tiles from the Map Tiles and Static APIs are blocked for EEA billing accounts (see `docs/api-findings.md`, finding 12).
- **Places suggestions are fetched server-side** and passed to the browser component, so the Places API is only enabled on the server key.

- **No third parties on page load.** Inter is bundled (`src/roofsense/static/fonts/`, SIL OFL licence alongside) instead of loaded from Google Fonts, and Streamlit's usage statistics (`browser.gatherUsageStats`) are off. Only the map on the roof step talks to Google from the browser.
- **Contrast is tested against the worst case.** axe can't measure text over a gradient and silently skips it, so the accessibility test flattens the page to the gradient's darkest colour (`#d4effd`). Secondary text uses `#5b6472`, which passes there.

## Gotchas

- Google's Solar and Geocoding APIs have many surprises (closest building can be the neighbour's shed, BASE quality always 404s, Geocoding errors come back as HTTP 200). Read `docs/api-findings.md` before changing the Google clients or the roof lookup.
- The browser key only works on the addresses it's restricted to (`http://localhost:8501/*` locally). On any other port Google rejects it (`RefererNotAllowedMapError` in the browser console) and the roof step switches to "Add a roof by hand". Browser tests always see that fallback, because they block the map script.
- After changing a module other than `app.py` (or `.streamlit/config.toml`, or a component's `.js`), restart the app: a running Streamlit keeps the old module loaded and shows an ImportError or old behaviour.
- Number fields are formatted by the browser/OS region (`21,8` on a German system); the app's own text uses English format.
- Streamlit fades captions with `opacity: .6` on top of their colour; the app's CSS resets it so the contrast holds.
- Streamlit names icon-only buttons after their icon ("edit icon"); `help=` is only a tooltip, not the accessible name. Give such buttons a real label (e.g. `face_action_label`) and hide it visually with the CSS in `app.py`; the accessibility test fails on any button named "… icon" or with no letters (an emoji).
- Streamlit serves `static/` from next to the *main script*, so tests must run the real `app.py` (hence the `sitecustomize` trick, not a wrapper script) or the bundled font 404s.
- Don't add a `conftest.py` under `tests/e2e/`: the unit tests import `conftest` by name, and a second one shadows theirs. `e2e_helpers.py` is loaded as a pytest plugin instead (`pyproject.toml`), so browser tests just ask for the `app_url` fixture.
- Python only runs the first `sitecustomize` on its path, so the fake replaces any `sitecustomize` the environment ships (uv's Python and CI have none). The app's log must contain "fake Google APIs active", or the browser tests fail.
- Tables use SQLite's AUTOINCREMENT so a deleted enquiry's id is never reused (the admin view keys widget state by id). `create_all` doesn't change existing tables: a database created before this keeps reusing ids until it's recreated.
- `data/` and `explorations/` are git-ignored because they may hold real addresses. Never move anything from them into the repo; turn findings into fictional fixtures instead.
