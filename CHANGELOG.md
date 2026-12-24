# Changelog

All notable changes to YouTube Downloader (YTD) are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- **Default download folder is now `~/Downloads/Video`** (previously
  `~/Downloads`). The helper creates the configured output directory
  automatically when it is missing — at startup (a warning on stderr, never a
  crash, if creation fails) and before each job starts; a job whose output
  directory still cannot be created fails with a clear
  "cannot create output directory" error instead of a late yt-dlp failure.
  The web UI placeholders, extension defaults and docs use the new default.

### Fixed

- **The extension popup now follows the helper's Settings.** At startup the
  popup calls the authenticated `GET /api/settings` (which also proves the
  token) and merges the helper's Settings over the extension's stored
  defaults, so a Download directory, quality, fragments, cookie browser or
  subtitle default changed in the web UI **Settings** applies to
  popup-started downloads too. A rejected token shows the token-rejected
  panel; an unreachable helper shows the helper-down panel and keeps using
  the extension's stored defaults (including for the copied yt-dlp command).
  The settings call keeps a 3-second request timeout, so a hung helper is
  still reported as unreachable instead of leaving the popup on "Checking
  helper…".

## [0.1.1] - 2026-12-24

### Added

- **Parallel fragment downloads (`-N`, `fragments` option, default 4)** —
  downloads now pass `-N <n>` to yt-dlp so video fragments are fetched in
  parallel. The new top-level `fragments` option (integer 1–16, default 4;
  `1` disables parallelism and emits no `-N` flag) is available in the web UI
  **Settings → Parallel fragments** field and as **Parallel fragments** on the
  extension's options page; the web UI Add tab and the extension popup send
  the current default with each new job, so it applies without a restart.
  `PUT /api/settings` validates it like `concurrency` (400 on bad values), and
  the extension's copied yt-dlp command mirrors the helper's argv (shared
  golden fixture). The `yt-dlp -J` probe is unchanged.

## [0.1.0] - 2026-12-24

First release. A local YouTube download manager for Linux: a localhost helper
daemon with a web UI plus a Firefox-validated browser extension. Download
videos (including ones embedded on other sites) at your chosen quality, with
subtitles, from the browser or the web page.

### Added

- **Helper daemon and web UI** — download any public YouTube watch, Shorts or
  playlist URL through a local helper that keeps the proven yt-dlp engine
  underneath.
  - Probe a URL first to see its title, available resolution ladder
    (2160p/1440p/1080p/720p/480p/360p), audio-only formats and subtitle
    languages (manual and auto-generated).
  - Choose quality (Best, a specific ladder height, or audio only), codec
    preference (compatible MP4/M4A vs best), container (mp4/mkv/webm/same),
    playlist mode (all / range like `3-10` / this video only), and cookies
    from your logged-in browser for age-restricted or members-only videos.
  - Probe with cookies: `GET /api/probe` accepts an optional `cookies` browser
    selector; the web UI Add tab probes with the saved Settings cookie
    browser, the extension popup uses its stored default cookie browser (when
    set), and a queued job's probe runs with the job's `cookies.browser`
    (`--cookies-from-browser`), matching the download. Probe results are
    cached in memory for about 10 minutes per URL and effective cookie
    browser, shared between the probe API and the job runner.
  - Download subtitles as sidecar files (srt/vtt/ass) or embedded in the
    video; embed thumbnail and metadata; configure the output folder,
    subfolder (channel/playlist), filename template and ASCII-only filenames.
  - Queue with configurable concurrency (default 2) and cancel; persistent
    SQLite history; jobs interrupted by a helper restart are marked as errors
    ("helper restarted mid-job") instead of appearing to download forever.
  - Web UI served entirely locally at `http://127.0.0.1:8756/` with Add,
    Queue, History and Settings tabs; the Settings tab shows the API token to
    copy for the extension. Works offline — no CDN or build step.
- **Browser extension (MV3; Firefox 109+ validated, Chromium untested for
  v1)** — use the helper directly from Firefox.
  - Toolbar popup on a YouTube watch or Shorts page probes the video and
    queues a download with the same options as the web UI; on any other page
    it lists the YouTube videos embedded on that page (iframe scanner,
    including lazily loaded embeds) and lets you pick one.
  - Toolbar badge shows how many YouTube embeds were found on the current tab.
  - "Download with YTD" context menu on links, frames and videos opens the
    web UI prefilled with that URL.
  - Options page for pairing the helper URL and token ("Test connection") and
    saving default download options.
  - When the helper is not running, the popup shows how to start it and can
    copy an equivalent yt-dlp command (built from your saved default
    options) so you can still download from a terminal; a rejected token
    shows a clear "open options and re-paste it" message.
- **Installer and systemd service** — `bash install.sh` checks Python ≥ 3.9,
  installs the helper, uses or downloads yt-dlp and (optionally) static
  ffmpeg, writes the `ytd-helper` wrapper, offers an optional systemd user
  service, and smoke-tests the result. `bash install.sh --update-ytdlp`
  refreshes the managed yt-dlp after a YouTube change; `bash uninstall.sh`
  removes the service and wrapper and only deletes data after confirmation
  (download folders are never touched). The managed yt-dlp/ffmpeg downloads
  use the vendors' current-release URLs, not version-pinned builds.
- **Documentation and end-to-end verification** — README (install, web UI,
  extension, pairing, option reference, supported video types, security,
  development), `docs/TROUBLESHOOTING.md`, a manual Firefox acceptance
  checklist (`docs/acceptance-checklist.md`), and a recorded end-to-end test
  report (`docs/e2e-report.md`) from a real run on Fedora 45 covering probe
  fixtures, a 720p-compatible download, audio-only, sidecar subtitles,
  cancelling mid-download, 401 without a token, orphan recovery after a helper
  restart, and queue ordering with concurrency 2.

### Security

- The helper listens on localhost (`127.0.0.1`) only, and every request must
  carry a loopback `Host` header (`127.0.0.1`, `localhost` or `[::1]`,
  optionally with a port) — anything else is refused with `403 bad_host`,
  blocking DNS-rebinding pages from reading the token injected into the web
  UI.
- Every API route except `/api/health` requires the per-install random token
  (`X-YTD-Token`); responses never send CORS headers; no telemetry; the config
  file (settings + token) is written with mode `0600`; yt-dlp is invoked with
  argument lists, never a shell.
- Output stays inside the configured output directory: absolute or
  `..`-containing `output.template` values are rejected, `output.subfolder`
  is enum-checked (`none`/`channel`/`playlist`), and `build_command` verifies
  (after `realpath`) that the template path resolves inside the output root.
  `GET /api/probe` validates its `cookies` selector against the browser enum.
- `PUT /api/settings` type-, range- and enum-checks its payload (`port`
  1–65535, `concurrency` 1–16, booleans, enum values, subtitle language
  lists, safe templates) and rejects invalid bodies with `400` without
  persisting them.
- `install.sh` refuses to replace `<data-dir>/app` unless the data dir is
  safe (not `/`, `$HOME` or an ancestor; canonicalized) and an existing
  `app/` carries the yt-dlp helper marker (`ytd_helper/__init__.py`),
  matching `uninstall.sh`'s guards.
- `POST /api/reveal` only opens paths recorded in the history database and
  reports `500 reveal_failed` when `xdg-open` is missing, times out (10 s) or
  exits non-zero, instead of always claiming success.

### Fixed

- Queue progress (%/speed/ETA) and the intermediate `postprocessing` status
  now update during real downloads: the helper reads yt-dlp's progress and
  post-process markers from stdout (where real yt-dlp writes them), drains
  stdout and stderr concurrently so long downloads cannot stall on a full
  pipe, and passes `--no-quiet` after `--print` so yt-dlp actually emits
  those lines. Verified on a real YouTube download (see `docs/e2e-report.md`).
- Probing now honors cookies: a queued job probes with the job's
  `cookies.browser` (`--cookies-from-browser`), the web UI Add tab and
  extension popup pass the saved/stored cookie browser to `/api/probe`, and
  the probe endpoint accepts `cookies=`, so age-restricted/members-only
  videos and the documented bot-check workaround work during probing too.
- The extension popup coerces the subtitle mode to `none` when no subtitle
  language is selected and auto-generated captions are off, matching the web
  UI and avoiding a validation error from a saved default mode with no
  languages.
- Web UI Add accepts `www.youtube-nocookie.com` and `music.youtube.com`
  URLs, matching the extension's URL helpers.

### Known limitations

- Linux only for v1; Windows/macOS support is deferred.
- Chromium-family extension support is best-effort and untested in v1.
- Firefox temporary add-ons disappear on browser restart (reload via
  `about:debugging`).
- Updating yt-dlp is a CLI action (`install.sh --update-ytdlp`); there is no
  web-UI update button in v1.
- Live/premiere downloads depend on yt-dlp and are experimental.
- No git remote is configured yet; publishing to a remote is future work.
