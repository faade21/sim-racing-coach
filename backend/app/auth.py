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

from app.config import chmod_private, settings


RoleType = Literal["driver", "spectator", "anonymous"]
InstallVariantType = Literal["local", "docker"]
MIN_PASSWORD_LEN = 10
LOGIN_RATE_WINDOW_S = 300.0
LOGIN_MAX_ATTEMPTS_PER_ACCOUNT = 10
LOGIN_MAX_ATTEMPTS_PER_IP = 25


class StoredUser(BaseModel):
    username: str
    role: Literal["driver", "spectator"]
    salt: str
    password_hash: str


class AuthStoreState(BaseModel):
    auth_enabled: bool = False
    allow_public_spectator: bool = True
    setup_completed: bool = False
    installation_variant: InstallVariantType = "local"
    active_rig_driver: str = ""
    rig_drivers: list[str] = Field(default_factory=list)
    users: dict[str, StoredUser] = Field(default_factory=dict)


class AuthMeResponse(BaseModel):
    auth_enabled: bool
    allow_public_spectator: bool
    setup_completed: bool = False
    setup_required: bool = False
    installation_variant: InstallVariantType = "local"
    authenticated: bool
    username: str
    role: RoleType
    can_edit: bool
    active_rig_driver: str = ""
    rig_drivers: list[str] = Field(default_factory=list)
    users: list[dict[str, str]] = Field(default_factory=list)


class FirstSetupRequest(BaseModel):
    username: str
    password: str = ""
    auth_enabled: bool = True
    allow_public_spectator: bool = True
    language: Literal["de", "en"] = "en"
    ai_provider: Literal["gemini", "openai_compatible"] = "gemini"
    ai_api_key: str = ""
    installation_variant: InstallVariantType = "local"
    gt7_udp_enabled: bool = False
    gt7_playstation_ip: str = ""
    gt7_relay_enabled: bool = False
    gt7_relay_target_host: str = ""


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
        # In-memory sliding-window failed login tracking
        self._failed_by_account: dict[tuple[str, str], list[float]] = {}
        self._failed_by_ip: dict[str, list[float]] = {}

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
            chmod_private(self._sessions_path)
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
        chmod_private(self._path)

    def reset_cache(self) -> None:
        self._state = None
        self._sessions.clear()
        self._sessions_loaded = False
        self._active_driver_key = ""
        self._failed_by_account.clear()
        self._failed_by_ip.clear()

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
        return ""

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

    def is_setup_required(self) -> bool:
        """
        Returns True ONLY on a genuinely fresh, unconfigured installation so existing
        deployments upgrading to v1.0 are never unexpectedly interrupted by the wizard.
        """
        st = self._load()
        if st.setup_completed:
            return False
        if st.users or st.active_rig_driver.strip() or st.rig_drivers:
            return False
        try:
            if settings.get_public_ai_settings().ai_api_key_set:
                return False
            if settings.get_gt7_udp_settings().enabled:
                return False
        except Exception:
            pass
        return True

    def get_me(self, request: Request) -> AuthMeResponse:
        st = self._load()
        authenticated, username, role = self.resolve_identity(request)
        can_edit = (not st.auth_enabled) or (role == "driver")
        user_list = (
            [{"username": u.username, "role": u.role} for u in st.users.values()]
            if can_edit
            else []
        )
        setup_req = self.is_setup_required()
        return AuthMeResponse(
            auth_enabled=st.auth_enabled,
            allow_public_spectator=st.allow_public_spectator,
            setup_completed=st.setup_completed or (not setup_req),
            setup_required=setup_req,
            installation_variant=st.installation_variant,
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

    def _prune_attempts(self, timestamps: list[float], now: float) -> list[float]:
        cutoff = now - LOGIN_RATE_WINDOW_S
        return [t for t in timestamps if t >= cutoff]

    def _check_login_rate_limit(self, client_ip: str, account_key: str) -> None:
        now = time.monotonic()
        ip_key = (client_ip or "unknown").strip() or "unknown"
        acct_pair = (ip_key, account_key)

        ip_hits = self._prune_attempts(self._failed_by_ip.get(ip_key, []), now)
        if ip_hits:
            self._failed_by_ip[ip_key] = ip_hits
        else:
            self._failed_by_ip.pop(ip_key, None)

        acct_hits = self._prune_attempts(self._failed_by_account.get(acct_pair, []), now)
        if acct_hits:
            self._failed_by_account[acct_pair] = acct_hits
        else:
            self._failed_by_account.pop(acct_pair, None)

        if len(acct_hits) >= LOGIN_MAX_ATTEMPTS_PER_ACCOUNT or len(ip_hits) >= LOGIN_MAX_ATTEMPTS_PER_IP:
            raise HTTPException(
                status_code=429,
                detail="Zu viele fehlgeschlagene Anmeldeversuche. Bitte in einigen Minuten erneut versuchen.",
            )

    def _record_login_failure(self, client_ip: str, account_key: str) -> None:
        now = time.monotonic()
        ip_key = (client_ip or "unknown").strip() or "unknown"
        acct_pair = (ip_key, account_key)
        self._failed_by_ip.setdefault(ip_key, []).append(now)
        self._failed_by_account.setdefault(acct_pair, []).append(now)

    def login(self, username: str, password: str, client_ip: str = "") -> dict:
        st = self._load()
        key = username.strip().lower()
        self._check_login_rate_limit(client_ip, key)
        user = st.users.get(key)
        if not user:
            self._record_login_failure(client_ip, key)
            raise HTTPException(status_code=401, detail="Ungültiger Benutzername oder Passwort.")
        expected = _hash_password(password, user.salt)
        if not hmac.compare_digest(expected, user.password_hash):
            self._record_login_failure(client_ip, key)
            raise HTTPException(status_code=401, detail="Ungültiger Benutzername oder Passwort.")

        ip_key = (client_ip or "unknown").strip() or "unknown"
        self._failed_by_account.pop((ip_key, key), None)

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
            pw = req.driver_password.strip()
            if len(pw) < MIN_PASSWORD_LEN:
                raise HTTPException(
                    status_code=400,
                    detail=f"Passwort muss mindestens {MIN_PASSWORD_LEN} Zeichen lang sein.",
                )
            uname = (req.driver_username or "driver").strip()
            if len(uname) < 2:
                raise HTTPException(status_code=400, detail="Benutzername (min. 2 Zeichen) erforderlich.")
            key = uname.lower()
            salt = secrets.token_hex(16)
            st.users[key] = StoredUser(
                username=uname,
                role="driver",
                salt=salt,
                password_hash=_hash_password(pw, salt),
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

        st.setup_completed = True
        self._save()
        return self.get_me(request)

    def complete_first_setup(
        self,
        req: FirstSetupRequest,
        request: Request,
    ) -> tuple[AuthMeResponse, Optional[str]]:
        """
        Atomically completes the First-Run Setup Wizard (creates primary driver account,
        configures login/spectator flags, stores installation variant, and returns an
        active Bearer session token when login protection is enabled).
        """
        st = self._load()
        if not self.is_setup_required() and st.auth_enabled:
            self.require_driver(request)

        uname = req.username.strip()[:48]
        if len(uname) < 2:
            raise HTTPException(
                status_code=400,
                detail="Fahrer-/Benutzername muss mindestens 2 Zeichen lang sein.",
            )

        pw = req.password.strip()
        key = uname.lower()
        existing_user = st.users.get(key)

        if req.auth_enabled:
            if pw:
                if len(pw) < MIN_PASSWORD_LEN:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Passwort muss mindestens {MIN_PASSWORD_LEN} Zeichen lang sein.",
                    )
            elif existing_user is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"Bitte ein Passwort (mind. {MIN_PASSWORD_LEN} Zeichen) festlegen oder Login-Schutz abwählen.",
                )

        if pw:
            if len(pw) < MIN_PASSWORD_LEN:
                raise HTTPException(
                    status_code=400,
                    detail=f"Passwort muss mindestens {MIN_PASSWORD_LEN} Zeichen lang sein.",
                )
            salt = secrets.token_hex(16)
            st.users[key] = StoredUser(
                username=uname,
                role="driver",
                salt=salt,
                password_hash=_hash_password(pw, salt),
            )

        st.active_rig_driver = uname
        if not any(d.lower() == key for d in st.rig_drivers):
            st.rig_drivers.append(uname)

        st.auth_enabled = bool(req.auth_enabled)
        st.allow_public_spectator = bool(req.allow_public_spectator)
        st.installation_variant = req.installation_variant
        st.setup_completed = True
        self._save()

        issued_token: Optional[str] = None
        if st.auth_enabled and key in st.users:
            sessions = self._load_sessions()
            issued_token = secrets.token_urlsafe(32)
            sessions[issued_token] = (key, "driver", time.time() + 30 * 86400)
            self._active_driver_key = key
            self._save_sessions()

        # Build response reflecting the newly authenticated driver immediately
        me = AuthMeResponse(
            auth_enabled=st.auth_enabled,
            allow_public_spectator=st.allow_public_spectator,
            setup_completed=True,
            setup_required=False,
            installation_variant=st.installation_variant,
            authenticated=True,
            username=uname if st.auth_enabled else "driver",
            role="driver",
            can_edit=True,
            active_rig_driver=st.active_rig_driver.strip(),
            rig_drivers=self.get_all_rig_drivers(),
            users=[{"username": u.username, "role": u.role} for u in st.users.values()],
        )
        return me, issued_token

    def reset_password_cli(self, username: str, new_password: str, role: Literal["driver", "spectator"] = "driver") -> str:
        """Local host/container recovery helper: resets or creates a user password without touching sessions/data."""
        uname = username.strip()[:48]
        pw = new_password.strip()
        if len(uname) < 2:
            raise ValueError("Username must be at least 2 characters.")
        if len(pw) < MIN_PASSWORD_LEN:
            raise ValueError(f"Password must be at least {MIN_PASSWORD_LEN} characters.")
        st = self._load()
        key = uname.lower()
        existing = st.users.get(key)
        target_role = existing.role if existing is not None else role
        display_name = existing.username if existing is not None else uname
        salt = secrets.token_hex(16)
        st.users[key] = StoredUser(
            username=display_name,
            role=target_role,
            salt=salt,
            password_hash=_hash_password(pw, salt),
        )
        st.setup_completed = True
        self._save()
        # Invalidate old sessions for that user so compromised tokens stop working
        sessions = self._load_sessions()
        changed = False
        for tok, (u_key, _, _) in list(sessions.items()):
            if u_key == key:
                sessions.pop(tok, None)
                changed = True
        if changed:
            self._save_sessions()
        return display_name

    def disable_auth_cli(self) -> None:
        """Local host/container recovery helper: disables login requirement while preserving all accounts & data."""
        st = self._load()
        st.auth_enabled = False
        self._save()

    def add_user(self, req: CreateUserRequest, request: Request) -> AuthMeResponse:
        st = self._load()
        if st.auth_enabled:
            self.require_driver(request)
        uname = req.username.strip()
        if len(uname) < 2 or len(req.password.strip()) < MIN_PASSWORD_LEN:
            raise HTTPException(
                status_code=400,
                detail=f"Benutzername (min. 2 Zeichen) und Passwort (min. {MIN_PASSWORD_LEN} Zeichen) erforderlich.",
            )
        key = uname.lower()
        salt = secrets.token_hex(16)
        st.users[key] = StoredUser(
            username=uname,
            role=req.role,
            salt=salt,
            password_hash=_hash_password(req.password.strip(), salt),
        )
        st.setup_completed = True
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
