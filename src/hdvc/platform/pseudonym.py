"""Pseudonymisation with a keyed hash.

An identifier is replaced by HMAC-SHA-256(key, "<domain>:<identifier>"), cut to 16
hexadecimal characters (64 bits). Without the key the pseudonym cannot be reversed or
recomputed from a guessed identifier, which is what separates pseudonymisation from a
plain hash (GDPR Article 4(5); EDPB Guidelines 01/2025 on pseudonymisation, section 3).
The domain ("patient", "encounter", "employee", ...) makes equal strings from different
registers yield different pseudonyms. Pseudonymised data are still personal data under
the GDPR; the key and the re-identification table (schema `vault`) are kept apart.
"""

from __future__ import annotations

import hashlib
import hmac
import os

import pyarrow as pa

LENGTH = 16


def key_from_env(key_env: str, demo_key: str | None = None) -> tuple[bytes, bool]:
    """The key from the environment, or the documented demo key. Returns (key, is_demo)."""
    value = os.environ.get(key_env)
    if value:
        return value.encode("utf-8"), False
    if demo_key is None:
        raise RuntimeError(f"pseudonymisation key not set: environment variable {key_env}")
    return demo_key.encode("utf-8"), True


def pseudonym(key: bytes, domain: str, value: str | None, length: int = LENGTH) -> str | None:
    if value is None:
        return None
    return hmac.new(key, f"{domain}:{value}".encode(), hashlib.sha256).hexdigest()[:length]


def arrow_udf(key: bytes, length: int = LENGTH):
    """A vectorised DuckDB function pseudonym(domain, value) over Arrow arrays."""

    def udf(domain: pa.Array, value: pa.Array) -> pa.Array:
        return pa.array([pseudonym(key, d, v, length) if d is not None else None
                         for d, v in zip(domain.to_pylist(), value.to_pylist(), strict=True)], pa.string())

    return udf


def register(con, key: bytes, length: int = LENGTH) -> None:
    from duckdb import sqltypes as t

    con.create_function("pseudonym", arrow_udf(key, length), [t.VARCHAR, t.VARCHAR], t.VARCHAR,
                        type="arrow", null_handling="special", side_effects=False)
