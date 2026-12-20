from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import get_current_workspace
from app.models.models import Decision, Meeting, Workspace
from app.schemas import DecisionOut

router = APIRouter(prefix="/decisions", tags=["decisions"])


@router.get("", response_model=list[DecisionOut])
def list_decisions(
    search: Optional[str] = Query(None),
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    q = (
        db.query(Decision)
        .join(Meeting, Decision.meeting_id == Meeting.id)
        .options(joinedload(Decision.meeting))
        .filter(Meeting.workspace_id == workspace.id)
    )
    if search:
        q = q.filter(Decision.title.ilike(f"%{search}%") | Decision.description.ilike(f"%{search}%"))
    q = q.order_by(Decision.created_at.desc())
    decisions = q.all()
    return [
        DecisionOut(
            id=d.id, meeting_id=d.meeting_id, title=d.title, description=d.description,
            created_at=d.created_at, meeting_title=d.meeting.title,
        )
        for d in decisions
    ]
