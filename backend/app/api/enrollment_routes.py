from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from backend.app.schemas.schemas import (
    EnrollmentFinalizeResponse,
    EnrollmentSessionResponse,
    EnrollmentSessionStart,
    SampleSlotInfo,
    UserResponse
)

router = APIRouter(prefix="/api/enrollment", tags=["Biometric Enrollment"])

def get_services():
    from backend.app.main import app_state
    return (
        app_state.enrollment_service,
        app_state.user_manager,
        app_state.user_repo,
        app_state.face_enrollment_service,
    )

@router.post("/start", response_model=EnrollmentSessionResponse)
async def start_enrollment_session(
    data: EnrollmentSessionStart,
    services = Depends(get_services)
):
    """Initializes a new 5-sample biometric enrollment session."""
    enroll_svc, _, user_repo, _ = services
    
    # Check if student ID already exists
    existing = user_repo.get_user_by_student_id(data.student_id)
    if existing and not data.replace_existing:
        raise HTTPException(
            status_code=400,
            detail=f"User with ID '{data.student_id}' is already registered ({existing.full_name})."
        )
    
    session = enroll_svc.create_session(
        data.full_name,
        data.student_id,
        target_samples=data.target_samples,
        existing_user_id=existing.user_id if existing else None
    )
    return _build_session_response(session)

@router.get("/{session_id}", response_model=EnrollmentSessionResponse)
async def get_session_status(session_id: str, services = Depends(get_services)):
    """Retrieves current session state and status for all 5 sample slots."""
    enroll_svc, _, _, _ = services
    session = enroll_svc.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Enrollment session not found.")
    return _build_session_response(session)

@router.post("/{session_id}/photo")
async def upload_enrollment_photo(
    session_id: str,
    photo: UploadFile = File(...),
    services = Depends(get_services)
):
    """Uploads personal portrait photograph for the enrollment session."""
    enroll_svc, _, _, _ = services
    session = enroll_svc.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Enrollment session not found.")

    contents = await photo.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Empty photo file uploaded.")

    success = enroll_svc.attach_photo(session_id, contents, photo.filename or "photo.jpg")
    return {"success": success, "message": "Profile photo attached to enrollment session."}

@router.post("/{session_id}/sample/{slot_index}")
async def upload_sample(
    session_id: str,
    slot_index: int,
    audio_file: UploadFile = File(...),
    services = Depends(get_services)
):
    """
    Uploads and validates a single voice sample for slot 1..5.
    Returns acoustic metrics, duration, Vosk recognition result, and playback URL.
    """
    enroll_svc, _, _, _ = services
    session = enroll_svc.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Enrollment session not found.")

    raw_bytes = await audio_file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    success, msg, slot = enroll_svc.process_sample_upload(session_id, slot_index, raw_bytes)

    slot_info = SampleSlotInfo(
        slot_index=slot.slot_index,
        is_valid=slot.is_valid,
        status=slot.status,
        duration_sec=slot.duration_sec,
        snr_db=slot.snr_db,
        rms_energy=slot.rms_energy,
        asr_command=slot.asr_command,
        asr_confidence=slot.asr_confidence,
        error_message=slot.error_message,
        audio_url=f"/api/enrollment/{session_id}/sample/{slot.slot_index}/audio" if slot.is_valid else None,
        created_at=slot.created_at
    )

    return {
        "success": success,
        "message": msg,
        "sample": slot_info,
        "valid_count": session.valid_count,
        "is_ready_to_finalize": session.is_complete
    }

@router.get("/{session_id}/sample/{slot_index}/audio")
async def get_sample_audio(session_id: str, slot_index: int, services = Depends(get_services)):
    """Streams validated sample audio as standard PCM WAV for in-browser playback."""
    enroll_svc, _, _, _ = services
    wav_bytes = enroll_svc.get_sample_wav_bytes(session_id, slot_index)
    if not wav_bytes:
        raise HTTPException(status_code=404, detail="Sample audio not found or not yet recorded.")

    return Response(content=wav_bytes, media_type="audio/wav")

@router.delete("/{session_id}/sample/{slot_index}")
async def delete_sample(session_id: str, slot_index: int, services = Depends(get_services)):
    """Clears and resets a specific sample slot, allowing re-recording."""
    enroll_svc, _, _, _ = services
    success = enroll_svc.delete_sample(session_id, slot_index)
    if not success:
        raise HTTPException(status_code=404, detail="Session or slot not found.")
    return {"success": True, "message": f"Sample {slot_index} reset successfully."}

@router.post("/{session_id}/finalize", response_model=EnrollmentFinalizeResponse)
async def finalize_enrollment(session_id: str, services = Depends(get_services)):
    """
    Computes centroid biometric embedding from all samples and registers
    the user permanently into the SQLite database (with optional face biometrics).
    """
    enroll_svc, user_mgr, user_repo, _ = services
    session = enroll_svc.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Enrollment session not found.")

    if not session.is_complete:
        raise HTTPException(
            status_code=400,
            detail=f"Incomplete enrollment: {session.valid_count}/{session.target_samples} samples verified."
        )

    ok, centroid, consistency, report = enroll_svc.finalize_session(session_id)
    if not ok or centroid is None:
        raise HTTPException(status_code=400, detail=f"Aggregation error: {report}")

    face_emb = getattr(session, "face_embedding", None)
    face_count = int(getattr(session, "face_sample_count", 0))

    if session.existing_user_id:
        # Update existing user's voice embedding, optional face template, name, and optional photo
        user_repo.re_enroll_voice(session.existing_user_id, centroid, sample_count=session.target_samples)
        if face_emb is not None and face_count > 0:
            user_mgr.enroll_face(session.existing_user_id, face_emb, face_sample_count=face_count)
        user_repo.update_user_details(session.existing_user_id, session.full_name, session.student_id)
        if session.photo_bytes:
            user_mgr.update_user_photo(
                session.existing_user_id,
                session.photo_bytes,
                session.photo_filename or "photo.jpg"
            )
        user = user_repo.get_user_by_id(session.existing_user_id)
        if not user:
            raise HTTPException(status_code=500, detail="Failed to retrieve updated user profile.")
    else:
        # Register in user manager (saves photo, voice embedding, and optional face template)
        reg_ok, user, msg = user_mgr.register_user(
            full_name=session.full_name,
            student_id=session.student_id,
            embedding=centroid,
            sample_count=session.target_samples,
            photo_bytes=session.photo_bytes,
            photo_filename=session.photo_filename,
            face_embedding=face_emb,
            face_sample_count=face_count,
        )

        if not reg_ok or not user:
            raise HTTPException(status_code=500, detail=f"Database registration failed: {msg}")

    # Clean up session
    enroll_svc.remove_session(session_id)

    user_resp = UserResponse(
        user_id=user.user_id,
        full_name=user.full_name,
        student_id=user.student_id,
        status=user.status,
        sample_count=user.sample_count,
        has_voice=user.has_voice,
        has_face=user.has_face,
        face_sample_count=user.face_sample_count,
        face_enrolled_at=user.face_enrolled_at,
        photo_path=user.photo_path,
        photo_url=f"/api/users/photo/{user.user_id}" if user.photo_path else None,
        enrolled_at=user.enrolled_at,
        last_accessed_at=user.last_accessed_at
    )

    return EnrollmentFinalizeResponse(
        success=True,
        user=user_resp,
        mean_consistency=round(consistency, 3),
        message=f"User {user.full_name} ({user.student_id}) successfully enrolled into Authorized Directory!"
    )


@router.post("/{session_id}/face-frames")
async def attach_face_frames_to_session(
    session_id: str,
    frames: List[UploadFile] = File(...),
    services=Depends(get_services),
):
    """Validates multi-frame webcam capture and attaches a facial biometric template to this enrollment session."""
    enroll_svc, _, _, face_enroll_svc = services
    session = enroll_svc.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Enrollment session not found.")

    raw_frames: List[bytes] = []
    for f in frames[:12]:
        data = await f.read()
        if data:
            raw_frames.append(data)

    ok, msg, centroid, meta = face_enroll_svc.enroll_frames_batch(raw_frames, require_liveness=False, min_valid_frames=3)
    if not ok or centroid is None:
        raise HTTPException(status_code=400, detail=msg)

    sample_count = int(meta.get("sample_count", len(raw_frames)))
    enroll_svc.attach_face_template(session_id, centroid, sample_count=sample_count)
    return {
        "success": True,
        "message": msg,
        "face_sample_count": sample_count,
        "consistency": meta.get("consistency", 0.0),
    }


@router.post("/face-only", response_model=EnrollmentFinalizeResponse)
async def enroll_face_only_user(
    full_name: str = Form(...),
    student_id: str = Form(...),
    replace_existing: bool = Form(False),
    frames: List[UploadFile] = File(...),
    photo: Optional[UploadFile] = File(None),
    services=Depends(get_services),
):
    """Creates or updates a user with facial biometrics only (no voice samples required)."""
    _, user_mgr, user_repo, face_enroll_svc = services

    existing = user_repo.get_user_by_student_id(student_id.strip())
    if existing and not replace_existing:
        raise HTTPException(
            status_code=400,
            detail=f"User with ID '{student_id}' is already registered ({existing.full_name}).",
        )

    raw_frames: List[bytes] = []
    for f in frames[:12]:
        data = await f.read()
        if data:
            raw_frames.append(data)

    ok, msg, centroid, meta = face_enroll_svc.enroll_frames_batch(raw_frames, require_liveness=False, min_valid_frames=3)
    if not ok or centroid is None:
        raise HTTPException(status_code=400, detail=msg)

    sample_count = int(meta.get("sample_count", len(raw_frames)))
    photo_bytes = await photo.read() if photo is not None else None
    photo_name = (photo.filename or "photo.jpg") if photo is not None else None

    if existing:
        user_repo.update_user_details(existing.user_id, full_name.strip(), student_id.strip())
        saved = user_mgr.enroll_face(existing.user_id, centroid, face_sample_count=sample_count)
        if not saved:
            raise HTTPException(status_code=500, detail="Failed to update face biometrics.")
        if photo_bytes:
            user_mgr.update_user_photo(existing.user_id, photo_bytes, photo_name)
        user = user_repo.get_user_by_id(existing.user_id)
    else:
        reg_ok, user, reg_msg = user_mgr.register_user(
            full_name=full_name.strip(),
            student_id=student_id.strip(),
            embedding=None,
            sample_count=0,
            photo_bytes=photo_bytes,
            photo_filename=photo_name,
            face_embedding=centroid,
            face_sample_count=sample_count,
        )
        if not reg_ok or not user:
            raise HTTPException(status_code=500, detail=f"Database registration failed: {reg_msg}")

    user_resp = UserResponse(
        user_id=user.user_id,
        full_name=user.full_name,
        student_id=user.student_id,
        status=user.status,
        sample_count=user.sample_count,
        has_voice=user.has_voice,
        has_face=user.has_face,
        face_sample_count=user.face_sample_count,
        face_enrolled_at=user.face_enrolled_at,
        photo_path=user.photo_path,
        photo_url=f"/api/users/photo/{user.user_id}" if user.photo_path else None,
        enrolled_at=user.enrolled_at,
        last_accessed_at=user.last_accessed_at,
    )
    return EnrollmentFinalizeResponse(
        success=True,
        user=user_resp,
        mean_consistency=float(meta.get("consistency", 0.0)),
        message=f"User {user.full_name} ({user.student_id}) enrolled with facial biometrics!",
    )


def _build_session_response(session) -> EnrollmentSessionResponse:
    slots = []
    for i in range(1, session.target_samples + 1):
        s = session.slots.get(i)
        if s:
            slots.append(SampleSlotInfo(
                slot_index=s.slot_index,
                is_valid=s.is_valid,
                status=s.status,
                duration_sec=s.duration_sec,
                snr_db=s.snr_db,
                rms_energy=s.rms_energy,
                asr_command=s.asr_command,
                asr_confidence=s.asr_confidence,
                error_message=s.error_message,
                audio_url=f"/api/enrollment/{session.session_id}/sample/{s.slot_index}/audio" if s.is_valid else None,
                created_at=s.created_at
            ))
    return EnrollmentSessionResponse(
        session_id=session.session_id,
        full_name=session.full_name,
        student_id=session.student_id,
        target_samples=session.target_samples,
        collected_count=session.valid_count,
        is_ready_to_finalize=session.is_complete,
        samples=slots,
        photo_attached=session.photo_bytes is not None,
        face_attached=getattr(session, "face_embedding", None) is not None,
        face_sample_count=int(getattr(session, "face_sample_count", 0)),
    )
