# Changelog

All notable changes to YouTube Downloader (YTD) are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
the project uses [Semantic Versioning](https://semver.org/).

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
    copy an equivalent yt-dlp command so you can still download from a
    terminal; a rejected token shows a clear "open options and re-paste it"
    message.
- **Installer and systemd service** — `bash install.sh` checks Python ≥ 3.9,
  installs the helper, uses or downloads yt-dlp and (optionally) static
  ffmpeg, writes the `ytd-helper` wrapper, offers an optional systemd user
  service, and smoke-tests the result. `bash install.sh --update-ytdlp`
  refreshes the managed yt-dlp after a YouTube change; `bash uninstall.sh`
  removes the service and wrapper and only deletes data after confirmation
  (download folders are never touched).
- **Documentation and end-to-end verification** — README (install, web UI,
  extension, pairing, option reference, supported video types, security,
  development), `docs/TROUBLESHOOTING.md`, a manual Firefox acceptance
  checklist (`docs/acceptance-checklist.md`), and a recorded end-to-end test
  report (`docs/e2e-report.md`) from a real run on Fedora 45 covering probe
  fixtures, a 720p-compatible download, audio-only, sidecar subtitles,
  cancelling mid-download, 401 without a token, orphan recovery after a helper
  restart, and queue ordering with concurrency 2.

### Security

- The helper listens on localhost (`127.0.0.1`) only.
- Every API route except `/api/health` requires the per-install random token
  (`X-YTD-Token`); responses never send CORS headers; no telemetry; the config
  file (settings + token) is written with mode `0600`; yt-dlp is invoked with
  argument lists, never a shell.

### Fixed

- Queue progress (%/speed/ETA) and the intermediate `postprocessing` status
  now update during real downloads: the helper reads yt-dlp's progress and
  post-process markers from stdout (where real yt-dlp writes them), drains
  stdout and stderr concurrently so long downloads cannot stall on a full
  pipe, and passes `--no-quiet` after `--print` so yt-dlp actually emits
  those lines. Verified on a real YouTube download (see `docs/e2e-report.md`).

### Known limitations

- Linux only for v1; Windows/macOS support is deferred.
- Chromium-family extension support is best-effort and untested in v1.
- Firefox temporary add-ons disappear on browser restart (reload via
  `about:debugging`).
- Updating yt-dlp is a CLI action (`install.sh --update-ytdlp`); there is no
  web-UI update button in v1.
- Live/premiere downloads depend on yt-dlp and are experimental.
- No git remote is configured yet; publishing to a remote is future work.
