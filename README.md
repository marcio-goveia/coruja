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

## Requirements

- Linux with Python 3.10+ (developed on Zorin OS 18)
- `ffmpeg` (`sudo apt install ffmpeg`)
- `notify-send` (libnotify) for desktop notifications
- [`uv`](https://docs.astral.sh/uv/) is optional; `run.sh` falls back to `python3 -m venv` + `pip`

## Usage

    ./run.sh          # runs the app (creates .venv on first run)
    ./install.sh      # adds "Tapo C200" to the applications menu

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
so detection runs locally with the YAMNet model (`tapo_c200/models/yamnet.tflite`).

## License

Code under the [MIT License](LICENSE). The model `tapo_c200/models/yamnet.tflite` is Google's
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

**Requisitos:** Linux com Python 3.10+, `ffmpeg` e `notify-send`.

**Uso:**

    ./run.sh          # executa (cria o .venv na 1ª vez)
    ./install.sh      # adiciona "Tapo C200" ao menu de aplicativos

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
