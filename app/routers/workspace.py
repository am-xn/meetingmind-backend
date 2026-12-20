from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import get_current_workspace
from app.core.security import get_current_user
from app.models.models import Workspace, WorkspaceMember, User
from app.schemas import UserOut, WorkspaceOut

router = APIRouter(prefix="/workspace", tags=["workspace"])


class WorkspaceUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ProfileUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class MemberOut(BaseModel):
    id: int
    name: str
    email: str
    role: str

    class Config:
        from_attributes = True


@router.get("", response_model=WorkspaceOut)
def get_workspace(workspace: Workspace = Depends(get_current_workspace)):
    return WorkspaceOut.model_validate(workspace)


@router.patch("", response_model=WorkspaceOut)
def update_workspace(
    payload: WorkspaceUpdateRequest,
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    workspace.name = payload.name.strip()
    db.commit()
    db.refresh(workspace)
    return WorkspaceOut.model_validate(workspace)


@router.get("/members", response_model=list[MemberOut])
def list_members(
    workspace: Workspace = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    memberships = (
        db.query(WorkspaceMember)
        .options(joinedload(WorkspaceMember.user))
        .filter(WorkspaceMember.workspace_id == workspace.id)
        .all()
    )
    return [
        MemberOut(id=m.user.id, name=m.user.name, email=m.user.email, role=m.role.value)
        for m in memberships
    ]


@router.patch("/profile", response_model=UserOut)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    current_user.name = payload.name.strip()
    db.commit()
    db.refresh(current_user)
    return UserOut.model_validate(current_user)
