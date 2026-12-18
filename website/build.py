# /// script
# requires-python = ">=3.11"
# dependencies = ["jinja2==3.1.6", "pillow==13.0.0", "segno==1.6.6"]
# ///
"""Builds the landing page into website/dist: `uv run --script website/build.py`.

The version, links and sizes of the downloads come from the latest GitHub release at build
time, so visitors make no request to other servers. The page is rebuilt after each release
(see .github/workflows/pages.yml).
"""

import argparse
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path
from typing import Any

import jinja2
import segno
import tomllib
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import pix

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DIST = HERE / "dist"
REPOSITORY = "marcio-goveia/coruja"
SITE_URL = "https://marcio-goveia.github.io/coruja/"
LANGUAGES = {"en": "", "pt-BR": "pt-br/"}  # language -> folder; the first is the default
SCREENSHOTS = ("mosaic", "main-window", "picture-in-picture")
IMAGE_WIDTHS = (800, 1600)
# Download -> end of the file name in the release.
DOWNLOADS = {
    "windows_setup": "-windows-x64-setup.exe",
    "windows_portable": "-windows-x64-portable.zip",
    "macos_arm": "-macos-arm64.dmg",
    "macos_intel": "-macos-x86_64.dmg",
    "deb": "_amd64.deb",
    "appimage": ".AppImage",
    "flatpak": ".flatpak",
    "tar": ".tar.gz",
    "checksums": "SHA256SUMS",
}


def latest_release() -> dict[str, Any]:
    request = urllib.request.Request(f"https://api.github.com/repos/{REPOSITORY}/releases/latest")
    if token := os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        release: dict[str, Any] = json.load(response)
    return release


def find_downloads(release: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Stops the build if a package is missing, so the published page never has a dead button."""
    downloads = {}
    for key, ending in DOWNLOADS.items():
        matches = [asset for asset in release["assets"] if asset["name"].endswith(ending)]
        if len(matches) != 1:
            raise SystemExit(f"{release['tag_name']}: {len(matches)} files end with {ending}")
        asset = matches[0]
        downloads[key] = {
            "name": asset["name"],
            "url": asset["browser_download_url"],
            "size": f"{asset['size'] / 1_000_000:.0f} MB",
        }
    return downloads


def build_images() -> dict[str, dict[str, Any]]:
    """Smaller WebP copies of the README screenshots."""
    images = {}
    for name in SCREENSHOTS:
        with Image.open(ROOT / "docs" / "screenshots" / f"{name}.jpg") as image:
            widths = sorted({min(width, image.width) for width in IMAGE_WIDTHS})
            for width in widths:
                height = round(image.height * width / image.width)
                copy = image.resize((width, height), Image.Resampling.LANCZOS)
                copy.save(DIST / f"{name}-{width}.webp", quality=82, method=6)
            images[name] = {"widths": widths, "width": image.width, "height": image.height}
    return images


def build(preview: bool) -> None:
    donations = tomllib.loads((HERE / "donations.toml").read_text(encoding="utf-8"))
    account = donations["pix"]
    if preview:
        account["name"] = account["name"] or "NOME PENDENTE"
        account["city"] = account["city"] or "CIDADE"
    pix_code = pix.br_code(account["key"], account["name"], account["city"])
    release = latest_release()
    downloads = find_downloads(release)

    shutil.rmtree(DIST, ignore_errors=True)
    shutil.copytree(HERE / "static", DIST)
    shutil.copy(ROOT / "src" / "coruja" / "data" / "icon.svg", DIST / "icon.svg")
    images = build_images()
    with Image.open(ROOT / "docs" / "screenshots" / "mosaic.jpg") as image:  # for link previews
        image.resize((1200, round(image.height * 1200 / image.width))).save(DIST / "preview.jpg", quality=80)
    segno.make(pix_code, error="m", micro=False).save(
        str(DIST / "pix.svg"), border=4, dark="#000", light="#fff", omitsize=True
    )

    environment = jinja2.Environment(
        loader=jinja2.FileSystemLoader(HERE),
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = environment.get_template("template.html")
    for language, folder in LANGUAGES.items():
        text = tomllib.loads((HERE / "text" / f"{language}.toml").read_text(encoding="utf-8"))
        page = template.render(
            language=language,
            languages=LANGUAGES,
            root="../" * folder.count("/"),
            site_url=SITE_URL,
            repository=f"https://github.com/{REPOSITORY}",
            version=release["tag_name"].removeprefix("v"),
            release_url=release["html_url"],
            downloads=downloads,
            images=images,
            pix_code=pix_code,
            donation_links=donations.get("links", []),
            t=text,
        )
        (DIST / folder).mkdir(exist_ok=True)
        (DIST / folder / "index.html").write_text(page, encoding="utf-8")
    print(f"Built {DIST} for {release['tag_name']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the landing page.")
    parser.add_argument("--preview", action="store_true", help="accept missing Pix name and city")
    build(parser.parse_args().preview)
