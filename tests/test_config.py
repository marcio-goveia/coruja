import json
import stat
import sys

import pytest

from coruja import config
from coruja.config import CameraConfig, Config


def test_defaults_when_no_file():
    cfg = config.load()
    assert cfg == Config()
    assert cfg.cameras == []


def test_round_trip_keeps_secrets_out_of_the_file(isolated_home):
    cam = CameraConfig(
        name="Nursery", host="10.0.0.5", rtsp_user="cam", rtsp_password="p@ss", cloud_password="c"
    )
    other = CameraConfig(host="10.0.0.6", rtsp_password="other")
    config.save(Config(cameras=[cam, other]))

    stored = json.loads(config.config_file().read_text(encoding="utf-8"))
    assert [c["host"] for c in stored["cameras"]] == ["10.0.0.5", "10.0.0.6"]
    assert all("rtsp_password" not in c and "cloud_password" not in c for c in stored["cameras"])
    assert isolated_home[("coruja", f"{cam.id}:rtsp_password")] == "p@ss"

    loaded = config.load()
    assert [c.name for c in loaded.cameras] == ["Nursery", ""]
    assert loaded.cameras[0].rtsp_password == "p@ss"
    assert loaded.cameras[0].cloud_password == "c"
    assert loaded.cameras[1].rtsp_password == "other"
    assert loaded.cameras[0].id == cam.id


def test_single_camera_settings_of_2_0_become_the_first_camera(isolated_home):
    path = config.config_file()
    path.parent.mkdir(parents=True)
    old = {"host": "10.0.0.5", "rtsp_user": "cam", "notify_cry": False, "language": "pt_BR", "volume": 0.5}
    path.write_text(json.dumps(old), encoding="utf-8")
    isolated_home[("coruja", "rtsp_password")] = "secret"
    isolated_home[("coruja", "cloud_password")] = "cloud"

    cfg = config.load()
    assert len(cfg.cameras) == 1
    cam = cfg.cameras[0]
    assert (cam.host, cam.rtsp_user, cam.notify_cry) == ("10.0.0.5", "cam", False)
    assert (cam.rtsp_password, cam.cloud_password) == ("secret", "cloud")
    assert (cfg.language, cfg.volume) == ("pt_BR", 0.5)

    # Saved in the new format right away, passwords under the camera's own entries.
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert "host" not in stored and stored["cameras"][0]["host"] == "10.0.0.5"
    assert isolated_home[("coruja", f"{cam.id}:rtsp_password")] == "secret"
    assert isolated_home[("coruja", "rtsp_password")] == "secret"  # the old entry stays
    assert config.load().cameras[0].rtsp_password == "secret"
    # The 2.0 file is kept, for going back to that version.
    assert json.loads(path.with_name("config-2.0.json").read_text(encoding="utf-8")) == old


def test_forget_camera_secrets(isolated_home):
    cam = CameraConfig(host="h", rtsp_password="p")
    config.save(Config(cameras=[cam]))
    config.forget_camera_secrets(cam.id)
    assert ("coruja", f"{cam.id}:rtsp_password") not in isolated_home


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_file_is_private():
    config.save(Config(cameras=[CameraConfig(host="x")]))
    assert stat.S_IMODE(config.config_file().stat().st_mode) == 0o600


def test_secrets_stay_in_the_file_when_the_keyring_fails(monkeypatch):
    import keyring

    def broken(*_args):
        raise RuntimeError("no secret service")

    monkeypatch.setattr(keyring, "set_password", broken)
    config.save(Config(cameras=[CameraConfig(host="x", rtsp_password="secret")]))
    stored = json.loads(config.config_file().read_text(encoding="utf-8"))
    assert stored["cameras"][0]["rtsp_password"] == "secret"


def test_secrets_stay_in_the_file_without_keyring():
    config.save(Config(cameras=[CameraConfig(host="x", rtsp_password="secret")], use_keyring=False))
    stored = json.loads(config.config_file().read_text(encoding="utf-8"))
    assert stored["cameras"][0]["rtsp_password"] == "secret"


def test_unknown_keys_and_broken_files_are_ignored():
    path = config.config_file()
    path.parent.mkdir(parents=True)
    data = {"cameras": [{"host": "1.2.3.4", "removed_option": True}, "junk"], "removed_app_option": 1}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert [c.host for c in config.load().cameras] == ["1.2.3.4"]

    path.write_text("{not json", encoding="utf-8")
    assert config.load() == Config()


def test_rtsp_url_escapes_credentials():
    cam = CameraConfig(host="10.0.0.5", rtsp_user="me@home", rtsp_password="a/b:c", stream="stream2")
    assert cam.rtsp_url() == "rtsp://me%40home:a%2Fb%3Ac@10.0.0.5:554/stream2"
    assert CameraConfig(host="h").rtsp_url() == "rtsp://h:554/stream1"
    assert CameraConfig(host="h").rtsp_url("stream2") == "rtsp://h:554/stream2"


def test_alerts_need_video_only_for_local_detectors():
    assert CameraConfig(notify_cry=True).alerts_need_video
    assert CameraConfig(notify_cry=False, notify_motion=True, motion_source="local").alerts_need_video
    assert not CameraConfig(notify_cry=False, notify_motion=True, motion_source="camera").alerts_need_video
    assert not CameraConfig(notify_cry=False, notify_motion=False).alerts_need_video
