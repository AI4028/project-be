"""Response contracts shared by HTTP endpoints and live events."""
from typing import Any, Literal
from pydantic import ConfigDict, Field
from app.schemas import CamelModel, DiningOption


class DeviceOut(CamelModel):
    device_id: str
    token: str


class Location(CamelModel):
    lat: float
    lng: float | None


class StoreOut(CamelModel):
    model_config = ConfigDict(extra='allow')
    store_id: str
    name: str
    name_en: str | None
    address_en: str | None = None
    address: str | None
    location: Location | None
    geofence_radius_m: int | None
    ordering_methods: list[str]
    accessibility: dict[str, Any]
    kiosk_features: dict[str, Any]
    indoor_directions: str | None
    pickup_location: str | None = None
    image_url: str | None = None
    phone: str | None = None
    hours: str | None = None
    hours_en: str | None = None
    has_order_terminal: bool = False
    ordering_paused: bool = False
    menu_suggestions: list[dict[str, str]] | None = None
    menu: list[dict[str, Any]] | None = None
    distance_m: int | None = None
    inside_geofence: bool | None = None


class BoardLayoutOut(CamelModel):
    ab: float
    ac: float
    bc: float
    c_side: Literal['left', 'right']
    forward_heading: int
    rssi_at_1m: dict[str, int] = Field(alias='rssiAt1m')


class KioskOut(CamelModel):
    kiosk_id: str
    store_id: str
    name: str | None
    name_en: str | None
    # The store's name and floor, so a phone that hears a kiosk's boards knows which
    # cafe and floor it is near (two cafes can share a building).
    store_name: str | None = None
    store_name_en: str | None = None
    floor: int | None = None
    boards: BoardLayoutOut | None = None


class TokenOut(CamelModel):
    kiosk_id: str
    token: str
    expires_at_ms: int
    refresh_in_ms: int | None = None


class ChoiceOut(CamelModel):
    option_id: str
    option_name: str
    choice_id: str
    choice_name: str
    price_delta: int


class LineOut(CamelModel):
    item_id: str
    name: str
    name_en: str | None
    qty: int
    options: list[ChoiceOut]
    unit_price: int
    line_total: int


class CartOut(CamelModel):
    quote_id: str | None = None
    lines: list[LineOut]
    total: int
    summary: str


class SessionOut(CamelModel):
    session_id: str
    kiosk_id: str | None
    store_id: str
    status: Literal['active', 'ordered', 'ended', 'expired']
    help_requested: bool
    help_state: Literal['idle', 'sent', 'acknowledged'] = 'idle'
    cart: CartOut
    order_id: str | None
    last_active_at_ms: int


OrderStatus = Literal['submitted', 'accepted', 'preparing', 'ready', 'picked_up', 'cancelled']


class OrderOut(CamelModel):
    order_id: str
    order_number: int
    kiosk_id: str | None
    store_id: str
    session_id: str
    status: OrderStatus
    total: int
    summary: str
    lines: list[LineOut]
    note: str
    simulated_approved_amount: int | None = None
    payment_method: Literal['counter', 'kiosk', 'card', 'kakaopay', 'tosspay', 'naverpay']
    dining_option: DiningOption | None = None
    created_at_ms: int
    updated_at_ms: int
    help_state: Literal['idle', 'sent', 'acknowledged'] = 'idle'
    cancelled_by: Literal['customer', 'staff'] | None = None


class Event(CamelModel):
    kiosk_id: str | None
    session_id: str
    store_id: str
    at_ms: int


class Connected(Event):
    type: Literal['connected']
    kiosk_name: str
    store_name: str | None


class CartEvent(Event, CartOut):
    type: Literal['cart']


class Ordered(Event):
    type: Literal['ordered']
    order_id: str
    order_number: int
    total: int
    summary: str
    lines: list[LineOut] = []
    status: Literal['submitted']
    simulated_approved_amount: int | None = None
    payment_method: Literal['counter', 'kiosk', 'card', 'kakaopay', 'tosspay', 'naverpay']
    dining_option: DiningOption | None = None
    note: str
    created_at_ms: int | None = None
    updated_at_ms: int | None = None


class HelpEvent(Event):
    type: Literal['help', 'help_resolved']
    order_id: str | None = None
    order_number: int | None = None


class Ended(Event):
    type: Literal['ended']
    status: Literal['active', 'ordered', 'ended', 'expired']


class OrderEvent(Event):
    type: Literal['order_status']
    order_id: str
    order_number: int
    status: OrderStatus


class OrderingOut(CamelModel):
    store_id: str
    ordering_paused: bool


class AvailabilityOut(CamelModel):
    item_id: str
    available: bool


class ProximityOut(CamelModel):
    status: Literal['ok']
    distance: float


class HelpRequest(CamelModel):
    session_id: str
    order_number: int | None


class KioskState(CamelModel):
    photo_uploads_enabled: bool = False
    session: SessionOut | None
    orders: list[OrderOut]
    store: StoreOut
    help_requests: list[HelpRequest]


class PhoneState(CamelModel):
    session: SessionOut
    order: OrderOut | None
    store: StoreOut
