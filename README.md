# Promise-to-Pay Tracker — Razorpay AI Buildathon, Track 03: AI Revenue Recovery

A working promise-to-pay (PTP) tracking agent, built for the **AI
Revenue Recovery** track — a second project for this track, alongside
the payment-failure/abandonment/receivables recovery agent, targeting
the **Promise-to-pay tracker** example direction specifically.

Customers who commit to paying an overdue amount by a certain date don't
all follow through. This agent tracks every open promise against a
reference date, classifies what actually happened, and — most
importantly — stops automatically re-trusting customers who have already
broken multiple promises, routing them to a human instead of looping
forever.

## Why this satisfies the track's bar

| Requirement | How it's met |
|---|---|
| Detects revenue at risk and executes a bounded recovery workflow | Every PTP record is evaluated and routed to exactly one of 8 fixed actions based on its due-date status and payment outcome |
| Show measured money recovered across a batch | Rs 2,86,078.13 received against Rs 6,37,487.25 promised (44.88% overall recovery rate) across 250 records — see `reports/ptp_report.md` |
| Compliant escalation | `do_not_contact` blocks all customer-facing follow-up actions; silent status checks (marking a promise honored) are still allowed since they don't contact anyone |
| Stopping rules | A hard cap (`MAX_TRUSTED_BROKEN_PROMISES = 2`) — once a customer has broken that many promises, every subsequent broken promise escalates to a human instead of getting another automated renegotiation cycle. Also a 24h contact cooldown and a pre-due reminder window |
| Audit trail | Every one of the 250 decisions is logged with its reasoning to `reports/audit_log.jsonl` and `reports/decisions.csv` |

## Project structure

```
ptp-tracker/
├── generate_data.py       # creates the synthetic PTP record batch
├── ptp_agent.py             # status classification + bounded action policy
├── app.py                    # FastAPI service exposing the agent over HTTP
├── requirements.txt
├── data/
│   └── ptp_records.csv          # 250 promise-to-pay records
└── reports/
    ├── ptp_report.json           # machine-readable summary
    ├── ptp_report.md             # human-readable summary
    ├── decisions.csv               # full per-record decision log
    └── audit_log.jsonl             # same log, one JSON object per line
```

## How it works

1. **Data** (`generate_data.py`): 250 synthetic PTP records with a
   promised amount, a due date (spread from 60 days in the past to 10
   days in the future relative to a fixed reference date), and — for
   promises already past due — an actual payment outcome. Each customer
   also carries a `prior_broken_promise_count`, and the outcome
   probability is generated so that customers with more prior breaks are
   realistically less likely to honor the current promise — giving the
   agent's escalation logic a genuine signal to act on.

2. **Status classification** (`ptp_agent.py`): For each record, relative
   to the reference date:
   - **Not yet due:** either too far out (no action) or inside the
     3-day pre-due window (send a courtesy reminder, gated by
     do-not-contact/cooldown).
   - **Due and fully paid:** `MARK_HONORED` — closed, no further action.
   - **Due and partially paid:** `FOLLOW_UP_PARTIAL_PAYMENT` for the
     remainder (gated) — the partial amount already received still
     counts as recovered regardless of whether the follow-up itself
     is gated.
   - **Due and unpaid (broken):** if the customer is at or above the
     broken-promise cap, `ESCALATE_TO_HUMAN` — no more automated
     renegotiation offered. Otherwise, one more `FOLLOW_UP_BROKEN_PROMISE`
     renegotiation cycle (gated by do-not-contact/cooldown).

3. **Service** (`app.py`): `POST /run-ptp-batch` triggers a fresh run;
   `GET /decisions?status=broken&action=ESCALATE_TO_HUMAN` lets a
   collections team pull exactly the queue they need.

## Setup & running it

```bash
pip install -r requirements.txt

python generate_data.py
python ptp_agent.py

# or run it as a service
uvicorn app:app --reload --port 8000
curl -X POST http://127.0.0.1:8000/run-ptp-batch
curl "http://127.0.0.1:8000/decisions?action=ESCALATE_TO_HUMAN"
```

## Results (this run)

- **Rs 2,86,078.13 received** out of **Rs 6,37,487.25 promised** — 44.88% overall recovery rate
- **Of the 222 promises whose due date has passed:** 104 honored in full
  (46.85% honor rate), 34 partially paid, 84 fully broken
- **53 records escalated to human** — all customers who had already
  broken 2+ prior promises, exactly the stopping rule in action
- **23 records** offered one more automated renegotiation (first or
  second broken promise, still under the cap)
- **3 blocked by do-not-contact, 17 blocked by cooldown** — both counted
  and reported, not silently skipped
- ~14,500 records/second — a straightforward per-record decision tree

See `reports/ptp_report.md` for the full breakdown.

## What to extend for the actual submission

- Replace the synthetic outcomes with real payment/webhook data —
  actual receipt confirmation instead of a simulated amount.
- Add a real messaging channel behind the reminder/follow-up actions
  (email/SMS/WhatsApp), and log delivery confirmation, not just intent.
- Let a renegotiated promise create a NEW PTP record with a fresh due
  date, closing the loop back into this same tracker.
- Track the broken-promise count as a running total updated by this
  agent's own output, instead of a static input field, so the cap
  actually compounds run over run.
- Record the 5-minute pitch video and push to a public repo, per the
  submission steps.

## Track alignment note

The agent never keeps extending trust indefinitely: exactly two
automated renegotiation cycles are available per customer before every
subsequent broken promise is handed to a human. Money already received
is always counted as recovered regardless of whether the follow-up
action itself was gated — the compliance and cooldown gates control
whether the agent *contacts* the customer again, never whether an
already-received payment gets reported honestly.
