"""Printing workshop: import mold packs, lock true plates, issue label credentials."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ..canonical import canonical_hash
from ..studio import FontStudio
from .artwork import extract_svg_ink, render_label_svg, svg_sha256, write_svg
from .errors import ApprovalError, IssuanceError
from .geometry import Grid
from .ledger import HashChainLedger
from .seals import (
    DEFAULT_SECRET,
    make_seal,
    read_json,
    trust_secret_from_anchor,
    verify_sealed_document,
    write_json,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LabelWorkshop:
    """Owns the old grid-mold studio store and the workshop issuance ledger."""

    def __init__(
        self,
        root: str | Path,
        *,
        studio: FontStudio | None = None,
        secret: bytes | None = None,
        now_provider: Callable[[], str] = _now,
    ):
        self.root = Path(root)
        self.secret = secret or trust_secret_from_anchor(self.root) or DEFAULT_SECRET
        self.now_provider = now_provider
        self.font_store = self.root / "font-studio-store"
        self.print_dir = self.root / "printing"
        self.plates_dir = self.print_dir / "plates"
        self.labels_dir = self.print_dir / "labels"
        self.approvals_dir = self.print_dir / "approvals"
        self.inputs_dir = self.root / "inputs" / "packages"
        for directory in (
            self.font_store,
            self.plates_dir,
            self.labels_dir,
            self.approvals_dir,
            self.inputs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

        self.studio = studio or FontStudio(store_dir=self.font_store)
        self.ledger = HashChainLedger(self.print_dir / "printing-ledger.json")
        self.plates: dict[str, dict[str, Any]] = {}
        self.labels: dict[str, dict[str, Any]] = {}
        self.approval_sheets: dict[str, dict[str, Any]] = {}
        self.current_plate_by_author: dict[str, str] = {}
        self._load_records()

    # ---------- persistence / reload ----------

    def _load_records(self) -> None:
        for path in sorted(self.plates_dir.glob("*.json")):
            plate = read_json(path)
            self.plates[plate["plate_id"]] = plate
        for path in sorted(self.labels_dir.glob("*.json")):
            label = read_json(path)
            self.labels[label["label_id"]] = label
        for path in sorted(self.approvals_dir.glob("*.json")):
            sheet = read_json(path)
            self.approval_sheets[sheet["sheet_id"]] = sheet
        index_path = self.print_dir / "current-plates.json"
        if index_path.exists():
            self.current_plate_by_author = read_json(index_path).get("current_plate_by_author", {})

    def reload(self) -> "LabelWorkshop":
        self._load_records()
        return self

    def save_current_plates(self) -> None:
        write_json(
            self.print_dir / "current-plates.json",
            {"schema": "exhibition-current-plates/1", "current_plate_by_author": self.current_plate_by_author},
        )

    def register_approval_sheet(self, sheet: dict[str, Any], *, verify: bool = True) -> dict[str, Any]:
        if verify and not verify_sealed_document(sheet, secret=self.secret):
            raise ApprovalError(f"approval sheet seal invalid: {sheet.get('sheet_id')!r}")
        sheet_id = sheet["sheet_id"]
        # Keep the sealed document unchanged: its seal covers every field except
        # "seal".  The content hash is derived on demand for credential links.
        self.approval_sheets[sheet_id] = sheet
        write_json(self.approvals_dir / f"{sheet_id}.json", sheet)
        for entry in sheet.get("authors", []):
            package = entry.get("mold_package")
            if isinstance(package, dict):
                write_json(self.inputs_dir / f"{package['id']}.json", package)
        return sheet

    # ---------- mold import and true plate lock ----------

    def lock_plate(
        self,
        sheet: dict[str, Any],
        entry: dict[str, Any],
        *,
        package: dict[str, Any] | None = None,
        at: str | None = None,
        mark_current: bool = True,
    ) -> dict[str, Any]:
        """Import the declarative mold and lock the exact plate profile."""

        sheet = self.approval_sheets.get(sheet.get("sheet_id"), sheet)
        if not verify_sealed_document(sheet, secret=self.secret):
            raise ApprovalError(f"approval sheet seal invalid: {sheet.get('sheet_id')!r}")

        package = package or entry.get("mold_package")
        if not isinstance(package, dict):
            raise ApprovalError("approval entry has no embedded mold package")

        receipt = self.studio.import_dict(package)
        profile = entry.get("lock_profile", {})
        glyph = entry.get("glyph")
        if not isinstance(glyph, str) or not glyph:
            raise ApprovalError(f"approval entry {entry.get('approval_id')!r} missing glyph")
        lock = self.studio.lock_layout(
            glyph,
            package_id=package["id"],
            lock_id=entry.get("lock_id") or f"plate-{entry['plate_id'].lower()}",
            font_size=int(profile.get("font_size", 5)),
            line_width=int(profile.get("line_width", 8)),
            mode=profile.get("mode", "live"),
            canvas_width=int(profile.get("canvas_width", 8)),
            canvas_height=int(profile.get("canvas_height", 8)),
            work_budget=int(profile.get("work_budget", 512)),
            cell_budget=int(profile.get("cell_budget", 512)),
        )

        glyph_result = lock["glyph_results"][0]
        if lock.get("promise") != "whole_line_committed_for_locked_profile":
            raise IssuanceError(f"plate {entry['plate_id']} was not wholly committed: {lock.get('promise')}")
        if glyph_result.get("outcome") != "committed" or not glyph_result.get("promised_whole"):
            raise IssuanceError(
                f"plate {entry['plate_id']} glyph outcome {glyph_result.get('outcome')!r}; refusing to issue"
            )

        grid = Grid.from_matrix(lock["canvas"]["matrix"])
        lock_hash = canonical_hash(lock, prefix="lock_")
        plate_core = {
            "plate_id": entry["plate_id"],
            "author_id": entry["author_id"],
            "author_name": entry["author_name"],
            "approval_sheet_id": sheet["sheet_id"],
            "approval_id": entry["approval_id"],
            "plate_version": entry.get("plate_version", "v1"),
            "mold_package_id": package["id"],
            "mold_package_name": package.get("name", package["id"]),
            "package_content_hash": receipt["content_hash"],
            "admission_id": receipt["admission_id"],
            "mold_import_receipt": {
                "package_id": receipt["package_id"],
                "content_hash": receipt["content_hash"],
                "admission_id": receipt["admission_id"],
                "glyph_count": receipt["glyph_count"],
                "primitive_count": receipt["primitive_count"],
            },
            "lock_id": lock["lock_id"],
            "lock_hash": lock_hash,
            "lock_promise": lock["promise"],
            "profile": lock["profile"],
            "grid": grid.to_dict(),
            "grid_fingerprint": grid.fingerprint(),
            "allowed_rotations": list(entry.get("allowed_rotations", [0, 90, 180, 270])),
            "created_at": at or self.now_provider(),
        }
        plate_core["plate_hash"] = canonical_hash(
            {key: value for key, value in plate_core.items() if key != "plate_hash"},
            prefix="plate_",
        )
        plate = plate_core
        self.plates[plate["plate_id"]] = plate
        write_json(self.plates_dir / f"{plate['plate_id']}.json", plate)
        self.ledger.append(
            "plate_locked",
            {
                "plate_id": plate["plate_id"],
                "author_id": plate["author_id"],
                "lock_id": plate["lock_id"],
                "lock_hash": plate["lock_hash"],
                "plate_hash": plate["plate_hash"],
                "mold_package_id": plate["mold_package_id"],
                "package_content_hash": plate["package_content_hash"],
                "admission_id": plate["admission_id"],
                "grid_fingerprint": plate["grid_fingerprint"],
            },
            at=plate["created_at"],
        )
        if mark_current:
            self.current_plate_by_author[entry["author_id"]] = plate["plate_id"]
            self.save_current_plates()
        return plate

    def get_plate(self, plate_id: str) -> dict[str, Any]:
        if plate_id not in self.plates:
            path = self.plates_dir / f"{plate_id}.json"
            if path.exists():
                plate = read_json(path)
                self.plates[plate_id] = plate
            else:
                raise KeyError(f"unknown plate {plate_id!r}")
        return self.plates[plate_id]

    def mark_current(self, author_id: str, plate_id: str) -> None:
        self.get_plate(plate_id)
        self.current_plate_by_author[author_id] = plate_id
        self.save_current_plates()

    # ---------- label issuance ----------

    def issue_label(
        self,
        sheet: dict[str, Any],
        entry: dict[str, Any],
        plate: dict[str, Any] | None = None,
        *,
        label_id: str | None = None,
        issued_at: str | None = None,
        body_origin: tuple[int, int] = (2, 2),
        label_size: int = 12,
    ) -> dict[str, Any]:
        sheet = self.approval_sheets.get(sheet.get("sheet_id"), sheet)
        if not verify_sealed_document(sheet, secret=self.secret):
            raise ApprovalError(f"approval sheet seal invalid: {sheet.get('sheet_id')!r}")
        plate = plate or self.get_plate(entry["plate_id"])
        if plate["plate_id"] != entry["plate_id"]:
            raise IssuanceError("approval entry and locked plate id disagree")
        if plate["author_id"] != entry["author_id"]:
            raise IssuanceError("plate author does not match signature approval")

        label_id = label_id or f"LABEL-{entry['author_id'].upper()}-{len(self.labels) + 1:04d}"
        if label_id in self.labels:
            raise IssuanceError(f"label id already issued: {label_id}")

        body_grid = Grid.from_dict(plate["grid"])
        stamp_spec = entry["stamp"]
        stamp_grid = Grid.from_rows(stamp_spec["pattern_rows"])
        if stamp_grid.width != int(stamp_spec.get("pattern_width", stamp_grid.width)) or stamp_grid.height != int(
            stamp_spec.get("pattern_height", stamp_grid.height)
        ):
            raise ApprovalError("stamp pattern dimensions disagree with approval")

        stamp_id = f"STAMP-{label_id}"
        stamp_unsigned = {
            "stamp_instance_id": stamp_id,
            "template_id": stamp_spec["stamp_id"],
            "label_id": label_id,
            "pattern": stamp_grid.to_dict(),
            "origin": list(stamp_spec.get("origin", [0, 0])),
            "corner": stamp_spec.get("corner", "top_left"),
            "direction": stamp_spec.get("direction", "asymmetric-L"),
        }
        stamp_record = dict(stamp_unsigned)
        stamp_record["seal"] = make_seal(stamp_unsigned, secret=self.secret)

        ox, oy = body_origin
        ink_dots: list[dict[str, Any]] = []
        for x, y in sorted(body_grid.dots):
            ink_dots.append({"x": x + ox, "y": y + oy, "layer": "author_body", "source": "locked_plate"})
        for x, y in sorted(stamp_grid.dots):
            ink_dots.append({"x": x + int(stamp_unsigned["origin"][0]), "y": y + int(stamp_unsigned["origin"][1]), "layer": "direction_stamp", "source": "approved_stamp"})
        ink_dots.sort(key=lambda d: (d["y"], d["x"], d["layer"]))

        issued_at_value = issued_at or self.now_provider()
        # The ledger link is part of the credential's audit trail.
        issue_entry = self.ledger.append(
            "label_issued",
            {
                "label_id": label_id,
                "card_no": entry["card_no"],
                "author_id": entry["author_id"],
                "author_name": entry["author_name"],
                "plate_id": plate["plate_id"],
                "lock_id": plate["lock_id"],
                "approval_sheet_id": sheet["sheet_id"],
                "approval_id": entry["approval_id"],
                "label_grid_fingerprint": body_grid.fingerprint(),
                "ink_dot_count": len(ink_dots),
            },
            at=issued_at_value,
        )

        label: dict[str, Any] = {
            "schema": "exhibition-label-credential/1",
            "label_id": label_id,
            "label_serial": len(self.labels) + 1,
            "card_no": entry["card_no"],
            "source_location": entry["source_location"],
            "author": {"author_id": entry["author_id"], "name": entry["author_name"]},
            "venue": {"venue_id": sheet["venue_id"], "name": sheet.get("venue_name", sheet["venue_id"])},
            "approval": {
                "sheet_id": sheet["sheet_id"],
                "sheet_hash": sheet.get("sheet_hash") or canonical_hash(
                    {k: v for k, v in sheet.items() if k != "seal"}, prefix="sheet_"
                ),
                "approval_id": entry["approval_id"],
                "author_signature": entry.get("author_signature", {}),
            },
            "plate": {
                "plate_id": plate["plate_id"],
                "plate_version": plate["plate_version"],
                "mold_package_id": plate["mold_package_id"],
                "package_content_hash": plate["package_content_hash"],
                "admission_id": plate["admission_id"],
                "lock_id": plate["lock_id"],
                "lock_hash": plate["lock_hash"],
                "plate_hash": plate["plate_hash"],
                "grid_fingerprint": plate["grid_fingerprint"],
            },
            "allowed_rotations": list(entry["allowed_rotations"]),
            "body_grid": body_grid.to_dict(),
            "body_origin": [ox, oy],
            "label_grid": {"width": label_size, "height": label_size},
            "stamp": stamp_record,
            "ink_dots": ink_dots,
            "issued_at": issued_at_value,
            "issuer": "印务工场",
            "audit_trail": [
                {
                    "event": "mold_imported",
                    "mold_package_id": plate["mold_package_id"],
                    "content_hash": plate["package_content_hash"],
                    "admission_id": plate["admission_id"],
                },
                {
                    "event": "plate_locked",
                    "plate_id": plate["plate_id"],
                    "lock_id": plate["lock_id"],
                    "lock_hash": plate["lock_hash"],
                    "plate_hash": plate["plate_hash"],
                },
                {
                    "event": "signature_approval_verified",
                    "sheet_id": sheet["sheet_id"],
                    "sheet_hash": label_approval_sheet_hash(sheet),
                    "approval_id": entry["approval_id"],
                },
                {
                    "event": "label_issued",
                    "ledger_entry_hash": issue_entry["entry_hash"],
                    "issued_at": issued_at_value,
                },
            ],
        }
        svg_text = render_label_svg(label)
        image_path = self.labels_dir / f"{label_id}.svg"
        write_svg(image_path, svg_text)
        label["image"] = {
            "path": str(image_path.relative_to(self.root)),
            "sha256": svg_sha256(svg_text),
            "bytes": len(svg_text.encode("utf-8")),
            "format": "svg-data-grid",
        }

        # Seal the complete credential, including its image manifest.
        credential_hash = canonical_hash(
            {key: value for key, value in label.items() if key != "credential_hash"},
            prefix="cred_",
        )
        label["credential_hash"] = credential_hash

        credential_path = self.labels_dir / f"{label_id}.credential.json"
        write_json(credential_path, label)
        write_json(self.labels_dir / f"{label_id}.json", label)
        self.labels[label_id] = label
        return label

    # ---------- verification ----------

    def verify_label(self, label_id: str) -> dict[str, Any]:
        label = self.labels.get(label_id) or read_json(self.labels_dir / f"{label_id}.credential.json")
        checks: list[dict[str, Any]] = []

        def check(name: str, ok: bool, detail: Any = None) -> None:
            checks.append({"name": name, "ok": bool(ok), "detail": detail})

        stored_hash = label.get("credential_hash")
        recomputed_hash = canonical_hash(
            {key: value for key, value in label.items() if key != "credential_hash"}, prefix="cred_"
        )
        check("credential_hash", stored_hash == recomputed_hash, {"stored": stored_hash, "recomputed": recomputed_hash})

        stamp = label.get("stamp", {})
        check("direction_stamp_seal", verify_sealed_document(stamp, secret=self.secret))

        image_rel = label.get("image", {}).get("path")
        image_path = self.root / image_rel if image_rel else None
        svg_text = image_path.read_text(encoding="utf-8") if image_path and image_path.exists() else ""
        check("label_image_present", bool(svg_text), image_rel)
        check(
            "label_image_hash",
            bool(svg_text) and svg_sha256(svg_text) == label.get("image", {}).get("sha256"),
            label.get("image", {}).get("sha256"),
        )

        try:
            svg_layers = extract_svg_ink(svg_text) if svg_text else {}
            expected_body = {
                (x + int(label["body_origin"][0]), y + int(label["body_origin"][1]))
                for x, y in (tuple(point) for point in label["body_grid"]["dots"])
            }
            expected_stamp = {
                (x + int(stamp["origin"][0]), y + int(stamp["origin"][1]))
                for x, y in (tuple(point) for point in stamp["pattern"]["dots"])
            }
            check("svg_body_dots_exact", svg_layers.get("author_body", set()) == expected_body,
                  {"expected": sorted(expected_body), "actual": sorted(svg_layers.get("author_body", set()))})
            check("svg_stamp_dots_exact", svg_layers.get("direction_stamp", set()) == expected_stamp,
                  {"expected": sorted(expected_stamp), "actual": sorted(svg_layers.get("direction_stamp", set()))})
        except Exception as exc:  # verification must report, not crash on bad artifact
            check("svg_dot_extraction", False, f"{type(exc).__name__}: {exc}")

        plate = self.plates.get(label["plate"]["plate_id"]) or self.get_plate(label["plate"]["plate_id"])
        check("plate_record_present", plate is not None, label["plate"]["plate_id"])
        try:
            lock = self.studio.get_lock(plate["lock_id"])
            body_grid = Grid.from_dict(label["body_grid"])
            check("locked_canvas_matches_body", lock["canvas"]["matrix"] == body_grid.to_matrix(),
                  {"lock_id": plate["lock_id"], "filled": lock["canvas"]["filled_cells"]})
            check("lock_hash_matches", canonical_hash(lock, prefix="lock_") == plate["lock_hash"])
            check("plate_hash_matches", plate.get("plate_hash")
                  == canonical_hash({k: v for k, v in plate.items() if k != "plate_hash"}, prefix="plate_"))
        except Exception as exc:
            check("true_lock_readback", False, f"{type(exc).__name__}: {exc}")

        sheet = self.approval_sheets.get(label["approval"]["sheet_id"])
        if sheet is None:
            sheet_path = self.approvals_dir / f"{label['approval']['sheet_id']}.json"
            if sheet_path.exists():
                sheet = read_json(sheet_path)
                self.approval_sheets[sheet["sheet_id"]] = sheet
        check("approval_sheet_present", sheet is not None, label["approval"]["sheet_id"])
        if sheet is not None:
            check("approval_sheet_seal", verify_sealed_document(sheet, secret=self.secret))
            matching = [a for a in sheet.get("authors", []) if a.get("approval_id") == label["approval"]["approval_id"]]
            check("approval_author_and_card_match", bool(matching) and matching[0].get("card_no") == label["card_no"]
                  and matching[0].get("author_id") == label["author"]["author_id"],
                  label["approval"]["approval_id"])

        issuance = self.ledger.find("label_issued", label_id=label_id)
        check("printing_ledger_issue", issuance is not None, issuance.get("entry_hash") if issuance else None)
        ledger_verify = self.ledger.verify()
        check("printing_ledger_chain", ledger_verify["ok"], ledger_verify)

        return {
            "ok": all(c["ok"] for c in checks),
            "label_id": label_id,
            "checks": checks,
            "credential_path": str((self.labels_dir / f"{label_id}.credential.json").resolve()),
            "image_path": str(image_path.resolve()) if image_path else None,
        }

    def verify_all_labels(self) -> dict[str, Any]:
        reports = [self.verify_label(label_id) for label_id in sorted(self.labels)]
        return {"ok": all(report["ok"] for report in reports), "labels": reports, "ledger": self.ledger.verify()}


def label_approval_sheet_hash(sheet: dict[str, Any]) -> str:
    return canonical_hash({key: value for key, value in sheet.items() if key != "seal"}, prefix="sheet_")
