from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from backend.app.schemas.schemas import UserResponse, UserStatusUpdate

router = APIRouter(prefix="/api/users", tags=["Authorized Users"])


def get_repos():
    from backend.app.main import app_state
    return app_state.user_repo, app_state.user_manager, app_state.face_enrollment_service


def _to_user_response(u) -> UserResponse:
    return UserResponse(
        user_id=u.user_id,
        full_name=u.full_name,
        student_id=u.student_id,
        status=u.status,
        sample_count=u.sample_count,
        has_voice=u.has_voice,
        has_face=u.has_face,
        face_sample_count=u.face_sample_count,
        face_enrolled_at=u.face_enrolled_at,
        photo_path=u.photo_path,
        photo_url=f"/api/users/photo/{u.user_id}" if u.photo_path else None,
        enrolled_at=u.enrolled_at,
        last_accessed_at=u.last_accessed_at,
    )


@router.get("", response_model=List[UserResponse])
async def list_users(search: Optional[str] = None, repos=Depends(get_repos)):
    """Returns directory of all enrolled users, with optional search filtering."""
    user_repo, _, _ = repos
    users = user_repo.get_all_users()
    if search:
        s = search.lower()
        users = [u for u in users if s in u.full_name.lower() or s in u.student_id.lower()]

    return [_to_user_response(u) for u in users]


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(user_id: str, repos=Depends(get_repos)):
    """Retrieves a single user profile by user_id."""
    user_repo, _, _ = repos
    u = user_repo.get_user_by_id(user_id)
    if not u:
        raise HTTPException(status_code=404, detail="User not found.")
    return _to_user_response(u)


@router.patch("/{user_id}/status", response_model=UserResponse)
async def toggle_user_status(user_id: str, body: UserStatusUpdate, repos=Depends(get_repos)):
    """Enables or disables an authorized user without deleting their biometric profile."""
    user_repo, _, _ = repos
    u = user_repo.get_user_by_id(user_id)
    if not u:
        raise HTTPException(status_code=404, detail="User not found.")

    success = user_repo.update_status(user_id, body.status)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to update user status.")

    updated = user_repo.get_user_by_id(user_id)
    return _to_user_response(updated)


@router.delete("/{user_id}")
async def delete_user(user_id: str, repos=Depends(get_repos)):
    """Permanently deletes user, biometric profile embeddings, and portrait photo."""
    _, user_mgr, _ = repos
    success = user_mgr.delete_user(user_id)
    if not success:
        raise HTTPException(status_code=400, detail="Failed to delete user.")
    return {"success": True, "message": f"User {user_id} deleted successfully."}


@router.post("/{user_id}/face-enroll")
async def enroll_user_face(
    user_id: str,
    frames: List[UploadFile] = File(...),
    require_liveness: bool = Form(False),
    repos=Depends(get_repos),
):
    """Enrolls or re-enrolls facial biometrics for an existing user from live camera frames."""
    user_repo, user_mgr, face_enroll_svc = repos
    user = user_repo.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    raw_frames: List[bytes] = []
    for f in frames[:12]:
        data = await f.read()
        if data:
            raw_frames.append(data)

    ok, msg, centroid, meta = face_enroll_svc.enroll_frames_batch(
        raw_frames,
        require_liveness=require_liveness,
        min_valid_frames=3,
    )
    if not ok or centroid is None:
        raise HTTPException(status_code=400, detail=msg)

    sample_count = int(meta.get("sample_count", len(raw_frames)))
    saved = user_mgr.enroll_face(user_id, centroid, face_sample_count=sample_count)
    if not saved:
        raise HTTPException(status_code=500, detail="Failed to store facial biometrics.")

    updated = user_repo.get_user_by_id(user_id)
    return {
        "success": True,
        "message": msg,
        "consistency": meta.get("consistency", 0.0),
        "sample_count": sample_count,
        "user": _to_user_response(updated),
    }


@router.delete("/{user_id}/face", response_model=UserResponse)
async def delete_user_face(user_id: str, repos=Depends(get_repos)):
    """Deletes stored facial biometric template while preserving user profile and voice biometrics."""
    user_repo, user_mgr, _ = repos
    user = user_repo.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if not user_mgr.delete_face_biometrics(user_id):
        raise HTTPException(status_code=500, detail="Failed to delete facial biometrics.")

    updated = user_repo.get_user_by_id(user_id)
    return _to_user_response(updated)


@router.delete("/{user_id}/voice", response_model=UserResponse)
async def delete_user_voice(user_id: str, repos=Depends(get_repos)):
    """Deletes stored voice biometric template while preserving user profile and facial biometrics."""
    user_repo, user_mgr, _ = repos
    user = user_repo.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if not user_mgr.delete_voice_biometrics(user_id):
        raise HTTPException(status_code=500, detail="Failed to delete voice biometrics.")

    updated = user_repo.get_user_by_id(user_id)
    return _to_user_response(updated)


@router.get("/photo/{identifier}")
async def get_user_photo(identifier: str, repos=Depends(get_repos)):
    """Serves personal portrait photo for an authorized user by user_id or student_id."""
    user_repo, _, _ = repos
    user = user_repo.get_user_by_id(identifier) or user_repo.get_user_by_student_id(identifier)
    if not user or not user.photo_path:
        raise HTTPException(status_code=404, detail="Photo not found.")

    p = Path(user.photo_path)
    if not p.is_absolute():
        p = Path("x:/DOOR") / p

    if not p.exists():
        raise HTTPException(status_code=404, detail="Photo file missing from disk.")

    ext = p.suffix.lower()
    media_type = "image/jpeg"
    if ext == ".png":
        media_type = "image/png"
    elif ext == ".webp":
        media_type = "image/webp"

    return Response(
        content=p.read_bytes(),
        media_type=media_type,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@router.post("/{user_id}/photo")
async def update_user_photo(
    user_id: str,
    photo: UploadFile = File(...),
    repos=Depends(get_repos),
):
    """Updates the display portrait photograph for an existing user (does not alter facial biometrics)."""
    user_repo, user_mgr, _ = repos
    user = user_repo.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    contents = await photo.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Empty photo file uploaded.")

    success, new_path = user_mgr.update_user_photo(user_id, contents, photo.filename or "photo.jpg")
    if not success:
        raise HTTPException(status_code=500, detail="Failed to update photo.")

    return {
        "success": True,
        "photo_url": f"/api/users/photo/{user_id}",
        "message": "User portrait updated successfully.",
    }
