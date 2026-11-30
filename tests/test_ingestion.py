from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from os import getenv
from pathlib import Path
from shutil import copytree
from uuid import uuid4

import pytest

from data_processing.csv_schema import read_shift_batch
from data_processing.dataset_loader import analyze_shift
from data_processing.postgres_shifts import import_batches


DATA = Path(__file__).resolve().parents[1] / "dataset/teams/basic/S01"


@pytest.fixture
def source(tmp_path):
    return copytree(DATA, tmp_path / "csv")


@pytest.fixture
def postgres(monkeypatch):
    dsn = getenv("OEE_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("Set OEE_TEST_POSTGRES_DSN to run PostgreSQL integration tests")
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    schema_name = f"oee_test_{uuid4().hex}"
    schema = sql.Identifier(schema_name)
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            isolated = make_conninfo(dsn, options=f"-c search_path={schema_name}")
            monkeypatch.setenv("OEE_DATABASE_URL", isolated)
            yield isolated
        finally:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


def test_csv_ignores_exact_duplicate_and_rejects_conflicting_row(source):
    path = source / "quality.csv"
    original = path.read_text(encoding="utf-8-sig")
    row = original.splitlines()[1]
    path.write_text(original + row + "\n", encoding="utf-8")
    assert len(read_shift_batch(source)["S01"]["quality"]) == 1
    path.write_text(original + row.replace(",72", ",73") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"quality\.csv:3: conflicting duplicate"):
        read_shift_batch(source)


def test_csv_rejects_invalid_time_and_missing_file(source):
    path = source / "messages.csv"
    text = path.read_text(encoding="utf-8-sig")
    path.write_text(text.replace("+05:00", ""), encoding="utf-8")
    with pytest.raises(ValueError, match=r"messages\.csv:2: .*time zone"):
        read_shift_batch(source)
    path.unlink()
    with pytest.raises(ValueError, match=r"messages\.csv"):
        read_shift_batch(source)


def test_postgres_import_roundtrip_and_conflict_rolls_back(postgres, source):
    from backend.app.main import app
    from fastapi.testclient import TestClient

    batch = read_shift_batch(source)
    tables = batch["S01"]
    for rows in tables.values():
        for row in rows:
            row["shift_id"] = "SHIFT-1001"
    imported = {"SHIFT-1001": tables}
    assert import_batches(postgres, [imported]) == (1, 0)
    assert import_batches(postgres, [imported]) == (0, 1)
    shift = analyze_shift("SHIFT-1001")
    assert shift["data_source"] == "postgresql"
    assert shift["metrics"]["oee"] == 76.0
    assert len(shift["downtime_events"]) == 2
    with TestClient(app) as client:
        response = client.get("/api/shifts/SHIFT-1001/analysis")
        assert response.status_code == 200
        assert response.json()["downtime_events"][0]["classification"]["category"] == "breakdown"

    different_data = deepcopy(tables)
    different_data["shifts"][0]["target_good"] += 1
    new_shift = deepcopy(tables)
    for rows in new_shift.values():
        for row in rows:
            row["shift_id"], row["machine_id"] = "SHIFT-1002", "TPA-03"
    with pytest.raises(ValueError, match="conflicting shift"):
        import_batches(postgres, [{"SHIFT-1002": new_shift, "SHIFT-1001": different_data}])
    with pytest.raises(ValueError, match="Unsupported shift ID"):
        analyze_shift("SHIFT-1002")
    assert analyze_shift("SHIFT-1001")["production"]["target_good"] == 1500

    same_start = deepcopy(tables)
    for rows in same_start.values():
        for row in rows:
            row["shift_id"] = "ALTERNATE-ID"
    with pytest.raises(ValueError, match="conflicting shift"):
        import_batches(postgres, [{"ALTERNATE-ID": same_start}])


def test_concurrent_postgres_imports_are_idempotent(postgres, source):
    batch = read_shift_batch(source)
    with ThreadPoolExecutor(max_workers=2) as pool:
        imports = [pool.submit(import_batches, postgres, [batch]) for _ in range(2)]
        results = sorted(item.result(timeout=20) for item in imports)
    assert results == [(0, 1), (1, 0)]
