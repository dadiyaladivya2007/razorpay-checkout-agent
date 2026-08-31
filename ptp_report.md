# Promise-to-Pay Tracker Report

Run: 2026-08-27T06:49:23.107193+00:00 (evaluated as of 2026-08-20)

- Records processed: 250
- Total promised: Rs 637,487.25
- **Total received: Rs 286,078.13**
- **Overall recovery rate: 44.88%**
- Resolved promises (due date has passed): 222
- **Honor rate among resolved promises: 46.85%**
- Escalated to human (serial promise-breakers): 53
- Blocked by do-not-contact: 3
- Blocked by cooldown: 17
- Processing time: 0.017s (14709.6 records/sec)

## Status breakdown
- `honored`: 104
- `broken`: 84
- `partial`: 34
- `not_due`: 28

## Actions taken
- `MARK_HONORED`: 104
- `ESCALATE_TO_HUMAN`: 53
- `FOLLOW_UP_PARTIAL_PAYMENT`: 24
- `NO_ACTION_NOT_DUE_YET`: 24
- `FOLLOW_UP_BROKEN_PROMISE`: 23
- `NO_ACTION_COOLDOWN`: 17
- `NO_ACTION_DO_NOT_CONTACT`: 3
- `SEND_PRE_DUE_REMINDER`: 2

See `decisions.csv` for the full per-record decision log.