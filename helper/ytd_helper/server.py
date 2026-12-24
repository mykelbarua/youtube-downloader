"""HTTP server for ytd-helper: token-authed localhost API + web UI.

create_server() builds a ThreadingHTTPServer that serves the JSON API
under /api and the three static web UI files (/, /app.js, /style.css).
Every /api/* route except /api/health requires the X-YTD-Token header
to equal cfg["token"] (compared with hmac.compare_digest); anything
missing or wrong is 401 bad_token. No response ever carries a CORS
header, so a cross-origin page cannot read responses or pass a
preflight for the custom header.

Errors always have the shape {"error": {"code": ..., "message": ...}}
with the pinned codes: bad_token, not_found, bad_request, probe_failed,
oembed_failed, job_not_found, file_missing, payload_too_large, internal.

Request bodies are capped at MAX_BODY_BYTES (1 MiB) → 413
payload_too_large. Request logging is silenced (log_message is a no-op).
"""

from __future__ import annotations

import copy
import hmac
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .config import CONFIG_PATH_DEFAULT, DEFAULTS, save_config
from .jobs import JobSubmitError
from .probe import ProbingError
from .ytdlp import normalize_url

__all__ = ["MAX_BODY_BYTES", "YTDHTTPServer", "create_server"]

# Request bodies larger than this are refused before any bytes are read.
MAX_BODY_BYTES = 1024 * 1024  # 1 MiB

_OEMBED_URL = "https://www.youtube.com/oembed"
_OEMBED_TIMEOUT = 10
_OEMBED_TTL = 600.0

# Default page size for a bare GET /api/history (offset defaults to 0).
_HISTORY_DEFAULT_LIMIT = 50

# (HTTP method, path pattern, Handler method name); first match wins.
_ROUTES = (
    ("GET", re.compile(r"^/api/health$"), "_get_health"),
    ("GET", re.compile(r"^/api/probe$"), "_get_probe"),
    ("GET", re.compile(r"^/api/oembed$"), "_get_oembed"),
    ("GET", re.compile(r"^/api/jobs$"), "_get_jobs"),
    ("POST", re.compile(r"^/api/jobs$"), "_post_jobs"),
    ("POST", re.compile(r"^/api/jobs/([^/]+)/cancel$"), "_post_cancel"),
    ("GET", re.compile(r"^/api/history$"), "_get_history"),
    ("GET", re.compile(r"^/api/settings$"), "_get_settings"),
    ("PUT", re.compile(r"^/api/settings$"), "_put_settings"),
    ("POST", re.compile(r"^/api/reveal$"), "_post_reveal"),
    ("GET", re.compile(r"^/$"), "_get_index"),
    ("GET", re.compile(r"^/app\.js$"), "_get_app_js"),
    ("GET", re.compile(r"^/style\.css$"), "_get_style_css"),
)


class _ApiError(Exception):
    """A request failure that maps directly onto an error JSON response."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _error_payload(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def _deep_merge(target: dict, patch: dict) -> None:
    """Merge *patch* into *target* in place; nested dicts recurse."""
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_merge(target[key], value)
        else:
            target[key] = copy.deepcopy(value)


def _oembed_url(canonical: str) -> str:
    """The YouTube oembed URL for an already-normalized video URL."""
    query = urllib.parse.urlencode({"url": canonical, "format": "json"})
    return f"{_OEMBED_URL}?{query}"


def _default_oembed_fetch(canonical: str) -> dict:
    """urllib GET of YouTube's oembed endpoint; returns the parsed JSON.

    The route maps any exception raised here (network error, HTTP error,
    bad JSON, non-object payload) onto 422 oembed_failed.
    """
    with urllib.request.urlopen(
            _oembed_url(canonical), timeout=_OEMBED_TIMEOUT) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("oembed response was not a JSON object")
    return payload


def _validate_settings(cfg: dict, body) -> dict:
    """Validate a PUT /api/settings body and return the merged config.

    *body* must be a JSON object whose keys are a subset of DEFAULTS'
    top-level keys (so the token is not writable). Nested dicts are
    deep-merged over *cfg*; output.dir is expanduser'd and created on
    disk with os.makedirs(exist_ok=True). Raises _ApiError(400,
    "bad_request", ...) on anything invalid; *cfg* is left untouched.
    """
    if not isinstance(body, dict):
        raise _ApiError(400, "bad_request",
                        "settings body must be a JSON object")
    unknown = sorted(key for key in body if key not in DEFAULTS)
    if unknown:
        raise _ApiError(400, "bad_request",
                        "unknown setting(s): " + ", ".join(unknown))
    for key, value in body.items():
        if isinstance(DEFAULTS[key], dict) and not isinstance(value, dict):
            raise _ApiError(400, "bad_request",
                            f"{key} must be a JSON object")
    merged = copy.deepcopy(cfg)
    _deep_merge(merged, body)
    output = body.get("output")
    if isinstance(output, dict) and "dir" in output:
        raw_dir = output["dir"]
        if not isinstance(raw_dir, str) or not raw_dir:
            raise _ApiError(400, "bad_request",
                            "output.dir must be a non-empty string")
        expanded = os.path.expanduser(raw_dir)
        try:
            os.makedirs(expanded, exist_ok=True)
        except OSError as exc:
            raise _ApiError(
                400, "bad_request",
                f"cannot create output directory: {exc}") from exc
        merged["output"]["dir"] = expanded
    return merged


def _query_value(query: dict, name: str) -> str:
    values = query.get(name)
    return values[0] if values else ""


def _int_query_param(query: dict, name: str, default: int) -> int:
    values = query.get(name)
    if not values:
        return default
    try:
        value = int(values[0])
    except ValueError:
        raise _ApiError(400, "bad_request", f"{name} must be an integer")
    if value < 0:
        raise _ApiError(400, "bad_request", f"{name} must not be negative")
    return value


class YTDHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying the daemon's shared state."""

    daemon_threads = True

    def __init__(self, address, cfg, store, runner, probe_fn, web_dir,
                 config_path, oembed_fetch):
        self.cfg = cfg
        self.store = store
        self.runner = runner
        self.probe_fn = probe_fn
        self.web_dir = Path(web_dir)
        self.config_path = Path(config_path)
        self.oembed_fetch = oembed_fetch
        self.oembed_cache: dict = {}
        self.lock = threading.Lock()
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    """Serves the /api/* JSON routes and the static web UI files."""

    server_version = "ytd-helper/" + __version__

    # -- plumbing -----------------------------------------------------------

    def log_message(self, format, *args):
        """Silence request and error logging: the daemon stays quiet."""
        return

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def _dispatch(self, method: str) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        if (path == "/api" or path.startswith("/api/")) \
                and path != "/api/health":
            if not self._token_ok():
                self._send_json(401, _error_payload(
                    "bad_token", "missing or invalid X-YTD-Token"))
                return
        try:
            for route_method, pattern, handler_name in _ROUTES:
                if route_method != method:
                    continue
                match = pattern.match(path)
                if match is not None:
                    getattr(self, handler_name)(match, query)
                    return
        except _ApiError as exc:
            self._send_json(exc.status,
                            _error_payload(exc.code, exc.message))
            return
        except Exception:
            self._send_json(500, _error_payload(
                "internal", "internal server error"))
            return
        self._send_json(404, _error_payload("not_found", "not found"))

    def _token_ok(self) -> bool:
        supplied = self.headers.get("X-YTD-Token")
        if not supplied:
            return False
        with self.server.lock:
            expected = self.server.cfg.get("token") or ""
        return hmac.compare_digest(supplied.encode("utf-8"),
                                   str(expected).encode("utf-8"))

    # -- response / request helpers -----------------------------------------

    def _send_body(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self._send_body(status, body, "application/json; charset=utf-8")

    def _read_body(self) -> bytes:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            length = 0
        else:
            try:
                length = int(raw_length)
            except ValueError:
                raise _ApiError(400, "bad_request",
                                "invalid Content-Length")
            if length < 0:
                raise _ApiError(400, "bad_request",
                                "invalid Content-Length")
        if length > MAX_BODY_BYTES:
            # Refuse before reading; close the connection so the unread
            # body cannot be mistaken for the next request.
            self.close_connection = True
            raise _ApiError(413, "payload_too_large",
                            "request body exceeds 1 MiB")
        if not length:
            return b""
        return self.rfile.read(length)

    def _read_json(self):
        raw = self._read_body()
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise _ApiError(400, "bad_request",
                            "request body must be valid JSON")

    def _read_json_object(self) -> dict:
        body = self._read_json()
        if not isinstance(body, dict):
            raise _ApiError(400, "bad_request",
                            "request body must be a JSON object")
        return body

    def _send_static(self, filename: str, content_type: str,
                     transform=None) -> None:
        try:
            text = (self.server.web_dir / filename).read_text(
                encoding="utf-8")
        except OSError:
            raise _ApiError(404, "not_found", "not found")
        if transform is not None:
            text = transform(text)
        self._send_body(200, text.encode("utf-8"), content_type)

    # -- routes -------------------------------------------------------------

    def _get_health(self, match, query) -> None:
        self._send_json(200, {"ok": True, "version": __version__})

    def _get_probe(self, match, query) -> None:
        url = _query_value(query, "url")
        try:
            canonical = normalize_url(url)
        except ValueError as exc:
            raise _ApiError(400, "bad_request", str(exc)) from exc
        try:
            fields = self.server.probe_fn(canonical)
        except ValueError as exc:
            raise _ApiError(400, "bad_request", str(exc)) from exc
        except ProbingError as exc:
            raise _ApiError(422, "probe_failed", str(exc)) from exc
        self._send_json(200, fields)

    def _get_oembed(self, match, query) -> None:
        url = _query_value(query, "url")
        try:
            canonical = normalize_url(url)
        except ValueError as exc:
            raise _ApiError(400, "bad_request", str(exc)) from exc
        now = time.time()
        fields = None
        with self.server.lock:
            entry = self.server.oembed_cache.get(canonical)
            if entry is not None and now - entry["ts"] < _OEMBED_TTL:
                fields = entry["fields"]
        if fields is None:
            try:
                payload = self.server.oembed_fetch(canonical)
            except Exception as exc:
                raise _ApiError(
                    422, "oembed_failed",
                    str(exc) or "oembed request failed") from exc
            if not isinstance(payload, dict):
                raise _ApiError(422, "oembed_failed",
                                "oembed response was not a JSON object")
            fields = {
                "title": payload.get("title") or "",
                "author_name": payload.get("author_name") or "",
                "thumbnail_url": payload.get("thumbnail_url") or "",
            }
            with self.server.lock:
                self.server.oembed_cache[canonical] = {
                    "ts": time.time(), "fields": fields}
        self._send_json(200, fields)

    def _get_jobs(self, match, query) -> None:
        self._send_json(200, {"jobs": self.server.runner.snapshot()})

    def _post_jobs(self, match, query) -> None:
        body = self._read_json_object()
        url = body.get("url")
        options = body.get("options")
        if options is None:
            options = {}
        if not isinstance(url, str) or not url:
            raise _ApiError(400, "bad_request", "url is required")
        if not isinstance(options, dict):
            raise _ApiError(400, "bad_request",
                            "options must be a JSON object")
        try:
            job_id = self.server.runner.submit(url, options)
        except JobSubmitError as exc:
            raise _ApiError(400, "bad_request", str(exc)) from exc
        self._send_json(201, {"job_id": job_id})

    def _post_cancel(self, match, query) -> None:
        job_id = urllib.parse.unquote(match.group(1))
        if not self.server.runner.cancel(job_id):
            raise _ApiError(404, "job_not_found",
                            "no cancellable job with that id")
        self._send_json(200, {"cancelled": True})

    def _get_history(self, match, query) -> None:
        limit = _int_query_param(query, "limit", _HISTORY_DEFAULT_LIMIT)
        offset = _int_query_param(query, "offset", 0)
        jobs = self.server.store.list_jobs(limit=limit, offset=offset)
        self._send_json(200, {"jobs": jobs})

    def _get_settings(self, match, query) -> None:
        with self.server.lock:
            payload = copy.deepcopy(self.server.cfg)
        self._send_json(200, payload)

    def _put_settings(self, match, query) -> None:
        body = self._read_json()
        with self.server.lock:
            merged = _validate_settings(self.server.cfg, body)
            save_config(merged, self.server.config_path)
            # merged is a superset of cfg, so update() mutates the shared
            # dict in place without ever dropping a key (e.g. the token).
            self.server.cfg.update(merged)
        self._send_json(200, {"ok": True})

    def _post_reveal(self, match, query) -> None:
        body = self._read_json_object()
        job_id = body.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            raise _ApiError(400, "bad_request", "job_id is required")
        if self.server.store.get_job(job_id) is None:
            raise _ApiError(404, "job_not_found", "no job with that id")
        path = self.server.store.path_for_job(job_id)
        if path is None:
            raise _ApiError(409, "file_missing",
                            "downloaded file is no longer on disk")
        subprocess.run(["xdg-open", path])
        self._send_json(200, {"ok": True})

    def _get_index(self, match, query) -> None:
        with self.server.lock:
            token = str(self.server.cfg.get("token") or "")
        self._send_static(
            "index.html", "text/html; charset=utf-8",
            lambda text: text.replace("__YTD_TOKEN__", token))

    def _get_app_js(self, match, query) -> None:
        self._send_static("app.js", "text/javascript; charset=utf-8")

    def _get_style_css(self, match, query) -> None:
        self._send_static("style.css", "text/css; charset=utf-8")


def create_server(host: str, port: int, cfg: dict, store, runner, probe_fn,
                  web_dir, *, config_path=None,
                  oembed_fetch=None) -> ThreadingHTTPServer:
    """Build a ThreadingHTTPServer serving the API + web UI (not started).

    *probe_fn(url)* returns the probe fields dict and may raise
    ProbingError (→ 422 probe_failed) or ValueError (→ 400 bad_request).
    *runner* needs submit(url, options) / snapshot() / cancel(id).
    *config_path* is where PUT /api/settings persists *cfg* (defaults to
    config.CONFIG_PATH_DEFAULT); *oembed_fetch(canonical_url)* overrides
    the YouTube oembed HTTP call (tests inject a stub, production leaves
    it None for the urllib fetcher).
    """
    if config_path is None:
        config_path = CONFIG_PATH_DEFAULT
    if oembed_fetch is None:
        oembed_fetch = _default_oembed_fetch
    return YTDHTTPServer((host, port), cfg, store, runner, probe_fn,
                         web_dir, config_path, oembed_fetch)
