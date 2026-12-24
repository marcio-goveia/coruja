"""User-interface translations.

Source strings are English. `tr()` looks them up in the table of the active
language and falls back to English for anything missing. Placeholders use
str.format syntax: tr("Photo saved to {path}", path=p).
"""

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

LANGUAGES = {
    "en": "English",
    "es": "Español",
    "pt_BR": "Português (Brasil)",
}
DEFAULT_LANGUAGE = "en"

_current = DEFAULT_LANGUAGE
_qt_translators: list[QTranslator] = []


def resolve(code: str) -> str:
    """Map a config value ("auto" or a language code) to a supported language."""
    if code in LANGUAGES:
        return code
    system = QLocale.system().name()  # e.g. "pt_BR", "es_AR", "en_US"
    if system.startswith("pt"):
        return "pt_BR"
    if system.startswith("es"):
        return "es"
    return DEFAULT_LANGUAGE


def set_language(code: str) -> str:
    global _current
    _current = resolve(code)
    return _current


def current_language() -> str:
    return _current


def tr(text: str, **kwargs: object) -> str:
    translated = _TRANSLATIONS.get(_current, {}).get(text, text)
    return translated.format(**kwargs) if kwargs else translated


def install_qt_translations(app: QCoreApplication) -> None:
    """Translate Qt's own strings (Yes/No, Save/Cancel, context menus)."""
    for translator in _qt_translators:
        app.removeTranslator(translator)
    _qt_translators.clear()
    if _current == "en":
        return
    path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    for name in ("qtbase", "qt"):
        translator = QTranslator(app)
        if translator.load(f"{name}_{_current}", path) or translator.load(
            f"{name}_{_current.split('_')[0]}", path
        ):
            app.installTranslator(translator)
            _qt_translators.append(translator)
            break


# Long texts, kept as constants so the key is written once.
SETTINGS_HINT = (
    "<small><b>Camera account</b>: created in the Tapo app under Camera settings › "
    "Advanced settings › Camera account (the same one used for RTSP).<br>"
    "<b>Tapo account password</b>: the password of your TP-Link/Tapo login; required to "
    "move the camera. On recent firmware also enable <i>Me › Tapo Lab › "
    "Third-Party Compatibility</i>.</small>"
)
SHORTCUTS_HINT = (
    "<small>Arrows/WASD move · F11 full screen · Ctrl+P PiP · Ctrl+M sound · Ctrl+S photo</small>"
)
MOTION_SOURCE_TIP = (
    "This computer: analyzes the video here (ignores the camera's own panning).\n"
    "Camera: uses the camera's own detection via ONVIF (must be enabled in the Control tab; "
    "on some C200 firmware these events never arrive)."
)
CRY_TIP = (
    "Analyzes the camera audio on this computer with AI (YAMNet), without sending anything to the cloud."
)
AUTH_REFUSED = (
    "Authentication refused. Use the Tapo (cloud) account password and enable "
    "'Third-Party Compatibility' in the app (Me > Tapo Lab)."
)

# (English, Brazilian Portuguese, Spanish)
_TABLE = [
    # settings dialog
    ("e.g. 192.168.0.50", "ex.: 192.168.0.50", "p. ej.: 192.168.0.50"),
    ("High (stream1)", "Alta (stream1)", "Alta (stream1)"),
    ("Low (stream2)", "Baixa (stream2)", "Baja (stream2)"),
    ("Invert horizontal", "Inverter horizontal", "Invertir horizontal"),
    (
        "Invert vertical (camera mounted upside down)",
        "Inverter vertical (câmera de cabeça para baixo)",
        "Invertir vertical (cámara montada al revés)",
    ),
    (
        "Store passwords in the system keyring",
        "Guardar senhas no chaveiro do sistema",
        "Guardar contraseñas en el llavero del sistema",
    ),
    (
        SETTINGS_HINT,
        "<small><b>Conta da câmera</b>: criada no app Tapo em Configurações da câmera › "
        "Configurações avançadas › Conta da câmera (é a mesma do RTSP).<br>"
        "<b>Senha da conta Tapo</b>: a senha do seu login TP-Link/Tapo; necessária para "
        "mover a câmera. Em firmwares recentes ative também <i>Eu › Tapo Lab › "
        "Compatibilidade com terceiros</i>.</small>",
        "<small><b>Cuenta de la cámara</b>: se crea en la app Tapo en Configuración de la cámara › "
        "Configuración avanzada › Cuenta de la cámara (es la misma del RTSP).<br>"
        "<b>Contraseña de la cuenta Tapo</b>: la contraseña de tu inicio de sesión TP-Link/Tapo; "
        "necesaria para mover la cámara. En firmwares recientes activa también <i>Yo › Tapo Lab › "
        "Compatibilidad con terceros</i>.</small>",
    ),
    ("Camera IP", "IP da câmera", "IP de la cámara"),
    ("User (camera account)", "Usuário (conta da câmera)", "Usuario (cuenta de la cámara)"),
    ("Password (camera account)", "Senha (conta da câmera)", "Contraseña (cuenta de la cámara)"),
    ("Tapo account password", "Senha da conta Tapo", "Contraseña de la cuenta Tapo"),
    ("Video quality", "Qualidade do vídeo", "Calidad de video"),
    ("Language", "Idioma", "Idioma"),
    ("System default", "Padrão do sistema", "Predeterminado del sistema"),
    ("Missing information", "Informação faltando", "Falta información"),
    ("Enter the camera IP.", "Informe o IP da câmera.", "Introduce la IP de la cámara."),
    ("Restart required", "Reinício necessário", "Reinicio necesario"),
    (
        "The new language will be applied after restarting the app. Restart now?",
        "O novo idioma será aplicado ao reiniciar o app. Reiniciar agora?",
        "El nuevo idioma se aplicará al reiniciar la aplicación. ¿Reiniciar ahora?",
    ),
    # main window
    ("Disconnected", "Desconectado", "Desconectado"),
    ("Control", "Controle", "Control"),
    ("Audio and alerts", "Áudio e alertas", "Audio y alertas"),
    ("Movement", "Movimento", "Movimiento"),
    (
        "Calibrate motor (returns to the reference position)",
        "Calibrar motor (volta à posição de referência)",
        "Calibrar motor (vuelve a la posición de referencia)",
    ),
    ("Step", "Passo", "Paso"),
    ("Click on the video to aim", "Clicar no vídeo para mirar", "Clic en el video para apuntar"),
    ("Saved positions", "Posições salvas", "Posiciones guardadas"),
    ("Go", "Ir", "Ir"),
    ("Move to the selected position", "Mover para a posição selecionada", "Mover a la posición seleccionada"),
    ("Save current", "Salvar atual", "Guardar actual"),
    ("Save the current position", "Salvar a posição atual", "Guardar la posición actual"),
    ("Delete", "Excluir", "Eliminar"),
    ("Camera", "Câmera", "Cámara"),
    ("Privacy mode", "Modo privacidade", "Modo privacidad"),
    ("Status LED", "LED de status", "LED de estado"),
    ("Motion detection", "Detecção de movimento", "Detección de movimiento"),
    ("Auto tracking", "Rastreamento automático", "Seguimiento automático"),
    ("Night vision", "Visão noturna", "Visión nocturna"),
    ("Auto", "Automática", "Automática"),
    ("Always on", "Sempre ligada", "Siempre encendida"),
    ("Off", "Desligada", "Apagada"),
    ("Photo", "Foto", "Foto"),
    ("Record", "Gravar", "Grabar"),
    ("Stop recording", "Parar gravação", "Detener grabación"),
    ("Full screen", "Tela cheia", "Pantalla completa"),
    (
        "Full screen (F11 or double click)",
        "Tela cheia (F11 ou duplo clique)",
        "Pantalla completa (F11 o doble clic)",
    ),
    ("Camera options", "Opções da câmera", "Opciones de la cámara"),
    ("Reconnect", "Reconectar", "Reconectar"),
    ("Reboot camera…", "Reiniciar câmera…", "Reiniciar cámara…"),
    ("Save image (Ctrl+S)", "Salvar imagem (Ctrl+S)", "Guardar imagen (Ctrl+S)"),
    ("Record video (Ctrl+R)", "Gravar vídeo (Ctrl+R)", "Grabar video (Ctrl+R)"),
    (
        "Floating always-on-top video (Ctrl+P)",
        "Vídeo flutuante sempre no topo (Ctrl+P)",
        "Video flotante siempre visible (Ctrl+P)",
    ),
    (
        SHORTCUTS_HINT,
        "<small>Setas/WASD movem · F11 tela cheia · Ctrl+P PiP · Ctrl+M som · Ctrl+S foto</small>",
        "<small>Flechas/WASD mueven · F11 pantalla completa · Ctrl+P PiP · Ctrl+M sonido · "
        "Ctrl+S foto</small>",
    ),
    ("Audio", "Áudio", "Audio"),
    ("Play camera sound", "Ouvir o som da câmera", "Escuchar el sonido de la cámara"),
    ("Volume", "Volume", "Volumen"),
    ("Motion detected", "Movimento detectado", "Movimiento detectado"),
    ("This computer", "Este computador", "Este equipo"),
    ("Camera (ONVIF)", "Câmera (ONVIF)", "Cámara (ONVIF)"),
    (
        MOTION_SOURCE_TIP,
        "Este computador: analisa o vídeo aqui (ignora o giro da câmera).\n"
        "Câmera: usa a detecção da própria câmera via ONVIF (precisa estar ligada na aba "
        "Controle; em alguns firmwares da C200 esses eventos não chegam).",
        "Este equipo: analiza el video aquí (ignora el giro de la cámara).\n"
        "Cámara: usa la detección de la propia cámara vía ONVIF (debe estar activada en la "
        "pestaña Control; en algunos firmwares de la C200 estos eventos no llegan).",
    ),
    ("Source", "Fonte", "Fuente"),
    ("Sensitivity", "Sensibilidade", "Sensibilidad"),
    ("High", "Alta", "Alta"),
    ("Medium", "Média", "Media"),
    ("Low", "Baixa", "Baja"),
    ("Baby crying", "Bebê chorando", "Bebé llorando"),
    (
        CRY_TIP,
        "Analisa o áudio da câmera neste computador com IA (YAMNet), sem enviar nada à nuvem.",
        "Analiza el audio de la cámara en este equipo con IA (YAMNet), sin enviar nada a la nube.",
    ),
    ("Crying level: —", "Nível de choro: —", "Nivel de llanto: —"),
    ("Crying level: {percent}%", "Nível de choro: {percent}%", "Nivel de llanto: {percent}%"),
    ("Play a sound on alerts", "Tocar som no alerta", "Reproducir sonido en las alertas"),
    ("Minimum interval", "Intervalo mínimo", "Intervalo mínimo"),
    (
        "Minimum time between two alerts of the same type",
        "Tempo mínimo entre dois alertas do mesmo tipo",
        "Tiempo mínimo entre dos alertas del mismo tipo",
    ),
    ("Test notification", "Testar notificação", "Probar notificación"),
    ("Events", "Eventos", "Eventos"),
    ("No events yet.", "Nenhum evento ainda.", "Aún no hay eventos."),
    (
        "Click a motion event to see its photo.",
        "Clique em um evento de movimento para ver a foto.",
        "Haz clic en un evento de movimiento para ver la foto.",
    ),
    (
        "Events are discarded when the app closes. To keep them, see ⚙ Settings.",
        "Os eventos são descartados ao fechar o app. Para mantê-los, veja ⚙ Configurações.",
        "Los eventos se descartan al cerrar la app. Para conservarlos, ve a ⚙ Configuración.",
    ),
    ("Connecting to the camera control…", "Conectando ao controle…", "Conectando al control…"),
    (
        "ffmpeg was not found: install it to see the video",
        "ffmpeg não encontrado: instale-o para ver o vídeo",
        "No se encontró ffmpeg: instálalo para ver el video",
    ),
    ("Connecting…", "Conectando…", "Conectando…"),
    ("Video saved to {path}", "Vídeo salvo em {path}", "Video guardado en {path}"),
    ("● Connected — {info}", "● Conectado — {info}", "● Conectado — {info}"),
    (
        "● Control unavailable — {info}",
        "● Controle indisponível — {info}",
        "● Control no disponible — {info}",
    ),
    ("Camera rebooting…", "Câmera reiniciando…", "Cámara reiniciando…"),
    ("Calibrating motor…", "Calibrando motor…", "Calibrando motor…"),
    ("Error ({tag}): {message}", "Erro ({tag}): {message}", "Error ({tag}): {message}"),
    ("Calibrate", "Calibrar", "Calibrar"),
    (
        "Calibrate the motor? The camera will turn all the way around and come back.",
        "Calibrar o motor? A câmera vai girar completamente e voltar.",
        "¿Calibrar el motor? La cámara girará por completo y volverá.",
    ),
    ("Reboot", "Reiniciar", "Reiniciar"),
    ("Save position", "Salvar posição", "Guardar posición"),
    ("Position name:", "Nome da posição:", "Nombre de la posición:"),
    ("Delete the position “{name}”?", "Excluir a posição “{name}”?", "¿Eliminar la posición «{name}»?"),
    ("No image to save", "Sem imagem para salvar", "No hay imagen para guardar"),
    ("Photo saved to {path}", "Foto salva em {path}", "Foto guardada en {path}"),
    ("Finishing the video…", "Finalizando o vídeo…", "Finalizando el video…"),
    ("Recording…", "Gravando…", "Grabando…"),
    (
        "Analyzing the video on this computer",
        "Analisando o vídeo neste computador",
        "Analizando el video en este equipo",
    ),
    ("The camera detected motion.", "A câmera detectou movimento.", "La cámara detectó movimiento."),
    (
        "Baby crying detected in the camera audio.",
        "Choro de bebê detectado no áudio da câmera.",
        "Llanto de bebé detectado en el audio de la cámara.",
    ),
    ("Notification test", "Teste de notificação", "Prueba de notificación"),
    (
        "Coruja notifications are working.",
        "As notificações do Coruja estão funcionando.",
        "Las notificaciones de Coruja funcionan.",
    ),
    # motion events / cry detector
    ("Watching for motion", "Monitorando movimento", "Vigilando movimiento"),
    (
        "Motion events unavailable ({error}); retrying",
        "Eventos de movimento indisponíveis ({error}); tentando de novo",
        "Eventos de movimiento no disponibles ({error}); reintentando",
    ),
    (
        "Cry detector unavailable: {error}",
        "Detector de choro indisponível: {error}",
        "Detector de llanto no disponible: {error}",
    ),
    # camera control
    ("Camera not configured", "Câmera não configurada", "Cámara no configurada"),
    (
        "Enter the Tapo account password",
        "Informe a senha da conta Tapo",
        "Introduce la contraseña de la cuenta Tapo",
    ),
    (
        "The camera temporarily blocked logins (too many attempts). Wait about 30 min.",
        "Câmera bloqueou logins temporariamente (muitas tentativas). Aguarde ~30 min.",
        "La cámara bloqueó temporalmente los inicios de sesión (demasiados intentos). Espera unos 30 min.",
    ),
    (
        AUTH_REFUSED,
        "Autenticação recusada. Use a senha da conta Tapo (nuvem) e ative "
        "'Compatibilidade com terceiros' no app (Eu > Tapo Lab).",
        "Autenticación rechazada. Usa la contraseña de la cuenta Tapo (nube) y activa "
        "'Compatibilidad con terceros' en la app (Yo > Tapo Lab).",
    ),
    (
        "No response from the camera (check IP/network).",
        "Sem resposta da câmera (verifique IP/rede).",
        "Sin respuesta de la cámara (revisa IP/red).",
    ),
    # stream
    ("Connecting to the stream…", "Conectando ao stream…", "Conectando al stream…"),
    ("Stream lost, reconnecting…", "Stream perdido, reconectando…", "Stream perdido, reconectando…"),
    (
        "Failed to open the stream. Retrying in {seconds}s",
        "Falha ao abrir o stream. Nova tentativa em {seconds}s",
        "No se pudo abrir el stream. Reintentando en {seconds}s",
    ),
    ("Stream connected", "Stream conectado", "Stream conectado"),
    (
        "Failed to start ffmpeg: {error}",
        "Falha ao iniciar ffmpeg: {error}",
        "No se pudo iniciar ffmpeg: {error}",
    ),
    ("No video", "Sem vídeo", "Sin video"),
    # system tray
    (
        "Show icon in the system tray",
        "Mostrar ícone na bandeja do sistema",
        "Mostrar icono en la bandeja del sistema",
    ),
    (
        "Keep running in the tray when the window is closed",
        "Ao fechar a janela, continuar rodando na bandeja",
        "Seguir ejecutándose en la bandeja al cerrar la ventana",
    ),
    (
        "This desktop has no system tray.",
        "Este desktop não tem bandeja do sistema.",
        "Este escritorio no tiene bandeja del sistema.",
    ),
    (
        "Still running in the system tray. Use the tray menu to quit.",
        "Continua rodando na bandeja do sistema. Use o menu da bandeja para sair.",
        "Sigue ejecutándose en la bandeja del sistema. Usa el menú de la bandeja para salir.",
    ),
    ("Show window", "Mostrar janela", "Mostrar ventana"),
    ("Hide window", "Esconder janela", "Ocultar ventana"),
    ("Picture-in-Picture", "Picture-in-Picture", "Picture-in-Picture"),
    ("Sound", "Som", "Sonido"),
    ("Take photo", "Tirar foto", "Tomar foto"),
    ("Start recording", "Iniciar gravação", "Iniciar grabación"),
    ("Quit", "Sair", "Salir"),
    # PiP
    ("Sound on/off (Ctrl+M)", "Ligar/desligar som (Ctrl+M)", "Activar/desactivar sonido (Ctrl+M)"),
    (
        "Back to the main window (double click)",
        "Voltar à janela principal (duplo clique)",
        "Volver a la ventana principal (doble clic)",
    ),
    ("Close PiP", "Fechar PiP", "Cerrar PiP"),
    ("Move camera", "Mover câmera", "Mover cámara"),
    # Several cameras
    (
        "Add a camera to start (Add camera, on the left)",
        "Adicione uma câmera para começar (Adicionar câmera, à esquerda)",
        "Agrega una cámara para empezar (Agregar cámara, a la izquierda)",
    ),
    ("Add camera", "Adicionar câmera", "Agregar cámara"),
    ("Alert on motion", "Alertar quando houver movimento", "Alertar cuando haya movimiento"),
    ("Alert when a baby cries", "Alertar quando o bebê chorar", "Alertar cuando el bebé llore"),
    ("Alerts from this camera", "Alertas desta câmera", "Alertas de esta cámara"),
    ("All cameras", "Todas as câmeras", "Todas las cámaras"),
    ("Another camera already uses this IP.", "Outra câmera já usa este IP.", "Otra cámara ya usa esta IP."),
    ("Camera already added", "Câmera já adicionada", "Cámara ya agregada"),
    ("Camera {number}", "Câmera {number}", "Cámara {number}"),
    ("Cameras", "Câmeras", "Cámaras"),
    (
        "Cameras are added and edited in the list on the left (Manage cameras).",
        "As câmeras são adicionadas e editadas na lista à esquerda (Gerenciar câmeras).",
        "Las cámaras se agregan y editan en la lista de la izquierda (Administrar cámaras).",
    ),
    ("Click a camera to use it.", "Clique em uma câmera para usá-la.", "Haz clic en una cámara para usarla."),
    ("Close", "Fechar", "Cerrar"),
    (
        "Keep the event history and its photos",
        "Manter o histórico de eventos e as fotos",
        "Conservar el historial de eventos y las fotos",
    ),
    ("Delete automatically", "Apagar automaticamente", "Borrar automáticamente"),
    ("Never", "Nunca", "Nunca"),
    ("After {days} days", "Após {days} dias", "Después de {days} días"),
    ("Choose…", "Escolher…", "Elegir…"),
    ("Folder", "Pasta", "Carpeta"),
    ("Event history", "Histórico de eventos", "Historial de eventos"),
    (
        "Off: events and photos are discarded when the app closes. On: they are stored in this "
        "folder. Automatic deletion removes old events and their photos for good, starting when you "
        "save. Changing the folder does not move what is stored.",
        "Desligado: eventos e fotos são descartados ao fechar o app. Ligado: ficam guardados nesta "
        "pasta. A limpeza automática apaga de vez os eventos antigos e suas fotos, já ao salvar. "
        "Trocar a pasta não move o que já está guardado.",
        "Desactivado: los eventos y las fotos se descartan al cerrar la app. Activado: se guardan en "
        "esta carpeta. El borrado automático elimina para siempre los eventos antiguos y sus fotos, ya "
        "al guardar. Cambiar la carpeta no mueve lo ya guardado.",
    ),
    (
        "Folder for the event history",
        "Pasta para o histórico de eventos",
        "Carpeta para el historial de eventos",
    ),
    (
        "This folder cannot be used: {error}",
        "Não é possível usar esta pasta: {error}",
        "No se puede usar esta carpeta: {error}",
    ),
    (
        "Could not store the event: {error}",
        "Não foi possível guardar o evento: {error}",
        "No se pudo guardar el evento: {error}",
    ),
    (
        "Kept in the event history: {path}",
        "Guardada no histórico de eventos: {path}",
        "Guardada en el historial de eventos: {path}",
    ),
    (
        "The photo file was not found",
        "O arquivo da foto não foi encontrado",
        "No se encontró el archivo de la foto",
    ),
    ("photo", "foto", "foto"),
    ("Click to see the photo", "Clique para ver a foto", "Haz clic para ver la foto"),
    ("Save photo", "Salvar foto", "Guardar foto"),
    (
        "Photos not saved are discarded when the app closes.",
        "As fotos não salvas são descartadas ao fechar o app.",
        "Las fotos no guardadas se descartan al cerrar la app.",
    ),
    (
        "Could not save the photo: {error}",
        "Não foi possível salvar a foto: {error}",
        "No se pudo guardar la foto: {error}",
    ),
    ("Connected", "Conectada", "Conectada"),
    ("Disconnected, retrying", "Desconectada, tentando de novo", "Desconectada, reintentando"),
    (
        "Drag to reorder: the order sets the shortcuts (Ctrl+1…9) and the mosaic.",
        "Arraste para reordenar: a ordem define os atalhos (Ctrl+1…9) e o mosaico.",
        "Arrastra para reordenar: el orden define los atajos (Ctrl+1…9) y el mosaico.",
    ),
    ("Edit camera", "Editar câmera", "Editar cámara"),
    ("Edit camera…", "Editar câmera…", "Editar cámara…"),
    ("Edit…", "Editar…", "Editar…"),
    (
        "Enter the camera IP and the camera account first.",
        "Preencha antes o IP e a conta da câmera.",
        "Primero completa la IP y la cuenta de la cámara.",
    ),
    (
        "High CPU use: your computer is struggling with this many cameras.",
        "Uso alto de CPU: o computador está com dificuldade com tantas câmeras.",
        "Uso alto de CPU: el equipo tiene dificultades con tantas cámaras.",
    ),
    ("Manage cameras", "Gerenciar câmeras", "Administrar cámaras"),
    (
        "Mosaic of all cameras (Ctrl+0)",
        "Mosaico de todas as câmeras (Ctrl+0)",
        "Mosaico de todas las cámaras (Ctrl+0)",
    ),
    ("Name", "Nome", "Nombre"),
    (
        "No new camera found: type its IP.",
        "Nenhuma câmera nova encontrada: digite o IP.",
        "No se encontró ninguna cámara nueva: escribe su IP.",
    ),
    ("Not set up", "Não configurada", "Sin configurar"),
    ("Pause all alerts", "Pausar todos os alertas", "Pausar todas las alertas"),
    ("Reboot {name}?", "Reiniciar {name}?", "¿Reiniciar {name}?"),
    ("Remove", "Remover", "Quitar"),
    ("Remove camera", "Remover câmera", "Quitar cámara"),
    ("Remove {name} from Coruja?", "Remover {name} do Coruja?", "¿Quitar {name} de Coruja?"),
    (
        "Same Tapo account as my other cameras",
        "Mesma conta Tapo das outras câmeras",
        "Misma cuenta Tapo que mis otras cámaras",
    ),
    ("Search the network", "Buscar na rede", "Buscar en la red"),
    ("Searching the network…", "Buscando na rede…", "Buscando en la red…"),
    (
        "Set the camera IP and account (right click the camera › Edit)",
        "Configure o IP e a conta da câmera (botão direito na câmera › Editar)",
        "Configura la IP y la cuenta de la cámara (clic derecho en la cámara › Editar)",
    ),
    ("Settings", "Configurações", "Configuración"),
    ("Switch camera", "Trocar câmera", "Cambiar cámara"),
    ("Test connection", "Testar conexão", "Probar conexión"),
    ("Video off", "Vídeo desligado", "Video apagado"),
    ("Watching for alerts", "Vigiando alertas", "Vigilando alertas"),
    (
        "Your computer is struggling with this many cameras. Turn off alerts on some cameras, or remove some.",
        "O computador está com dificuldade com tantas câmeras. Desligue os alertas de algumas câmeras ou remova algumas.",
        "El equipo tiene dificultades con tantas cámaras. Desactiva las alertas de algunas cámaras o quita algunas.",
    ),
    ("e.g. Nursery", "ex.: Quarto do bebê", "p. ej.: Cuarto del bebé"),
    ("{alert} · show", "{alert} · ver", "{alert} · ver"),
    ("{camera}: {alert}", "{camera}: {alert}", "{camera}: {alert}"),
    (
        "{online} of {total} cameras with video",
        "{online} de {total} câmeras com vídeo",
        "{online} de {total} cámaras con video",
    ),
    (
        "✓ The camera answered and sent video.",
        "✓ A câmera respondeu e enviou vídeo.",
        "✓ La cámara respondió y envió video.",
    ),
    (
        "✗ No video: check the IP, the camera account and that the camera is on.",
        "✗ Sem vídeo: confira o IP, a conta da câmera e se ela está ligada.",
        "✗ Sin video: revisa la IP, la cuenta de la cámara y que esté encendida.",
    ),
    (
        "Check for new versions",
        "Verificar se há novas versões",
        "Buscar nuevas versiones",
    ),
    (
        "Once a day, Coruja asks GitHub for the latest version. Nothing about you or your cameras is sent.",
        "Uma vez por dia, o Coruja pergunta ao GitHub qual é a versão mais recente. Nada sobre você ou suas câmeras é enviado.",
        "Una vez al día, Coruja consulta a GitHub cuál es la última versión. No se envía nada sobre ti ni tus cámaras.",
    ),
    (
        "Coruja {version} is available",
        "O Coruja {version} está disponível",
        "Coruja {version} está disponible",
    ),
    ("Download", "Baixar", "Descargar"),
    ("What’s new", "Novidades", "Novedades"),
    ("Not now", "Agora não", "Ahora no"),
    ("Update", "Atualizar", "Actualizar"),
    ("Downloading Coruja {version}…", "Baixando o Coruja {version}…", "Descargando Coruja {version}…"),
    ("Coruja {version} is ready", "O Coruja {version} está pronto", "Coruja {version} está listo"),
    (
        "It will be installed when you quit Coruja.",
        "Ele será instalado quando você sair do Coruja.",
        "Se instalará cuando salgas de Coruja.",
    ),
    ("Restart now", "Reiniciar agora", "Reiniciar ahora"),
    (
        "Could not update to Coruja {version}",
        "Não foi possível atualizar para o Coruja {version}",
        "No se pudo actualizar a Coruja {version}",
    ),
    (
        "The download failed. Check the internet connection.",
        "O download falhou. Verifique a conexão com a internet.",
        "La descarga falló. Revisa la conexión a internet.",
    ),
    (
        "The file is not signed by the Coruja project, so it was not installed.",
        "O arquivo não tem a assinatura do projeto Coruja, por isso não foi instalado.",
        "El archivo no tiene la firma del proyecto Coruja, así que no se instaló.",
    ),
    (
        "The new version could not be prepared.",
        "Não foi possível preparar a nova versão.",
        "No se pudo preparar la nueva versión.",
    ),
    ("Try again", "Tentar de novo", "Reintentar"),
]

_TRANSLATIONS = {
    "pt_BR": {en: pt for en, pt, _es in _TABLE},
    "es": {en: es for en, _pt, es in _TABLE},
}
