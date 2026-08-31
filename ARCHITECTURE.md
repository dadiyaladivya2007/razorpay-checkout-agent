# Architecture

```
┌───────────────────────┐
│  generate_data.py         │
│  ptp_records.csv            │
│  (250 records: promised      │
│   amount, due date, prior     │
│   broken-promise count,        │
│   actual outcome if resolved)   │
└────────────┬───────────────────┘
             ▼
┌──────────────────────────────────────────────────────┐
│  PTPTracker.run_batch()                                   │
│  (ptp_agent.py)                                              │
│                                                                  │
│  For each record, relative to REFERENCE_DATE:                    │
│                                                                      │
│   days_to_due > 0 (not yet due)                                      │
│     ├─ inside 3-day pre-due window, not yet reminded                   │
│     │    -> SEND_PRE_DUE_REMINDER (gated by DNC/cooldown)                │
│     └─ else -> NO_ACTION_NOT_DUE_YET                                       │
│                                                                                │
│   days_to_due <= 0 (due/overdue) — check payment_received:                      │
│     ├─ received >= promised   -> MARK_HONORED                                      │
│     ├─ 0 < received < promised -> FOLLOW_UP_PARTIAL_PAYMENT (gated)                   │
│     │                              (received amount still counted as recovered          │
│     │                               even if the follow-up itself is gated)                │
│     └─ received == 0 (broken):                                                              │
│          ├─ prior_broken >= CAP -> ESCALATE_TO_HUMAN (stopping rule)                          │
│          └─ else -> FOLLOW_UP_BROKEN_PROMISE (gated by DNC/cooldown)                            │
└────────────┬─────────────────────────────────────────────────────┘
             │
   ┌─────────┴──────────┐
   ▼                      ▼
┌─────────────────┐   ┌──────────────────────────┐
│ ptp_report.json /   │   │ decisions.csv /              │
│ .md                    │   │ audit_log.jsonl                │
│ (batch totals,          │   │ (one row per record, every      │
│  honor rate, recovery)    │   │  decision incl. no-actions,      │
└─────────────────┘   │  with reasoning)                   │
             ▲              └──────────────────────────┘
             │ exposed over HTTP by
┌────────────┴───────────┐
│  FastAPI app.py            │
│  POST /run-ptp-batch          │
│  GET  /decisions                │
└───────────────────────┘
```

## Design decisions worth calling out in the pitch

- **The stopping rule targets the customer's history, not the current
  record alone.** A single broken promise doesn't end automated
  follow-up — it's the CUMULATIVE broken-promise count that trips the
  cap. This models the real judgment call a collections policy has to
  make: a first-time miss deserves another chance; a third miss doesn't.

- **Recovered money is reported independently of whether the follow-up
  action itself is gated.** If a customer partially paid but is also
  flagged `do_not_contact`, the agent still reports the partial amount as
  recovered — compliance gates decide whether the agent may *contact*
  someone again, never whether it's honest about money that has already
  come in. Conflating the two would understate real recovery.

- **The pre-due reminder is scoped tightly (3-day window).** Reminding a
  customer 20 days before their promise is due adds noise without adding
  much recovery lift; the agent only sends a courtesy reminder inside a
  narrow pre-due window, and only once (`pre_due_reminder_sent` guards
  against re-sending it every run).

- **Escalation is a real, counted outcome — not a dead end.** 53 of 250
  records in this run escalate to a human, exactly because those
  customers have already shown a pattern the agent shouldn't keep
  automating around. That's reported as a distinct, meaningful number,
  not folded silently into "not recovered."

- **Deterministic outcome generation ties history to behavior.**
  `generate_data.py`'s `honor_probability()` function explicitly links a
  higher prior-broken-promise count to a lower chance of honoring the
  current promise — this is what makes the escalation cap meaningfully
  validated against the data rather than an arbitrary threshold with
  nothing behind it.
