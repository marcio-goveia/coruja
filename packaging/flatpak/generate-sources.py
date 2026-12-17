"""Generate python3-modules.json for the Flathub manifest: every Python dependency, built
from source where it contains compiled code (Flathub builds offline from source).

    uv run python packaging/flatpak/generate-sources.py

Runtime dependencies and their exact versions come from uv.lock (evaluated for the Flatpak:
Linux x86_64, CPython 3.13). PySide6 and NumPy come from io.qt.PySide.BaseApp. Pure-Python
packages are installed from their py3-none-any wheels; packages with C or Rust code are
built from their sdists. Rust crates are vendored from each sdist's Cargo.lock.
"""

import io
import json
import subprocess
import tarfile
import tomllib
import urllib.request
from pathlib import Path

from packaging.markers import Marker
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "python3-modules.json"
ENV = {
    "python_version": "3.13",
    "python_full_version": "3.13.0",
    "sys_platform": "linux",
    "platform_system": "Linux",
    "platform_machine": "x86_64",
    "platform_python_implementation": "CPython",
    "implementation_name": "cpython",
    "os_name": "posix",
}
FROM_BASE_APP = {"pyside6", "pyside6-addons", "pyside6-essentials", "pyside6-webengine", "pyside6-pdf",
                 "shiboken6", "numpy", "packaging"}  # fmt: skip
# Compiled packages and the module that builds them (in this order).
RUST_BUILD_TOOLS = [
    "setuptools",
    "setuptools-rust",
    "semantic-version",
    "maturin",
]  # the SDK's setuptools is too old
APP_BUILD_TOOLS = ["hatchling", "pathspec", "pluggy", "tomlkit", "trove-classifiers"]
PIP = 'pip3 install --verbose --exists-action=i --no-index --find-links="file://${PWD}" --prefix=${FLATPAK_DEST} --no-build-isolation'  # noqa: E501
RUST_ENV = {
    "append-path": "/usr/lib/sdk/rust-stable/bin",
    "env": {"CARGO_HOME": "/run/build/{module}/cargo", "CARGO_NET_OFFLINE": "true"},
}


CACHE = ROOT / "packaging" / "build" / "flatpak-sources-cache"
TIMEOUT_S = 60


def download(url: str) -> bytes:
    """URL contents, cached on disk (sdists are large and fetched by every run)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / url.replace("://", "_").replace("/", "_")
    if not cached.exists():
        with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response:
            cached.write_bytes(response.read())
    return cached.read_bytes()


def pypi(name: str, version: str | None = None) -> dict:
    url = f"https://pypi.org/pypi/{name}/{version}/json" if version else f"https://pypi.org/pypi/{name}/json"
    with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response:
        return json.load(response)


def locked_runtime_packages() -> dict[str, str]:
    """name -> version of the app's runtime dependencies, for the Flatpak environment."""
    exported = subprocess.run(
        ["uv", "export", "--no-dev", "--no-emit-project", "--no-hashes", "--format", "requirements-txt"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    packages = {}
    for line in exported.splitlines():
        if not line or line.startswith(("#", " ")):
            continue
        requirement = Requirement(line)
        if requirement.marker and not requirement.marker.evaluate(ENV):
            continue
        packages[requirement.name] = str(requirement.specifier).removeprefix("==")
    return {name: version for name, version in packages.items() if name not in FROM_BASE_APP}


def files_of(name: str, version: str) -> list[dict]:
    return pypi(name, version)["urls"]


def pick(name: str, version: str, sdist: bool) -> dict:
    """A flatpak-builder file source: the pure wheel, or the sdist."""
    files = files_of(name, version)
    if sdist:
        chosen = next(f for f in files if f["packagetype"] == "sdist")
    else:
        chosen = next(f for f in files if f["filename"].endswith("-none-any.whl"))
    return {"type": "file", "url": chosen["url"], "sha256": chosen["digests"]["sha256"]}


def latest(name: str) -> str:
    return pypi(name)["info"]["version"]


def cargo_sources(sdist_url: str) -> list[dict]:
    """Vendored crates for an sdist's Cargo.lock, laid out like `cargo vendor`."""
    archive = tarfile.open(fileobj=io.BytesIO(download(sdist_url)))
    lock_member = next(
        m for m in archive.getmembers() if m.name.count("/") == 1 and m.name.endswith("/Cargo.lock")
    )
    lock = tomllib.load(archive.extractfile(lock_member))  # type: ignore[arg-type]
    sources: list[dict] = []
    for package in lock["package"]:
        source = package.get("source", "")
        if not source:
            continue  # the project's own crates
        if not source.startswith("registry+"):
            raise SystemExit(f"unsupported crate source {source} ({package['name']})")
        name, version, checksum = package["name"], package["version"], package["checksum"]
        dest = f"cargo/vendor/{name}-{version}"
        sources += [
            {"type": "archive", "archive-type": "tar-gzip", "url": f"https://static.crates.io/crates/{name}/{name}-{version}.crate",
             "sha256": checksum, "dest": dest},
            {"type": "inline", "contents": json.dumps({"package": checksum, "files": {}}), "dest": dest,
             "dest-filename": ".cargo-checksum.json"},
        ]  # fmt: skip
    sources.append(
        {
            "type": "inline",
            "contents": '[source.vendored-sources]\ndirectory = "cargo/vendor"\n\n'
            '[source.crates-io]\nreplace-with = "vendored-sources"\n',
            "dest": "cargo",
            "dest-filename": "config.toml",
        }
    )
    return sources


def rust_options(module: str) -> dict:
    return {
        "append-path": RUST_ENV["append-path"],
        "env": {key: value.format(module=module) for key, value in RUST_ENV["env"].items()},
    }


def main() -> None:
    runtime = locked_runtime_packages()
    compiled = {"cffi", "cryptography", "pycryptodome"}
    unexpected = [n for n in runtime if n not in compiled and not any(
        f["filename"].endswith("-none-any.whl") for f in files_of(n, runtime[n]))]  # fmt: skip
    if unexpected:
        raise SystemExit(f"compiled packages without a build recipe: {unexpected}")

    maturin_version = latest("maturin")
    maturin_sdist = pick("maturin", maturin_version, sdist=True)
    cryptography_sdist = pick("cryptography", runtime["cryptography"], sdist=True)
    modules = [
        {
            "name": "python3-rust-build-tools",
            "buildsystem": "simple",
            "build-options": rust_options("python3-rust-build-tools"),
            # One at a time: without build isolation, each needs the previous ones installed.
            # (--ignore-installed: the SDK's own setuptools is read-only and stays as it is.)
            "build-commands": [f"{PIP} --ignore-installed {RUST_BUILD_TOOLS[0]}"]
            + [f"{PIP} {name}" for name in RUST_BUILD_TOOLS[1:]],
            "sources": [pick(n, latest(n), sdist=False) for n in RUST_BUILD_TOOLS[:-1]]
            + [maturin_sdist, *cargo_sources(maturin_sdist["url"])],
            "cleanup": ["*"],
        },
        {
            "name": "python3-cryptography",
            "buildsystem": "simple",
            "build-options": rust_options("python3-cryptography"),
            "build-commands": [f"{PIP} {name}" for name in ("pycparser", "cffi", "cryptography")],
            "sources": [
                pick("pycparser", runtime["pycparser"], sdist=False),
                pick("cffi", runtime["cffi"], sdist=True),
                cryptography_sdist,
                *cargo_sources(cryptography_sdist["url"]),
            ],
        },
        {
            "name": "python3-dependencies",
            "buildsystem": "simple",
            "build-commands": [f"{PIP} {' '.join(sorted(n for n in runtime if n not in compiled - {'pycryptodome'}))}"],
            "sources": [pick(n, v, sdist=n == "pycryptodome") for n, v in sorted(runtime.items())
                        if n not in compiled - {"pycryptodome"}],
        },
        {
            "name": "python3-app-build-tools",
            "buildsystem": "simple",
            "build-commands": [f"{PIP} {' '.join(APP_BUILD_TOOLS)}"],
            "sources": [pick(n, latest(n), sdist=False) for n in APP_BUILD_TOOLS],
            "cleanup": ["*"],
        },
    ]  # fmt: skip
    # flatpak-builder includes one module per file: group them.
    group = {"name": "python3-modules", "buildsystem": "simple", "build-commands": [], "modules": modules}
    OUT.write_text(json.dumps(group, indent=2) + "\n", encoding="utf-8")
    print(f"{OUT}: {sum(len(m['sources']) for m in modules)} sources; runtime: {', '.join(sorted(runtime))}")


if __name__ == "__main__":
    main()
