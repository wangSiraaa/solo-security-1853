"""Deterministic seals and hash chains for the local label case.

This is a offline, declarative workflow rather than a PKI deployment.  The HMAC
anchor is written beside a case as ``trust-anchor.json`` so a third-party
inspector can recompute every seal and ledger link without running the demo.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

from ..canonical import canonical_bytes, canonical_hash

DEFAULT_KEY_ID = "exhibition-label-demo-hmac-v1"
DEFAULT_SECRET = b"exhibition-label-case-offline-trust-anchor-2026-12-01"


def hmac_value(payload: Any, secret: bytes = DEFAULT_SECRET) -> str:
    return hmac.new(secret, canonical_bytes(payload), hashlib.sha256).hexdigest()


def make_seal(payload: Any, *, key_id: str = DEFAULT_KEY_ID, secret: bytes = DEFAULT_SECRET) -> dict[str, str]:
    return {
        "alg": "HMAC-SHA256",
        "key_id": key_id,
        "value": hmac_value(payload, secret),
    }


def verify_seal(
    payload: Any,
    seal: dict[str, str] | None,
    *,
    secret: bytes = DEFAULT_SECRET,
    key_id: str | None = None,
) -> bool:
    if not isinstance(seal, dict):
        return False
    if seal.get("alg") != "HMAC-SHA256":
        return False
    if key_id is not None and seal.get("key_id") != key_id:
        return False
    expected = hmac_value(payload, secret)
    actual = str(seal.get("value", ""))
    return hmac.compare_digest(expected, actual)


def seal_document(document: dict[str, Any], *, secret: bytes = DEFAULT_SECRET) -> dict[str, Any]:
    """Return a copy with a seal over every field except ``seal``."""

    unsigned = {key: value for key, value in document.items() if key != "seal"}
    sealed = dict(document)
    sealed["seal"] = make_seal(unsigned, secret=secret)
    return sealed


def verify_sealed_document(document: dict[str, Any], *, secret: bytes = DEFAULT_SECRET) -> bool:
    seal = document.get("seal")
    unsigned = {key: value for key, value in document.items() if key != "seal"}
    return verify_seal(unsigned, seal, secret=secret)


def record_hash(record: dict[str, Any]) -> str:
    return canonical_hash(record, prefix="rec_")


def chain_link(previous_hash: str, entry: dict[str, Any]) -> str:
    return canonical_hash({"previous_entry_hash": previous_hash, "entry": entry}, prefix="chain_")


def write_json(path: str | Path, value: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_trust_anchor(root: str | Path, *, secret: bytes = DEFAULT_SECRET) -> Path:
    path = Path(root) / "trust-anchor.json"
    return write_json(
        path,
        {
            "schema": "exhibition-label-trust-anchor/1",
            "key_id": DEFAULT_KEY_ID,
            "algorithm": "HMAC-SHA256",
            "note": "Offline deterministic demo anchor; distribute this file out-of-band for third-party inspection.",
            "secret_hex": secret.hex(),
        },
    )


def trust_secret_from_anchor(root: str | Path) -> bytes:
    anchor_path = Path(root) / "trust-anchor.json"
    if not anchor_path.exists():
        return DEFAULT_SECRET
    anchor = read_json(anchor_path)
    return bytes.fromhex(anchor["secret_hex"])
