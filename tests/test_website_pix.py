"""The Pix donation code of the landing page (website/pix.py)."""

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "website_pix", Path(__file__).parent.parent / "website" / "pix.py"
)
assert _spec and _spec.loader
pix = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pix)

# Example from Banco Central's "Manual de Padrões para Iniciação do Pix".
OFFICIAL = (
    "00020126580014br.gov.bcb.pix0136123e4567-e12b-12d1-a456-426655440000"
    "5204000053039865802BR5913Fulano de Tal6008BRASILIA62070503***63041D3D"
)


RANDOM_KEY = "123e4567-e12b-12d1-a456-426655440000"


def with_crc(body: str) -> str:
    return body + pix.crc16(body)


def test_accepts_the_official_example():
    assert pix.check_donation_code(OFFICIAL) == OFFICIAL
    fields = pix.parse(OFFICIAL)
    assert (fields["59"], fields["60"], fields["53"]) == ("Fulano de Tal", "BRASILIA", "986")


def test_crc_check_value():
    assert pix.crc16("123456789") == "29B1"  # the standard check value of this CRC


def test_a_changed_code_is_refused():
    with pytest.raises(ValueError, match="CRC"):
        pix.parse(OFFICIAL.replace("Fulano", "Sicrano"))


def test_a_personal_key_is_refused_without_repeating_it():
    body = OFFICIAL[:-4].replace(
        f"26580014br.gov.bcb.pix0136{RANDOM_KEY}", "26330014br.gov.bcb.pix011100000000000"
    )
    with pytest.raises(ValueError, match="random key") as error:
        pix.check_donation_code(with_crc(body))
    assert "00000000000" not in str(error.value)


def test_a_fixed_amount_is_refused():
    body = OFFICIAL[:-4].replace("5303986", "5303986540520.00")
    with pytest.raises(ValueError, match="fixed amount"):
        pix.check_donation_code(with_crc(body))


def test_the_published_code_is_accepted():
    donations = (Path(__file__).parent.parent / "website" / "donations.toml").read_text(encoding="utf-8")
    code = next(line for line in donations.splitlines() if line.startswith("code = ")).split('"')[1]
    assert pix.check_donation_code(code) == code
