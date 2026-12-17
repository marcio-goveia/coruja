# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.1.0] - 2026-12-17

Windows and macOS support.

### Added

- Windows 10/11 (x64): installer (per user, no administrator rights needed) and portable `.zip`.
- macOS 14 or newer: `.dmg` for Apple Silicon and for Intel Macs. Crying alerts are not
  available on Intel Macs (the AI runtime has no build for them); everything else is.
- The `.app` asks for permission to reach the camera on the local network (macOS 15+).
- `--self-test` can also write its report to a file: `tapo-c200 --self-test report.txt`.

### Changed

- Notifications use the system's own mechanism through Qt on Windows and macOS (and on
  Linux when `notify-send` is not installed). On Linux, `notify-send` is still preferred: it
  shows the event photo and marks crying alerts as urgent.
- Settings, cache and log follow each system's conventions: unchanged on Linux
  (`~/.config/tapo-c200`, `~/.cache/tapo-c200`, `~/.local/state/tapo-c200`),
  `%LOCALAPPDATA%\tapo-c200` on Windows, `~/Library/Application Support/tapo-c200` and
  `~/Library/Caches/tapo-c200` on macOS.
- ffmpeg sends the audio and the recording to the app over local connections (127.0.0.1)
  instead of extra pipes, which Windows does not have. The camera is still opened only once.
- The forced XWayland mode (for an always-on-top Picture-in-Picture on GNOME) applies only
  on Linux.

### Fixed

- The AppImage icon (`.DirIcon`) is now a PNG, so file managers can show it as a thumbnail.

### Packages

| System | File | Install |
|---|---|---|
| Windows 10/11 x64 | `tapo-c200-1.1.0-windows-x64-setup.exe` | run it (see the README about SmartScreen) |
| Windows (portable) | `tapo-c200-1.1.0-windows-x64-portable.zip` | extract, run `tapo-c200\tapo-c200.exe` |
| macOS, Apple Silicon | `tapo-c200-1.1.0-macos-arm64.dmg` | drag the app to Applications (see the README about Gatekeeper) |
| macOS, Intel | `tapo-c200-1.1.0-macos-x86_64.dmg` | same as above |
| Ubuntu, Zorin OS, Mint, Debian | `tapo-c200_1.1.0_amd64.deb` | `sudo apt install ./tapo-c200_1.1.0_amd64.deb` |
| Linux | `Tapo_C200-1.1.0-x86_64.AppImage` | `chmod +x`, then run it |
| Linux | `tapo-c200-1.1.0-x86_64.flatpak` | `flatpak install --user ./tapo-c200-1.1.0-x86_64.flatpak` |
| Linux | `tapo-c200-1.1.0-x86_64.tar.gz` | extract, then `./install.sh` |

The Windows and macOS packages are not signed yet. `SHA256SUMS` lists the checksums of every file.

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

[1.1.0]: https://github.com/marcio-goveia/tapo-c200/releases/tag/v1.1.0
[1.0.0]: https://github.com/marcio-goveia/tapo-c200/releases/tag/v1.0.0
