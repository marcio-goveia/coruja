"""Checking for new versions: version comparison, the GitHub request and the notice."""

import pytest
import requests
from PySide6.QtGui import QDesktopServices

from coruja import __version__, i18n, updates
from coruja.config import Config
from coruja.ui.settings_dialog import SettingsDialog
from coruja.updates import Release, UpdateChecker

# Taken when the module is imported, before conftest replaces it for every test.
REAL_FETCH = updates.fetch_latest

NEWER = Release("99.0.0", "https://github.com/marcio-goveia/coruja/releases/tag/v99.0.0")
CURRENT = Release(__version__, f"https://github.com/marcio-goveia/coruja/releases/tag/v{__version__}")


@pytest.mark.parametrize(
    ("candidate", "current", "newer"),
    [
        ("2.1.1", "2.1.0", True),
        ("v2.2.0", "2.1.9", True),
        ("2.10.0", "2.9.0", True),  # numbers, not text
        ("3.0.0", "2.99.99", True),
        ("2.1.0", "2.1.0", False),
        ("2.0.9", "2.1.0", False),
        ("2.2.0-rc1", "2.1.0", False),  # pre-releases are never offered
        ("latest", "2.1.0", False),
        ("2.2.0", "dev", False),
    ],
)
def test_is_newer(candidate, current, newer):
    assert updates.is_newer(candidate, current) is newer


def test_download_page_follows_the_language():
    assert updates.download_page("pt_BR") == "https://marcio-goveia.github.io/coruja/pt-br/#download"
    assert updates.download_page("en") == "https://marcio-goveia.github.io/coruja/#download"
    assert updates.download_page("es") == "https://marcio-goveia.github.io/coruja/#download"


class FakeResponse:
    def __init__(self, data, status=200):
        self.data, self.status = data, status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(f"{self.status}")

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


@pytest.fixture
def real_fetch(monkeypatch):
    """The real fetch_latest (conftest replaces it), with requests.get recorded instead of sent."""
    calls = []
    answer: dict[str, object] = {
        "response": FakeResponse({"tag_name": "v9.9.9", "html_url": "https://example.invalid/v9.9.9"})
    }

    def get(url, **kwargs):
        calls.append((url, kwargs))
        if isinstance(answer["response"], Exception):
            raise answer["response"]
        return answer["response"]

    monkeypatch.setattr(requests, "get", get)
    return REAL_FETCH, calls, answer


def test_fetch_sends_only_the_app_version(real_fetch):
    fetch, calls, _answer = real_fetch
    assert fetch() == Release("9.9.9", "https://example.invalid/v9.9.9")
    url, kwargs = calls[0]
    assert url == "https://api.github.com/repos/marcio-goveia/coruja/releases/latest"
    assert kwargs["headers"] == {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"Coruja/{__version__}",
    }
    assert kwargs["timeout"] > 0
    assert set(kwargs) == {"headers", "timeout"}  # no parameters, cookies or other data


@pytest.mark.parametrize(
    "response",
    [
        requests.ConnectionError("offline"),
        FakeResponse({}, status=403),  # e.g. GitHub's rate limit
        FakeResponse(ValueError("not JSON")),
        FakeResponse({"name": "no tag"}),
        FakeResponse(["a list"]),
    ],
)
def test_fetch_failures_are_quiet(real_fetch, response):
    fetch, _calls, answer = real_fetch
    answer["response"] = response
    assert fetch() is None


def make_checker(qtbot, *answers):
    calls: list[int] = []
    queue = list(answers)

    def fetch():
        calls.append(1)
        return queue.pop(0) if queue else None

    checker = UpdateChecker(fetch=fetch)
    found: list[Release] = []
    checker.available.connect(found.append)
    return checker, calls, found


def test_disabled_checker_never_asks(qtbot):
    checker, calls, found = make_checker(qtbot, NEWER)
    checker.check()
    qtbot.wait(100)
    assert calls == [] and found == []


def test_reports_a_newer_release_once(qtbot):
    checker, calls, found = make_checker(qtbot, NEWER, NEWER)
    checker.set_enabled(True)
    checker.check()
    qtbot.waitUntil(lambda: found == [NEWER])
    checker.check()
    qtbot.waitUntil(lambda: len(calls) == 2)
    qtbot.wait(100)
    assert found == [NEWER]  # the same release is not announced again
    assert checker.latest == NEWER


def test_ignores_the_current_version_and_failures(qtbot):
    checker, calls, found = make_checker(qtbot, CURRENT, None)
    checker.set_enabled(True)
    for expected in (1, 2):
        checker.check()
        qtbot.waitUntil(lambda expected=expected: len(calls) == expected and not checker._busy)
    qtbot.wait(100)
    assert found == [] and checker.latest is None


def test_first_check_is_delayed_and_cancelled_when_turned_off(qtbot, monkeypatch):
    monkeypatch.setattr(updates, "FIRST_CHECK_MS", 50)
    checker, calls, _found = make_checker(qtbot, NEWER)
    checker.set_enabled(True)
    checker.set_enabled(False)
    qtbot.wait(300)
    assert calls == []
    checker.set_enabled(True)
    qtbot.waitUntil(lambda: calls == [1])


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: urls.append(url.toString()))
    return urls


def announce(qtbot, window, release):
    window.updates._fetch = lambda: release
    window.updates.check()
    qtbot.waitUntil(lambda: window.updates.latest == release)


def test_notice_in_the_window(qtbot, make_window, opened):
    window = make_window()
    notice = window.nav.update_notice
    assert notice.isHidden()
    announce(qtbot, window, NEWER)
    assert notice.isVisible()
    assert notice.title.text() == "Coruja 99.0.0 is available"
    notice.button.click()
    notice.links.linkActivated.emit("notes")
    assert opened == ["https://marcio-goveia.github.io/coruja/#download", NEWER.notes_url]


def test_download_page_in_portuguese(qtbot, make_window, opened):
    i18n.set_language("pt_BR")
    window = make_window()
    announce(qtbot, window, NEWER)
    assert window.nav.update_notice.title.text() == "O Coruja 99.0.0 está disponível"
    window.nav.update_notice.button.click()
    assert opened == ["https://marcio-goveia.github.io/coruja/pt-br/#download"]


def test_not_now_hides_until_a_newer_version(qtbot, make_window):
    window = make_window()
    notice = window.nav.update_notice
    announce(qtbot, window, NEWER)
    notice.links.linkActivated.emit("later")
    assert notice.isHidden()
    window.updates.latest = None  # as if the daily check found the same version again
    announce(qtbot, window, NEWER)
    assert notice.isHidden()
    newest = Release("100.0.0", "https://example.invalid/v100.0.0")
    announce(qtbot, window, newest)
    assert notice.isVisible()


def test_turned_off_in_settings(qtbot, make_window, monkeypatch):
    window = make_window(check_updates=False)
    assert window.updates._enabled is False
    window.cfg.check_updates = True
    window.updates.set_enabled(True)
    announce(qtbot, window, NEWER)

    def turn_off(dialog):
        dialog.check_updates.setChecked(False)
        dialog._accept()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec", turn_off)
    window.open_settings()
    assert window.cfg.check_updates is False
    assert window.updates._enabled is False
    assert window.nav.update_notice.isHidden()


def test_settings_dialog_keeps_the_choice(qtbot):
    cfg = Config()
    assert cfg.check_updates is True
    dialog = SettingsDialog(cfg)
    qtbot.addWidget(dialog)
    assert dialog.check_updates.isChecked()
    dialog.check_updates.setChecked(False)
    dialog._accept()
    assert cfg.check_updates is False


def test_the_window_checks_soon_after_starting(qtbot, make_window, monkeypatch):
    monkeypatch.setattr(updates, "FIRST_CHECK_MS", 10)
    calls: list[int] = []
    monkeypatch.setattr(updates, "fetch_latest", lambda: calls.append(1))  # conftest: never GitHub
    window = make_window()
    qtbot.waitUntil(lambda: calls == [1])
    assert window.nav.update_notice.isHidden()


def test_a_window_without_the_check_never_asks(qtbot, make_window, monkeypatch):
    monkeypatch.setattr(updates, "FIRST_CHECK_MS", 10)
    calls: list[int] = []
    monkeypatch.setattr(updates, "fetch_latest", lambda: calls.append(1))
    make_window(check_updates=False)
    qtbot.wait(200)
    assert calls == []


def test_pretend_version_for_testing_updates(monkeypatch):
    assert not updates.is_newer(__version__)
    monkeypatch.setenv("CORUJA_PRETEND_VERSION", "0.0.1")
    assert updates.is_newer(__version__)
