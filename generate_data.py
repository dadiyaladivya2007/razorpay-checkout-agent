"""
generate_data.py
-----------------
Generates a synthetic batch of "promise-to-pay" (PTP) records for the AI
Revenue Recovery track — customers or businesses who committed to pay an
overdue amount by a specific date, some of whom will honor it, some
partially pay, and some break the promise entirely.

REFERENCE_DATE is the fixed "today" the tracker agent evaluates against,
so results are reproducible regardless of when this is actually run.

Each record's eventual payment outcome is generated deterministically
from the customer's PRIOR broken-promise history (a customer who has
broken 2 promises before is modeled as less likely to honor a 3rd) so the
agent's escalation logic has a real signal to act on, not just noise.

Output: data/ptp_records.csv (250 records)
"""

import numpy as np
import pandas as pd
from pathlib import Path

RNG = np.random.default_rng(41)
N_RECORDS = 250
REFERENCE_DATE = pd.Timestamp("2026-08-20")


def honor_probability(prior_broken_count: int) -> float:
    # Each prior broken promise makes this customer meaningfully less
    # likely to honor the next one — this is the realistic pattern that
    # motivates capping automated trust after repeated breaks.
    return max(0.05, 0.75 - 0.28 * prior_broken_count)


def main():
    rows = []
    for i in range(N_RECORDS):
        customer_id = f"cust_{RNG.integers(1000, 9999)}"
        prior_broken = int(RNG.choice([0, 0, 0, 1, 1, 2, 3], size=1)[0])
        original_debt = round(float(np.clip(RNG.lognormal(7.5, 1.0), 500, 150_000)), 2)

        # promise made 0-20 days before the reference date
        promise_made_days_ago = int(RNG.integers(0, 20))
        promise_date = REFERENCE_DATE - pd.Timedelta(days=promise_made_days_ago)

        # due date spread from 60 days in the past to 10 days in the future
        due_offset_days = int(RNG.integers(-60, 11))
        promise_due_date = REFERENCE_DATE + pd.Timedelta(days=due_offset_days)

        promised_amount = round(original_debt * float(RNG.uniform(0.6, 1.0)), 2)

        do_not_contact = bool(RNG.choice([0, 1], p=[0.93, 0.07]))
        hours_since_last_contact = float(RNG.uniform(0, 96))

        # Only determine an actual payment outcome for promises whose due
        # date has already passed (future-due promises simply haven't
        # resolved yet — that's the realistic and correct state).
        payment_received = 0.0
        if due_offset_days < 0:
            roll = RNG.uniform(0, 1)
            p_honor = honor_probability(prior_broken)
            p_partial = 0.15  # flat chance of a partial payment regardless of history
            if roll < p_honor:
                payment_received = promised_amount
            elif roll < p_honor + p_partial:
                payment_received = round(promised_amount * float(RNG.uniform(0.2, 0.8)), 2)
            # else: 0 (fully broken)

        rows.append({
            "record_id": f"ptp_{i:05d}",
            "customer_id": customer_id,
            "original_debt_amount": original_debt,
            "promised_amount": promised_amount,
            "promise_date": promise_date.date().isoformat(),
            "promise_due_date": promise_due_date.date().isoformat(),
            "prior_broken_promise_count": prior_broken,
            "payment_received_amount": payment_received,
            "do_not_contact": do_not_contact,
            "hours_since_last_contact": hours_since_last_contact,
            "pre_due_reminder_sent": bool(RNG.choice([0, 1], p=[0.6, 0.4])) if due_offset_days >= -3 else True,
        })

    df = pd.DataFrame(rows).sample(frac=1, random_state=41).reset_index(drop=True)

    out_dir = Path(__file__).parent / "data"
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / "ptp_records.csv"
    df.to_csv(out_path, index=False)

    print(f"Generated {len(df)} PTP records -> {out_path}")
    print(f"Reference date (evaluation 'today'): {REFERENCE_DATE.date().isoformat()}")
    print(f"Total promised amount: Rs {df['promised_amount'].sum():,.2f}")
    print(f"do_not_contact flagged: {df['do_not_contact'].sum()}")


if __name__ == "__main__":
    main()
