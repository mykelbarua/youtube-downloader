"""Tests for ytd_helper.config: defaults, persistence, and auth token."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from ytd_helper import config

TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")


class ConfigTest(unittest.TestCase):
    """Behavior of load_config / save_config / ensure_token."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Nested, non-existent parent: exercises save_config's mkdir.
        self.path = Path(tmp.name) / "cfg" / "config.json"

    def test_roundtrip(self):
        cfg = config.load_config(self.path)
        cfg["port"] = 9999
        cfg["output"]["dir"] = "/srv/videos"
        config.save_config(cfg, self.path)

        loaded = config.load_config(self.path)
        self.assertEqual(loaded, cfg)
        self.assertEqual(loaded["token"], cfg["token"])

    def test_token_created_once(self):
        first = config.load_config(self.path)
        second = config.load_config(self.path)
        self.assertTrue(TOKEN_RE.match(first["token"]))
        self.assertEqual(first["token"], second["token"])

    def test_file_mode_0600(self):
        config.save_config({"token": "0" * 32}, self.path)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_load_creates_defaults(self):
        cfg = config.load_config(self.path)
        for key in config.DEFAULTS:
            self.assertIn(key, cfg)
        self.assertEqual(cfg["subtitles"], config.DEFAULTS["subtitles"])
        self.assertEqual(cfg["output"], config.DEFAULTS["output"])
        self.assertTrue(self.path.is_file())
        on_disk = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["port"], 8756)
        self.assertEqual(on_disk["fragments"], 4)
        self.assertTrue(TOKEN_RE.match(on_disk["token"]))

    def test_defaults_exact_shape(self):
        # DEFAULTS is the pinned option/config contract: fragments sits
        # top-level next to concurrency, defaulting to 4.
        self.assertEqual(config.DEFAULTS, {
            "port": 8756,
            "concurrency": 2,
            "fragments": 4,
            "output": {"dir": "~/Downloads/Video", "subfolder": "none",
                       "template": "%(title)s [%(id)s].%(ext)s",
                       "restrict_filenames": False},
            "quality": "best", "codec": "compatible", "container": "mp4",
            "subtitles": {"langs": [], "auto": False, "mode": "none",
                          "sidecar_format": "srt"},
            "playlist": {"mode": "all", "range": ""},
            "cookies": {"browser": "none"},
            "postprocess": {"embed_thumbnail": True,
                            "add_metadata": True},
        })

    def test_deep_merge(self):
        partial = {"port": 1234, "output": {"dir": "/data"}}
        config.save_config(partial, self.path)

        loaded = config.load_config(self.path)
        # Saved values win...
        self.assertEqual(loaded["port"], 1234)
        self.assertEqual(loaded["output"]["dir"], "/data")
        # ...missing sections/keys are re-added from DEFAULTS...
        self.assertEqual(loaded["postprocess"], config.DEFAULTS["postprocess"])
        self.assertEqual(loaded["output"]["template"],
                         config.DEFAULTS["output"]["template"])
        self.assertEqual(loaded["subtitles"], config.DEFAULTS["subtitles"])
        # ...and DEFAULTS is never mutated or aliased by a load.
        loaded["output"]["dir"] = "mutated"
        self.assertEqual(config.DEFAULTS["output"]["dir"], "~/Downloads/Video")

    def test_ensure_token(self):
        cfg = {}
        token = config.ensure_token(cfg)
        self.assertTrue(TOKEN_RE.match(token))
        self.assertEqual(cfg["token"], token)
        self.assertEqual(config.ensure_token(cfg), token)  # idempotent

        cfg["token"] = "not-a-valid-token"
        regenerated = config.ensure_token(cfg)
        self.assertTrue(TOKEN_RE.match(regenerated))
        self.assertNotEqual(regenerated, "not-a-valid-token")

    def test_ensure_token_saves_when_path_given(self):
        cfg = {}
        token = config.ensure_token(cfg, self.path)
        on_disk = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["token"], token)


if __name__ == "__main__":
    unittest.main()
