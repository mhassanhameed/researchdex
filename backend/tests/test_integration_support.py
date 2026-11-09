"""The integration-test database follows the app's Postgres and is never the app's database."""

from __future__ import annotations

from sqlalchemy.engine import make_url

from tests.integration_support import TEST_DATABASE_NAME, derive_test_database_url

APP_URL = "postgresql+asyncpg://alice:s3cret@db.internal:5433/researchdex"


def test_derivation_replaces_only_the_database_name() -> None:
    derived = make_url(derive_test_database_url(APP_URL))
    app = make_url(APP_URL)

    assert derived.database == TEST_DATABASE_NAME
    assert derived.set(database=app.database) == app


def test_derivation_keeps_a_usable_password() -> None:
    assert make_url(derive_test_database_url(APP_URL)).password == "s3cret"


def test_derived_database_is_never_the_app_database() -> None:
    assert make_url(derive_test_database_url(APP_URL)).database != make_url(APP_URL).database
