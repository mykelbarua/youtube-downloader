"""Tests for ytd_helper.cli: the CLI entry point and ytd-helper wrapper.

The behavior tests drive the real CLI in a subprocess with PYTHONPATH
pointing at helper/ and temp --config/--data-dir paths, so the real
~/.config/ytd-helper and ~/.local/share/ytd-helper are never touched.
The wiring tests call cli.main() in-process with the server and binary
resolution mocked out to check the exact arguments handed to each
collaborator.
"""

import contextlib
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from ytd_helper import __version__, cli
from ytd_helper.ytdlp import ResolutionError

HELPER_DIR = Path(__file__).resolve().parent.parent
WRAPPER = HELPER_DIR / "ytd-helper"
WEB_DIR = HELPER_DIR / "web"


def _write_executable(path: Path) -> None:
    """Create *path* as a runnable-looking executable file."""
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)


def _cli_env(path_value=None, home=None):
    """Environment for ``python3 -m ytd_helper``: PYTHONPATH=helper/.

    *path_value*, when given, replaces PATH (used to control which
    binaries -- yt-dlp/ffmpeg -- resolution can find). *home*, when
    given, replaces HOME so ``~`` expansion (the output directory
    created at startup) stays inside the test's temp dir.
    """
    env = os.environ.copy()
    env["PYTHONPATH"] = str(HELPER_DIR)
    if path_value is not None:
        env["PATH"] = path_value
    if home is not None:
        env["HOME"] = str(home)
    return env


class _FakeServer:
    """Minimal server stand-in: serve_forever raises KeyboardInterrupt."""

    def __init__(self):
        self.serve_calls = 0
        self.close_calls = 0

    def serve_forever(self):
        self.serve_calls += 1
        raise KeyboardInterrupt

    def server_close(self):
        self.close_calls += 1

    def shutdown(self):
        pass


class CliSubprocessTest(unittest.TestCase):
    """Pinned end-to-end CLI behavior, via real subprocesses."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config_path = self.root / "config" / "config.json"
        self.data_dir = self.root / "data"

    def test_version(self):
        proc = subprocess.run(
            [sys.executable, "-m", "ytd_helper", "--version"],
            capture_output=True, text=True, env=_cli_env(), timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("0.1.1", proc.stdout)
        self.assertEqual(proc.stdout.strip(), f"ytd-helper {__version__}")
        self.assertEqual(proc.stderr, "")

    def test_port_in_use_exit2(self):
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        _write_executable(bin_dir / "yt-dlp")  # resolution succeeds
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        port = sock.getsockname()[1]
        proc = subprocess.run(
            [sys.executable, "-m", "ytd_helper",
             "--config", str(self.config_path),
             "--data-dir", str(self.data_dir),
             "--port", str(port)],
            capture_output=True, text=True,
            env=_cli_env(str(bin_dir), home=self.root), timeout=30,
        )
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("already in use", proc.stderr)
        self.assertIn(
            f"Port {port} already in use — pass --port <other> or "
            "stop the other instance",
            proc.stderr,
        )

    def test_startup_creates_configured_output_dir(self):
        # The startup path expands and creates a missing configured output
        # directory before it even tries to bind the port. A port already
        # in use makes the CLI exit 2 after that step, so the directory
        # must exist even though the daemon never served.
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        _write_executable(bin_dir / "yt-dlp")  # resolution succeeds
        out_dir = self.root / "Downloads" / "Video" / "nested"
        self.assertFalse(out_dir.exists())
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text(
            json.dumps({"port": 9123,
                        "output": {"dir": str(out_dir)}}),
            encoding="utf-8")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        port = sock.getsockname()[1]
        proc = subprocess.run(
            [sys.executable, "-m", "ytd_helper",
             "--config", str(self.config_path),
             "--data-dir", str(self.data_dir),
             "--port", str(port)],
            capture_output=True, text=True,
            env=_cli_env(str(bin_dir), home=self.root), timeout=30,
        )
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("already in use", proc.stderr)
        self.assertTrue(out_dir.is_dir(),
                        "startup did not create the configured output dir")

    def test_missing_ytdlp_exit2(self):
        empty_bin = self.root / "emptybin"
        empty_bin.mkdir()
        proc = subprocess.run(
            [sys.executable, "-m", "ytd_helper",
             "--config", str(self.config_path),
             "--data-dir", str(self.data_dir)],
            capture_output=True, text=True,
            env=_cli_env(str(empty_bin), home=self.root), timeout=30,
        )
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("install.sh", proc.stderr)
        self.assertIn("yt-dlp not found", proc.stderr)

    def test_wrapper_runs(self):
        self.assertTrue(os.access(WRAPPER, os.X_OK),
                        "wrapper script must be executable")
        env = _cli_env()
        env.pop("PYTHONPATH", None)  # the wrapper must set it itself
        proc = subprocess.run(
            [str(WRAPPER), "--version"],
            capture_output=True, text=True, env=env, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("0.1.1", proc.stdout)
        self.assertEqual(proc.stderr, "")


class CliWiringTest(unittest.TestCase):
    """In-process wiring checks: exact collaborators and arguments."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config_path = self.root / "config" / "config.json"
        self.data_dir = self.root / "data"
        self.fake_server = _FakeServer()
        self.fake_store = mock.MagicMock(name="Store")
        self.fake_runner = mock.MagicMock(name="JobRunner")
        self.probe_mock = mock.MagicMock(name="probe_url",
                                         return_value={"title": "stub"})
        self.create_mock = mock.MagicMock(name="create_server",
                                          return_value=self.fake_server)
        self.store_cls = mock.MagicMock(name="StoreClass",
                                        return_value=self.fake_store)
        self.runner_cls = mock.MagicMock(name="JobRunnerClass",
                                         return_value=self.fake_runner)
        self.signal_mock = mock.MagicMock(name="signal")
        self.open_mock = mock.MagicMock(name="webbrowser.open")
        self.ensure_dir_mock = mock.MagicMock(name="_ensure_output_dir")
        patches = [
            mock.patch.object(cli, "resolve_ytdlp",
                              return_value="/fake/bin/yt-dlp"),
            mock.patch.object(cli, "resolve_ffmpeg",
                              return_value="/fake/bin/ffmpeg"),
            mock.patch.object(cli, "Store", self.store_cls),
            mock.patch.object(cli, "JobRunner", self.runner_cls),
            mock.patch.object(cli, "probe_url", self.probe_mock),
            mock.patch.object(cli, "create_server", self.create_mock),
            mock.patch.object(cli.signal, "signal", self.signal_mock),
            mock.patch.object(cli.webbrowser, "open", self.open_mock),
            mock.patch.object(cli, "_ensure_output_dir", self.ensure_dir_mock),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _args(self, *extra):
        return ["--config", str(self.config_path),
                "--data-dir", str(self.data_dir), *extra]

    def test_wiring_persists_token_and_passes_config_path(self):
        # Existing config without a token (hand-edited / pre-token file):
        # ensure_token(cfg, path) MUST persist the generated token to the
        # same config path, or every restart would mint a new token.
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text(json.dumps({"port": 9123}),
                                    encoding="utf-8")
        rc = cli.main(self._args("--foreground"))
        self.assertEqual(rc, 0)
        self.assertTrue(self.data_dir.is_dir(),
                        "data dir must be created with parents")

        saved = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertRegex(saved["token"], r"^[0-9a-f]{32}$")
        self.assertEqual(saved["port"], 9123)

        self.store_cls.assert_called_once_with(self.data_dir / "history.sqlite")
        runner_args, runner_kwargs = self.runner_cls.call_args
        self.assertEqual(
            runner_args,
            (self.fake_store, "/fake/bin/yt-dlp", "/fake/bin/ffmpeg"))
        self.assertEqual(runner_kwargs["concurrency"], 2)
        probe_cache = runner_kwargs["probe_cache"]
        self.assertIsInstance(probe_cache, dict)
        self.fake_runner.start.assert_called_once_with()
        self.fake_runner.stop.assert_called_once_with()

        args, kwargs = self.create_mock.call_args
        self.assertEqual(args[0], "127.0.0.1")
        self.assertEqual(args[1], 9123)  # --port omitted -> cfg["port"]
        self.assertEqual(args[2]["token"], saved["token"])
        # Startup ensures the configured output directory exists, using the
        # same loaded/merged config the server receives.
        self.ensure_dir_mock.assert_called_once()
        self.assertIs(self.ensure_dir_mock.call_args.args[0], args[2])
        self.assertEqual(args[2]["output"]["dir"], "~/Downloads/Video")
        self.assertIs(args[3], self.fake_store)
        self.assertIs(args[4], self.fake_runner)
        self.assertEqual(Path(args[6]), WEB_DIR)
        self.assertEqual(Path(kwargs["config_path"]), self.config_path)

        # probe_fn delegates to probe_url(url, ytdlp) with the shared cache
        probe_fn = args[5]
        probe_fn("https://www.youtube.com/watch?v=jNQXAC9IVRw")
        self.probe_mock.assert_called_once_with(
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            "/fake/bin/yt-dlp", cache=probe_cache, cookies=None)

        self.assertEqual(self.fake_server.serve_calls, 1)
        self.assertEqual(self.fake_server.close_calls, 1)
        self.open_mock.assert_not_called()

    def test_probe_fn_shares_cache_with_runner_and_forwards_cookies(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text(json.dumps({"port": 9123}),
                                    encoding="utf-8")
        rc = cli.main(self._args())
        self.assertEqual(rc, 0)
        args, _ = self.create_mock.call_args
        probe_fn = args[5]
        probe_cache = self.runner_cls.call_args.kwargs["probe_cache"]
        url = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
        probe_fn(url, cookies="firefox")
        self.probe_mock.assert_called_once_with(
            url, "/fake/bin/yt-dlp", cache=probe_cache, cookies="firefox")
        # The cache object is the same dict for the runner and every
        # probe_fn call, so server probes and job probes share entries.
        probe_fn(url)
        self.assertIs(self.probe_mock.call_args.kwargs["cache"], probe_cache)
        self.assertEqual(probe_cache, {})

    def test_port_flag_overrides_config_and_missing_ffmpeg_warns(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text(json.dumps({"port": 9123}),
                                    encoding="utf-8")
        cli.resolve_ffmpeg.return_value = None
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            rc = cli.main(self._args("--port", "8877"))
        self.assertEqual(rc, 0)
        self.assertEqual(self.create_mock.call_args.args[1], 8877)
        self.assertEqual(
            stderr.getvalue().strip(),
            "ffmpeg not found — merging and subtitle embedding will be "
            "unavailable")
        self.assertEqual(self.fake_runner.stop.call_count, 1)

    def test_open_schedules_browser_open(self):
        timers = []

        class _FakeTimer:
            def __init__(self, interval, function, args=None, kwargs=None):
                self.interval = interval
                self.function = function
                self.args = args if args is not None else []
                self.kwargs = kwargs if kwargs is not None else {}
                self.started = False
                timers.append(self)

            def start(self):
                self.started = True
                self.function(*self.args, **self.kwargs)

        with mock.patch.object(cli.threading, "Timer", _FakeTimer):
            rc = cli.main(self._args("--port", "8878", "--open"))
        self.assertEqual(rc, 0)
        self.assertEqual(len(timers), 1)
        self.assertEqual(timers[0].interval, 0.7)
        self.assertTrue(timers[0].started)
        self.open_mock.assert_called_once_with("http://127.0.0.1:8878/")

    def test_sigterm_triggers_graceful_shutdown(self):
        entered = threading.Event()
        stop = threading.Event()
        closed = []

        class _BlockingServer:
            def serve_forever(self):
                entered.set()
                stop.wait(10)

            def shutdown(self):
                stop.set()

            def server_close(self):
                closed.append(True)

        self.create_mock.return_value = _BlockingServer()
        handlers = {}

        def fake_signal(signum, handler):
            handlers[signum] = handler
            return signal.SIG_DFL

        result = {}
        with mock.patch.object(cli.signal, "signal", fake_signal):
            thread = threading.Thread(
                target=lambda: result.setdefault(
                    "rc", cli.main(self._args("--port", "8879"))))
            thread.start()
            self.assertTrue(entered.wait(10),
                            "serve_forever never started")
            handlers[signal.SIGTERM](signal.SIGTERM, None)
            thread.join(10)
            self.assertFalse(thread.is_alive(),
                             "main hung after SIGTERM")
        self.assertEqual(result["rc"], 0)
        self.assertEqual(closed, [True])
        self.fake_runner.stop.assert_called_once_with()

    def test_missing_ytdlp_returns_2_with_resolution_message(self):
        self.config_path.parent.mkdir(parents=True)
        self.config_path.write_text(json.dumps({"port": 9123}),
                                    encoding="utf-8")
        message = ("yt-dlp not found on PATH or in "
                   f"{self.data_dir / 'bin'}; run install.sh to install it")
        cli.resolve_ytdlp.side_effect = ResolutionError(message)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            rc = cli.main(self._args())
        self.assertEqual(rc, 2)
        self.assertEqual(stderr.getvalue().strip(), message)
        self.create_mock.assert_not_called()
        self.fake_runner.start.assert_not_called()


class EnsureOutputDirTest(unittest.TestCase):
    """Behavior of cli._ensure_output_dir: makedirs with a warning fallback."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_creates_missing_nested_directory(self):
        out_dir = self.root / "Downloads" / "Video" / "nested"
        self.assertFalse(out_dir.exists())
        cli._ensure_output_dir({"output": {"dir": str(out_dir)}})
        self.assertTrue(out_dir.is_dir())

    def test_existing_directory_and_contents_survive(self):
        out_dir = self.root / "exists"
        out_dir.mkdir()
        keep = out_dir / "keep.txt"
        keep.write_text("keep", encoding="utf-8")
        cli._ensure_output_dir({"output": {"dir": str(out_dir)}})
        self.assertTrue(out_dir.is_dir())
        self.assertEqual(keep.read_text(encoding="utf-8"), "keep")

    def test_expands_tilde_before_creating(self):
        fake_home = self.root / "home"
        with mock.patch.dict(os.environ, {"HOME": str(fake_home)}):
            cli._ensure_output_dir({"output": {"dir": "~/Downloads/Video"}})
        self.assertTrue((fake_home / "Downloads" / "Video").is_dir())

    def test_failure_warns_on_stderr_and_does_not_raise(self):
        blocker = self.root / "blocker"
        blocker.write_text("not a directory", encoding="utf-8")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            cli._ensure_output_dir({"output": {"dir": str(blocker / "out")}})
        self.assertIn("could not create output directory", stderr.getvalue())

    def test_missing_or_empty_dir_is_a_noop(self):
        for cfg in ({}, {"output": {}}, {"output": {"dir": "   "}},
                    {"output": "not-a-dict"}):
            with self.subTest(cfg=cfg):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    cli._ensure_output_dir(cfg)
                self.assertEqual(stderr.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
