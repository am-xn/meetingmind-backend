import enum
from datetime import datetime, date

from sqlalchemy import (
    Column, Integer, String, Text, Date, DateTime, ForeignKey, Enum, func, Index,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


class Priority(str, enum.Enum):
    low = "Low"
    normal = "Normal"
    high = "High"


class CommitmentStatus(str, enum.Enum):
    pending = "Pending"
    in_progress = "In Progress"
    completed = "Completed"
    overdue = "Overdue"
    blocked = "Blocked"


class ProcessingStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class Role(str, enum.Enum):
    owner = "owner"
    member = "member"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    memberships = relationship("WorkspaceMember", back_populates="user", cascade="all, delete-orphan")


class OAuthIdentity(Base):
    __tablename__ = "oauth_identities"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    provider = Column(String(32), nullable=False)
    subject = Column(String(255), nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("provider", "subject", name="uq_oauth_provider_subject"),
        UniqueConstraint("user_id", "provider", name="uq_oauth_user_provider"),
    )


class Workspace(Base):
    __tablename__ = "workspaces"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    members = relationship("WorkspaceMember", back_populates="workspace", cascade="all, delete-orphan")
    meetings = relationship("Meeting", back_populates="workspace", cascade="all, delete-orphan")
    commitments = relationship("Commitment", back_populates="workspace", cascade="all, delete-orphan")


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(Integer, ForeignKey("workspaces.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(Enum(Role), default=Role.owner, nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    workspace = relationship("Workspace", back_populates="members")
    user = relationship("User", back_populates="memberships")

    __table_args__ = (Index("ix_workspace_user", "workspace_id", "user_id", unique=True),)


class Meeting(Base):
    __tablename__ = "meetings"

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(Integer, ForeignKey("workspaces.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    meeting_date = Column(Date, nullable=False, default=date.today)
    transcript = Column(Text, nullable=False, default="")
    summary = Column(Text, nullable=True)
    topics = Column(Text, nullable=True)  # JSON-encoded list
    unresolved_questions = Column(Text, nullable=True)  # JSON-encoded list
    follow_up_email = Column(Text, nullable=True)
    processing_status = Column(Enum(ProcessingStatus), default=ProcessingStatus.pending, nullable=False)
    processing_error = Column(Text, nullable=True)
    is_demo_data = Column(Integer, default=0)  # 0/1 flag: AI ran in demo mode
    created_at = Column(DateTime, server_default=func.now())

    workspace = relationship("Workspace", back_populates="meetings")
    participants = relationship("MeetingParticipant", back_populates="meeting", cascade="all, delete-orphan")
    commitments = relationship("Commitment", back_populates="meeting", cascade="all, delete-orphan")
    decisions = relationship("Decision", back_populates="meeting", cascade="all, delete-orphan")


class MeetingParticipant(Base):
    __tablename__ = "meeting_participants"

    id = Column(Integer, primary_key=True, index=True)
    meeting_id = Column(Integer, ForeignKey("meetings.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    meeting = relationship("Meeting", back_populates="participants")


class Commitment(Base):
    __tablename__ = "commitments"

    id = Column(Integer, primary_key=True, index=True)
    meeting_id = Column(Integer, ForeignKey("meetings.id"), nullable=False, index=True)
    workspace_id = Column(Integer, ForeignKey("workspaces.id"), nullable=False, index=True)
    task = Column(Text, nullable=False)
    owner = Column(String(120), nullable=True)
    due_date = Column(Date, nullable=True)
    priority = Column(Enum(Priority), default=Priority.normal, nullable=False)
    status = Column(Enum(CommitmentStatus), default=CommitmentStatus.pending, nullable=False)
    evidence = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    meeting = relationship("Meeting", back_populates="commitments")
    workspace = relationship("Workspace", back_populates="commitments")

    __table_args__ = (
        Index("ix_commitment_workspace_status", "workspace_id", "status"),
        Index("ix_commitment_due_date", "due_date"),
    )


class Decision(Base):
    __tablename__ = "decisions"

    id = Column(Integer, primary_key=True, index=True)
    meeting_id = Column(Integer, ForeignKey("meetings.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    meeting = relationship("Meeting", back_populates="decisions")
