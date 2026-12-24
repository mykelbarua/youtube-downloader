"""Job runner: the queue, subprocess and progress engine behind the API.

JobRunner owns the download lifecycle for one daemon: it validates and
records submissions (ytdlp.normalize_url / validate_options +
Store.record_job), runs them on a fixed pool of worker threads, drains
yt-dlp's stdout and stderr concurrently to keep the per-job progress
columns fresh, surfaces yt-dlp's final error line when a job fails,
cancels jobs by killing their whole process group, and recovers jobs
orphaned by a helper restart.

State machine: queued -> probing -> downloading -> postprocessing ->
done | error, with cancel() moving a queued or active job to cancelled
at any point.

Lifecycle contract: call start() before submit(). start() first runs
recover_orphans(), which marks every job left in an ACTIVE_STATUSES
state by a previous run as errored ("helper restarted mid-job") — so a
job submitted while the runner is stopped would be swept up by the next
start(); the daemon therefore boots the runner before serving
submissions. stop() is terminal: the runner is single-use.

Thread-safety: one ``threading.Lock`` guards the in-memory state
(``_active`` process table, ``_shutdown``) and serialises every status
transition against cancel(), so a job can never be started, moved
forward, or finished after it has been cancelled.
"""

from __future__ import annotations

import os
import queue
import re
import signal
import subprocess
import threading
import time

from .probe import ProbingError, probe_url
from .store import ACTIVE_STATUSES
from .ytdlp import build_command, normalize_url, validate_options

__all__ = ["JobRunner", "JobSubmitError", "parse_progress"]

# Pinned progress regex (plan, Task 7): the percent is required; total,
# speed and eta are optional trailing groups.
_PROGRESS_RE = re.compile(
    r"\[download\]\s+(\d+(?:\.\d+)?)%(?:\s+of\s+(~?\S+))?"
    r"(?:\s+at\s+(\S+))?(?:\s+ETA\s+(\S+))?"
)

# Output markers that mean yt-dlp has moved past downloading. yt-dlp
# prints them to stdout alongside the [download] progress lines.
_POSTPROCESS_MARKERS = (
    "[Merger]", "[EmbedSubtitle]", "[Metadata]", "[Fixup]", "[ExtractAudio]",
)

# Every error message stored on a job is capped at this length.
_ERROR_LIMIT = 500

# Grace period between SIGTERM and SIGKILL when cancelling.
_KILL_GRACE = 5.0

# How long a worker blocks on the queue before re-checking shutdown.
_QUEUE_POLL = 0.1


class JobSubmitError(ValueError):
    """A submission was rejected (bad url or invalid options)."""


def parse_progress(line: str) -> dict | None:
    """Extract download progress from one line of yt-dlp output.

    Returns ``{"percent": float}`` plus whichever of ``"total"``,
    ``"speed"`` and ``"eta"`` the line carries (optional groups are
    omitted when absent), or None when the line is not a
    ``[download] NN%`` progress line.
    """
    match = _PROGRESS_RE.search(line)
    if match is None:
        return None
    progress = {"percent": float(match.group(1))}
    if match.group(2) is not None:
        progress["total"] = match.group(2)
    if match.group(3) is not None:
        progress["speed"] = match.group(3)
    if match.group(4) is not None:
        progress["eta"] = match.group(4)
    return progress


def _truncate(text: str) -> str:
    """Cap an error message at the store's 500-character limit."""
    return text[:_ERROR_LIMIT]


class JobRunner:
    """Queue + worker pool + subprocess manager for download jobs.

    *store* is any object with the Store interface (record_job,
    update_job, get_job, list_jobs); *ytdlp* and *ffmpeg* are binary
    paths (ffmpeg optional); *concurrency* is the number of worker
    threads (clamped to at least 1). *probe_cache*, when given, is the
    shared probe TTL cache dict (the daemon passes the same dict the
    HTTP probe route uses).
    """

    def __init__(self, store, ytdlp: str, ffmpeg: str | None = None,
                 concurrency: int = 2, probe_cache: dict | None = None):
        self.store = store
        self.ytdlp = ytdlp
        self.ffmpeg = ffmpeg
        self.concurrency = max(1, int(concurrency))
        self.probe_cache = probe_cache
        self._queue: queue.Queue = queue.Queue()
        self._workers: list[threading.Thread] = []
        # job_id -> live Popen, for cancel(); guarded by _lock.
        self._active: dict[str, subprocess.Popen] = {}
        self._lock = threading.Lock()
        self._shutdown = threading.Event()
        self._started = False

    # -- public API -------------------------------------------------------

    def submit(self, url: str, options: dict) -> str:
        """Validate, record and enqueue a job; return its id.

        Raises JobSubmitError (a ValueError) when normalize_url rejects
        the url or validate_options returns errors (joined with "; ").
        """
        try:
            url = normalize_url(url)
        except ValueError as exc:
            raise JobSubmitError(str(exc)) from exc
        errors = validate_options(options)
        if errors:
            raise JobSubmitError("; ".join(errors))
        job_id = self.store.record_job(
            {"url": url, "options": options, "status": "queued"})
        self._queue.put(job_id)
        return job_id

    def start(self) -> None:
        """Recover orphans, then spawn the worker threads. Idempotent."""
        if self._started:
            return
        self._started = True
        self.recover_orphans()
        for index in range(self.concurrency):
            worker = threading.Thread(
                target=self._worker, name=f"ytd-worker-{index}",
                daemon=True)
            self._workers.append(worker)
            worker.start()

    def recover_orphans(self) -> None:
        """Mark jobs left active by a previous run as errored.

        A helper restart leaves jobs stuck in an active status with no
        process behind them; they become errors mentioning the restart
        so the UI never shows a phantom download.
        """
        while True:
            batch = self.store.list_jobs(statuses=ACTIVE_STATUSES)
            if not batch:
                return
            for job in batch:
                self.store.update_job(
                    job["id"], status="error",
                    error="helper restarted mid-job")

    def snapshot(self) -> list[dict]:
        """All jobs currently in an active status, newest first."""
        return self.store.list_jobs(statuses=ACTIVE_STATUSES)

    def cancel(self, job_id: str) -> bool:
        """Cancel a queued or active job; False if unknown/finished.

        Queued jobs are marked cancelled and skipped by the worker when
        dequeued (queue.Queue has no removal). Active jobs get their
        whole process group SIGTERM'd, then SIGKILL'd after a grace
        period. The status is written before the kill, so the worker's
        own completion write can never resurrect a cancelled job.
        """
        with self._lock:
            job = self.store.get_job(job_id)
            if job is None or job["status"] not in ACTIVE_STATUSES:
                return False
            proc = self._active.get(job_id)
            self.store.update_job(job_id, status="cancelled")
        if proc is not None:
            self._kill(proc)
        return True

    def stop(self, timeout: float = 10.0) -> None:
        """Shut down: drain the queue and join the workers.

        Jobs still queued at stop time stay queued in the store and are
        recovered as orphans by the next start(); running jobs are given
        up to *timeout* seconds to finish (workers are daemon threads,
        so a straggler cannot block interpreter exit).
        """
        self._shutdown.set()
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
            else:
                self._queue.task_done()
        deadline = time.monotonic() + timeout
        for worker in self._workers:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            worker.join(remaining)

    # -- worker internals ---------------------------------------------------

    def _worker(self) -> None:
        while True:
            try:
                job_id = self._queue.get(timeout=_QUEUE_POLL)
            except queue.Empty:
                if self._shutdown.is_set():
                    return
                continue
            try:
                job = self.store.get_job(job_id)
                if job is not None:
                    self._run(job)
            except Exception as exc:  # a job must never wedge the pool
                self._fail(job_id, f"internal error: {exc}")
            finally:
                self._queue.task_done()

    def _run(self, job: dict) -> None:
        job_id = job["id"]
        # Claim the job atomically: cancel() takes the same lock, so a
        # job cancelled while queued can never start here.
        with self._lock:
            current = self.store.get_job(job_id)
            if current is None or current["status"] != "queued":
                return
            self.store.update_job(job_id, status="probing")
        cookies = ((job.get("options") or {}).get("cookies") or {}).get(
            "browser")
        try:
            fields = probe_url(job["url"], self.ytdlp,
                               cache=self.probe_cache, cookies=cookies)
        except ProbingError as exc:
            self._fail(job_id, str(exc))
            return
        # The configured output root may not exist yet (fresh default,
        # job-specific directory, unmounted drive that came back): create
        # it up front. A cancelled job stays cancelled — _fail() only
        # writes while the job is still active.
        output = (job.get("options") or {}).get("output") or {}
        raw_dir = output.get("dir") if isinstance(output, dict) else None
        if isinstance(raw_dir, str) and raw_dir.strip():
            try:
                os.makedirs(os.path.expanduser(raw_dir), exist_ok=True)
            except OSError as exc:
                self._fail(job_id,
                           f"cannot create output directory: {exc}")
                return
        # --print implies --quiet in yt-dlp, which suppresses the
        # [download]/[Merger]/... lines the runner parses; --no-quiet
        # after it re-enables them. (The -J probe stays untouched.)
        args = build_command(
            job["url"], job["options"], self.ytdlp, self.ffmpeg
        ) + ["--print", "after_move:filepath", "--no-quiet"]
        with self._lock:
            # Cancel runs under this same lock, so the claim, the status
            # flip and the spawn are atomic with respect to cancel(): a
            # job cancelled anywhere in here is never started.
            if not self._is_active(job_id):
                return
            self.store.update_job(
                job_id, title=fields.get("title") or "",
                duration=fields.get("duration"), status="downloading")
            try:
                proc = subprocess.Popen(
                    args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, start_new_session=True)
            except OSError as exc:
                self.store.update_job(
                    job_id, status="error",
                    error=_truncate(f"could not start yt-dlp: {exc}"))
                return
            self._active[job_id] = proc
        try:
            stdout_lines, error_line = self._consume_output(proc, job_id)
            returncode = proc.wait()
            file_paths, file_size = self._collect_files(stdout_lines)
            with self._lock:
                if not self._is_active(job_id):
                    return  # cancelled mid-flight: cancel() owns the status
                if returncode == 0:
                    self.store.update_job(
                        job_id, status="done", file_paths=file_paths,
                        file_size=file_size)
                else:
                    self.store.update_job(
                        job_id, status="error",
                        error=_truncate(error_line
                                        or f"yt-dlp exited with code "
                                           f"{returncode}"))
        finally:
            with self._lock:
                self._active.pop(job_id, None)
            # Hygiene: an unexpected error must not leak a live yt-dlp.
            if proc.poll() is None:
                self._kill(proc)
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()

    def _consume_output(
        self, proc: subprocess.Popen, job_id: str
    ) -> tuple[list[str], str]:
        """Drain stdout and stderr concurrently until both hit EOF.

        Returns ``(stdout_lines, error_line)``: every non-progress stdout
        line in order (filepath candidates, filtered by _collect_files),
        and the last non-blank, non-progress stderr line (the error
        candidate stored when the job exits non-zero).

        Both pipes are drained from process start because yt-dlp writes
        progress lines and postprocess markers to stdout: waiting for
        stderr EOF before reading stdout lets a long download fill the
        64 KiB stdout pipe while the child blocks writing, deadlocking
        the worker.
        """
        stdout_lines: list[str] = []
        stderr_last = [""]
        failures: list[BaseException] = []

        def drain_stdout() -> None:
            try:
                for raw in proc.stdout:
                    line = raw.rstrip()
                    parsed = parse_progress(line)
                    if parsed is not None:
                        self._update_progress(job_id, parsed)
                        continue
                    if any(marker in line for marker in _POSTPROCESS_MARKERS):
                        self._mark_postprocessing(job_id)
                    if line:
                        stdout_lines.append(line)
            except BaseException as exc:  # transport to the worker thread
                failures.append(exc)
                # Unblock the other reader: without a live child writing
                # to the pipes, both iterate to EOF promptly.
                self._kill(proc)

        def drain_stderr() -> None:
            try:
                for raw in proc.stderr:
                    line = raw.rstrip()
                    if parse_progress(line) is not None:
                        continue
                    if line:
                        stderr_last[0] = line
            except BaseException as exc:  # transport to the worker thread
                failures.append(exc)
                # Unblock the other reader: without a live child writing
                # to the pipes, both iterate to EOF promptly.
                self._kill(proc)

        readers = [
            threading.Thread(
                target=drain_stdout, name=f"ytd-stdout-{job_id}",
                daemon=True),
            threading.Thread(
                target=drain_stderr, name=f"ytd-stderr-{job_id}",
                daemon=True),
        ]
        for reader in readers:
            reader.start()
        for reader in readers:
            reader.join()
        if failures:
            raise failures[0]
        return stdout_lines, stderr_last[0]

    def _collect_files(self, lines: list[str]) -> tuple[list[str], int]:
        """Existing file paths printed by --print after_move:filepath."""
        paths = []
        for line in lines:
            path = line.strip()
            if path and os.path.isfile(path):
                paths.append(path)
        return paths, sum(os.path.getsize(path) for path in paths)

    def _update_progress(self, job_id: str, parsed: dict) -> None:
        fields = {"progress": parsed["percent"]}
        for key in ("total", "speed", "eta"):
            if key in parsed:
                fields[key] = parsed[key]
        self.store.update_job(job_id, **fields)

    def _mark_postprocessing(self, job_id: str) -> None:
        # Only forward from downloading: a late marker line must never
        # clobber a cancelled status (the reader may still be draining
        # buffered output after cancel() killed the process).
        with self._lock:
            job = self.store.get_job(job_id)
            if job is not None and job["status"] == "downloading":
                self.store.update_job(job_id, status="postprocessing")

    def _fail(self, job_id: str, message: str) -> None:
        """Store an error, but only while the job is still active."""
        with self._lock:
            job = self.store.get_job(job_id)
            if job is None or job["status"] not in ACTIVE_STATUSES:
                return
            self.store.update_job(
                job_id, status="error", error=_truncate(message))

    def _is_active(self, job_id: str) -> bool:
        # Plain store read, no lock of its own: every status write in
        # this module happens under self._lock, and the callers that
        # ask this question hold that lock, so the read is consistent.
        job = self.store.get_job(job_id)
        return job is not None and job["status"] in ACTIVE_STATUSES

    def _kill(self, proc: subprocess.Popen) -> None:
        """SIGTERM the process group, SIGKILL after the grace period."""
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except OSError:
            return  # already gone
        try:
            proc.wait(timeout=_KILL_GRACE)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                pass
            try:
                proc.wait(timeout=_KILL_GRACE)
            except subprocess.TimeoutExpired:
                pass  # unkillable (uninterruptible sleep); give up