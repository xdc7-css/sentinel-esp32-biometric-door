import csv
import io
from typing import Optional
from fastapi import APIRouter, Depends, Query, Response
from backend.app.schemas.schemas import AccessLogItem, AccessLogsResponse

router = APIRouter(prefix="/api/logs", tags=["Access History & Audit"])

def get_repos():
    from backend.app.main import app_state
    return app_state.log_repo, app_state.user_repo

@router.get("", response_model=AccessLogsResponse)
async def get_access_logs(
    decision: Optional[str] = Query(None, pattern="^(GRANTED|DENIED)$"),
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    repos = Depends(get_repos)
):
    """Returns access control audit history with flexible filtering."""
    log_repo, user_repo = repos
    raw_logs = log_repo.get_recent_logs(limit=limit)

    filtered = []
    for l in raw_logs:
        if decision and l.decision != decision:
            continue
        if category and l.event_category != category:
            continue
        if search:
            s = search.lower()
            matches = (
                s in l.speaker_name.lower() or
                (l.student_id and s in l.student_id.lower()) or
                (l.command and s in l.command.lower()) or
                (l.result_detail and s in l.result_detail.lower())
            )
            if not matches:
                continue

        photo_url = f"/api/users/photo/{l.user_id}" if l.decision == "GRANTED" and l.user_id else None

        filtered.append(AccessLogItem(
            log_id=l.log_id,
            timestamp=l.timestamp,
            user_id=l.user_id,
            speaker_name=l.speaker_name,
            student_id=l.student_id,
            command=l.command,
            similarity_score=l.similarity_score,
            decision=l.decision,
            arduino_ack=l.arduino_ack,
            event_category=l.event_category,
            result_detail=l.result_detail,
            photo_url=photo_url,
            auth_mode=l.auth_mode,
            face_result=l.face_result,
            voice_result=l.voice_result,
            liveness_status=l.liveness_status,
            session_id=l.session_id,
        ))

    return AccessLogsResponse(total=len(filtered), logs=filtered)

@router.get("/export/csv")
async def export_logs_csv(repos = Depends(get_repos)):
    """Exports entire access audit history as a downloadable CSV spreadsheet."""
    log_repo, _ = repos
    raw_logs = log_repo.get_recent_logs(limit=1000)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Log ID", "Timestamp", "Category", "Auth Mode", "Speaker Name", "Student ID",
        "Command", "Similarity Score", "Face Result", "Voice Result", "Liveness",
        "Decision", "Arduino ACK", "Result Detail"
    ])

    for l in raw_logs:
        writer.writerow([
            l.log_id, l.timestamp, l.event_category, l.auth_mode, l.speaker_name, l.student_id or "",
            l.command, f"{l.similarity_score:.3f}", l.face_result, l.voice_result, l.liveness_status,
            l.decision, l.arduino_ack or "", l.result_detail or ""
        ])

    csv_data = output.getvalue()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=access_audit_logs.csv"}
    )
