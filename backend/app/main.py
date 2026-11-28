import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import ConfigManager
from backend.app.api import (
    auth_routes,
    enrollment_routes,
    hardware_routes,
    history_routes,
    system_routes,
    user_routes
)
from backend.app.services.door_service import DoorService
from backend.app.services.enrollment_service import EnrollmentService
from backend.app.services.face_enrollment_service import FaceEnrollmentService
from backend.app.services.multimodal_auth_service import MultimodalAuthService
from backend.app.websocket.connection_manager import ws_manager

from src.database.access_logs import AccessLogRepository
from src.database.database import DatabaseManager
from src.database.user_repository import UserRepository
from src.hardware.arduino_controller import ArduinoDoorController
from src.hardware.serial_manager import SerialManager
from src.recognition.face_liveness import FaceLivenessAnalyzer
from src.recognition.face_recognition import FaceRecognitionEngine
from src.recognition.speaker_verification import SpeakerVerificationEngine
from src.recognition.speech_recognition import OfflineSpeechRecognizer
from src.recognition.voice_anti_replay import VoiceAntiReplayGuard
from src.security.lockout_manager import SecurityLockoutManager
from src.users.profile_image_manager import ProfileImageManager
from src.authentication.user_manager import UserManager

logger = logging.getLogger("VoiceDoorBackend")

class AppState:
    """Holds global singletons for database, AI models, hardware, and services."""
    def __init__(self):
        self.config = ConfigManager()
        
        # Database & Repositories
        db_path = self.config.get("database", "db_path", "data/voice_door.db")
        self.db_manager = DatabaseManager(db_path)
        self.user_repo = UserRepository(self.db_manager)
        self.log_repo = AccessLogRepository(self.db_manager)
        self.image_manager = ProfileImageManager("data/users")
        self.user_manager = UserManager(self.user_repo, self.image_manager)
        self.lockout_manager = SecurityLockoutManager(self.db_manager, lockout_duration=30.0)

        # AI Models
        rec_cfg = self.config.get("recognition")
        self.speech_recognizer = OfflineSpeechRecognizer(
            model_path=rec_cfg.get("vosk_model_path", "models/vosk/vosk-model-small-en-us-0.15")
        )
        self.verification_engine = SpeakerVerificationEngine(
            model_dir=rec_cfg.get("ecapa_model_dir", "models/ecapa_tdnn")
        )
        face_dir = rec_cfg.get("face_model_dir", "models/face")
        self.face_engine = FaceRecognitionEngine(model_dir=face_dir)
        self.face_liveness = FaceLivenessAnalyzer(
            model_path=str(Path(face_dir) / "face_landmarker.task")
        )
        self.voice_anti_replay = VoiceAntiReplayGuard()

        # Hardware & Controller
        hw_cfg = self.config.get("hardware")
        self.serial_manager = SerialManager(
            port=hw_cfg.get("com_port", "AUTO"),
            baud_rate=hw_cfg.get("baud_rate", 115200),
            timeout=hw_cfg.get("timeout_seconds", 2.0),
            auto_reconnect=hw_cfg.get("auto_reconnect", True),
            allow_mock_fallback=hw_cfg.get("use_mock_when_disconnected", True)
        )
        self.arduino_controller = ArduinoDoorController(self.serial_manager)

        # High-level services
        self.enrollment_service = EnrollmentService(
            self.verification_engine,
            self.speech_recognizer
        )
        self.face_enrollment_service = FaceEnrollmentService(
            self.face_engine,
            self.face_liveness
        )
        self.door_service = DoorService(
            self.config,
            self.user_repo,
            self.log_repo,
            self.lockout_manager,
            self.arduino_controller,
            self.speech_recognizer,
            self.verification_engine
        )
        self.multimodal_auth = MultimodalAuthService(
            config=self.config,
            user_repo=self.user_repo,
            log_repo=self.log_repo,
            lockout_manager=self.lockout_manager,
            arduino_controller=self.arduino_controller,
            speech_recognizer=self.speech_recognizer,
            speaker_verifier=self.verification_engine,
            face_engine=self.face_engine,
            face_liveness=self.face_liveness,
            voice_anti_replay=self.voice_anti_replay,
            door_service=self.door_service,
        )
        self.door_service.multimodal_auth = self.multimodal_auth

app_state = AppState()

async def background_door_watchdog():
    """Periodic background task that monitors lockout and auto-lock countdowns."""
    while True:
        try:
            # Check lockout expiration
            is_locked, rem_sec = app_state.lockout_manager.check_lockout_status()
            
            # Check auto-lock countdown
            rem_auto = app_state.door_service.auto_lock_remaining
            if app_state.door_service.current_state == "UNLOCKED" and rem_auto is not None:
                await ws_manager.broadcast("DOOR_COUNTDOWN_TICK", {
                    "auto_lock_remaining": rem_auto,
                    "door_state": "UNLOCKED"
                })

            await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.debug(f"Watchdog exception: {e}")
            await asyncio.sleep(1.0)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Connect serial to Arduino (or mock)
    logger.info("Initializing Authorized Voice Door FastAPI Backend...")
    app_state.serial_manager.connect()

    # Launch background watchdog
    watchdog_task = asyncio.create_task(background_door_watchdog())

    yield

    # Shutdown
    watchdog_task.cancel()
    app_state.serial_manager.disconnect()
    logger.info("FastAPI Backend shutdown complete.")

app = FastAPI(
    title="Authorized Voice-Controlled Smart Door System API",
    description="Full-stack multimodal biometric access control platform with offline speech recognition and Arduino UNO actuation.",
    version="2.0.0",
    lifespan=lifespan
)

# CORS Middleware (allows browser client from any origin/port on localhost and local LAN)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount REST API Routers
app.include_router(auth_routes.router)
app.include_router(enrollment_routes.router)
app.include_router(user_routes.router)
app.include_router(hardware_routes.router)
app.include_router(history_routes.router)
app.include_router(system_routes.router)

# Real-time WebSocket Endpoint
@app.websocket("/ws/events")
async def websocket_events_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        # Send initial status snapshot upon connection
        init_status = app_state.door_service.get_hardware_status()
        await websocket.send_json({
            "event": "INITIAL_STATUS",
            "data": init_status
        })

        while True:
            # Keep connection open and receive optional client heartbeats / commands
            data = await websocket.receive_text()
            if data == "PING":
                await websocket.send_text("PONG")
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception as e:
        logger.debug(f"WebSocket error: {e}")
        await ws_manager.disconnect(websocket)

from fastapi.responses import FileResponse
from fastapi import HTTPException

# Mount static frontend build if it exists
frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if frontend_dist.exists() and (frontend_dist / "index.html").exists():
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend_assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api" or full_path.startswith("ws"):
            raise HTTPException(status_code=404, detail="Not Found")
        target_file = frontend_dist / full_path
        if full_path and target_file.exists() and target_file.is_file():
            return FileResponse(target_file)
        return FileResponse(frontend_dist / "index.html")
