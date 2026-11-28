from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


# --- User Models ---
class UserBase(BaseModel):
    full_name: str
    student_id: str


class UserCreate(UserBase):
    pass


class UserResponse(UserBase):
    user_id: str
    status: str
    sample_count: int
    has_voice: bool = False
    has_face: bool = False
    face_sample_count: int = 0
    face_enrolled_at: Optional[str] = None
    photo_path: Optional[str] = None
    photo_url: Optional[str] = None
    enrolled_at: str
    last_accessed_at: Optional[str] = None


class UserStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(ACTIVE|DISABLED)$")


# --- Enrollment Models ---
class EnrollmentSessionStart(BaseModel):
    full_name: str
    student_id: str
    target_samples: int = Field(default=5, ge=0, le=1000)
    replace_existing: bool = False


class SampleSlotInfo(BaseModel):
    slot_index: int
    is_valid: bool
    status: str  # PENDING, RECORDED, VALIDATED, ERROR
    duration_sec: Optional[float] = None
    snr_db: Optional[float] = None
    rms_energy: Optional[float] = None
    asr_command: Optional[str] = None
    asr_confidence: Optional[float] = None
    error_message: Optional[str] = None
    audio_url: Optional[str] = None
    created_at: Optional[str] = None


class EnrollmentSessionResponse(BaseModel):
    session_id: str
    full_name: str
    student_id: str
    target_samples: int = 5
    collected_count: int
    is_ready_to_finalize: bool
    samples: List[SampleSlotInfo]
    photo_attached: bool
    face_attached: bool = False
    face_sample_count: int = 0


class EnrollmentFinalizeResponse(BaseModel):
    success: bool
    user: Optional[UserResponse] = None
    mean_consistency: float
    message: str


# --- Access / Verification Models ---
class AuthSessionStartResponse(BaseModel):
    session_id: str
    auth_mode: str
    challenge_phrase: str
    liveness_required: bool
    liveness_challenge_mode: str
    expires_in_seconds: int


class VerificationResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    access_granted: bool
    granted: bool = False
    auth_granted: bool = False
    decision: str  # GRANTED, DENIED, LOCKED_OUT, VOICE_STEP_VERIFIED, FACE_STEP_VERIFIED
    reason_code: Optional[str] = None
    auth_mode: str = "VOICE_ONLY"
    session_id: Optional[str] = None
    next_step: str = "NONE"
    speaker_name: str = "UNKNOWN USER"
    student_id: Optional[str] = None
    user_id: Optional[str] = None
    photo_url: Optional[str] = None
    recognized_command: str = "NONE"
    command_confidence: float = 0.0
    asr_confidence: float = 0.0
    similarity_score: float = 0.0
    similarity_threshold: float = 0.0
    threshold_used: float = 0.0
    face_result: str = "NOT_EVALUATED"
    voice_result: str = "NOT_EVALUATED"
    liveness_status: str = "NOT_EVALUATED"
    liveness_details: Optional[Dict[str, Any]] = None
    command_sent: bool = False
    hardware_ack: str = "NONE"
    hardware_acknowledged: bool = False
    door_state: str = "LOCKED"
    is_simulated: bool = False
    lockout_remaining_seconds: Optional[float] = None
    remaining_lockout_seconds: float = 0.0
    message: str = ""
    reason: Optional[str] = None
    detail: Optional[str] = None
    stage: Optional[str] = None


# --- Hardware & System Models ---
class HardwareStatusResponse(BaseModel):
    connected: bool
    is_mock: bool
    com_port: str
    baud_rate: int
    door_state: str  # LOCKED, UNLOCKED, OPENING, CLOSING
    auto_lock_countdown: Optional[float] = None
    lockout_active: bool
    lockout_remaining_seconds: float
    failed_attempts: int


class HardwareCommandRequest(BaseModel):
    command: str = Field(..., pattern="^(OPEN|CLOSE|UNLOCK|LOCK|PING|STATUS|TEST)$")


class AdminPinVerifyRequest(BaseModel):
    pin: str


class PublicPolicyResponse(BaseModel):
    auth_mode: str
    face_enabled: bool
    voice_enabled: bool
    liveness_required: bool
    liveness_challenge_mode: str
    voice_anti_replay_enabled: bool
    voice_challenge_phrase: str
    max_attempts: int
    lockout_duration_seconds: int
    auth_session_timeout_seconds: int
    face_similarity_threshold: float
    similarity_threshold: float
    confidence_threshold: float
    preferred_camera_id: str
    preferred_mic_id: str
    admin_pin_enabled: bool
    face_engine_available: bool
    liveness_engine_available: bool
    liveness_limitations_notice: str


class SystemSettings(BaseModel):
    com_port: str = "AUTO"
    baud_rate: int = 115200
    timeout_seconds: float = 2.0
    auto_reconnect: bool = True
    auto_lock_duration_ms: int = 5000
    servo_locked_angle: int = 10
    servo_unlocked_angle: int = 90
    similarity_threshold: float = 0.70
    confidence_threshold: float = 0.60
    vad_energy_threshold: float = 0.008
    min_speech_duration_ms: int = 300
    # Multimodal Security Settings
    auth_mode: str = "VOICE_ONLY"
    face_similarity_threshold: float = 0.42
    liveness_required: bool = True
    liveness_challenge_mode: str = "PASSIVE_AND_MOTION"
    voice_anti_replay_enabled: bool = True
    voice_challenge_phrase: str = "OPEN THE DOOR"
    max_attempts: int = 5
    lockout_duration_seconds: int = 30
    auth_session_timeout_seconds: int = 25
    preferred_camera_id: str = "default"
    preferred_mic_id: str = "default"
    admin_pin_enabled: bool = False
    admin_pin: Optional[str] = None
    new_admin_pin: Optional[str] = None


# --- Access Log Models ---
class AccessLogItem(BaseModel):
    log_id: int
    timestamp: str
    user_id: Optional[str] = None
    speaker_name: str
    student_id: Optional[str] = None
    command: str
    similarity_score: float
    decision: str
    arduino_ack: Optional[str] = None
    event_category: str
    result_detail: Optional[str] = None
    photo_url: Optional[str] = None
    auth_mode: str = "VOICE_ONLY"
    face_result: str = "N/A"
    voice_result: str = "N/A"
    liveness_status: str = "N/A"
    session_id: Optional[str] = None


class AccessLogsResponse(BaseModel):
    total: int
    logs: List[AccessLogItem]


# --- WebSocket Event Model ---
class WebSocketEvent(BaseModel):
    event: str
    timestamp: str
    data: Dict[str, Any]
