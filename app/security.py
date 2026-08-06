"""Password hashing for the single-user login.

There is one password, and it never touches the database — it lives as a hash
in configuration. Storing a hash rather than the password itself means a leaked
environment file, log line, or deploy log does not hand over the password
itself, only something expensive to reverse.

scrypt comes from the standard library and is deliberately slow and
memory-hard, which is the point: it makes guessing expensive. That cost also
acts as built-in rate limiting on the login endpoint.
"""

import base64
import hashlib
import secrets

# Roughly 16MB and ~100ms per attempt on ordinary hardware. High enough to make
# brute force painful, low enough not to be a denial-of-service lever itself.
_N = 2**14
_R = 8
_P = 1
_DKLEN = 32
_MAXMEM = 64 * 1024 * 1024


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_N,
        r=_R,
        p=_P,
        dklen=_DKLEN,
        maxmem=_MAXMEM,
    )


def hash_password(password: str) -> str:
    """Produce a `scrypt$salt$key` string to put in configuration."""
    if not password:
        raise ValueError("Password cannot be empty.")

    salt = secrets.token_bytes(16)
    key = _derive(password, salt)
    return "scrypt${}${}".format(
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(key).decode("ascii"),
    )


def verify_password(password: str, encoded: str) -> bool:
    """Check a password against a stored hash.

    Returns False rather than raising on a malformed hash: a broken
    configuration value must not become a way in.
    """
    if not password or not encoded:
        return False

    try:
        scheme, salt_b64, key_b64 = encoded.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64, validate=True)
        expected = base64.b64decode(key_b64, validate=True)
    except (ValueError, TypeError):
        return False

    # compare_digest rather than ==: a plain comparison returns early on the
    # first differing byte, and the timing difference leaks how much of a guess
    # was correct.
    return secrets.compare_digest(_derive(password, salt), expected)
