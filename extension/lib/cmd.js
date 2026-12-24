/**
 * Pure yt-dlp command builder for the extension's "copy command" fallback.
 *
 * Mirrors helper/ytd_helper/ytdlp.py build_command() exactly — same flags,
 * same order, same format selectors — so a command copied from the popup
 * matches what the helper would run for the same options. Each value is
 * single-quoted for the shell with embedded apostrophes escaped as '\''.
 *
 * UMD: exposes `YtdCmd` as a browser global and `module.exports` in Node.
 */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.YtdCmd = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  // Mirrors ytdlp.format_selector(). An unknown quality throws, as in Python.
  function formatSelector(options) {
    var quality =
      options.quality === undefined ? "best" : String(options.quality);
    var codec =
      options.codec === undefined ? "compatible" : options.codec;
    var compatible = codec === "compatible";
    if (quality === "audio") {
      return "bestaudio/best";
    }
    if (quality === "best") {
      if (compatible) {
        return (
          "bestvideo[ext=mp4]+bestaudio[ext=m4a]" +
          "/bestvideo*+bestaudio/best"
        );
      }
      return "bestvideo*+bestaudio/best";
    }
    if (!/^\d+$/.test(quality)) {
      throw new Error("unknown quality: " + quality);
    }
    if (compatible) {
      return (
        "bestvideo[height<=" + quality + "][ext=mp4]+" +
        "bestaudio[ext=m4a]/bestvideo[height<=" + quality + "]" +
        "+bestaudio/best"
      );
    }
    return "bestvideo[height<=" + quality + "]+bestaudio/best";
  }

  // Single-quote a shell argument: "it's" -> "'it'\''s'".
  function shellQuote(value) {
    return "'" + String(value).replace(/'/g, "'\\''") + "'";
  }

  /**
   * Build a runnable shell command for `url` under `options`.
   *
   * Assembly order mirrors build_command() steps 1-13: yt-dlp + --newline,
   * playlist mode, -f selector, merge-output-format, subtitle flags,
   * cookies, -P output dir, --output template, restrict-filenames,
   * postprocess flags, -N parallel fragments (when > 1), then the url
   * last. --print is never emitted (the helper's job runner appends it
   * itself). No --ffmpeg-location is added:
   * Python only emits it when given an ffmpeg path (default None), and the
   * popup has no way to know the helper's ffmpeg path.
   */
  function buildYtdlpCommand(url, options) {
    var opts = options || {};
    var parts = ["yt-dlp", "--newline"];

    // 2. playlist mode
    var playlist = opts.playlist || {};
    if (playlist.mode === "none") {
      parts.push("--no-playlist");
    } else if (playlist.mode === "range") {
      parts.push("--playlist-items", shellQuote(playlist.range || ""));
    }

    // 3. format selector
    parts.push("-f", shellQuote(formatSelector(opts)));

    // 4. container (anything but "same" forces a merge output format)
    var container = opts.container;
    if (container && container !== "same") {
      parts.push("--merge-output-format", shellQuote(container));
    }

    // 5. subtitles
    var subtitles = opts.subtitles || {};
    var subMode = subtitles.mode;
    if (subMode && subMode !== "none") {
      parts.push("--write-subs");
      if (subtitles.auto) {
        parts.push("--write-auto-subs");
      }
      if (subMode === "sidecar") {
        parts.push(
          "--convert-subs",
          shellQuote(subtitles.sidecar_format || "srt")
        );
      } else if (subMode === "embed") {
        parts.push("--embed-subs");
      }
      var langs = subtitles.langs;
      if (Array.isArray(langs) && langs.length > 0) {
        parts.push("--sub-langs", shellQuote(langs.map(String).join(",")));
      }
    }

    // 6. cookies from browser
    var browser = (opts.cookies || {}).browser;
    if (browser && browser !== "none") {
      parts.push("--cookies-from-browser", shellQuote(browser));
    }

    // 7. output directory (always; Python expanduser's it, but the shell
    // cannot expand a tilde inside single quotes — yt-dlp expands "~" in
    // -P itself, so the value is passed through quoted as given)
    var output = opts.output || {};
    var outDir = output.dir;
    parts.push("-P", shellQuote(outDir ? String(outDir) : ""));

    // 8. output template (always); subfolder prefixes the template
    var template = output.template ? String(output.template) : "";
    var subfolder = output.subfolder;
    if (subfolder === "channel") {
      template = "%(channel)s/" + template;
    } else if (subfolder === "playlist") {
      template = "%(playlist_title)s/" + template;
    }
    parts.push("--output", shellQuote(template));

    // 9. restrict filenames
    if (output.restrict_filenames) {
      parts.push("--restrict-filenames");
    }

    // 10. postprocess flags
    var postprocess = opts.postprocess || {};
    if (postprocess.embed_thumbnail) {
      parts.push("--embed-thumbnail");
    }
    if (postprocess.add_metadata) {
      parts.push("--add-metadata");
    }

    // 12. parallel fragments (yt-dlp -N); >1 adds -N <n>, 1 disables it
    // (missing/null means the default 4, matching Python's
    // options.get("fragments", 4))
    var fragments =
      opts.fragments === undefined || opts.fragments === null
        ? 4
        : opts.fragments;
    var fragmentCount = parseInt(fragments, 10);
    if (fragmentCount > 1) {
      parts.push("-N", shellQuote(fragmentCount));
    }

    // 13. the url is always the final element
    parts.push(shellQuote(url));
    return parts.join(" ");
  }

  return {
    buildYtdlpCommand: buildYtdlpCommand
  };
});
