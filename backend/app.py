"""FieldEcho FastAPI server: Drone bridge, TFLite inference, Telegram alerts, and Mobile UI."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.drone_service import DroneService
from backend.model_service import RiceDiseaseModelService
from backend.telegram_service import TelegramAlertService

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")
REACT_DIST_DIR = ROOT_DIR / "mobile" / "frontend" / "dist"
WEB_DIR = ROOT_DIR / "mobile" / "web"
DEFAULT_CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.60"))

_shutdown_event = asyncio.Event()
_app_loop: asyncio.AbstractEventLoop | None = None


def trigger_shutdown() -> None:
    """Signal long-lived streaming endpoints to exit before uvicorn waits for graceful shutdown."""
    if _app_loop is not None and not _app_loop.is_closed():
        _app_loop.call_soon_threadsafe(_shutdown_event.set)
    else:
        _shutdown_event.set()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _app_loop
    _app_loop = asyncio.get_running_loop()
    _shutdown_event.clear()
    yield
    _shutdown_event.set()


app = FastAPI(
    title="FieldEcho Drone & Rice Leaf Disease System",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

model_service = RiceDiseaseModelService()
drone_service = DroneService()
telegram_service = TelegramAlertService()

# Store last analyzed cropped bytes for one-tap Telegram alert
_last_analysis_lock_bytes: bytes | None = None
_last_analysis_meta: dict[str, Any] | None = None


class DroneConfigRequest(BaseModel):
    mode: str = "demo"
    preset: str = "e88_wifi_uav"
    ip: str | None = None
    udp_port: int | None = None
    rtsp_url: str | None = None


class DroneProbeRequest(BaseModel):
    ip: str = "192.168.1.1"
    udp_port: int = 8800
    rtsp_url: str = "rtsp://192.168.1.1:7070/webcam"


class DroneControlRequest(BaseModel):
    roll: float = 0.0
    pitch: float = 0.0
    throttle: float = 0.0
    yaw: float = 0.0


class DroneCommandRequest(BaseModel):
    action: str


class AnalyzeCurrentRequest(BaseModel):
    crop: dict[str, float] | None = None
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD
    auto_alert: bool = False
    note: str = ""


class TelegramConfigRequest(BaseModel):
    bot_token: str | None = None
    chat_id: str | None = None
    auto_alert: bool | None = None
    min_confidence: float | None = None


class TelegramSendRequest(BaseModel):
    note: str = ""


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "model_loaded": True,
        "labels": model_service.labels,
        "drone_mode": drone_service.telemetry.mode,
    }


# ── Drone Endpoints ──────────────────────────────────────────────────────────

@app.get("/api/drone/status")
def drone_status() -> dict[str, Any]:
    return drone_service.get_status()


@app.get("/api/drone/samples")
def drone_samples() -> dict[str, Any]:
    return {"samples": drone_service.get_demo_samples()}


@app.post("/api/drone/sample/{sample_id}")
def select_demo_sample(sample_id: str) -> dict[str, Any]:
    if not drone_service.select_demo_sample(sample_id):
        raise HTTPException(status_code=404, detail="Sample not found")
    return drone_service.get_status()


@app.post("/api/drone/upload-frame")
async def upload_frame_to_feed(file: UploadFile = File(...)) -> dict[str, Any]:
    data = await file.read()
    drone_service.set_uploaded_frame(data, source_name=f"Camera/Upload: {file.filename or 'photo'}")
    return drone_service.get_status()


@app.post("/api/drone/probe")
def probe_drone(req: DroneProbeRequest) -> dict[str, Any]:
    return drone_service.probe_connection(req.ip, req.udp_port, req.rtsp_url)


@app.post("/api/drone/config")
def configure_drone(req: DroneConfigRequest) -> dict[str, Any]:
    return drone_service.configure_live(
        mode=req.mode,
        preset=req.preset,
        ip=req.ip,
        udp_port=req.udp_port,
        rtsp_url=req.rtsp_url,
    )


@app.post("/api/drone/control")
def control_drone(req: DroneControlRequest) -> dict[str, str]:
    drone_service.set_controls(req.roll, req.pitch, req.throttle, req.yaw)
    return {"status": "ok"}


@app.post("/api/drone/command")
def command_drone(req: DroneCommandRequest) -> dict[str, Any]:
    return drone_service.send_command(req.action)


@app.get("/api/drone/snapshot")
def drone_snapshot() -> Response:
    jpg = drone_service.get_latest_frame()
    return Response(content=jpg, media_type="image/jpeg")


@app.get("/api/drone/stream")
async def drone_stream(request: Request) -> StreamingResponse:
    async def frame_generator():
        try:
            while not _shutdown_event.is_set() and not await request.is_disconnected():
                jpg = await asyncio.to_thread(drone_service.get_latest_frame)
                if jpg:
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                    )
                try:
                    await asyncio.wait_for(_shutdown_event.wait(), timeout=0.07)
                    break
                except asyncio.TimeoutError:
                    pass
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


# ── Disease Analysis Endpoints ───────────────────────────────────────────────

def _run_analysis_and_store(
    image_bytes: bytes,
    crop: dict[str, float] | None,
    confidence_threshold: float,
    auto_alert: bool,
    note: str,
) -> dict[str, Any]:
    global _last_analysis_lock_bytes, _last_analysis_meta
    result = model_service.predict(
        image_bytes=image_bytes,
        crop=crop,
        confidence_threshold=confidence_threshold,
    )
    cropped_bytes = result.pop("cropped_bytes")
    _last_analysis_lock_bytes = cropped_bytes
    _last_analysis_meta = result

    telegram_result = None
    if auto_alert and not result["is_uncertain"] and result["top_label"] != "normal":
        telegram_result = telegram_service.send_alert(
            image_bytes=cropped_bytes,
            label=result["top_label"],
            confidence=result["top_confidence"],
            is_uncertain=result["is_uncertain"],
            advisory=result["advisory"],
            note=note,
            advisory_kh=result.get("advisory_kh"),
        )
    result["telegram"] = telegram_result
    return result


@app.post("/api/analyze/current")
def analyze_current_frame(req: AnalyzeCurrentRequest) -> dict[str, Any]:
    jpg = drone_service.get_latest_frame()
    if not jpg:
        raise HTTPException(status_code=503, detail="No camera frame available yet.")
    return _run_analysis_and_store(
        image_bytes=jpg,
        crop=req.crop,
        confidence_threshold=req.confidence_threshold,
        auto_alert=req.auto_alert,
        note=req.note,
    )


@app.post("/api/analyze/upload")
async def analyze_uploaded_image(
    file: UploadFile = File(...),
    crop: str | None = Form(None),
    confidence_threshold: float = Form(DEFAULT_CONFIDENCE_THRESHOLD),
    auto_alert: bool = Form(False),
    note: str = Form(""),
) -> dict[str, Any]:
    data = await file.read()
    crop_dict = json.loads(crop) if crop else None
    return _run_analysis_and_store(
        image_bytes=data,
        crop=crop_dict,
        confidence_threshold=confidence_threshold,
        auto_alert=auto_alert,
        note=note,
    )


# ── Telegram Endpoints ───────────────────────────────────────────────────────

@app.get("/api/telegram/config")
def get_telegram_config() -> dict[str, Any]:
    return telegram_service.get_public_config()


@app.post("/api/telegram/config")
def save_telegram_config(req: TelegramConfigRequest) -> dict[str, Any]:
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    return telegram_service.save_config(updates)


@app.post("/api/telegram/test")
def test_telegram() -> dict[str, Any]:
    return telegram_service.test_connection()


@app.post("/api/telegram/send-last")
def send_last_to_telegram(req: TelegramSendRequest) -> dict[str, Any]:
    if not _last_analysis_lock_bytes or not _last_analysis_meta:
        raise HTTPException(status_code=400, detail="Run a leaf disease analysis first.")
    return telegram_service.send_alert(
        image_bytes=_last_analysis_lock_bytes,
        label=_last_analysis_meta["top_label"],
        confidence=_last_analysis_meta["top_confidence"],
        is_uncertain=_last_analysis_meta["is_uncertain"],
        advisory=_last_analysis_meta["advisory"],
        note=req.note,
        advisory_kh=_last_analysis_meta.get("advisory_kh"),
    )


@app.post("/api/telegram/flush")
def flush_telegram_queue() -> dict[str, Any]:
    return telegram_service.flush_queue()


# ── Static Mobile-First Dashboard (React build preferred, fallback to web/) ──

if (REACT_DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(REACT_DIST_DIR / "assets")), name="assets")
elif WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    react_index = REACT_DIST_DIR / "index.html"
    if react_index.exists():
        return FileResponse(str(react_index))
    return FileResponse(str(WEB_DIR / "index.html"))
