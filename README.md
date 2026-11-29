# RoofSense

RoofSense helps homeowners in Germany ask for a solar quote without having to measure their roof. You type your address, and RoofSense shows your house on a map and fills in what it already knows about your roof (size, which way each part faces, how steep it is) from Google's roof data. You check it, correct anything that's wrong, add a few facts about your energy use, and send it. The solar company's account manager then gets one clear summary of the enquiry, showing which values came from Google and which from you.

It is a working proof of concept, not a finished product. What it should and shouldn't do is described in [docs/brief.md](docs/brief.md).

## Use it

RoofSense is not online yet. To try it, run it on your own computer as described below.

## Run it yourself

You need a computer with Windows, macOS or Linux, an internet connection, and a Google account.

### 1. Install the tools

RoofSense needs **uv** (installs Python and everything else the app uses), **Git** (downloads the code) and **make** (runs short commands for you).

**macOS**

1. Open the **Terminal** app (search for "Terminal" with Spotlight).
2. Install Apple's developer tools, which include Git and make: `xcode-select --install`, then follow the window that opens.
3. Install uv: `curl -LsSf https://astral.sh/uv/install.sh | sh`
4. Close Terminal and open it again.

**Linux** (Ubuntu or Debian; other distributions have similar packages)

1. Open a terminal.
2. Install Git and make: `sudo apt install git make`
3. Install uv: `curl -LsSf https://astral.sh/uv/install.sh | sh`
4. Close the terminal and open it again.

**Windows**

1. Open **PowerShell** (search for it in the Start menu).
2. Install Git: `winget install --id Git.Git -e`
3. Install uv: `winget install --id astral-sh.uv -e`
4. Install make: `winget install --id GnuWin32.Make -e`
5. Close PowerShell and open it again.

If `make` still isn't found on Windows, use the command shown in brackets after each `make` command below instead.

### 2. Get the code

```bash
git clone <address of this repository>
cd roofsense
```

### 3. Get two Google Maps keys

RoofSense uses Google Maps Platform to find addresses, roofs and maps. Google asks for a billing account with a payment card, but normal testing stays within Google's free monthly usage. Set limits (quotas) on each API in the Google Cloud console so you can never be charged by accident.

1. Go to the [Google Cloud console](https://console.cloud.google.com/) and create a project.
2. Set up billing for the project.
3. Enable these four APIs: **Geocoding API**, **Places API (New)**, **Solar API** and **Maps JavaScript API**.
4. Create a first API key, the **server key**. Under "API restrictions", allow only Geocoding, Places (New) and Solar.
5. Create a second API key, the **browser key**. Under "API restrictions", allow only Maps JavaScript API. Under "Application restrictions", choose "Websites" and add `http://localhost:8501/*`.

### 4. Add your settings

1. Copy the file `.env.example` and name the copy `.env`.
2. Open `.env` in a text editor and fill it in (see [Settings](#settings) below). At least the two Google keys are required.

### 5. Start RoofSense

```bash
make setup     # (uv sync, then: uv run playwright install chromium)
make dev       # (uv run streamlit run src/roofsense/app.py)
```

Your browser opens RoofSense at `http://localhost:8501`. To stop it, go back to the terminal and press `Ctrl` + `C`.

## Settings

All settings live in the file `.env`, which stays on your computer and is never shared. `.env.example` lists them all:

| Setting | What it is |
|---|---|
| `GOOGLE_MAPS_API_KEY` | The server key (step 3.4). Required. |
| `GOOGLE_MAPS_BROWSER_KEY` | The browser key (step 3.5). Required. |
| `DATABASE_URL` | Where enquiries are saved. Leave empty to use a file at `data/roofsense.db`. |
| `ACCOUNT_MANAGER_PASSWORD` | Password for the account manager area (button at the top right). Leave empty to keep that area locked. |

## Limitations

- Only addresses in Germany are supported.
- The interface is in English only, and made for desktop and laptop screens.
- Google's roof data is sometimes missing, old or attached to the wrong building. The homeowner can always correct it or draw the roof by hand. If the map can't load at all, roofs can be entered by hand without it. Details in [docs/api-findings.md](docs/api-findings.md).
- RoofSense shows no prices, savings or energy yields.

## For developers

- What the product should do, and its acceptance criteria: [docs/brief.md](docs/brief.md)
- Architecture and design decisions: [CLAUDE.md](CLAUDE.md)
- What we learned about the Google APIs: [docs/api-findings.md](docs/api-findings.md)
- Tests: `make test` (no API keys needed; all Google responses are fictional fixtures). It includes an accessibility test that opens every screen in a browser; `make setup` downloads that browser (Chromium, about 150 MB) once.
- Lint, format and type checks: `make lint`
- Deploy: `make deploy` (not deployed yet)

## Licence

MIT, see [LICENSE](LICENSE). The bundled Inter font (`src/roofsense/static/fonts/`) is under its own SIL Open Font License, included next to it.
