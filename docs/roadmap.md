# Roadmap

The backend covers store lookup, nearby and place search, anonymous phone auth,
kiosk pairing, code-free store ordering, server-priced quotes, idempotent orders,
staff help, stock toggles, menu photos and live updates. CI runs the tests on
SQLite and Postgres.

## Before a pilot

| Task | Done when |
| --- | --- |
| Replace the demo cafe data | Prices, location, accessibility and indoor directions in [gist-cafe.json](../seed/gist-cafe.json) match a store visit. |
| Verify the full flow on devices | A code-free cart and a kiosk-code order both reach staff; help is acknowledged; screen readers, large text and contrast work on real phones. |
| Test the beacon on site | The ESP32 beacon and position boards guide a phone to the kiosk in the real store. |

## Later

- Staff editing for stores and menus. Today only item availability is editable; the rest goes through the seed script.
- Online payment. Orders record payment at the counter; demo backends simulate card and wallet.
- Push notifications for order updates.
- Scaling: a shared event broker before running multiple workers, pagination and database-side nearby search.
