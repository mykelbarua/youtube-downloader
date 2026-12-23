# YouTube Downloader — Design (local helper + browser extension)

Date: 2026-12-24 · Status: draft, pending approval · Target: Linux (any mainstream distro); Windows deferred

## Intent & why

Mykel wants to download YouTube videos — including course videos embedded on
third-party sites (e.g. banglabeed.com) — with full control over quality,
subtitles, and format. Today that means hand-running yt-dlp in a terminal.
The tool should make "get this video, at this quality, with these subtitles"
a click-or-paste job from any browser, while keeping the proven yt-dlp engine
underneath.

Trigger: a 58-min course video was pulled manually via terminal on
2026-12-23 (`Borno 1 [TwssnWvBqws].mp4`, 1080p). The awkward case is the
embed page, where no raw YouTube URL is visible — the extension must solve
that.

## Goals

- G1. Download any YouTube URL: public, unlisted, playlist/channel, Shorts,
  watch links pasted from anywhere.
- G2. Capture videos embedded on any website (iframe detection) without the
  user copying URLs by hand.
- G3. Quality selection (audio-only … best, incl. 1080p/720p/480p/360p),
  container (mp4/mkv/webm), codec preference (compatibility vs best).
- G4. Subtitles: choose languages (manual and/or auto-generated), sidecar
  .srt or embedded in the container.
- G5. Extras: metadata + thumbnail embedding, configurable output folder,
  filename template, cookie pass-through for age-restricted/membership
  videos, playlist range selection, download queue with progress/cancel,
  history.
- G6. Runs on any mainstream Linux distro with only python3 + ffmpeg
  (+ yt-dlp managed by the installer).
- G7. One shared option model: the extension and the web UI produce
  identical downloads for identical settings.

## Non-goals (v1)

- Windows/macOS support and packaging (AppImage/Flatpak/Snap) — later.
- Publishing to Chrome Web Store / Firefox AMO — sideload for now.
- Native-messaging host — the localhost HTTP API replaces it.
- In-page download button injected into YouTube's player UI (DOM churn;
  toolbar popup + context menu + embed scanner cover the flows).
- Audio conversion to mp3 beyond audio-only download (stretch).
- Video editing, clipping, transcoding beyond remux.
- Multi-machine or remote download server.

## Anti-goals

- Cloud-service dependency for core function (privacy + cost).
- Any account requirement beyond optional cookie pass-through.
- Mass scraping or rate-limit evasion beyond yt-dlp's defaults.
- Silent divergence between extension and web-UI behavior.

## Use & responsibility

For content the user is entitled to download: courses they are enrolled in,
their own uploads, CC-licensed material, personal archiving. Downloading may
violate YouTube's ToS; that judgment is the user's per video. The tool adds
no scraping beyond yt-dlp defaults.

## Constraints

- Engine: yt-dlp (present on this machine: `~/.local/bin/yt-dlp`,
  2026.12.06) + ffmpeg 9.x. Do not re-implement YouTube extraction.
- "Any Linux distro": no distro-specific package managers; daemon uses only
  the python3 (>=3.9) standard library; ffmpeg is the only hard system
  dependency, with an optional static-build fallback the installer can fetch.
- Browsers: one MV3 codebase — current Firefox (109+) and Chromium both
  support MV3. **Decision (Mykel, 2026-12-24): v1 is validated on Firefox
  only** (the browser installed on this machine); Chromium-family support is
  best-effort and documented as untested in v1. Dual-browser validation is
  deferred along with Windows.
- Reference test env: this Fedora 45 machine; Firefox at `/usr/sbin/firefox`;
  no Chromium binary currently installed.
- Localhost-only: the daemon binds 127.0.0.1 and never exposes to the LAN.

## Approaches considered

A. **Native desktop GUI (GTK/Qt/Electron/Tauri) wrapping yt-dlp.** Native
   window, single app. Trade-off: per-distro GUI runtime dependencies
   (PyGObject bindings, webkit2gtk for Tauri) or huge bundles (Electron);
   extension integration needs a native-messaging manifest installed per
   browser — extra install friction; slower to iterate. Rejected for v1.

B. **Local daemon + web UI + browser extension (CHOSEN).** A small Python
   stdlib HTTP server probes, downloads, queues, keeps history, and serves a
   dependency-free web UI (paste URL, full options, queue). An MV3 extension
   adds a toolbar popup on YouTube pages, an embed scanner on any site, and a
   context menu — all talking to the same API. Trade-off: the "app" is a
   browser tab, not a native window. Why chosen: zero GUI-toolkit deps →
   truly any-distro; one option model shared by both surfaces;
   extension↔app integration is plain HTTP; everything is testable here with
   curl + real Firefox.

C. **Pure browser extension + hosted backend.** No local install. Trade-off:
   a server must run somewhere (cost, uptime), user URLs/files transit a
   third party (privacy), and a proxy download service carries real ToS/abuse
   exposure. Rejected.

D. **Pure extension, no helper** — technically infeasible: browsers cannot
   fetch and merge YouTube's DASH streams (signatures, CORS). Communicated to
   the user, who accepted.

The user chose B ("go for both", Linux first, Windows later).

## Architecture

### Components

1. **ytd-helper** — Python 3 daemon (`helper/`; entry point wrapper script
   `ytd-helper`).
   - stdlib only: `http.server.ThreadingHTTPServer`, `sqlite3`, `json`,
     `subprocess`, `urllib`, `argparse`, `threading`.
   - Data dir `~/.local/share/ytd-helper/` (history.sqlite, bundled binaries
     if any); config `~/.config/ytd-helper/config.json` (settings, auth
     token, port) with mode 0600.
   - Binds `127.0.0.1:<port>` (default 8756, configurable).
   - Job runner: one yt-dlp subprocess per job, default 2 concurrent, rest
     queued; parses `--newline` progress output (percent, speed, ETA);
     cancel = terminate the process group; states:
     queued / probing / downloading / postprocessing / done / error /
     cancelled.
   - History in sqlite: url, title, options JSON, file path, size, duration,
     status, timestamps.

2. **Web UI** — one page served by the daemon at `/` (vanilla JS, no build
   step, no external CDN — must work offline).
   - Sections: **Add** (paste URL → probe → options form → queue),
     **Queue** (progress bars, cancel), **History** (re-download, open file,
     reveal in folder), **Settings** (download dir, defaults, concurrency,
     cookie browser, token display + copy-for-extension, port).
   - Daemon injects the auth token server-side into the served HTML; the page
     uses it for API calls.

3. **ytd-ext** — MV3 WebExtension (`extension/`).
   - `background.js` (service worker): context menu ("Download with YTD" on
     links and iframes), badge with embed count on non-YouTube pages,
     helper-API client, remembers last-used options. MV3 workers sleep —
     keep state in `storage`, wake on events.
   - Popup (action):
     - On a YouTube watch/shorts page: fetch title + probe (qualities,
       subtitle langs) from the helper → options form → Download.
     - On any other page: list detected YouTube embeds (video id + title via
       YouTube oEmbed) → pick one → same options form.
     - Helper unreachable: show start/setup instructions + a **Copy yt-dlp
       command** button — the extension builds the equivalent CLI command
       from the selected options (graceful degradation).
   - Content script (http/https pages, `all_frames: true`): detect `<iframe>`
     whose src matches `youtube.com/embed/…` or `youtube-nocookie.com/embed/…`,
     report to the service worker; a MutationObserver re-scans on DOM changes
     so lazily-loaded embeds are still caught. v1 scope = iframes only; note
     extensibility for player-page JSON later. Evidence this covers the
     motivating case: banglabeed.com's course player was observed using the
     standard `youtube.com/embed/<id>?…&widgetid=1&forigin=<course-page>`
     iframe src (from Mykel's embed URL, 2026-12-23).
   - Settings page: helper URL + token (paste once, "Test connection").
   - No in-page injection into YouTube's player (anti-goal).

4. **install.sh / uninstall.sh** — dependency bootstrap + service
   registration (see Install strategy).

5. **docs/** — README (install, usage, sideload steps for Firefox +
   Chromium), TROUBLESHOOTING (cookie-DB caveats, missing ffmpeg, PEP 668,
   helper-not-running).

### API (JSON, under `/api`; mutating calls require header `X-YTD-Token`)

- `GET /api/health` → `{ok, version}` (no auth; harmless)
- `GET /api/probe?url=…` → `{title, duration, channel, thumbnail,
  is_playlist, entry_count, qualities:[{height,label,ext,vcodec,tbr}],
  audio_only:[…], subtitles:{manual:[{lang,name}], auto:[{lang,name}]}}`
  - Implemented as `yt-dlp -J` (no stream download); cached ~10 min per URL.
- `POST /api/jobs` `{url, options}` → `{job_id}`
- `GET /api/jobs` → active + queued jobs with live progress
- `POST /api/jobs/{id}/cancel`
- `GET /api/history?limit=&offset=`
- `GET /api/settings`, `PUT /api/settings`
- `POST /api/reveal` `{job_id}` → xdg-open the downloaded file; only paths
  recorded in the history DB are allowed.

### Option model (shared by extension and web UI → same JSON schema)

```json
{
  "url": "…",
  "quality": "best|2160|1440|1080|720|480|360|audio",
  "codec": "compatible|best",
  "container": "mp4|mkv|webm|same",
  "subtitles": {"langs": ["bn","en"], "auto": false,
                "mode": "sidecar|embed|none", "sidecar_format": "srt"},
  "playlist": {"mode": "all|range|none", "range": "3-10"},
  "cookies": {"browser": "none|firefox|chrome|edge|brave"},
  "output": {"dir": "~/Downloads", "subfolder": "none|channel|playlist",
             "template": "%(title)s [%(id)s].%(ext)s",
             "restrict_filenames": false},
  "postprocess": {"embed_thumbnail": true, "add_metadata": true}
}
```

- Quality/codec/container map to yt-dlp format selectors
  (e.g. compatible-1080p ≈ `bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]`)
  plus `--merge-output-format`. Exact selector strings: builder's call.
- Subtitle langs come from the probe; `auto` → `--write-auto-subs`;
  sidecar → `--convert-subs srt`; embed → `--embed-subs`.
- `cookies.browser` → `--cookies-from-browser <name>`; caveats (Firefox
  keyring, Chrome cookie-DB locks) to be verified on this machine and
  documented, not guessed.
- Invalid combos (e.g. embedded subs into webm) are rejected by the helper
  with a clear error before queueing.

### Security

- Bind 127.0.0.1 only.
- Random per-install token in config.json (0600), required on every
  mutating endpoint; no permissive CORS (never
  `Access-Control-Allow-Origin: *`). Browsers cannot set the custom token
  header cross-origin without a preflight the helper never approves →
  malicious web pages cannot drive the daemon (CSRF) or read history.
- Web UI is same-origin and receives the token injected into its HTML.
- yt-dlp invoked via argument lists, never `shell=True`.
- Output dirs: expanduser, then realpath. The configured `output.dir` IS the
  allowed root — users may legitimately store downloads on external mounts
  (e.g. /run/media/…), so a fixed $HOME restriction is wrong. Every per-job
  subfolder/filename template must resolve inside that root; `..` escapes are
  rejected. Reveal/open is restricted to paths recorded in the history DB.
- No telemetry. Only outbound calls: YouTube (via yt-dlp) and, if the user
  confirms in install.sh, the pinned static-ffmpeg download.

### Dependency & install strategy (any-distro)

`install.sh` (idempotent, re-runnable):

1. Check python3 ≥ 3.9; on failure print distro-specific hints.
2. yt-dlp resolution order: already on PATH → download the standalone
   self-contained binary into `~/.local/share/ytd-helper/bin/` (no PEP 668
   fights, works on any distro) → fallback `pip install --user`. Settings
   gets an "Update yt-dlp" action re-running this resolution (YouTube breaks
   yt-dlp regularly; updates matter).
3. ffmpeg: on PATH → use it; else offer to download a static build
   (pinned URL, amd64/arm64 detection) into the same bin dir — explicit user
   confirmation required.
4. Optional systemd **user** service (`systemctl --user enable --now
   ytd-helper.service`) — ask, don't assume; optional `.desktop` autostart
   entry.
5. Print sideload instructions: Firefox → `about:debugging` → Load Temporary
   Add-on → `extension/manifest.json`; Chromium → `chrome://extensions` →
   Developer mode → Load unpacked → `extension/`.
6. Smoke test: `/api/health` + a probe of a known URL.

`ytd-helper` flags: `--port`, `--config`, `--data-dir`, `--open`,
`--foreground`, `--version`. `uninstall.sh`: stop/remove service; remove
config/data after confirmation; never touch the downloads folder.

### "All kinds of videos" mapping

| Case | How it works |
|---|---|
| Public watch URL | paste in web UI, or extension popup on the watch page |
| Unlisted | same — a valid URL is enough |
| Embedded on any site | extension iframe scanner → popup list → download |
| Shorts | URL paste; probe handles shorts URLs |
| Playlist / channel | probe detects; playlist mode all/range |
| Age-restricted / members-only | cookie pass-through toggle (logged-in browser profile) |
| Private | only with the owner's cookies — documented limitation, not a bug |
| Live / premiere | allowed; DVR-style download while live (yt-dlp), marked experimental in v1 docs |
| Audio only | `quality: audio` option |

### Testing & acceptance (this machine)

- Test fixtures: the builder selects public URLs and probe-verifies each
  (subs actually present, playlist parses, etc.) before use — never
  fabricated; Mykel's own course videos (e.g. `TwssnWvBqws`, downloaded
  2026-12-23) may be reused as real-world fixtures.
- Helper, curl-driven end-to-end: probe (public, playlist, short); download
  720p compatible + audio-only + sidecar subs on a video known to carry CC;
  cancel mid-download; history & settings round-trip; 401 without token;
  queue ordering with concurrency 2. Unlisted test video: use a known
  stable unlisted id if one can be verified, else note it — do not fabricate
  results.
- Extension in local Firefox: (a) watch-page popup probes + downloads,
  (b) embed scanner on a local test HTML page containing a YouTube iframe
  (test fixture ships with the repo), (c) context menu, (d) helper-stopped
  fallback shows setup instructions + copy-command.
- Final acceptance: Mykel exercises the real flow in his own browser and
  confirms; handoff includes exact steps.

### Milestones (detailed plan comes after approval)

1. **M1** helper core: config/token/server, probe, job runner + queue,
   settings/history API, CLI wrapper.
2. **M2** web UI: Add / Queue / History / Settings.
3. **M3** extension: popup (watch + embeds), context menu, options form,
   fallback command, settings page.
4. **M4** install.sh/uninstall.sh + systemd user service + docs + full
   end-to-end test pass on Fedora.

Stretch (not in v1): mp3 conversion, in-page button, Flatpak, Windows,
store publishing, scheduled downloads, theming.

### Risks

- YouTube anti-bot changes break yt-dlp → pinned version, update action,
  standalone-binary fallback. Engine-level risk, not architectural.
- Firefox cookie-DB access quirks → verify on this machine, document actual
  behavior.
- Extension popup needs the helper running → copy-command fallback covers it.
- MV3 service-worker lifetime → state in storage, event-driven wake.

## Design review log

- 2026-12-24: builder-check subagent read this doc read-only and verified
  environment assumptions (yt-dlp 2026.12.06 ✓, ffmpeg 9.0.3 ✓, Firefox 162 ✓,
  python 3.14.9 ✓; no Chromium binary; node/npm present but web-ext/
  geckodriver absent). Its four questions: three resolved by the author
  (marked inline above) — embed-scanner evidence + all_frames/MutationObserver,
  test-fixture policy, output-root definition; one answered by Mykel:
  **Firefox-only validation** for v1, Chromium best-effort/untested.

## Left to the builder

- Exact yt-dlp format-selector strings per quality/codec/container combo.
- Progress-line parsing details, sqlite schema, popup UX copy, styling.
- install.sh fallback ordering details and the pinned static-ffmpeg URL.
- Error-message wording and validation edge cases.