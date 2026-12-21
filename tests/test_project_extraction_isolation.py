import sqlite3
from src import database
from src.models import ExtractedMetricValue


def test_migration_and_manual_updates(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    source = sqlite3.connect("file:data/lidss_storage.db?mode=ro", uri=True)
    sql = source.execute("SELECT sql FROM sqlite_master WHERE name='extracted_values'").fetchone()[0]
    source.close()
    sql = sql.replace("UNIQUE(project_id, location_name, metric_code)", "UNIQUE(location_name, metric_code)")
    conn = sqlite3.connect(path)
    conn.execute(sql)
    conn.execute("INSERT INTO extracted_values(location_name,metric_code,project_id,raw_value) VALUES ('City','M','legacy','12')")
    conn.commit()
    database.migrate_extraction_project_key(conn)
    database.migrate_extraction_project_key(conn)
    assert float(conn.execute("SELECT raw_value FROM extracted_values WHERE project_id='legacy'").fetchone()[0]) == 12
    conn.close()
    original = database.get_db_connection
    monkeypatch.setattr(database, "get_db_connection", lambda: original(path))
    def save(project, value, manual):
        database.upsert_extracted_value(ExtractedMetricValue(location_name="City", metric_code="M", raw_value=value, unit="%", project_id=project, is_manual_override=manual))
    save("A", 500, True)
    save("B", 20, False)
    save("A", None, False)
    save("A", 700, True)
    conn = original(path)
    values = dict(conn.execute("SELECT project_id,raw_value FROM extracted_values"))
    conn.close()
    assert float(values['A']) == 700
    assert float(values['B']) == 20
    assert float(values['legacy']) == 12
