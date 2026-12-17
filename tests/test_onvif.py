import base64
import hashlib

from tapo_c200.onvif import parse_notifications, security_header, xml_escape

PULL_RESPONSE = """<?xml version="1.0"?>
<env:Envelope xmlns:env="http://www.w3.org/2003/05/soap-envelope"><env:Body>
<tev:PullMessagesResponse>
 <wsnt:NotificationMessage>
  <wsnt:Topic Dialect="http://www.onvif.org/ver10/tev/topicExpression/ConcreteSet"
   >tns1:RuleEngine/CellMotionDetector/Motion</wsnt:Topic>
  <wsnt:Message><tt:Message UtcTime="2026-12-17T10:00:00Z">
   <tt:Source><tt:SimpleItem Name="VideoSourceConfigurationToken" Value="vsconf"/></tt:Source>
   <tt:Data><tt:SimpleItem Name="IsMotion" Value="true"/></tt:Data>
  </tt:Message></wsnt:Message>
 </wsnt:NotificationMessage>
 <wsnt:NotificationMessage>
  <wsnt:Topic>tns1:RuleEngine/TamperDetector/Tamper</wsnt:Topic>
  <wsnt:Message><tt:Message><tt:Data><tt:SimpleItem Name="IsTamper" Value="false"/></tt:Data>
  </tt:Message></wsnt:Message>
 </wsnt:NotificationMessage>
</tev:PullMessagesResponse></env:Body></env:Envelope>"""


def test_parse_notifications():
    events = parse_notifications(PULL_RESPONSE)
    assert events[0]["topic"].endswith("CellMotionDetector/Motion")
    assert events[0]["IsMotion"] == "true"
    assert events[1] == {"topic": "tns1:RuleEngine/TamperDetector/Tamper", "IsTamper": "false"}
    assert parse_notifications("<empty/>") == []


def test_security_header_sends_a_digest_not_the_password():
    nonce, created = b"0123456789abcdef", "2026-12-17T10:00:00Z"
    header = security_header("adm<in>", "s3cret", nonce, created)
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + b"s3cret").digest()).decode()
    assert digest in header
    assert "s3cret" not in header
    assert "<wsse:Username>adm&lt;in&gt;</wsse:Username>" in header


def test_xml_escape():
    assert xml_escape('a&b<"c">') == "a&amp;b&lt;&quot;c&quot;&gt;"
