"""Pix "copy and paste" codes (static BR Code, the format defined by Banco Central do Brasil).

A BR Code is a list of ID + length + value fields that ends with a CRC. Everything is
computed here: the key is never sent to a service.
"""

import re

PIX_DOMAIN = "br.gov.bcb.pix"
MAX_NAME = 25
MAX_CITY = 15
_ALLOWED = re.compile(r"[A-Za-z0-9 .\-]+")


def crc16(data: str) -> str:
    """CRC-16/CCITT-FALSE as four uppercase hex digits."""
    crc = 0xFFFF
    for byte in data.encode("ascii"):
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return f"{crc:04X}"


def field(field_id: str, value: str) -> str:
    if not 1 <= len(value) <= 99:
        raise ValueError(f"field {field_id} must have 1 to 99 characters, not {len(value)}")
    return f"{field_id}{len(value):02}{value}"


def _check(label: str, value: str, limit: int) -> str:
    if not 1 <= len(value) <= limit:
        raise ValueError(f"{label} must have 1 to {limit} characters: {value!r}")
    if not _ALLOWED.fullmatch(value) or value != value.strip():
        raise ValueError(f"{label} must be plain text without accents: {value!r}")
    return value


def br_code(key: str, name: str, city: str) -> str:
    """A reusable code with no amount: the person who pays chooses it."""
    body = (
        field("00", "01")  # payload format
        + field("26", field("00", PIX_DOMAIN) + field("01", key))
        + field("52", "0000")  # merchant category: not informed
        + field("53", "986")  # Brazilian real
        + field("58", "BR")
        + field("59", _check("name", name, MAX_NAME))
        + field("60", _check("city", city, MAX_CITY))
        + field("62", field("05", "***"))  # no transaction id
        + "6304"  # ID and length of the CRC, which covers them too
    )
    return body + crc16(body)


def parse(code: str) -> dict[str, str]:
    """The top-level fields of a BR Code. Raises ValueError if it is malformed."""
    if crc16(code[:-4]) != code[-4:]:
        raise ValueError("wrong CRC")
    return _parse_fields(code)


def _parse_fields(data: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    position = 0
    while position < len(data):
        field_id, length = data[position : position + 2], data[position + 2 : position + 4]
        if not length.isdigit():
            raise ValueError(f"bad length at {position}")
        value = data[position + 4 : position + 4 + int(length)]
        if len(value) != int(length) or field_id in fields:
            raise ValueError(f"bad field {field_id}")
        fields[field_id] = value
        position += 4 + int(length)
    return fields


def parse_account(code: str) -> dict[str, str]:
    """The Pix account fields (domain and key) inside a BR Code."""
    return _parse_fields(parse(code)["26"])
