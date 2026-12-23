"""Installing a new version of Coruja with one click (issue #4, stage 2).

1. `detect()` finds out how this copy was installed, and so whether and how it can update
   itself: the Windows installer, the macOS app, the AppImage, the .tar.gz or the .deb.
   Flatpak, the Windows portable .zip and a run from source only get the notice.
2. `prepare()` downloads SHA256SUMS and its signature from the release, checks the signature
   with the public key built into the app, downloads the package and checks its hash against
   the signed list. Nothing that fails these checks is ever run or installed.
3. `apply()`, called when the app quits, starts a small script that waits for the app to end,
   puts the new version in place (keeping the old one if that fails) and, after "Restart now",
   starts it. Coruja never restarts by itself: it watches cameras, so the user chooses when.
"""

import base64
import enum
import hashlib
import logging
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tarfile
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from PySide6.QtCore import QObject, Signal

from . import __version__
from .resources import app_dir
from .updates import REPOSITORY, TIMEOUT_S

log = logging.getLogger(__name__)

# Ed25519 keys whose signature on SHA256SUMS the app accepts (packaging/update-signing-key.pub).
# A new key is added here one release before the old one is retired.
PUBLIC_KEYS = ("38Pc/6Seoht/6CvQ+VGvTYWk3U9iWrESLm5kSCBpkq0=",)
RELEASES = f"https://github.com/{REPOSITORY}/releases/download"
SUMS = "SHA256SUMS"
MAX_PACKAGE_BYTES = 600 * 1024 * 1024
MAX_SUMS_BYTES = 64 * 1024
WAIT_FOR_EXIT_S = 120
CHUNK = 256 * 1024

Progress = Callable[[int, int], None]  # bytes done, bytes in all (0 if unknown)


class Kind(enum.Enum):
    WINDOWS_SETUP = "windows-setup"
    MACOS_APP = "macos-app"
    APPIMAGE = "appimage"
    TAR = "tar"
    DEB = "deb"


class UpdateError(Exception):
    """Why an update could not be prepared: "download", "signature" or "install"."""

    def __init__(self, reason: str, detail: str):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason


@dataclass(frozen=True)
class Installation:
    kind: Kind
    target: Path  # what gets replaced: the AppImage, the app folder, Coruja.app or /opt/coruja
    machine: str = "x86_64"  # macOS: arm64 or x86_64
    all_users: bool = False  # Windows: installed in Program Files for everyone

    def asset_name(self, version: str) -> str:
        """The release file this installation updates from."""
        return {
            Kind.WINDOWS_SETUP: f"coruja-{version}-windows-x64-setup.exe",
            Kind.MACOS_APP: f"coruja-{version}-macos-{self.machine}.dmg",
            Kind.APPIMAGE: f"Coruja-{version}-x86_64.AppImage",
            Kind.TAR: f"coruja-{version}-x86_64.tar.gz",
            Kind.DEB: f"coruja_{version}_amd64.deb",
        }[self.kind]

    @property
    def staged(self) -> Path:
        """Where a prepared folder or file waits, beside the target (a rename moves it in place)."""
        return self.target.with_name(f".{self.target.name}.update")


@dataclass(frozen=True)
class PreparedUpdate:
    installation: Installation
    version: str
    file: Path  # the new version, ready: staged copy, or the installer / .deb to run


# ------------------------------------------------------------------ how this copy was installed
def _writable(*paths: Path) -> bool:
    return all(os.access(path, os.W_OK) for path in paths)


def _windows_installer(exe_dir: Path) -> tuple[bool, bool]:
    """(installed by the Windows installer, for all users) for the app in exe_dir."""
    if sys.platform != "win32":  # also tells mypy that winreg exists below
        return False, False
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{1C721C2D-C26B-4E98-989F-44537398A6EC}_is1"
    for hive, all_users in ((winreg.HKEY_CURRENT_USER, False), (winreg.HKEY_LOCAL_MACHINE, True)):
        try:
            with winreg.OpenKey(hive, key) as handle:
                location, _type = winreg.QueryValueEx(handle, "InstallLocation")
        except OSError:
            continue
        if os.path.normcase(str(Path(str(location)).resolve())) == os.path.normcase(str(exe_dir)):
            return True, all_users
    return False, False


def detect(
    executable: str = sys.executable,
    environ: Mapping[str, str] = os.environ,
    system: str = sys.platform,
    frozen: bool | None = None,
    machine: str | None = None,
) -> Installation | None:
    """How this copy can update itself, or None if it can only show the notice."""
    if not (getattr(sys, "frozen", False) if frozen is None else frozen):
        return None  # run from source: git pull / uv
    machine = machine or platform.machine()
    exe = Path(executable).resolve()
    if system.startswith("linux"):
        if environ.get("FLATPAK_ID") or machine != "x86_64":
            return None
        if environ.get("APPIMAGE"):
            image = Path(environ["APPIMAGE"])
            return Installation(Kind.APPIMAGE, image) if _writable(image, image.parent) else None
        if exe.parent == Path("/opt/coruja"):
            return Installation(Kind.DEB, exe.parent) if shutil.which("pkexec") else None
        return Installation(Kind.TAR, exe.parent) if _writable(exe.parent, exe.parent.parent) else None
    if system == "darwin":
        app = exe.parents[2]  # Coruja.app/Contents/MacOS/coruja
        if app.suffix != ".app" or str(app).startswith("/Volumes/") or not _writable(app, app.parent):
            return None  # running from the disk image, or no right to replace it
        return Installation(Kind.MACOS_APP, app, machine=machine)
    if system == "win32":
        installed, all_users = _windows_installer(exe.parent)
        return Installation(Kind.WINDOWS_SETUP, exe.parent, all_users=all_users) if installed else None
    return None


# ------------------------------------------------------------------ download and check
def verify_checksums(sums: bytes, signature: bytes, keys: tuple[str, ...] = PUBLIC_KEYS) -> dict[str, str]:
    """{file name: sha256} from SHA256SUMS, if one of the keys signed it; else UpdateError."""
    for key in keys:
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(signature, sums)
            break
        except InvalidSignature:
            continue
    else:
        raise UpdateError("signature", "SHA256SUMS is not signed by a known key")
    table = {}
    for line in sums.decode("utf-8", "replace").splitlines():
        digest, _, name = line.partition(" ")
        if len(digest) == 64 and name:
            table[name.lstrip(" *")] = digest.lower()
    return table


def _headers() -> dict[str, str]:
    return {"User-Agent": f"Coruja/{__version__}"}


def _get_small(url: str) -> bytes:
    try:
        response = requests.get(url, headers=_headers(), timeout=TIMEOUT_S)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise UpdateError("download", str(exc)) from exc
    if len(response.content) > MAX_SUMS_BYTES:
        raise UpdateError("download", f"{url} is too big")
    return response.content


def download(url: str, dest: Path, progress: Progress | None = None, limit: int = MAX_PACKAGE_BYTES) -> str:
    """Save url to dest; returns its sha256."""
    digest = hashlib.sha256()
    try:
        with requests.get(url, headers=_headers(), timeout=TIMEOUT_S, stream=True) as response:
            response.raise_for_status()
            total = int(response.headers.get("Content-Length") or 0)
            if total > limit:
                raise UpdateError("download", f"{url} is too big ({total} bytes)")
            done = 0
            with dest.open("wb") as file:
                for chunk in response.iter_content(CHUNK):
                    done += len(chunk)
                    if done > limit:
                        raise UpdateError("download", f"{url} is too big")
                    digest.update(chunk)
                    file.write(chunk)
                    if progress:
                        progress(done, total)
    except (requests.RequestException, OSError) as exc:
        raise UpdateError("download", str(exc)) from exc
    return digest.hexdigest()


def _extract_app_folder(archive: Path, version: str, into: Path) -> Path:
    """The app/ folder of the .tar.gz, extracted safely (no paths outside `into`)."""
    with tarfile.open(archive) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(into, filter="data")
        else:  # Python < 3.10.12: check by hand
            root = into.resolve()
            for member in tar.getmembers():
                if not (member.isfile() or member.isdir() or member.issym()) or not (
                    (root / member.name).resolve().is_relative_to(root)
                ):
                    raise UpdateError("install", f"unsafe path in the archive: {member.name}")
            tar.extractall(into)
    folder = into / f"coruja-{version}" / "app"
    if not (folder / "coruja").is_file():
        raise UpdateError("install", "the archive has no app folder")
    return folder


def _copy_from_dmg(dmg: Path, dest: Path) -> None:
    mount = dmg.with_suffix(".mount")
    mount.mkdir(exist_ok=True)
    run = subprocess.run
    try:
        run(["hdiutil", "attach", "-quiet", "-nobrowse", "-readonly", "-mountpoint", str(mount), str(dmg)],
            check=True, capture_output=True)  # fmt: skip
        try:
            run(["ditto", str(mount / "Coruja.app"), str(dest)], check=True, capture_output=True)
        finally:
            run(["hdiutil", "detach", "-quiet", str(mount)], check=False, capture_output=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise UpdateError("install", f"could not copy the app from the disk image: {exc}") from exc


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


def work_dir() -> Path:
    return app_dir("cache") / "update"


def apply_log() -> Path:
    """What the last update script said; beside the app log, so it outlives cleanup()."""
    return app_dir("state") / "update.log"


def prepare(
    installation: Installation,
    version: str,
    progress: Progress | None = None,
    server: str | None = None,
    keys: tuple[str, ...] = PUBLIC_KEYS,
    workdir: Path | None = None,
) -> PreparedUpdate:
    """Download and check the new version and put it beside the installed one, ready to swap."""
    base = f"{server or os.environ.get('CORUJA_UPDATE_SERVER') or RELEASES}/v{version}"
    workdir = workdir or work_dir()
    _remove(workdir)
    workdir.mkdir(parents=True)
    table = verify_checksums(_get_small(f"{base}/{SUMS}"), _get_small(f"{base}/{SUMS}.sig"), keys)
    name = installation.asset_name(version)
    if name not in table:
        raise UpdateError("signature", f"{name} is not in the signed {SUMS}")
    package = workdir / name
    if download(f"{base}/{name}", package, progress) != table[name]:
        package.unlink(missing_ok=True)
        raise UpdateError("signature", f"{name} does not match its signed checksum")
    log.info("Coruja %s downloaded and verified: %s", version, name)

    kind, staged = installation.kind, installation.staged
    if kind in (Kind.WINDOWS_SETUP, Kind.DEB):
        return PreparedUpdate(installation, version, package)
    try:
        _remove(staged)
        if kind == Kind.TAR:
            shutil.move(_extract_app_folder(package, version, workdir / "unpacked"), staged)
        elif kind == Kind.APPIMAGE:
            shutil.move(package, staged)
            staged.chmod(0o755)
        elif kind == Kind.MACOS_APP:
            _copy_from_dmg(package, staged)
    except OSError as exc:
        _remove(staged)
        raise UpdateError("install", str(exc)) from exc
    return PreparedUpdate(installation, version, staged)


def cleanup(installation: Installation | None) -> None:
    """Remove what an earlier update left behind (called at start, when no update is running)."""
    _remove(work_dir())
    if installation is not None:
        _remove(installation.staged)


# ------------------------------------------------------------------ apply after the app quits
def clean_environment(environ: Mapping[str, str] = os.environ) -> dict[str, str]:
    """The environment without what PyInstaller and the AppImage set for this process only."""
    env = dict(environ)
    for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "DYLD_FRAMEWORK_PATH"):
        original = env.pop(f"{name}_ORIG", None)
        if original is not None:
            env[name] = original
        else:
            env.pop(name, None)
    for name in list(env):
        if name.startswith(("_PYI_", "_MEI")) or name in ("APPIMAGE", "APPDIR", "ARGV0", "OWD"):
            del env[name]
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # the new copy is another PyInstaller app
    return env


def posix_script(update: PreparedUpdate, pid: int, relaunch: bool) -> str:
    inst = update.installation
    q = shlex.quote
    lines = [
        "#!/bin/sh",
        f"# Update Coruja to {update.version}: runs after the app has quit.",
        f"pid={pid}; target={q(str(inst.target))}; new={q(str(update.file))}",
        f'echo "$(date): update to Coruja {update.version} ({inst.kind.value}) of $target"',
        "i=0",
        'while kill -0 "$pid" 2>/dev/null; do',
        f'  i=$((i + 1)); [ "$i" -gt {WAIT_FOR_EXIT_S * 2} ] && {{ echo "Coruja did not quit"; exit 1; }}',
        "  sleep 0.5",
        "done",
    ]
    if inst.kind == Kind.DEB:
        installer = "/usr/bin/apt-get install -y" if Path("/usr/bin/apt-get").exists() else "/usr/bin/dpkg -i"
        lines.append(f'pkexec {installer} "$new" && echo "updated" || echo "not installed"')
        launch = "/opt/coruja/coruja"
    else:  # swap, keeping the old version until the new one is in place
        lines += [
            'old="$target.old"',
            'rm -rf "$old"',
            'if mv "$target" "$old"; then',
            '  if mv "$new" "$target"; then rm -rf "$old"; echo "updated"',
            '  else mv "$old" "$target"; echo "could not move the new version in place"; fi',
            "fi",
        ]
        launch = {
            Kind.TAR: '"$target/coruja"',
            Kind.APPIMAGE: '"$target"',
            Kind.MACOS_APP: 'open "$target"',
        }[inst.kind]
    if relaunch:
        lines.append(f"exec {launch}")
    return "\n".join(lines) + "\n"


def windows_script(update: PreparedUpdate, pid: int, relaunch: bool) -> str:
    inst = update.installation

    def q(text: object) -> str:
        return "'" + str(text).replace("'", "''") + "'"

    scope = "/ALLUSERS" if inst.all_users else "/CURRENTUSER"
    lines = [
        f"# Update Coruja to {update.version}: runs after the app has quit.",
        f'"$(Get-Date): " + {q(f"update to Coruja {update.version} ({inst.kind.value}) in {inst.target}")}',
        f"Wait-Process -Id {pid} -Timeout {WAIT_FOR_EXIT_S} -ErrorAction SilentlyContinue",
        f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ 'Coruja did not quit'; exit 1 }}",
        "try {",
        f"  $setup = Start-Process -FilePath {q(update.file)} -Wait -PassThru "
        f"-ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','{scope}'",
        '  "setup exit code: $($setup.ExitCode)"',
        '} catch { "not installed: $_" }',
    ]
    if relaunch:
        lines.append(f"Start-Process -FilePath {q(inst.target / 'coruja.exe')}")
    return "\r\n".join(lines) + "\r\n"


def apply(update: PreparedUpdate, pid: int | None = None, relaunch: bool = False) -> None:
    """Start the script that installs the update once this process (pid) has ended."""
    pid = os.getpid() if pid is None else pid
    folder = work_dir()
    folder.mkdir(parents=True, exist_ok=True)
    apply_log().parent.mkdir(parents=True, exist_ok=True)
    output = apply_log().open("w")
    kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": output, "stderr": subprocess.STDOUT}
    kwargs["env"], kwargs["cwd"] = clean_environment(), str(Path.home())
    if update.installation.kind == Kind.WINDOWS_SETUP:
        script = folder / "apply.ps1"
        script.write_text(windows_script(update, pid, relaunch), encoding="utf-8-sig")
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                   "-WindowStyle", "Hidden", "-File", str(script)]  # fmt: skip
        no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        kwargs["creationflags"] = no_window | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        script = folder / "apply.sh"
        script.write_text(posix_script(update, pid, relaunch))
        command = ["/bin/sh", str(script)]
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen(command, **kwargs)
    finally:
        output.close()
    log.info("Update to Coruja %s will be installed after quitting (restart: %s)", update.version, relaunch)


# ------------------------------------------------------------------ in the background, for the UI
class Updater(QObject):
    """Prepares an update in a worker thread; the signals arrive in the UI thread."""

    progress = Signal(int)  # percent, or -1 when the size is unknown
    ready = Signal(object)  # PreparedUpdate
    failed = Signal(str)  # UpdateError.reason

    def __init__(self, parent: QObject | None = None, prepare_fn: Callable[..., PreparedUpdate] = prepare):
        super().__init__(parent)
        self._prepare = prepare_fn
        self.busy = False

    def start(self, installation: Installation, version: str) -> None:
        if self.busy:
            return
        self.busy = True
        threading.Thread(target=self._run, args=(installation, version), name="update", daemon=True).start()

    def _run(self, installation: Installation, version: str) -> None:
        last = [-2]

        def report(done: int, total: int) -> None:
            percent = done * 100 // total if total else -1
            if percent != last[0]:
                last[0] = percent
                self.progress.emit(percent)

        try:
            result = self._prepare(installation, version, report)
        except UpdateError as exc:
            log.warning("Update to %s failed: %s", version, exc)
            self.busy = False
            self.failed.emit(exc.reason)
        except Exception:
            log.exception("Update to %s failed", version)
            self.busy = False
            self.failed.emit("install")
        else:
            self.busy = False
            self.ready.emit(result)
