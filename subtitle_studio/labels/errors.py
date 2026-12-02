"""Errors for the exhibition-label case."""

from __future__ import annotations


class LabelCaseError(Exception):
    """Base class for expected label-workflow failures."""


class ApprovalError(LabelCaseError):
    """An approval sheet is missing, malformed, or its seal is invalid."""


class IssuanceError(LabelCaseError):
    """A plate/label cannot be generated from the true locked record."""


class VerificationError(LabelCaseError):
    """A credential or audit artifact failed third-party verification."""
