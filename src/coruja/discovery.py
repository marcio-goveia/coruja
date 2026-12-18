"""Finding cameras on the local network.

Two ways, at the same time:
- WS-Discovery (the ONVIF way): a multicast "Probe" to 239.255.255.250:3702; cameras
  answer with their address and model.
- Some firmware never answers that, so the local /24 network is also checked for
  devices with both the RTSP (554) and ONVIF (2020) ports open, like the C200.
Nothing leaves the local network.
"""

import ipaddress
import logging
import re
import socket
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

log = logging.getLogger(__name__)

MULTICAST = ("239.255.255.250", 3702)
DEFAULT_TIMEOUT_S = 3.0
CAMERA_PORTS = (554, 2020)  # RTSP and Tapo's ONVIF port
CONNECT_TIMEOUT_S = 0.6
SCAN_WORKERS = 64

_PROBE = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
    'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
    'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
    'xmlns:dn="http://www.onvif.org/ver10/network/wsdl">'
    "<e:Header><w:MessageID>uuid:{id}</w:MessageID>"
    "<w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>"
    "<w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>"
    "<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body>"
    "</e:Envelope>"
)


@dataclass(frozen=True)
class FoundCamera:
    host: str
    model: str  # e.g. "C200", or "" when the camera does not say
    name: str  # the name the camera reports, or ""

    @property
    def label(self) -> str:
        what = " ".join(part for part in (self.name, self.model) if part) or "RTSP/ONVIF"
        return f"{what} · {self.host}"


def _element_text(xml: str, local_name: str) -> str:
    match = re.search(rf"<(?:\w+:)?{local_name}\b[^>]*>(.*?)</(?:\w+:)?{local_name}>", xml, re.DOTALL)
    return match.group(1).strip() if match else ""


def parse_probe_match(xml: str, sender: str) -> FoundCamera | None:
    """The camera described by one ProbeMatches answer (None if it is not one)."""
    if "ProbeMatch" not in xml:
        return None
    addresses = _element_text(xml, "XAddrs").split()
    host = sender
    for address in addresses:
        parsed = urlparse(address)
        if parsed.hostname:
            host = parsed.hostname
            break
    scopes = _element_text(xml, "Scopes").split()
    found: dict[str, str] = {}
    for scope in scopes:
        for key in ("hardware", "name"):
            prefix = f"onvif://www.onvif.org/{key}/"
            if scope.startswith(prefix) and key not in found:
                found[key] = unquote(scope[len(prefix) :])
    model = found.get("hardware", "")
    name = found.get("name", "")
    if name == model:
        name = ""
    return FoundCamera(host, model, name)


def _sort_key(camera: FoundCamera) -> tuple[int, ...]:
    return tuple(int(part) if part.isdigit() else 0 for part in camera.host.split("."))


def discover(timeout: float = DEFAULT_TIMEOUT_S) -> list[FoundCamera]:
    """Cameras found by either method, sorted by address. Blocks a few seconds: run it off the UI."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        probed = pool.submit(probe, timeout)
        scanned = pool.submit(scan_local_network)
        cameras = {camera.host: camera for camera in scanned.result()}
        cameras.update({camera.host: camera for camera in probed.result()})  # these know the model
    log.info("Network discovery found %d camera(s)", len(cameras))
    return sorted(cameras.values(), key=_sort_key)


def local_networks() -> list[ipaddress.IPv4Network]:
    """The private /24 network of the interface used to reach the LAN (none if not private)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))  # no packet is sent: this only picks a route
            address = ipaddress.IPv4Address(sock.getsockname()[0])
    except OSError:
        return []
    if not address.is_private or address.is_loopback:
        return []
    return [ipaddress.IPv4Network(f"{address}/24", strict=False)]


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=CONNECT_TIMEOUT_S):
            return True
    except OSError:
        return False


def _looks_like_camera(host: str) -> bool:
    return all(_port_open(host, port) for port in CAMERA_PORTS)


def scan_local_network(networks: list[ipaddress.IPv4Network] | None = None) -> list[FoundCamera]:
    hosts = [str(h) for network in (networks or local_networks()) for h in network.hosts()]
    if not hosts:
        return []
    with ThreadPoolExecutor(max_workers=SCAN_WORKERS) as pool:
        matches = [h for h, ok in zip(hosts, pool.map(_looks_like_camera, hosts), strict=True) if ok]
    return [FoundCamera(host, "", "") for host in matches]


def probe(timeout: float = DEFAULT_TIMEOUT_S) -> list[FoundCamera]:
    """Cameras that answer a WS-Discovery probe within `timeout` seconds."""
    message = _PROBE.format(id=uuid.uuid4()).encode()
    cameras: dict[str, FoundCamera] = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.bind(("", 0))
        try:
            sock.sendto(message, MULTICAST)
        except OSError as exc:
            log.warning("Network discovery failed: %s", exc)
            return []
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                data, (sender, _port) = sock.recvfrom(65535)
            except TimeoutError:
                break
            except OSError as exc:
                log.debug("Discovery receive error: %s", exc)
                break
            camera = parse_probe_match(data.decode("utf-8", "replace"), sender)
            if camera and camera.host not in cameras:
                cameras[camera.host] = camera
    return list(cameras.values())
