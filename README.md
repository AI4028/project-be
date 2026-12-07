# Galjido Backend

FastAPI backend for Galjido (갈지도): accessible store information and ordering
from your own phone, for blind, low-vision and physically disabled customers.

The app lives in [project-fe](https://github.com/AI4028/project-fe).

## Quickstart

Python 3.10+. Windows PowerShell, from the repo folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m scripts.migrate
.\.venv\Scripts\python.exe -m scripts.seed seed\gist-cafe.json
.\.venv\Scripts\python.exe -m scripts.create_kiosk GK01
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

- `scripts.seed` loads the demo cafe with its menu, accessibility details and kiosk `GK01`.
  Add the three sample stores with `--missing-only seed\development-stores.json`.
  For the two-floor kiosk finder, also load `seed\gist-cafe-2f.json` (kiosk `GK02`, 2층).
- `scripts.create_kiosk` prints the kiosk key once. Save it; the staff screen asks for it.
- Data lives in `galjido.db` (SQLite). Delete it to start over.
- Settings come from environment variables; see [.env.example](.env.example).

Open http://127.0.0.1:8000/docs to try every endpoint.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

CI also runs them on Postgres. Locally, with Docker:

```powershell
docker run -d --name galjido-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=galjido_test -p 5432:5432 postgres:17
$env:TEST_DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/galjido_test"
.\.venv\Scripts\python.exe -m pytest
```

## How it works

1. The phone registers anonymously and finds a store by search, map or location.
2. It opens a cart for that store, or pairs with the kiosk using the token the
   kiosk broadcasts over Bluetooth. Tokens expire after 60 s, so only a phone at
   the kiosk can pair.
3. The server prices every cart from the real menu and returns a quote. Staff see
   the cart live.
4. The phone confirms the quote and places the order. It gets a daily number
   (#1, #2, ... reset at midnight KST).
5. Staff move the order through `accepted → preparing → ready → picked_up`, and
   the phone hears each step.

## Structure

```text
app/          FastAPI app
  routers/    public, places, route, phone, kiosk, ws, demo
migrations/   Alembic migrations
scripts/      migrate, seed, kiosk keys, data imports
seed/         demo stores and menu photos
hardware/     ESP32 BLE beacon, position boards, USB bridge
deploy/       production config
tests/        pytest
docs/         API, hardware, deployment, roadmap
```

## Demo mode

Browsers can't read Bluetooth broadcasts, so demo mode adds pairing shortcuts
(`GET /kiosks/{id}/token`, `POST /proximity`, `ws://HOST/ws/proximity`) and
simulated card payment. Anyone can pair remotely with it, so it stays off unless:

```powershell
$env:DEMO_MODE = "1"; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0
```

Never enable demo mode on a real deployment.

## Docs

- [Overview](docs/overview.md)
- [API reference](docs/api.md)
- [Place search](docs/place-search.md)
- [Hardware](docs/hardware.md)
- [Migrations](docs/migrations.md)
- [Production deployment](docs/production-deployment.md)
- [Roadmap](docs/roadmap.md)
- [Contributing](CONTRIBUTING.md)
