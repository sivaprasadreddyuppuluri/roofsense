# Gaps between the brief and the code

Found on 2026-11-22 while writing `docs/brief.md`. Each item is a separate piece of work. Delete an item once it is done.

## Intended but missing or incomplete

1. **Accessibility (AC14), what the automated test can't cover.** `tests/e2e/test_accessibility.py` checks 13 screens and states with axe. Still open:
   - The draw-a-roof dialog is not covered (only map clicks open it), nor the live map.
   - After closing a dialog with Esc, focus usually returns to the button that opened it, but about one time in five (seen in automated runs) a Streamlit rerun leaves it on the page body, so keyboard users start again from the top (WCAG 2.4.3). Streamlit has no API to set focus; check newer Streamlit versions.
   - Keyboard use is now tested automatically (`tests/e2e/test_keyboard.py`: Tab order, visible focus, dialog, energy step by keyboard). Still manual: a screen-reader pass (VoiceOver/NVDA), including whether the inline status messages are announced.
2. **End-to-end coverage, what's left.** The browser tests (map always blocked) check: AC1 picking a suggestion; AC2; AC3 faces pre-filled (not the map itself); AC5 editing a face and adding a roof and face by hand (not deleting or drawing); AC6; AC7 source and imagery quality saved (not the date); AC8 values saved (not invalid-input messages); AC9; AC10 saved (not across a restart); AC11 the summary (not wrong credentials, status or notes); AC12 address and roof lookup errors; AC13 on every homeowner step; AC14; AC15. Not in a browser test: AC4 (unit tests only) and the parts in brackets, which unit tests cover where they're logic.
