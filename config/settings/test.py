"""Settings for pytest: base settings, made fast and self-contained."""

import os

# Lets the suite run without a .env (e.g. in CI). DATABASE_URL must still point at Postgres.
os.environ.setdefault("SECRET_KEY", "insecure-test-key")

from .base import *  # noqa: E402, F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
