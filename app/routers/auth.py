import secrets

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import hash_password, verify_password, create_access_token, get_current_user
from app.models.models import OAuthIdentity, User, Workspace, WorkspaceMember, Role
from app.schemas import (
    GoogleCredentialRequest,
    GoogleIdentityStatus,
    SignupRequest,
    LoginRequest,
    TokenResponse,
    UserOut,
    WorkspaceOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])
GOOGLE_PROVIDER = "google"
settings = get_settings()


def _primary_workspace(db: Session, user: User) -> Workspace:
    membership = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.user_id == user.id)
        .order_by(WorkspaceMember.id.asc())
        .first()
    )
    if not membership:
        raise HTTPException(status_code=500, detail="User has no workspace")
    return membership.workspace


def _token_response(db: Session, user: User) -> TokenResponse:
    workspace = _primary_workspace(db, user)
    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(
        access_token=token,
        user=UserOut.model_validate(user),
        workspace=WorkspaceOut.model_validate(workspace),
    )


def _verify_google_credential(credential: str) -> dict:
    if not settings.google_client_id.strip():
        raise HTTPException(status_code=503, detail="Google sign-in is not configured.")

    try:
        claims = id_token.verify_oauth2_token(
            credential,
            GoogleRequest(),
            audience=settings.google_client_id.strip(),
        )
    except ValueError as error:
        raise HTTPException(status_code=401, detail="Invalid or expired Google credential.") from error
    except GoogleAuthError as error:
        raise HTTPException(
            status_code=503,
            detail="Google sign-in verification is temporarily unavailable.",
        ) from error

    if claims.get("email_verified") is not True:
        raise HTTPException(status_code=401, detail="Google must verify your email address.")

    email = claims.get("email")
    subject = claims.get("sub")
    if not isinstance(email, str) or not email.strip() or not isinstance(subject, str) or not subject:
        raise HTTPException(status_code=401, detail="Google credential is missing account information.")

    return {
        "email": email.strip().lower(),
        "subject": subject,
        "name": claims.get("name") if isinstance(claims.get("name"), str) else "",
    }


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == payload.email.lower()).first()
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    user = User(
        name=payload.name.strip(),
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()

    workspace = Workspace(name=payload.workspace_name.strip())
    db.add(workspace)
    db.flush()

    membership = WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=Role.owner)
    db.add(membership)
    db.commit()
    db.refresh(user)
    db.refresh(workspace)

    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(
        access_token=token,
        user=UserOut.model_validate(user),
        workspace=WorkspaceOut.model_validate(workspace),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    return _token_response(db, user)


@router.post("/google", response_model=TokenResponse)
def google_auth(payload: GoogleCredentialRequest, db: Session = Depends(get_db)):
    claims = _verify_google_credential(payload.credential)
    identity = (
        db.query(OAuthIdentity)
        .filter(
            OAuthIdentity.provider == GOOGLE_PROVIDER,
            OAuthIdentity.subject == claims["subject"],
        )
        .first()
    )
    if identity:
        linked_user = db.query(User).filter(User.id == identity.user_id).first()
        if not linked_user:
            raise HTTPException(status_code=401, detail="This Google account is no longer linked to a user.")
        return _token_response(db, linked_user)

    existing_user = db.query(User).filter(User.email == claims["email"]).first()
    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="This email already has an account. Sign in with your password, then link Google in Settings.",
        )

    name = claims["name"].strip() or claims["email"].split("@", 1)[0]
    try:
        user = User(
            name=name[:120],
            email=claims["email"],
            password_hash=hash_password(secrets.token_urlsafe(32)),
        )
        db.add(user)
        db.flush()

        workspace = Workspace(name=f"{name.split()[0]}'s Workspace"[:200])
        db.add(workspace)
        db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=Role.owner))
        db.add(OAuthIdentity(user_id=user.id, provider=GOOGLE_PROVIDER, subject=claims["subject"]))
        db.commit()
    except IntegrityError as error:
        db.rollback()
        identity = (
            db.query(OAuthIdentity)
            .filter(
                OAuthIdentity.provider == GOOGLE_PROVIDER,
                OAuthIdentity.subject == claims["subject"],
            )
            .first()
        )
        if identity:
            linked_user = db.query(User).filter(User.id == identity.user_id).first()
            if not linked_user:
                raise HTTPException(status_code=409, detail="This Google account could not be linked.") from error
            return _token_response(db, linked_user)
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists. Sign in with your password, then link Google in Settings.",
        ) from error

    db.refresh(user)
    return _token_response(db, user)


@router.get("/google/status", response_model=GoogleIdentityStatus)
def google_identity_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    linked = (
        db.query(OAuthIdentity.id)
        .filter(
            OAuthIdentity.user_id == current_user.id,
            OAuthIdentity.provider == GOOGLE_PROVIDER,
        )
        .first()
        is not None
    )
    return GoogleIdentityStatus(linked=linked)


@router.post("/google/link", response_model=GoogleIdentityStatus)
def link_google_identity(
    payload: GoogleCredentialRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claims = _verify_google_credential(payload.credential)
    if claims["email"] != current_user.email.lower():
        raise HTTPException(
            status_code=400,
            detail="Sign in to Google with the same verified email address as your MeetingMind account.",
        )

    identity = (
        db.query(OAuthIdentity)
        .filter(
            OAuthIdentity.provider == GOOGLE_PROVIDER,
            OAuthIdentity.subject == claims["subject"],
        )
        .first()
    )
    if identity and identity.user_id != current_user.id:
        raise HTTPException(status_code=409, detail="This Google account is already linked to another account.")

    existing_link = (
        db.query(OAuthIdentity)
        .filter(
            OAuthIdentity.user_id == current_user.id,
            OAuthIdentity.provider == GOOGLE_PROVIDER,
        )
        .first()
    )
    if existing_link:
        if existing_link.subject == claims["subject"]:
            return GoogleIdentityStatus(linked=True)
        raise HTTPException(status_code=409, detail="A different Google account is already linked.")

    db.add(
        OAuthIdentity(
            user_id=current_user.id,
            provider=GOOGLE_PROVIDER,
            subject=claims["subject"],
        )
    )
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        linked_identity = (
            db.query(OAuthIdentity)
            .filter(
                OAuthIdentity.provider == GOOGLE_PROVIDER,
                OAuthIdentity.subject == claims["subject"],
            )
            .first()
        )
        if linked_identity and linked_identity.user_id == current_user.id:
            return GoogleIdentityStatus(linked=True)
        raise HTTPException(status_code=409, detail="This Google account could not be linked.") from error

    return GoogleIdentityStatus(linked=True)


@router.get("/me", response_model=TokenResponse)
def me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _token_response(db, current_user)
