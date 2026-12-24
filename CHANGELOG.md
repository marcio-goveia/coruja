# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [2.3.0] - 2026-12-23

### Added

- **One-click update** (issue #4). In the new version notice, **Update** downloads the new
  version, checks it and installs it when you quit Coruja, or right away with **Restart now**.
  Coruja never restarts by itself, so the cameras keep running until you choose. Works with the
  Windows installer, the macOS app, the AppImage, the `.tar.gz` and the `.deb` (which asks for
  the administrator password); Flatpak and the Windows portable `.zip` keep the link to the
  download page.
- **Signed releases.** `SHA256SUMS` now comes with `SHA256SUMS.sig`, an Ed25519 signature made
  by the release workflow. The app installs an update only if this signature matches the key
  built into it and the file matches the signed checksum.
- **Version number** in the bottom right corner of the window.

## [2.2.0] - 2026-12-22

### Added

- **New version notice.** When the app starts and once a day, Coruja asks GitHub for the
  latest release. If there is a newer one, a notice in the camera list links to the download
  page and to what changed; "Not now" hides it until the next version. Only the app version is
  sent, and the check can be turned off in ⚙ Settings › Check for new versions.

## [2.1.0] - 2026-12-18

### Added

- **Several cameras.** Add as many cameras as you like (Add camera, on the left). With two or
  more, the window opens on a **mosaic** of all of them; click a camera, or press Ctrl+1…9,
  to see it large with its controls; Esc or Ctrl+0 goes back to the mosaic. The camera list
  shows each camera's state and its latest alert.
- **Search the network** when adding a camera: finds cameras by ONVIF discovery and by
  looking for devices with the camera ports open on the local network.
- **Test connection** in the camera dialog, and the Tapo account password can be reused from
  another camera.
- Picture-in-Picture: a menu to switch cameras, and a notice when another camera raises an
  alert (click it to switch).
- A warning when the computer cannot keep up with the number of cameras (high CPU use).
- An **Events** tab with the alerts of each camera. Click a motion alert to see its photo, and
  save it if you want to keep it.
- **Event history** (⚙ Settings, off by default): keeps the events and their photos in a folder
  of your choice, and shows the latest 500 of each camera when the app starts again. Old events can be deleted
  automatically after 7, 30, 90 or 365 days.

### Changed

- The buttons moved next to what they act on: photo, record (now with the elapsed time), sound,
  PiP and full screen in a bar under the video; reconnect and reboot in the ⋮ menu next to the
  camera name; ⚙ Settings at the bottom of the camera list, also available from the mosaic.
- Alerts no longer write photos to disk: the photo of each motion alert stays in memory and is
  discarded when the app closes, unless you save it or turn on the event history. Crying alerts have no photo. The photos
  stored by older versions are deleted on the first start.
- Notifications show the app icon instead of a photo of the camera.
- Notifications start with the camera name, e.g. "Nursery: Baby crying".
- Motion and crying alerts are set per camera; "Pause all alerts" (in the Audio and alerts
  tab and in the tray menu) silences every camera at once.
- To save resources, cameras not on screen keep streaming (in low quality) only when their
  alerts need the video; the mosaic uses the low-quality stream.
- Photos and videos are saved in a folder per camera, e.g. `Pictures/Coruja/Nursery`.
- ⚙ Settings now holds the app settings (language, tray, password storage); each camera's
  settings are in its own dialog (right click the camera › Edit camera…).
- Settings from 2.0 are converted on the first start, and the camera's passwords move to
  per-camera keyring entries.

### Fixed

- Crying detection kept several CPU cores busy for nothing; it now uses about a tenth of the CPU.

## [2.0.1] - 2026-12-17

### Fixed

- Closing the app took about 3 seconds: ffmpeg was left blocked while shutting down and had
  to be killed. It now closes in a fraction of a second.
- Picture-in-Picture: the control symbols are flat vector icons instead of text characters,
  so they stay centered in their round buttons on Windows at any window size and display
  scale (#2). The sound on/off button now matches the other controls instead of using a
  color emoji.

### Removed

- The Flathub manifest (`packaging/flatpak/`): Coruja will not be submitted to Flathub. The
  `.flatpak` package of each release is unchanged.

## [2.0.0] - 2026-12-17

**Tapo C200 is now called Coruja** ("owl" in Portuguese), with a new owl icon. The app is an
independent project and its name no longer uses TP-Link's trademark, which also makes it
eligible for Flathub.

### Changed

- New name everywhere: app ID `io.github.marcio_goveia.Coruja`, command `coruja`, package
  files `coruja-*`, photos and videos in `Pictures/Coruja` and `Videos/Coruja`.
- On the first start, the settings and passwords of Tapo C200 1.x are imported (the old ones
  are left untouched). The `.deb` replaces the `tapo-c200` package; the Windows installer
  removes the old installation; on macOS, delete the old "Tapo C200" app by hand.
- Crying detection runs the YAMNet model with NumPy alone, instead of Google's LiteRT
  runtime: the same detections, on every computer, now including Intel Macs. Packages are
  smaller.

### Added

- A Flathub manifest (`packaging/flatpak/`) that builds the app and all its dependencies from
  source.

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

[2.3.0]: https://github.com/marcio-goveia/coruja/releases/tag/v2.3.0
[2.2.0]: https://github.com/marcio-goveia/coruja/releases/tag/v2.2.0
[2.1.0]: https://github.com/marcio-goveia/coruja/releases/tag/v2.1.0
[2.0.1]: https://github.com/marcio-goveia/coruja/releases/tag/v2.0.1
[2.0.0]: https://github.com/marcio-goveia/coruja/releases/tag/v2.0.0
[1.1.0]: https://github.com/marcio-goveia/coruja/releases/tag/v1.1.0
[1.0.0]: https://github.com/marcio-goveia/coruja/releases/tag/v1.0.0
