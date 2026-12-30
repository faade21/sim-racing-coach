"""
Local host / Docker container password recovery CLI for AI Racing Sim Coach.

Requires direct shell access to the host or container (never exposed over HTTP),
so unauthorized LAN clients cannot reset driver/admin credentials.

Usage:
  Docker:
    docker exec -it sim-racing-coach python -m app.reset_password <username>
    docker exec -it sim-racing-coach python -m app.reset_password --disable-auth
    docker exec -it sim-racing-coach python -m app.reset_password --list

  Local Windows:
    .\\backend\\.venv\\Scripts\\python.exe -m app.reset_password <username>
"""
from __future__ import annotations

import argparse
import getpass
import sys

from app.auth import MIN_PASSWORD_LEN, AuthManager


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.reset_password",
        description="Reset a driver/admin password or disable login protection locally (preserves all data & sessions).",
    )
    parser.add_argument("username", nargs="?", help="Username whose password should be reset (or created as driver).")
    parser.add_argument("password", nargs="?", help=f"New password (min. {MIN_PASSWORD_LEN} chars; prompted securely if omitted).")
    parser.add_argument("--disable-auth", action="store_true", help="Disable login protection without deleting accounts or sessions.")
    parser.add_argument("--list", action="store_true", help="List existing user accounts and auth status.")
    args = parser.parse_args(argv)

    mgr = AuthManager()

    if args.list:
        st = mgr._load()
        print(f"Auth enabled: {st.auth_enabled} | Public spectator: {st.allow_public_spectator}")
        if not st.users:
            print("No user accounts configured.")
        else:
            for u in st.users.values():
                print(f"  - {u.username} ({u.role})")
        return 0

    if args.disable_auth:
        mgr.disable_auth_cli()
        print("OK: Login protection disabled (all accounts, drivers, and sessions preserved).")
        return 0

    username = (args.username or "").strip()
    if not username:
        try:
            username = input("Username to reset (or create as driver): ").strip()
        except EOFError:
            print("ERROR: Username required.", file=sys.stderr)
            return 1
    if len(username) < 2:
        print("ERROR: Username must be at least 2 characters.", file=sys.stderr)
        return 1

    new_password = (args.password or "").strip()
    if not new_password:
        pw1 = getpass.getpass(f"New password for '{username}' (min. {MIN_PASSWORD_LEN} chars): ")
        pw2 = getpass.getpass("Confirm new password: ")
        if pw1 != pw2:
            print("ERROR: Passwords do not match.", file=sys.stderr)
            return 1
        new_password = pw1.strip()

    try:
        display = mgr.reset_password_cli(username, new_password)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"OK: Password updated for '{display}'. Existing sessions for this user were revoked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
