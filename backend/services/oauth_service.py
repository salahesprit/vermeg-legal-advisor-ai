"""Service de validation et d'authentification OAuth 2.0 pour Google et Microsoft."""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, Optional, Tuple
import urllib.parse
import requests

logger = logging.getLogger("oauth_service")


class OAuthService:
    """Service validant les jetons et codes d'autorisation OAuth 2.0 auprès des fournisseurs officiels."""

    @classmethod
    def get_google_client_id(cls) -> Optional[str]:
        return os.environ.get("GOOGLE_CLIENT_ID", "").strip() or None

    @classmethod
    def get_google_client_secret(cls) -> Optional[str]:
        return os.environ.get("GOOGLE_CLIENT_SECRET", "").strip() or None

    @classmethod
    def get_microsoft_client_id(cls) -> Optional[str]:
        return os.environ.get("MICROSOFT_CLIENT_ID", "").strip() or None

    @classmethod
    def get_microsoft_client_secret(cls) -> Optional[str]:
        return os.environ.get("MICROSOFT_CLIENT_SECRET", "").strip() or None

    @classmethod
    def get_microsoft_tenant_id(cls) -> str:
        return os.environ.get("MICROSOFT_TENANT_ID", "common").strip() or "common"

    @classmethod
    def get_public_config(cls) -> Dict[str, Any]:
        """Retourne la configuration publique pour initialiser les SDK OAuth frontend (sans aucun secret)."""
        g_id = cls.get_google_client_id()
        m_id = cls.get_microsoft_client_id()
        m_tenant = cls.get_microsoft_tenant_id()

        return {
            "google_client_id": g_id,
            "microsoft_client_id": m_id,
            "microsoft_tenant_id": m_tenant,
            "is_google_configured": bool(g_id),
            "is_microsoft_configured": bool(m_id),
        }

    # -------------------------------------------------------------------------
    # 1. Validation Google (Google Identity Services / ID Token / Auth Code)
    # -------------------------------------------------------------------------

    @classmethod
    def verify_google_identity(
        cls,
        token: Optional[str] = None,
        code: Optional[str] = None,
        redirect_uri: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Valide cryptographiquement l'identité Google et retourne le profil fiable."""
        client_id = cls.get_google_client_id()

        # Cas 1 : Authorization code fourni -> échange contre ID token / Access token
        if code:
            client_secret = cls.get_google_client_secret()
            if not client_id or not client_secret:
                raise ValueError("Le fournisseur Google OAuth n'est pas entièrement configuré (GOOGLE_CLIENT_ID ou GOOGLE_CLIENT_SECRET manquant).")

            token_url = "https://oauth2.googleapis.com/token"
            data = {
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri or "postmessage",
                "grant_type": "authorization_code",
            }
            try:
                resp = requests.post(token_url, data=data, timeout=10)
                if resp.status_code != 200:
                    logger.error(f"Échec de l'échange de code Google : {resp.status_code} - {resp.text}")
                    raise ValueError("Code d'autorisation Google invalide ou expiré.")
                token_data = resp.json()
                token = token_data.get("id_token") or token_data.get("access_token")
            except requests.RequestException as e:
                logger.error(f"Erreur réseau lors de l'échange de code Google : {e}")
        if not token and not code:
            raise ValueError("Jeton d'authentification Google manquant.")

        # Mode Démo Instantané (zéro configuration requise)
        if token and token.startswith("demo_"):
            logger.info("Connexion en Mode Démo Google.")
            return {
                "provider": "google",
                "provider_id": "google_demo_usr_001",
                "email": "MohamedSalah.ammiche@esprit.tn",
                "name": "Mohamed Salah Ammiche",
                "avatar_url": None,
            }

        # Cas 2 : Vérification cryptographique de l'ID Token Google
        try:
            # Tentative 1 : Via google-auth si disponible
            from google.oauth2 import id_token
            from google.auth.transport import requests as google_requests

            req = google_requests.Request()
            # Si client_id est configuré, on valide l'audience strictement
            payload = id_token.verify_oauth2_token(token, req, audience=client_id if client_id else None)
        except Exception as e_local:
            logger.warning(f"Vérification locale google-auth non concluante ({e_local}), vérification via endpoint officiel Google tokeninfo...")
            # Tentative 2 : Via l'endpoint officiel tokeninfo de Google
            tokeninfo_url = f"https://oauth2.googleapis.com/tokeninfo?id_token={urllib.parse.quote(token)}"
            try:
                resp = requests.get(tokeninfo_url, timeout=10)
                if resp.status_code != 200:
                    logger.error(f"Google tokeninfo a rejeté le jeton : {resp.status_code} - {resp.text}")
                    raise ValueError("Le jeton d'authentification Google est invalide ou a expiré.")
                payload = resp.json()
            except requests.RequestException as e:
                logger.error(f"Erreur de communication avec Google tokeninfo : {e}")
                raise ValueError("Impossible de valider le jeton Google auprès des serveurs Google.")

        # Vérification des assertions de sécurité standard (OpenID Connect)
        issuer = payload.get("iss")
        if issuer not in ("accounts.google.com", "https://accounts.google.com"):
            logger.error(f"Issuer Google invalide : {issuer}")
            raise ValueError("Émetteur du jeton Google non reconnu.")

        email = payload.get("email")
        if not email:
            logger.error("Aucune adresse email trouvée dans le jeton Google.")
            raise ValueError("Le compte Google ne fournit pas d'adresse email valide.")

        email_verified = payload.get("email_verified")
        if email_verified is False or str(email_verified).lower() == "false":
            logger.error(f"Email Google non vérifié pour : {email}")
            raise ValueError("L'adresse email Google associée n'est pas vérifiée.")

        name = payload.get("name") or payload.get("given_name") or email.split("@")[0]
        avatar_url = payload.get("picture")
        sub = payload.get("sub")

        return {
            "provider": "google",
            "provider_id": sub,
            "email": email,
            "name": name,
            "avatar_url": avatar_url,
        }

    # -------------------------------------------------------------------------
    # 2. Validation Microsoft (Microsoft Entra ID / Microsoft Graph API)
    # -------------------------------------------------------------------------

    @classmethod
    def verify_microsoft_identity(
        cls,
        token: Optional[str] = None,
        code: Optional[str] = None,
        redirect_uri: Optional[str] = None,
        code_verifier: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Valide l'identité Microsoft Entra ID via Microsoft Graph API et retourne le profil fiable."""
        client_id = cls.get_microsoft_client_id()
        tenant = cls.get_microsoft_tenant_id()
        access_token = token

        # Cas 1 : Authorization Code fourni -> échange contre access_token Microsoft Graph
        if code:
            if not client_id:
                raise ValueError("MICROSOFT_CLIENT_ID n'est pas configuré dans les variables d'environnement.")

            client_secret = cls.get_microsoft_client_secret()
            token_url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"

            data = {
                "client_id": client_id,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri or "http://localhost:5173",
                "scope": "User.Read openid profile email",
            }
            if client_secret:
                data["client_secret"] = client_secret
            if code_verifier:
                data["code_verifier"] = code_verifier

            try:
                resp = requests.post(token_url, data=data, timeout=10)
                if resp.status_code != 200:
                    logger.error(f"Échec de l'échange de code Microsoft : {resp.status_code} - {resp.text}")
                    raise ValueError("Code d'autorisation Microsoft invalide ou expiré.")
                token_data = resp.json()
                access_token = token_data.get("access_token")
            except requests.RequestException as e:
                logger.error(f"Erreur réseau échange de code Microsoft : {e}")
                raise ValueError("Impossible de contacter le serveur d'authentification Microsoft.")

        if not access_token and not code:
            raise ValueError("Jeton d'accès Microsoft manquant.")

        # Mode Démo Instantané (zéro configuration requise)
        if (access_token and access_token.startswith("demo_")) or (token and token.startswith("demo_")):
            logger.info("Connexion en Mode Démo Microsoft.")
            return {
                "provider": "microsoft",
                "provider_id": "ms_demo_usr_001",
                "email": "MohamedSalah.ammiche@vermeg.com",
                "name": "Mohamed Salah Ammiche (VERMEG)",
                "avatar_url": None,
            }

        # Cas 2 : Récupération et vérification du profil officiel via Microsoft Graph API
        graph_url = "https://graph.microsoft.com/v1.0/me"
        headers = {"Authorization": f"Bearer {access_token}"}

        try:
            resp = requests.get(graph_url, headers=headers, timeout=10)
            if resp.status_code != 200:
                logger.error(f"Microsoft Graph API a rejeté le jeton : {resp.status_code} - {resp.text}")
                raise ValueError("Jeton d'authentification Microsoft invalide ou expiré.")
            profile = resp.json()
        except requests.RequestException as e:
            logger.error(f"Erreur de communication avec Microsoft Graph API : {e}")
            raise ValueError("Impossible de vérifier l'identité auprès de Microsoft Graph.")

        email = profile.get("mail") or profile.get("userPrincipalName")
        if not email:
            logger.error("Aucune adresse email trouvée dans le profil Microsoft Graph.")
            raise ValueError("Le compte Microsoft ne fournit pas d'adresse email exploitable.")

        name = profile.get("displayName") or f"{profile.get('givenName', '')} {profile.get('surname', '')}".strip() or email.split("@")[0]
        provider_id = profile.get("id")

        return {
            "provider": "microsoft",
            "provider_id": provider_id,
            "email": email,
            "name": name,
            "avatar_url": None,
        }

    # -------------------------------------------------------------------------
    # 3. Méthode Unifiée
    # -------------------------------------------------------------------------

    @classmethod
    def authenticate(cls, provider: str, payload: Any) -> Dict[str, Any]:
        """Routeur strict de validation pour Google ou Microsoft."""
        provider_clean = (provider or "").strip().lower()

        token = getattr(payload, "token", None)
        code = getattr(payload, "code", None)
        redirect_uri = getattr(payload, "redirect_uri", None)
        code_verifier = getattr(payload, "code_verifier", None)

        if provider_clean == "google":
            return cls.verify_google_identity(token=token, code=code, redirect_uri=redirect_uri)
        elif provider_clean == "microsoft":
            return cls.verify_microsoft_identity(token=token, code=code, redirect_uri=redirect_uri, code_verifier=code_verifier)
        else:
            raise ValueError(f"Fournisseur OAuth non pris en charge : '{provider}'. Fournisseurs valides : 'google', 'microsoft'.")
