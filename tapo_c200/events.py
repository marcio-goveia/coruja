"""Motion events from the camera (ONVIF pull-point) and desktop notifications."""

import base64
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import requests
from PySide6.QtCore import QObject, Signal

from .i18n import tr

ONVIF_PORT = 2020
SUBSCRIPTION_SECONDS = 600
RENEW_AFTER_SECONDS = 480
PULL_TIMEOUT_SECONDS = 10
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "tapo-c200" / "events"
MAX_CACHED_SNAPSHOTS = 50

_NS_EVENTS = "http://www.onvif.org/ver10/events/wsdl"
_SOAP_HEADERS = {"Content-Type": "application/soap+xml; charset=utf-8"}


class OnvifError(Exception):
    pass


class MotionWatcher(QObject):
    """Subscribes to the camera's ONVIF events and emits `motion` on IsMotion=true."""

    motion = Signal()
    status = Signal(str)

    def __init__(self, host: str, user: str, password: str, parent=None):
        super().__init__(parent)
        self.host, self.user, self.password = host, user, password
        self._running = False
        self._thread: threading.Thread | None = None
        self._session = requests.Session()
        self._subscription: str | None = None

    @property
    def running(self) -> bool:
        return self._running

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="onvif-events", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        # The pull loop exits after its current long-poll; don't block the UI on it.

    # ---------- SOAP helpers
    def _security_header(self) -> str:
        nonce = os.urandom(16)
        created = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        digest = base64.b64encode(
            hashlib.sha1(nonce + created.encode() + self.password.encode()).digest()).decode()
        return (
            '<wsse:Security xmlns:wsse="http://docs.oasis-open.org/wss/2004/01/'
            'oasis-200401-wss-wssecurity-secext-1.0.xsd" xmlns:wsu="http://docs.oasis-open.org/'
            'wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"><wsse:UsernameToken>'
            f"<wsse:Username>{_xml_escape(self.user)}</wsse:Username>"
            '<wsse:Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-'
            f'username-token-profile-1.0#PasswordDigest">{digest}</wsse:Password>'
            '<wsse:Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-'
            f'soap-message-security-1.0#Base64Binary">{base64.b64encode(nonce).decode()}'
            f"</wsse:Nonce><wsu:Created>{created}</wsu:Created></wsse:UsernameToken></wsse:Security>"
        )

    def _call(self, url: str, body: str, action: str | None = None, timeout=15) -> str:
        addressing = ""
        if action:
            addressing = f"<a:To>{url}</a:To><a:Action>{action}</a:Action>"
        envelope = (
            '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
            'xmlns:a="http://www.w3.org/2005/08/addressing">'
            f"<s:Header>{self._security_header()}{addressing}</s:Header>"
            f"<s:Body>{body}</s:Body></s:Envelope>"
        )
        response = self._session.post(url, data=envelope, headers=_SOAP_HEADERS, timeout=timeout)
        if response.status_code != 200:
            raise OnvifError(f"HTTP {response.status_code}")
        return response.text

    def _subscribe(self) -> str:
        text = self._call(
            f"http://{self.host}:{ONVIF_PORT}/onvif/service",
            f'<CreatePullPointSubscription xmlns="{_NS_EVENTS}"><InitialTerminationTime>'
            f"PT{SUBSCRIPTION_SECONDS}S</InitialTerminationTime></CreatePullPointSubscription>",
        )
        match = re.search(r"<[^>]*Address>([^<]+)<", text)
        if not match:
            raise OnvifError("no subscription address")
        return match.group(1)

    def _unsubscribe(self, address: str):
        try:
            self._call(address, '<Unsubscribe xmlns="http://docs.oasis-open.org/wsn/b-2"/>',
                       "http://docs.oasis-open.org/wsn/bw-2/SubscriptionManager/UnsubscribeRequest",
                       timeout=5)
        except Exception:
            pass

    def _pull(self, address: str) -> list[dict]:
        text = self._call(
            address,
            f'<PullMessages xmlns="{_NS_EVENTS}"><Timeout>PT{PULL_TIMEOUT_SECONDS}S</Timeout>'
            "<MessageLimit>20</MessageLimit></PullMessages>",
            f"{_NS_EVENTS}/PullPointSubscription/PullMessagesRequest",
            timeout=PULL_TIMEOUT_SECONDS + 10,
        )
        events = []
        for message in re.findall(r"NotificationMessage>(.*?)</[^>]*NotificationMessage>", text, re.S):
            topic = re.search(r"Topic[^>]*>([^<]+)<", message)
            data = dict(re.findall(r'SimpleItem Name="([^"]+)" Value="([^"]*)"', message))
            events.append({"topic": topic.group(1) if topic else "", **data})
        return events

    # ---------- loop
    def _run(self):
        backoff = 2
        while self._running:
            address = None
            try:
                address = self._subscribe()
                self.status.emit(tr("Watching for motion"))
                backoff = 2
                subscribed_at = time.monotonic()
                while self._running and time.monotonic() - subscribed_at < RENEW_AFTER_SECONDS:
                    for event in self._pull(address):
                        if event.get("IsMotion") == "true":
                            self.motion.emit()
            except Exception as exc:
                self.status.emit(tr("Motion events unavailable ({error}); retrying", error=exc))
                end = time.monotonic() + backoff
                while self._running and time.monotonic() < end:
                    time.sleep(0.5)
                backoff = min(backoff * 2, 60)
            finally:
                if address:
                    self._unsubscribe(address)


def _xml_escape(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


class Notifier:
    """Desktop notifications (notify-send, or gdbus as a fallback) and alert sounds."""

    SOUNDS_DIR = Path(__file__).resolve().parent / "sounds"

    def __init__(self, app_icon: str = "camera-web"):
        self.app_icon = app_icon
        self.has_notify_send = shutil.which("notify-send") is not None
        self.has_gdbus = shutil.which("gdbus") is not None
        self._sounds = {}

    def notify(self, title: str, body: str, image_path: str | None = None,
               urgent=False, play_sound=True):
        icon = image_path or self.app_icon
        if self.has_notify_send:
            cmd = ["notify-send", "-a", "Tapo C200", "-u", "critical" if urgent else "normal",
                   "-i", icon, title, body]
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif self.has_gdbus:
            hints = f"{{'urgency': <byte {2 if urgent else 1}>}}"
            cmd = ["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications",
                   "--object-path", "/org/freedesktop/Notifications",
                   "--method", "org.freedesktop.Notifications.Notify",
                   "Tapo C200", "0", icon, title, body, "[]", hints, "-1"]
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if play_sound:
            self.play("alert.wav" if urgent else "chime.wav")

    def play(self, name: str):
        """Play a bundled sound through Qt (no external player needed)."""
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QSoundEffect

        effect = self._sounds.get(name)
        if effect is None:
            effect = QSoundEffect()
            effect.setSource(QUrl.fromLocalFile(str(self.SOUNDS_DIR / name)))
            effect.setVolume(0.8)
            self._sounds[name] = effect
        effect.play()


def save_event_snapshot(frame, kind: str) -> str | None:
    """Save the current frame for the notification icon; keep the cache small."""
    if frame is None:
        return None
    from .imaging import save_jpeg

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / time.strftime(f"{kind}_%Y%m%d_%H%M%S.jpg")
    save_jpeg(frame, str(path), 85)
    old = sorted(CACHE_DIR.glob("*.jpg"))[:-MAX_CACHED_SNAPSHOTS]
    for stale in old:
        stale.unlink(missing_ok=True)
    return str(path)


# Fraction of changed pixels needed per sensitivity level.
LOCAL_MOTION_THRESHOLDS = {"high": 0.004, "medium": 0.012, "low": 0.035}
LOCAL_MOTION_FRAMES_REQUIRED = 3
LOCAL_MOTION_GLOBAL_CHANGE = 0.5  # ignore lighting/IR switches that change most of the image
LOCAL_MOTION_SIZE = (160, 90)


class LocalMotionDetector(QObject):
    """Frame-difference motion detection on the decoded video (runs on this computer)."""

    detected = Signal(float)  # fraction of the image that changed

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sensitivity = "medium"
        self._background = None
        self._consecutive = 0
        self._suppressed_until = 0.0

    def reset(self):
        self._background = None
        self._consecutive = 0

    def suppress(self, seconds: float):
        """Ignore motion for a while (e.g. while the camera itself is panning)."""
        self._suppressed_until = max(self._suppressed_until, time.monotonic() + seconds)
        self.reset()

    def process(self, frame):
        from .imaging import downscale_gray

        if frame is None:
            return
        gray = downscale_gray(frame, LOCAL_MOTION_SIZE)
        if self._background is None:
            self._background = gray
            return
        diff = np.abs(gray - self._background)
        self._background += 0.15 * (gray - self._background)  # running average
        changed = float((diff > 25).mean())

        if changed > LOCAL_MOTION_GLOBAL_CHANGE:
            # Lighting / IR switch: start over from the new image.
            self.suppress(2)
            return
        if time.monotonic() < self._suppressed_until:
            self._consecutive = 0
            return
        if changed >= LOCAL_MOTION_THRESHOLDS.get(self.sensitivity, 0.012):
            self._consecutive += 1
            if self._consecutive >= LOCAL_MOTION_FRAMES_REQUIRED:
                self._consecutive = 0
                self.detected.emit(changed)
        else:
            self._consecutive = 0
