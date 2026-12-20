from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.database import Base, engine
from app.models import models  # noqa: F401 ensures models are registered
from app.routers import auth, meetings, commitments, decisions, dashboard, workspace

settings = get_settings()

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="MeetingMind API",
    description="AI meeting execution platform — commitment intelligence API",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(meetings.router)
app.include_router(commitments.router)
app.include_router(decisions.router)
app.include_router(dashboard.router)
app.include_router(workspace.router)


@app.get("/")
def root():
    return {"status": "ok", "service": "MeetingMind API"}


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "ai_provider": settings.ai_provider,
        "ai_configured": bool(settings.ai_provider == "anthropic" and settings.anthropic_api_key),
    }
