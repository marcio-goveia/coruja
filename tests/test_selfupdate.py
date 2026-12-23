"""One-click updates: how the app was installed, the signed download and putting it in place."""

import base64
import functools
import hashlib
import http.server
import io
import os
import subprocess
import sys
import tarfile
import threading
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from coruja import selfupdate
from coruja.selfupdate import Installation, Kind, PreparedUpdate, UpdateError, Updater
from coruja.updates import Release

from .test_updates import announce

VERSION = "9.9.9"
ROOT = Path(__file__).parent.parent
GONE = 0x3FFFFFF0  # a process id that does not exist (the app has quit)
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell script")


def _public(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


KEY = Ed25519PrivateKey.generate()
OTHER_KEY = Ed25519PrivateKey.generate()
KEYS = (_public(KEY),)


def test_built_in_key_is_the_published_one():
    pem = (ROOT / "packaging" / "update-signing-key.pub").read_bytes()
    key = serialization.load_pem_public_key(pem)
    raw = key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    assert base64.b64encode(raw).decode() in selfupdate.PUBLIC_KEYS


def test_asset_names_match_the_release_files():
    # As published for 2.2.0 (packaging/build*.sh name them).
    names = {
        Installation(Kind.WINDOWS_SETUP, Path("x")): "coruja-2.2.0-windows-x64-setup.exe",
        Installation(Kind.MACOS_APP, Path("x"), machine="arm64"): "coruja-2.2.0-macos-arm64.dmg",
        Installation(Kind.MACOS_APP, Path("x"), machine="x86_64"): "coruja-2.2.0-macos-x86_64.dmg",
        Installation(Kind.APPIMAGE, Path("x")): "Coruja-2.2.0-x86_64.AppImage",
        Installation(Kind.TAR, Path("x")): "coruja-2.2.0-x86_64.tar.gz",
        Installation(Kind.DEB, Path("x")): "coruja_2.2.0_amd64.deb",
    }
    for installation, name in names.items():
        assert installation.asset_name("2.2.0") == name


# ------------------------------------------------------------------ signature
def sums_for(files: dict[str, bytes]) -> bytes:
    return "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()).encode()


def test_good_signature_gives_the_checksums():
    sums = sums_for({"a.deb": b"a", "b.dmg": b"b"}) + b"0" * 64 + b" *star.exe\n"
    table = selfupdate.verify_checksums(sums, KEY.sign(sums), KEYS)
    assert table == {"a.deb": hashlib.sha256(b"a").hexdigest(), "b.dmg": hashlib.sha256(b"b").hexdigest(),
                     "star.exe": "0" * 64}  # fmt: skip


@pytest.mark.parametrize("case", ["other key", "changed list", "garbage"])
def test_bad_signature_is_refused(case):
    sums = sums_for({"a.deb": b"a"})
    signature = {
        "other key": OTHER_KEY.sign(sums),
        "changed list": KEY.sign(sums + b"x"),
        "garbage": b"\0" * 64,
    }[case]
    with pytest.raises(UpdateError) as error:
        selfupdate.verify_checksums(sums, signature, KEYS)
    assert error.value.reason == "signature"


def test_any_listed_key_is_accepted():
    sums = sums_for({"a.deb": b"a"})
    assert selfupdate.verify_checksums(sums, KEY.sign(sums), (_public(OTHER_KEY), *KEYS))


# ------------------------------------------------------------------ how it was installed
def test_run_from_source_only_gets_the_notice():
    assert selfupdate.detect(frozen=False) is None


def test_linux_kinds(tmp_path, monkeypatch):
    linux = functools.partial(selfupdate.detect, system="linux", frozen=True, machine="x86_64")
    image = tmp_path / "Coruja.AppImage"
    image.write_bytes(b"")
    exe = tmp_path / "opt" / "coruja" / "coruja"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")

    assert linux(str(exe), {"APPIMAGE": str(image)}) == Installation(Kind.APPIMAGE, image)
    assert linux(str(exe), {}) == Installation(Kind.TAR, exe.parent)
    assert linux(str(exe), {"FLATPAK_ID": "io.github.marcio_goveia.Coruja"}) is None
    assert selfupdate.detect(str(exe), {}, "linux", True, machine="aarch64") is None  # no such package

    monkeypatch.setattr(selfupdate.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert linux("/opt/coruja/coruja", {}) == Installation(Kind.DEB, Path("/opt/coruja"))
    monkeypatch.setattr(selfupdate.shutil, "which", lambda _name: None)
    assert linux("/opt/coruja/coruja", {}) is None  # no pkexec to ask for the password


@posix_only
def test_read_only_folder_gets_the_notice(tmp_path):
    exe = tmp_path / "app" / "coruja"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    exe.parent.chmod(0o555)
    try:
        if os.access(exe.parent, os.W_OK):
            pytest.skip("running as root")
        assert selfupdate.detect(str(exe), {}, "linux", True, "x86_64") is None
    finally:
        exe.parent.chmod(0o755)


def test_macos_app(tmp_path):
    exe = tmp_path / "Coruja.app" / "Contents" / "MacOS" / "coruja"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    found = selfupdate.detect(str(exe), {}, "darwin", True, "arm64")
    assert found == Installation(Kind.MACOS_APP, tmp_path / "Coruja.app", machine="arm64")
    assert found.staged == tmp_path / ".Coruja.app.update"


def test_macos_app_on_the_disk_image_gets_the_notice():
    exe = "/Volumes/Coruja 9.9.9/Coruja.app/Contents/MacOS/coruja"
    assert selfupdate.detect(exe, {}, "darwin", True, "arm64") is None


def test_windows_installer_or_portable(tmp_path, monkeypatch):
    exe = str(tmp_path / "coruja.exe")
    monkeypatch.setattr(selfupdate, "_windows_installer", lambda _folder: (False, False))
    assert selfupdate.detect(exe, {}, "win32", True) is None  # the portable .zip
    monkeypatch.setattr(selfupdate, "_windows_installer", lambda _folder: (True, True))
    assert selfupdate.detect(exe, {}, "win32", True) == Installation(
        Kind.WINDOWS_SETUP, tmp_path.resolve(), all_users=True
    )


# ------------------------------------------------------------------ download and prepare
class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


@pytest.fixture
def server(tmp_path):
    """A release server on localhost: files go in <root>/v<version>/."""
    root = tmp_path / "server"
    (root / f"v{VERSION}").mkdir(parents=True)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(root)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield root / f"v{VERSION}", f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def publish(folder: Path, files: dict[str, bytes], key: Ed25519PrivateKey = KEY, listed=None) -> None:
    for name, data in files.items():
        (folder / name).write_bytes(data)
    sums = sums_for(listed if listed is not None else files)
    (folder / "SHA256SUMS").write_bytes(sums)
    (folder / "SHA256SUMS.sig").write_bytes(key.sign(sums))


def tarball(version: str = VERSION, launcher: bytes = b"#!/bin/sh\n") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in {
            f"coruja-{version}/app/coruja": launcher,
            f"coruja-{version}/install.sh": b"",
        }.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@pytest.fixture
def tar_install(tmp_path):
    target = tmp_path / "opt" / "coruja"
    target.mkdir(parents=True)
    (target / "coruja").write_text("old")
    return Installation(Kind.TAR, target)


def prepare(installation, server_url, **kwargs):
    return selfupdate.prepare(installation, VERSION, server=server_url, keys=KEYS, **kwargs)


def test_prepares_a_tar_update_beside_the_old_one(server, tar_install):
    folder, url = server
    publish(folder, {f"coruja-{VERSION}-x86_64.tar.gz": tarball()})
    seen: list[tuple[int, int]] = []
    update = prepare(tar_install, url, progress=lambda done, total: seen.append((done, total)))
    assert update == PreparedUpdate(tar_install, VERSION, tar_install.staged)
    assert (update.file / "coruja").read_bytes() == b"#!/bin/sh\n"
    assert (tar_install.target / "coruja").read_text() == "old"  # untouched until the app quits
    assert seen and seen[-1][0] == seen[-1][1] > 0


def test_prepares_an_executable_appimage(server, tmp_path):
    folder, url = server
    image = tmp_path / "Coruja-2.2.0-x86_64.AppImage"
    image.write_text("old")
    publish(folder, {f"Coruja-{VERSION}-x86_64.AppImage": b"new image"})
    update = prepare(Installation(Kind.APPIMAGE, image), url)
    assert update.file.read_bytes() == b"new image"
    assert update.file.parent == image.parent
    if sys.platform != "win32":
        assert os.access(update.file, os.X_OK)


def test_deb_and_windows_installer_are_kept_for_quitting(server, tmp_path):
    folder, url = server
    publish(folder, {f"coruja_{VERSION}_amd64.deb": b"deb"})
    update = prepare(Installation(Kind.DEB, Path("/opt/coruja")), url)
    assert update.file == selfupdate.work_dir() / f"coruja_{VERSION}_amd64.deb"
    assert update.file.read_bytes() == b"deb"


def test_refuses_a_list_signed_by_another_key(server, tar_install):
    folder, url = server
    publish(folder, {f"coruja-{VERSION}-x86_64.tar.gz": tarball()}, key=OTHER_KEY)
    with pytest.raises(UpdateError) as error:
        prepare(tar_install, url)
    assert error.value.reason == "signature"
    assert not tar_install.staged.exists()


def test_refuses_a_package_that_does_not_match_the_signed_list(server, tar_install):
    folder, url = server
    name = f"coruja-{VERSION}-x86_64.tar.gz"
    publish(folder, {name: tarball()})
    (folder / name).write_bytes(tarball(launcher=b"#!/bin/sh\necho evil\n"))  # swapped after signing
    with pytest.raises(UpdateError) as error:
        prepare(tar_install, url)
    assert error.value.reason == "signature"
    assert not tar_install.staged.exists()
    assert not (selfupdate.work_dir() / name).exists()


def test_refuses_a_package_missing_from_the_signed_list(server, tar_install):
    folder, url = server
    publish(folder, {f"coruja-{VERSION}-x86_64.tar.gz": tarball()}, listed={"other.deb": b""})
    with pytest.raises(UpdateError) as error:
        prepare(tar_install, url)
    assert error.value.reason == "signature"


def test_missing_release_is_a_download_failure(server, tar_install):
    _folder, url = server
    with pytest.raises(UpdateError) as error:
        prepare(tar_install, url)
    assert error.value.reason == "download"


def test_refuses_an_archive_with_paths_outside(server, tar_install):
    folder, url = server
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        info = tarfile.TarInfo("../../evil")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    publish(folder, {f"coruja-{VERSION}-x86_64.tar.gz": buffer.getvalue()})
    with pytest.raises((UpdateError, tarfile.TarError)):
        prepare(tar_install, url)
    assert not (tar_install.target.parent.parent / "evil").exists()


def test_cleanup_removes_leftovers(tar_install):
    tar_install.staged.mkdir()
    selfupdate.work_dir().mkdir(parents=True)
    selfupdate.cleanup(tar_install)
    assert not tar_install.staged.exists() and not selfupdate.work_dir().exists()
    selfupdate.cleanup(None)  # nothing to do, no error


# ------------------------------------------------------------------ apply after quitting
def run_script(script: str, tmp_path: Path) -> str:
    path = tmp_path / "apply.sh"
    path.write_text(script)
    result = subprocess.run(["/bin/sh", str(path)], capture_output=True, text=True, timeout=30, check=False)
    return result.stdout + result.stderr


@posix_only
def test_script_waits_for_the_app_then_swaps(tmp_path, tar_install):
    tar_install.staged.mkdir()
    (tar_install.staged / "coruja").write_text("new")
    app = subprocess.Popen(["sleep", "1"])  # the app, still quitting
    threading.Thread(target=app.wait, daemon=True).start()  # its parent reaps it, as a desktop would
    update = PreparedUpdate(tar_install, VERSION, tar_install.staged)
    out = run_script(selfupdate.posix_script(update, app.pid, relaunch=False), tmp_path)
    assert app.returncode == 0  # the script waited until it ended
    assert "updated" in out
    assert (tar_install.target / "coruja").read_text() == "new"
    assert not tar_install.staged.exists()
    assert not Path(f"{tar_install.target}.old").exists()


@posix_only
def test_script_keeps_the_old_version_if_the_new_one_is_missing(tmp_path, tar_install):
    update = PreparedUpdate(tar_install, VERSION, tar_install.staged)
    out = run_script(selfupdate.posix_script(update, GONE, relaunch=False), tmp_path)
    assert "could not move" in out
    assert (tar_install.target / "coruja").read_text() == "old"


@posix_only
def test_script_restarts_the_new_version(tmp_path, tar_install):
    marker = tmp_path / "started"
    tar_install.staged.mkdir()
    launcher = tar_install.staged / "coruja"
    launcher.write_text(f"#!/bin/sh\necho new > {marker}\n")
    launcher.chmod(0o755)
    update = PreparedUpdate(tar_install, VERSION, tar_install.staged)
    run_script(selfupdate.posix_script(update, GONE, relaunch=True), tmp_path)
    assert marker.read_text() == "new\n"


def test_deb_script_asks_for_the_password(tmp_path):
    deb = tmp_path / "coruja_9.9.9_amd64.deb"
    update = PreparedUpdate(Installation(Kind.DEB, Path("/opt/coruja")), VERSION, deb)
    script = selfupdate.posix_script(update, 123, relaunch=True)
    assert "pkexec /usr/bin/" in script and '"$new"' in script and str(deb) in script
    assert script.rstrip().endswith("exec /opt/coruja/coruja")
    assert "mv " not in script


def test_macos_script_opens_the_app():
    app = Path("/Applications/Coruja.app")
    update = PreparedUpdate(
        Installation(Kind.MACOS_APP, app, "arm64"), VERSION, app.with_name(".Coruja.app.update")
    )
    assert selfupdate.posix_script(update, 1, relaunch=True).rstrip().endswith('exec open "$target"')
    assert "exec" not in selfupdate.posix_script(update, 1, relaunch=False)


def test_script_quotes_paths(tmp_path):
    odd = Installation(Kind.APPIMAGE, Path("/home/a b/it's $HOME.AppImage"))
    script = selfupdate.posix_script(PreparedUpdate(odd, VERSION, odd.staged), 1, relaunch=False)
    assert "target='/home/a b/it'\"'\"'s $HOME.AppImage'" in script


def test_windows_script():
    install = Installation(Kind.WINDOWS_SETUP, Path("C:/Users/O'Neil/Coruja"))
    update = PreparedUpdate(install, VERSION, Path("C:/cache/coruja-9.9.9-windows-x64-setup.exe"))
    script = selfupdate.windows_script(update, 4321, relaunch=True)
    assert "Wait-Process -Id 4321" in script
    assert "'/VERYSILENT'" in script and "'/CURRENTUSER'" in script
    assert "O''Neil" in script and "coruja.exe'" in script.splitlines()[-1]
    everyone = PreparedUpdate(
        Installation(Kind.WINDOWS_SETUP, install.target, all_users=True), VERSION, update.file
    )
    assert "'/ALLUSERS'" in selfupdate.windows_script(everyone, 1, relaunch=False)
    assert (
        "Start-Process -FilePath 'C:"
        not in selfupdate.windows_script(everyone, 1, relaunch=False).splitlines()[-1]
    )


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell on Windows")
def test_windows_script_runs_the_installer_silently(tmp_path):
    record = tmp_path / "args.txt"
    setup = tmp_path / "setup.cmd"
    setup.write_text(f'@echo %* > "{record}"\r\n')
    update = PreparedUpdate(Installation(Kind.WINDOWS_SETUP, tmp_path), VERSION, setup)
    script = tmp_path / "apply.ps1"
    script.write_text(selfupdate.windows_script(update, GONE, relaunch=False), encoding="utf-8-sig")
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                   check=False, timeout=60)  # fmt: skip
    assert record.read_text().split() == [
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/SP-",
        "/CURRENTUSER",
    ]


def test_clean_environment():
    env = selfupdate.clean_environment({
        "PATH": "/usr/bin", "LD_LIBRARY_PATH": "/bundle", "LD_LIBRARY_PATH_ORIG": "/usr/local/lib",
        "DYLD_LIBRARY_PATH": "/bundle", "_PYI_APPLICATION_HOME_DIR": "/bundle", "APPIMAGE": "/a.AppImage",
    })  # fmt: skip
    assert env == {
        "PATH": "/usr/bin",
        "LD_LIBRARY_PATH": "/usr/local/lib",
        "PYINSTALLER_RESET_ENVIRONMENT": "1",
    }


def test_apply_starts_the_script_detached(monkeypatch, tar_install):
    started = []
    monkeypatch.setattr(
        selfupdate.subprocess, "Popen", lambda command, **kwargs: started.append((command, kwargs))
    )
    selfupdate.apply(PreparedUpdate(tar_install, VERSION, tar_install.staged), pid=42, relaunch=True)
    ((command, kwargs),) = started
    script = Path(command[-1])
    assert script.parent == selfupdate.work_dir()
    assert "pid=42" in script.read_text() if sys.platform != "win32" else True
    assert kwargs["stdout"].name == str(selfupdate.apply_log())
    assert kwargs["stdin"] == subprocess.DEVNULL and "_PYI_APPLICATION_HOME_DIR" not in kwargs["env"]


# ------------------------------------------------------------------ in the window
def fake_prepare(result):
    def run(installation, version, progress):
        progress(50, 100)
        if isinstance(result, Exception):
            raise result
        return PreparedUpdate(installation, version, Path("/tmp/new"))

    return run


def test_updater_reports_progress_and_result(qtbot):
    updater = Updater(prepare_fn=fake_prepare(None))
    install = Installation(Kind.TAR, Path("/x"))
    progress: list[int] = []
    updater.progress.connect(progress.append)
    with qtbot.waitSignal(updater.ready) as signal:
        updater.start(install, VERSION)
    assert signal.args == [PreparedUpdate(install, VERSION, Path("/tmp/new"))]
    assert progress == [50]
    assert not updater.busy


def test_updater_reports_the_reason_of_a_failure(qtbot):
    updater = Updater(prepare_fn=fake_prepare(UpdateError("signature", "bad")))
    with qtbot.waitSignal(updater.failed) as signal:
        updater.start(Installation(Kind.TAR, Path("/x")), VERSION)
    assert signal.args == ["signature"]


NEWER = Release(VERSION, f"https://github.com/marcio-goveia/coruja/releases/tag/v{VERSION}")


def test_update_in_the_window(qtbot, make_window):
    window = make_window()
    window.installation = Installation(Kind.TAR, Path("/x"))
    window.updater._prepare = fake_prepare(None)
    notice = window.nav.update_notice
    announce(qtbot, window, NEWER)
    assert notice.button.text() == "Update"
    notice.button.click()
    qtbot.waitUntil(lambda: notice.state == "ready")
    assert window.pending_update is not None and window.pending_update.version == VERSION
    assert notice.title.text() == f"Coruja {VERSION} is ready"
    assert notice.button.text() == "Restart now"
    assert window.isVisible() and not window.restart_requested  # nothing restarts by itself

    notice.button.click()
    assert window.restart_requested
    assert not window.isVisible()


def test_failed_update_offers_the_download_page_and_a_retry(qtbot, make_window):
    window = make_window()
    window.installation = Installation(Kind.TAR, Path("/x"))
    window.updater._prepare = fake_prepare(UpdateError("signature", "bad"))
    notice = window.nav.update_notice
    announce(qtbot, window, NEWER)
    notice.button.click()
    qtbot.waitUntil(lambda: notice.state == "failed")
    assert "not signed" in notice.detail.text()
    assert notice.button.text() == "Download"
    assert window.pending_update is None

    window.updater._prepare = fake_prepare(None)
    notice.links.linkActivated.emit("retry")
    qtbot.waitUntil(lambda: notice.state == "ready")


def test_without_self_update_the_notice_offers_the_download(qtbot, make_window):
    window = make_window()
    assert window.installation is None  # tests run from source
    announce(qtbot, window, NEWER)
    assert window.nav.update_notice.button.text() == "Download"
