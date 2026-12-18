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


def test_matches_the_official_example():
    assert pix.br_code("123e4567-e12b-12d1-a456-426655440000", "Fulano de Tal", "BRASILIA") == OFFICIAL


def test_crc_check_value():
    assert pix.crc16("123456789") == "29B1"  # the standard check value of this CRC


def test_parse_finds_the_fields_and_no_amount():
    fields = pix.parse(OFFICIAL)
    assert (fields["59"], fields["60"], fields["53"]) == ("Fulano de Tal", "BRASILIA", "986")
    assert "54" not in fields  # no fixed amount
    assert pix.parse_account(OFFICIAL)["01"] == "123e4567-e12b-12d1-a456-426655440000"


def test_a_changed_code_is_refused():
    with pytest.raises(ValueError, match="CRC"):
        pix.parse(OFFICIAL.replace("Fulano", "Sicrano"))


@pytest.mark.parametrize(
    ("name", "city"),
    [("", "CITY"), ("A" * 26, "CITY"), ("João", "CITY"), ("Name", "C" * 16), ("[NOME]", "X")],
)
def test_bad_name_or_city_is_refused(name, city):
    with pytest.raises(ValueError):
        pix.br_code("key", name, city)
