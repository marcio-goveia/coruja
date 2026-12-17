import json
import stat
import sys

import pytest

from tapo_c200 import config


def test_defaults_when_no_file():
    cfg = config.load()
    assert cfg == config.Config()


def test_round_trip_keeps_secrets_out_of_the_file(isolated_home):
    cfg = config.Config(host="10.0.0.5", rtsp_user="cam", rtsp_password="p@ss", cloud_password="cloud")
    config.save(cfg)

    stored = json.loads(config.config_file().read_text(encoding="utf-8"))
    assert stored["host"] == "10.0.0.5"
    assert "rtsp_password" not in stored
    assert "cloud_password" not in stored
    assert ("tapo-c200-control", "rtsp_password") in isolated_home

    loaded = config.load()
    assert loaded.rtsp_password == "p@ss"
    assert loaded.cloud_password == "cloud"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_file_is_private():
    config.save(config.Config(host="x"))
    assert stat.S_IMODE(config.config_file().stat().st_mode) == 0o600


def test_secrets_stay_in_the_file_when_the_keyring_fails(monkeypatch):
    import keyring

    def broken(*_args):
        raise RuntimeError("no secret service")

    monkeypatch.setattr(keyring, "set_password", broken)
    config.save(config.Config(host="x", rtsp_password="secret"))
    assert json.loads(config.config_file().read_text(encoding="utf-8"))["rtsp_password"] == "secret"


def test_secrets_stay_in_the_file_without_keyring():
    config.save(config.Config(host="x", rtsp_password="secret", use_keyring=False))
    assert json.loads(config.config_file().read_text(encoding="utf-8"))["rtsp_password"] == "secret"


def test_unknown_keys_and_broken_files_are_ignored():
    path = config.config_file()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"host": "1.2.3.4", "removed_option": True}), encoding="utf-8")
    assert config.load().host == "1.2.3.4"

    path.write_text("{not json", encoding="utf-8")
    assert config.load() == config.Config()


def test_rtsp_url_escapes_credentials():
    cfg = config.Config(host="10.0.0.5", rtsp_user="me@home", rtsp_password="a/b:c", stream="stream2")
    assert cfg.rtsp_url == "rtsp://me%40home:a%2Fb%3Ac@10.0.0.5:554/stream2"
    assert config.Config(host="h").rtsp_url == "rtsp://h:554/stream1"
