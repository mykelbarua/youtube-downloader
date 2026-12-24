# YouTube Downloader (YTD)

A local download manager for YouTube — including videos embedded on other
websites — with full control over quality, subtitles and format.

It is three pieces that work together:

- **`ytd-helper`** — a small Python (stdlib-only) daemon that probes URLs with
  yt-dlp, queues and runs downloads, keeps history, and serves a local web UI
  and JSON API on `127.0.0.1:8756`.
- **Web UI** — a single page served by the helper (Add / Queue / History /
  Settings). No build step, no CDN, works offline.
- **Browser extension** — MV3 add-on for current Firefox (v1 validated) that
  adds a toolbar popup on YouTube pages, an embed scanner on any other site,
  a "Download with YTD" context menu, and an options page for pairing.

Why: downloading a course video or a clip used to mean hand-running `yt-dlp`
in a terminal — and for course pages the raw YouTube URL isn't even visible
because the video is an `<iframe>` embed. YTD makes "get this video, at this
quality, with these subtitles" a click-or-paste job while keeping the proven
yt-dlp engine underneath. Everything is local: the daemon binds localhost
only, there is no cloud service and no telemetry.

Version 0.1.0 · Linux · Firefox-validated (Chromium best-effort, untested).

---

## Prerequisites

| Requirement | Notes |
|---|---|
| Linux (any mainstream distro) | Windows/macOS are deferred. |
| `python3` ≥ 3.9 | Standard library only — no pip packages needed. |
| `ffmpeg` | **Optional but strongly recommended.** Needed to merge separate video+audio streams, convert/embed subtitles, embed thumbnails and add metadata. Without it, high-resolution downloads that need merging and subtitle embedding/metadata post-processing will not work. |
| `yt-dlp` | Resolved by `install.sh`: an existing `yt-dlp` on `PATH` is used, otherwise the installer downloads the standalone binary into the helper's data directory. |
| `bash` + `curl` (or `wget`) | Used by `install.sh` only. |
| Firefox 109+ | For the extension (validated target for v1). |
| Node.js | Only for running the extension tests during development. |

---

## Quick start

```bash
bash install.sh
```

`install.sh` is idempotent and re-runnable. It:

1. Checks `python3` ≥ 3.9 (prints distro-specific hints if too old).
2. Copies the helper into `<data-dir>/app` (default
   `~/.local/share/ytd-helper/app`).
3. Resolves `yt-dlp`: uses `yt-dlp` on `PATH` if present; otherwise asks and
   downloads the standalone binary into `<data-dir>/bin/yt-dlp`.
4. Resolves `ffmpeg`: uses `ffmpeg` on `PATH` if present; otherwise asks and
   downloads a pinned static `ffmpeg` + `ffprobe` build (`amd64`/`arm64`)
   into `<data-dir>/bin/`. Declining is allowed — merging and subtitle
   embedding will then be unavailable.
5. Writes the wrapper `<bin-dir>/ytd-helper` (default `~/.local/bin/ytd-helper`).
6. Records an install manifest at `~/.config/ytd-helper/install.conf`
   (data/bin dirs, used by `uninstall.sh`).
7. Offers to install and start a **systemd user service**
   (`~/.config/systemd/user/ytd-helper.service`, `systemctl --user enable --now
   ytd-helper.service`). It asks — it does not assume.
8. Smoke-tests the installed helper: starts it on port `18756`, checks
   `/api/health`, stops it again.

### Installer flags

| Flag | Effect |
|---|---|
| `--yes` | Non-interactive: assume yes for binary downloads and the systemd service. |
| `--no-service` | Skip the systemd user service setup. |
| `--data-dir PATH` | Data directory for the installed helper (default `~/.local/share/ytd-helper`). |
| `--bin-dir PATH` | Where the `ytd-helper` wrapper is written (default `~/.local/bin`). |
| `--update-ytdlp` | Re-download the standalone `yt-dlp` into `<data-dir>/bin/yt-dlp` and exit. Nothing else runs; a system/PATH yt-dlp install is never touched. |
| `-h`, `--help` | Show usage. |

### Updating yt-dlp after a YouTube change

YouTube changes break yt-dlp regularly. In v1 the update path is a CLI action
(there is no web-UI button):

```bash
bash install.sh --update-ytdlp
```

This refreshes `<data-dir>/bin/yt-dlp`. Note the helper's resolution order is
**`PATH` first, then `<data-dir>/bin`** — if you have a distro/pip `yt-dlp` on
`PATH`, the helper uses that one; update it with your package manager (or
`yt-dlp -U`) as well. `--update-ytdlp` prints a note when a system yt-dlp
shadows the managed binary.

### Uninstalling

```bash
bash uninstall.sh            # asks before deleting the data directory
bash uninstall.sh --yes      # also removes the data directory
```

`uninstall.sh` stops and removes the systemd user service, removes the
`ytd-helper` wrapper, and (after confirmation) removes the data directory
(installed app, history, managed binaries). Your **download folders are never
touched**, and `~/.config/ytd-helper/config.json` (settings + auth token) is
kept.

---

## Usage — web UI

Start the helper:

```bash
ytd-helper                 # installed on PATH by install.sh
# or, without installing:
helper/ytd-helper --port 8756
```

Open <http://127.0.0.1:8756/> (or start with `--open` to launch your browser
once the server is up). The helper binds `127.0.0.1` only.

`ytd-helper` flags: `--port INT`, `--config PATH`, `--data-dir PATH`,
`--open`, `--foreground`, `--version`.

### Tabs

- **Add** — paste a video/playlist/Shorts URL → **Probe** → the title appears
  and an options form opens: Quality, Subtitle mode (embed / sidecar),
  manual and auto-generated subtitle language checkboxes, and **Advanced**
  (container, codec, playlist mode/range, cookies from browser, output
  directory, subfolder, embed thumbnail, add metadata) → **Add to queue**.
- **Queue** — jobs that are queued, probing, downloading or post-processing,
  with their status and a **Cancel** button (cancels a queued job or kills the
  running yt-dlp process group).
- **History** — every job ever recorded (persisted in SQLite), with date,
  title, status and size. Finished jobs can be opened with your default
  application (only paths recorded in the history DB are opened).
- **Settings** — port (takes effect after a helper restart), concurrency
  (default 2 parallel downloads; the rest queue), default quality/codec/
  container, cookie browser, output directory/subfolder/filename template/
  restrict-filenames, subtitle defaults, playlist defaults, post-processing
  defaults, and the **API token** (display + **Copy**) used to pair the
  extension.

### Quality select

The quality dropdown offers **Best**, **Audio only**, and only those heights
from the pinned ladder `2160, 1440, 1080, 720, 480, 360` that the probed video
actually has. Lower-resolution formats (e.g. 240p/144p) are not listed by
design — **Best** covers them (it picks the best available video+audio, at
any resolution). The helper's option model accepts exactly this ladder.

### Where things live

| Path | What |
|---|---|
| `~/.config/ytd-helper/config.json` | Settings + auth token (mode `0600`). |
| `~/.local/share/ytd-helper/` | Data dir: `app/` (installed helper), `bin/` (managed yt-dlp/ffmpeg), `history.sqlite`. |
| `~/.local/bin/ytd-helper` | Wrapper script written by `install.sh`. |
| `~/.config/systemd/user/ytd-helper.service` | Optional systemd user service. |
| `~/.config/ytd-helper/install.conf` | Install manifest (data/bin dirs) for `uninstall.sh`. |

---

## Usage — browser extension

The extension talks to the helper over `http://127.0.0.1:8756`. Load it as a
temporary/unpacked add-on (no store publishing in v1).

### Firefox (validated for v1)

1. Open `about:debugging#/runtime/this-firefox`.
2. Click **Load Temporary Add-on…**.
3. Select `extension/manifest.json` in this repository.

> **Note:** temporary add-ons **disappear when Firefox restarts**. After a
> restart, load it again via `about:debugging` — this is how Firefox handles
> temporary add-ons, not a fault in the extension. A signed/packaged install
> is future work.

### Chromium (untested in v1, best-effort)

1. Open `chrome://extensions`.
2. Enable **Developer mode**.
3. Click **Load unpacked** and select the `extension/` directory.

Chromium-family support is documented as **untested for v1** — the reference
machine has no Chromium browser, and v1 is validated on Firefox only.

### Permissions

- `activeTab` — lets the popup read the current tab's URL only when you open
  the popup (no broad browsing-history access).
- `contextMenus`, `storage` — context menu entry, per-tab embed list, saved
  defaults/token.
- Host access to `http://127.0.0.1/*` and `http://localhost/*` — the helper
  API only.
- A content script runs on `http://*/*` and `https://*/*` (all frames) to
  detect YouTube `<iframe>` embeds (`youtube.com/embed/…`,
  `youtube-nocookie.com/embed/…`), including lazily added ones
  (MutationObserver).

### What it does

- **Popup on a YouTube watch or Shorts page** — probes the video through the
  helper (title, available quality ladder, subtitle languages), shows the
  options form pre-filled from your saved defaults → **Download** queues the
  job → **Open queue** opens the web UI.
- **Popup on any other page** — lists the YouTube videos embedded on the page
  (title via YouTube oEmbed); pick one → same options form.
- **Toolbar badge** — number of YouTube embeds detected on the current tab.
- **Context menu "Download with YTD"** — on a link, frame or video element:
  opens the web UI Add tab prefilled with that URL
  (`http://127.0.0.1:8756/#add?url=…`). If the helper is not running, it opens
  the extension Options with a "helper was not running" banner instead.
- **Helper stopped** — the popup shows start instructions (`helper/ytd-helper`)
  and a **Copy yt-dlp command** button that builds the equivalent terminal
  command for the selected options (on a YouTube video page), so you can still
  download without the helper.
- **Token rejected (401)** — shows "Token rejected — open options and re-paste
  it".
- **Options page** — Helper URL + Token + **Test connection**; default
  download options used to pre-fill the popup (quality, codec, container,
  subtitle mode/auto, output directory/subfolder, embed thumbnail, add
  metadata).

---

## Pairing the extension with the helper

1. Start the helper and open <http://127.0.0.1:8756/>.
2. Go to **Settings** → **API token** → click **Copy**.
3. Open the extension's **Options** (toolbar icon → **Options**, or via
   `about:debugging` → the add-on → Options).
4. Helper URL: `http://127.0.0.1:8756` (default). Token: paste.
5. Click **Test connection** — it should report success.
6. Click **Save**.

The Helper URL must be `http://127.0.0.1…` or `http://localhost…`; the options
page rejects any other origin. If the extension later reports a 401, copy the
token from the web UI again and re-paste it (the token is regenerated if
`~/.config/ytd-helper/config.json` is deleted).

---

## Option reference (shared option model)

The extension and the web UI send the same JSON options object to the helper
for the same settings; the helper validates it (`validate_options`) before
queueing. Defaults come from `config.py` / the Settings tab.

| Field | Values | Default | Meaning |
|---|---|---|---|
| `url` | YouTube watch / `youtu.be` / Shorts / embed / playlist URL | — (required per job) | Video or playlist to download. Canonicalized by the helper; non-YouTube hosts are rejected. |
| `quality` | `best`, `2160`, `1440`, `1080`, `720`, `480`, `360`, `audio` | `best` | Target maximum height (`bestvideo[height<=N]…`), `best` for the best available, or `audio` for audio-only (`bestaudio/best`). |
| `codec` | `compatible`, `best` | `compatible` | `compatible` prefers MP4 video + M4A audio (H.264/AAC where the video offers them); `best` ignores container preference for the highest quality. |
| `container` | `mp4`, `mkv`, `webm`, `same` | `mp4` | Merged output container (`--merge-output-format`); `same` leaves yt-dlp's default. Embedding subtitles into `webm` is rejected. |
| `subtitles.langs` | list of language codes from the probe, e.g. `["en","bn"]` | `[]` | Subtitle languages to fetch. Required (or `subtitles.auto`) when mode is not `none`. |
| `subtitles.auto` | boolean | `false` | Also download auto-generated captions (`--write-auto-subs`). |
| `subtitles.mode` | `none`, `sidecar`, `embed` | `none` | No subtitles, sidecar files next to the video, or embedded into the container. |
| `subtitles.sidecar_format` | `srt`, `vtt`, `ass` | `srt` | Conversion format for sidecar subtitles (`--convert-subs`). |
| `playlist.mode` | `all`, `range`, `none` | `all` | For playlist URLs: download every entry, a range (`--playlist-items`), or `--no-playlist` (this video only). |
| `playlist.range` | `3-10` or `5` | `""` | Entry range, used when `playlist.mode` is `range`. |
| `cookies.browser` | `none`, `firefox`, `chrome`, `chromium`, `edge`, `brave`, `opera`, `vivaldi`, `safari` | `none` | Pass `--cookies-from-browser <name>` from your logged-in browser profile (age-restricted / members-only videos, or private videos you own). |
| `output.dir` | path string (supports `~`) | `~/Downloads` | Destination directory. Saving it in Settings creates it if missing. |
| `output.subfolder` | `none`, `channel`, `playlist` | `none` | Prefixes the filename template with `%(channel)s/` or `%(playlist_title)s/`. |
| `output.template` | yt-dlp output template | `%(title)s [%(id)s].%(ext)s` | Output filename template. |
| `output.restrict_filenames` | boolean | `false` | Restrict filenames to ASCII (`--restrict-filenames`). |
| `postprocess.embed_thumbnail` | boolean | `true` | Embed the video thumbnail (`--embed-thumbnail`). |
| `postprocess.add_metadata` | boolean | `true` | Add metadata to the file (`--add-metadata`). |

Helper-level settings (Settings tab / `config.json`), not per-job options:

| Setting | Default | Meaning |
|---|---|---|
| `port` | `8756` | Port the web UI/API listens on (127.0.0.1 only). Changing it takes effect after a helper restart; update the extension's Helper URL too. |
| `concurrency` | `2` | Number of parallel download workers (the UI accepts 1–32); extra jobs wait in the queue. |
| `token` | random 32-hex, generated on first run | API auth token. Read-only via the API (`PUT /api/settings` rejects unknown keys) and shown in Settings for pairing. |

---

## Supported video types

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

Notes: private videos can only work with the owner's own browser cookies.
Live/premiere downloads depend entirely on yt-dlp and are experimental in v1.
The extension's embed scanner detects `<iframe>` embeds only (v1 scope).

---

## Security notes

- **Localhost only.** The helper binds `127.0.0.1` and never listens on the
  LAN or another interface.
- **Token.** A random 32-hex token is generated per install and stored in
  `~/.config/ytd-helper/config.json` (mode `0600`). Every `/api/*` route
  except `/api/health` requires the `X-YTD-Token` header; missing or wrong
  tokens get `401 {"error":{"code":"bad_token",…}}`. Comparison is
  constant-time.
- **Web UI.** Same-origin; the daemon injects the token server-side into
  `index.html`, and `app.js` uses it for API calls.
- **No CORS.** Responses never carry `Access-Control-*` headers, so a
  cross-origin page cannot read API responses or pass a preflight for the
  custom token header.
- **No shell.** yt-dlp is invoked with an argument list, never through a
  shell.
- **Reveal is restricted.** `POST /api/reveal` only opens file paths recorded
  in the helper's history database.
- **No telemetry.** The only outbound requests are to YouTube (via yt-dlp)
  and — only if you confirm during `install.sh` — the static ffmpeg and yt-dlp
  downloads. Request bodies are capped at 1 MiB.
- **Keep `config.json` private.** It holds your token and settings; the
  authenticated Settings API returns the token so the web UI can show it for
  pairing.

---

## Responsibility note

Download only content you are entitled to download: courses you are enrolled
in, your own uploads, CC-licensed material, personal archiving. Downloading
may violate YouTube's Terms of Service — that judgment is yours, per video.
The tool adds no scraping or rate-limit evasion beyond yt-dlp's defaults.

---

## Development

Run from the repository without installing:

```bash
helper/ytd-helper --port 8756          # serves http://127.0.0.1:8756/
helper/ytd-helper --open               # opens the web UI once ready
helper/ytd-helper --config /tmp/c.json --data-dir /tmp/d   # isolated state
helper/ytd-helper --version            # ytd-helper 0.1.0
```

Tests (run from the repo root):

```bash
cd helper && python3 -m unittest discover -s tests -v
node --test extension/tests/*.test.js
bash tests/test-install.sh
```

- `helper/tests` — 150 `unittest` tests covering config, binary resolution,
  option validation, yt-dlp command building, store, probe, job runner, HTTP
  server, CLI and web UI surface.
- `extension/tests` — 32 Node tests for the URL helpers and the yt-dlp command
  builder, sharing golden cases with Python in
  `tests/fixtures/option-cases.json`.
- `tests/test-install.sh` — offline installer/uninstaller test (52 checks; fake
  `yt-dlp`/`systemctl`, no network).

The end-to-end evidence for this release is recorded in
[`docs/e2e-report.md`](docs/e2e-report.md). Mykel's manual Firefox acceptance
steps are in [`docs/acceptance-checklist.md`](docs/acceptance-checklist.md).
No git remote is configured in this checkout; publishing the repository to a
remote is future work.

---

## Project layout

```text
youtube-downloader/
├── helper/
│   ├── ytd-helper             # repo wrapper: PYTHONPATH=self, python3 -m ytd_helper "$@"
│   ├── ytd_helper/
│   │   ├── __init__.py        # __version__ = "0.1.0"
│   │   ├── __main__.py
│   │   ├── cli.py             # argparse entry, binary resolution, serve, shutdown
│   │   ├── config.py          # DEFAULTS, config.json load/save (0600), token
│   │   ├── ytdlp.py           # resolution, validate_options, format_selector, build_command, normalize_url
│   │   ├── store.py           # sqlite job store
│   │   ├── probe.py           # yt-dlp -J probe, extract_fields, TTL cache
│   │   ├── jobs.py            # JobRunner: queue, subprocess, progress, cancel, orphan recovery
│   │   └── server.py          # ThreadingHTTPServer, auth, routes, static files + token injection
│   ├── web/
│   │   ├── index.html         # tabs Add/Queue/History/Settings; injects window.YTD_TOKEN
│   │   ├── app.js             # API client, polling, forms
│   │   └── style.css
│   └── tests/                 # unittest suites (config, options, command, store, probe, jobs, server, cli, webui, resolve)
├── extension/
│   ├── manifest.json          # MV3 + gecko id (Firefox 109+)
│   ├── icon.png
│   ├── background.js          # embed store, badge, context menu
│   ├── content.js             # iframe scanner (all_frames, MutationObserver)
│   ├── popup.html / popup.js / popup.css
│   ├── options.html / options.js
│   ├── lib/                   # yt-urls.js, cmd.js, api.js (UMD globals)
│   └── tests/                 # yt-urls.test.js, cmd.test.js
├── tests/
│   ├── fixtures/              # option-cases.json, ytinfo-single.json, embed-page.html
│   └── test-install.sh        # offline installer/uninstaller test
├── install.sh                 # installer, wrapper, optional systemd user service, --update-ytdlp
├── uninstall.sh
├── README.md
├── CHANGELOG.md
└── docs/
    ├── TROUBLESHOOTING.md
    ├── e2e-report.md          # recorded E2E evidence (v0.1.0)
    ├── acceptance-checklist.md# manual Firefox acceptance steps
    └── superpowers/           # design spec + implementation plan
```
