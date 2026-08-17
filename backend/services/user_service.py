"""Service de gestion des utilisateurs et d'authentification SQLite pour VERMEG Legal Advisor AI."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("user_service")

# Emplacement de la base de données SQLite
DB_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
DB_PATH = os.path.join(DB_DIR, "users.db")


class UserService:
    """Gestionnaire de persistance SQLite pour les utilisateurs, rôles et sessions."""

    @classmethod
    def get_connection(cls) -> sqlite3.Connection:
        """Ouvre une connexion à la base de données SQLite avec row_factory."""
        os.makedirs(DB_DIR, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @classmethod
    def init_db(cls) -> None:
        """Initialise les tables de la base de données SQLite et crée les comptes par défaut si nécessaire."""
        os.makedirs(DB_DIR, exist_ok=True)
        with cls.get_connection() as conn:
            # Table des utilisateurs
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL COLLATE NOCASE,
                    hashed_password TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'admin', 'juriste')),
                    created_at TEXT NOT NULL,
                    avatar_url TEXT,
                    preferences_json TEXT NOT NULL,
                    last_seen_at TEXT
                );
                """
            )

            # Migration douce si les colonnes nécessaires n'existent pas encore
            cursor_cols = conn.execute("PRAGMA table_info(users)")
            existing_cols = [c["name"] for c in cursor_cols.fetchall()]
            if "last_seen_at" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN last_seen_at TEXT;")
            if "auth_provider" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN auth_provider TEXT DEFAULT 'local';")
            if "oauth_provider_id" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN oauth_provider_id TEXT;")

            # Table des sessions actives
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                """
            )

            # Vérification et création des comptes d'amorce par défaut
            cursor = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin'")
            row = cursor.fetchone()
            if not row or row["count"] == 0:
                logger.info("Initialisation du premier compte Administrateur par défaut (admin@vermeg.com)...")
                cls._seed_default_users(conn)

    @classmethod
    def _seed_default_users(cls, conn: sqlite3.Connection) -> None:
        """Crée les comptes de démonstration sécurisés lors de la première initialisation."""
        now = datetime.now(timezone.utc).isoformat()
        default_pref = json.dumps(
            {
                "theme": "dark",
                "language": "fr",
                "emailNotifications": True,
                "defaultUseLlm": True,
            },
            ensure_ascii=False,
        )

        users_to_seed = [
            (
                "usr_admin_salah",
                "Mohamed Salah Ammiche",
                "MohamedSalah.ammiche@esprit.tn",
                cls.hash_password("salahamm2004"),
                "admin",
                now,
                None,
                default_pref,
            ),
        ]

        conn.executemany(
            """
            INSERT OR IGNORE INTO users (id, name, email, hashed_password, role, created_at, avatar_url, preferences_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            users_to_seed,
        )
        conn.commit()

    # --- Sécurité des mots de passe (PBKDF2-HMAC-SHA256) ---

    @staticmethod
    def hash_password(password: str) -> str:
        """Hache un mot de passe avec PBKDF2-HMAC-SHA256 et un sel aléatoire de 16 octets."""
        salt = secrets.token_hex(16)
        iterations = 100_000
        key = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt),
            iterations,
        )
        return f"pbkdf2_sha256${iterations}${salt}${key.hex()}"

    @staticmethod
    def verify_password(plain_password: str, hashed_password: str) -> bool:
        """Vérifie un mot de passe en clair contre son empreinte hachée en temps constant."""
        try:
            parts = hashed_password.split("$")
            if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
                return False
            iterations = int(parts[1])
            salt = parts[2]
            stored_key = parts[3]

            computed_key = hashlib.pbkdf2_hmac(
                "sha256",
                plain_password.encode("utf-8"),
                bytes.fromhex(salt),
                iterations,
            ).hex()

            return hmac.compare_digest(stored_key, computed_key)
        except Exception as e:
            logger.error(f"Erreur vérification mot de passe: {e}")
            return False

    # --- Gestion des utilisateurs ---

    @classmethod
    def create_user(
        cls,
        name: str,
        email: str,
        password: str,
        role: str = "user",
        preferences: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Crée un nouvel utilisateur dans la base SQLite."""
        cleaned_email = email.strip().lower()
        cleaned_name = name.strip()

        if role not in ("user", "admin", "juriste"):
            role = "user"

        pref = preferences or {
            "theme": "dark",
            "language": "fr",
            "emailNotifications": True,
            "defaultUseLlm": True,
        }

        user_id = f"usr_{secrets.token_hex(8)}"
        created_at = datetime.now(timezone.utc).isoformat()
        hashed_pwd = cls.hash_password(password)
        pref_json = json.dumps(pref, ensure_ascii=False)

        with cls.get_connection() as conn:
            # Vérifier l'unicité de l'email
            cursor = conn.execute("SELECT id FROM users WHERE email = ? COLLATE NOCASE", (cleaned_email,))
            if cursor.fetchone():
                raise ValueError("Un compte existe déjà avec cette adresse email.")

            conn.execute(
                """
                INSERT INTO users (id, name, email, hashed_password, role, created_at, avatar_url, preferences_json, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (user_id, cleaned_name, cleaned_email, hashed_pwd, role, created_at, None, pref_json, created_at),
            )
            conn.commit()

        return {
            "id": user_id,
            "name": cleaned_name,
            "email": cleaned_email,
            "role": role,
            "created_at": created_at,
            "avatar_url": None,
            "preferences": pref,
            "is_online": True,
            "last_seen_at": created_at,
        }

    @classmethod
    def find_or_create_oauth_user(
        cls,
        email: str,
        name: str,
        avatar_url: Optional[str] = None,
        provider: str = "google",
        provider_id: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], str]:
        """Recherche ou crée un utilisateur authentifié via OAuth (Google ou Microsoft) et génère une session interne."""
        cleaned_email = email.strip().lower()
        cleaned_name = name.strip() or cleaned_email.split("@")[0]
        cleaned_provider = provider.strip().lower()
        if cleaned_provider not in ("google", "microsoft"):
            raise ValueError(f"Fournisseur OAuth non autorisé : '{provider}'")

        now_iso = datetime.now(timezone.utc).isoformat()

        with cls.get_connection() as conn:
            # 1. Vérifier si un compte existe déjà avec cet email
            cursor = conn.execute(
                """
                SELECT id, name, email, role, created_at, avatar_url, preferences_json, last_seen_at, auth_provider, oauth_provider_id
                FROM users WHERE email = ? COLLATE NOCASE;
                """,
                (cleaned_email,),
            )
            row = cursor.fetchone()

            if row:
                user_id = row["id"]
                existing_role = row["role"]  # Préserve strictement le rôle existant (admin, juriste ou user)
                existing_avatar = row["avatar_url"]
                new_avatar = avatar_url if avatar_url else existing_avatar

                # Mise à jour des informations de connexion et avatar si applicable
                conn.execute(
                    """
                    UPDATE users
                    SET last_seen_at = ?,
                        avatar_url = COALESCE(avatar_url, ?),
                        auth_provider = COALESCE(auth_provider, ?),
                        oauth_provider_id = COALESCE(oauth_provider_id, ?)
                    WHERE id = ?;
                    """,
                    (now_iso, new_avatar, cleaned_provider, provider_id, user_id),
                )
                conn.commit()

                try:
                    pref = json.loads(row["preferences_json"])
                except Exception:
                    pref = {"theme": "dark", "language": "fr", "emailNotifications": True, "defaultUseLlm": True}

                user_dict = {
                    "id": user_id,
                    "name": row["name"],
                    "email": row["email"],
                    "role": existing_role,
                    "created_at": row["created_at"],
                    "avatar_url": new_avatar,
                    "preferences": pref,
                    "is_online": True,
                    "last_seen_at": now_iso,
                }
            else:
                # 2. Création d'un nouveau compte avec le rôle 'user'
                user_id = f"usr_{secrets.token_hex(8)}"
                default_pref = {
                    "theme": "dark",
                    "language": "fr",
                    "emailNotifications": True,
                    "defaultUseLlm": True,
                }
                pref_json = json.dumps(default_pref, ensure_ascii=False)
                # Mot de passe aléatoire hautement sécurisé (inutilisable en connexion classique)
                unusable_hash = cls.hash_password(secrets.token_urlsafe(32))

                conn.execute(
                    """
                    INSERT INTO users (id, name, email, hashed_password, role, created_at, avatar_url, preferences_json, last_seen_at, auth_provider, oauth_provider_id)
                    VALUES (?, ?, ?, ?, 'user', ?, ?, ?, ?, ?, ?);
                    """,
                    (user_id, cleaned_name, cleaned_email, unusable_hash, now_iso, avatar_url, pref_json, now_iso, cleaned_provider, provider_id),
                )
                conn.commit()

                user_dict = {
                    "id": user_id,
                    "name": cleaned_name,
                    "email": cleaned_email,
                    "role": "user",
                    "created_at": now_iso,
                    "avatar_url": avatar_url,
                    "preferences": default_pref,
                    "is_online": True,
                    "last_seen_at": now_iso,
                }

        # 3. Création de la session interne existante
        session_token = cls.create_session(user_id)
        return user_dict, session_token

    @classmethod
    def authenticate_user(cls, email: str, password: str) -> Optional[Dict[str, Any]]:
        """Vérifie l'email et le mot de passe, et retourne le profil utilisateur (sans mot de passe)."""
        cleaned_email = email.strip().lower()
        now_iso = datetime.now(timezone.utc).isoformat()
        with cls.get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT id, name, email, hashed_password, role, created_at, avatar_url, preferences_json, last_seen_at
                FROM users WHERE email = ? COLLATE NOCASE;
                """,
                (cleaned_email,),
            )
            row = cursor.fetchone()
            if not row:
                return None

            if not cls.verify_password(password, row["hashed_password"]):
                return None

            # Met à jour la dernière activité
            conn.execute("UPDATE users SET last_seen_at = ? WHERE id = ?", (now_iso, row["id"]))
            conn.commit()

            try:
                preferences = json.loads(row["preferences_json"])
            except Exception:
                preferences = {"theme": "dark", "language": "fr", "emailNotifications": True, "defaultUseLlm": True}

            return {
                "id": row["id"],
                "name": row["name"],
                "email": row["email"],
                "role": row["role"],
                "created_at": row["created_at"],
                "avatar_url": row["avatar_url"],
                "preferences": preferences,
                "is_online": True,
                "last_seen_at": now_iso,
            }

    @classmethod
    def get_user_by_id(cls, user_id: str) -> Optional[Dict[str, Any]]:
        """Récupère un utilisateur par son ID (sans mot de passe)."""
        with cls.get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT id, name, email, role, created_at, avatar_url, preferences_json
                FROM users WHERE id = ?;
                """,
                (user_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None

            try:
                preferences = json.loads(row["preferences_json"])
            except Exception:
                preferences = {"theme": "dark", "language": "fr", "emailNotifications": True, "defaultUseLlm": True}

            return {
                "id": row["id"],
                "name": row["name"],
                "email": row["email"],
                "role": row["role"],
                "created_at": row["created_at"],
                "avatar_url": row["avatar_url"],
                "preferences": preferences,
            }

    @classmethod
    def update_user_profile(
        cls,
        user_id: str,
        name: Optional[str] = None,
        avatar_url: Optional[str] = None,
        preferences: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Met à jour le profil ou les préférences d'un utilisateur (rôle non modifiable par l'utilisateur)."""
        with cls.get_connection() as conn:
            cursor = conn.execute(
                "SELECT id, name, email, role, created_at, avatar_url, preferences_json FROM users WHERE id = ?",
                (user_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None

            new_name = name.strip() if name is not None else row["name"]
            new_avatar = avatar_url if avatar_url is not None else row["avatar_url"]

            try:
                current_pref = json.loads(row["preferences_json"])
            except Exception:
                current_pref = {}

            if preferences:
                current_pref.update(preferences)

            new_pref_json = json.dumps(current_pref, ensure_ascii=False)

            conn.execute(
                """
                UPDATE users
                SET name = ?, avatar_url = ?, preferences_json = ?
                WHERE id = ?;
                """,
                (new_name, new_avatar, new_pref_json, user_id),
            )
            conn.commit()

            return {
                "id": row["id"],
                "name": new_name,
                "email": row["email"],
                "role": row["role"],
                "created_at": row["created_at"],
                "avatar_url": new_avatar,
                "preferences": current_pref,
            }

    @classmethod
    def list_all_users(cls) -> List[Dict[str, Any]]:
        """Retourne la liste de tous les utilisateurs avec leur statut en ligne en temps réel."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with cls.get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT 
                    u.id, u.name, u.email, u.role, u.created_at, u.avatar_url, u.preferences_json, u.last_seen_at,
                    COUNT(s.token) as active_sessions_count
                FROM users u
                LEFT JOIN sessions s ON u.id = s.user_id AND s.expires_at > ?
                GROUP BY u.id
                ORDER BY u.created_at DESC;
                """,
                (now_iso,),
            )
            rows = cursor.fetchall()
            users = []
            for row in rows:
                try:
                    pref = json.loads(row["preferences_json"])
                except Exception:
                    pref = {}

                is_online = (row["active_sessions_count"] or 0) > 0
                last_seen = row["last_seen_at"] or row["created_at"]

                users.append(
                    {
                        "id": row["id"],
                        "name": row["name"],
                        "email": row["email"],
                        "role": row["role"],
                        "created_at": row["created_at"],
                        "avatar_url": row["avatar_url"],
                        "preferences": pref,
                        "is_online": is_online,
                        "last_seen_at": last_seen,
                    }
                )
            return users

    # --- Gestion des sessions ---

    @classmethod
    def create_session(cls, user_id: str, duration_days: int = 7) -> str:
        """Génère un jeton de session cryptographique et l'enregistre dans SQLite."""
        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(days=duration_days)).isoformat()
        created_at = now.isoformat()

        with cls.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO sessions (token, user_id, created_at, expires_at)
                VALUES (?, ?, ?, ?);
                """,
                (token, user_id, created_at, expires_at),
            )
            # Met à jour last_seen_at pour l'utilisateur
            conn.execute("UPDATE users SET last_seen_at = ? WHERE id = ?", (created_at, user_id))
            conn.commit()

        return token

    @classmethod
    def get_user_from_session(cls, token: str) -> Optional[Dict[str, Any]]:
        """Valide un jeton de session et retourne l'utilisateur correspondant si valide et non expiré."""
        if not token:
            return None

        now_iso = datetime.now(timezone.utc).isoformat()
        with cls.get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT s.token, s.expires_at, u.id, u.name, u.email, u.role, u.created_at, u.avatar_url, u.preferences_json, u.last_seen_at
                FROM sessions s
                JOIN users u ON s.user_id = u.id
                WHERE s.token = ?;
                """,
                (token,),
            )
            row = cursor.fetchone()
            if not row:
                return None

            if row["expires_at"] < now_iso:
                # Session expirée -> nettoyage
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None

            # Met à jour l'horodatage de dernière activité
            conn.execute("UPDATE users SET last_seen_at = ? WHERE id = ?", (now_iso, row["id"]))
            conn.commit()

            try:
                preferences = json.loads(row["preferences_json"])
            except Exception:
                preferences = {"theme": "dark", "language": "fr", "emailNotifications": True, "defaultUseLlm": True}

            return {
                "id": row["id"],
                "name": row["name"],
                "email": row["email"],
                "role": row["role"],
                "created_at": row["created_at"],
                "avatar_url": row["avatar_url"],
                "preferences": preferences,
                "is_online": True,
                "last_seen_at": now_iso,
            }

    @classmethod
    def delete_session(cls, token: str) -> bool:
        """Supprime une session active lors de la déconnexion."""
        with cls.get_connection() as conn:
            cursor = conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
            return cursor.rowcount > 0
