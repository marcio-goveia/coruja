# Coruja

*[Leia em português](#português)*

**Website and downloads:** https://marcio-goveia.github.io/coruja/

Desktop app (PySide6) to view and control TP-Link Tapo C200 cameras over the local network,
for **Linux, Windows and macOS**. The interface is available in English, Spanish and
Brazilian Portuguese.

> **Coruja** ("owl" in Portuguese) was called **Tapo C200** up to version 1.1. Settings and
> passwords of the old version are imported automatically on the first start.
> Coruja is an independent project, not made, endorsed or supported by TP-Link.

![All cameras in a mosaic, with a motion alert on one of them](docs/screenshots/mosaic.jpg)

![One camera large, with the video bar and the camera controls](docs/screenshots/main-window.jpg)

![Picture-in-Picture: the camera in a small window that stays on top of other apps](docs/screenshots/picture-in-picture.jpg)

<sub>The rooms in the screenshots are sample images, not real homes.</sub>

## Features

- **Several cameras**: a mosaic of all of them, or one large with its controls (Ctrl+1…9,
  Ctrl+0 or Esc for the mosaic); "Search the network" finds cameras when adding one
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
  - Events tab: click a motion event to see its photo; photos stay in memory until the app closes
  - optional event history (⚙ Settings): events and photos are kept in a folder of your choice,
    with optional automatic deletion of the old ones
  - each notification names the camera; "Pause all alerts" silences every camera at once
  - cameras that are not on screen keep watching for alerts, in low quality to save resources
- Snapshots (`Pictures/Coruja/<camera>`) and recordings without re-encoding (`Videos/Coruja/<camera>`,
  `Movies/…` on macOS) in your user folders, whatever their name in your language
- Motor calibration and camera reboot
- Interface language: English, Español, Português (Brasil) or the system default (⚙ Settings)
- System tray icon with quick actions (show/hide, PiP, sound, alerts, photo, recording, quit);
  optionally keeps running in the tray when the window is closed. Both can be turned off in ⚙ Settings
- New version notice: once a day Coruja asks GitHub for the latest release and, if there is a
  newer one, shows a notice (see [Privacy](#privacy))
- One-click update with the Windows installer, the macOS app, the AppImage, the `.tar.gz` and the
  `.deb` (which asks for the administrator password): Coruja downloads the new version, checks
  its signature and installs it when you quit, or right away with **Restart now**. It never
  restarts by itself, so the cameras keep running until you choose. Flatpak and the Windows
  portable `.zip` get the notice with a link to the download page

## Installation

Download the package for your system from the
[Releases](https://github.com/marcio-goveia/coruja/releases) page. All of them are
self-contained: Python, Qt and a minimal ffmpeg are included.

| System | Package | How to install |
|---|---|---|
| Windows 10/11 (x64) | `coruja-<version>-windows-x64-setup.exe` | run it; installs for your user only, no administrator rights needed |
| Windows, portable | `coruja-<version>-windows-x64-portable.zip` | extract and run `coruja\coruja.exe` |
| macOS 14+, Apple Silicon | `coruja-<version>-macos-arm64.dmg` | open it and drag **Coruja** to Applications |
| macOS 14+, Intel | `coruja-<version>-macos-x86_64.dmg` | same |
| Ubuntu, Zorin OS, Mint, Debian | `coruja_<version>_amd64.deb` | `sudo apt install ./coruja_<version>_amd64.deb` |
| Linux | `Coruja-<version>-x86_64.AppImage` | `chmod +x` the file and run it |
| Linux | `coruja-<version>-x86_64.flatpak` | `flatpak install --user ./coruja-<version>-x86_64.flatpak` (pulls the Freedesktop runtime from Flathub) |
| Linux | `coruja-<version>-x86_64.tar.gz` | extract, then run `./app/coruja`, or `./install.sh` to add it to the menu (no root) |

The Linux `.deb`, AppImage and `.tar.gz` need an x86_64 distribution with glibc 2.39 or newer
(Ubuntu 24.04+ / Zorin OS 18, Debian 13+, Fedora 40+…); the Flatpak runs on any distribution.

### First start on Windows and macOS (unsigned app)

The Windows and macOS packages are not signed with a paid developer certificate yet, so the
system warns about them the first time. Check the download against `SHA256SUMS` from the
release page if you want to be sure it is the published file. `SHA256SUMS` is signed with the
project's key ([`packaging/update-signing-key.pub`](packaging/update-signing-key.pub)); the
app's one-click update installs only files listed there. To check the signature yourself:
`openssl pkeyutl -verify -pubin -inkey update-signing-key.pub -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig`.

- **Windows (SmartScreen):** if "Windows protected your PC" appears, click **More info**, then
  **Run anyway**. This is needed only once, for the installer. To check the file first:
  `Get-FileHash .\coruja-<version>-windows-x64-setup.exe` in PowerShell.
- **macOS (Gatekeeper):** after dragging the app to Applications, open it once; macOS says it
  cannot verify the developer. Then open **System Settings › Privacy & Security**, scroll to
  the message about "Coruja" and click **Open Anyway** (then **Open**). On macOS 14 you can
  instead right-click (Control-click) the app in Applications and choose **Open**. Or, in
  Terminal: `xattr -dr com.apple.quarantine "/Applications/Coruja.app"`.
  On macOS 15 and newer the app also asks for permission to **find devices on your local
  network**: allow it, or it cannot reach the camera (you can change it later in
  System Settings › Privacy & Security › Local Network).

### Where settings are kept

| System | Settings | Cache, log |
|---|---|---|
| Linux | `~/.config/coruja/` | `~/.cache/coruja/`, `~/.local/state/coruja/` |
| Linux, Flatpak | `~/.var/app/io.github.marcio_goveia.Coruja/` | same folder |
| Windows | `%LOCALAPPDATA%\coruja\` | same folder |
| macOS | `~/Library/Application Support/coruja/` | `~/Library/Caches/coruja/`, `…/Application Support/coruja/logs/` |

## Running from source

Requirements: Python 3.10+ and `ffmpeg` on the `PATH` (on Linux also `notify-send`, from
libnotify, for notifications).
[`uv`](https://docs.astral.sh/uv/) is recommended; without it `run.sh` uses `python3 -m venv` + `pip`.

    ./run.sh               # Linux/macOS: runs the app (sets up the environment on first run)
    ./run.sh --debug       # verbose log, also written to the log folder (see above)
    ./install.sh           # Linux: adds "Coruja" to the applications menu
    uv run coruja       # any system, Windows included

`CORUJA_FFMPEG=/path/to/ffmpeg` uses a specific ffmpeg; `CORUJA_DATA_DIR=<folder>` keeps
settings, cache and log in that folder (portable use, tests).

## Development

The project uses `uv` (dependencies pinned in `uv.lock`), [ruff](https://docs.astral.sh/ruff/)
for linting and formatting, [mypy](https://mypy-lang.org/) for types and pytest
(with pytest-qt) for tests. CI runs the checks on every push and the tests on Linux,
Windows, macOS (Apple Silicon) and macOS (Intel).

    uv sync                     # create .venv with the app and the dev tools
    uv run pytest               # tests (Qt runs offscreen; ffmpeg comes from the PATH or imageio-ffmpeg)
    uv run ruff check .         # lint
    uv run ruff format .        # format
    uv run mypy                 # type check

Code layout (`src/coruja/`):

| Module | Role |
|---|---|
| `app.py` | entry point: command line, logging, Qt setup |
| `stream.py` | the single ffmpeg connection: video frames (stdout), audio and recording feed (loopback TCP) |
| `session.py` | one camera's stream, control and alerts; which cameras stream, in which quality; CPU load warning |
| `camera.py` | pan/tilt and settings through the local Tapo API (pytapo), on a worker thread |
| `history.py` | the optional event history on disk |
| `discovery.py` | finding cameras on the local network (WS-Discovery and a port check) |
| `alerts.py` | turns detections into notifications (cooldown, event photos) |
| `motion.py`, `cry.py`, `onvif.py` | motion on the video, crying in the audio, camera motion events |
| `audio.py`, `notifications.py`, `imaging.py` | playback, notifications (notify-send or Qt), image helpers |
| `config.py`, `i18n.py`, `resources.py` | settings and keyring, translations, data files and per-system folders |
| `ui/` | main window, camera list and mosaic, tabs, camera and settings dialogs, PiP window, tray icon, theme |

## Releasing

1. Update `__version__` in `src/coruja/__init__.py`, the `<releases>` entry in
   `packaging/io.github.marcio_goveia.Coruja.metainfo.xml` and `CHANGELOG.md`.
2. Optionally run the **Release** workflow by hand (Actions › Release › Run workflow): it
   builds and self-tests every package without publishing anything.
3. Push a tag `vX.Y.Z`: the release workflow builds the Linux packages on Ubuntu 24.04, the
   Windows installer and `.zip` on Windows, and a `.dmg` on Apple Silicon and on Intel macOS.
   Every package runs `--self-test` (the Windows installer and the `.dmg` are also installed or
   mounted and tested), then all of them are published on the Releases page.

To build locally:

    packaging/build.sh            # Linux, all formats, written to dist/
    packaging/build.sh deb tar    # only some: bundle, tar, deb, appimage, flatpak
    packaging/build-macos.sh      # on a Mac: .dmg for its architecture
    packaging/build-ffmpeg.sh windows   # on Linux: ffmpeg.exe, cross-compiled
    packaging/build-windows.sh    # on Windows (Git Bash, Inno Setup 6): installer and .zip

`packaging/build-ffmpeg.sh` downloads and compiles a minimal LGPL ffmpeg (about a minute).
The Linux build needs a C compiler, `dpkg-deb`, `fakeroot` and `flatpak` with
`org.freedesktop.Platform//26.08`; the macOS build needs the Xcode command line tools; the
Windows ffmpeg is built with [llvm-mingw](https://github.com/mstorsjo/llvm-mingw), which the
script downloads.

## Website

`website/` is the source of the [landing page](https://marcio-goveia.github.io/coruja/), in
English and Brazilian Portuguese. `uv run --script website/build.py` builds it into
`website/dist/`. The *Website* workflow publishes it when it changes on `main` and after each
release, so the download links always point to the latest version. The ways to donate are in
`website/donations.toml`; the build checks the Pix code and makes its QR code.

## Credentials

| Field | Where to get it | Used for |
|---|---|---|
| **Camera account** user/password | Tapo app › camera › Settings › Advanced settings › Camera account | RTSP (video/audio) and ONVIF events |
| **Tapo account** password | Your TP-Link login password | Control (motor, settings), logs in as `admin` |

Recent firmware requires enabling **Me › Tapo Lab › Third-Party Compatibility** in the Tapo app.
Passwords are stored in the system keyring (GNOME Keyring/KWallet, Windows Credential Manager,
macOS Keychain); everything else goes to `config.json` in the settings folder (see above).

Too many failed login attempts make the camera block local access for about 30 minutes.

## Privacy

Video, audio, alerts and the event history stay on your computer and your local network:
Coruja has no account and no server of its own. Its only access to the internet is the
check for new versions, a request for the latest release to the GitHub API
(`api.github.com`) when the app starts and once a day. It carries only the app version
(in the User-Agent header); nothing about you or your cameras. When you click **Update**,
the new version is downloaded from GitHub too. Turn the check off in ⚙ Settings ›
*Check for new versions*.

## Wayland (Linux)

On GNOME/Wayland the app runs through XWayland so the PiP window can stay on top.
To force native Wayland (PiP will not stay on top): `CORUJA_WAYLAND=1 ./run.sh`.

## Technical notes

The C200 accepts only one RTSP session per stream, so the app opens a **single** ffmpeg
connection that provides the video (on its standard output), the audio (16 kHz) and an
MPEG-TS feed used for recording. The last two reach the app over loopback TCP connections
(127.0.0.1, a random port, one connection each), which work the same on every system.

The camera does not publish baby-cry events on the local network (only to the Tapo cloud/app),
so detection runs locally with Google's YAMNet model. Its published int8 weights are
converted once by `tools/export_yamnet.py` into `src/coruja/data/models/yamnet.npz`, and
`src/coruja/yamnet.py` runs the network with NumPy alone (about 8 ms per second of audio):
no machine-learning runtime, so it works on every system and builds from source anywhere.

Notifications: on Linux the app uses `notify-send` when it is installed (it shows the event
photo and marks crying alerts as urgent); otherwise, and on Windows and macOS, it uses Qt's
system tray notifications (Windows notifications, macOS Notification Center).

## License

Code under the [MIT License](LICENSE). The model weights `src/coruja/data/models/yamnet.npz` are Google's
YAMNet, distributed under the Apache 2.0 License.

---

## Português

App desktop (PySide6) para monitorar e controlar câmeras TP-Link Tapo C200 pela rede local,
para **Linux, Windows e macOS**. A interface está disponível em inglês, espanhol e português
do Brasil (⚙ Configurações › Idioma).

> **Coruja** se chamava **Tapo C200** até a versão 1.1. As configurações e senhas da versão
> antiga são importadas automaticamente na primeira execução. O Coruja é um projeto
> independente, sem ligação com a TP-Link.

**Site e downloads:** https://marcio-goveia.github.io/coruja/pt-br/

**Recursos:** **várias câmeras**, em mosaico ou uma grande com os controles (Ctrl+1…9;
Ctrl+0 ou Esc voltam ao mosaico), com "Buscar na rede" para encontrar as câmeras; vídeo ao
vivo (HD/SD) com tela cheia; movimento da câmera pelo direcional,
teclado ou clicando no vídeo; posições salvas; privacidade, LED, detecção de movimento,
rastreamento automático e visão noturna; janela PiP sempre no topo; áudio ao vivo; fotos e
gravação; notificações de **movimento** e de **bebê chorando** (IA local, nada vai para a
nuvem), ligadas ou desligadas por câmera, com o nome da câmera na notificação e "Pausar todos
os alertas"; câmeras fora da tela continuam vigiando, em qualidade baixa para poupar recursos; histórico de eventos com fotos, que
pode ser mantido na pasta que você escolher, com limpeza automática opcional (⚙ Configurações); ícone na bandeja do sistema com ações rápidas,
que pode continuar rodando ao fechar a janela (as duas opções podem ser desligadas em
⚙ Configurações); aviso de nova versão e atualização com um clique (instalador do Windows, app
do macOS, AppImage, `.tar.gz` e `.deb`, que pede a senha de administrador): o Coruja baixa a
nova versão, confere a assinatura e instala quando você sair, ou na hora com **Reiniciar
agora**. Ele nunca reinicia sozinho, então as câmeras continuam funcionando até você decidir.

**Privacidade:** vídeo, áudio, alertas e histórico ficam no seu computador e na sua rede; o
Coruja não tem conta nem servidor próprio. O único acesso à internet é a verificação de novas
versões: ao abrir e uma vez por dia, o app pergunta ao GitHub qual é a versão mais recente,
enviando apenas a versão do app. Ao clicar em **Atualizar**, a nova versão também é baixada do
GitHub. Para desligar a verificação: ⚙ Configurações › *Verificar se há novas
versões*.

**Instalação:** baixe o pacote do seu sistema na página de
[Releases](https://github.com/marcio-goveia/coruja/releases). Todos já trazem Python, Qt e
um ffmpeg mínimo.

- **Windows 10/11 (x64):** `coruja-<versão>-windows-x64-setup.exe` (instala só para o seu
  usuário, sem pedir administrador) ou o `.zip` portátil (extraia e rode
  `coruja\coruja.exe`).
- **macOS 14+:** `coruja-<versão>-macos-arm64.dmg` (Apple Silicon) ou `…-macos-x86_64.dmg`
  (Intel); abra e arraste o **Coruja** para Aplicativos.
- **Linux** (x86_64, glibc 2.39+: Ubuntu 24.04+ / Zorin OS 18, Debian 13+, Fedora 40+…; o
  Flatpak roda em qualquer distribuição):
  - `.deb`: `sudo apt install ./coruja_<versão>_amd64.deb`
  - AppImage: `chmod +x Coruja-<versão>-x86_64.AppImage` e execute
  - Flatpak: `flatpak install --user ./coruja-<versão>-x86_64.flatpak`
  - `.tar.gz`: extraia e rode `./app/coruja`, ou `./install.sh` para criar o atalho no menu

**Primeira execução no Windows e no macOS (app sem assinatura):** os pacotes ainda não são
assinados com certificado de desenvolvedor, então o sistema avisa na primeira vez. Se quiser,
confira o arquivo com o `SHA256SUMS` da página da release. Esse arquivo é assinado com a chave
do projeto (`packaging/update-signing-key.pub`), e a atualização com um clique só instala o que
estiver nele.

- **Windows (SmartScreen):** se aparecer "O Windows protegeu o computador", clique em
  **Mais informações** e depois em **Executar assim mesmo**. Só é preciso uma vez, no
  instalador.
- **macOS (Gatekeeper):** depois de arrastar o app para Aplicativos, abra-o uma vez; o macOS
  diz que não pode verificar o desenvolvedor. Vá em **Ajustes do Sistema › Privacidade e
  Segurança**, role até a mensagem sobre o "Coruja" e clique em **Abrir Mesmo Assim**
  (depois **Abrir**). No macOS 14 também dá para clicar com o botão direito (Control-clique)
  no app em Aplicativos e escolher **Abrir**. Ou, no Terminal:
  `xattr -dr com.apple.quarantine "/Applications/Coruja.app"`.
  No macOS 15 ou mais novo o app também pede permissão para **encontrar dispositivos na rede
  local**: permita, senão ele não alcança a câmera (dá para mudar depois em Ajustes do Sistema
  › Privacidade e Segurança › Rede Local).

**Onde ficam as configurações:** Linux `~/.config/coruja/` (Flatpak:
`~/.var/app/io.github.marcio_goveia.Coruja/`), Windows `%LOCALAPPDATA%\coruja\`, macOS
`~/Library/Application Support/coruja/`. As senhas ficam no chaveiro do sistema
(GNOME Keyring/KWallet, Gerenciador de Credenciais do Windows, Chaves do macOS).

**Rodar a partir do código** (requer Python 3.10+ e `ffmpeg` no `PATH`; no Linux também o
`notify-send`, para notificações):

    ./run.sh               # Linux/macOS: executa (cria o .venv na 1ª vez)
    ./install.sh           # Linux: adiciona "Coruja" ao menu de aplicativos
    uv run coruja       # qualquer sistema, inclusive Windows

**Desenvolvimento e pacotes:** `uv sync`, `uv run pytest`, `packaging/build.sh` (Linux),
`packaging/build-macos.sh` e `packaging/build-windows.sh`; os testes rodam no CI em Linux,
Windows e macOS, e cada tag `vX.Y.Z` gera e testa todos os pacotes. Detalhes nas seções
*Development* e *Releasing*, em inglês.

**Credenciais:**

- **Conta da câmera** (usuário e senha): app Tapo › câmera › Configurações › Configurações
  avançadas › Conta da câmera. Usada para vídeo, áudio e eventos ONVIF.
- **Senha da conta Tapo**: a senha do seu login TP-Link. Usada para mover a câmera e mudar
  ajustes.
- Em firmwares recentes, ative **Eu › Tapo Lab › Compatibilidade com terceiros** no app Tapo.
- Muitas tentativas de login erradas bloqueiam o acesso local por cerca de 30 minutos.

**Wayland (Linux):** o app roda via XWayland para o PiP ficar sempre no topo. Para usar Wayland
nativo (sem "sempre no topo"): `CORUJA_WAYLAND=1 ./run.sh`.

**Licença:** código sob a [licença MIT](LICENSE); o modelo YAMNet é do Google, sob a licença
Apache 2.0.
