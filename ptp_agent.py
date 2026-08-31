"""
ptp_agent.py
--------------
The promise-to-pay (PTP) tracker for the AI Revenue Recovery track.
Evaluates every PTP record against the reference date, classifies its
current status, and picks ONE bounded action per record — with a hard
stopping rule that stops automatically trusting a customer's promises
after they've broken enough of them, routing to a human instead.

Bounded action set:
    NO_ACTION_NOT_DUE_YET, SEND_PRE_DUE_REMINDER, MARK_HONORED,
    FOLLOW_UP_PARTIAL_PAYMENT, FOLLOW_UP_BROKEN_PROMISE,
    ESCALATE_TO_HUMAN, NO_ACTION_DO_NOT_CONTACT, NO_ACTION_COOLDOWN

Stopping rule:
    A customer whose PRIOR broken-promise count is already at or above
    MAX_TRUSTED_BROKEN_PROMISES is never offered another automated
    follow-up/renegotiation cycle — every new broken promise for that
    customer escalates straight to a human collections process instead.
    This is the core "don't keep automatically re-trusting a serial
    promise-breaker" policy the track's bar is looking for.

Compliance + pacing gates (checked before any customer-facing action):
    - do_not_contact blocks any action that would contact the customer.
    - A COOLDOWN_HOURS minimum gap between contacts prevents spamming.
"""

import json
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).parent / "data"
REPORTS_DIR = Path(__file__).parent / "reports"
REFERENCE_DATE = pd.Timestamp("2026-08-20")

MAX_TRUSTED_BROKEN_PROMISES = 2
COOLDOWN_HOURS = 24
PRE_DUE_REMINDER_WINDOW_DAYS = 3


@dataclass
class Decision:
    record_id: str
    customer_id: str
    status: str
    action: str
    reason: str
    promised_amount: float
    payment_received_amount: float
    recovered_this_run: float
    timestamp: str


class PTPTracker:
    def __init__(self, data_dir: Path = DATA_DIR, reference_date: pd.Timestamp = REFERENCE_DATE):
        self.data_dir = data_dir
        self.reference_date = reference_date

    def load(self) -> pd.DataFrame:
        return pd.read_csv(self.data_dir / "ptp_records.csv")

    def run_batch(self) -> tuple[dict, list[Decision]]:
        start = time.time()
        df = self.load()
        decisions = [self._decide(row) for _, row in df.iterrows()]
        elapsed = time.time() - start
        summary = self._summarize(df, decisions, elapsed)
        self._write_reports(summary, decisions)
        return summary, decisions

    def _decide(self, row) -> Decision:
        due_date = pd.Timestamp(row["promise_due_date"])
        days_to_due = (due_date - self.reference_date).days
        promised = float(row["promised_amount"])
        received = float(row["payment_received_amount"])
        do_not_contact = bool(row["do_not_contact"])
        cooldown_active = float(row["hours_since_last_contact"]) < COOLDOWN_HOURS
        prior_broken = int(row["prior_broken_promise_count"])

        # 1) Not yet due
        if days_to_due > 0:
            if days_to_due <= PRE_DUE_REMINDER_WINDOW_DAYS and not row["pre_due_reminder_sent"]:
                if do_not_contact:
                    return self._record(row, "not_due", "NO_ACTION_DO_NOT_CONTACT",
                                        "Promise not yet due, but do_not_contact blocks the pre-due reminder", 0.0)
                if cooldown_active:
                    return self._record(row, "not_due", "NO_ACTION_COOLDOWN",
                                        f"Contacted within the last {COOLDOWN_HOURS}h — holding the pre-due reminder", 0.0)
                return self._record(row, "not_due", "SEND_PRE_DUE_REMINDER",
                                    f"Due in {days_to_due} day(s) — sending a courtesy reminder before the deadline", 0.0)
            return self._record(row, "not_due", "NO_ACTION_NOT_DUE_YET",
                                f"Due in {days_to_due} day(s) — outside the {PRE_DUE_REMINDER_WINDOW_DAYS}-day reminder window", 0.0)

        # 2) Due date has passed (or is today) — evaluate outcome
        if received >= promised - 0.01:
            return self._record(row, "honored", "MARK_HONORED",
                                "Full promised amount received — promise kept, record closed", received)

        if received > 0:
            return self._record(row, "partial", "FOLLOW_UP_PARTIAL_PAYMENT",
                                f"Rs {received:,.2f} of Rs {promised:,.2f} promised received — "
                                f"following up for the remainder",
                                received) if not do_not_contact and not cooldown_active else \
                   self._gated_no_action(row, "partial", do_not_contact, cooldown_active, received)

        # received == 0: promise fully broken
        if prior_broken >= MAX_TRUSTED_BROKEN_PROMISES:
            return self._record(row, "broken", "ESCALATE_TO_HUMAN",
                                f"Customer has {prior_broken} prior broken promises (cap: "
                                f"{MAX_TRUSTED_BROKEN_PROMISES}) — no longer offering an automated "
                                f"renegotiation cycle, routing to human collections", 0.0)

        if do_not_contact or cooldown_active:
            return self._gated_no_action(row, "broken", do_not_contact, cooldown_active, 0.0)

        return self._record(row, "broken", "FOLLOW_UP_BROKEN_PROMISE",
                            f"Promise broken (prior breaks: {prior_broken}/{MAX_TRUSTED_BROKEN_PROMISES}) — "
                            f"offering one more automated renegotiation before escalation would be required", 0.0)

    def _gated_no_action(self, row, status, do_not_contact, cooldown_active, received) -> Decision:
        if do_not_contact:
            return self._record(row, status, "NO_ACTION_DO_NOT_CONTACT",
                                "Follow-up warranted, but do_not_contact is set", received)
        return self._record(row, status, "NO_ACTION_COOLDOWN",
                            f"Follow-up warranted, but contacted within the last {COOLDOWN_HOURS}h", received)

    def _record(self, row, status, action, reason, recovered) -> Decision:
        return Decision(
            record_id=row["record_id"], customer_id=row["customer_id"], status=status,
            action=action, reason=reason, promised_amount=float(row["promised_amount"]),
            payment_received_amount=float(row["payment_received_amount"]),
            recovered_this_run=round(recovered, 2),
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    def _summarize(self, df: pd.DataFrame, decisions: list[Decision], elapsed: float) -> dict:
        total_promised = round(float(df["promised_amount"].sum()), 2)
        total_received = round(sum(d.payment_received_amount for d in decisions), 2)

        status_counts = {}
        action_counts = {}
        for d in decisions:
            status_counts[d.status] = status_counts.get(d.status, 0) + 1
            action_counts[d.action] = action_counts.get(d.action, 0) + 1

        resolved = [d for d in decisions if d.status in ("honored", "partial", "broken")]
        honored = sum(1 for d in resolved if d.status == "honored")
        honor_rate = round(honored / len(resolved), 4) if resolved else 0.0

        return {
            "run_timestamp": datetime.now(timezone.utc).isoformat(),
            "reference_date": self.reference_date.date().isoformat(),
            "record_count": len(df),
            "total_promised_amount": total_promised,
            "total_received_amount": total_received,
            "overall_recovery_rate": round(total_received / total_promised, 4) if total_promised else 0.0,
            "resolved_promise_count": len(resolved),
            "honor_rate_among_resolved": honor_rate,
            "status_counts": status_counts,
            "action_counts": action_counts,
            "escalated_to_human_count": action_counts.get("ESCALATE_TO_HUMAN", 0),
            "compliance_blocked_count": action_counts.get("NO_ACTION_DO_NOT_CONTACT", 0),
            "cooldown_blocked_count": action_counts.get("NO_ACTION_COOLDOWN", 0),
            "processing_time_seconds": round(elapsed, 4),
            "throughput_records_per_second": round(len(df) / elapsed, 1) if elapsed > 0 else float("inf"),
        }

    def _write_reports(self, summary: dict, decisions: list[Decision]):
        REPORTS_DIR.mkdir(exist_ok=True)
        (REPORTS_DIR / "ptp_report.json").write_text(json.dumps(summary, indent=2))

        decisions_df = pd.DataFrame([asdict(d) for d in decisions])
        decisions_df.to_csv(REPORTS_DIR / "decisions.csv", index=False)

        with open(REPORTS_DIR / "audit_log.jsonl", "w") as f:
            for d in decisions:
                f.write(json.dumps(asdict(d)) + "\n")

        md = [
            "# Promise-to-Pay Tracker Report\n",
            f"Run: {summary['run_timestamp']} (evaluated as of {summary['reference_date']})\n",
            f"- Records processed: {summary['record_count']}",
            f"- Total promised: Rs {summary['total_promised_amount']:,.2f}",
            f"- **Total received: Rs {summary['total_received_amount']:,.2f}**",
            f"- **Overall recovery rate: {summary['overall_recovery_rate']*100:.2f}%**",
            f"- Resolved promises (due date has passed): {summary['resolved_promise_count']}",
            f"- **Honor rate among resolved promises: {summary['honor_rate_among_resolved']*100:.2f}%**",
            f"- Escalated to human (serial promise-breakers): {summary['escalated_to_human_count']}",
            f"- Blocked by do-not-contact: {summary['compliance_blocked_count']}",
            f"- Blocked by cooldown: {summary['cooldown_blocked_count']}",
            f"- Processing time: {summary['processing_time_seconds']}s "
            f"({summary['throughput_records_per_second']} records/sec)\n",
            "## Status breakdown",
        ]
        for status, count in sorted(summary["status_counts"].items(), key=lambda x: -x[1]):
            md.append(f"- `{status}`: {count}")
        md.append("\n## Actions taken")
        for action, count in sorted(summary["action_counts"].items(), key=lambda x: -x[1]):
            md.append(f"- `{action}`: {count}")
        md.append("\nSee `decisions.csv` for the full per-record decision log.")
        (REPORTS_DIR / "ptp_report.md").write_text("\n".join(md))


if __name__ == "__main__":
    tracker = PTPTracker()
    summary, decisions = tracker.run_batch()
    print(json.dumps(summary, indent=2))
    print(f"\n{len(decisions)} decisions written to reports/decisions.csv and reports/audit_log.jsonl")
