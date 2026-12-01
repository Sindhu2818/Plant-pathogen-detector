"""
PlantSense FastAPI ML + Gemini Chatbot Server (BME688 + SCD30)
==============================================================
Run from `ml/ml_pipeline`:
    uvicorn server:app --reload --port 8000

Vite dev server proxies `/api` -> `http://127.0.0.1:8000`.
"""
from __future__ import annotations

import json
import sys
import threading
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import (
    FEATURE_COLS_FILE,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    INCOMING_DIR,
    ISOLATION_FOREST_MODEL,
    QUALITY_REPORT_JSON,
    TRAINING_REPORT_JSON,
    TRAINING_STATS_FILE,
)

app = FastAPI(title="PlantSense ML & Pathogen API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_lock = threading.Lock()
_monitor = None
_spike_analyzer = None
_ai = None
_job: dict[str, Any] = {
    "status": "idle",
    "message": "Ready.",
    "started_at": None,
    "finished_at": None,
    "error": None,
    "last_ingest": None,
}


class InferRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    reading: dict[str, Any]
    force_diagnose: bool = False


class BatchScoreRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    include_diagnosis: bool = True


class IngestRowsRequest(BaseModel):
    name: str = "live_session"
    rows: list[dict[str, Any]] = Field(default_factory=list)
    retrain: bool = True


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    context: str | None = None


def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_monitor():
    global _monitor
    if _monitor is not None:
        return _monitor
    if not ISOLATION_FOREST_MODEL.exists():
        return None
    from inference import PlantHealthMonitor
    _monitor = PlantHealthMonitor()
    return _monitor


def get_spike_analyzer():
    global _spike_analyzer
    if _spike_analyzer is None:
        from spike_analyzer import SpikeAnalyzer
        _spike_analyzer = SpikeAnalyzer()
    return _spike_analyzer


def reload_monitor() -> None:
    global _monitor, _spike_analyzer
    _monitor = None
    _spike_analyzer = None
    get_monitor()


def get_ai():
    global _ai
    if _ai is None:
        from ai_integration import PlantDiagnosisAI
        _ai = PlantDiagnosisAI(provider="gemini")
    return _ai


def incoming_files() -> list[dict]:
    if not INCOMING_DIR.exists():
        return []
    out = []
    for p in sorted(INCOMING_DIR.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True):
        out.append(
            {
                "name": p.name,
                "bytes": p.stat().st_size,
                "modified": datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat(),
            }
        )
    return out


def build_summary() -> dict:
    report = _load_json(TRAINING_REPORT_JSON) or {}
    quality = _load_json(QUALITY_REPORT_JSON) or {}
    stats: dict = {}
    if TRAINING_STATS_FILE.exists():
        try:
            import joblib
            loaded = joblib.load(TRAINING_STATS_FILE)
            if isinstance(loaded, dict):
                stats = loaded
        except Exception:
            pass

    n_features = report.get("n_features") or stats.get("n_features")
    if n_features is None and FEATURE_COLS_FILE.exists():
        try:
            import joblib
            n_features = len(joblib.load(FEATURE_COLS_FILE))
        except Exception:
            n_features = None

    trained = ISOLATION_FOREST_MODEL.exists()
    return {
        "server": "ok",
        "model_ready": trained,
        "gemini_configured": bool(GEMINI_API_KEY),
        "gemini_model": GEMINI_MODEL,
        "job": dict(_job),
        "incoming": incoming_files()[:20],
        "incoming_count": len(incoming_files()),
        "training": {
            "trained_at": report.get("trained_at"),
            "algorithm": report.get("algorithm")
            or "Isolation Forest (BME688 10-Step E-Nose + SCD30 + Microclimate)",
            "how_it_is_trained": report.get("how_it_is_trained"),
            "how_it_is_used": report.get("how_it_is_used"),
            "n_samples": report.get("n_samples") or stats.get("n_samples"),
            "n_features": n_features,
            "contamination": report.get("contamination") or 0.02,
            "n_estimators": report.get("n_estimators") or 300,
            "if_score_mean": report.get("if_score_mean") or stats.get("if_score_mean"),
            "if_score_std": report.get("if_score_std") or stats.get("if_score_std"),
            "if_anomaly_count": report.get("if_anomaly_count") or stats.get("if_anomaly_count"),
            "alert_thresholds": report.get("alert_thresholds") or stats.get("alert_thresholds"),
            "top_features": report.get("top_features") or stats.get("top_features") or [],
        },
        "data_quality": {
            "rows_kept": quality.get("rows_kept"),
            "episodes": quality.get("episodes"),
            "total_observed_hours": quality.get("total_observed_hours"),
            "bme688_clean_pct": quality.get("bme688_clean_pct"),
            "scd30_present_in_corpus": quality.get("scd30_present_in_corpus"),
            "sources": quality.get("sources"),
        },
    }


def _run_retrain(reason: str) -> None:
    global _job
    with _lock:
        if _job["status"] == "running":
            _job["message"] = f"Retrain already running; queued {reason}."
            return
        _job = {
            "status": "running",
            "message": f"Retraining Isolation Forest on combined corpus ({reason})…",
            "started_at": datetime.now(timezone.utc).isoformat(),
            "finished_at": None,
            "error": None,
            "last_ingest": reason,
        }

    try:
        from preprocess import preprocess_pipeline
        from features import feature_engineering_pipeline
        from train_anomaly import train_pipeline

        preprocess_pipeline()
        feature_engineering_pipeline()
        train_pipeline()
        reload_monitor()
        with _lock:
            _job["status"] = "complete"
            _job["message"] = "Retrain complete. Isolation Forest reloaded."
            _job["finished_at"] = datetime.now(timezone.utc).isoformat()
    except Exception as exc:
        traceback.print_exc()
        with _lock:
            _job["status"] = "error"
            _job["message"] = f"Retrain failed: {exc}"
            _job["error"] = traceback.format_exc()[-2000:]
            _job["finished_at"] = datetime.now(timezone.utc).isoformat()


def schedule_retrain(reason: str) -> None:
    threading.Thread(target=_run_retrain, args=(reason,), daemon=True).start()


@app.get("/api/ml/health")
def health():
    return {
        "ok": True,
        "model_ready": ISOLATION_FOREST_MODEL.exists(),
        "gemini_configured": bool(GEMINI_API_KEY),
    }


@app.get("/api/ml/status")
def status():
    return build_summary()


@app.post("/api/ml/infer")
def infer(req: InferRequest):
    monitor = get_monitor()
    if monitor is None:
        raise HTTPException(status_code=503, detail="Model not trained yet.")
    return monitor.process_reading(req.reading, force_diagnose=req.force_diagnose)


@app.post("/api/ml/score-batch")
def score_batch(req: BatchScoreRequest):
    monitor = get_monitor()
    if monitor is None:
        raise HTTPException(status_code=503, detail="Model not trained yet.")
    if not req.rows:
        raise HTTPException(status_code=400, detail="No rows provided for batch scoring.")
    return monitor.score_batch_rows(req.rows, include_diagnosis=req.include_diagnosis)


@app.post("/api/ml/ingest")
async def ingest_csv(
    file: UploadFile = File(...),
    name: str = Form("imported_csv"),
    retrain: bool = Form(True),
):
    from ingest import dataframe_from_csv_bytes, save_incoming

    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file")
    try:
        df = dataframe_from_csv_bytes(raw)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse CSV: {exc}") from exc
    if len(df) == 0:
        raise HTTPException(status_code=400, detail="CSV had no usable sensor rows")

    label = name or file.filename or "imported_csv"
    path = save_incoming(df, label)
    if retrain:
        schedule_retrain(f"csv:{path.name} ({len(df)} rows)")
    return {
        "ok": True,
        "rows": int(len(df)),
        "saved_as": path.name,
        "retrain": retrain,
        "job": dict(_job),
    }


@app.post("/api/ml/ingest-rows")
def ingest_rows(req: IngestRowsRequest):
    from ingest import dataframe_from_rows, save_incoming

    if not req.rows:
        raise HTTPException(status_code=400, detail="No rows to ingest")
    try:
        df = dataframe_from_rows(req.rows)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse rows: {exc}") from exc
    if len(df) == 0:
        raise HTTPException(status_code=400, detail="Rows had no usable sensor values")

    path = save_incoming(df, req.name)
    if req.retrain:
        schedule_retrain(f"session:{path.name} ({len(df)} rows)")
    return {
        "ok": True,
        "rows": int(len(df)),
        "saved_as": path.name,
        "retrain": req.retrain,
        "job": dict(_job),
    }


@app.post("/api/ml/retrain")
def retrain():
    schedule_retrain("manual")
    return {"ok": True, "job": dict(_job)}


class SpikeDatasetRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    max_events: int = 40


@app.post("/api/ml/analyze-spikes")
def analyze_spikes(req: SpikeDatasetRequest):
    analyzer = get_spike_analyzer()
    return analyzer.analyze_dataset(req.rows, max_events=req.max_events)


@app.post("/api/ml/live-check")
def live_check(req: SpikeDatasetRequest):
    analyzer = get_spike_analyzer()
    return analyzer.check_live_window(req.rows)


@app.post("/api/chat")
def chat(req: ChatRequest):
    ai = get_ai()
    reply = ai.chat(
        [m.model_dump() for m in req.messages],
        extra_context=req.context or "",
    )
    return {
        "reply": reply,
        "gemini_configured": bool(GEMINI_API_KEY),
        "model": GEMINI_MODEL,
    }
