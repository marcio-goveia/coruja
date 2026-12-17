# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- The AppImage icon (`.DirIcon`) is now a PNG, so file managers can show it as a thumbnail.

## [1.0.0] - 2026-12-17

First release.

### Features

- Live video and audio from a TP-Link Tapo C200 over a single RTSP connection.
- Pan/tilt pad, click-to-aim, keyboard control, saved positions and motor calibration.
- Camera switches: privacy mode, status LED, motion detection, auto tracking, night vision.
- Photos and recordings (MP4) saved to your Pictures and Videos folders.
- Always-on-top Picture-in-Picture window that replaces the main window.
- Motion alerts (analyzed on this computer, or the camera's own ONVIF events) and
  baby-crying alerts (YAMNet AI model, on this computer), with sensitivity and cooldown.
- System tray icon with quick actions; optional, and the app can keep running in the tray.
- Interface in English, Spanish and Brazilian Portuguese.

### Packages

- AppImage, `.deb`, Flatpak and portable `.tar.gz` for x86_64. All include a minimal
  LGPL build of ffmpeg; the `.deb`, AppImage and `.tar.gz` need glibc 2.39 or newer.

### Install

| Package | Command |
|---|---|
| `.deb` (Ubuntu, Zorin OS, Mint, Debian) | `sudo apt install ./tapo-c200_1.0.0_amd64.deb` |
| AppImage | `chmod +x Tapo_C200-1.0.0-x86_64.AppImage`, then run it |
| Flatpak | `flatpak install --user ./tapo-c200-1.0.0-x86_64.flatpak` |
| `.tar.gz` | extract, then `./install.sh` (or run `./app/tapo-c200`) |

`SHA256SUMS` lists the checksums of every file.

[1.0.0]: https://github.com/marcio-goveia/tapo-c200/releases/tag/v1.0.0
