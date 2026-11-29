import json
import tempfile
import unittest
from pathlib import Path

from services import AdminUsersService, SettingsStore


class DummyStore:
    pass


def record(user_id):
    return {"user_id": user_id, "payload": {"items": []}}


class RestorePreflightTests(unittest.TestCase):
    def setUp(self):
        self.service = AdminUsersService({}, DummyStore())
        self.calls = []
        self.service.request = lambda payload: self._capture(payload)

    def _capture(self, payload):
        self.calls.append(payload)
        return {"restored": len(payload["records"])}

    def test_invalid_late_record_causes_no_server_write(self):
        rows = [record("member-1"), record("member-2"), {"user_id": "", "payload": {}}]
        with self.assertRaisesRegex(RuntimeError, "3번째 데이터"):
            self.service.restore_data(rows)
        self.assertEqual(self.calls, [])

    def test_duplicate_ids_cause_no_server_write(self):
        with self.assertRaisesRegex(RuntimeError, "중복 회원 ID"):
            self.service.restore_data([record("same"), record("same")])
        self.assertEqual(self.calls, [])

    def test_records_are_split_into_bounded_batches(self):
        result = self.service.restore_data([record(f"member-{i}") for i in range(501)])
        self.assertEqual(result["restored"], 501)
        self.assertEqual([len(x["records"]) for x in self.calls], [500, 1])

    def test_empty_restore_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "1~50,000건"):
            self.service.restore_data([])
        self.assertEqual(self.calls, [])

    def test_oversized_single_record_is_rejected_before_server_write(self):
        oversized = {"user_id": "large", "payload": {"blob": "x" * 4_000_000}}
        with self.assertRaisesRegex(RuntimeError, "요청 안전 크기 제한"):
            self.service.restore_data([oversized])
        self.assertEqual(self.calls, [])


class AtomicWriteTests(unittest.TestCase):
    def test_atomic_json_write_creates_valid_json(self):
        store = SettingsStore()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            store._atomic_write_json(path, {"safe": True, "count": 3})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")),
                             {"safe": True, "count": 3})
            self.assertEqual(list(Path(folder).glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
