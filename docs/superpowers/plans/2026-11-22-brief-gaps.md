# Gaps between the brief and the code

Found on 2026-11-22 while writing `docs/brief.md`. Each item is a separate piece of work. Delete an item once it is done.

## Intended but missing or incomplete

1. **Accessibility (AC14), what the automated test can't cover.** `tests/e2e/test_accessibility.py` checks 13 screens and states with axe. Still open:
   - The draw-a-roof dialog is not covered (only map clicks open it), nor the live map.
   - After closing a dialog with Esc, focus usually returns to the button that opened it, but about one time in five (seen in automated runs) a Streamlit rerun leaves it on the page body, so keyboard users start again from the top (WCAG 2.4.3). Streamlit has no API to set focus; check newer Streamlit versions.
   - Keyboard use is now tested automatically (`tests/e2e/test_keyboard.py`: Tab order, visible focus, dialog, energy step by keyboard). Still manual: a screen-reader pass (VoiceOver/NVDA), including whether the inline status messages are announced.
2. **End-to-end coverage, what's left.** The browser tests (map always blocked) check: AC1 picking a suggestion; AC2; AC3 faces pre-filled (not the map itself); AC5 editing a face and adding a roof and face by hand (not deleting or drawing); AC6; AC7 source and imagery quality saved (not the date); AC8 values saved (not invalid-input messages); AC9; AC10 saved (not across a restart); AC11 the summary (not wrong credentials, status or notes); AC12 address and roof lookup errors; AC13 on every homeowner step; AC14; AC15. Not in a browser test: AC4 (unit tests only) and the parts in brackets, which unit tests cover where they're logic.
3. **Number format follows the region only in number fields.** Streamlit shows number fields in the browser's/OS region format (`21,8` on a German system) while the app's own text uses English format (`21.8 m²`). Settle number formatting together with the German interface (brief: later feature).
4. **Energy step error boxes are loud.** With several unanswered questions, the stacked red boxes dominate the page; a lighter inline style would do (keep the alert role and contrast).

## Before making the repository public

Tick off in order; the repository stays private until all are done.

- [x] **Keys restricted** (checked 2026-11-26 in the Google Cloud console): the browser key only works on `http://localhost:8501/*` and only for the Maps JavaScript API; the server key only for Geocoding, Solar and Places (New). If the app is ever deployed, add its web address to the browser key.
- [x] **No keys in git:** `.env` is ignored and was never committed; no Google key appears in any commit (checked 2026-11-26). CI's gitleaks scan guards this from now on.
- [x] **Spend limit:** budgets with alerts at 50/80/100% of €1 a month, with spend caps in place (confirmed 2026-11-29); the caps pause the APIs instead of charging. Optionally also **quotas** for each API (APIs & Services > the API > Quotas & system limits), so a misused key stops for the day instead of costing money. Suggested daily limits for a demo: Geocoding 200, Places (New) Autocomplete 500, Solar building insights 100, Maps JavaScript map loads 200.
- [ ] **Google Cloud free trial ends around 2027-02-18.** After that the APIs stop until the account is upgraded (then Google's monthly free usage plus the quotas above keep it at no cost). Decide before sharing the link with anyone who'll try it later.
- [x] **Security review** (by hand, 2026-11-26): keys stay server-side except the restricted browser key; SQL goes through SQLAlchemy parameters; the admin password is compared in constant time; HTML is only rendered from the app's own values. Fixed: homeowner names, addresses and emails were shown as markdown in the admin view (a name could carry a link) and the Email button's mailto: could be given extra recipients. Known limitation: the admin password has no rate limit or lockout (see Open questions in the brief). An automated scan tool hasn't been run.
- [x] **Review of the last unreviewed changes** (2026-11-26, everything since the face selection): fixed drawing corners landing at a label's centre, the added roof's colour, a typo and an untested accessible-name helper. Kept as decided: switched-off suggestion faces are left out, Enter doesn't look up an address.
- [x] **README for newcomers:** the 70-second demo video (public address, fictional homeowner), what it does, how it works, decisions and lessons learned, limitations (2026-11-29).
- [x] **Final check of what becomes public:** history (single commit plus pull requests), no private addresses or personal data in code, fixtures or screenshots, `CLAUDE.md` and the project status file in the root intentionally kept. Checked over every branch on GitHub before the switch (2026-11-29).
- [x] **Repository settings:** description and topics, secret scanning with push protection and Dependabot alerts on, `main` protected: CI (`check`, `secrets`) must pass, no force pushes or deletion (2026-11-29). The repository is public since 2026-11-29.
