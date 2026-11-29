"""Request bodies, camelCase on the wire."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ConnectIn(CamelModel):
    kiosk_id: str
    token: str


class CartIn(CamelModel):
    items: list[Any]  # validated in logic.build_order_lines for specific error codes


DiningOption = Literal["dine_in", "takeaway"]


class OrderIn(CamelModel):
    items: list[Any]
    quote_id: str | None = None
    simulate_payment: bool = False
    payment_method: str = "counter"
    dining_option: DiningOption | None = None
    note: str = ""


class StatusIn(CamelModel):
    status: str  # accepted | preparing | ready | picked_up | cancelled


class OrderingIn(CamelModel):
    paused: bool


class AvailabilityIn(CamelModel):
    available: bool


class BoardCalibration(CamelModel):
    """Signal strength (dBm) one metre from each board: kiosk (a), B and C."""

    a: int = Field(ge=-100, le=-20)
    b: int = Field(ge=-100, le=-20)
    c: int = Field(ge=-100, le=-20)


class BoardLayoutIn(CamelModel):
    """Where the kiosk board and position boards B and C stand, measured by staff.

    Distances are in metres between the boards. Standing at the kiosk board and facing
    board B ("forward"), `cSide` says whether C is to the left or right, and
    `forwardHeading` is the compass heading of forward.
    """

    ab: float = Field(ge=1, le=50)
    ac: float = Field(ge=1, le=50)
    bc: float = Field(ge=1, le=50)
    c_side: Literal["left", "right"]
    forward_heading: int = Field(ge=0, lt=360)
    # Explicit: the camelCase generator would make this "rssiAt1M".
    rssi_at_1m: BoardCalibration = Field(alias="rssiAt1m")
