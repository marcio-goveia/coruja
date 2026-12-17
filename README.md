# Tapo C200 Control (Linux)

*[Leia em português](#português)*

Desktop app (PySide6) to view and control a TP-Link Tapo C200 camera over the local network.
The interface is available in English, Spanish and Brazilian Portuguese.

## Features

- Live video over RTSP (HD/SD) with automatic reconnection and full screen
- Pan/tilt: direction pad, arrow keys/WASD, click on the video to aim, adjustable step
- Saved positions (presets): go to, save, delete
- Privacy mode, status LED, motion detection, auto tracking, night vision
- Picture-in-Picture (Ctrl+P): floating always-on-top window, draggable, with arrows to move the camera
- Live audio with volume control (Ctrl+M to toggle, also in the PiP window)
- Desktop notifications, each one can be turned on or off:
  - **Motion**: video analysis on this computer (default) or the camera's own ONVIF events
  - **Baby crying**: on-device AI (YAMNet) on the camera audio; nothing is sent to the cloud
  - sensitivity, alert sound, minimum interval between alerts and event history
- Snapshots (`~/Pictures/Tapo`) and recordings without re-encoding (`~/Videos/Tapo`);
  localized folders such as `~/Imagens` and `~/Vídeos` are used when they exist
- Motor calibration and camera reboot
- Interface language: English, Español, Português (Brasil) or the system default (⚙ Settings)
- System tray icon with quick actions (show/hide, PiP, sound, alerts, photo, recording, quit);
  optionally keeps running in the tray when the window is closed. Both can be turned off in ⚙ Settings

## Installation

Download a package from the [Releases](https://github.com/marcio-goveia/tapo-c200/releases)
page. All of them are self-contained (Python, Qt and a minimal ffmpeg included) and run on
x86_64 distributions with glibc 2.39 or newer (Ubuntu 24.04+ / Zorin OS 18, Debian 13+,
Fedora 40+…). The Flatpak runs on any distribution.

| Package | How to install |
|---|---|
| `.deb` (Ubuntu, Zorin, Mint, Debian) | `sudo apt install ./tapo-c200_1.0.0_amd64.deb` |
| AppImage | `chmod +x Tapo_C200-1.0.0-x86_64.AppImage` and run it |
| Flatpak | `flatpak install --user ./tapo-c200-1.0.0-x86_64.flatpak` (pulls the Freedesktop runtime from Flathub) |
| `.tar.gz` | extract, then run `./app/tapo-c200`, or `./install.sh` to add it to the menu (no root) |

The Flatpak keeps its settings in `~/.var/app/io.github.marcio_goveia.TapoC200/`, apart from
the other packages (`~/.config/tapo-c200/`).

## Running from source

Requirements: Python 3.10+, `ffmpeg` and `notify-send` (libnotify).
[`uv`](https://docs.astral.sh/uv/) is recommended; without it `run.sh` uses `python3 -m venv` + `pip`.

    ./run.sh               # runs the app (sets up the environment on first run)
    ./run.sh --debug       # verbose log, also written to ~/.local/state/tapo-c200/
    ./install.sh           # adds "Tapo C200" to the applications menu

## Development

The project uses `uv` (dependencies pinned in `uv.lock`), [ruff](https://docs.astral.sh/ruff/)
for linting and formatting, [mypy](https://mypy-lang.org/) for types and pytest
(with pytest-qt) for tests. CI runs all of them on every push.

    uv sync                     # create .venv with the app and the dev tools
    uv run pytest               # tests (Qt runs offscreen; stream tests need ffmpeg)
    uv run ruff check .         # lint
    uv run ruff format .        # format
    uv run mypy                 # type check

Code layout (`src/tapo_c200/`):

| Module | Role |
|---|---|
| `app.py` | entry point: command line, logging, Qt setup |
| `stream.py` | the single ffmpeg connection: video frames, audio, recording feed |
| `camera.py` | pan/tilt and settings through the local Tapo API (pytapo), on a worker thread |
| `alerts.py` | turns detections into notifications (cooldown, snapshots) |
| `motion.py`, `cry.py`, `onvif.py` | motion on the video, crying in the audio, camera motion events |
| `audio.py`, `notifications.py`, `imaging.py` | playback, desktop notifications, image helpers |
| `config.py`, `i18n.py`, `resources.py` | settings and keyring, translations, data files |
| `ui/` | main window, tabs, settings dialog, PiP window, tray icon, theme |

## Releasing

1. Update `__version__` in `src/tapo_c200/__init__.py`, the `<releases>` entry in
   `packaging/io.github.marcio_goveia.TapoC200.metainfo.xml` and `CHANGELOG.md`.
2. Push a tag `vX.Y.Z`: the release workflow builds and tests every package on
   Ubuntu 24.04 and publishes them on the Releases page.

To build locally:

    packaging/build.sh            # all formats, written to dist/
    packaging/build.sh deb tar    # only some: bundle, tar, deb, appimage, flatpak

This needs a C compiler, `dpkg-deb`, `fakeroot` and `flatpak` with
`org.freedesktop.Platform//26.08`. `packaging/build-ffmpeg.sh` downloads and compiles a
minimal LGPL ffmpeg (about a minute). Every bundle runs `--self-test` while building.

## Credentials

| Field | Where to get it | Used for |
|---|---|---|
| **Camera account** user/password | Tapo app › camera › Settings › Advanced settings › Camera account | RTSP (video/audio) and ONVIF events |
| **Tapo account** password | Your TP-Link login password | Control (motor, settings), logs in as `admin` |

Recent firmware requires enabling **Me › Tapo Lab › Third-Party Compatibility** in the Tapo app.
Passwords are stored in the system keyring (GNOME Keyring); everything else goes to
`~/.config/tapo-c200/config.json`.

Too many failed login attempts make the camera block local access for about 30 minutes.

## Wayland

On GNOME/Wayland the app runs through XWayland so the PiP window can stay on top.
To force native Wayland (PiP will not stay on top): `TAPO_WAYLAND=1 ./run.sh`.

## Technical notes

The C200 accepts only one RTSP session per stream, so the app opens a **single** ffmpeg
connection that provides the video, the audio (16 kHz) and an MPEG-TS feed used for recording.

The camera does not publish baby-cry events on the local network (only to the Tapo cloud/app),
so detection runs locally with the YAMNet model (`src/tapo_c200/data/models/yamnet.tflite`).

## License

Code under the [MIT License](LICENSE). The model `src/tapo_c200/data/models/yamnet.tflite` is Google's
YAMNet, distributed under the Apache 2.0 License.

---

## Português

App desktop (PySide6) para monitorar e controlar a câmera TP-Link Tapo C200 pela rede local.
A interface está disponível em inglês, espanhol e português do Brasil (⚙ Configurar › Idioma).

**Recursos:** vídeo ao vivo (HD/SD) com tela cheia; movimento da câmera pelo direcional,
teclado ou clicando no vídeo; posições salvas; privacidade, LED, detecção de movimento,
rastreamento automático e visão noturna; janela PiP sempre no topo; áudio ao vivo; fotos e
gravação; notificações de **movimento** e de **bebê chorando** (IA local, nada vai para a
nuvem), cada uma pode ser ligada ou desligada; ícone na bandeja do sistema com ações rápidas,
que pode continuar rodando ao fechar a janela (as duas opções podem ser desligadas em
⚙ Configurar).

**Instalação:** baixe um pacote na página de
[Releases](https://github.com/marcio-goveia/tapo-c200/releases). Todos já trazem Python, Qt e
um ffmpeg mínimo, e rodam em distribuições x86_64 com glibc 2.39 ou mais nova (Ubuntu 24.04+ /
Zorin OS 18, Debian 13+, Fedora 40+…); o Flatpak roda em qualquer distribuição.

- `.deb`: `sudo apt install ./tapo-c200_1.0.0_amd64.deb`
- AppImage: `chmod +x Tapo_C200-1.0.0-x86_64.AppImage` e execute
- Flatpak: `flatpak install --user ./tapo-c200-1.0.0-x86_64.flatpak`
- `.tar.gz`: extraia e rode `./app/tapo-c200`, ou `./install.sh` para criar o atalho no menu

**Rodar a partir do código** (requer Python 3.10+, `ffmpeg` e `notify-send`):

    ./run.sh          # executa (cria o .venv na 1ª vez)
    ./install.sh      # adiciona "Tapo C200" ao menu de aplicativos

**Desenvolvimento e pacotes:** `uv sync`, `uv run pytest` e `packaging/build.sh`; detalhes nas seções *Development* e *Releasing*, em inglês.

**Credenciais:**

- **Conta da câmera** (usuário e senha): app Tapo › câmera › Configurações › Configurações
  avançadas › Conta da câmera. Usada para vídeo, áudio e eventos ONVIF.
- **Senha da conta Tapo**: a senha do seu login TP-Link. Usada para mover a câmera e mudar
  ajustes.
- Em firmwares recentes, ative **Eu › Tapo Lab › Compatibilidade com terceiros** no app Tapo.
- Muitas tentativas de login erradas bloqueiam o acesso local por cerca de 30 minutos.

**Wayland:** o app roda via XWayland para o PiP ficar sempre no topo. Para usar Wayland
nativo (sem "sempre no topo"): `TAPO_WAYLAND=1 ./run.sh`.

**Licença:** código sob a [licença MIT](LICENSE); o modelo YAMNet é do Google, sob a licença
Apache 2.0.
