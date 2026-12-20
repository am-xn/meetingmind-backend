import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import get_current_workspace
from app.models.models import (
    Meeting, MeetingParticipant, Commitment, Decision, Workspace, ProcessingStatus
)
from app.schemas import (
    MeetingCreateRequest, MeetingListItem, MeetingDetailOut, ParticipantOut,
    CommitmentOut, DecisionOut,
)
from app.services.ai_service import extract_meeting_intelligence, AIExtractionError

router = APIRouter(prefix="/meetings", tags=["meetings"])


def _sanitize_transcript(transcript: str) -> str:
    return transcript.replace("\x00", "")

def _to_list_item(m: Meeting) -> MeetingListItem:
    return MeetingListItem(
        id=m.id,
        title=m.title,
        meeting_date=m.meeting_date,
        participants=[ParticipantOut.model_validate(p) for p in m.participants],
        commitments_count=len(m.commitments),
        decisions_count=len(m.decisions),
        processing_status=m.processing_status.value,
        created_at=m.created_at,
    )


def _to_detail(m: Meeting) -> MeetingDetailOut:
    commitments = [
        CommitmentOut(
            id=c.id, meeting_id=c.meeting_id, task=c.task, owner=c.owner,
            due_date=c.due_date, priority=c.priority.value, status=c.status.value,
            evidence=c.evidence, created_at=c.created_at, updated_at=c.updated_at,
            meeting_title=m.title,
        )
        for c in m.commitments
    ]
    decisions = [
        DecisionOut(
            id=d.id, meeting_id=d.meeting_id, title=d.title, description=d.description,
            created_at=d.created_at, meeting_title=m.title,
        )
        for d in m.decisions
    ]
    return MeetingDetailOut(
        id=m.id, title=m.title, meeting_date=m.meeting_date, transcript=m.transcript,
        summary=m.summary,
        topics=json.loads(m.topics) if m.topics else [],
        unresolved_questions=json.loads(m.unresolved_questions) if m.unresolved_questions else [],
        follow_up_email=m.follow_up_email,
        processing_status=m.processing_status.value,
        processing_error=m.processing_error,
        is_demo_data=bool(m.is_demo_data),
        participants=[ParticipantOut.model_validate(p) for p in m.participants],
        commitments=commitments,
        decisions=decisions,
        created_at=m.created_at,
    )


def _run_analysis(db: Session, meeting: Meeting):
    """Runs AI extraction for a meeting and persists results. Never fabricates
    data on failure — marks the meeting as failed with an error message instead."""
    meeting.processing_status = ProcessingStatus.processing
    meeting.processing_error = None
    db.commit()

    participant_names = [p.name for p in meeting.participants]
    try:
        result = extract_meeting_intelligence(
            transcript=meeting.transcript,
            participants=participant_names,
            meeting_title=meeting.title,
            meeting_date=meeting.meeting_date,
        )
    except AIExtractionError as e:
        meeting.processing_status = ProcessingStatus.failed
        meeting.processing_error = str(e)
        db.commit()
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        meeting.processing_status = ProcessingStatus.failed
        meeting.processing_error = f"Unexpected error during AI processing: {e}"
        db.commit()
        raise HTTPException(status_code=500, detail=meeting.processing_error)

    # Clear any previous extraction results (e.g. re-analyze)
    db.query(Commitment).filter(Commitment.meeting_id == meeting.id).delete()
    db.query(Decision).filter(Decision.meeting_id == meeting.id).delete()

    meeting.summary = result["summary"]
    meeting.topics = json.dumps(result["topics"])
    meeting.unresolved_questions = json.dumps(result["unresolved_questions"])
    meeting.follow_up_email = result["follow_up_email"]
    meeting.is_demo_data = 1 if result.get("is_demo_data") else 0

    for c in result["commitments"]:
        due = None
        if c.get("due_date"):
            try:
                due = date.fromisoformat(c["due_date"])
            except ValueError:
                due = None
        db.add(Commitment(
            meeting_id=meeting.id,
            workspace_id=meeting.workspace_id,
            task=c["task"],
            owner=c.get("owner"),
            due_date=due,
            priority=c.get("priority", "Normal"),
            status="Pending",
            evidence=c.get("evidence"),
        ))

    for d in result["decisions"]:
        db.add(Decision(meeting_id=meeting.id, title=d["title"], description=d.get("description", "")))

    meeting.processing_status = ProcessingStatus.completed
    db.commit()
    db.refresh(meeting)


@router.post("", response_model=MeetingDetailOut, status_code=201)
def create_meeting(
    payload: MeetingCreateRequest,
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    transcript = _sanitize_transcript(payload.transcript)
    if not transcript.strip():
        raise HTTPException(status_code=400, detail="Transcript must contain text.")

    meeting = Meeting(
        workspace_id=workspace.id,
        title=payload.title.strip(),
        meeting_date=payload.meeting_date,
                transcript=transcript,
        processing_status=ProcessingStatus.pending,
    )
    db.add(meeting)
    db.flush()

    for name in payload.participants:
        if name.strip():
            db.add(MeetingParticipant(meeting_id=meeting.id, name=name.strip()))

    db.commit()
    db.refresh(meeting)

    # Automatically kick off analysis so the flow is one smooth step
    _run_analysis(db, meeting)
    db.refresh(meeting)
    return _to_detail(meeting)


@router.post("/upload", response_model=MeetingDetailOut, status_code=201)
async def create_meeting_from_file(
    title: str = Form(...),
    meeting_date: str = Form(...),
    participants: str = Form("[]"),
    file: UploadFile = File(...),
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    filename = file.filename.lower()
    is_pdf = filename.endswith(".pdf")
    if not (filename.endswith(".txt") or filename.endswith(".md") or is_pdf):
        raise HTTPException(status_code=400, detail="Only .txt, .md, or .pdf transcript files are supported.")

    raw = await file.read()

    if is_pdf:
        try:
            from pypdf import PdfReader
            import io

            reader = PdfReader(io.BytesIO(raw))
            pages_text = [page.extract_text() or "" for page in reader.pages]
            transcript = "\n".join(pages_text).strip()
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail=f"Could not extract text from this PDF: {e}",
            )
        if not transcript:
            raise HTTPException(
                status_code=400,
                detail="No extractable text found in this PDF. It may be a scanned/image-only PDF, which isn't supported.",
            )
    else:
        try:
            transcript = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="Could not read file as UTF-8 text.")

    transcript = _sanitize_transcript(transcript)
    if not transcript.strip():
        raise HTTPException(status_code=400, detail="The uploaded transcript file is empty.")

    try:
        participant_list = json.loads(participants)
    except json.JSONDecodeError:
        participant_list = []

    try:
        m_date = date.fromisoformat(meeting_date)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid meeting_date, expected YYYY-MM-DD.")

    meeting = Meeting(
        workspace_id=workspace.id,
        title=title.strip(),
        meeting_date=m_date,
        transcript=transcript,
        processing_status=ProcessingStatus.pending,
    )
    db.add(meeting)
    db.flush()

    for name in participant_list:
        if isinstance(name, str) and name.strip():
            db.add(MeetingParticipant(meeting_id=meeting.id, name=name.strip()))

    db.commit()
    db.refresh(meeting)

    _run_analysis(db, meeting)
    db.refresh(meeting)
    return _to_detail(meeting)


@router.get("", response_model=list[MeetingListItem])
def list_meetings(
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    meetings = (
        db.query(Meeting)
        .options(joinedload(Meeting.participants), joinedload(Meeting.commitments), joinedload(Meeting.decisions))
        .filter(Meeting.workspace_id == workspace.id)
        .order_by(Meeting.meeting_date.desc(), Meeting.id.desc())
        .all()
    )
    return [_to_list_item(m) for m in meetings]


@router.get("/{meeting_id}", response_model=MeetingDetailOut)
def get_meeting(
    meeting_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    meeting = (
        db.query(Meeting)
        .filter(Meeting.id == meeting_id, Meeting.workspace_id == workspace.id)
        .first()
    )
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    return _to_detail(meeting)


@router.delete("/{meeting_id}", status_code=204)
def delete_meeting(
    meeting_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    meeting = (
        db.query(Meeting)
        .filter(Meeting.id == meeting_id, Meeting.workspace_id == workspace.id)
        .first()
    )
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    db.delete(meeting)
    db.commit()
    return None


@router.post("/{meeting_id}/analyze", response_model=MeetingDetailOut)
def analyze_meeting(
    meeting_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    meeting = (
        db.query(Meeting)
        .filter(Meeting.id == meeting_id, Meeting.workspace_id == workspace.id)
        .first()
    )
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    _run_analysis(db, meeting)
    db.refresh(meeting)
    return _to_detail(meeting)
