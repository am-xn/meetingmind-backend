from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import get_current_workspace
from app.models.models import Commitment, Meeting, Workspace, CommitmentStatus
from app.schemas import DashboardStats, CommitmentOut, MeetingListItem, ParticipantOut
from app.routers.commitments import _sync_overdue, _to_out
from app.routers.meetings import _to_list_item

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/stats", response_model=DashboardStats)
def get_dashboard_stats(
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    _sync_overdue(db, workspace.id)

    total_meetings = db.query(Meeting).filter(Meeting.workspace_id == workspace.id).count()

    all_commitments = (
        db.query(Commitment)
        .options(joinedload(Commitment.meeting))
        .filter(Commitment.workspace_id == workspace.id)
        .all()
    )

    completed = [c for c in all_commitments if c.status == CommitmentStatus.completed]
    overdue = [c for c in all_commitments if c.status == CommitmentStatus.overdue]
    active = [
        c for c in all_commitments
        if c.status in (CommitmentStatus.pending, CommitmentStatus.in_progress, CommitmentStatus.blocked)
    ]

    breakdown = {
        "Pending": sum(1 for c in all_commitments if c.status == CommitmentStatus.pending),
        "In Progress": sum(1 for c in all_commitments if c.status == CommitmentStatus.in_progress),
        "Completed": len(completed),
        "Overdue": len(overdue),
        "Blocked": sum(1 for c in all_commitments if c.status == CommitmentStatus.blocked),
    }

    today = date.today()
    horizon = today + timedelta(days=14)
    upcoming = sorted(
        [c for c in all_commitments if c.due_date and today <= c.due_date <= horizon
         and c.status not in (CommitmentStatus.completed,)],
        key=lambda c: c.due_date,
    )[:6]

    overdue_sorted = sorted(overdue, key=lambda c: c.due_date or today)[:6]

    recent_meetings = (
        db.query(Meeting)
        .options(joinedload(Meeting.participants), joinedload(Meeting.commitments), joinedload(Meeting.decisions))
        .filter(Meeting.workspace_id == workspace.id)
        .order_by(Meeting.created_at.desc())
        .limit(5)
        .all()
    )

    return DashboardStats(
        total_meetings=total_meetings,
        active_commitments=len(active),
        completed_commitments=len(completed),
        overdue_commitments=len(overdue),
        commitment_breakdown=breakdown,
        upcoming_deadlines=[_to_out(c, c.meeting.title) for c in upcoming],
        recent_meetings=[_to_list_item(m) for m in recent_meetings],
        overdue_list=[_to_out(c, c.meeting.title) for c in overdue_sorted],
    )
