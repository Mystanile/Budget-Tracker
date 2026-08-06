"""Generate the two secrets a protected deployment needs.

    uv run python -m scripts.hash_password

Prompts without echoing, so the password never lands in your shell history.
"""

import getpass
import secrets

from app.security import hash_password, verify_password


def main() -> None:
    password = getpass.getpass("Password: ")
    if not password:
        raise SystemExit("Nothing entered.")
    if password != getpass.getpass("Again: "):
        raise SystemExit("Those did not match.")

    if len(password) < 12:
        print(
            "\nWarning: that is under 12 characters. This login is the only "
            "thing between the internet and your financial records, and the "
            "hash slows guessing down rather than stopping it.\n"
        )

    encoded = hash_password(password)
    assert verify_password(password, encoded), "hash failed to verify itself"

    print("\nSet these two values on your host (and never commit them):\n")
    print(f"AUTH_PASSWORD_HASH={encoded}")
    print(f"SESSION_SECRET={secrets.token_urlsafe(48)}")
    print("\nLeaving AUTH_PASSWORD_HASH unset keeps login off, which is what you want locally.")


if __name__ == "__main__":
    main()
