import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models.models import OAuthIdentity, Role, User, Workspace, WorkspaceMember
from app.routers.auth import (
    _verify_google_credential,
    google_auth,
    google_identity_status,
    link_google_identity,
)
from app.schemas import GoogleCredentialRequest


class GoogleAuthTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def claims(self, email="new@example.com", subject="google-subject", name="New User"):
        return {
            "email": email,
            "subject": subject,
            "name": name,
        }

    def google_auth(self, claims):
        with patch("app.routers.auth._verify_google_credential", return_value=claims):
            return google_auth(GoogleCredentialRequest(credential="verified-token"), self.session)

    def test_new_google_account_gets_workspace_and_stable_identity(self):
        first_response = self.google_auth(self.claims())
        identity = self.session.query(OAuthIdentity).one()
        workspace = self.session.query(Workspace).one()
        second_response = self.google_auth(self.claims())

        self.assertEqual(first_response.user.id, second_response.user.id)
        self.assertEqual(identity.user_id, first_response.user.id)
        self.assertEqual(workspace.name, "New's Workspace")

    def test_password_account_requires_explicit_same_email_link(self):
        user = User(name="Existing User", email="new@example.com", password_hash="unused")
        workspace = Workspace(name="Existing Workspace")
        self.session.add_all([user, workspace])
        self.session.flush()
        self.session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=Role.owner))
        self.session.commit()

        with self.assertRaises(HTTPException) as error:
            self.google_auth(self.claims())
        self.assertEqual(error.exception.status_code, 409)
        self.assertFalse(google_identity_status(user, self.session).linked)

        with patch("app.routers.auth._verify_google_credential", return_value=self.claims()):
            link_google_identity(GoogleCredentialRequest(credential="verified-token"), user, self.session)

        response = self.google_auth(self.claims())
        self.assertEqual(response.user.id, user.id)
        self.assertTrue(google_identity_status(user, self.session).linked)

    def test_link_requires_same_email_and_prevents_reuse_by_another_user(self):
        first_user = User(name="First User", email="first@example.com", password_hash="unused")
        second_user = User(name="Second User", email="second@example.com", password_hash="unused")
        self.session.add_all([first_user, second_user])
        self.session.flush()
        self.session.add(
            OAuthIdentity(
                user_id=first_user.id,
                provider="google",
                subject="google-subject",
            )
        )
        self.session.commit()

        claims = self.claims(email="second@example.com")
        with patch("app.routers.auth._verify_google_credential", return_value=claims):
            with self.assertRaises(HTTPException) as mismatch:
                link_google_identity(
                    GoogleCredentialRequest(credential="verified-token"),
                    first_user,
                    self.session,
                )
            self.assertEqual(mismatch.exception.status_code, 400)

            with self.assertRaises(HTTPException) as reused:
                link_google_identity(
                    GoogleCredentialRequest(credential="verified-token"),
                    second_user,
                    self.session,
                )
            self.assertEqual(reused.exception.status_code, 409)

    def test_google_token_verification_requires_verified_email(self):
        with patch("app.routers.auth.settings.google_client_id", "web-client-id"):
            with patch(
                "app.routers.auth.id_token.verify_oauth2_token",
                return_value={
                    "email": "new@example.com",
                    "email_verified": False,
                    "sub": "google-subject",
                },
            ) as verify_token:
                with self.assertRaises(HTTPException) as error:
                    _verify_google_credential("token")

        self.assertEqual(error.exception.status_code, 401)
        self.assertEqual(verify_token.call_args.kwargs["audience"], "web-client-id")


if __name__ == "__main__":
    unittest.main()
