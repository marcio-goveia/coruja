# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography>=42"]
# ///
"""Sign or verify a release file (SHA256SUMS) with the project's update key (Ed25519).

    uv run packaging/sign.py sign FILE      # key from $UPDATE_SIGNING_KEY (PEM); writes FILE.sig
    uv run packaging/sign.py verify FILE    # checks FILE.sig with packaging/update-signing-key.pub

The signature is the 64 raw bytes, so OpenSSL can check it too:
    openssl pkeyutl -verify -pubin -inkey update-signing-key.pub -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig
"""

import os
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key, load_pem_public_key

PUBLIC_KEY = Path(__file__).with_name("update-signing-key.pub")


def sign(path: Path) -> None:
    pem = os.environ.get("UPDATE_SIGNING_KEY", "").encode()
    if not pem.strip():
        sys.exit("UPDATE_SIGNING_KEY is not set")
    key = load_pem_private_key(pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        sys.exit("UPDATE_SIGNING_KEY is not an Ed25519 key")
    path.with_name(path.name + ".sig").write_bytes(key.sign(path.read_bytes()))
    print(f"signed {path.name}")


def verify(path: Path) -> None:
    key = load_pem_public_key(PUBLIC_KEY.read_bytes())
    assert isinstance(key, Ed25519PublicKey)
    try:
        key.verify(path.with_name(path.name + ".sig").read_bytes(), path.read_bytes())
    except InvalidSignature:
        sys.exit(f"BAD signature for {path.name}")
    print(f"good signature for {path.name}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("sign", "verify"):
        sys.exit(__doc__)
    {"sign": sign, "verify": verify}[sys.argv[1]](Path(sys.argv[2]))
