"""Tests for ytd_helper.ytdlp: validate_options and format_selector.

One test per validation rule, asserting the exact error substrings
pinned in the plan; every format_selector output is checked with
exact equality.
"""

import copy
import unittest

from ytd_helper import config, ytdlp

# A complete, valid options dict mirroring config.DEFAULTS.
VALID_OPTIONS = {
    "quality": "best",
    "codec": "compatible",
    "container": "mp4",
    "fragments": 4,
    "subtitles": {"langs": [], "auto": False, "mode": "none",
                  "sidecar_format": "srt"},
    "playlist": {"mode": "all", "range": ""},
    "cookies": {"browser": "none"},
    "output": {"dir": "~/Downloads/Video", "subfolder": "none",
               "template": "%(title)s [%(id)s].%(ext)s",
               "restrict_filenames": False},
    "postprocess": {"embed_thumbnail": True, "add_metadata": True},
}


def make_options(**changes):
    """Deep copy of VALID_OPTIONS with top-level *changes* applied."""
    opts = copy.deepcopy(VALID_OPTIONS)
    opts.update(changes)
    return opts


def join_errors(errors):
    """Join *errors* with "; " for substring assertions."""
    return "; ".join(errors)


class ValidateOptionsTest(unittest.TestCase):
    """Behavior of validate_options: one test per validation rule."""

    def test_defaults_and_valid_options_have_no_errors(self):
        self.assertEqual(
            ytdlp.validate_options(copy.deepcopy(config.DEFAULTS)), [])
        self.assertEqual(ytdlp.validate_options(make_options()), [])

    def test_quality_must_be_known(self):
        errors = ytdlp.validate_options(make_options(quality="4k"))
        self.assertIn("quality must be one of", join_errors(errors))
        for quality in ("best", "2160", "1440", "1080", "720", "480",
                        "360", "audio"):
            with self.subTest(quality=quality):
                errors = ytdlp.validate_options(
                    make_options(quality=quality))
                self.assertNotIn("quality must be one of",
                                 join_errors(errors))

    def test_codec_must_be_known(self):
        errors = ytdlp.validate_options(make_options(codec="vp9"))
        self.assertIn("codec must be one of", join_errors(errors))
        for codec in ("compatible", "best"):
            with self.subTest(codec=codec):
                errors = ytdlp.validate_options(make_options(codec=codec))
                self.assertNotIn("codec must be one of", join_errors(errors))

    def test_container_must_be_known(self):
        errors = ytdlp.validate_options(make_options(container="avi"))
        self.assertIn("container must be one of", join_errors(errors))
        for container in ("mp4", "mkv", "webm", "same"):
            with self.subTest(container=container):
                errors = ytdlp.validate_options(
                    make_options(container=container))
                self.assertNotIn("container must be one of",
                                 join_errors(errors))

    def test_subtitle_mode_must_be_known(self):
        opts = make_options()
        opts["subtitles"]["mode"] = "burn"
        errors = ytdlp.validate_options(opts)
        self.assertIn("subtitles.mode must be one of", join_errors(errors))

    def test_subtitle_mode_needs_langs_or_auto(self):
        opts = make_options()
        opts["subtitles"].update(
            {"mode": "sidecar", "langs": [], "auto": False})
        errors = ytdlp.validate_options(opts)
        self.assertIn("pick at least one subtitle language or "
                      "enable auto-generated captions", join_errors(errors))
        # ...but any language, or auto captions, is enough.
        opts["subtitles"].update({"langs": ["en"], "auto": False})
        self.assertEqual(ytdlp.validate_options(opts), [])
        opts["subtitles"].update({"langs": [], "auto": True})
        self.assertEqual(ytdlp.validate_options(opts), [])

    def test_embed_subtitles_reject_webm(self):
        opts = make_options(container="webm")
        opts["subtitles"].update({"mode": "embed", "langs": ["en"]})
        errors = ytdlp.validate_options(opts)
        self.assertIn("webm cannot embed subtitles — choose mp4 or mkv",
                      join_errors(errors))
        # mp4 and mkv accept embedded subtitles.
        for container in ("mp4", "mkv"):
            with self.subTest(container=container):
                opts["container"] = container
                self.assertEqual(ytdlp.validate_options(opts), [])

    def test_playlist_mode_must_be_known(self):
        opts = make_options()
        opts["playlist"]["mode"] = "shuffle"
        errors = ytdlp.validate_options(opts)
        self.assertIn("playlist.mode must be one of", join_errors(errors))

    def test_playlist_range_format(self):
        opts = make_options()
        opts["playlist"]["mode"] = "range"
        for good in ("3-10", "5", "1-1"):
            with self.subTest(range=good):
                opts["playlist"]["range"] = good
                self.assertEqual(ytdlp.validate_options(opts), [])
        for bad in ("", "abc", "3-", "-10", "3-10-20", "10-3x"):
            with self.subTest(range=bad):
                opts["playlist"]["range"] = bad
                errors = ytdlp.validate_options(opts)
                self.assertIn("playlist range must look like 3-10 or 5",
                              join_errors(errors))

    def test_cookie_browser_must_be_known(self):
        opts = make_options()
        opts["cookies"]["browser"] = "lynx"
        errors = ytdlp.validate_options(opts)
        self.assertIn("cookies.browser must be one of", join_errors(errors))
        for browser in ("none", "firefox", "chrome", "chromium", "edge",
                        "brave", "opera", "vivaldi", "safari"):
            with self.subTest(browser=browser):
                opts["cookies"]["browser"] = browser
                self.assertNotIn("cookies.browser must be one of",
                                 join_errors(ytdlp.validate_options(opts)))

    def test_output_dir_must_not_be_empty(self):
        for bad in ("", "   ", "\t"):
            with self.subTest(dir=bad):
                errors = ytdlp.validate_options(
                    make_options(output={"dir": bad}))
                self.assertIn("output.dir must not be empty",
                              join_errors(errors))
        self.assertEqual(ytdlp.validate_options(make_options()), [])

    def test_output_dir_must_be_a_valid_path(self):
        opts = make_options()
        opts["output"]["dir"] = "/tmp/bad\x00dir"
        errors = ytdlp.validate_options(opts)
        self.assertIn("output.dir is not a valid path", join_errors(errors))

    def test_output_subfolder_must_be_known(self):
        opts = make_options()
        opts["output"]["subfolder"] = "bogus"
        errors = ytdlp.validate_options(opts)
        self.assertIn("output.subfolder must be one of none, channel, playlist",
                      join_errors(errors))
        for subfolder in ("none", "channel", "playlist"):
            with self.subTest(subfolder=subfolder):
                opts["output"]["subfolder"] = subfolder
                self.assertEqual(ytdlp.validate_options(opts), [])
        # Options that omit subfolder/template entirely stay valid (the
        # job tests and older callers only send {"dir": ...}).
        self.assertEqual(
            ytdlp.validate_options(make_options(output={"dir": "/tmp/out"})),
            [])

    def test_output_template_rejects_traversal_and_absolute(self):
        for bad in ("../x/%(title)s.%(ext)s", "a/../../b/%(title)s.%(ext)s",
                    "..", "/etc/x", "/tmp/%(title)s.%(ext)s"):
            with self.subTest(template=bad):
                opts = make_options()
                opts["output"]["template"] = bad
                self.assertTrue(ytdlp.validate_options(opts),
                                f"template accepted: {bad}")
        opts = make_options()
        opts["output"]["template"] = "../%(title)s.%(ext)s"
        self.assertIn("output.template must not contain '..' path segments",
                      join_errors(ytdlp.validate_options(opts)))
        opts["output"]["template"] = "/etc/%(title)s.%(ext)s"
        self.assertIn("output.template must not be an absolute path",
                      join_errors(ytdlp.validate_options(opts)))

    def test_output_template_benign_still_valid(self):
        for good in ("%(title)s [%(id)s].%(ext)s",
                     "%(uploader)s-%(title)s.%(ext)s",
                     "sub/%(title)s.%(ext)s",
                     "title..dots.%(ext)s"):
            with self.subTest(template=good):
                opts = make_options()
                opts["output"]["template"] = good
                self.assertEqual(ytdlp.validate_options(opts), [])

    def test_postprocess_flags_must_be_bools(self):
        opts = make_options()
        opts["postprocess"]["embed_thumbnail"] = "yes"
        errors = ytdlp.validate_options(opts)
        self.assertIn("postprocess.embed_thumbnail must be true or false",
                      join_errors(errors))
        opts = make_options()
        opts["postprocess"]["add_metadata"] = 1  # int, not bool
        errors = ytdlp.validate_options(opts)
        self.assertIn("postprocess.add_metadata must be true or false",
                      join_errors(errors))

    def test_multiple_errors_are_all_reported(self):
        errors = ytdlp.validate_options(
            make_options(quality="4k", codec="vp9"))
        self.assertEqual(len(errors), 2)
        joined = join_errors(errors)
        self.assertIn("quality must be one of", joined)
        self.assertIn("codec must be one of", joined)

    def test_fragments_optional_but_bounded_int(self):
        # Missing fragments is fine: build_command defaults to 4.
        opts = make_options()
        del opts["fragments"]
        self.assertEqual(ytdlp.validate_options(opts), [])
        for good in (1, 4, 16):
            with self.subTest(fragments=good):
                self.assertEqual(
                    ytdlp.validate_options(make_options(fragments=good)), [])
        for bad in (0, 17, -1, "4", "8", 4.0, None, True, False):
            with self.subTest(fragments=bad):
                errors = ytdlp.validate_options(make_options(fragments=bad))
                self.assertIn(
                    "fragments must be an integer between 1 and 16",
                    join_errors(errors))


class FormatSelectorTest(unittest.TestCase):
    """Exact-equality checks for every format_selector output."""

    def test_audio(self):
        for codec in ("compatible", "best"):
            with self.subTest(codec=codec):
                self.assertEqual(
                    ytdlp.format_selector(
                        make_options(quality="audio", codec=codec)),
                    "bestaudio/best")

    def test_best_with_compatible_codec(self):
        self.assertEqual(
            ytdlp.format_selector(
                make_options(quality="best", codec="compatible")),
            "bestvideo[ext=mp4]+bestaudio[ext=m4a]"
            "/bestvideo*+bestaudio/best")

    def test_best_with_best_codec(self):
        self.assertEqual(
            ytdlp.format_selector(make_options(quality="best", codec="best")),
            "bestvideo*+bestaudio/best")

    def test_numeric_height_with_compatible_codec(self):
        self.assertEqual(
            ytdlp.format_selector(
                make_options(quality="1080", codec="compatible")),
            "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]"
            "/bestvideo[height<=1080]+bestaudio/best")

    def test_numeric_height_with_best_codec(self):
        self.assertEqual(
            ytdlp.format_selector(make_options(quality="720", codec="best")),
            "bestvideo[height<=720]+bestaudio/best")

    def test_numeric_height_variants(self):
        self.assertEqual(
            ytdlp.format_selector(
                make_options(quality="2160", codec="compatible")),
            "bestvideo[height<=2160][ext=mp4]+bestaudio[ext=m4a]"
            "/bestvideo[height<=2160]+bestaudio/best")
        self.assertEqual(
            ytdlp.format_selector(make_options(quality="360", codec="best")),
            "bestvideo[height<=360]+bestaudio/best")

    def test_unknown_quality_raises(self):
        with self.assertRaises(ValueError):
            ytdlp.format_selector(make_options(quality="4k"))


if __name__ == "__main__":
    unittest.main()
