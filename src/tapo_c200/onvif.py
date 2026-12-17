"""Motion events from the camera's own detector (ONVIF pull-point subscription)."""

import base64
import datetime
import hashlib
import logging
import os
import re
import threading
import time

import requests
from PySide6.QtCore import QObject, Signal

from .i18n import tr

log = logging.getLogger(__name__)

ONVIF_PORT = 2020
SUBSCRIPTION_SECONDS = 600
RENEW_AFTER_SECONDS = 480
PULL_TIMEOUT_SECONDS = 10

_NS_EVENTS = "http://www.onvif.org/ver10/events/wsdl"
_NS_WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
_NS_WSU = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
_PASSWORD_DIGEST = (
    "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest"
)
_BASE64_BINARY = (
    "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary"
)
_SOAP_HEADERS = {"Content-Type": "application/soap+xml; charset=utf-8"}


class OnvifError(Exception):
    pass


def security_header(user: str, password: str, nonce: bytes | None = None, created: str | None = None) -> str:
    """WS-Security UsernameToken with a password digest (the password is never sent)."""
    nonce = nonce if nonce is not None else os.urandom(16)
    created = created or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + password.encode()).digest()).decode()
    return (
        f'<wsse:Security xmlns:wsse="{_NS_WSSE}" xmlns:wsu="{_NS_WSU}"><wsse:UsernameToken>'
        f"<wsse:Username>{xml_escape(user)}</wsse:Username>"
        f'<wsse:Password Type="{_PASSWORD_DIGEST}">{digest}</wsse:Password>'
        f'<wsse:Nonce EncodingType="{_BASE64_BINARY}">{base64.b64encode(nonce).decode()}</wsse:Nonce>'
        f"<wsu:Created>{created}</wsu:Created></wsse:UsernameToken></wsse:Security>"
    )


def parse_notifications(text: str) -> list[dict[str, str]]:
    """Events of a PullMessages response: {"topic": ..., <SimpleItem name>: <value>, ...}."""
    events = []
    for message in re.findall(r"NotificationMessage>(.*?)</[^>]*NotificationMessage>", text, re.S):
        topic = re.search(r"Topic[^>]*>([^<]+)<", message)
        data = dict(re.findall(r'SimpleItem Name="([^"]+)" Value="([^"]*)"', message))
        events.append({"topic": topic.group(1) if topic else "", **data})
    return events


def xml_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


class MotionWatcher(QObject):
    """Subscribes to the camera's ONVIF events and emits `motion` on IsMotion=true."""

    motion = Signal()
    status = Signal(str)

    def __init__(self, host: str, user: str, password: str, parent: QObject | None = None):
        super().__init__(parent)
        self.host, self.user, self.password = host, user, password
        self._running = False
        self._thread: threading.Thread | None = None
        self._session = requests.Session()

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="onvif-events", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        # The pull loop exits after its current long-poll; don't block the UI on it.
        self._running = False

    # ---------- SOAP
    def _call(self, url: str, body: str, action: str | None = None, timeout: float = 15) -> str:
        addressing = f"<a:To>{url}</a:To><a:Action>{action}</a:Action>" if action else ""
        envelope = (
            '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
            'xmlns:a="http://www.w3.org/2005/08/addressing">'
            f"<s:Header>{security_header(self.user, self.password)}{addressing}</s:Header>"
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

    def _unsubscribe(self, address: str) -> None:
        try:
            self._call(
                address,
                '<Unsubscribe xmlns="http://docs.oasis-open.org/wsn/b-2"/>',
                "http://docs.oasis-open.org/wsn/bw-2/SubscriptionManager/UnsubscribeRequest",
                timeout=5,
            )
        except (requests.RequestException, OnvifError) as exc:
            log.debug("Unsubscribe failed (the subscription expires by itself): %s", exc)

    def _pull(self, address: str) -> list[dict[str, str]]:
        text = self._call(
            address,
            f'<PullMessages xmlns="{_NS_EVENTS}"><Timeout>PT{PULL_TIMEOUT_SECONDS}S</Timeout>'
            "<MessageLimit>20</MessageLimit></PullMessages>",
            f"{_NS_EVENTS}/PullPointSubscription/PullMessagesRequest",
            timeout=PULL_TIMEOUT_SECONDS + 10,
        )
        return parse_notifications(text)

    # ---------- loop
    def _run(self) -> None:
        backoff = 2
        while self._running:
            address = None
            try:
                address = self._subscribe()
                log.info("Subscribed to ONVIF events")
                self.status.emit(tr("Watching for motion"))
                backoff = 2
                subscribed_at = time.monotonic()
                while self._running and time.monotonic() - subscribed_at < RENEW_AFTER_SECONDS:
                    for event in self._pull(address):
                        if event.get("IsMotion") == "true":
                            self.motion.emit()
            except (requests.RequestException, OnvifError) as exc:
                log.warning("ONVIF events unavailable: %s", exc)
                self.status.emit(tr("Motion events unavailable ({error}); retrying", error=exc))
                end = time.monotonic() + backoff
                while self._running and time.monotonic() < end:
                    time.sleep(0.5)
                backoff = min(backoff * 2, 60)
            finally:
                if address:
                    self._unsubscribe(address)
