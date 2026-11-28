from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from backend.app.schemas.schemas import AuthSessionStartResponse, VerificationResult

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def get_auth_context():
    from backend.app.main import app_state
    return app_state.door_service, app_state.multimodal_auth


@router.post("/session/start", response_model=AuthSessionStartResponse)
async def start_auth_session(ctx=Depends(get_auth_context)):
    """Initializes an ephemeral multimodal authentication transaction governed by active server policy."""
    _, multimodal_auth = ctx
    return AuthSessionStartResponse(**multimodal_auth.start_session())


@router.post("/verify-face", response_model=VerificationResult)
async def verify_face_access(
    frames: List[UploadFile] = File(...),
    session_id: Optional[str] = Form(None),
    ctx=Depends(get_auth_context),
):
    """
    Submits multi-frame webcam capture to facial recognition and anti-spoofing liveness pipeline.
    Enforces active server authentication policy (FACE_ONLY or DUAL step 1).
    """
    _, multimodal_auth = ctx
    if not frames:
        raise HTTPException(status_code=400, detail="At least one camera frame must be uploaded.")

    frame_bytes: List[bytes] = []
    for f in frames[:12]:
        raw = await f.read()
        if raw:
            frame_bytes.append(raw)

    if not frame_bytes:
        raise HTTPException(status_code=400, detail="Uploaded camera frames are empty.")

    res = multimodal_auth.verify_face_attempt(frame_bytes, session_id=session_id)
    return VerificationResult(**res)


@router.post("/verify-voice", response_model=VerificationResult)
async def verify_voice_access(
    audio_file: UploadFile = File(...),
    session_id: Optional[str] = Form(None),
    ctx=Depends(get_auth_context),
):
    """
    Submits a recorded voice utterance to the centralized authentication decision engine.
    Enforces server policy (VOICE_ONLY or DUAL step 2 with strict cross-biometric identity matching),
    configurable challenge phrase ASR, speaker verification, and anti-replay protection.
    """
    _, multimodal_auth = ctx
    raw_bytes = await audio_file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    res = multimodal_auth.verify_voice_attempt(raw_bytes, session_id=session_id)
    return VerificationResult(**res)


@router.get("/lockout-status")
async def get_lockout_status(ctx=Depends(get_auth_context)):
    """Returns current security lockout status and countdown."""
    door_service, _ = ctx
    is_locked, remaining = door_service.lockout_mgr.check_lockout_status()
    return {
        "lockout_active": is_locked,
        "remaining_seconds": round(remaining, 1),
        "failed_attempts": door_service.lockout_mgr.failed_attempts,
    }
