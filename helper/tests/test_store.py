"""Tests for ytd_helper.store: the SQLite job store."""

import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

from ytd_helper.store import ACTIVE_STATUSES, Store


def make_job(**overrides):
    """A minimal valid job dict with nested options (JSON roundtrip)."""
    job = {
        "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "title": "Never gonna give you up",
        "options": {"quality": "1080", "codec": "compatible",
                    "playlist": {"mode": "all", "range": ""}},
        "status": "queued",
        "progress": 0.0,
        "speed": "",
        "eta": "",
        "downloaded": "",
        "total": "",
        "file_paths": [],
        "file_size": 0,
        "duration": None,
        "error": "",
    }
    job.update(overrides)
    return job


class StoreTest(unittest.TestCase):
    """Behavior of Store: record, update, get, list, path_for_job."""

    def setUp(self):
        # sqlite files live in a tempfile dir — never on the repo's NTFS mount.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db_path = Path(tmp.name) / "jobs.db"
        self.store = Store(self.db_path)

    def set_created_at(self, job_id, when):
        """Pin a job's created_at so list ordering is deterministic."""
        # closing() + explicit commit: `with sqlite3.connect()` alone
        # commits/rollbacks but never closes, leaking the connection
        # until GC (which surfaces as a ResourceWarning).
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute("UPDATE jobs SET created_at = ? WHERE id = ?",
                         (when, job_id))
            conn.commit()

    def test_record_get_roundtrip(self):
        job = make_job(status="probing", progress=0.25, duration=123.5,
                       file_size=1048576, error="")
        job_id = self.store.record_job(job)

        loaded = self.store.get_job(job_id)
        self.assertEqual(loaded["id"], job_id)
        self.assertEqual(loaded["url"], job["url"])
        self.assertEqual(loaded["title"], job["title"])
        # The nested options dict survives the JSON roundtrip.
        self.assertEqual(loaded["options"], job["options"])
        self.assertEqual(loaded["status"], "probing")
        self.assertEqual(loaded["progress"], 0.25)
        self.assertEqual(loaded["duration"], 123.5)
        self.assertEqual(loaded["file_size"], 1048576)
        self.assertEqual(loaded["file_paths"], [])
        self.assertEqual(loaded["error"], "")
        # record_job stamps both timestamps with the same time.time() call.
        self.assertIsInstance(loaded["created_at"], float)
        self.assertEqual(loaded["created_at"], loaded["updated_at"])

    def test_record_uses_given_id(self):
        job_id = self.store.record_job(make_job(id="job-abc-123"))
        self.assertEqual(job_id, "job-abc-123")
        self.assertEqual(self.store.get_job(job_id)["id"], "job-abc-123")

    def test_record_generates_id(self):
        job_id = self.store.record_job(make_job())
        self.assertRegex(job_id, r"^[0-9a-f]{32}$")
        other = self.store.record_job(make_job())
        self.assertNotEqual(job_id, other)

    def test_update_whitelist(self):
        job_id = self.store.record_job(make_job())
        before = self.store.get_job(job_id)
        with self.assertRaises(ValueError):
            self.store.update_job(job_id, bogus=1)
        with self.assertRaises(ValueError):
            self.store.update_job(job_id, created_at=1.0)
        with self.assertRaises(ValueError):
            self.store.update_job(job_id, id="other")
        # Rejected updates leave the job untouched.
        self.assertEqual(self.store.get_job(job_id), before)

    def test_update_fields_and_timestamps(self):
        job_id = self.store.record_job(make_job())
        before = self.store.get_job(job_id)
        time.sleep(0.01)
        self.store.update_job(job_id, status="downloading", progress=0.5,
                              speed="1.2MiB/s", eta="00:01:23")
        after = self.store.get_job(job_id)
        self.assertEqual(after["status"], "downloading")
        self.assertEqual(after["progress"], 0.5)
        self.assertEqual(after["speed"], "1.2MiB/s")
        self.assertEqual(after["eta"], "00:01:23")
        # Untouched fields survive.
        self.assertEqual(after["url"], before["url"])
        self.assertEqual(after["options"], before["options"])
        # created_at is frozen; updated_at is bumped.
        self.assertEqual(after["created_at"], before["created_at"])
        self.assertGreater(after["updated_at"], before["updated_at"])

    def test_update_encodes_dict_and_list(self):
        job_id = self.store.record_job(make_job())
        self.store.update_job(job_id, options={"quality": "audio"},
                              file_paths=["/data/a.mp4", "/data/a.mka"])
        job = self.store.get_job(job_id)
        self.assertEqual(job["options"], {"quality": "audio"})
        self.assertEqual(job["file_paths"], ["/data/a.mp4", "/data/a.mka"])

    def test_list_status_filter_newest_first(self):
        ids = {}
        for i, status in enumerate(("queued", "probing", "downloading",
                                    "postprocessing", "finished", "error")):
            job_id = self.store.record_job(make_job(status=status))
            ids[status] = job_id
            self.set_created_at(job_id, float(i))

        jobs = self.store.list_jobs(statuses=("queued", "downloading"))
        # Newest first; only the requested statuses.
        self.assertEqual([j["id"] for j in jobs],
                         [ids["downloading"], ids["queued"]])

        # statuses=None returns everything, still newest first.
        self.assertEqual([j["id"] for j in self.store.list_jobs()],
                         [ids[s] for s in ("error", "finished",
                                           "postprocessing", "downloading",
                                           "probing", "queued")])
        # An empty tuple matches nothing.
        self.assertEqual(self.store.list_jobs(statuses=()), [])

    def test_list_limit_offset(self):
        ids = []
        for i in range(5):
            job_id = self.store.record_job(make_job())
            ids.append(job_id)
            self.set_created_at(job_id, float(i))
        # Newest first: ids[4], ids[3], ids[2], ids[1], ids[0].
        self.assertEqual([j["id"] for j in self.store.list_jobs(limit=2)],
                         [ids[4], ids[3]])
        self.assertEqual(
            [j["id"] for j in self.store.list_jobs(limit=2, offset=2)],
            [ids[2], ids[1]])

    def test_get_unknown_job(self):
        self.assertIsNone(self.store.get_job("no-such-job"))

    def test_path_for_job_first_existing(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        first = Path(tmp.name) / "first.mp4"
        second = Path(tmp.name) / "second.mkv"
        missing = str(Path(tmp.name) / "gone.mp4")
        job_id = self.store.record_job(
            make_job(file_paths=[missing, str(first), str(second)]))

        first.write_bytes(b"x")
        second.write_bytes(b"y")
        self.assertEqual(self.store.path_for_job(job_id), str(first))

        first.unlink()
        self.assertEqual(self.store.path_for_job(job_id), str(second))

        second.unlink()
        self.assertIsNone(self.store.path_for_job(job_id))

    def test_path_for_job_edge_cases(self):
        self.assertIsNone(self.store.path_for_job("no-such-job"))
        empty = self.store.record_job(make_job(file_paths=[]))
        self.assertIsNone(self.store.path_for_job(empty))

    def test_thread_stress(self):
        # 4 threads x 25 update_job() calls on distinct ids, all concurrent.
        ids_by_thread = []
        for _ in range(4):
            ids_by_thread.append(
                [self.store.record_job(make_job()) for _ in range(25)])

        errors = []

        def worker(thread_no, job_ids):
            try:
                for job_id in job_ids:
                    self.store.update_job(job_id, progress=float(thread_no),
                                          status="downloading")
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(n, ids))
                   for n, ids in enumerate(ids_by_thread)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        for thread_no, job_ids in enumerate(ids_by_thread):
            for job_id in job_ids:
                job = self.store.get_job(job_id)
                self.assertEqual(job["progress"], float(thread_no))
                self.assertEqual(job["status"], "downloading")

    def test_persists_across_store_instances(self):
        job_id = self.store.record_job(make_job(status="downloading"))
        self.store.update_job(job_id, progress=0.75)
        reopened = Store(self.db_path)
        job = reopened.get_job(job_id)
        self.assertEqual(job["status"], "downloading")
        self.assertEqual(job["progress"], 0.75)

    def test_active_statuses_constant(self):
        self.assertEqual(ACTIVE_STATUSES,
                         ("queued", "probing", "downloading",
                          "postprocessing"))


if __name__ == "__main__":
    unittest.main()