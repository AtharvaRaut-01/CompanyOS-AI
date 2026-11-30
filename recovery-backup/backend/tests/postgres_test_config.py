"""Fail-closed URL validation for tests that mutate temporary PostgreSQL schemas."""

from __future__ import annotations

import ipaddress

from sqlalchemy import MetaData
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


REQUIRED_TEST_DATABASE = "companyos_test"


def create_postgres_test_schema(connection, base_metadata: MetaData) -> None:
    """Create schema from copied metadata so dialect DDL cannot mutate models."""
    isolated_metadata = MetaData()
    for table in base_metadata.tables.values():
        table.to_metadata(isolated_metadata)
    isolated_metadata.create_all(connection)


def validate_postgres_test_url(raw_url: str | None) -> URL:
    """Return a parsed URL only for the dedicated local retrieval test database."""
    if not raw_url or not raw_url.strip():
        raise ValueError("A dedicated PostgreSQL test database URL is required.")

    try:
        url = make_url(raw_url.strip())
    except (ArgumentError, TypeError, ValueError) as error:
        raise ValueError("The PostgreSQL test database URL is malformed.") from error

    if url.drivername != "postgresql+psycopg":
        raise ValueError("The test URL must use postgresql+psycopg.")
    if url.database != REQUIRED_TEST_DATABASE:
        raise ValueError(
            f"The test URL must explicitly target {REQUIRED_TEST_DATABASE}."
        )
    if not url.host:
        raise ValueError("The test URL must specify a loopback PostgreSQL host.")
    if url.query:
        # Query parameters can override connection destinations (for example
        # libpq host/hostaddr/service), bypassing validation of URL.host.
        raise ValueError("Query parameters are not allowed in the test URL.")

    host = url.host.strip("[]").casefold()
    try:
        is_loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loopback = host == "localhost"
    if not is_loopback:
        raise ValueError("The PostgreSQL test database must be on loopback.")
    return url
