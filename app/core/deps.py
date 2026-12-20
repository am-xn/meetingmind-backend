from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import User, Workspace, WorkspaceMember


def get_current_workspace(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Workspace:
    membership = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.user_id == current_user.id)
        .order_by(WorkspaceMember.id.asc())
        .first()
    )
    if not membership:
        raise HTTPException(status_code=403, detail="No workspace access.")
    return membership.workspace
