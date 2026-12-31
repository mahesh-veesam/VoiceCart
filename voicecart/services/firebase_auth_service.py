"""Firebase Authentication token verification and role/profile resolution."""

from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Any

from voicecart.config.settings import ROOT_DIR


class FirebaseAuthError(ValueError):
    """A safe, user-facing Firebase authentication error."""


class FirebaseAuthService:
    def __init__(self):
        self.project_id = os.getenv("FIREBASE_PROJECT_ID", "").strip()
        raw_credential_path = os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH", ".firebase/service-account.json").strip()
        credential_path = Path(raw_credential_path) if raw_credential_path else None
        if credential_path and not credential_path.is_absolute():
            credential_path = ROOT_DIR / credential_path
        self.credential_path = credential_path
        self.admin_emails = {
            email.strip().casefold()
            for email in os.getenv("VOICECART_ADMIN_EMAILS", "").split(",")
            if email.strip()
        }
        self.client_config = {
            "apiKey": os.getenv("FIREBASE_API_KEY", "").strip(),
            "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", "").strip(),
            "projectId": self.project_id,
            "appId": os.getenv("FIREBASE_APP_ID", "").strip(),
        }

    @property
    def missing_configuration(self) -> list[str]:
        env_names = {
            "apiKey": "FIREBASE_API_KEY",
            "authDomain": "FIREBASE_AUTH_DOMAIN",
            "projectId": "FIREBASE_PROJECT_ID",
            "appId": "FIREBASE_APP_ID",
        }
        missing = [env_names[key] for key, value in self.client_config.items() if not value]
        adc_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        adc_file_exists = bool(adc_path and Path(adc_path).is_file())
        running_on_google_cloud = bool(os.getenv("K_SERVICE") or os.getenv("GAE_APPLICATION"))
        if not (self.credential_path and self.credential_path.is_file()) and not adc_file_exists and not running_on_google_cloud:
            missing.append("FIREBASE_SERVICE_ACCOUNT_PATH")
        return missing

    @property
    def configured(self) -> bool:
        return not self.missing_configuration

    def _firebase_app(self):
        try:
            import firebase_admin
            from firebase_admin import credentials
        except ImportError as error:
            raise FirebaseAuthError("Install project dependencies, including firebase-admin, then restart VoiceCart.") from error

        app_name = "voicecart-auth"
        try:
            return firebase_admin.get_app(app_name)
        except ValueError:
            pass

        options = {"projectId": self.project_id} if self.project_id else None
        if self.credential_path and self.credential_path.is_file():
            credential = credentials.Certificate(str(self.credential_path))
        else:
            credential = credentials.ApplicationDefault()
        try:
            return firebase_admin.initialize_app(credential, options=options, name=app_name)
        except ValueError:
            return firebase_admin.get_app(app_name)

    def _role(self, email: str, verified: bool, claims: dict) -> str:
        if claims.get("role") == "admin" or (verified and email in self.admin_emails):
            return "admin"
        return "customer"

    def verify_id_token(self, id_token: str) -> dict[str, Any]:
        if not self.configured:
            raise FirebaseAuthError("Firebase is not configured. Add the web app settings and Admin SDK service account, then restart VoiceCart.")
        if not id_token or len(id_token) > 20_000:
            raise FirebaseAuthError("Firebase sign-in did not return a valid identity token.")

        try:
            from firebase_admin import auth

            app = self._firebase_app()
            claims = auth.verify_id_token(id_token, app=app, check_revoked=True)
            firebase_user = auth.get_user(claims["uid"], app=app)
        except FirebaseAuthError:
            raise
        except Exception as error:
            raise FirebaseAuthError("Firebase could not verify this sign-in. Please sign in again.") from error

        email = (firebase_user.email or claims.get("email") or "").strip().casefold()
        if not email:
            raise FirebaseAuthError("The Firebase account does not have an email address.")
        role = self._role(email, firebase_user.email_verified, claims)
        created_ms = getattr(firebase_user.user_metadata, "creation_timestamp", None)
        created_at = (
            datetime.fromtimestamp(created_ms / 1000, tz=timezone.utc).isoformat()
            if created_ms
            else ""
        )
        return {
            "uid": firebase_user.uid,
            "email": email,
            "name": firebase_user.display_name or claims.get("name") or email,
            "photo_url": firebase_user.photo_url or claims.get("picture") or "",
            "role": role,
            "created_at": created_at,
        }

    def list_users(self, account: dict, limit: int = 100) -> list[dict[str, str]]:
        if not account.get("uid") or account.get("role") != "admin":
            raise FirebaseAuthError("An administrator account is required to list users.")
        if not self.configured:
            raise FirebaseAuthError("Firebase Admin credentials are required to list accounts.")
        try:
            from firebase_admin import auth

            app = self._firebase_app()
            rows = []
            for user in auth.list_users(max_results=1000, app=app).iterate_all():
                email = (user.email or "").casefold()
                claims = user.custom_claims or {}
                rows.append({
                    "email": email,
                    "name": user.display_name or email,
                    "role": self._role(email, user.email_verified, claims),
                })
                if len(rows) >= limit:
                    break
            return rows
        except FirebaseAuthError:
            raise
        except Exception as error:
            raise FirebaseAuthError("Firebase could not load the account list.") from error
