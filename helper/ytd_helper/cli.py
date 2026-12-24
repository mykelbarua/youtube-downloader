"""Command-line entry point for ytd-helper.

Wires everything together: config + token, yt-dlp/ffmpeg resolution,
the SQLite job store, the job runner and the localhost HTTP server,
then serves on 127.0.0.1 until SIGTERM or Ctrl-C.
"""

from __future__ import annotations

import argparse
import errno
import os
import signal
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__
from .config import (CONFIG_PATH_DEFAULT, DATA_DIR_DEFAULT, ensure_token,
                     load_config)
from .jobs import JobRunner
from .probe import probe_url
from .server import create_server
from .store import Store
from .ytdlp import ResolutionError, resolve_ffmpeg, resolve_ytdlp

__all__ = ["main"]

_HOST = "127.0.0.1"
_WEB_DIR = Path(__file__).resolve().parent.parent / "web"
_FFMPEG_WARNING = ("ffmpeg not found — merging and subtitle embedding "
                   "will be unavailable")
_PORT_IN_USE = ("Port {port} already in use — pass --port <other> or "
                "stop the other instance")


def _ensure_output_dir(cfg: dict) -> None:
    """Create the configured output directory if it is missing.

    The default (``~/Downloads/Video``) is often absent on a fresh setup.
    A failure must not stop the daemon: warn on stderr and continue, since
    the job runner retries the creation per job and fails that job with a
    clear message if the directory still cannot be made.
    """
    output = cfg.get("output")
    raw = output.get("dir") if isinstance(output, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        return
    path = os.path.expanduser(raw)
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as exc:
        print(f"warning: could not create output directory {path}: {exc}",
              file=sys.stderr)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ytd-helper",
        description="Local download manager helper for YouTube Downloader.")
    parser.add_argument("--port", type=int, metavar="INT",
                        help="port to listen on (default: config port)")
    parser.add_argument("--config", metavar="PATH",
                        help="config file path")
    parser.add_argument("--data-dir", metavar="PATH",
                        help="data directory (history.sqlite, bin/)")
    parser.add_argument("--open", action="store_true",
                        help="open the web UI in a browser once serving")
    parser.add_argument("--foreground", action="store_true",
                        help="run in the foreground (always the case)")
    parser.add_argument("--version", action="store_true",
                        help="print the version and exit")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.version:
        print(f"ytd-helper {__version__}")
        return 0

    config_path = Path(args.config) if args.config else CONFIG_PATH_DEFAULT
    data_dir = Path(args.data_dir) if args.data_dir else DATA_DIR_DEFAULT
    data_dir.mkdir(parents=True, exist_ok=True)

    cfg = load_config(config_path)
    ensure_token(cfg, config_path)
    _ensure_output_dir(cfg)
    port = args.port if args.port is not None else cfg["port"]

    try:
        ytdlp = resolve_ytdlp(data_dir)
    except ResolutionError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    ffmpeg = resolve_ffmpeg(data_dir)
    if ffmpeg is None:
        print(_FFMPEG_WARNING, file=sys.stderr)

    store = Store(data_dir / "history.sqlite")
    # One probe TTL cache shared by the HTTP probe route and JobRunner:
    # both key on (url, cookie browser), so a job reuses an Add-tab probe.
    probe_cache: dict = {}
    runner = JobRunner(store, ytdlp, ffmpeg, concurrency=cfg["concurrency"],
                       probe_cache=probe_cache)

    def probe_fn(url, cookies=None):
        return probe_url(url, ytdlp, cache=probe_cache, cookies=cookies)

    try:
        server = create_server(_HOST, port, cfg, store, runner, probe_fn,
                               _WEB_DIR, config_path=config_path)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            print(_PORT_IN_USE.format(port=port), file=sys.stderr)
            return 2
        raise

    runner.start()

    if args.open:
        url = f"http://127.0.0.1:{port}/"
        # Timer passes *args to the callback: unpacking a bare string would
        # call webbrowser.open once per character, so wrap the URL in a list.
        threading.Timer(0.7, webbrowser.open, [url]).start()

    def _handle_sigterm(signum, frame):
        # shutdown() blocks until serve_forever() returns, and the main
        # thread is the one inside serve_forever(), so call it elsewhere.
        threading.Thread(target=server.shutdown, daemon=True).start()

    previous_sigterm = signal.signal(signal.SIGTERM, _handle_sigterm)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, previous_sigterm)
        server.server_close()
        runner.stop()
    return 0
