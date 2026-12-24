"""Tests for the bundled web UI in helper/web.

create_server() serves index.html (with __YTD_TOKEN__ replaced by the
real token), app.js and style.css from helper/web. These tests run a
real loopback server against that real directory and pin the static
contract the UI ships with: token injection, the pinned DOM skeleton
(header, four tab buttons, matching panels, script order, stylesheet),
the offline guarantee (no http(s):// outside 127.0.0.1/localhost) and
the API routes, hash-fragment parsing, polling rules and user-facing
texts app.js must contain.

No browser is driven here: the JavaScript is syntax-checked with
``node --check helper/web/app.js`` and the interactive flows are
verified manually.
"""

import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from ytd_helper import config
from ytd_helper.server import create_server
from ytd_helper.store import Store

HELPER_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = HELPER_DIR / "web"
TABS = ("add", "queue", "history", "settings")

# http(s):// plus its authority (stops at quotes, whitespace, brackets).
HTTP_URL_RE = re.compile(r"https?://[^\s\"'`<>()\\]+")
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})

# Element ids the page is built from; JS_IDS are the ones app.js binds.
PANEL_IDS = ("panel-add", "panel-queue", "panel-history", "panel-settings")
JS_IDS = (
    "banner",
    "add-form", "url-input", "probe-btn", "probe-result", "add-options",
    "quality", "sub-mode", "subtitles-manual", "subtitles-auto",
    "playlist-fields", "playlist-mode", "playlist-range",
    "container", "codec", "cookies-browser",
    "output-dir", "output-subfolder", "embed-thumbnail", "add-metadata",
    "add-btn", "add-result", "add-queue-link",
    "queue-status", "queue-list", "queue-empty",
    "history-status", "history-body",
    "settings-form", "settings-result", "settings-save",
    "set-port", "set-concurrency", "set-fragments", "set-quality", "set-codec",
    "set-container", "set-output-dir", "set-output-subfolder",
    "set-output-template", "set-restrict-filenames",
    "set-sub-mode", "set-sub-auto", "set-sub-sidecar-format",
    "set-sub-langs", "set-playlist-mode", "set-playlist-range",
    "set-cookies", "set-embed-thumbnail", "set-add-metadata",
    "token-display", "token-copy", "token-copy-note",
)
HTML_IDS = JS_IDS + PANEL_IDS + ("advanced",)


def external_urls(text):
    """Every http(s):// string in *text* whose host is not loopback."""
    found = []
    for match in HTTP_URL_RE.finditer(text):
        authority = match.group(0).split("://", 1)[1]
        host = authority.split("/", 1)[0].split(":", 1)[0].lower()
        if host not in LOOPBACK_HOSTS:
            found.append(match.group(0))
    return found


class _StubRunner:
    """Minimal JobRunner stand-in: these tests only hit static files."""

    def submit(self, url, options):
        return "job-1"

    def snapshot(self):
        return []

    def cancel(self, job_id):
        return False


class WebUiServerTest(unittest.TestCase):
    """Serves the real helper/web directory over loopback."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.config_path = root / "config.json"
        cls.cfg = config.load_config(cls.config_path)
        cls.token = cls.cfg["token"]
        cls.store = Store(root / "history.sqlite")
        cls.server = create_server(
            "127.0.0.1", 0, cls.cfg, cls.store, _StubRunner(),
            lambda url, cookies=None: {}, WEB_DIR,
            config_path=cls.config_path)
        cls.port = cls.server.server_address[1]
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

    # -- helpers ------------------------------------------------------------

    def get(self, path):
        """GET *path*; return (status, headers, body bytes), never raising."""
        url = "http://127.0.0.1:%d%s" % (self.port, path)
        try:
            with self.opener.open(url, timeout=10) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            headers = exc.headers
            exc.close()
            return exc.code, headers, raw

    def served(self, path):
        """Body of a 200 GET *path* decoded as UTF-8."""
        status, headers, raw = self.get(path)
        self.assertEqual(status, 200, "GET %s did not return 200" % path)
        return raw.decode("utf-8")

    def asset(self, name):
        """Raw text of helper/web/*name* (pre-token-injection)."""
        path = WEB_DIR / name
        self.assertTrue(path.is_file(), "missing web asset: %s" % path)
        return path.read_text(encoding="utf-8")

    # -- served files -------------------------------------------------------

    def test_index_served_with_injected_token(self):
        status, headers, raw = self.get("/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"),
                         "text/html; charset=utf-8")
        html = raw.decode("utf-8")
        self.assertIn('window.YTD_TOKEN="%s"' % self.token, html)
        self.assertNotIn("__YTD_TOKEN__", html)

    def test_index_pinned_skeleton(self):
        html = self.asset("index.html")
        self.assertRegex(html, r"<h1[^>]*>YTD</h1>")
        for tab in TABS:
            self.assertIn('data-tab="%s"' % tab, html)
            self.assertIn('data-panel="%s"' % tab, html)
        for element_id in HTML_IDS:
            self.assertIn('id="%s"' % element_id, html)
        self.assertIn("<details", html)
        self.assertIn('data-group="manual"', html)
        self.assertIn('data-group="auto"', html)
        self.assertIn("Manual", html)
        self.assertIn("Auto-generated", html)
        self.assertIn("Add to queue", html)
        js = self.asset("app.js")
        self.assertIn("Re-download", js)
        self.assertIn("Reveal", js)
        for heading in ("Date", "Title", "Status", "Size"):
            self.assertIn("<th>%s</th>" % heading, html)
        self.assertIn('href="style.css"', html)
        token_script = '<script>window.YTD_TOKEN="__YTD_TOKEN__";</script>'
        self.assertIn(token_script, html)
        app_script = '<script src="app.js"></script>'
        self.assertIn(app_script, html)
        self.assertLess(html.index(token_script), html.index(app_script))

    def test_index_has_no_external_urls(self):
        self.assertEqual(external_urls(self.asset("index.html")), [])

    def test_app_js_served_and_sends_token_header(self):
        status, headers, raw = self.get("/app.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"),
                         "text/javascript; charset=utf-8")
        js = raw.decode("utf-8")
        self.assertIn("X-YTD-Token", js)
        self.assertIn("window.YTD_TOKEN", js)

    def test_app_js_has_no_external_urls(self):
        self.assertEqual(external_urls(self.asset("app.js")), [])

    def test_style_css_served(self):
        status, headers, raw = self.get("/style.css")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"),
                         "text/css; charset=utf-8")
        css = raw.decode("utf-8")
        self.assertIn("{", css)
        self.assertEqual(external_urls(css), [])

    # -- app.js contract ----------------------------------------------------

    def test_app_js_binds_pinned_dom_ids(self):
        js = self.asset("app.js")
        for element_id in JS_IDS:
            self.assertIn('"%s"' % element_id, js,
                          "app.js never references element id %s"
                          % element_id)

    def test_app_js_uses_pinned_api_routes(self):
        js = self.asset("app.js")
        for snippet in (
                '"/api/probe?url="',
                '"/api/jobs"',
                '"/cancel"',
                '"/api/history?limit=50"',
                '"/api/reveal"',
                '"/api/settings"',
                '"GET"', '"POST"', '"PUT"'):
            self.assertIn(snippet, js)

    def test_app_js_probe_passes_cookies_browser(self):
        js = self.asset("app.js")
        # Probe URL is built only after ensureSettings() settles, and adds
        # the cookies browser unless the setting is absent or "none".
        settings_at = js.index("const cfg = await ensureSettings();")
        path_at = js.index('let probePath = "/api/probe?url="')
        self.assertLess(settings_at, path_at)
        self.assertIn('probePath += "&cookies=" + encodeURIComponent(browser);',
                      js)
        self.assertIn('browser !== "none"', js)
        self.assertLess(path_at, js.index('"&cookies="'))

    def test_app_js_hash_routing_uses_fragment_url(self):
        js = self.asset("app.js")
        self.assertIn("location.hash", js)
        self.assertNotIn("location.search", js)
        self.assertIn("hashchange", js)
        self.assertIn("URLSearchParams", js)
        self.assertIn('params.get("url")', js)
        self.assertIn('"[data-tab]"', js)
        self.assertIn('"[data-panel]"', js)
        self.assertIn('"#add?url="', js)

    def test_app_js_polls_queue_only_while_visible(self):
        js = self.asset("app.js")
        self.assertIn("2000", js)
        self.assertIn("setTimeout", js)
        self.assertIn("clearTimeout", js)
        self.assertIn("document.hidden", js)
        self.assertIn("visibilitychange", js)
        self.assertIn("progress-fill", js)
        self.assertIn("style.width", js)

    def test_app_js_handles_finished_job_cancel(self):
        js = self.asset("app.js")
        self.assertIn("job_not_found", js)
        self.assertIn("already finished", js)

    def test_app_js_quality_select_filtered_to_pinned_ladder(self):
        js = self.asset("app.js")
        self.assertIn(
            'QUALITY_LADDER = ["2160", "1440", "1080", "720", "480", "360"]',
            js)
        self.assertIn("QUALITY_LADDER.indexOf(String(height)) === -1", js)

    def test_app_js_review_guards(self):
        js = self.asset("app.js")
        # Add tab: single-flight probe, stale responses discarded by counter.
        self.assertIn('if ($("probe-btn").disabled) return;', js)
        self.assertIn("state.probeSeq += 1", js)
        self.assertIn("if (seq !== state.probeSeq) return;", js)
        # Settings: an empty filename template is rejected client-side.
        self.assertIn("Filename template must not be empty.", js)
        # History: rows without a url disable Re-download.
        self.assertIn("No URL recorded for this job", js)
        # Queue poll tick survives a rendering exception.
        self.assertIn("Queue refresh failed — retrying.", js)

    def test_app_js_banner_and_token_copy(self):
        js = self.asset("app.js")
        self.assertIn("Token rejected — check Settings", js)
        self.assertIn("navigator.clipboard", js)
        self.assertIn("execCommand", js)
        self.assertIn('createElement("textarea")', js)
        self.assertIn("Port changes need a restart", self.asset("index.html"))

    def test_settings_and_add_options_include_fragments(self):
        html = self.asset("index.html")
        js = self.asset("app.js")
        self.assertIn("Parallel fragments", html)
        self.assertIn('id="set-fragments"', html)
        self.assertIn('id="set-fragments" type="number" min="1" max="16"',
                      html)
        # Settings form loads, validates and saves the field...
        self.assertIn('$("set-fragments").value', js)
        self.assertIn("Parallel fragments must be a whole number "
                      "from 1 to 16.", js)
        self.assertIn("fragments: fragments", js)
        # ...and the Add tab sends the current setting (fallback 4) with
        # every new job so it applies immediately, without a restart.
        self.assertIn("fragments: fragmentCount(cfg.fragments)", js)

    def test_external_url_scanner_flags_only_foreign_hosts(self):
        self.assertEqual(
            external_urls('load("https://cdn.example.com/lib.js")'),
            ["https://cdn.example.com/lib.js"])
        self.assertEqual(
            external_urls("see http://example.org/x and "
                          "https://www.youtube.com/watch?v=x"),
            ["http://example.org/x", "https://www.youtube.com/watch?v=x"])
        self.assertEqual(
            external_urls('fetch("http://127.0.0.1:8756/api/health")'), [])
        self.assertEqual(external_urls('fetch("http://localhost:8756/")'), [])
        self.assertEqual(external_urls("no links here"), [])


if __name__ == "__main__":
    unittest.main()
