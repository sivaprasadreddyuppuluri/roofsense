# Product brief: RoofSense

Status: agreed · Last updated: 2026-11-23

This brief is the authoritative description of what RoofSense is for, what it does and what counts as done. Other documents point here instead of repeating it.

## Problem statement

Homeowners in Germany who ask for a solar quote have to answer many manual questions about their roof (its size, how many faces it has, which way they face, how steep they are), and most of them don't know the answers. That makes enquiries slow, error-prone and easy to abandon. Account managers then receive incomplete or inconsistent data and have to follow up by phone or email before they can prepare a quote. Much of that roof information already exists in public roof data, and could be shown to the homeowner to confirm instead of asked for.

### Product objectives

RoofSense works if:

1. A homeowner with a German address can complete the whole enquiry (address, roofs, energy use, contact) without knowing any roof measurements, by confirming or correcting what is pre-filled.
2. When the roof data is missing or wrong, the homeowner can still complete it, by drawing or entering the roof by hand.
3. The account manager gets one structured summary per enquiry. It shows where each value came from (API or homeowner) and how reliable the API data was, so they rarely need to ask the homeowner again.

### Target audience

- **Homeowners in Germany** considering solar panels for their house and wanting a quote. No technical roof knowledge, any level of comfort with technology. For now they use a desktop or laptop, usually at home.
- **Account managers** at the solar installer, who review incoming enquiries and prepare quotes. Desktop, daily use, comfortable with technology.
- No specific accessibility needs are known. The default applies: WCAG 2.2 AA (see AC14 and Open questions).

## Key features and functionality

**v1**

1. **Address step:** address suggestions while typing. Only addresses in Germany are accepted; anywhere else gets a clear "not supported at this time" message.
2. **Roof step:** the building is shown on a Google map, and its roof faces (area, direction, pitch) are pre-filled from the Google Solar API.
3. **More roofs:** the homeowner can click further buildings (for example a detached garage) to add them, pre-filled where data exists. A warning appears when roofs overlap or a click misses a roof.
4. **Corrections and manual entry:** every value can be edited. Each of Google's roof faces can be included or excluded, by clicking it on the map or with its switch in the roof list; only included faces are sent. Missing roofs can be drawn on the map (including hip roofs) and filled in by hand, and the homeowner's own faces can be deleted.
5. **Data origin:** every roof value records whether it came from the API or the homeowner, together with the data quality the API reports.
6. **Energy use step:** electricity use and the current electricity price, heating (several sources possible), heat pump plans, electric car and interest in a battery. The electricity price is stored for the account manager only; it is not used in any calculation in this product.
7. **Contact step:** name, email address and consent to be contacted.
8. **Storage:** every enquiry is saved to a database.
9. **Admin interface for account managers:** a list of enquiries with status, filter and search, a structured summary of each enquiry with notes, and deleting an enquiry.

**Later**

- German interface, alongside English.
- Mobile and tablet support.
- An AI assistant, once the core flow is stable.
- Possibly a non-monetary energy estimate, if we decide on it.

## Look and feel

Light, calm and neutral: near-black on white with soft grey surfaces, rounded corners, a clean sans-serif (Inter) and plain Material icons. It should feel trustworthy and uncluttered, like a modern utility or bank onboarding flow rather than a sales page. Homeowner screens guide one step at a time with a progress indicator. The admin interface is denser and work-focused (list on the left, detail on the right).

## Data, privacy and access

- **Personal data:** yes. Each enquiry holds the homeowner's address, building location, roof details, energy use, name, email address and consent text.
- **Where it is stored:** in a database chosen through configuration (`DATABASE_URL`), SQLite by default. Database files are never committed. Development, fixtures and tests use fictional data only.
- **Third parties:** the address and building location are sent to Google (Geocoding, Places, Solar and Maps JavaScript APIs) to find the roof. Nothing else is shared.
- **Who sees what:** homeowners see only their own enquiry, during their session, with no login. Only account managers see saved enquiries, in a protected admin interface. How it is protected, and whether it stays a single page, is decided later (see Open questions).
- **API keys:** the server key (Geocoding, Places, Solar) never reaches the browser. The browser key is limited to the Maps JavaScript API and restricted to the app's web address.
- **Retention and deletion:** this is a proof of concept with fictional data only, so there is no retention period and no automatic expiry. An account manager can delete an enquiry in the admin interface; it is then removed from the database.
- **Code:** the repository stays private until the project is finished.
- **No tracking:** no analytics or tracking scripts.

## Constraints and dependencies

- **Proof of concept:** a working, understandable proof of concept, not a production solar quotation platform. No production infrastructure.
- **Region:** Germany only.
- **External services:** Google Geocoding, Places, Solar and Maps JavaScript APIs, with two API keys (server and browser).
- **Cost:** building, running and hosting must cost nothing. Google Maps Platform needs a billing account with a payment card; usage stays within Google's free monthly usage per API, with quotas set in the Google Cloud console.
- **Data rules:** measurable values come from structured data (the API or the homeowner), never invented or estimated.
- **Proprietary:** pricing logic, including any savings calculation, must never be added to this repository.
- **Stack:** Python and Streamlit, with the Google APIs above. Enquiries are stored in SQLite; the database is chosen through configuration (`DATABASE_URL`), so it can be swapped without code changes.
- **Connectivity:** needs an internet connection; the Google APIs are required to find a roof.

## Acceptance criteria

- AC1: After typing the first few characters of an address, the homeowner sees address suggestions and can pick one.
- AC2: An address outside Germany shows a clear "not supported at this time" message, and the flow does not continue.
- AC3: For a German address with Solar API data, the building appears on the map and its roof faces are listed with area, direction and pitch, pre-filled from the API.
- AC4: Clicking another building on the map adds it as a further roof, pre-filled where the API has data. Clicking off a roof, or overlapping an existing roof, shows a warning.
- AC5: The homeowner can change any pre-filled value; include or exclude each of Google's faces (on the map or in the roof list); faces switched off on the suggested roof are left out when it is added, while faces switched off on an added roof stay visible so they can be included again; delete faces they added; and draw a missing roof on the map and fill it in by hand. Only included faces count towards the total and are saved.
- AC6: When the API has no data for an address, the homeowner can still complete the roof step by hand. Until at least one roof is added, "Continue" is disabled and a hint says to draw the roof on the map.
- AC7: Each stored roof value records whether it came from the API or the homeowner, along with the API's imagery quality and date where available.
- AC8: The energy step records electricity use and price, one or more heating sources, heat pump plans, electric car and battery interest. Invalid input shows a message next to the field.
- AC9: The contact step requires a name, a valid email address and consent before the enquiry can be sent.
- AC10: A sent enquiry is saved to the database configured in `DATABASE_URL` and is still there after the app restarts.
- AC11: The admin interface cannot be opened without the right credentials. Once opened, it lists enquiries, and selecting one shows a structured summary (address, roofs with sources and quality, energy use, contact) with a status and notes the account manager can change.
- AC12: If a Google API is unavailable or returns an error, the homeowner sees a plain message saying what happened and what to do, and the app does not crash.
- AC13: The homeowner is never shown any price, cost, saving or energy-yield figure.
- AC14: Every screen meets WCAG 2.2 AA on desktop and laptop screens.
- AC15: An account manager can delete an enquiry from the admin interface after confirming which one. It then disappears from the list and from the database.

## Out of scope

- Any price, cost, saving or energy-yield figure shown to the homeowner.
- Pricing logic of any kind in this repository.
- Homeowner accounts or logins.
- Payment systems.
- MCP servers, complex agent frameworks and production infrastructure, unless explicitly decided.
- Addresses outside Germany.
- The "later" features until they are picked up: German interface, mobile and tablet support, AI assistant, non-monetary energy estimate.

## Open questions

1. **Admin interface protection:** how it is protected (shared password, individual accounts or other) and whether it stays a single page.
2. **Accessibility exception:** WCAG reflow (1.4.10, usable at 320px width) is knowingly not met until mobile support is added.
3. **Retention for real use:** a retention period and how homeowners request deletion, decided before any real homeowner data is stored.
