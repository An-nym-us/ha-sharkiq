"""Tests for older models whose rooms are named zones, such as the RV1100A."""

import base64
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.sharkiq.sharkiq_lib import SkegoxVacuum
from custom_components.sharkiq.sharkiq_lib.skegox import SkegoxApi, encode_zone_job

from .test_skegox_vacuum import DEVICE_ID, HOUSEHOLD, MARD, device_state

FLOOR = "1A2B3C4D"
SQUARE = [[0, 0], [1, 0], [1, 1], [0, 1]]
ZONE_MAP = {
    "floor_id": FLOOR,
    "degrees_rotation": 0,
    "noGoZones": [],
    "goZones": [{"name": name, "points": SQUARE} for name in ("Kitchen", "Pantry", "Café")] + [{"points": SQUARE}, None],
}


async def make_vacuum(room_map: dict) -> tuple[SkegoxVacuum, AsyncMock]:
    """Return a vacuum on a real SkegoxApi, and the mock that takes its requests."""
    api = SkegoxApi(MagicMock())
    api.async_request = AsyncMock(return_value={})
    api.async_get_property_file = AsyncMock(return_value=json.dumps(room_map).encode())
    state = device_state(Robot_Room_List="", Areas_To_Clean="", AreasToClean_V2="*")
    del state["shadow"]["properties"]["reported"]["AreasToClean_V3"]
    vacuum = SkegoxVacuum(api, HOUSEHOLD, DEVICE_ID, state)
    await vacuum.async_update_rooms()
    return vacuum, api.async_request


def test_job_layout() -> None:
    """The layout is that of commands the SharkClean app wrote for an RV1100A; names and floor are made up."""
    job = base64.b64decode(encode_zone_job(["Kitchen", "Café"], FLOOR))
    assert job == (
        b"\x80\x01\x0b"  # field 16: 11
        b"\xca\x02\x1a"  # field 41: the job, 26 bytes
        b"\x0a\x07Kitchen"  # field 1: a zone
        b"\x0a\x05Caf\xc3\xa9"  # field 1: another zone
        b"\x1a\x081A2B3C4D"  # field 3: the floor id
    )


async def test_zones_are_rooms() -> None:
    vacuum, _ = await make_vacuum(ZONE_MAP)
    assert vacuum.get_room_list() == ["Kitchen", "Pantry", "Café"]
    assert vacuum.floor_id == FLOOR


async def test_rooms_and_start_are_one_request() -> None:
    vacuum, request = await make_vacuum(ZONE_MAP)
    await vacuum.async_clean_rooms(["Pantry"])
    request.assert_awaited_once_with(
        "patch",
        f"/devicesEndUserController/{HOUSEHOLD}/devices/{DEVICE_ID}",
        json={"shadow": {"properties": {"desired": {
            "Areas_To_Clean": encode_zone_job(["Pantry"], FLOOR), "Operating_Mode": 2,
        }}}},
    )
    assert vacuum.last_command_at is not None


@pytest.mark.parametrize(
    ("rooms", "options"), [(["Garage"], {}), (["Pantry"], {"clean_type": "wet"}), (["Pantry"], {"clean_count": 2})]
)
async def test_unsupported_requests_send_nothing(rooms: list[str], options: dict) -> None:
    vacuum, request = await make_vacuum(ZONE_MAP)
    with pytest.raises(ValueError):
        await vacuum.async_clean_rooms(rooms, **options)
    request.assert_not_awaited()


def test_long_names_get_a_two_byte_length() -> None:
    """Names with umlauts and jobs over 127 bytes still decode to what went in."""
    job = base64.b64decode(encode_zone_job(["ü" * 70], FLOOR))
    assert job[:5] == b"\x80\x01\x0b\xca\x02"
    assert job[5:7] == bytes([(153 & 0x7F) | 0x80, 1])  # 1+2+140 name, 1+1+8 floor
    assert job[7:10] == b"\x0a\x8c\x01"


async def test_newer_map_format_still_wins() -> None:
    vacuum, request = await make_vacuum({**MARD, "goZones": ZONE_MAP["goZones"]})
    assert vacuum.rooms == {"AZ_1": "Kitchen", "AZ_2": "Living Room"}
    await vacuum.async_clean_rooms(["Kitchen"])
    assert "UserRoom:AZ_1" in str(request.await_args_list[0])
