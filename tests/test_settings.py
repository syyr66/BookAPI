from django.conf import settings


def test_silk_never_loads_under_pytest():
    # silk writes rows on every request and would break query-count assertions,
    # even when a developer's .env has ENABLE_SILK=True
    assert settings.ENABLE_SILK is False
    assert "silk" not in settings.INSTALLED_APPS
    assert "silk.middleware.SilkyMiddleware" not in settings.MIDDLEWARE


def test_runs_on_postgres():
    # semantic search needs pgvector, so tests never fall back to SQLite
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
