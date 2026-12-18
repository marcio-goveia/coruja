"""Finding cameras on the local network."""

import ipaddress
import socket

from coruja import discovery

PROBE_MATCH = """<?xml version="1.0"?><SOAP-ENV:Envelope><SOAP-ENV:Body><wsdd:ProbeMatches>
<wsdd:ProbeMatch><wsdd:Scopes>onvif://www.onvif.org/type/NetworkVideoTransmitter
onvif://www.onvif.org/hardware/C200 onvif://www.onvif.org/name/Nursery%20cam</wsdd:Scopes>
<wsdd:XAddrs>http://192.168.1.47:2020/onvif/device_service</wsdd:XAddrs></wsdd:ProbeMatch>
</wsdd:ProbeMatches></SOAP-ENV:Body></SOAP-ENV:Envelope>"""


def test_parses_a_probe_match():
    camera = discovery.parse_probe_match(PROBE_MATCH, "192.168.1.99")
    assert camera == discovery.FoundCamera("192.168.1.47", "C200", "Nursery cam")
    assert camera.label == "Nursery cam C200 · 192.168.1.47"


def test_ignores_other_answers():
    assert discovery.parse_probe_match("<Hello/>", "10.0.0.1") is None


def test_falls_back_to_the_sender_address():
    xml = "<d:ProbeMatches><d:ProbeMatch><d:Scopes></d:Scopes></d:ProbeMatch></d:ProbeMatches>"
    assert discovery.parse_probe_match(xml, "10.0.0.9") == discovery.FoundCamera("10.0.0.9", "", "")


def test_scan_finds_hosts_with_the_camera_ports(monkeypatch):
    """A local listener stands in for a camera: both ports open on 127.0.0.1 only."""
    servers = []
    for _port in discovery.CAMERA_PORTS:
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen()
        servers.append(server)
    ports = {
        real: server.getsockname()[1] for real, server in zip(discovery.CAMERA_PORTS, servers, strict=True)
    }
    real_open = discovery._port_open
    monkeypatch.setattr(discovery, "_port_open", lambda host, port: real_open(host, ports[port]))
    try:
        found = discovery.scan_local_network([ipaddress.IPv4Network("127.0.0.0/30")])
    finally:
        for server in servers:
            server.close()
    assert [camera.host for camera in found] == ["127.0.0.1"]
