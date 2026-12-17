# Tapo C200 Control (Linux)

App desktop (PySide6) para monitorar e controlar a câmera Tapo C200 pela rede local.

- Vídeo ao vivo via RTSP (HD/SD), reconexão automática, tela cheia
- Movimento (pan/tilt): direcional, setas/WASD, clique no vídeo para mirar, passo ajustável
- Posições salvas (presets): ir, salvar, excluir
- Privacidade, LED, detecção de movimento, rastreamento automático, visão noturna
- Picture-in-Picture (Ctrl+P): janela flutuante sempre no topo, arrastável, com setas para mover a câmera
- Áudio ao vivo com volume (Ctrl+M liga/desliga, também no PiP)
- Notificações na área de trabalho, cada uma pode ser ligada/desligada:
  - **Movimento**: análise do vídeo neste computador (padrão) ou eventos ONVIF da câmera
  - **Bebê chorando**: IA local (YAMNet) sobre o áudio da câmera — nada vai para a nuvem
  - sensibilidade, som do alerta, intervalo mínimo entre alertas e histórico de eventos
- Foto (`~/Imagens/Tapo`) e gravação sem recompressão via ffmpeg (`~/Vídeos/Tapo`)
- Calibrar motor e reiniciar a câmera

## Uso

    ./run.sh          # executa (cria o .venv na 1ª vez)
    ./install.sh      # adiciona "Tapo C200" ao menu de aplicativos

## Credenciais

| Campo | Onde obter | Usado para |
|---|---|---|
| Usuário/senha da **conta da câmera** | App Tapo › câmera › Configurações › Configurações avançadas › Conta da câmera | RTSP (vídeo) |
| Senha da **conta Tapo** | Senha do seu login TP-Link | Controle (motor, ajustes) — login como `admin` |

Firmwares recentes exigem ativar **Eu › Tapo Lab › Compatibilidade com terceiros** no app.
Senhas ficam no chaveiro do sistema (GNOME Keyring); o resto em `~/.config/tapo-c200/config.json`.

Muitas tentativas de login erradas fazem a câmera bloquear o acesso local por ~30 min.

## Wayland

No GNOME/Wayland o app roda via XWayland para que o PiP possa ficar sempre no topo.
Para forçar Wayland nativo (PiP sem "sempre no topo"): `TAPO_WAYLAND=1 ./run.sh`.

## Detalhes técnicos

A C200 aceita só uma conexão RTSP por stream, então o app abre **uma** conexão (ffmpeg)
que entrega vídeo, áudio (16 kHz) e um feed MPEG-TS usado pela gravação.

A câmera não envia eventos de choro pela rede local (só para a nuvem/app Tapo), por isso a
detecção roda aqui com o modelo YAMNet (`tapo_c200/models/yamnet.tflite`, Apache 2.0).

## Licença

Código sob a [licença MIT](LICENSE). O modelo `tapo_c200/models/yamnet.tflite` é do Google
(YAMNet) e é distribuído sob a licença Apache 2.0.
