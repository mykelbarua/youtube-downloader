"""Tests for ytd_helper.jobs: the JobRunner queue/subprocess engine.

Every yt-dlp invocation here goes to a fake shell script in a temp dir
(btrfs-backed TMPDIR), passed to JobRunner by absolute path, so no test
touches the network and the real ~/.local/bin/yt-dlp is never used. The
fake handles ``-J`` by catting the real recorded fixture
(tests/fixtures/ytinfo-single.json) and, in download mode, emits three
``[download] NN%`` progress lines to stdout (~0.2 s apart), writes a
result file and prints its path to stdout — matching real yt-dlp, whose
progress and postprocess markers go to stdout. Marker files in the
fake's control dir steer it: ``exit`` (exit code), ``err`` (stderr
content on failure), ``sleep`` (pre-download delay), ``no-progress``,
``probe-fail``, ``postprocess`` (seconds to hold after a stdout
``[Merger]`` marker), ``flood`` (number of filler stdout lines to write
before the result, to overflow the 64 KiB pipe buffer). The fake also
records each invocation's argv, one arg per line, in the control dir:
``probe-args`` for ``-J`` runs and ``download-args`` for downloads.

JobRunner.start() must precede submit() in every test (the daemon boots
the runner before serving submissions): start() first runs
recover_orphans(), which marks any job left in an active status — one
queued while the runner was stopped included — as an error.
"""

import os
import shlex
import tempfile
import threading
import time
import unittest
from pathlib import Path

from ytd_helper.jobs import JobRunner, JobSubmitError, parse_progress
from ytd_helper.store import ACTIVE_STATUSES, Store

# Repo root is two levels up from helper/tests/test_jobs.py.
FIXTURE = (Path(__file__).resolve().parents[2]
           / "tests" / "fixtures" / "ytinfo-single.json")

URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"


def valid_options(out_dir) -> dict:
    """An options dict that passes validate_options()."""
    return {
        "quality": "best",
        "codec": "compatible",
        "container": "mp4",
        "subtitles": {"mode": "none"},
        "playlist": {"mode": "none"},
        "cookies": {"browser": "none"},
        "output": {"dir": str(out_dir)},
        "postprocess": {"embed_thumbnail": False, "add_metadata": False},
    }


def pid_gone(pid: int) -> bool:
    """True once *pid* has been reaped (os.kill raises ProcessLookupError)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


class FakeYtdlp:
    """A fake yt-dlp shell script plus its control-marker directory."""

    def __init__(self, root: Path):
        self.root = root
        self.ctrl = root / "ctrl"
        self.ctrl.mkdir(parents=True, exist_ok=True)
        self.result = root / "result.mp4"
        self.script = root / "fake-ytdlp"
        self.pid_file = self.ctrl / "pid"
        self._write_script()

    def _write_script(self) -> None:
        quote = shlex.quote
        body = f"""\
#!/bin/sh
# Fake yt-dlp for tests: -J cats the recorded fixture; anything else is
# download mode, driven by marker files in the control directory.
CTRL={quote(str(self.ctrl))}
FIXTURE={quote(str(FIXTURE))}
RESULT={quote(str(self.result))}

for arg in "$@"; do
  if [ "$arg" = "-J" ]; then
    printf '%s\\n' "$@" > "$CTRL/probe-args"
    echo call >> "$CTRL/probe-calls"
    if [ -f "$CTRL/probe-fail" ]; then
      echo "ERROR: no formats" >&2
      exit 1
    fi
    cat "$FIXTURE"
    exit 0
  fi
done

printf '%s\\n' "$@" > "$CTRL/download-args"
# Pid first, before any delay: cancel tests locate the process immediately.
echo "$$" > "$CTRL/pid"
if [ -f "$CTRL/sleep" ]; then
  sleep "$(cat "$CTRL/sleep")"
fi
if [ ! -f "$CTRL/no-progress" ]; then
  echo "[download]  33.3% of ~1.00MiB at 512.00KiB/s ETA 00:02"
  sleep 0.2
  echo "[download]  66.6% of ~1.00MiB at 512.00KiB/s ETA 00:01"
  sleep 0.2
  echo "[download] 100.0% of ~1.00MiB at 512.00KiB/s"
fi
if [ -f "$CTRL/flood" ]; then
  I=0
  N=$(cat "$CTRL/flood")
  while [ "$I" -lt "$N" ]; do
    echo "filler output line $I padding padding padding padding"
    I=$((I + 1))
  done
fi
if [ -f "$CTRL/postprocess" ]; then
  echo "[Merger] Merging formats into \\"$RESULT\\""
  sleep "$(cat "$CTRL/postprocess")"
fi
EXIT=0
if [ -f "$CTRL/exit" ]; then
  EXIT=$(cat "$CTRL/exit")
fi
if [ "$EXIT" != "0" ]; then
  if [ -f "$CTRL/err" ]; then
    cat "$CTRL/err" >&2
  fi
  exit "$EXIT"
fi
echo "fake video content" > "$RESULT"
echo "$RESULT"
exit 0
"""
        self.script.write_text(body, encoding="utf-8")
        self.script.chmod(0o755)


class JobRunnerTest(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "jobs.db")
        self.fake = FakeYtdlp(self.root)
        self.runner = JobRunner(self.store, str(self.fake.script))
        # LIFO: workers are stopped before the temp dir is removed.
        self.addCleanup(self.runner.stop)

    # -- helpers ---------------------------------------------------------

    def _wait_for(self, predicate, timeout=10.0, interval=0.02) -> bool:
        deadline = time.monotonic() + timeout
        while not predicate():
            if time.monotonic() > deadline:
                return False
            time.sleep(interval)
        return True

    def _wait_terminal(self, job_id, timeout=15.0) -> dict:
        """Poll the store until *job_id* leaves an active status."""
        deadline = time.monotonic() + timeout
        while True:
            job = self.store.get_job(job_id)
            if job is not None and job["status"] not in ACTIVE_STATUSES:
                return job
            if time.monotonic() > deadline:
                self.fail(f"job {job_id} never reached a terminal status: {job}")
            time.sleep(0.02)

    def _probe_call_count(self) -> int:
        """How many times the fake has handled a -J probe."""
        path = self.fake.ctrl / "probe-calls"
        if not path.exists():
            return 0
        return path.read_text(encoding="utf-8").count("call")

    # -- parse_progress --------------------------------------------------

    def test_parse_progress(self):
        self.assertEqual(
            parse_progress(
                "[download]  12.3% of ~1.00MiB at 512.00KiB/s ETA 00:05"),
            {"percent": 12.3, "total": "~1.00MiB", "speed": "512.00KiB/s",
             "eta": "00:05"},
        )
        # The no-ETA variant (what yt-dlp prints near completion).
        self.assertEqual(
            parse_progress("[download] 100.0% of ~1.00MiB at 512.00KiB/s"),
            {"percent": 100.0, "total": "~1.00MiB", "speed": "512.00KiB/s"},
        )
        # Total without speed/eta; bare percent; non-progress lines.
        self.assertEqual(
            parse_progress("[download]  45.0% of 10.00MiB"),
            {"percent": 45.0, "total": "10.00MiB"},
        )
        self.assertEqual(parse_progress("[download]  7.0%"), {"percent": 7.0})
        self.assertIsNone(parse_progress("[Merger] Merger..."))
        self.assertIsNone(parse_progress("ERROR: Video unavailable"))
        self.assertIsNone(parse_progress(""))

    # -- the download lifecycle ------------------------------------------

    def test_happy_path(self):
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        # Poll the snapshot until the job leaves the active set.
        deadline = time.monotonic() + 15
        while any(j["id"] == job_id for j in self.runner.snapshot()):
            if time.monotonic() > deadline:
                self.fail("job never left the active snapshot")
            time.sleep(0.02)
        job = self.store.get_job(job_id)
        self.assertEqual(job["status"], "done", msg=job)
        self.assertEqual(job["file_paths"], [str(self.fake.result)])
        self.assertEqual(job["file_size"], self.fake.result.stat().st_size)
        self.assertEqual(job["progress"], 100.0)
        self.assertEqual(job["total"], "~1.00MiB")
        self.assertEqual(job["speed"], "512.00KiB/s")
        self.assertEqual(job["title"], "Me at the zoo")
        self.assertEqual(job["duration"], 19)
        self.assertEqual(job["error"], "")

    def test_job_creates_missing_nested_output_dir(self):
        # A job whose output.dir does not exist yet must succeed and leave
        # the directory behind (the runner creates it before spawning yt-dlp).
        out_dir = self.root / "missing" / "nested" / "out"
        self.assertFalse(out_dir.exists())
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(out_dir))
        job = self._wait_terminal(job_id)
        self.assertEqual(job["status"], "done", msg=job)
        self.assertTrue(out_dir.is_dir(), "job output dir was not created")

    def test_job_fails_when_output_dir_cannot_be_created(self):
        # A regular file where the output dir's parent should be makes
        # makedirs impossible: the job must become an error with a clear
        # message and yt-dlp must never be spawned for the download.
        blocker = self.root / "blocker"
        blocker.write_text("not a directory", encoding="utf-8")
        out_dir = blocker / "out"
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(out_dir))
        job = self._wait_terminal(job_id)
        self.assertEqual(job["status"], "error", msg=job)
        self.assertIn("cannot create output directory", job["error"])
        self.assertFalse((self.fake.ctrl / "download-args").exists(),
                         "yt-dlp must not run when the output dir is missing")

    def test_progress_parsed_from_stdout(self):
        # D1 regression: real yt-dlp writes [download] NN% to stdout; the
        # snapshot must show progress > 0 while the job is still active.
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        seen: list[float] = []
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            for job in self.runner.snapshot():
                if job["id"] == job_id:
                    seen.append(job["progress"])
            job = self.store.get_job(job_id)
            if job["status"] not in ACTIVE_STATUSES:
                break
            time.sleep(0.01)
        job = self.store.get_job(job_id)
        self.assertEqual(job["status"], "done", msg=job)
        self.assertTrue(any(progress > 0 for progress in seen),
                        f"progress from stdout never surfaced: {seen}")
        self.assertEqual(job["progress"], 100.0)

    def test_postprocess_marker_from_stdout(self):
        # D1 regression: a [Merger] marker on stdout moves the job to
        # postprocessing while the download phase is over.
        (self.fake.ctrl / "postprocess").write_text("1")
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        saw_postprocessing = self._wait_for(
            lambda: any(j["id"] == job_id
                        and j["status"] == "postprocessing"
                        for j in self.runner.snapshot()),
            timeout=10)
        self.assertTrue(saw_postprocessing,
                        "job never entered postprocessing from stdout marker")
        job = self._wait_terminal(job_id)
        self.assertEqual(job["status"], "done", msg=job)

    def test_download_args_append_no_quiet_after_print(self):
        # D1 residual: --print implies --quiet in yt-dlp, which suppresses
        # the [download]/[Merger]/... lines the runner parses; --no-quiet
        # must follow the --print pair to re-enable them. The -J probe
        # (pure JSON) must stay untouched.
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        job = self._wait_terminal(job_id)
        self.assertEqual(job["status"], "done", msg=job)
        args_file = self.fake.ctrl / "download-args"
        self.assertTrue(args_file.exists(),
                        "fake never recorded the download argv")
        args = args_file.read_text(encoding="utf-8").splitlines()
        self.assertIn("--print", args, msg=args)
        print_idx = args.index("--print")
        self.assertEqual(args[print_idx + 1], "after_move:filepath",
                         msg=args)
        self.assertIn("--no-quiet", args, msg=args)
        self.assertGreater(args.index("--no-quiet"), print_idx + 1,
                           f"--no-quiet must come after --print: {args}")
        probe_file = self.fake.ctrl / "probe-args"
        self.assertTrue(probe_file.exists(),
                        "fake never recorded the probe argv")
        probe_args = probe_file.read_text(encoding="utf-8").splitlines()
        self.assertIn("-J", probe_args)
        self.assertNotIn("--no-quiet", probe_args)

    def test_probe_receives_cookie_browser(self):
        # I1: the probe must run with the same cookie context as the
        # download, or age-restricted/members-only videos fail at probing.
        options = valid_options(self.root)
        options["cookies"]["browser"] = "firefox"
        self.runner.start()
        job_id = self.runner.submit(URL, options)
        job = self._wait_terminal(job_id)
        self.assertEqual(job["status"], "done", msg=job)
        probe_args = (self.fake.ctrl / "probe-args").read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(
            probe_args, ["-J", "--cookies-from-browser", "firefox", URL])

    def test_probe_without_cookies_has_no_cookie_args(self):
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        job = self._wait_terminal(job_id)
        self.assertEqual(job["status"], "done", msg=job)
        probe_args = (self.fake.ctrl / "probe-args").read_text(
            encoding="utf-8").splitlines()
        self.assertEqual(probe_args, ["-J", URL])

    def test_probe_cache_shared_between_jobs(self):
        cache = {}
        runner = JobRunner(self.store, str(self.fake.script),
                           concurrency=1, probe_cache=cache)
        self.addCleanup(runner.stop)
        runner.start()
        first = runner.submit(URL, valid_options(self.root))
        self._wait_terminal(first)
        self.assertEqual(self._probe_call_count(), 1)
        second = runner.submit(URL, valid_options(self.root))
        self._wait_terminal(second)
        self.assertEqual(self._probe_call_count(), 1,
                         "identical job must reuse the shared probe cache")
        # A different cookie browser is a separate cache entry.
        with_cookies = valid_options(self.root)
        with_cookies["cookies"]["browser"] = "firefox"
        third = runner.submit(URL, with_cookies)
        self._wait_terminal(third)
        self.assertEqual(self._probe_call_count(), 2)

    def test_large_stdout_does_not_deadlock(self):
        # D2 regression: >64 KiB on stdout must be drained concurrently
        # with stderr; reading stdout only after stderr EOF deadlocks
        # when the pipe buffer fills and the child blocks writing.
        (self.fake.ctrl / "flood").write_text("5000")
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        job = self._wait_terminal(job_id, timeout=15.0)
        self.assertEqual(job["status"], "done", msg=job)
        self.assertEqual(job["file_paths"], [str(self.fake.result)])

    def test_job_error_surfaces_stderr(self):
        # Review Focus 3: yt-dlp exits non-zero; its stderr message must
        # land in the job's error column, not be swallowed.
        (self.fake.ctrl / "exit").write_text("3")
        (self.fake.ctrl / "err").write_text("ERROR: Video unavailable\n")
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        job = self._wait_terminal(job_id)
        self.assertEqual(job["status"], "error", msg=job)
        self.assertIn("ERROR: Video unavailable", job["error"])

    def test_probe_failure_surfaces_error(self):
        # A failing `yt-dlp -J` must fail the job in the probing phase.
        (self.fake.ctrl / "probe-fail").write_text("1")
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        job = self._wait_terminal(job_id)
        self.assertEqual(job["status"], "error", msg=job)
        self.assertIn("ERROR: no formats", job["error"])

    def test_cancel_mid_download(self):
        # The fake sleeps 5 s before emitting anything; cancelling must
        # kill the whole process group and leave the job cancelled.
        (self.fake.ctrl / "sleep").write_text("5")
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        self.assertTrue(
            self._wait_for(lambda: self.fake.pid_file.exists(), timeout=5),
            "fake never started")
        self.assertTrue(self.runner.cancel(job_id))
        self.assertEqual(self.store.get_job(job_id)["status"], "cancelled")
        pid = int(self.fake.pid_file.read_text().strip())
        self.assertTrue(self._wait_for(lambda: pid_gone(pid), timeout=5),
                        "process group was never reaped")
        # Give the worker a moment to (wrongly) finish the job, then make
        # sure the cancelled status and the empty file list stuck.
        time.sleep(0.3)
        job = self.store.get_job(job_id)
        self.assertEqual(job["status"], "cancelled")
        self.assertEqual(job["file_paths"], [])

    def test_recover_orphans(self):
        # Review Focus 2: a helper restart must not leave jobs stuck in
        # an active status; they become errors mentioning the restart.
        orphan = self.store.record_job(
            {"url": URL, "options": {}, "status": "downloading"})
        finished = self.store.record_job(
            {"url": URL, "options": {}, "status": "done"})
        self.runner.start()
        job = self.store.get_job(orphan)
        self.assertEqual(job["status"], "error")
        self.assertIn("helper restarted", job["error"])
        # Terminal jobs are untouched by recovery.
        self.assertEqual(self.store.get_job(finished)["status"], "done")

    def test_concurrency_limit(self):
        # Three jobs, each ~1.5 s of fake download, two workers: the
        # downloading count must never exceed the worker count, and the
        # jobs must actually overlap.
        (self.fake.ctrl / "sleep").write_text("1")
        self.runner.start()
        job_ids = [self.runner.submit(URL, valid_options(self.root))
                   for _ in range(3)]
        max_downloading = 0
        saw_two = False
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            active = self.runner.snapshot()
            downloading = sum(1 for j in active
                              if j["status"] == "downloading")
            max_downloading = max(max_downloading, downloading)
            if downloading >= 2:
                saw_two = True
            if not any(j["id"] in job_ids for j in active):
                break
            time.sleep(0.02)
        self.assertLessEqual(max_downloading, 2)
        self.assertTrue(saw_two,
                        "jobs never overlapped — concurrency not exercised")
        for job_id in job_ids:
            self.assertEqual(self.store.get_job(job_id)["status"], "done")

    # -- submission and cancellation contracts ----------------------------

    def test_submit_validation(self):
        with self.assertRaises(JobSubmitError) as ctx:
            self.runner.submit(URL, {**valid_options(self.root),
                                     "quality": "240p"})
        self.assertIn("quality", str(ctx.exception))
        # A non-YouTube url is a submit error too (not a bare ValueError).
        with self.assertRaises(JobSubmitError):
            self.runner.submit("https://vimeo.com/watch?v=abc",
                               valid_options(self.root))
        # Nothing was recorded for either rejected submission.
        self.assertEqual(self.store.list_jobs(), [])

    def test_submit_normalizes_url(self):
        job_id = self.runner.submit(
            "https://m.youtube.com/watch?v=jNQXAC9IVRw&t=42s",
            valid_options(self.root))
        job = self.store.get_job(job_id)
        self.assertEqual(job["url"],
                         "https://www.youtube.com/watch?v=jNQXAC9IVRw")
        self.assertEqual(job["status"], "queued")

    def test_cancel_queued_job(self):
        # One worker: the second job is still queued when it is cancelled,
        # so the worker must skip it instead of running it.
        runner = JobRunner(self.store, str(self.fake.script), concurrency=1)
        self.addCleanup(runner.stop)
        runner.start()
        first = runner.submit(URL, valid_options(self.root))
        second = runner.submit(URL, valid_options(self.root))
        self.assertTrue(runner.cancel(second))
        self.assertEqual(self.store.get_job(second)["status"], "cancelled")
        self._wait_terminal(first)
        self.assertEqual(self.store.get_job(first)["status"], "done")
        self.assertEqual(self.store.get_job(second)["status"], "cancelled")

    def test_cancel_unknown_returns_false(self):
        self.assertFalse(self.runner.cancel("no-such-job"))

    def test_stop_joins_workers(self):
        self.runner.start()
        job_id = self.runner.submit(URL, valid_options(self.root))
        self._wait_terminal(job_id)
        self.runner.stop(timeout=5)
        alive = [t for t in threading.enumerate()
                 if t.name.startswith("ytd-worker")]
        self.assertEqual(alive, [])


if __name__ == "__main__":
    unittest.main()