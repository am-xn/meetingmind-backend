from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import get_current_workspace
from app.models.models import Commitment, Meeting, Workspace, CommitmentStatus, Priority
from app.schemas import CommitmentOut, CommitmentUpdateRequest

router = APIRouter(prefix="/commitments", tags=["commitments"])


def _sync_overdue(db: Session, workspace_id: int):
    """Automatically mark commitments as overdue when their due date has
    passed and they are not completed (or already blocked/overdue)."""
    today = date.today()
    stale = (
        db.query(Commitment)
        .filter(
            Commitment.workspace_id == workspace_id,
            Commitment.due_date.isnot(None),
            Commitment.due_date < today,
            Commitment.status.in_([CommitmentStatus.pending, CommitmentStatus.in_progress]),
        )
        .all()
    )
    for c in stale:
        c.status = CommitmentStatus.overdue
    if stale:
        db.commit()


def _to_out(c: Commitment, title: str) -> CommitmentOut:
    return CommitmentOut(
        id=c.id, meeting_id=c.meeting_id, task=c.task, owner=c.owner,
        due_date=c.due_date, priority=c.priority.value, status=c.status.value,
        evidence=c.evidence, created_at=c.created_at, updated_at=c.updated_at,
        meeting_title=title,
    )


@router.get("", response_model=list[CommitmentOut])
def list_commitments(
    status: Optional[str] = Query(None),
    owner: Optional[str] = Query(None),
    due_before: Optional[date] = Query(None),
    due_after: Optional[date] = Query(None),
    search: Optional[str] = Query(None),
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    _sync_overdue(db, workspace.id)

    q = (
        db.query(Commitment)
        .options(joinedload(Commitment.meeting))
        .filter(Commitment.workspace_id == workspace.id)
    )
    if status and status != "All":
        try:
            q = q.filter(Commitment.status == CommitmentStatus(status))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")
    if owner:
        q = q.filter(Commitment.owner == owner)
    if due_before:
        q = q.filter(Commitment.due_date <= due_before)
    if due_after:
        q = q.filter(Commitment.due_date >= due_after)
    if search:
        q = q.filter(Commitment.task.ilike(f"%{search}%"))

    q = q.order_by(Commitment.due_date.is_(None), Commitment.due_date.asc())
    commitments = q.all()
    return [_to_out(c, c.meeting.title) for c in commitments]


@router.get("/{commitment_id}", response_model=CommitmentOut)
def get_commitment(
    commitment_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    c = (
        db.query(Commitment)
        .options(joinedload(Commitment.meeting))
        .filter(Commitment.id == commitment_id, Commitment.workspace_id == workspace.id)
        .first()
    )
    if not c:
        raise HTTPException(status_code=404, detail="Commitment not found.")
    return _to_out(c, c.meeting.title)


@router.patch("/{commitment_id}", response_model=CommitmentOut)
def update_commitment(
    commitment_id: int,
    payload: CommitmentUpdateRequest,
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    c = (
        db.query(Commitment)
        .options(joinedload(Commitment.meeting))
        .filter(Commitment.id == commitment_id, Commitment.workspace_id == workspace.id)
        .first()
    )
    if not c:
        raise HTTPException(status_code=404, detail="Commitment not found.")

    if payload.task is not None:
        if not payload.task.strip():
            raise HTTPException(status_code=400, detail="Task cannot be empty.")
        c.task = payload.task.strip()
    if payload.owner is not None:
        c.owner = payload.owner.strip() or None
    if payload.due_date is not None:
        c.due_date = payload.due_date
    if payload.priority is not None:
        try:
            c.priority = Priority(payload.priority)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid priority: {payload.priority}")
    if payload.status is not None:
        try:
            c.status = CommitmentStatus(payload.status)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {payload.status}")

    db.commit()
    db.refresh(c)
    return _to_out(c, c.meeting.title)


@router.delete("/{commitment_id}", status_code=204)
def delete_commitment(
    commitment_id: int,
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    c = (
        db.query(Commitment)
        .filter(Commitment.id == commitment_id, Commitment.workspace_id == workspace.id)
        .first()
    )
    if not c:
        raise HTTPException(status_code=404, detail="Commitment not found.")
    db.delete(c)
    db.commit()
    return None
