from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from backend.app.schemas.schemas import (
    AdminPinVerifyRequest,
    PublicPolicyResponse,
    SystemSettings,
)
from src.security.biometric_crypto import BiometricCipher

router = APIRouter(prefix="/api/system", tags=["System Management & Settings"])

VALID_AUTH_MODES = ("FACE_ONLY", "VOICE_ONLY", "DUAL")
VALID_LIVENESS_MODES = ("PASSIVE_ONLY", "PASSIVE_AND_MOTION", "BLINK_OR_HEAD_TURN")


def get_system():
    from backend.app.main import app_state
    return (
        app_state.door_service,
        app_state.user_repo,
        app_state.log_repo,
        app_state.config,
        app_state.multimodal_auth,
    )


@router.get("/stats")
async def get_system_stats(system=Depends(get_system)):
    """Returns aggregated high-level statistics for the security dashboard."""
    door_svc, user_repo, log_repo, _, multimodal_auth = system
    users = user_repo.get_all_users()
    active_users = sum(1 for u in users if u.is_active)

    logs = log_repo.get_recent_logs(limit=500)
    granted = sum(1 for l in logs if l.decision == "GRANTED")
    denied = sum(1 for l in logs if l.decision == "DENIED")

    hw = door_svc.get_hardware_status()
    policy = multimodal_auth.get_policy()

    return {
        "total_users": len(users),
        "active_users": active_users,
        "granted_attempts": granted,
        "denied_attempts": denied,
        "door_state": hw["door_state"],
        "hardware_connected": hw["connected"],
        "hardware_is_mock": hw["is_mock"],
        "lockout_active": hw["lockout_active"],
        "lockout_remaining_seconds": hw["lockout_remaining_seconds"],
        "auth_mode": policy["auth_mode"],
        "liveness_required": policy["liveness_required"],
        "face_engine_available": policy["face_engine_available"],
        "liveness_engine_available": policy["liveness_engine_available"],
    }


@router.get("/public-policy", response_model=PublicPolicyResponse)
async def get_public_policy(system=Depends(get_system)):
    """Returns active security authentication policy without privileged secrets."""
    _, _, _, _, multimodal_auth = system
    return PublicPolicyResponse(**multimodal_auth.get_policy())


@router.post("/verify-admin-pin")
async def verify_admin_pin(body: AdminPinVerifyRequest, system=Depends(get_system)):
    """Verifies optional Admin PIN before allowing sensitive settings edits."""
    _, _, _, cfg, _ = system
    sec = cfg.get("security") or {}
    if not sec.get("admin_pin_enabled", False):
        return {"verified": True, "admin_pin_enabled": False}

    expected_hash = sec.get("admin_pin_hash", "")
    verified = bool(expected_hash) and BiometricCipher.hash_pin(body.pin) == expected_hash
    return {"verified": verified, "admin_pin_enabled": True}


@router.get("/settings", response_model=SystemSettings)
async def get_system_settings(system=Depends(get_system)):
    """Returns active thresholds and configuration values."""
    _, _, _, cfg, _ = system
    hw = cfg.get("hardware") or {}
    rec = cfg.get("recognition") or {}
    aud = cfg.get("audio") or {}
    sec = cfg.get("security") or {}

    return SystemSettings(
        com_port=hw.get("com_port", "AUTO"),
        baud_rate=hw.get("baud_rate", 115200),
        timeout_seconds=hw.get("timeout_seconds", 2.0),
        auto_reconnect=hw.get("auto_reconnect", True),
        auto_lock_duration_ms=hw.get("auto_lock_duration_ms", 5000),
        servo_locked_angle=hw.get("servo_locked_angle", 10),
        servo_unlocked_angle=hw.get("servo_unlocked_angle", 90),
        similarity_threshold=rec.get("similarity_threshold", 0.70),
        confidence_threshold=rec.get("confidence_threshold", 0.60),
        vad_energy_threshold=aud.get("vad_energy_threshold", 0.008),
        min_speech_duration_ms=aud.get("vad_min_speech_duration_ms", 300),
        auth_mode=sec.get("auth_mode", "VOICE_ONLY"),
        face_similarity_threshold=rec.get("face_similarity_threshold", 0.42),
        liveness_required=sec.get("liveness_required", True),
        liveness_challenge_mode=sec.get("liveness_challenge_mode", "PASSIVE_AND_MOTION"),
        voice_anti_replay_enabled=sec.get("voice_anti_replay_enabled", True),
        voice_challenge_phrase=sec.get("voice_challenge_phrase", "OPEN THE DOOR"),
        max_attempts=sec.get("max_attempts", 5),
        lockout_duration_seconds=sec.get("lockout_duration_seconds", 30),
        auth_session_timeout_seconds=sec.get("auth_session_timeout_seconds", 25),
        preferred_camera_id=sec.get("preferred_camera_id", "default"),
        preferred_mic_id=sec.get("preferred_mic_id", "default"),
        admin_pin_enabled=bool(sec.get("admin_pin_enabled", False)),
    )


@router.put("/settings", response_model=SystemSettings)
async def update_system_settings(
    body: SystemSettings,
    x_admin_pin: Optional[str] = Header(None, alias="X-Admin-Pin"),
    system=Depends(get_system),
):
    """Updates operational thresholds and security policy, persisting to config/settings.json."""
    door_svc, _, _, cfg, multimodal_auth = system
    sec = cfg.get("security") or {}

    # Server-side Admin PIN guard
    if sec.get("admin_pin_enabled", False):
        provided_pin = x_admin_pin or body.admin_pin or ""
        expected_hash = sec.get("admin_pin_hash", "")
        if not expected_hash or BiometricCipher.hash_pin(provided_pin) != expected_hash:
            raise HTTPException(
                status_code=403,
                detail="Valid Admin PIN required to modify security policy or thresholds.",
            )

    auth_mode = body.auth_mode.upper().strip()
    if auth_mode not in VALID_AUTH_MODES:
        raise HTTPException(status_code=400, detail=f"Invalid auth_mode '{body.auth_mode}'.")

    liveness_mode = body.liveness_challenge_mode.upper().strip()
    if liveness_mode not in VALID_LIVENESS_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid liveness_challenge_mode '{body.liveness_challenge_mode}'.",
        )

    if not (0.20 <= body.similarity_threshold <= 0.98):
        raise HTTPException(status_code=400, detail="similarity_threshold must be between 0.20 and 0.98.")
    if not (0.20 <= body.face_similarity_threshold <= 0.90):
        raise HTTPException(status_code=400, detail="face_similarity_threshold must be between 0.20 and 0.90.")
    if not (0.10 <= body.confidence_threshold <= 0.99):
        raise HTTPException(status_code=400, detail="confidence_threshold must be between 0.10 and 0.99.")
    if not (1 <= body.max_attempts <= 20):
        raise HTTPException(status_code=400, detail="max_attempts must be between 1 and 20.")
    if not (5 <= body.lockout_duration_seconds <= 3600):
        raise HTTPException(status_code=400, detail="lockout_duration_seconds must be between 5 and 3600.")
    if not (5 <= body.auth_session_timeout_seconds <= 120):
        raise HTTPException(status_code=400, detail="auth_session_timeout_seconds must be between 5 and 120.")

    challenge_phrase = " ".join(body.voice_challenge_phrase.upper().split())
    if len(challenge_phrase) < 2:
        raise HTTPException(status_code=400, detail="voice_challenge_phrase cannot be empty.")

    # Handle Admin PIN update / toggle
    if body.new_admin_pin is not None and body.new_admin_pin.strip():
        if len(body.new_admin_pin.strip()) < 4:
            raise HTTPException(status_code=400, detail="Admin PIN must be at least 4 characters.")
        cfg.set("security", "admin_pin_hash", BiometricCipher.hash_pin(body.new_admin_pin.strip()))

    if body.admin_pin_enabled and not (
        (body.new_admin_pin and len(body.new_admin_pin.strip()) >= 4)
        or (cfg.get("security") or {}).get("admin_pin_hash")
    ):
        raise HTTPException(status_code=400, detail="Provide a 4+ character PIN to enable Admin PIN lock.")

    cfg.set("hardware", "com_port", body.com_port)
    cfg.set("hardware", "baud_rate", body.baud_rate)
    cfg.set("hardware", "auto_lock_duration_ms", body.auto_lock_duration_ms)
    cfg.set("hardware", "servo_locked_angle", body.servo_locked_angle)
    cfg.set("hardware", "servo_unlocked_angle", body.servo_unlocked_angle)

    cfg.set("recognition", "similarity_threshold", body.similarity_threshold)
    cfg.set("recognition", "confidence_threshold", body.confidence_threshold)
    cfg.set("recognition", "face_similarity_threshold", body.face_similarity_threshold)

    cfg.set("audio", "vad_energy_threshold", body.vad_energy_threshold)
    cfg.set("audio", "vad_min_speech_duration_ms", body.min_speech_duration_ms)

    cfg.set("security", "auth_mode", auth_mode)
    cfg.set("security", "face_enabled", auth_mode in ("FACE_ONLY", "DUAL"))
    cfg.set("security", "voice_enabled", auth_mode in ("VOICE_ONLY", "DUAL"))
    cfg.set("security", "liveness_required", body.liveness_required)
    cfg.set("security", "liveness_challenge_mode", liveness_mode)
    cfg.set("security", "voice_anti_replay_enabled", body.voice_anti_replay_enabled)
    cfg.set("security", "voice_challenge_phrase", challenge_phrase)
    cfg.set("security", "max_attempts", body.max_attempts)
    cfg.set("security", "lockout_duration_seconds", body.lockout_duration_seconds)
    cfg.set("security", "auth_session_timeout_seconds", body.auth_session_timeout_seconds)
    cfg.set("security", "preferred_camera_id", body.preferred_camera_id)
    cfg.set("security", "preferred_mic_id", body.preferred_mic_id)
    cfg.set("security", "admin_pin_enabled", body.admin_pin_enabled)

    # Apply live to services
    door_svc._similarity_threshold = body.similarity_threshold
    door_svc._confidence_threshold = body.confidence_threshold
    door_svc._auto_lock_duration = body.auto_lock_duration_ms / 1000.0
    multimodal_auth.sync_policy_from_config()

    return await get_system_settings(system)
