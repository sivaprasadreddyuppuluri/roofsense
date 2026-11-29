"""Automated accessibility check (AC14): every screen against WCAG 2.2 AA with axe.

Starts the real app with Google's APIs answered from fictional fixtures (see
e2e_helpers.py and fake_google/), walks the homeowner flow and the admin interface in a
browser, and runs axe on each screen and state. Any violation fails the test.

Not covered here: the live Google map (blocked; the test sees its fallback), and
the draw-a-roof dialog, which only map clicks open. Those, and everything axe
can't judge (keyboard flow, screen-reader wording), need the manual checklist.
"""

import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from e2e_helpers import ADMIN_PASSWORD, STREAMLIT_IDLE, block_outside, click_until
from playwright.sync_api import Page, sync_playwright

WCAG_AA = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]

# axe can't measure text contrast over a gradient, so it would silently skip it.
# The test flattens the page to the gradient's darkest point instead: text that
# passes there passes everywhere on the real background.
WORST_CASE_BACKGROUND = ".stApp { background: #d4effd !important; }"

# New elements fade in. Measured mid-fade, text looks pale and fails contrast, so
# wait for every finite animation to end (endless ones, like spinners, never do).
ANIMATIONS_DONE = """() => document.getAnimations().every(a =>
    a.playState !== "running" || a.effect?.getComputedTiming().iterations === Infinity)"""

# "Incomplete" results axe can't decide, reviewed and accepted: (rule, part of the
# element's selector, why). Anything else axe can't decide fails the test.
KNOWN_INCOMPLETE: list[tuple[str, str, str]] = [
    (
        "color-contrast",
        ".swatch",
        "Roof colour squares: decorative symbols (hidden from screen readers), not text.",
    ),
    (
        "color-contrast",
        "-tab-",
        (
            "Admin tab labels: axe can't see past Streamlit's underline pseudo-element. "
            "Measured by hand on 2026-11-22: #111827 / #1f2937 on #d4effd, at least 12:1."
        ),
    ),
]

SCREENS = [
    "address",
    "address with suggestions",
    "roofs with a candidate",
    "roofs with one added",
    "edit face dialog",
    "add face dialog",
    "change address dialog",
    "energy",
    "energy with errors",
    "contact",
    "contact with errors",
    "done",
    "admin login",
    "admin enquiry",
    "admin delete dialog",
]


@pytest.fixture(scope="module")
def findings(app_url: str) -> dict[str, list[dict]]:
    """Walk every screen once; collect axe's violations and unexplained "incomplete"
    results (things axe could not decide, which would otherwise pass silently)."""
    results: dict[str, list[dict]] = {}
    axe = Axe()

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        block_outside(page, app_url)

        def check(screen: str) -> None:
            page.wait_for_function(STREAMLIT_IDLE)
            page.wait_for_function(ANIMATIONS_DONE)
            page.add_style_tag(content=WORST_CASE_BACKGROUND)
            result = axe.run(
                page, options={"runOnly": {"type": "tag", "values": WCAG_AA}}
            )
            incomplete = [
                {**item, "nodes": unexplained}
                for item in result.response["incomplete"]
                if (unexplained := [n for n in item["nodes"] if not _known(item, n)])
            ]
            results[screen] = (
                result.response["violations"] + incomplete + _generic_button_names(page)
            )

        _walk(page, app_url, check)
        browser.close()
    return results


def _known(item: dict, node: dict) -> bool:
    target = str(node["target"])
    return any(
        item["id"] == rule and marker in target for rule, marker, _ in KNOWN_INCOMPLETE
    )


def _walk(page: Page, url: str, check) -> None:
    page.goto(url)
    page.get_by_role("button", name="Find my roof").wait_for()
    check("address")

    address = page.get_by_role("combobox", name="Your address")
    address.press_sequentially("Musterstr")
    page.get_by_role("option").first.wait_for()
    check("address with suggestions")

    click_until(
        page,
        page.get_by_role("button", name="Find my roof"),
        shows=page.get_by_role("button", name="Add to your roofs"),
    )
    check("roofs with a candidate")

    click_until(
        page,
        page.get_by_role("button", name="Add to your roofs"),
        shows=page.get_by_text("Your roofs (1)"),
    )
    check("roofs with one added")

    click_until(
        page,
        page.get_by_role("button", name="Edit roof 1, face 1 (S 35°)"),
        shows=page.get_by_role("dialog"),
    )
    dialog = page.get_by_role("dialog")
    dialog.wait_for()
    check("edit face dialog")
    page.keyboard.press("Escape")
    dialog.wait_for(state="hidden")

    click_until(page, page.get_by_role("button", name="Add a roof face"), shows=dialog)
    check("add face dialog")
    page.keyboard.press("Escape")
    dialog.wait_for(state="hidden")

    click_until(page, page.get_by_role("button", name="Back"), shows=dialog)
    check("change address dialog")
    dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="hidden")

    click_until(
        page,
        page.get_by_role("button", name="Continue to energy use"),
        shows=page.get_by_text("Your energy use today"),
    )
    page.get_by_text("Your energy use today").wait_for()
    check("energy")

    click_until(
        page,
        page.get_by_role("button", name="Continue", exact=True),
        shows=page.get_by_text("Please enter how many people"),
    )
    check("energy with errors")

    people = page.get_by_role("spinbutton", name="People in your household")
    people.fill("3")
    people.press("Enter")
    page.get_by_role("button", name="Heat pump").click()
    page.get_by_role("radiogroup", name="Do you have an electric car?").get_by_text(
        "No", exact=True
    ).click()
    page.get_by_role("radiogroup", name="Interested in a home battery?").get_by_text(
        "Not sure", exact=True
    ).click()
    click_until(
        page,
        page.get_by_role("button", name="Continue", exact=True),
        shows=page.get_by_text("How can we reach you?"),
    )
    check("contact")

    click_until(
        page,
        page.get_by_role("button", name="Send my enquiry"),
        shows=page.get_by_text("Please enter your name"),
    )
    check("contact with errors")

    page.get_by_role("textbox", name="Your name").fill("Erika Mustermann")
    page.get_by_role("textbox", name="Email address").fill("erika@example.com")
    # Streamlit's label sits on top of the checkbox, so click the label text.
    page.get_by_text("I agree that RoofSense stores").click()
    click_until(
        page,
        page.get_by_role("button", name="Send my enquiry"),
        shows=page.get_by_text("your enquiry has been sent"),
    )
    check("done")

    page.goto(f"{url}/?view=manager")
    password = page.get_by_role("textbox", name="Password")
    password.wait_for()
    check("admin login")

    password.fill(ADMIN_PASSWORD)
    password.press("Enter")
    page.get_by_text("Area by direction").wait_for()
    check("admin enquiry")

    click_until(
        page,
        page.get_by_role("button", name="Delete enquiry"),
        shows=page.get_by_role("dialog"),
    )
    dialog = page.get_by_role("dialog")
    dialog.wait_for()
    check("admin delete dialog")
    dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="hidden")


def _generic_button_names(page: Page) -> list[dict]:
    """Icon-only buttons without a real label.

    Streamlit names them after their icon: "edit icon" for a Material icon, the
    emoji itself for an emoji icon. axe accepts any name, but a screen reader would
    announce the same "edit icon" on every row: WCAG 2.4.6 wants names that say
    what the button does.
    """
    all_names = re.findall(r'button "([^"]*)"', page.locator("body").aria_snapshot())
    names = [
        n for n in all_names if n.endswith(" icon") or not any(c.isalpha() for c in n)
    ]
    if not names:
        return []
    return [
        {
            "id": "generic-icon-button-name",
            "impact": "serious",
            "help": "Icon buttons need a name that says what they do, not the icon",
            "nodes": [
                {"target": [name], "failureSummary": "Give the button a label."}
                for name in names
            ],
        }
    ]


def _describe(violations: list[dict]) -> str:
    lines = []
    for v in violations:
        lines.append(f"{v['id']} ({v['impact']}): {v['help']}")
        for node in v["nodes"][:5]:
            summary = (node.get("failureSummary") or "").replace("\n", " ")
            lines.append(f"    {node['target']}: {summary[:200]}")
    return "\n".join(lines)


@pytest.mark.parametrize("screen", SCREENS)
def test_screen_has_no_accessibility_violations(
    findings: dict[str, list[dict]], screen: str
) -> None:
    found = findings[screen]
    assert not found, f"{screen}:\n{_describe(found)}"
