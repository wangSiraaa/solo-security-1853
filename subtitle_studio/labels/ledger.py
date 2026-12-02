"""Small append-only hash-chain ledger used by printing and receiving."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .seals import record_hash, read_json, write_json


class HashChainLedger:
    def __init__(self, path: str | Path, *, genesis: str = "genesis"):
        self.path = Path(path)
        self.genesis = genesis
        if self.path.exists():
            data = read_json(self.path)
            self.entries: list[dict[str, Any]] = list(data.get("entries", []))
            self.chain_head: str = data.get("chain_head", genesis)
        else:
            self.entries = []
            self.chain_head = genesis

    def append(self, kind: str, payload: dict[str, Any], *, at: str | None = None) -> dict[str, Any]:
        seq = len(self.entries) + 1
        unsigned: dict[str, Any] = {
            "seq": seq,
            "at": at,
            "kind": kind,
            "payload": payload,
            "previous_entry_hash": self.chain_head,
        }
        entry_hash = record_hash(unsigned)
        entry = {**unsigned, "entry_hash": entry_hash}
        self.entries.append(entry)
        self.chain_head = entry_hash
        self.save()
        return entry

    def save(self) -> None:
        write_json(
            self.path,
            {"schema": "exhibition-label-hash-ledger/1", "chain_head": self.chain_head, "entries": self.entries},
        )

    def verify(self) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        previous = self.genesis
        for entry in self.entries:
            stored_hash = entry.get("entry_hash")
            unsigned = {key: value for key, value in entry.items() if key != "entry_hash"}
            recomputed = record_hash(unsigned)
            checks.append(
                {
                    "seq": entry.get("seq"),
                    "kind": entry.get("kind"),
                    "hash_ok": recomputed == stored_hash,
                    "previous_ok": entry.get("previous_entry_hash") == previous,
                }
            )
            previous = stored_hash
        head_ok = (not self.entries and self.chain_head == self.genesis) or (
            bool(self.entries) and self.chain_head == self.entries[-1].get("entry_hash")
        )
        return {"ok": head_ok and all(c["hash_ok"] and c["previous_ok"] for c in checks), "checks": checks}

    def find(self, kind: str, **payload_match: Any) -> dict[str, Any] | None:
        for entry in reversed(self.entries):
            if entry.get("kind") != kind:
                continue
            payload = entry.get("payload", {})
            if all(payload.get(key) == value for key, value in payload_match.items()):
                return entry
        return None
