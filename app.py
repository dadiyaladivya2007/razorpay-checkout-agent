"""
app.py
--------
FastAPI service exposing the promise-to-pay tracker.

Run:
    uvicorn app:app --reload --port 8000

Endpoints:
    POST /run-ptp-batch   -- runs the tracker over the batch, returns the summary
    GET  /decisions        -- per-record decision log from the last run
    GET  /health
"""

import pandas as pd
from fastapi import FastAPI, HTTPException

from ptp_agent import PTPTracker, REPORTS_DIR

app = FastAPI(title="Razorpay Buildathon — Promise-to-Pay Tracker", version="0.1.0")
tracker = PTPTracker()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/run-ptp-batch")
def run_ptp_batch():
    try:
        summary, decisions = tracker.run_batch()
    except FileNotFoundError as e:
        raise HTTPException(status_code=400, detail=f"Source data not found: {e}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return summary


@app.get("/decisions")
def get_decisions(status: str | None = None, action: str | None = None, limit: int = 100):
    path = REPORTS_DIR / "decisions.csv"
    if not path.exists():
        raise HTTPException(status_code=404, detail="No batch run yet. POST /run-ptp-batch first.")
    df = pd.read_csv(path)
    if status:
        df = df[df["status"] == status]
    if action:
        df = df[df["action"] == action]
    return {"count": len(df), "decisions": df.head(limit).to_dict(orient="records")}
