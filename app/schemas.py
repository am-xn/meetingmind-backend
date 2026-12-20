from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel, EmailStr, Field


# ---------- Auth ----------

class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    workspace_name: str = Field(min_length=1, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class GoogleCredentialRequest(BaseModel):
    credential: str = Field(min_length=1, max_length=8192)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"
    workspace: "WorkspaceOut"


class UserOut(BaseModel):
    id: int
    name: str
    email: str

    class Config:
        from_attributes = True


class WorkspaceOut(BaseModel):
    id: int
    name: str

    class Config:
        from_attributes = True


class GoogleIdentityStatus(BaseModel):
    linked: bool


# ---------- Meetings ----------

class MeetingCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    meeting_date: date
    participants: List[str] = []
    transcript: str = Field(min_length=1)


class ParticipantOut(BaseModel):
    id: int
    name: str

    class Config:
        from_attributes = True


class CommitmentOut(BaseModel):
    id: int
    meeting_id: int
    task: str
    owner: Optional[str]
    due_date: Optional[date]
    priority: str
    status: str
    evidence: Optional[str]
    created_at: datetime
    updated_at: datetime
    meeting_title: Optional[str] = None

    class Config:
        from_attributes = True


class DecisionOut(BaseModel):
    id: int
    meeting_id: int
    title: str
    description: Optional[str]
    created_at: datetime
    meeting_title: Optional[str] = None

    class Config:
        from_attributes = True


class MeetingListItem(BaseModel):
    id: int
    title: str
    meeting_date: date
    participants: List[ParticipantOut]
    commitments_count: int
    decisions_count: int
    processing_status: str
    created_at: datetime

    class Config:
        from_attributes = True


class MeetingDetailOut(BaseModel):
    id: int
    title: str
    meeting_date: date
    transcript: str
    summary: Optional[str]
    topics: List[str]
    unresolved_questions: List[str]
    follow_up_email: Optional[str]
    processing_status: str
    processing_error: Optional[str]
    is_demo_data: bool
    participants: List[ParticipantOut]
    commitments: List[CommitmentOut]
    decisions: List[DecisionOut]
    created_at: datetime

    class Config:
        from_attributes = True


class CommitmentUpdateRequest(BaseModel):
    task: Optional[str] = None
    owner: Optional[str] = None
    due_date: Optional[date] = None
    priority: Optional[str] = None
    status: Optional[str] = None


# ---------- Dashboard ----------

class DashboardStats(BaseModel):
    total_meetings: int
    active_commitments: int
    completed_commitments: int
    overdue_commitments: int
    commitment_breakdown: dict
    upcoming_deadlines: List[CommitmentOut]
    recent_meetings: List[MeetingListItem]
    overdue_list: List[CommitmentOut]
