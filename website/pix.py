"""Checks Pix "copy and paste" codes (static BR Code, defined by Banco Central do Brasil).

A BR Code is a list of ID + length + value fields that ends with a CRC. The code itself is
made in the bank app; these checks run before it is published.
"""

import re

PIX_DOMAIN = "br.gov.bcb.pix"
_RANDOM_KEY = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def crc16(data: str) -> str:
    """CRC-16/CCITT-FALSE as four uppercase hex digits."""
    crc = 0xFFFF
    for byte in data.encode("ascii"):
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return f"{crc:04X}"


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


def check_donation_code(code: str) -> str:
    """Returns the code if it can be published: a random key and no fixed amount.

    The other kinds of key are personal data (CPF, phone, email). The messages do not repeat
    the key, because build logs are public.
    """
    fields = parse(code)
    account = _parse_fields(fields.get("26", ""))
    if account.get("00") != PIX_DOMAIN:
        raise ValueError("not a Pix code")
    if not _RANDOM_KEY.fullmatch(account.get("01", "")):
        raise ValueError("the Pix key must be a random key, not a CPF, phone or email")
    if "54" in fields:
        raise ValueError("the code has a fixed amount; bank apps do not let people change it")
    return code
