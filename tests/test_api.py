"""End-to-end tests through the real HTTP and WebSocket endpoints."""

from __future__ import annotations

import pytest
from starlette.websockets import WebSocketDisconnect

from app import config

AMERICANO = [{"itemId": "americano", "qty": 1, "options": {"temp": "ice", "size": "large"}}]


# ---------- helpers ----------


def new_phone(env) -> dict[str, str]:
    res = env.client.post("/devices")
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['token']}"}


def heartbeat(env) -> str:
    res = env.client.post("/kiosk/heartbeat", headers=env.kiosk)
    assert res.status_code == 200, res.text
    return res.json()["token"]


def connect(env, phone, token=None, kiosk_id="GK01"):
    return env.client.post("/sessions", json={"kioskId": kiosk_id, "token": token or heartbeat(env)}, headers=phone)


def connected(env):
    phone = new_phone(env)
    res = connect(env, phone)
    assert res.status_code == 201, res.text
    return phone, res.json()["sessionId"]


def error(res, status: int, code: str) -> None:
    assert res.status_code == status, res.text
    assert res.json()["error"] == code, res.text


# ---------- tests ----------


def test_preorder_help_from_a_code_free_session_reaches_its_venue(env):
    phone = new_phone(env)
    session = env.client.post("/stores/gist-cafe/sessions", headers=phone).json()
    session_id = session["sessionId"]
    path = f"/sessions/{session_id}"
    assert env.client.post(f"{path}/help", headers=phone).status_code == 200
    assert env.client.get(f"{path}", headers=phone).json()["helpState"] == "sent"
    assert env.client.get("/kiosk/state", headers=env.kiosk).json()["helpRequests"] == [
        {"sessionId": session_id, "orderNumber": None}
    ]
    assert env.client.get("/kiosk/state", headers=env.other_kiosk).json()["helpRequests"] == []
    assert env.client.post(f"/kiosk/sessions/{session_id}/resolve-help", headers=env.kiosk).status_code == 200
    assert env.client.get(f"{path}", headers=phone).json()["helpState"] == "acknowledged"


def test_store_order_does_not_reserve_kiosk_and_reaches_only_store_staff(env):
    paired_phone, paired_id = connected(env)
    customer = new_phone(env)
    store_url = "/stores/gist-cafe/sessions"
    response = env.client.post(store_url, headers=customer)
    assert response.status_code == 201, response.text
    cart_id = response.json()["sessionId"]
    assert response.json()["kioskId"] is None
    assert env.client.post(store_url, headers=customer).json()["sessionId"] == cart_id
    assert env.client.get("/kiosk/session", headers=env.kiosk).json()["sessionId"] == paired_id
    error(env.client.get(f"/sessions/{cart_id}", headers=paired_phone), 404, "session-not-found")

    with env.client.websocket_connect(f"/ws/kiosk?token={env.kiosk_key}") as staff:
        cart_url = f"/sessions/{cart_id}/cart"
        quote = env.client.put(cart_url, json={"items": AMERICANO}, headers=customer).json()
        order_url = f"/sessions/{cart_id}/order"
        error(env.client.post(order_url, json={"items": AMERICANO}, headers=customer), 409, "price-changed")
        body = {"items": AMERICANO, "quoteId": quote["quoteId"], "paymentMethod": "kiosk"}
        headers = {**customer, "Idempotency-Key": f"order:{cart_id}"}
        assert env.client.put("/kiosk/ordering", json={"paused": True}, headers=env.kiosk).status_code == 200
        assert staff.receive_json()["type"] == "ordering"
        error(env.client.post(order_url, json=body, headers=headers), 409, "ordering-paused")
        assert env.client.put("/kiosk/ordering", json={"paused": False}, headers=env.kiosk).status_code == 200
        assert staff.receive_json()["type"] == "ordering"
        order = env.client.post(order_url, json=body, headers=headers).json()
        assert order["total"] == quote["total"]
        assert staff.receive_json()["type"] == "ordered"
        assert env.client.post(order_url, json=body, headers=headers).json()["orderId"] == order["orderId"]

    order_id = order["orderId"]
    assert env.client.get("/orders", headers=customer).json()[0]["storeId"] == "gist-cafe"
    assert env.client.get("/orders", headers=paired_phone).json() == []
    assert env.client.get("/kiosk/orders", headers=env.other_kiosk).json() == []
    assert env.client.get("/kiosk/session", headers=env.kiosk).json()["sessionId"] == paired_id
    assert env.client.post(f"/orders/{order_id}/help", headers=customer).status_code == 200
    assert env.client.get("/kiosk/state", headers=env.kiosk).json()["helpRequests"] == [
        {"sessionId": cart_id, "orderNumber": order["orderNumber"]},
    ]
    error(env.client.post(f"/kiosk/sessions/{cart_id}/resolve-help", headers=env.other_kiosk), 404, "session-not-found")
    assert env.client.post(f"/kiosk/sessions/{cart_id}/resolve-help", headers=env.kiosk).status_code == 200
    assert env.client.get(f"/orders/{order_id}", headers=customer).json()["helpState"] == "acknowledged"
    assert env.client.get("/kiosk/state", headers=env.kiosk).json()["helpRequests"] == []


def test_full_flow_with_live_updates(env):
    phone = new_phone(env)
    with env.client.websocket_connect(f"/ws/kiosk?token={env.kiosk_key}") as kiosk_ws:
        res = connect(env, phone)
        assert res.status_code == 201
        conn = res.json()
        assert conn["type"] == "connected"
        assert conn["kioskName"] == "키오스크 1"
        assert conn["storeName"] == "GIST 카페 이든"
        assert kiosk_ws.receive_json()["type"] == "connected"
        session_id = conn["sessionId"]

        token = phone["Authorization"].split()[1]
        with env.client.websocket_connect(f"/ws/sessions/{session_id}?token={token}") as phone_ws:
            res = env.client.put(f"/sessions/{session_id}/cart", json={"items": AMERICANO}, headers=phone)
            assert res.json()["total"] == 3000
            live = kiosk_ws.receive_json()
            assert live["type"] == "cart" and live["summary"] == "아메리카노 (아이스, 라지) 1개"
            assert phone_ws.receive_json()["type"] == "cart"

            res = env.client.post(f"/sessions/{session_id}/order", json={"items": AMERICANO}, headers=phone)
            assert res.status_code == 201
            order = res.json()
            assert (order["orderNumber"], order["total"], order["status"]) == (1, 3000, "submitted")
            assert kiosk_ws.receive_json()["type"] == "ordered"
            assert phone_ws.receive_json()["type"] == "ordered"

            for status in ["accepted", "preparing", "ready"]:
                env.clock.advance(1000)
                res = env.client.post(f"/kiosk/orders/{order['orderId']}/status", json={"status": status}, headers=env.kiosk)
                assert res.status_code == 200
                update = phone_ws.receive_json()
                assert (update["type"], update["status"]) == ("order_status", status)
                kiosk_ws.receive_json()

    mine = env.client.get(f"/orders/{order['orderId']}", headers=phone).json()
    assert mine["status"] == "ready"
    assert mine["diningOption"] is None
    assert mine["lines"][0]["name"] == "아메리카노"
    error(env.client.get(f"/orders/{order['orderId']}", headers=new_phone(env)), 404, "order-not-found")

    queue = env.client.get("/kiosk/orders", headers=env.kiosk).json()
    assert [o["orderNumber"] for o in queue] == [1]
    assert env.client.get("/kiosk/session", headers=env.kiosk).json() is None, "kiosk is free after the order"


@pytest.mark.parametrize("dining_option", ["dine_in", "takeaway"])
def test_dining_option_reaches_staff_and_survives_order_retry(env, dining_option):
    phone, session_id = connected(env)
    url = f"/sessions/{session_id}/order"
    headers = {**phone, "Idempotency-Key": f"order:{session_id}"}
    body = {"items": AMERICANO, "diningOption": dining_option}
    error(env.client.post(url, headers=headers, json={**body, "diningOption": "unknown"}), 400, "bad-request")

    with env.client.websocket_connect(f"/ws/kiosk?token={env.kiosk_key}") as staff:
        response = env.client.post(url, headers=headers, json=body)
        assert response.status_code == 201, response.text
        order = response.json()
        assert order["diningOption"] == dining_option
        assert staff.receive_json()["diningOption"] == dining_option

    replay = env.client.post(url, headers=headers, json=body)
    assert replay.status_code == 201
    assert replay.json()["orderId"] == order["orderId"]
    assert replay.json()["diningOption"] == dining_option
    changed = "dine_in" if dining_option == "takeaway" else "takeaway"
    error(env.client.post(url, headers=headers, json={**body, "diningOption": changed}), 409, "idempotency-conflict")

    orders = env.client.get("/kiosk/state", headers=env.kiosk).json()["orders"]
    assert [(entry["orderId"], entry["diningOption"]) for entry in orders] == [(order["orderId"], dining_option)]
    assert env.client.get(f"/orders/{order['orderId']}", headers=phone).json()["diningOption"] == dining_option


def test_order_numbers_count_up_and_restart_each_korean_day(env):
    numbers = []
    for advance in [0, 60_000, 13 * 60 * 60_000]:  # 11:00, 11:01, then next day 00:01 KST
        env.clock.advance(advance)
        phone, session_id = connected(env)
        res = env.client.post(f"/sessions/{session_id}/order", json={"items": AMERICANO}, headers=phone)
        numbers.append(res.json()["orderNumber"])
    assert numbers == [1, 2, 1]


def test_wrong_or_expired_bluetooth_token_cannot_connect(env):
    phone = new_phone(env)
    token = heartbeat(env)
    error(connect(env, phone, "ZZZZZZZZ"), 403, "token-invalid")
    env.clock.advance(config.TOKEN_TTL_MS + 1)
    error(connect(env, phone, token), 403, "token-invalid")
    error(connect(env, phone, token, kiosk_id="gk01"), 400, "bad-kiosk-id")
    error(connect(env, phone, "short"), 400, "bad-token")
    error(connect(env, phone, token, kiosk_id="NONE"), 404, "kiosk-not-found")


def test_token_rotates_every_30s_and_previous_still_works(env):
    first = heartbeat(env)
    env.clock.advance(10_000)
    assert heartbeat(env) == first, "no rotation within 30 s"
    env.clock.advance(config.TOKEN_REFRESH_MS)
    assert heartbeat(env) != first
    assert connect(env, new_phone(env), first).status_code == 201


def test_one_phone_per_kiosk_reconnect_and_idle_takeover(env):
    alice, session_id = connected(env)
    token = heartbeat(env)
    bob = new_phone(env)
    error(connect(env, bob, token), 409, "kiosk-busy")
    assert connect(env, alice, token).json()["sessionId"] == session_id, "same phone gets the same session"

    env.clock.advance(config.SESSION_IDLE_MS + 1)
    res = connect(env, bob)
    assert res.status_code == 201 and res.json()["sessionId"] != session_id
    assert env.client.get(f"/sessions/{session_id}", headers=alice).json()["status"] == "expired"
    error(env.client.post(f"/sessions/{session_id}/order", json={"items": AMERICANO}, headers=alice), 409, "session-expired")


def test_help_request_and_staff_resolves_it(env):
    phone, session_id = connected(env)
    assert env.client.post(f"/sessions/{session_id}/help", headers=phone).json()["type"] == "help"
    assert env.client.get("/kiosk/session", headers=env.kiosk).json()["helpRequested"] is True
    error(env.client.post(f"/kiosk/sessions/{session_id}/resolve-help", headers=env.other_kiosk), 404, "session-not-found")
    assert env.client.post(f"/kiosk/sessions/{session_id}/resolve-help", headers=env.kiosk).json()["type"] == "help_resolved"
    assert env.client.get(f"/sessions/{session_id}", headers=phone).json()["helpRequested"] is False


def test_either_side_can_end_the_session(env):
    phone, session_id = connected(env)
    error(env.client.post(f"/sessions/{session_id}/end", headers=new_phone(env)), 403, "not-your-session")
    assert env.client.post(f"/kiosk/sessions/{session_id}/end", headers=env.kiosk).json()["status"] == "ended"
    assert env.client.get("/kiosk/session", headers=env.kiosk).json() is None
    error(env.client.put(f"/sessions/{session_id}/cart", json={"items": []}, headers=phone), 409, "session-expired")

    phone2, session2 = connected(env)
    assert env.client.post(f"/sessions/{session2}/end", headers=phone2).json()["status"] == "ended"


def test_cancel_only_before_staff_accepts_and_stores_are_separate(env):
    phone, session_id = connected(env)
    order_id = env.client.post(f"/sessions/{session_id}/order", json={"items": AMERICANO}, headers=phone).json()["orderId"]
    error(env.client.post(f"/orders/{order_id}/cancel", headers=new_phone(env)), 404, "order-not-found")
    error(
        env.client.post(f"/kiosk/orders/{order_id}/status", json={"status": "accepted"}, headers=env.other_kiosk),
        404,
        "order-not-found",
    )
    assert env.client.get("/kiosk/orders", headers=env.other_kiosk).json() == []
    assert env.client.post(f"/orders/{order_id}/cancel", headers=phone).json()["status"] == "cancelled"
    error(env.client.post(f"/kiosk/orders/{order_id}/status", json={"status": "accepted"}, headers=env.kiosk), 409, "bad-transition")

    phone2, session2 = connected(env)
    order2 = env.client.post(f"/sessions/{session2}/order", json={"items": AMERICANO}, headers=phone2).json()["orderId"]
    env.client.post(f"/kiosk/orders/{order2}/status", json={"status": "accepted"}, headers=env.kiosk)
    error(env.client.post(f"/orders/{order2}/cancel", headers=phone2), 409, "too-late-to-cancel")


def test_roles_and_tokens_are_enforced(env):
    phone, session_id = connected(env)
    error(env.client.post("/kiosk/heartbeat", headers=phone), 401, "not-kiosk")
    error(env.client.post("/sessions", json={"kioskId": "GK01", "token": heartbeat(env)}, headers=env.kiosk), 401, "not-signed-in")
    error(env.client.post("/sessions", json={"kioskId": "GK01", "token": heartbeat(env)}), 401, "not-signed-in")
    error(env.client.post("/kiosk/heartbeat", headers={"Authorization": "Bearer ksk_made_up"}), 401, "not-kiosk")
    error(env.client.post(f"/sessions/{session_id}/order", json={"items": AMERICANO}, headers=new_phone(env)), 403, "not-your-session")


def test_request_problems_return_clear_errors(env):
    phone, session_id = connected(env)
    url = f"/sessions/{session_id}/order"
    error(env.client.post(url, json={"items": AMERICANO, "paymentMethod": "bitcoin"}, headers=phone), 400, "bad-payment-method")
    error(env.client.post(url, json={}, headers=phone), 400, "bad-request")
    error(env.client.post(url, json={"items": [{"itemId": "americano", "qty": 1}]}, headers=phone), 400, "missing-option")
    error(env.client.post(url, json={"items": [{"itemId": "cheesecake", "qty": 1}]}, headers=phone), 409, "item-unavailable")


def test_staff_can_mark_items_sold_out(env):
    phone, session_id = connected(env)
    res = env.client.put("/kiosk/menu/americano/availability", json={"available": False}, headers=env.kiosk)
    assert res.json() == {"itemId": "americano", "available": False}
    menu = {m["id"]: m for m in env.client.get("/stores/gist-cafe").json()["menu"]}
    assert menu["americano"]["available"] is False
    error(env.client.put(f"/sessions/{session_id}/cart", json={"items": AMERICANO}, headers=phone), 409, "item-unavailable")
    env.client.put("/kiosk/menu/americano/availability", json={"available": True}, headers=env.kiosk)
    assert env.client.put(f"/sessions/{session_id}/cart", json={"items": AMERICANO}, headers=phone).status_code == 200
    error(env.client.put("/kiosk/menu/nope/availability", json={"available": False}, headers=env.kiosk), 404, "unknown-item")


def test_staff_can_pause_and_resume_phone_orders(env):
    phone, session_id = connected(env)
    assert env.client.put(f"/sessions/{session_id}/cart", json={"items": AMERICANO}, headers=phone).status_code == 200
    assert env.client.get("/stores/gist-cafe").json()["orderingPaused"] is False

    with env.client.websocket_connect(f"/ws/kiosk?token={env.kiosk_key}") as kiosk_ws:
        res = env.client.put("/kiosk/ordering", json={"paused": True}, headers=env.kiosk)
        assert res.status_code == 200, res.text
        assert res.json() == {"storeId": "gist-cafe", "orderingPaused": True}
        live = kiosk_ws.receive_json()
        assert (live["type"], live["orderingPaused"]) == ("ordering", True)

    store = env.client.get("/stores/gist-cafe").json()
    assert store["orderingPaused"] is True
    assert store["menu"], "menus stay visible while paused"
    assert env.client.get("/kiosk/state", headers=env.kiosk).json()["store"]["orderingPaused"] is True
    error(connect(env, new_phone(env)), 409, "ordering-paused")
    # A phone already connected can keep its cart but cannot send the order.
    assert env.client.put(f"/sessions/{session_id}/cart", json={"items": AMERICANO}, headers=phone).status_code == 200
    error(env.client.post(f"/sessions/{session_id}/order", json={"items": AMERICANO}, headers=phone), 409, "ordering-paused")
    # Other stores are unaffected, and other kiosks cannot pause this one.
    assert connect(env, new_phone(env), token=env.client.post("/kiosk/heartbeat", headers=env.other_kiosk).json()["token"], kiosk_id="XK01").status_code == 201
    assert env.client.get("/stores/gist-cafe").json()["orderingPaused"] is True
    assert env.client.put("/kiosk/ordering", json={"paused": False}, headers=env.other_kiosk).json()["storeId"] == "other-cafe"
    assert env.client.get("/stores/gist-cafe").json()["orderingPaused"] is True
    error(env.client.put("/kiosk/ordering", json={"paused": False}, headers=phone), 401, "not-kiosk")

    assert env.client.put("/kiosk/ordering", json={"paused": False}, headers=env.kiosk).json()["orderingPaused"] is False
    res = env.client.post(f"/sessions/{session_id}/order", json={"items": AMERICANO}, headers=phone)
    assert res.status_code == 201, res.text


def test_a_sent_order_replays_even_after_ordering_is_paused(env):
    phone, session_id = connected(env)
    env.client.put(f"/sessions/{session_id}/cart", json={"items": AMERICANO}, headers=phone)
    headers = {**phone, "Idempotency-Key": f"order:{session_id}"}
    first = env.client.post(f"/sessions/{session_id}/order", json={"items": AMERICANO}, headers=headers)
    assert first.status_code == 201
    env.client.put("/kiosk/ordering", json={"paused": True}, headers=env.kiosk)
    again = env.client.post(f"/sessions/{session_id}/order", json={"items": AMERICANO}, headers=headers)
    assert again.status_code == 201 and again.json()["orderId"] == first.json()["orderId"]


def test_store_info_for_accessibility_and_menus(env):
    stores = {s["storeId"]: s for s in env.client.get("/stores").json()}
    gist = stores["gist-cafe"]
    assert gist["menuSuggestions"][0]["name"] == env.client.get("/stores/gist-cafe").json()["menu"][0]["name"]
    assert "menu" not in gist
    assert gist["location"] == {"lat": 35.2286, "lng": 126.8436}
    assert gist["orderingMethods"] == ["kiosk", "phone", "staff"]
    assert "stepFreeEntrance" in gist["accessibility"]
    menu = env.client.get("/stores/gist-cafe").json()["menu"]
    assert [m["id"] for m in menu][:2] == ["americano", "cafe-latte"]
    error(env.client.get("/stores/nope"), 404, "store-not-found")
    assert env.client.get("/kiosks/GK01").json()["name"] == "키오스크 1"


def test_seeded_menu_photos_are_served_at_their_database_urls(env):
    menu = env.client.get("/stores/gist-cafe").json()["menu"]
    photos = {item["id"]: item["imageUrl"] for item in menu if item.get("imageUrl")}
    assert set(photos) == {"americano", "cafe-latte", "vanilla-latte", "grapefruit-ade"}
    for url in photos.values():
        photo = env.client.get(url)
        assert photo.status_code == 200
        assert photo.headers["content-type"] == "image/jpeg"
        assert photo.content.startswith(b"\xff\xd8\xff")


def test_store_pickup_location_and_photos(env):
    from scripts.seed import load_store

    store = {
        "storeId": "photo-cafe",
        "store": {
            "name": "사진 카페",
            "pickupLocation": "카운터 오른쪽 낮은 선반, 높이 약 75cm",
            "imageUrl": "https://example.com/store.jpg",
            "phone": "062-715-0000",
            "hours": "09:00–21:00",
            "hoursEn": "9 AM – 9 PM",
        },
        "menu": [{"id": "tea", "name": "녹차", "price": 3000, "imageUrl": "https://example.com/tea.jpg"}],
    }
    with env.db() as db:
        load_store(db, store)
    info = env.client.get("/stores/photo-cafe").json()
    assert info["pickupLocation"] == "카운터 오른쪽 낮은 선반, 높이 약 75cm"
    assert info["imageUrl"] == "https://example.com/store.jpg"
    assert info["menu"][0]["imageUrl"] == "https://example.com/tea.jpg"
    assert (info["phone"], info["hours"], info["hoursEn"]) == ("062-715-0000", "09:00–21:00", "9 AM – 9 PM")
    listed = {s["storeId"]: s for s in env.client.get("/stores").json()}
    assert listed["photo-cafe"]["imageUrl"] == "https://example.com/store.jpg"
    assert listed["gist-cafe"]["imageUrl"] == "/media/stores/gist-cafe-eden.png"
    photo = env.client.get(listed["gist-cafe"]["imageUrl"])
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/png"

    # Photos are served from media/; seed files must point at real files there.
    assert env.client.get("/media/README.md").status_code == 200
    with env.db() as db:
        for bad in ("http://example.com/a.jpg", "media/a.jpg", "/media/missing.jpg"):
            with pytest.raises(ValueError, match="imageUrl|not found"):
                load_store(db, {**store, "store": {**store["store"], "imageUrl": bad}})
        with pytest.raises(ValueError, match="phone"):
            load_store(db, {**store, "store": {**store["store"], "phone": "call us"}})


def test_nearby_stores_for_the_map(env):
    # At the cafe: inside its 50 m geofence. other-cafe has no location, so it never shows.
    at_cafe = env.client.get("/stores/nearby", params={"lat": 35.2286, "lng": 126.8436}).json()
    assert [(s["storeId"], s["distanceM"], s["insideGeofence"]) for s in at_cafe] == [("gist-cafe", 0, True)]
    assert "menu" not in at_cafe[0]

    # About 100 m north: listed with its distance, but not arrived yet.
    walking = env.client.get("/stores/nearby", params={"lat": 35.2295, "lng": 126.8436}).json()
    assert walking[0]["insideGeofence"] is False
    assert 95 <= walking[0]["distanceM"] <= 105

    # Outside the search radius: nothing.
    assert env.client.get("/stores/nearby", params={"lat": 35.2295, "lng": 126.8436, "radiusM": 50}).json() == []

    error(env.client.get("/stores/nearby", params={"lat": 91, "lng": 0}), 400, "bad-request")
    error(env.client.get("/stores/nearby"), 400, "bad-request")


def test_live_update_connections_check_who_is_listening(env):
    phone, session_id = connected(env)
    for url, code in [
        ("/ws/kiosk?token=ksk_wrong", 4401),
        ("/ws/kiosk", 4401),
        (f"/ws/sessions/{session_id}?token=dev_wrong", 4401),
        (f"/ws/sessions/{session_id}?token={new_phone(env)['Authorization'].split()[1]}", 4403),
    ]:
        with pytest.raises(WebSocketDisconnect) as closed:
            with env.client.websocket_connect(url) as ws:
                ws.receive_json()
        assert closed.value.code == code, url


def test_health_endpoints_still_work(env):
    assert env.client.get("/").json() == {"message": "Galjido API is running"}
    assert env.client.get("/health").json() == {"status": "ok"}


def test_websocket_waiting_for_the_database_does_not_freeze_the_server(env):
    """A WebSocket's token check must not block the event loop while SQLite is locked."""
    import sqlite3
    import threading
    import time

    from app import db as database

    if database.engine.dialect.name != "sqlite":
        pytest.skip("holds a SQLite file lock")

    locked = threading.Event()

    def hold_lock():
        conn = sqlite3.connect(database.engine.url.database, isolation_level=None)
        conn.execute("BEGIN IMMEDIATE")
        locked.set()
        time.sleep(1.5)
        conn.execute("ROLLBACK")
        conn.close()

    def open_kiosk_socket():
        with env.client.websocket_connect(f"/ws/kiosk?token={env.kiosk_key}"):
            pass

    holder = threading.Thread(target=hold_lock)
    holder.start()
    locked.wait()
    socket = threading.Thread(target=open_kiosk_socket)
    socket.start()
    time.sleep(0.2)  # the socket is now waiting for the lock

    started = time.monotonic()
    assert env.client.get("/health").status_code == 200
    assert time.monotonic() - started < 0.5

    holder.join()
    socket.join()


def test_session_help_state_and_ordered_payload_fields(env):
    phone, session_id = connected(env)
    assert env.client.get(f"/sessions/{session_id}", headers=phone).json()["helpState"] == "idle"
    assert env.client.post(f"/sessions/{session_id}/help", headers=phone).status_code == 200
    assert env.client.get(f"/sessions/{session_id}", headers=phone).json()["helpState"] == "sent"
    assert env.client.post(f"/kiosk/sessions/{session_id}/resolve-help", headers=env.kiosk).status_code == 200
    assert env.client.get(f"/sessions/{session_id}", headers=phone).json()["helpState"] == "acknowledged"

    items = [{"itemId": "americano", "qty": 1, "options": {"temp": "ice", "size": "regular"}}]
    cart = env.client.put(f"/sessions/{session_id}/cart", json={"items": items}, headers=phone).json()
    order = env.client.post(
        f"/sessions/{session_id}/order",
        json={"items": items, "paymentMethod": "counter", "note": "", "quoteId": cart["quoteId"]},
        headers=phone,
    ).json()
    assert order["lines"] == cart["lines"]
    assert isinstance(order["createdAtMs"], int)
    assert isinstance(order["updatedAtMs"], int)

@pytest.mark.parametrize("method", ["counter", "kiosk", "card", "kakaopay", "tosspay", "naverpay"])
def test_checkout_method_survives_order_and_staff_lookup(env, method, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    phone, session_id = connected(env)
    cart = env.client.put(f"/sessions/{session_id}/cart", json={"items": AMERICANO}, headers=phone).json()
    response = env.client.post(
        f"/sessions/{session_id}/order",
        json={"items": AMERICANO, "paymentMethod": method, "simulatePayment": True, "quoteId": cart["quoteId"]},
        headers=phone,
    )
    assert response.status_code == 201, response.text
    order = response.json()
    assert order["simulatedApprovedAmount"] == cart["total"]
    assert order["paymentMethod"] == method
    assert env.client.get(f"/orders/{order['orderId']}", headers=phone).json()["paymentMethod"] == method
    assert env.client.get("/kiosk/orders", headers=env.kiosk).json()[0]["paymentMethod"] == method


def test_switch_store_only_replaces_cart_after_destination_accepts(env):
    phone, old_id = connected(env)
    previous = env.client.put(f"/sessions/{old_id}/cart", headers=phone, json={"items": AMERICANO}).json()
    path = "/stores/other-cafe/cart"
    tea = {"items": [{"itemId": "tea", "qty": 1, "options": {}}]}
    env.client.put("/kiosk/ordering", headers=env.other_kiosk, json={"paused": True})
    error(env.client.put(path, headers=phone, json=tea), 409, "ordering-paused")
    env.client.put("/kiosk/ordering", headers=env.other_kiosk, json={"paused": False})
    error(env.client.put(path, headers=phone, json={"items": AMERICANO}), 404, "unknown-item")
    original = env.client.get(f"/sessions/{old_id}", headers=phone).json()
    assert original["status"] == "active" and original["cart"]["quoteId"] == previous["quoteId"]
    accepted = env.client.put(path, headers=phone, json=tea).json()
    assert accepted["cart"]["total"] == 3000
    assert env.client.put(path, headers=phone, json=tea).json()["sessionId"] == accepted["sessionId"]


def test_live_checkout_accepts_payment_at_cafe_and_rejects_simulation(env):
    phone, session_id = connected(env)
    path = f"/sessions/{session_id}/order"
    for fields in [{"simulatePayment": True}, {"paymentMethod": "card"}]:
        error(env.client.post(path, headers=phone, json={"items": AMERICANO, **fields}), 400, "bad-payment-method")
    response = env.client.post(path, headers=phone, json={"items": AMERICANO, "paymentMethod": "counter"})
    assert response.status_code == 201
    assert response.json()["simulatedApprovedAmount"] is None


def test_counter_order_keeps_quoted_option_prices_through_kiosk_and_history(env):
    phone = new_phone(env)
    assert env.client.get("/orders", headers=phone).json() == []
    session = env.client.post("/stores/gist-cafe/sessions", headers=phone).json()
    url = f"/sessions/{session['sessionId']}"
    items = [{"itemId": "cafe-latte", "qty": 2, "options": {"temp": "ice", "milk": "oat"}}]
    quote = env.client.put(f"{url}/cart", json={"items": items}, headers=phone).json()
    [line] = quote["lines"]
    assert [(choice["choiceId"], choice["priceDelta"]) for choice in line["options"]] == [
        ("ice", 0), ("oat", 500),
    ]
    assert quote["total"] == 8000
    assert env.client.get("/orders", headers=phone).json() == []

    placed = env.client.post(
        f"{url}/order",
        headers={**phone, "Idempotency-Key": f"order:{session['sessionId']}"},
        json={"items": items, "quoteId": quote["quoteId"], "paymentMethod": "counter"},
    )
    assert placed.status_code == 201, placed.text
    order_id = placed.json()["orderId"]
    [queued] = env.client.get("/kiosk/orders", headers=env.kiosk).json()
    assert queued["orderId"] == order_id
    assert queued["paymentMethod"] == "counter"
    assert queued["lines"] == quote["lines"]
    for status in ("accepted", "preparing", "ready", "picked_up"):
        changed = env.client.post(f"/kiosk/orders/{order_id}/status", headers=env.kiosk, json={"status": status})
        assert changed.status_code == 200, changed.text
        [entry] = env.client.get("/orders", headers=phone).json()
        details = env.client.get(f"/orders/{entry['orderId']}", headers=phone).json()
        assert entry["orderId"] == order_id
        assert entry["status"] == details["status"] == status
        assert details["lines"] == quote["lines"]


def test_preorder_help_is_queued_for_its_venue_until_acknowledged(env):
    phone = new_phone(env)
    session = env.client.post("/stores/gist-cafe/sessions", headers=phone).json()
    session_id = session["sessionId"]
    path = f"/sessions/{session_id}"
    acknowledge = f"/kiosk/sessions/{session_id}/resolve-help"
    error(env.client.post(acknowledge, headers=env.kiosk), 409, "no-help-request")
    assert env.client.get(path, headers=phone).json()["helpState"] == "idle"

    for _ in range(2):
        assert env.client.post(f"{path}/help", headers=phone).status_code == 200
    assert env.client.get(path, headers=phone).json()["helpState"] == "sent"
    assert env.client.get("/kiosk/state", headers=env.kiosk).json()["helpRequests"] == [
        {"sessionId": session_id, "orderNumber": None}
    ]
    assert env.client.get("/kiosk/state", headers=env.other_kiosk).json()["helpRequests"] == []
    error(env.client.post(acknowledge, headers=env.other_kiosk), 404, "session-not-found")

    received = env.client.post(acknowledge, headers=env.kiosk).json()
    env.clock.advance(1000)
    assert env.client.post(acknowledge, headers=env.kiosk).json() == received
    assert env.client.get("/kiosk/state", headers=env.kiosk).json()["helpRequests"] == []
    assert env.client.get(path, headers=phone).json()["helpState"] == "acknowledged"
    assert env.client.post(f"{path}/help", headers=phone).status_code == 200
    assert env.client.get(path, headers=phone).json()["helpState"] == "sent"


BOARDS = {"ab": 4, "ac": 3.6, "bc": 3.2, "cSide": "right", "forwardHeading": 40,
          "rssiAt1m": {"a": -59, "b": -61, "c": -60}}


def test_staff_save_the_board_layout_and_phones_read_it(env):
    assert env.client.get("/kiosks/GK01").json()["boards"] is None
    res = env.client.put("/kiosk/boards", json=BOARDS, headers=env.kiosk)
    assert res.status_code == 200, res.text
    assert res.json() == BOARDS
    # Phones read it without a kiosk key, from the kiosk id they hear (LKGK01…).
    assert env.client.get("/kiosks/GK01").json()["boards"] == BOARDS
    # Saving again replaces it; another kiosk's layout is separate.
    moved = {**BOARDS, "cSide": "left", "forwardHeading": 300}
    assert env.client.put("/kiosk/boards", json=moved, headers=env.kiosk).json() == moved
    assert env.client.get("/kiosks/GK01").json()["boards"] == moved
    assert env.client.get("/kiosks/XK01").json()["boards"] is None


def test_board_layout_is_checked_and_needs_the_kiosk_key(env):
    assert env.client.put("/kiosk/boards", json=BOARDS).status_code == 401
    in_a_line = {**BOARDS, "ab": 4, "ac": 2, "bc": 2}
    error(env.client.put("/kiosk/boards", json=in_a_line, headers=env.kiosk), 400, "boards-not-a-triangle")
    impossible = {**BOARDS, "ab": 1, "ac": 1, "bc": 5}
    error(env.client.put("/kiosk/boards", json=impossible, headers=env.kiosk), 400, "boards-not-a-triangle")
    too_close = {**BOARDS, "ab": 0.5}
    assert env.client.put("/kiosk/boards", json=too_close, headers=env.kiosk).status_code == 400
    bad_heading = {**BOARDS, "forwardHeading": 360}
    assert env.client.put("/kiosk/boards", json=bad_heading, headers=env.kiosk).status_code == 400
    assert env.client.get("/kiosks/GK01").json()["boards"] is None


def test_a_second_cafe_on_another_floor_has_its_own_kiosk(env):
    import json
    from pathlib import Path

    from scripts.seed import load_store

    second = json.loads((Path(__file__).resolve().parent.parent / "seed" / "gist-cafe-2f.json").read_text(encoding="utf-8"))
    with env.db() as db:
        load_store(db, second)
        db.commit()
    first = env.client.get("/kiosks/GK01").json()
    upstairs = env.client.get("/kiosks/GK02").json()
    assert (first["storeId"], first["floor"], first["storeName"]) == ("gist-cafe", 1, "GIST 카페 이든")
    assert (upstairs["storeId"], upstairs["floor"]) == ("gist-cafe-2f", 2)
    assert upstairs["storeName"] == "GIST 2층 카페 (데모)"
