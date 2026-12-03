# Docs

Galjido helps people check store accessibility and order from their own phone.
The backend handles store data, kiosk pairing, carts, staff help and order updates.

- [Overview](overview.md): what Galjido is, who it's for, how the parts fit
- [API reference](api.md): every endpoint, its inputs, results and live events
- [Place search](place-search.md): public accessibility records and venue search
- [Map](map.md): disability-specific maps and the store data behind them
- [Hardware](hardware.md): ESP32 BLE beacon, position boards and USB bridge
- [Migrations](migrations.md): schema versions and adopting an existing database
- [Production deployment](production-deployment.md): the EC2 host and menu photo uploads
- [Roadmap](roadmap.md): what's left before a pilot

## Where the code lives

| File | Job |
| --- | --- |
| [routers/](../app/routers/) | HTTP and WebSocket endpoints. |
| [service.py](../app/service.py) | Pairing, carts, orders, help and database transactions. |
| [logic.py](../app/logic.py) | Menu validation, pricing, token checks, distances and order status rules. |
| [auth.py](../app/auth.py) | Issues phone tokens and checks phone/kiosk credentials. |
| [schemas.py](../app/schemas.py), [models.py](../app/models.py) | Request bodies and database tables. |
| [realtime.py](../app/realtime.py) | Sends events to connected kiosks and phones. |
| [scripts/](../scripts/) | Loads store data and issues kiosk keys. |
