"""Helpers for credential expansion and error-message sanitization.

Passwords may reference environment variables (${VAR} syntax) so a
config file never needs to hold a plaintext secret. Connection strings
and duckdb error messages can echo passwords back; sanitize_message
strips every rendering the codebase produces before text reaches logs
or summary files (issue #108)."""

import os
import re
from urllib.parse import quote

_ENV_REFERENCE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def expand_password(value):
    """Expand ${VAR} environment references in a password value.

    Values without ${...} references pass through unchanged, so plain
    passwords keep working. A referenced variable that is not set is an
    error instead of a silent empty substitution, so a typo never sends
    a blank password to the server. The credentials object itself is
    never mutated: ${VAR} stays literal in saved configs."""
    if not isinstance(value, str):
        return value

    def substitute(match):
        name = match.group(1)
        resolved = os.environ.get(name)
        if resolved is None:
            raise ValueError(f"Environment variable {name} referenced in the password is not set")
        return resolved

    return _ENV_REFERENCE.sub(substitute, value)


def sanitize_message(message: str, secrets) -> str:
    """Remove known password renderings from an error message.

    The codebase renders a password in up to four forms: raw, URL-quoted
    (mysql URI), with doubled single quotes (SQL string literals) and
    backslash-escaped (libpq conninfo). Every non-empty variant of every
    secret is replaced with ***; unknown renderings cannot be detected,
    which is why passwords are also never logged by callers."""
    for secret in secrets:
        if not isinstance(secret, str) or not secret:
            continue
        variants = (
            secret,
            quote(secret, safe=""),
            secret.replace("'", "''"),
            secret.replace("\\", "\\\\").replace("'", "\\'"),
        )
        for variant in variants:
            if variant:
                message = message.replace(variant, "***")
    return message
