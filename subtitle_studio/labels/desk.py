"""Receiving desk: round policy, safe recognition decision, cabinet entry."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ..canonical import canonical_hash
from .ledger import HashChainLedger
from .recognition import recognize_scan
from .seals import read_json, write_json


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ReceivingDesk:
    """Manages one receiving round's authors, cards, sources, and screen."""

    def __init__(self, root: str | Path, workshop: Any, *, now_provider: Callable[[], str] = _now):
        self.root = Path(root)
        self.workshop = workshop
        self.receiving_dir = self.root / "receiving"
        self.rounds_dir = self.receiving_dir / "rounds"
        self.rounds_dir.mkdir(parents=True, exist_ok=True)
        self.ledger = HashChainLedger(self.receiving_dir / "receiving-ledger.json")
        self.now_provider = now_provider

    # ---------- round management ----------

    def open_round(self, policy: dict[str, Any]) -> dict[str, Any]:
        round_id = policy["round_id"]
        round_dir = self.rounds_dir / round_id
        for subdir in ("scans", "cabinet", "rejections"):
            (round_dir / subdir).mkdir(parents=True, exist_ok=True)
        policy = dict(policy)
        policy.setdefault("schema", "exhibition-receiving-round/1")
        policy.setdefault("opened_at", self.now_provider())
        policy.setdefault(
            "positioning_mark_screen",
            {"screen_id": "SCREEN-DEFAULT", "can_read_direction_stamp": True, "covers_corners": False},
        )
        write_json(round_dir / "round-policy.json", policy)
        write_json(round_dir / "cabinet" / "index.json", {"round_id": round_id, "slots": []})
        self.ledger.append(
            "round_opened",
            {
                "round_id": round_id,
                "venue_id": policy.get("venue_id"),
                "accepted_author_ids": list(policy.get("accepted_author_ids", [])),
                "accepted_card_numbers": list(policy.get("accepted_card_numbers", [])),
                "allowed_source_locations": list(policy.get("allowed_source_locations", [])),
                "screen_can_read_stamp": bool(policy.get("positioning_mark_screen", {}).get("can_read_direction_stamp")),
            },
            at=policy.get("opened_at"),
        )
        return policy

    def load_round(self, round_id: str) -> dict[str, Any]:
        return read_json(self.rounds_dir / round_id / "round-policy.json")

    def round_dir(self, round_id: str) -> Path:
        return self.rounds_dir / round_id

    def cabinet_index(self, round_id: str) -> dict[str, Any]:
        return read_json(self.round_dir(round_id) / "cabinet" / "index.json")

    def cabinet_entries(self, round_id: str) -> list[dict[str, Any]]:
        index = self.cabinet_index(round_id)
        return list(index.get("slots", []))

    # ---------- intake ----------

    def receive_sample(
        self,
        round_id: str,
        scan: dict[str, Any],
        *,
        at: str | None = None,
        persist_scan: bool = True,
    ) -> dict[str, Any]:
        policy = self.load_round(round_id)
        now = at or self.now_provider()
        round_dir = self.round_dir(round_id)

        if persist_scan:
            write_json(round_dir / "scans" / f"{scan['scan_id']}.scan.json", scan)

        recognition = recognize_scan(scan, self.workshop)
        decision: dict[str, Any] = {
            "schema": "exhibition-intake-decision/1",
            "round_id": round_id,
            "scan_id": scan.get("scan_id"),
            "decided_at": now,
            "recognition": recognition,
            "screen": policy.get("positioning_mark_screen", {}),
            "accepted": False,
        }

        if recognition["decision"] != "unique":
            decision["stage"] = "identity_resolution"
            decision["reason_code"] = recognition.get("reason_code", "IDENTITY_NOT_UNIQUE")
            decision["message"] = recognition.get("message")
            decision["author_candidates"] = recognition.get("author_candidates", [])
            decision["remediation"] = recognition.get("remediation", [])
            self._record_rejection(round_id, decision, scan)
            return decision

        selected = recognition["selected_match"]
        label = self.workshop.labels[selected["label_id"]]
        policy_checks = self._policy_checks(policy, label)
        decision["policy_checks"] = policy_checks
        failed = [check for check in policy_checks if not check["ok"]]
        if failed:
            decision["stage"] = "venue_permission"
            decision["reason_code"] = failed[0].get("reject_code", failed[0]["code"])
            decision["message"] = failed[0]["message"]
            decision["matched_author"] = label["author"]
            decision["matched_card_no"] = label["card_no"]
            self._record_rejection(round_id, decision, scan)
            return decision

        # Idempotent re-submission of the same physical label in one round.
        existing = self.ledger.find(
            "sample_received", round_id=round_id, label_id=label["label_id"]
        )
        if existing is not None:
            receipt = read_json(round_dir / existing["payload"]["receipt_path"])
            decision.update(
                {
                    "accepted": True,
                    "stage": "cabinet",
                    "reason_code": "ALREADY_IN_CABINET",
                    "message": "该标签已在本轮入柜；复用原柜位与收样凭据，不新发牌。",
                    "receipt": receipt,
                    "already_in_cabinet": True,
                }
            )
            return decision

        index = self.cabinet_index(round_id)
        slot_number = len(index["slots"]) + 1
        slot_id = f"SLOT-{slot_number:03d}"
        slot_dir = round_dir / "cabinet" / slot_id
        slot_dir.mkdir(parents=True, exist_ok=True)

        credential_src = self.workshop.labels_dir / f"{label['label_id']}.credential.json"
        image_src = self.workshop.labels_dir / f"{label['label_id']}.svg"
        credential_dst = slot_dir / "label.credential.json"
        image_dst = slot_dir / "label.svg"
        shutil.copyfile(credential_src, credential_dst)
        shutil.copyfile(image_src, image_dst)

        intake_id = f"RCV-{round_id}-{slot_number:04d}"
        receipt = {
            "schema": "exhibition-cabinet-receipt/1",
            "intake_id": intake_id,
            "round_id": round_id,
            "cabinet_slot": slot_id,
            "cabinet_dir": str(slot_dir.relative_to(self.root)),
            "label_id": label["label_id"],
            "card_no": label["card_no"],
            "source_location": label.get("source_location"),
            "author": label["author"],
            "venue_id": label["venue"]["venue_id"],
            "approval": label["approval"],
            "plate": label["plate"],
            "scan_id": scan.get("scan_id"),
            "scan_hash": canonical_hash(scan, prefix="scan_"),
            "orientation": {
                "route": recognition["route"],
                "q": recognition.get("orientation_q"),
                "angle": recognition.get("orientation_angle"),
                "stamp_readable": recognition.get("stamp_readable"),
            },
            "whole_grid_match": selected,
            "policy_checks": policy_checks,
            "screen": policy.get("positioning_mark_screen", {}),
            "cabinet_files": ["label.credential.json", "label.svg", "intake-receipt.json"],
            "received_at": now,
            "identity_basis": "verified_issued_label_and_full_grid",
            "newly_issued_card": False,
        }
        receipt_path = slot_dir / "intake-receipt.json"
        write_json(receipt_path, receipt)

        slot_record = {
            "slot_id": slot_id,
            "intake_id": intake_id,
            "label_id": label["label_id"],
            "card_no": label["card_no"],
            "author_id": label["author"]["author_id"],
            "author_name": label["author"]["name"],
            "scan_id": scan.get("scan_id"),
            "receipt_path": str(receipt_path.relative_to(self.root)),
            "received_at": now,
            "route": recognition["route"],
        }
        index["slots"].append(slot_record)
        write_json(round_dir / "cabinet" / "index.json", index)

        ledger_entry = self.ledger.append(
            "sample_received",
            {
                "intake_id": intake_id,
                "round_id": round_id,
                "slot_id": slot_id,
                "label_id": label["label_id"],
                "card_no": label["card_no"],
                "author_id": label["author"]["author_id"],
                "scan_id": scan.get("scan_id"),
                "route": recognition["route"],
                "orientation_q": recognition.get("orientation_q"),
                "receipt_path": str(receipt_path.relative_to(self.root)),
                "slot_dir": str(slot_dir.relative_to(self.root)),
            },
            at=now,
        )
        receipt["ledger_entry_hash"] = ledger_entry["entry_hash"]
        write_json(receipt_path, receipt)

        decision.update(
            {
                "accepted": True,
                "stage": "cabinet",
                "reason_code": "RECEIVED_AND_PLACED_IN_CABINET",
                "message": "唯一有效归属且本场许可齐备；标签连同凭据已入收样柜。",
                "receipt": receipt,
                "cabinet_slot": slot_id,
                "cabinet_dir": str(slot_dir.relative_to(self.root)),
                "ledger_entry_hash": ledger_entry["entry_hash"],
                "already_in_cabinet": False,
            }
        )
        return decision

    def _policy_checks(self, policy: dict[str, Any], label: dict[str, Any]) -> list[dict[str, Any]]:
        checks = [
            {
                "code": "VENUE_MATCH",
                "ok": policy.get("venue_id") == label["venue"]["venue_id"],
                "reject_code": "VENUE_NOT_PERMITTED",
                "message": (
                    f"round venue {policy.get('venue_id')!r} matches label venue {label['venue']['venue_id']!r}"
                    if policy.get("venue_id") == label["venue"]["venue_id"]
                    else f"round venue {policy.get('venue_id')!r} does not match label venue {label['venue']['venue_id']!r}"
                ),
            },
            {
                "code": "AUTHOR_ACCEPTED_IN_ROUND",
                "ok": label["author"]["author_id"] in set(policy.get("accepted_author_ids", [])),
                "reject_code": "AUTHOR_NOT_ACCEPTED_FOR_VENUE",
                "message": (
                    f"author {label['author']['author_id']!r} is on this round's accepted-author list"
                    if label["author"]["author_id"] in set(policy.get("accepted_author_ids", []))
                    else f"author {label['author']['author_id']!r} is not on this round's accepted-author list"
                ),
            },
            {
                "code": "CARD_NUMBER_MANIFEST",
                "ok": label["card_no"] in set(policy.get("accepted_card_numbers", [])),
                "reject_code": "CARD_NUMBER_NOT_ON_ROUND_MANIFEST",
                "message": (
                    f"card {label['card_no']!r} is on this round's card-number manifest"
                    if label["card_no"] in set(policy.get("accepted_card_numbers", []))
                    else f"card {label['card_no']!r} is not on this round's card-number manifest"
                ),
            },
            {
                "code": "SOURCE_LOCATION_ALLOWED",
                "ok": label.get("source_location") in set(policy.get("allowed_source_locations", [])),
                "reject_code": "SOURCE_LOCATION_NOT_ALLOWED",
                "message": (
                    f"source {label.get('source_location')!r} is in the round's allowed locations"
                    if label.get("source_location") in set(policy.get("allowed_source_locations", []))
                    else f"source {label.get('source_location')!r} is not in the round's allowed locations"
                ),
            },
        ]
        return checks

    def _record_rejection(self, round_id: str, decision: dict[str, Any], scan: dict[str, Any]) -> None:
        round_dir = self.round_dir(round_id)
        rejection_path = round_dir / "rejections" / f"{scan['scan_id']}.rejection.json"
        write_json(rejection_path, decision)
        self.ledger.append(
            "sample_rejected",
            {
                "round_id": round_id,
                "scan_id": scan.get("scan_id"),
                "reason_code": decision.get("reason_code"),
                "stage": decision.get("stage"),
                "matched_author": decision.get("matched_author"),
                "author_candidates": decision.get("author_candidates"),
                "rejection_path": str(rejection_path.relative_to(self.root)),
            },
            at=decision.get("decided_at"),
        )

    def verify_cabinet(self, round_id: str) -> dict[str, Any]:
        index = self.cabinet_index(round_id)
        checks: list[dict[str, Any]] = []
        for slot in index.get("slots", []):
            slot_dir = self.root / slot["slot_dir"] if "slot_dir" in slot else self.round_dir(round_id) / "cabinet" / slot["slot_id"]
            for filename in ("intake-receipt.json", "label.credential.json", "label.svg"):
                path = slot_dir / filename
                checks.append({"slot": slot["slot_id"], "file": filename, "ok": path.exists(), "path": str(path)})
        ledger_ok = self.ledger.verify()["ok"]
        return {"ok": all(c["ok"] for c in checks) and ledger_ok, "slots": index.get("slots", []), "checks": checks}
