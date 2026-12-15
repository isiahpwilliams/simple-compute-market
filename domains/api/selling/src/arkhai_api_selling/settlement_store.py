"""Negotiation-bound settlement evidence and issuance checkpoints, in the domain's own tables.

Evidence moves ``verified -> refunding -> refunded``, and only ``refunding``
returns to ``verified``. Delivery start, refund intent and a payment's whole
reversal are each one serialized write, so exactly one decides whether delivery
precedes a refund or a reversal.

A payment purchase's reversals are read while it is open: until its parts pay
out, or its whole reversal is resolved. A reversal is ``observed`` until what
the purchase left unspent is cancelled, or ``nothing_issued`` where it blocked
issuance, or where issuance failed and the authority knows no grant of it.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from typing import Any

import injected_time
from market_core import SettlementEvidence
from market_core.schemas import AGREEMENT_SETTLEMENT_SCHEMA_PATH

from arkhai_api_selling.contributions import SellingContributions
from arkhai_api_selling.issuance import delivery
from arkhai_api_selling.migrations import PAYMENT_REVERSALS_TABLE

#: Statuses whose verified facts are fixed; only the refund transitions move between them.
_SETTLED = frozenset({"verified", "refunding", "refunded"})
#: Final progress: another status is refused, the same status returns the row.
_TERMINAL_PROGRESS = frozenset({"ready", "failed"})


class SettlementRepository:
    def __init__(self, db_path: str, contributions: SellingContributions) -> None:
        self.db_path = db_path
        self._contributions = contributions
        self._evidence = contributions.table("settlement_evidence")
        self._progress = contributions.table("issuance_progress")
        self._reversals = contributions.table(PAYMENT_REVERSALS_TABLE)

    def store(self, evidence: SettlementEvidence) -> SettlementEvidence:
        delivery(self._contributions, evidence, require_verified=False)
        payload = dict(evidence.evidence)
        digest = payload["agreement_digest"]
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute(
                "SELECT mechanism, agreement_digest, settlement_ref, evidence, status "
                f"FROM {self._evidence} WHERE negotiation_id = ?",
                (evidence.negotiation_id,),
            ).fetchone()
            if old:
                if old[0] != evidence.mechanism or old[1] != digest:
                    raise ValueError("settlement evidence changed accepted Agreement binding")
                if old[2] is not None and old[2] != evidence.settlement_ref:
                    raise ValueError("settlement evidence changed established reference")
                old_payload = json.loads(old[3])
                if old[4] in _SETTLED and (
                    evidence.status != old[4] or old_payload != payload
                ):
                    raise ValueError("verified settlement evidence is immutable")
                if evidence.status in _SETTLED - {"verified"} and old[4] != evidence.status:
                    raise ValueError("refund status changes only through refund transitions")
            elif evidence.status in _SETTLED - {"verified"}:
                raise ValueError("refund status changes only through refund transitions")
            conn.execute(
                f"INSERT INTO {self._evidence} "
                "(negotiation_id, mechanism, agreement_digest, settlement_ref, status, evidence) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(negotiation_id) DO UPDATE SET "
                "settlement_ref=excluded.settlement_ref, status=excluded.status, evidence=excluded.evidence",
                (evidence.negotiation_id, evidence.mechanism, digest, evidence.settlement_ref,
                 evidence.status, encoded),
            )
        return evidence

    def get(self, negotiation_id: str) -> SettlementEvidence | None:
        return self._load("negotiation_id", negotiation_id)

    def get_by_reference(self, settlement_ref: str) -> SettlementEvidence | None:
        """The evidence whose established reference is ``settlement_ref``: an
        Alkahest escrow or an Arkhai payments transaction."""
        return self._load("settlement_ref", settlement_ref)

    def _load(self, column: str, key: str) -> SettlementEvidence | None:
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            row = conn.execute(
                "SELECT negotiation_id, mechanism, settlement_ref, status, evidence, agreement_digest "
                f"FROM {self._evidence} WHERE {column} = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        evidence = SettlementEvidence(row[0], row[1], row[2], row[3], json.loads(row[4]))
        delivery(self._contributions, evidence, require_verified=False)
        if evidence.evidence["agreement_digest"] != row[5]:
            raise ValueError("settlement evidence no longer matches its Agreement binding")
        return evidence

    def progress(self, reference: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                f"SELECT * FROM {self._progress} "
                "WHERE negotiation_id = ? OR public_ref = ?", (reference, reference),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["public_result"] = json.loads(result["public_result"])
        return result

    def issued_to_key(self, key_id: str) -> list[SettlementEvidence]:
        """The settlements whose issuance answered ``key_id``, in the order they were recorded.

        A delivery still open counts, since its grant stands at the authority
        and its buyer may hold the key; a failed one was rolled back.
        """
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            rows = conn.execute(
                f"SELECT negotiation_id FROM {self._progress} "
                "WHERE json_extract(public_result, '$.key_id') = ? AND status != 'failed' "
                "ORDER BY created_at, negotiation_id",
                (key_id,),
            ).fetchall()
        found = [self.get(row[0]) for row in rows]
        return [evidence for evidence in found if evidence is not None]

    def checkpoint(self, negotiation_id: str, *, public_ref: str, status: str,
                   fulfillment_uid: str | None = None, public_result: dict[str, Any] | None = None,
                   credentials_ref: str | None = None, reason: str | None = None) -> dict[str, Any]:
        if status not in {"provisioning", "ready", "failed"}:
            raise ValueError("invalid issuance progress status")
        public = dict(public_result or {})
        if "secret" in public or "tenant_credentials" in public:
            raise ValueError("credentials belong in private results")
        now = injected_time.now_datetime().isoformat()
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute(
                f"SELECT public_ref, fulfillment_uid, status FROM {self._progress} WHERE negotiation_id = ?",
                (negotiation_id,),
            ).fetchone()
            if old and (old[0] != public_ref or (old[1] and fulfillment_uid and old[1] != fulfillment_uid)):
                raise ValueError("issuance progress changed established identity")
            if old and old[2] in _TERMINAL_PROGRESS:
                if status != old[2]:
                    raise ValueError(f"issuance progress is already {old[2]}")
                terminal = True
            else:
                terminal = False
            if not terminal:
                conn.execute(
                    f"INSERT INTO {self._progress} "
                    "(negotiation_id, public_ref, status, fulfillment_uid, public_result, credentials_ref, reason, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(negotiation_id) DO UPDATE SET "
                    "status=excluded.status, fulfillment_uid=COALESCE(excluded.fulfillment_uid, fulfillment_uid), "
                    "public_result=excluded.public_result, credentials_ref=COALESCE(excluded.credentials_ref, credentials_ref), "
                    "reason=excluded.reason, updated_at=excluded.updated_at",
                    (negotiation_id, public_ref, status, fulfillment_uid,
                     json.dumps(public, sort_keys=True), credentials_ref, reason, now, now),
                )
        return self.progress(negotiation_id)

    def record_refund_intent(self, negotiation_id: str) -> dict[str, Any]:
        """Record refund intent before the reversal is requested.

        Returns the prior evidence status and whether delivery had started. Only
        verified evidence acquires intent; a deal already ``refunding`` or
        ``refunded`` is left as is.
        """
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT ev.status, p.delivery_started_at, p.status "
                f"FROM {self._evidence} ev "
                f"LEFT JOIN {self._progress} p ON p.negotiation_id = ev.negotiation_id "
                "WHERE ev.negotiation_id = ?",
                (negotiation_id,),
            ).fetchone()
            if row is None or row[0] not in _SETTLED:
                raise ValueError("refund requires verified settlement evidence")
            if row[0] == "verified":
                conn.execute(
                    f"UPDATE {self._evidence} SET status = 'refunding' "
                    "WHERE negotiation_id = ? AND status = 'verified'",
                    (negotiation_id,),
                )
        return {"status": row[0], "delivery_started": row[1] is not None or row[2] == "ready"}

    def abandon_refund_intent(self, negotiation_id: str, *, prior_status: str) -> None:
        """Restore verified evidence when the reversal proved impossible."""
        if prior_status != "verified":
            return
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute(
                f"UPDATE {self._evidence} SET status = 'verified' "
                "WHERE negotiation_id = ? AND status = 'refunding'",
                (negotiation_id,),
            )

    def complete_refund(self, negotiation_id: str) -> None:
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute(
                f"UPDATE {self._evidence} SET status = 'refunded' "
                "WHERE negotiation_id = ? AND status = 'refunding'",
                (negotiation_id,),
            )

    def claim_delivery_start(self, negotiation_id: str) -> bool:
        """Claim the right to start delivery, before any external effect.

        Succeeds only while the evidence is verified and no reversal was
        recorded before delivery started, including for a delivery already
        under way, so an interrupted delivery resumes under the same grant.
        """
        now = injected_time.now_datetime().isoformat()
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            cursor = conn.execute(
                f"UPDATE {self._progress} "
                "SET delivery_started_at = COALESCE(delivery_started_at, ?), updated_at = ? "
                "WHERE negotiation_id = ? AND EXISTS ("
                f"SELECT 1 FROM {self._evidence} ev "
                "WHERE ev.negotiation_id = ? AND ev.status = 'verified') AND NOT EXISTS ("
                f"SELECT 1 FROM {self._reversals} r "
                "WHERE r.negotiation_id = ? AND r.state = 'nothing_issued')",
                (now, now, negotiation_id, negotiation_id, negotiation_id),
            )
        return cursor.rowcount == 1

    def open_purchases(self, *, mechanism: str, limit: int) -> list[str]:
        """Purchases of one mechanism, paid and since refunded ones alike, whose reversals are still to be read, least recently read first.

        One never read comes before any read, so every open purchase is
        reached however many are open.
        """
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            rows = conn.execute(
                f"SELECT ev.negotiation_id FROM {self._evidence} ev "
                f"LEFT JOIN {self._reversals} r ON r.negotiation_id = ev.negotiation_id "
                "WHERE ev.mechanism = ? AND ev.status IN ('verified', 'refunding', 'refunded') "
                "AND ev.reversals_open = 1 AND (r.state IS NULL OR r.state = 'observed') "
                "ORDER BY ev.reversals_read_at ASC NULLS FIRST, ev.negotiation_id ASC LIMIT ?",
                (mechanism, limit),
            ).fetchall()
        return [str(row[0]) for row in rows]

    def record_reversals_read(self, negotiation_id: str) -> None:
        """Place the purchase behind every open one read before now."""
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute(
                f"UPDATE {self._evidence} SET reversals_read_at = ? WHERE negotiation_id = ?",
                (injected_time.now_datetime().isoformat(), negotiation_id),
            )

    def close_reversals(self, negotiation_id: str) -> None:
        """Stop reading a purchase that paid out: the payment authority can reverse no more of it."""
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute(
                f"UPDATE {self._evidence} SET reversals_open = 0 WHERE negotiation_id = ?", (negotiation_id,)
            )

    def reversal(self, negotiation_id: str) -> dict[str, Any] | None:
        """The purchase's recorded whole reversal, ``cancelled`` an integer once it is cancelled."""
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                f"SELECT * FROM {self._reversals} WHERE negotiation_id = ?", (negotiation_id,)
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["cancelled"] = None if result["cancelled"] is None else int(result["cancelled"])
        result["answer_record"] = None if result["answer_record"] is None else json.loads(result["answer_record"])
        return result

    def record_reversal(self, negotiation_id: str, *, reference: str) -> dict[str, Any] | None:
        """Record that the purchase's payment is wholly reversed, ``reference`` the record that completed it.

        Returns the recorded reversal, or None for a purchase whose reversals
        are closed. One recorded before delivery started is ``nothing_issued``,
        which refuses a later delivery start; any other is ``observed``, a
        failed issuance's included, since a grant may stand behind the failure.
        Repeated, it answers the first one recorded.
        """
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT ev.status, ev.reversals_open, p.delivery_started_at, p.status, r.state "
                f"FROM {self._evidence} ev "
                f"LEFT JOIN {self._progress} p ON p.negotiation_id = ev.negotiation_id "
                f"LEFT JOIN {self._reversals} r ON r.negotiation_id = ev.negotiation_id "
                "WHERE ev.negotiation_id = ?",
                (negotiation_id,),
            ).fetchone()
            if row is None or row[0] not in _SETTLED:
                raise ValueError("a reversal requires verified settlement evidence")
            _, still_open, started_at, progress, recorded = row
            if not still_open:
                return None
            if recorded is None:
                started = started_at is not None or progress in ("ready", "failed")
                now = injected_time.now_datetime().isoformat()
                conn.execute(
                    f"INSERT INTO {self._reversals}(negotiation_id, reference, observed_at, state, resolved_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        negotiation_id, reference, now,
                        *(("observed", None) if started else ("nothing_issued", now)),
                    ),
                )
        return self.reversal(negotiation_id)

    def record_nothing_issued(self, negotiation_id: str) -> None:
        """Resolve an ``observed`` reversal whose grant the authority does not know, its issuance having failed.

        Any other is left as it is: an issuance still in flight may yet commit
        its grant.
        """
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute(
                f"UPDATE {self._reversals} SET state = 'nothing_issued', resolved_at = ? "
                "WHERE negotiation_id = ? AND state = 'observed' AND EXISTS ("
                f"SELECT 1 FROM {self._progress} p WHERE p.negotiation_id = ? AND p.status = 'failed')",
                (injected_time.now_datetime().isoformat(), negotiation_id, negotiation_id),
            )

    def record_cancellation(
        self, negotiation_id: str, *, cancelled: int,
        answer_record: Mapping[str, Any] | None, answer_body: bytes | None,
    ) -> None:
        """Resolve an ``observed`` reversal with what the authority cancelled and its signed answer.

        The answer is None from an authority that signs none. A reversal
        already resolved keeps the answer it has.
        """
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            conn.execute(
                f"UPDATE {self._reversals} SET state = 'cancelled', cancelled = ?, answer_record = ?, "
                "answer_body = ?, resolved_at = ? WHERE negotiation_id = ? AND state = 'observed'",
                (
                    str(cancelled),
                    None if answer_record is None else json.dumps(dict(answer_record), sort_keys=True),
                    answer_body,
                    injected_time.now_datetime().isoformat(),
                    negotiation_id,
                ),
            )

    def unsettled_negotiations(self, *, mechanism: str, limit: int) -> list[str]:
        """Accepted deals of one mechanism whose settlement or delivery is still open, oldest first.

        The filter runs before the limit, so completed deals never crowd out an open
        one; a malformed Agreement is skipped, and a deal whose reversal blocked its
        delivery is not open.
        """
        with sqlite3.connect(self.db_path, timeout=30) as conn:
            rows = conn.execute(
                f"""
                SELECT t.negotiation_id
                FROM negotiation_threads t
                LEFT JOIN {self._evidence} ev ON ev.negotiation_id = t.negotiation_id
                LEFT JOIN {self._progress} p ON p.negotiation_id = t.negotiation_id
                LEFT JOIN {self._reversals} r ON r.negotiation_id = t.negotiation_id
                WHERE t.terminal_state = 'success'
                  AND t.agreement_bytes IS NOT NULL
                  AND CASE WHEN json_valid(CAST(t.agreement_bytes AS TEXT))
                      THEN json_extract(CAST(t.agreement_bytes AS TEXT), ?)
                      END = ?
                  AND (
                    ev.negotiation_id IS NULL
                    OR ev.status IN ('pending', 'refunding')
                    OR (ev.status = 'verified' AND (p.negotiation_id IS NULL OR p.status = 'provisioning')
                        AND (r.state IS NULL OR r.state != 'nothing_issued'))
                  )
                ORDER BY t.created_at ASC, t.negotiation_id ASC
                LIMIT ?
                """,
                (AGREEMENT_SETTLEMENT_SCHEMA_PATH, mechanism, limit),
            ).fetchall()
        return [str(row[0]) for row in rows]
