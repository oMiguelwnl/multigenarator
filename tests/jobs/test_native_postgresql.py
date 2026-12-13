"""Real PostgreSQL migration/backup gate; CI supplies two disposable empty databases."""

import os

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from alembic import command
from multilang.services.native_migration import (
    BackupService,
    MigrationService,
    database_fingerprint,
    native_alembic_config,
)


@pytest.mark.timeout(300)
@pytest.mark.parametrize("revision", ["20260913_21", "20261111_21a"])
def test_postgresql_native_upgrade_backup_restore_and_downgrade(tmp_path, revision):
    source_url = os.environ.get("MULTILANG_TEST_POSTGRES_SOURCE_URL")
    clone_url = os.environ.get("MULTILANG_TEST_POSTGRES_CLONE_URL")
    if not source_url or not clone_url:
        pytest.skip("requires two disposable PostgreSQL databases (configured in CI)")
    # Separate databases per revision: the test must never reuse or drop a database.
    suffix = "_runtime" if revision == "20261111_21a" else ""
    source_locator = make_url(source_url)
    clone_locator = make_url(clone_url)
    if (
        os.environ.get("MULTILANG_TEST_POSTGRES_DISPOSABLE") != "1"
        or source_locator.host != "postgres"
        or clone_locator.host != "postgres"
        or source_locator.database != "multilang_source"
        or clone_locator.database != "multilang_clone"
    ):
        raise ValueError("PostgreSQL test requires explicitly marked disposable CI databases")
    source = create_engine(source_locator.set(database=source_locator.database + suffix))
    clone = create_engine(clone_locator.set(database=clone_locator.database + suffix))
    try:
        assert source.dialect.name == clone.dialect.name == "postgresql"
        assert not inspect(source).get_table_names(), "source must be an empty disposable database"
        assert not inspect(clone).get_table_names(), "clone must be an empty disposable database"
        command.upgrade(native_alembic_config(source), revision)
        with source.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO generation_jobs "
                    "(id,run_key,language,source_type,source_fingerprint,status,current_stage,resume_state) "
                    "VALUES (:id,:run,'en','frequency','fixture','completed','export','{}')"
                ),
                {"id": "postgres-preserved-job", "run": "postgres-preserved-run"},
            )
        fingerprint = database_fingerprint(source)
        evidence = tmp_path / "operator-evidence.json"
        evidence.write_text('{"fixture": "backup-file"}', encoding="utf-8")
        backup = BackupService(source).snapshot(
            tmp_path / "snapshot", files={"evidence/operator.json": evidence}
        )
        result = MigrationService(source).rehearse(backup, clone_engine=clone)
        assert result["upgrade_passed"]
        assert result["rollback_passed"]
        assert result["legacy_rows_preserved"]
        assert database_fingerprint(source) == fingerprint
        assert database_fingerprint(clone) == fingerprint
        assert "lexical_identities" not in inspect(source).get_table_names()
        with clone.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT status FROM generation_jobs WHERE id=:id"),
                    {"id": "postgres-preserved-job"},
                )
                == "completed"
            )
    finally:
        source.dispose()
        clone.dispose()
