from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path
from typing import Literal, Optional

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from app.config import settings


RoleType = Literal["driver", "spectator", "anonymous"]


class StoredUser(BaseModel):
    username: str
    role: Literal["driver", "spectator"]
    salt: str
    password_hash: str


class AuthStoreState(BaseModel):
    auth_enabled: bool = False
    allow_public_spectator: bool = True
    active_rig_driver: str = ""
    rig_drivers: list[str] = Field(default_factory=list)
    users: dict[str, StoredUser] = Field(default_factory=dict)


class AuthMeResponse(BaseModel):
    auth_enabled: bool
    allow_public_spectator: bool
    authenticated: bool
    username: str
    role: RoleType
    can_edit: bool
    active_rig_driver: str = ""
    rig_drivers: list[str] = Field(default_factory=list)
    users: list[dict[str, str]] = Field(default_factory=list)


class ActiveRigDriverRequest(BaseModel):
    driver_name: str = ""


class RigDriverNameRequest(BaseModel):
    driver_name: str


class LoginRequest(BaseModel):
    username: str
    password: str


class AuthSetupRequest(BaseModel):
    auth_enabled: Optional[bool] = None
    allow_public_spectator: Optional[bool] = None
    driver_username: Optional[str] = None
    driver_password: Optional[str] = None


class CreateUserRequest(BaseModel):
    username: str
    password: str
    role: Literal["driver", "spectator"] = "spectator"


class RenameUserRequest(BaseModel):
    new_username: str


def _hash_password(password: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return dk.hex()


class AuthManager:
    """
    Lightweight local Driver/Admin & Read-Only Spectator authentication manager.
    - Stores salted PBKDF2-SHA256 hashes in data/auth.json (never committed to Git).
    - When auth_enabled=False: seamless full Driver access (no setup friction).
    - When auth_enabled=True & allow_public_spectator=True: anyone on LAN can watch
      read-only (Beobachter) while Driver/Admin actions require login.
    - When auth_enabled=True & allow_public_spectator=False: login required even to watch.
    """

    def __init__(self) -> None:
        self._state: Optional[AuthStoreState] = None
        # token -> (username_key, role, expires_unix_s) persisted in data/auth_sessions.json
        self._sessions: dict[str, tuple[str, Literal["driver", "spectator"], float]] = {}
        self._sessions_loaded: bool = False
        self._active_driver_key: str = ""

    @property
    def _path(self) -> Path:
        return settings.data_dir / "auth.json"

    @property
    def _sessions_path(self) -> Path:
        return settings.data_dir / "auth_sessions.json"

    def _load_sessions(self) -> dict[str, tuple[str, Literal["driver", "spectator"], float]]:
        if self._sessions_loaded:
            return self._sessions
        self._sessions_loaded = True
        now = time.time()
        if self._sessions_path.exists():
            try:
                raw = json.loads(self._sessions_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    loaded: dict[str, tuple[str, Literal["driver", "spectator"], float]] = {}
                    for tok, item in raw.items():
                        if not isinstance(item, dict):
                            continue
                        exp = float(item.get("expires_at") or 0.0)
                        role = item.get("role")
                        uname = str(item.get("username") or "").strip().lower()
                        if exp > now and uname and role in ("driver", "spectator"):
                            loaded[str(tok)] = (uname, role, exp)
                    self._sessions = loaded
            except Exception:
                self._sessions = {}
        return self._sessions

    def _save_sessions(self) -> None:
        now = time.time()
        payload = {
            tok: {"username": uname, "role": role, "expires_at": exp}
            for tok, (uname, role, exp) in self._sessions.items()
            if exp > now
        }
        try:
            self._sessions_path.parent.mkdir(parents=True, exist_ok=True)
            self._sessions_path.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _load(self) -> AuthStoreState:
        if self._state is not None:
            return self._state
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                self._state = AuthStoreState.model_validate(raw)
                return self._state
            except Exception:
                pass
        self._state = AuthStoreState()
        return self._state

    def _save(self) -> None:
        st = self._load()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(st.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")

    def reset_cache(self) -> None:
        self._state = None
        self._sessions.clear()
        self._sessions_loaded = False
        self._active_driver_key = ""

    def get_authenticated_username(self, request: Request) -> str:
        """Returns the real logged-in username when auth is enabled and user is signed in, else ''."""
        st = self._load()
        if not st.auth_enabled:
            return ""
        authenticated, username, _role = self.resolve_identity(request)
        return username if authenticated else ""

    def get_all_rig_drivers(self) -> list[str]:
        """Returns deduplicated list of selectable team/endurance drivers (roster + driver accounts)."""
        st = self._load()
        seen: set[str] = set()
        result: list[str] = []
        candidates = list(st.rig_drivers) + [
            u.username for u in st.users.values() if u.role == "driver"
        ]
        if st.active_rig_driver.strip():
            candidates.append(st.active_rig_driver.strip())
        for name in candidates:
            clean = name.strip()
            if clean and clean.lower() not in seen:
                seen.add(clean.lower())
                result.append(clean)
        return result

    def get_active_driver(self) -> str:
        """
        Returns the explicitly active rig driver (for live SimHub telemetry & endurance stints),
        or '' ('Nicht angemeldet') if nobody is selected at the wheel.
        Works both with login protection enabled AND in single-browser team mode.
        """
        st = self._load()
        return st.active_rig_driver.strip()

    def set_active_rig_driver(self, driver_name: str, request: Request) -> AuthMeResponse:
        self.require_driver(request)
        st = self._load()
        clean = driver_name.strip()[:48]
        st.active_rig_driver = clean
        if clean and not any(d.lower() == clean.lower() for d in st.rig_drivers):
            st.rig_drivers.append(clean)
        self._save()
        return self.get_me(request)

    def add_rig_driver(self, driver_name: str, request: Request) -> AuthMeResponse:
        self.require_driver(request)
        st = self._load()
        clean = driver_name.strip()[:48]
        if not clean:
            raise HTTPException(status_code=400, detail="Fahrername darf nicht leer sein.")
        if not any(d.lower() == clean.lower() for d in st.rig_drivers):
            st.rig_drivers.append(clean)
            self._save()
        return self.get_me(request)

    def remove_rig_driver(self, driver_name: str, request: Request) -> AuthMeResponse:
        self.require_driver(request)
        st = self._load()
        target = driver_name.strip().lower()
        st.rig_drivers = [d for d in st.rig_drivers if d.strip().lower() != target]
        if st.active_rig_driver.strip().lower() == target:
            st.active_rig_driver = ""
        self._save()
        return self.get_me(request)

    def _extract_token(self, request: Request) -> str:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            return auth_header[7:].strip()
        return request.query_params.get("token", "").strip()

    def resolve_identity(self, request: Request) -> tuple[bool, str, RoleType]:
        st = self._load()
        if not st.auth_enabled:
            return (True, "driver", "driver")

        sessions = self._load_sessions()
        token = self._extract_token(request)
        if token and token in sessions:
            uname, role, exp = sessions[token]
            if time.time() < exp and uname in st.users:
                return (True, st.users[uname].username, role)
            sessions.pop(token, None)
            self._save_sessions()

        if st.allow_public_spectator:
            return (False, "Beobachter", "spectator")
        return (False, "", "anonymous")

    def get_me(self, request: Request) -> AuthMeResponse:
        st = self._load()
        authenticated, username, role = self.resolve_identity(request)
        can_edit = (not st.auth_enabled) or (role == "driver")
        user_list = (
            [{"username": u.username, "role": u.role} for u in st.users.values()]
            if can_edit
            else []
        )
        return AuthMeResponse(
            auth_enabled=st.auth_enabled,
            allow_public_spectator=st.allow_public_spectator,
            authenticated=authenticated,
            username=username,
            role=role,
            can_edit=can_edit,
            active_rig_driver=st.active_rig_driver.strip(),
            rig_drivers=self.get_all_rig_drivers(),
            users=user_list,
        )

    def require_driver(self, request: Request) -> str:
        st = self._load()
        if not st.auth_enabled:
            return "driver"
        authenticated, username, role = self.resolve_identity(request)
        if not authenticated or role != "driver":
            raise HTTPException(
                status_code=403,
                detail="Nur im Fahrer-/Admin-Modus erlaubt. Bitte zuerst anmelden.",
            )
        return username

    def require_read_access(self, request: Request) -> RoleType:
        st = self._load()
        if not st.auth_enabled:
            return "driver"
        _auth, _user, role = self.resolve_identity(request)
        if role == "anonymous":
            raise HTTPException(
                status_code=401,
                detail="Anmeldung erforderlich.",
            )
        return role

    def can_access_websocket(self, token: str) -> bool:
        st = self._load()
        if not st.auth_enabled or st.allow_public_spectator:
            return True
        sessions = self._load_sessions()
        tok = (token or "").strip()
        if tok and tok in sessions:
            uname, _role, exp = sessions[tok]
            if time.time() < exp and uname in st.users:
                return True
            sessions.pop(tok, None)
            self._save_sessions()
        return False

    def login(self, username: str, password: str) -> dict:
        st = self._load()
        key = username.strip().lower()
        user = st.users.get(key)
        if not user:
            raise HTTPException(status_code=401, detail="Ungültiger Benutzername oder Passwort.")
        expected = _hash_password(password, user.salt)
        if not hmac.compare_digest(expected, user.password_hash):
            raise HTTPException(status_code=401, detail="Ungültiger Benutzername oder Passwort.")

        sessions = self._load_sessions()
        token = secrets.token_urlsafe(32)
        # Valid for 30 days & persisted across SimHub backend restarts
        sessions[token] = (key, user.role, time.time() + 30 * 86400)
        self._save_sessions()
        if user.role == "driver":
            self._active_driver_key = key
            # Only auto-claim the rig if nobody is currently active at the wheel!
            # Prevents a 2nd browser login from stealing an ongoing stint from Driver A.
            if not st.active_rig_driver.strip():
                st.active_rig_driver = user.username
                if not any(d.lower() == user.username.lower() for d in st.rig_drivers):
                    st.rig_drivers.append(user.username)
                self._save()
        return {"token": token, "username": user.username, "role": user.role}

    def logout(self, request: Request) -> None:
        sessions = self._load_sessions()
        token = self._extract_token(request)
        if token:
            removed = sessions.pop(token, None)
            if removed:
                self._save_sessions()
            if removed and removed[0] == self._active_driver_key:
                # Clear active driver key if no other active token exists for them
                if not any(u == self._active_driver_key for (u, _, _) in sessions.values()):
                    self._active_driver_key = ""

    def configure(self, req: AuthSetupRequest, request: Request) -> AuthMeResponse:
        st = self._load()
        # Once auth is enabled, only a logged-in driver can change auth settings
        if st.auth_enabled:
            self.require_driver(request)

        if req.driver_password is not None and req.driver_password.strip():
            uname = (req.driver_username or "driver").strip()
            key = uname.lower()
            salt = secrets.token_hex(16)
            st.users[key] = StoredUser(
                username=uname,
                role="driver",
                salt=salt,
                password_hash=_hash_password(req.driver_password.strip(), salt),
            )

        if req.allow_public_spectator is not None:
            st.allow_public_spectator = req.allow_public_spectator

        if req.auth_enabled is not None:
            if req.auth_enabled and not any(u.role == "driver" for u in st.users.values()):
                raise HTTPException(
                    status_code=400,
                    detail="Bitte zuerst ein Fahrer-Passwort festlegen, bevor der Login-Modus aktiviert wird.",
                )
            st.auth_enabled = req.auth_enabled

        self._save()
        return self.get_me(request)

    def add_user(self, req: CreateUserRequest, request: Request) -> AuthMeResponse:
        st = self._load()
        if st.auth_enabled:
            self.require_driver(request)
        uname = req.username.strip()
        if not uname or len(req.password.strip()) < 3:
            raise HTTPException(status_code=400, detail="Benutzername und Passwort (min. 3 Zeichen) erforderlich.")
        key = uname.lower()
        salt = secrets.token_hex(16)
        st.users[key] = StoredUser(
            username=uname,
            role=req.role,
            salt=salt,
            password_hash=_hash_password(req.password.strip(), salt),
        )
        self._save()
        return self.get_me(request)

    def delete_user(self, username: str, request: Request) -> AuthMeResponse:
        st = self._load()
        if st.auth_enabled:
            self.require_driver(request)
        key = username.strip().lower()
        target = st.users.get(key)
        if not target:
            raise HTTPException(status_code=404, detail="Benutzer nicht gefunden.")
        if target.role == "driver":
            drivers = [u for u in st.users.values() if u.role == "driver"]
            if len(drivers) <= 1 and st.auth_enabled:
                raise HTTPException(status_code=400, detail="Der letzte Fahrer-Account kann nicht gelöscht werden.")
        st.users.pop(key, None)
        # Invalidate sessions of deleted user
        for tok, (u, _, _) in list(self._sessions.items()):
            if u == key:
                self._sessions.pop(tok, None)
        self._save()
        self._save_sessions()
        return self.get_me(request)

    def rename_user(
        self,
        old_username: str,
        new_username: str,
        request: Request,
    ) -> tuple[AuthMeResponse, str, str]:
        """
        Renames an existing user account cleanly without invalidating active logins.
        Also updates active_rig_driver, rig_drivers roster, and persisted auth_sessions.json.
        Returns `(auth_me, old_display_name, new_display_name)`.
        """
        st = self._load()
        if st.auth_enabled:
            self.require_driver(request)

        old_key = old_username.strip().lower()
        target = st.users.get(old_key)
        if not target:
            raise HTTPException(status_code=404, detail="Benutzer nicht gefunden.")

        new_clean = new_username.strip()[:48]
        if not new_clean or len(new_clean) < 2:
            raise HTTPException(status_code=400, detail="Neuer Benutzername (min. 2 Zeichen) erforderlich.")

        new_key = new_clean.lower()
        if new_key != old_key and new_key in st.users:
            raise HTTPException(status_code=409, detail=f"Benutzername '{new_clean}' existiert bereits.")

        old_display = target.username
        updated_user = StoredUser(
            username=new_clean,
            role=target.role,
            salt=target.salt,
            password_hash=target.password_hash,
        )

        # Preserve order in dict while updating key & display username
        new_users: dict[str, StoredUser] = {}
        for k, u in st.users.items():
            if k == old_key:
                new_users[new_key] = updated_user
            else:
                new_users[k] = u
        st.users = new_users

        # Update active rig driver & rig roster without duplicates
        if st.active_rig_driver.strip().lower() == old_key:
            st.active_rig_driver = new_clean
        new_roster: list[str] = []
        seen_roster: set[str] = set()
        for d in st.rig_drivers:
            mapped = new_clean if d.strip().lower() == old_key else d.strip()
            if mapped and mapped.lower() not in seen_roster:
                seen_roster.add(mapped.lower())
                new_roster.append(mapped)
        st.rig_drivers = new_roster

        # Keep all active login sessions alive under the new username key!
        sessions = self._load_sessions()
        sessions_changed = False
        for tok, (u_key, role, exp) in list(sessions.items()):
            if u_key == old_key:
                sessions[tok] = (new_key, role, exp)
                sessions_changed = True
        if self._active_driver_key == old_key:
            self._active_driver_key = new_key

        self._save()
        if sessions_changed:
            self._save_sessions()
        return self.get_me(request), old_display, new_clean
