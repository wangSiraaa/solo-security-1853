"""Exhibition label issuance, rotation verification, and cabinet intake.

The selected anti-confusion method is an approved asymmetric corner direction
stamp plus exact whole-grid verification under every permitted quarter turn.
"""

from .audit import audit_rotation_collisions
from .desk import ReceivingDesk
from .demo import DEFAULT_OUTPUT, run_demo
from .errors import ApprovalError, LabelCaseError, VerificationError
from .geometry import Grid, rotation_collision
from .inspector import verify_case
from .recognition import make_scan, recognize_scan
from .workshop import LabelWorkshop

__all__ = [
    "Grid",
    "rotation_collision",
    "LabelWorkshop",
    "ReceivingDesk",
    "recognize_scan",
    "make_scan",
    "audit_rotation_collisions",
    "verify_case",
    "run_demo",
    "DEFAULT_OUTPUT",
    "LabelCaseError",
    "ApprovalError",
    "VerificationError",
]
