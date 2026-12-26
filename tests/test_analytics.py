import json
import tempfile
import unittest
from pathlib import Path

from streamkit.analytics import (
    add_incident,
    create_session,
    end_session,
    export_sessions_csv,
    export_sessions_json,
    list_incidents,
    list_sessions,
    prune_sessions,
    summarize_sessions,
)


class TestAnalytics(unittest.TestCase):
    def test_create_list_and_end_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "streamkit.db"
            session_id = create_session(
                db,
                started_at="2026-12-26T10:00:00+00:00",
                title="IRL test",
                avg_bitrate_kbps=4500,
                min_bitrate_kbps=2200,
                max_bitrate_kbps=6000,
                disconnect_count=1,
                disconnected_seconds=12.5,
            )
            end_session(db, session_id, ended_at="2026-12-26T11:00:00+00:00", duration_seconds=3600)
            sessions = list_sessions(db)
            self.assertEqual(len(sessions), 1)
            self.assertEqual(sessions[0]["id"], session_id)
            self.assertEqual(sessions[0]["ended_at"], "2026-12-26T11:00:00+00:00")
            self.assertEqual(sessions[0]["duration_seconds"], 3600)

    def test_incidents_are_stored(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "streamkit.db"
            session_id = create_session(db, started_at="2026-12-26T10:00:00+00:00")
            add_incident(
                db,
                session_id=session_id,
                occurred_at="2026-12-26T10:05:00+00:00",
                kind="disconnect",
                severity="warning",
                message="encoder disconnected",
                data={"source": "rtmp"},
            )
            incidents = list_incidents(db, session_id)
            self.assertEqual(len(incidents), 1)
            self.assertEqual(incidents[0]["kind"], "disconnect")
            self.assertEqual(incidents[0]["data"]["source"], "rtmp")

    def test_summary_ignores_missing_values(self) -> None:
        summary = summarize_sessions([
            {"duration_seconds": 100, "avg_bitrate_kbps": 3000, "disconnect_count": 1, "disconnected_seconds": 10},
            {"duration_seconds": None, "avg_bitrate_kbps": None, "disconnect_count": None, "disconnected_seconds": None},
        ])
        self.assertEqual(summary["session_count"], 2)
        self.assertEqual(summary["total_duration_seconds"], 100)
        self.assertEqual(summary["average_duration_seconds"], 100)
        self.assertEqual(summary["average_bitrate_kbps"], 3000)
        self.assertEqual(summary["total_disconnect_count"], 1)
        self.assertEqual(summary["total_disconnected_seconds"], 10)

    def test_prune_by_max_rows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "streamkit.db"
            for i in range(5):
                create_session(db, started_at=f"2026-12-26T10:0{i}:00+00:00")
            deleted = prune_sessions(db, max_rows=2)
            sessions = list_sessions(db, limit=10)
            self.assertEqual(deleted, 3)
            self.assertEqual(len(sessions), 2)
            self.assertEqual(sessions[0]["started_at"], "2026-12-26T10:04:00+00:00")

    def test_export_json_and_csv(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "streamkit.db"
            create_session(db, started_at="2026-12-26T10:00:00+00:00", title="Test", duration_seconds=60)
            json_path = Path(td) / "out" / "sessions.json"
            csv_path = Path(td) / "out" / "sessions.csv"
            export_sessions_json(db, json_path)
            export_sessions_csv(db, csv_path)
            payload = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertIn("sessions", payload)
            self.assertIn("summary", payload)
            self.assertEqual(payload["summary"]["session_count"], 1)
            csv_text = csv_path.read_text(encoding="utf-8")
            self.assertIn("started_at", csv_text.splitlines()[0])
            self.assertIn("2026-12-26T10:00:00+00:00", csv_text)


if __name__ == "__main__":
    unittest.main()
