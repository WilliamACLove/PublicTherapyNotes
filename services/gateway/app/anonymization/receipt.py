# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The firewall receipt (M1.1a) — proves the firewall's operation to the caller
WITHOUT re-surfacing raw PHI. Carries entity COUNTS + the verification assertion,
never entity values. The clinician-facing receipt (M1.1b) is derived from this."""

from dataclasses import dataclass, field


@dataclass
class Receipt:
    egress: bool
    anonymization: str            # 'applied' | 'refused' | 'not_applicable_local'
    entities_redacted: int
    entities_by_type: dict[str, int] = field(default_factory=dict)
    verified: bool = False
    refusal_reason: str | None = None

    def headers(self) -> dict[str, str]:
        h = {
            "X-TN-Egress": "true" if self.egress else "false",
            "X-TN-Anonymization": self.anonymization,
            "X-TN-Entities-Redacted": str(self.entities_redacted),
            "X-TN-Verified": "true" if self.verified else "false",
        }
        if self.refusal_reason:
            h["X-TN-Refusal-Reason"] = self.refusal_reason
        return h
