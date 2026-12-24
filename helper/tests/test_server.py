"""Tests for ytd_helper.server: the localhost HTTP API and token auth.

create_server() runs on an ephemeral port in a daemon thread; every
request goes through urllib to 127.0.0.1 with proxies disabled. The
probe function and the oembed fetcher are injected stubs (yt-dlp and
youtube.com are never contacted), xdg-open is patched out, and the
config lives in a temp dir so the real ~/.config/ytd-helper is never
touched.
"""

import json
import os
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from ytd_helper import __version__, config
from ytd_helper import server as server_module
from ytd_helper.jobs import JobSubmitError
from ytd_helper.probe import ProbingError
from ytd_helper.server import MAX_BODY_BYTES, create_server
from ytd_helper.store import Store

WATCH_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
SHORT_URL = "https://youtu.be/jNQXAC9IVRw"
# Valid 11-char video ids wired to the stub probe's failure modes.
FAIL_PROBE_URL = "https://www.youtube.com/watch?v=FAILPROBE00"
BAD_VALUE_URL = "https://www.youtube.com/watch?v=BADPROBE000"
OEMBED_FAIL_URL = "https://www.youtube.com/watch?v=OEMBEDFAIL1"
OEMBED_TTL_URL = "https://www.youtube.com/watch?v=OEMBEDTTL01"

PROBE_FIELDS = {
    "title": "Me at the zoo",
    "duration": 19,
    "channel": "jawed",
    "thumbnail": "https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg",
    "is_playlist": False,
    "entry_count": None,
    "qualities": [{"height": 720, "label": "720p", "ext": "mp4",
                   "vcodec": "avc1", "tbr": 1000}],
    "audio_only": [],
    "subtitles": {"manual": [], "auto": []},
}

PROBE_CALLS = []


def stub_probe(url):
    """probe_fn stand-in: canned fields plus two failure knobs."""
    PROBE_CALLS.append(url)
    if url == "not a url":
        raise ValueError("not a YouTube URL")
    if url == BAD_VALUE_URL:
        raise ValueError("rejected by probe")
    if url == FAIL_PROBE_URL:
        raise ProbingError("yt-dlp -J exited 1 for " + url)
    return dict(PROBE_FIELDS)


class StubRunner:
    """Duck-typed JobRunner: records calls, never runs anything."""

    def __init__(self):
        self.submitted = []
        self.snapshots = []
        self.cancellable = set()
        self.cancel_calls = []

    def submit(self, url, options):
        if options.get("quality") == "bogus":
            raise JobSubmitError("quality: bogus is not a valid choice")
        job_id = "job-%d" % (len(self.submitted) + 1)
        self.submitted.append({"id": job_id, "url": url, "options": options})
        return job_id

    def snapshot(self):
        return list(self.snapshots)

    def cancel(self, job_id):
        self.cancel_calls.append(job_id)
        return job_id in self.cancellable


class StubOEmbed:
    """oembed fetcher stand-in: canned payload, optional failure."""

    def __init__(self):
        self.calls = []
        self.fail = False

    def __call__(self, canonical):
        self.calls.append(canonical)
        if self.fail:
            raise OSError("oembed unreachable")
        return {
            "title": "Me at the zoo",
            "author_name": "jawed",
            "thumbnail_url":
                "https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg",
            "provider_name": "YouTube",
        }


class ServerTest(unittest.TestCase):
    """End-to-end behavior of create_server over real loopback HTTP."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)

        cls.config_path = cls.root / "config.json"
        cls.cfg = config.load_config(cls.config_path)
        cls.token = cls.cfg["token"]
        cls.store = Store(cls.root / "history.sqlite")

        cls.runner = StubRunner()
        cls.oembed = StubOEmbed()
        cls.web_dir = cls.root / "web"
        cls.web_dir.mkdir()
        (cls.web_dir / "index.html").write_text(
            '<!doctype html><html><head>'
            '<link rel="stylesheet" href="style.css"></head><body>'
            '<script>window.YTD_TOKEN="__YTD_TOKEN__";</script>'
            '<script src="app.js"></script></body></html>',
            encoding="utf-8")
        (cls.web_dir / "app.js").write_text("// app.js\n", encoding="utf-8")
        (cls.web_dir / "style.css").write_text("body {}\n", encoding="utf-8")

        cls.server = create_server(
            "127.0.0.1", 0, cls.cfg, cls.store, cls.runner, stub_probe,
            cls.web_dir, config_path=cls.config_path,
            oembed_fetch=cls.oembed)
        cls.port = cls.server.server_address[1]
        cls.base = "http://127.0.0.1:%d" % cls.port
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, kwargs={"poll_interval": 0.05},
            daemon=True)
        cls.thread.start()
        # Loopback must never be routed through a proxy.
        cls.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        cls.tmp.cleanup()

    def setUp(self):
        PROBE_CALLS.clear()
        self.oembed.calls.clear()
        self.oembed.fail = False

    # -- helpers ------------------------------------------------------------

    def request(self, method, path, body=None, token=None):
        """Send one request; return (status, headers, raw_body_bytes)."""
        data = None
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        elif body is not None:
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data,
                                     method=method)
        if token is not None:
            req.add_header("X-YTD-Token", token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(req, timeout=10) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            headers = exc.headers
            exc.close()
            return exc.code, headers, raw

    def json_call(self, method, path, body=None, token=None):
        """Like request() but decodes the response body as JSON."""
        status, headers, raw = self.request(method, path, body=body,
                                            token=token)
        return status, headers, json.loads(raw.decode("utf-8"))

    def assert_error(self, result, status, code):
        """Assert the pinned error JSON shape, status and code."""
        actual_status, headers, payload = result
        self.assertEqual(actual_status, status)
        self.assertEqual(set(payload), {"error"})
        self.assertEqual(set(payload["error"]), {"code", "message"})
        self.assertEqual(payload["error"]["code"], code)
        self.assertTrue(payload["error"]["message"])
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    # -- health / auth ------------------------------------------------------

    def test_health_no_auth(self):
        status, headers, payload = self.json_call("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True, "version": __version__})

    def test_bad_token_401(self):
        result = self.json_call("GET", "/api/settings", token="0" * 32)
        self.assert_error(result, 401, "bad_token")

    def test_missing_token_401(self):
        result = self.json_call("GET", "/api/settings")
        self.assert_error(result, 401, "bad_token")

    def test_no_cors_header(self):
        responses = [
            self.request("GET", "/api/health"),
            self.request("GET", "/api/settings", token=self.token),
            self.request("GET", "/api/settings"),
            self.request("GET", "/"),
            self.request("GET", "/nope"),
        ]
        for status, headers, _raw in responses:
            self.assertNotIn("Access-Control-Allow-Origin", headers)
            self.assertEqual(
                [name for name in headers.keys()
                 if name.lower().startswith("access-control-")],
                [])

    # -- probe --------------------------------------------------------------

    def test_probe_stub_ok(self):
        query = urllib.parse.urlencode({"url": SHORT_URL})
        status, headers, payload = self.json_call(
            "GET", "/api/probe?" + query, token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(payload, PROBE_FIELDS)
        # The route normalized youtu.be to the canonical watch URL.
        self.assertEqual(PROBE_CALLS, [WATCH_URL])

    def test_probe_bad_url_400(self):
        paths = [
            "/api/probe?" + urllib.parse.urlencode({"url": "not a url"}),
            "/api/probe?url=",
            "/api/probe",
        ]
        for path in paths:
            result = self.json_call("GET", path, token=self.token)
            self.assert_error(result, 400, "bad_request")

    def test_probe_stub_value_error_400(self):
        query = urllib.parse.urlencode({"url": BAD_VALUE_URL})
        result = self.json_call("GET", "/api/probe?" + query,
                                token=self.token)
        self.assert_error(result, 400, "bad_request")

    def test_probe_failed_422(self):
        query = urllib.parse.urlencode({"url": FAIL_PROBE_URL})
        result = self.json_call("GET", "/api/probe?" + query,
                                token=self.token)
        self.assert_error(result, 422, "probe_failed")

    # -- oembed -------------------------------------------------------------

    def test_oembed_stub_ok_and_cached(self):
        query = urllib.parse.urlencode({"url": SHORT_URL})
        status, headers, payload = self.json_call(
            "GET", "/api/oembed?" + query, token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(payload, {
            "title": "Me at the zoo",
            "author_name": "jawed",
            "thumbnail_url":
                "https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg",
        })
        self.assertEqual(self.oembed.calls, [WATCH_URL])
        # A second call within the 600 s TTL is served from the cache.
        status, headers, payload = self.json_call(
            "GET", "/api/oembed?" + query, token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(self.oembed.calls, [WATCH_URL])

    def test_oembed_cache_expires_after_ttl(self):
        query = urllib.parse.urlencode({"url": OEMBED_TTL_URL})
        clock = {"now": 1000.0}
        with mock.patch.object(server_module.time, "time",
                               side_effect=lambda: clock["now"]):
            status, _, payload = self.json_call(
                "GET", "/api/oembed?" + query, token=self.token)
            self.assertEqual(status, 200)
            self.assertEqual(len(self.oembed.calls), 1)

            clock["now"] += 599.0
            status, _, payload = self.json_call(
                "GET", "/api/oembed?" + query, token=self.token)
            self.assertEqual(status, 200)
            self.assertEqual(len(self.oembed.calls), 1)  # still cached

            clock["now"] += 2.0  # 601 s after the first fetch: stale
            status, _, payload = self.json_call(
                "GET", "/api/oembed?" + query, token=self.token)
            self.assertEqual(status, 200)
            self.assertEqual(len(self.oembed.calls), 2)  # refetched

    def test_oembed_failed_422(self):
        self.oembed.fail = True
        query = urllib.parse.urlencode({"url": OEMBED_FAIL_URL})
        result = self.json_call("GET", "/api/oembed?" + query,
                                token=self.token)
        self.assert_error(result, 422, "oembed_failed")

    def test_oembed_bad_url_400(self):
        query = urllib.parse.urlencode({"url": "not a url"})
        result = self.json_call("GET", "/api/oembed?" + query,
                                token=self.token)
        self.assert_error(result, 400, "bad_request")

    def test_default_oembed_fetcher_pinned_url_and_timeout(self):
        class FakeResponse:
            def __init__(self, payload):
                self._payload = payload

            def read(self):
                return self._payload

            def __enter__(self):
                return self

            def __exit__(self, *exc_info):
                return False

        response = FakeResponse(json.dumps({
            "title": "T", "author_name": "A", "thumbnail_url": "U",
        }).encode("utf-8"))
        expected_url = (
            "https://www.youtube.com/oembed?url="
            "https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DjNQXAC9IVRw"
            "&format=json")
        with mock.patch("urllib.request.urlopen",
                        return_value=response) as urlopen:
            payload = server_module._default_oembed_fetch(WATCH_URL)
        self.assertEqual(payload["title"], "T")
        urlopen.assert_called_once_with(expected_url, timeout=10)

    # -- jobs ---------------------------------------------------------------

    def test_create_job(self):
        options = {"quality": "720", "container": "mp4"}
        status, headers, payload = self.json_call(
            "POST", "/api/jobs", body={"url": SHORT_URL, "options": options},
            token=self.token)
        self.assertEqual(status, 201)
        self.assertEqual(set(payload), {"job_id"})
        recorded = self.runner.submitted[-1]
        self.assertEqual(recorded["id"], payload["job_id"])
        self.assertEqual(recorded["url"], SHORT_URL)
        self.assertEqual(recorded["options"], options)

    def test_create_job_invalid(self):
        result = self.json_call(
            "POST", "/api/jobs",
            body={"url": WATCH_URL, "options": {"quality": "bogus"}},
            token=self.token)
        self.assert_error(result, 400, "bad_request")
        self.assertIn("bogus", result[2]["error"]["message"])

    def test_create_job_malformed_body_400(self):
        bodies = [
            {"options": {}},                        # url missing
            {"url": WATCH_URL, "options": []},      # options not an object
            ["not", "an", "object"],                # body not an object
        ]
        for body in bodies:
            result = self.json_call("POST", "/api/jobs", body=body,
                                    token=self.token)
            self.assert_error(result, 400, "bad_request")
        # Raw invalid JSON on the wire → 400, no traceback.
        status, headers, raw = self.request(
            "POST", "/api/jobs", body=b"{not json", token=self.token)
        self.assertEqual(status, 400)
        self.assertEqual(
            json.loads(raw.decode("utf-8"))["error"]["code"], "bad_request")
        # Empty body → 400.
        result = self.json_call("POST", "/api/jobs", token=self.token)
        self.assert_error(result, 400, "bad_request")

    def test_jobs_snapshot(self):
        self.runner.snapshots = [
            {"id": "a", "status": "downloading", "progress": 42.0},
        ]
        try:
            status, headers, payload = self.json_call(
                "GET", "/api/jobs", token=self.token)
        finally:
            self.runner.snapshots = []
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"jobs": [
            {"id": "a", "status": "downloading", "progress": 42.0}]})

    def test_cancel_unknown_404(self):
        result = self.json_call("POST", "/api/jobs/deadbeef/cancel",
                                token=self.token)
        self.assert_error(result, 404, "job_not_found")
        self.assertEqual(self.runner.cancel_calls[-1], "deadbeef")

    def test_cancel_ok(self):
        self.runner.cancellable.add("live-job")
        try:
            result = self.json_call("POST", "/api/jobs/live-job/cancel",
                                    token=self.token)
        finally:
            self.runner.cancellable.discard("live-job")
        self.assertEqual(result[0], 200)
        self.assertEqual(result[2], {"cancelled": True})
        self.assertIn("live-job", self.runner.cancel_calls)

    # -- history ------------------------------------------------------------

    def test_history_limit_offset(self):
        baseline = len(self.store.list_jobs(limit=10000))
        seed_ids = []
        for index in range(3):
            seed_ids.append(self.store.record_job({
                "url": WATCH_URL, "status": "done",
                "title": "seed-%d" % index}))
            time.sleep(0.01)

        status, headers, payload = self.json_call(
            "GET", "/api/history?limit=2", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual([job["id"] for job in payload["jobs"]],
                         [seed_ids[2], seed_ids[1]])

        status, headers, payload = self.json_call(
            "GET", "/api/history?limit=2&offset=1", token=self.token)
        self.assertEqual([job["id"] for job in payload["jobs"]],
                         [seed_ids[1], seed_ids[0]])

        status, headers, payload = self.json_call(
            "GET", "/api/history?limit=10000", token=self.token)
        self.assertEqual(len(payload["jobs"]), baseline + 3)
        newest = payload["jobs"][0]
        self.assertEqual(newest["id"], seed_ids[2])
        self.assertIn("file_paths", newest)
        self.assertIn("created_at", newest)

    def test_history_default_limit_is_50(self):
        baseline = len(self.store.list_jobs(limit=10000))
        for index in range(55):
            self.store.record_job({
                "url": WATCH_URL, "status": "done",
                "title": "bulk-%d" % index})
        total = baseline + 55
        self.assertGreater(total, 50)

        # A bare GET /api/history applies the pinned defaults: limit=50,
        # offset=0. With the store holding more than 50 rows, a limit
        # default of 100 would return more than 50 and fail here.
        status, headers, payload = self.json_call("GET", "/api/history",
                                                  token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["jobs"]), 50)

        # The remaining rows are really there; a larger limit returns them.
        status, headers, payload = self.json_call(
            "GET", "/api/history?limit=1000", token=self.token)
        self.assertEqual(len(payload["jobs"]), total)

    def test_history_invalid_params_400(self):
        for query in ("limit=abc", "limit=", "offset=xyz", "limit=-1",
                      "offset=-2", "limit=1.5"):
            result = self.json_call("GET", "/api/history?" + query,
                                    token=self.token)
            self.assert_error(result, 400, "bad_request")

    # -- settings -----------------------------------------------------------

    def test_settings_roundtrip(self):
        status, headers, payload = self.json_call(
            "PUT", "/api/settings", body={"quality": "720"},
            token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True})
        self.assertEqual(headers.get("Content-Type"),
                         "application/json; charset=utf-8")

        status, headers, payload = self.json_call(
            "GET", "/api/settings", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(payload["quality"], "720")
        self.assertEqual(payload["token"], self.token)
        self.assertEqual(self.cfg["quality"], "720")

        # Persisted atomically with mode 0600.
        self.assertEqual(os.stat(self.config_path).st_mode & 0o777, 0o600)
        on_disk = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["quality"], "720")
        self.assertEqual(on_disk["token"], self.token)

    def test_settings_unknown_key_400(self):
        _, _, before = self.json_call("GET", "/api/settings",
                                      token=self.token)
        result = self.json_call("PUT", "/api/settings",
                                body={"bogus": 1}, token=self.token)
        self.assert_error(result, 400, "bad_request")
        _, _, after = self.json_call("GET", "/api/settings",
                                     token=self.token)
        self.assertEqual(after, before)

    def test_settings_token_not_writable_400(self):
        result = self.json_call("PUT", "/api/settings",
                                body={"token": "f" * 32}, token=self.token)
        self.assert_error(result, 400, "bad_request")
        self.assertEqual(self.cfg["token"], self.token)

    def test_settings_malformed_values_400(self):
        _, _, before = self.json_call("GET", "/api/settings",
                                      token=self.token)
        bodies = [
            ["not", "an", "object"],
            "not an object",
            {"output": "not an object"},
            {"output": {"dir": 7}},
            {"output": {"dir": ""}},
        ]
        for body in bodies:
            result = self.json_call("PUT", "/api/settings", body=body,
                                    token=self.token)
            self.assert_error(result, 400, "bad_request")
        _, _, after = self.json_call("GET", "/api/settings",
                                     token=self.token)
        self.assertEqual(after, before)

    def test_settings_deep_merge_and_output_dir(self):
        out_dir = self.root / "downloads" / "fresh"
        status, headers, payload = self.json_call(
            "PUT", "/api/settings",
            body={"output": {"dir": str(out_dir), "subfolder": "channel"}},
            token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True})
        self.assertTrue(out_dir.is_dir())

        status, headers, settings = self.json_call(
            "GET", "/api/settings", token=self.token)
        self.assertEqual(settings["output"]["dir"], str(out_dir))
        self.assertEqual(settings["output"]["subfolder"], "channel")
        # Deep merge: unspecified nested keys survive from DEFAULTS.
        self.assertEqual(settings["output"]["template"],
                         config.DEFAULTS["output"]["template"])
        self.assertFalse(settings["output"]["restrict_filenames"])
        self.assertEqual(settings["postprocess"],
                         config.DEFAULTS["postprocess"])

    def test_settings_output_dir_oserror_400(self):
        blocker = self.root / "blocker"
        blocker.write_text("not a directory", encoding="utf-8")
        _, _, before = self.json_call("GET", "/api/settings",
                                      token=self.token)
        result = self.json_call(
            "PUT", "/api/settings",
            body={"output": {"dir": str(blocker / "sub")}},
            token=self.token)
        self.assert_error(result, 400, "bad_request")
        _, _, after = self.json_call("GET", "/api/settings",
                                     token=self.token)
        self.assertEqual(after, before)

    # -- reveal -------------------------------------------------------------

    def test_reveal_unknown_404(self):
        result = self.json_call("POST", "/api/reveal",
                                body={"job_id": "nope"}, token=self.token)
        self.assert_error(result, 404, "job_not_found")

    def test_reveal_file_missing_409(self):
        job_id = self.store.record_job({
            "url": WATCH_URL, "status": "done",
            "file_paths": [str(self.root / "no-such-file.mp4")]})
        result = self.json_call("POST", "/api/reveal",
                                body={"job_id": job_id}, token=self.token)
        self.assert_error(result, 409, "file_missing")

    def test_reveal_ok(self):
        media = self.root / "reveal-me.mp4"
        media.write_bytes(b"video")
        job_id = self.store.record_job({
            "url": WATCH_URL, "status": "done",
            "file_paths": [str(media)]})
        with mock.patch("subprocess.run") as run:
            result = self.json_call("POST", "/api/reveal",
                                    body={"job_id": job_id},
                                    token=self.token)
        self.assertEqual(result[0], 200)
        self.assertEqual(result[2], {"ok": True})
        run.assert_called_once_with(["xdg-open", str(media)])

    # -- static / routing ---------------------------------------------------

    def test_static_index_injects_token(self):
        status, headers, raw = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"),
                         "text/html; charset=utf-8")
        html = raw.decode("utf-8")
        self.assertIn('window.YTD_TOKEN="%s"' % self.token, html)
        self.assertNotIn("__YTD_TOKEN__", html)

    def test_static_assets(self):
        status, headers, raw = self.request("GET", "/app.js")
        self.assertEqual(status, 200)
        self.assertEqual(raw, b"// app.js\n")
        self.assertEqual(headers.get("Content-Type"),
                         "text/javascript; charset=utf-8")
        status, headers, raw = self.request("GET", "/style.css")
        self.assertEqual(status, 200)
        self.assertEqual(raw, b"body {}\n")
        self.assertEqual(headers.get("Content-Type"),
                         "text/css; charset=utf-8")

    def test_404_unknown_path(self):
        result = self.json_call("GET", "/nope")
        self.assert_error(result, 404, "not_found")

    def test_unknown_api_path_requires_auth(self):
        result = self.json_call("GET", "/api/does-not-exist")
        self.assert_error(result, 401, "bad_token")
        result = self.json_call("GET", "/api/does-not-exist",
                                token=self.token)
        self.assert_error(result, 404, "not_found")

    # -- body cap -----------------------------------------------------------

    def test_payload_too_large_413(self):
        # Announce an oversized body without sending it: the server must
        # reject on Content-Length alone and never wait for the bytes.
        request = (
            "POST /api/jobs HTTP/1.1\r\n"
            "Host: 127.0.0.1:%d\r\n"
            "X-YTD-Token: %s\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: %d\r\n"
            "Connection: close\r\n"
            "\r\n" % (self.port, self.token, MAX_BODY_BYTES + 1)
        ).encode("ascii")
        with socket.create_connection(("127.0.0.1", self.port),
                                      timeout=5) as sock:
            sock.sendall(request)
            chunks = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        raw = b"".join(chunks)
        head, _, body = raw.partition(b"\r\n\r\n")
        status_line = head.split(b"\r\n", 1)[0].split()
        self.assertEqual(status_line[1], b"413")
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["error"]["code"], "payload_too_large")

    def test_body_at_size_limit_is_accepted(self):
        pad = "x" * MAX_BODY_BYTES
        body = {"url": WATCH_URL, "options": {"pad": pad}}
        raw = json.dumps(body).encode("utf-8")
        excess = len(raw) - MAX_BODY_BYTES
        body["options"]["pad"] = pad[:-excess]
        raw = json.dumps(body).encode("utf-8")
        self.assertEqual(len(raw), MAX_BODY_BYTES)
        status, headers, payload = self.json_call(
            "POST", "/api/jobs", body=raw, token=self.token)
        self.assertEqual(status, 201)


if __name__ == "__main__":
    unittest.main()
