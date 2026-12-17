"""Translation table consistency, and every UI string in the code being translated."""

import ast
import re
import string
from pathlib import Path

import pytest

from tapo_c200 import i18n

SOURCE = Path(i18n.__file__).parent


def _placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


@pytest.mark.parametrize("row", i18n._TABLE, ids=lambda row: row[0][:40])
def test_rows_are_complete_and_keep_placeholders(row):
    english, portuguese, spanish = row
    assert english and portuguese and spanish
    assert _placeholders(portuguese) == _placeholders(english)
    assert _placeholders(spanish) == _placeholders(english)


def test_no_duplicate_keys():
    keys = [row[0] for row in i18n._TABLE]
    assert len(keys) == len(set(keys))


def _translated_literals() -> set[str]:
    """English strings passed to tr() anywhere in the package."""
    constants = {
        name: value for name, value in vars(i18n).items() if name.isupper() and isinstance(value, str)
    }
    found = set()
    for path in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "tr" and node.args):
                continue
            argument = node.args[0]
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                found.add(argument.value)
            elif isinstance(argument, ast.Attribute) and argument.attr in constants:
                found.add(constants[argument.attr])
            elif isinstance(argument, ast.Name) and argument.id in constants:
                found.add(constants[argument.id])
    return found


def test_every_ui_string_has_translations():
    keys = {row[0] for row in i18n._TABLE}
    missing = sorted(_translated_literals() - keys)
    assert not missing, "add these to i18n._TABLE:\n" + "\n".join(missing)


def test_no_unused_translations():
    unused = sorted({row[0] for row in i18n._TABLE} - _translated_literals())
    assert not unused, "unused entries in i18n._TABLE:\n" + "\n".join(unused)


def test_tr_formats_and_falls_back_to_english():
    try:
        i18n.set_language("pt_BR")
        assert i18n.tr("Photo saved to {path}", path="/x") == "Foto salva em /x"
        assert i18n.tr("Not in the table") == "Not in the table"
        i18n.set_language("es")
        assert i18n.current_language() == "es"
    finally:
        i18n.set_language("en")


def test_resolve_uses_the_system_locale(monkeypatch):
    from PySide6.QtCore import QLocale

    monkeypatch.setattr(QLocale, "system", lambda: QLocale("es_AR"))
    assert i18n.resolve("auto") == "es"
    monkeypatch.setattr(QLocale, "system", lambda: QLocale("de_DE"))
    assert i18n.resolve("auto") == "en"
    assert i18n.resolve("pt_BR") == "pt_BR"


def test_language_names_are_native():
    assert re.search("Português", i18n.LANGUAGES["pt_BR"])
