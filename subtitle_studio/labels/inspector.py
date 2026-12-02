"""Third-party case verification from persisted artifacts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .desk import ReceivingDesk
from .workshop import LabelWorkshop


def verify_case(root: str | Path) -> dict[str, Any]:
    root = Path(root)
    workshop = LabelWorkshop(root)
    desk = ReceivingDesk(root, workshop)

    labels = workshop.verify_all_labels()
    printing_ledger = workshop.ledger.verify()
    receiving_ledger = desk.ledger.verify()

    rounds: list[dict[str, Any]] = []
    rounds_root = root / "receiving" / "rounds"
    if rounds_root.exists():
        for round_dir in sorted(p for p in rounds_root.iterdir() if p.is_dir()):
            policy_path = round_dir / "round-policy.json"
            cabinet = desk.verify_cabinet(round_dir.name)
            rounds.append(
                {
                    "round_id": round_dir.name,
                    "policy_present": policy_path.exists(),
                    "cabinet_ok": cabinet["ok"],
                    "cabinet_slots": len(cabinet["slots"]),
                    "cabinet_checks": cabinet["checks"],
                }
            )

    trust_anchor = root / "trust-anchor.json"
    ok = (
        labels["ok"]
        and printing_ledger["ok"]
        and receiving_ledger["ok"]
        and trust_anchor.exists()
        and all(round_["policy_present"] and round_["cabinet_ok"] for round_ in rounds)
    )
    return {
        "schema": "exhibition-third-party-verification/1",
        "ok": ok,
        "root": str(root.resolve()),
        "trust_anchor_present": trust_anchor.exists(),
        "labels": labels,
        "printing_ledger": printing_ledger,
        "receiving_ledger": receiving_ledger,
        "rounds": rounds,
    }
