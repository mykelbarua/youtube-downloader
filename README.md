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

Version 0.1.1 · Linux · Firefox-validated (Chromium best-effort, untested).

---

## At a glance — engines, languages & requirements

| Requirement | Minimum / notes |
|---|---|
| **OS** | Linux (any mainstream distro: Fedora, Debian/Ubuntu, Arch, openSUSE…). Windows and macOS are not supported yet. |
| **Python** | **3.9 or newer** (`python3`). The daemon and its tests use the **standard library only** — no pip packages, no virtualenv needed. |
| **Node.js** | ≥ 20 (built-in `node:test`) — **only** for running the extension test suite during development; never needed at runtime. |
| **Bash** | For `install.sh`, `uninstall.sh`, `tests/test-install.sh`. `curl` (or `wget`) is used by the installer to fetch binaries. |
| **yt-dlp** | The download engine. Found on `PATH` or downloaded automatically by `install.sh` into the data dir. Keep it updated (`install.sh --update-ytdlp`) — YouTube changes break it regularly. |
| **ffmpeg** | **Strongly recommended** (static build can be downloaded by `install.sh`). Needed to merge separate video+audio streams, convert/embed subtitles, embed thumbnails and add metadata. Without it, high-resolution merged downloads and subtitle/metadata post-processing fail. |
| **Browser** | **Firefox 109+** for the extension (validated for v1). Chromium-family is best-effort and untested. The web UI needs any modern browser and does **not** require the extension. |
| **systemd (optional)** | A user-level unit (`systemctl --user`) keeps the helper running in the background — created only if you accept it in `install.sh`. |

What the codebase is written in: **Python 3** (helper daemon + web UI server, stdlib only),
**vanilla JavaScript/HTML/CSS** (web UI and the MV3 extension — no build step, no npm
dependencies), **Bash** (installer/uninstaller), plus **SQLite** (via Python’s `sqlite3`) for job history.

---

## Install from GitHub

1. **Clone the repository**

   ```bash
   git clone https://github.com/<your-username>/youtube-downloader.git
   cd youtube-downloader
   ```

2. **Run the installer** — no build step, no pip, no package manager; safe to re-run after `git pull`:

   ```bash
   bash install.sh
   ```

   It installs the helper to `~/.local/share/ytd-helper/app`, writes the `ytd-helper`
   wrapper to `~/.local/bin`, resolves `yt-dlp`/`ffmpeg` (asks before downloading
   them), records the install manifest, optionally enables a systemd user service,
   and smoke-tests the result. The details of every step are in **Quick start**
   below; the flags are in **Installer flags**.

   Since the installer copies the helper out of the clone, the repository itself
   is only needed for `install.sh`/`uninstall.sh`, the extension folder
   (`extension/`), and development. The extension is loaded straight from the
   clone (see **Usage — browser extension**).

3. **Start the helper** (skip if the systemd user service was enabled — it is
   already running):

   ```bash
   ytd-helper --open        # serves http://127.0.0.1:8756/ and opens the browser
   ```

4. **Pair the browser extension** (optional, Firefox 109+): load
   `extension/manifest.json` via `about:debugging` (see **Usage — browser
   extension**) and paste the API token from the web UI’s **Settings** tab into
   the extension **Options** (see **Pairing the extension with the helper**).

---

## Quick start

```bash
bash install.sh
```

`install.sh` is idempotent and re-runnable. It:

1. Checks `python3` ≥ 3.9 (prints distro-specific hints if too old).
2. Copies the helper into `<data-dir>/app` (default
   `~/.local/share/ytd-helper/app`). An existing `app/` is only replaced when
   it looks like a previous ytd-helper install (`ytd_helper/__init__.py`
   present), and the data dir must not be `/`, your home directory or an
   ancestor of it (canonicalized before checking) — the same kind of guard
   `uninstall.sh` uses.
3. Resolves `yt-dlp`: uses `yt-dlp` on `PATH` if present; otherwise asks and
   downloads the standalone binary (the project's current latest-release
   asset, not a version-pinned URL) into `<data-dir>/bin/yt-dlp`.
4. Resolves `ffmpeg`: uses `ffmpeg` on `PATH` if present; otherwise asks and
   downloads a static `ffmpeg` + `ffprobe` build for your architecture
   (`amd64`/`arm64`) into `<data-dir>/bin/`. This fetches the vendor's
   current-release alias, not a version-pinned build, so re-running the
   installer picks up whatever they publish as latest. Declining is allowed —
   merging and subtitle embedding will then be unavailable.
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

## Daily operations — health, logs, restart, common fixes

### Health check

```bash
curl -s http://127.0.0.1:8756/api/health      # → {"ok": true, "version": "0.1.1"}
ytd-helper --version                           # → ytd-helper 0.1.1
systemctl --user is-active ytd-helper          # → active (when the systemd user service is used)
```

### Service status & logs (systemd user service)

```bash
systemctl --user status ytd-helper             # state, PID, memory, recent log lines
journalctl --user -u ytd-helper -e             # full log (paged)
journalctl --user -u ytd-helper -f             # follow the log live
journalctl --user -u ytd-helper -b             # this boot only
```

Running the helper manually instead? `ytd-helper --foreground` in a terminal shows
the same log output; stop it with `Ctrl+C`.

### Start / stop / restart

```bash
systemctl --user start ytd-helper
systemctl --user stop ytd-helper
systemctl --user restart ytd-helper
systemctl --user enable --now ytd-helper       # start now + at login
```

### After updating the code (`git pull`)

```bash
bash install.sh --yes && systemctl --user restart ytd-helper
```

(If you start it manually, just restart `ytd-helper`.) Then **hard-refresh** the web
UI (`Ctrl+Shift+R`) and click **Reload** on the extension in `about:debugging` — the
browser caches the old JS. The systemd service runs the *installed* copy in
`~/.local/share/ytd-helper/app`, so a plain restart without re-running `install.sh`
keeps serving the previous version.

### Update the download engine (yt-dlp)

```bash
bash install.sh --update-ytdlp                 # refreshes <data-dir>/bin/yt-dlp only
```

YouTube changes break yt-dlp regularly — if downloads suddenly fail, this is the
first thing to try.

### Common errors & fixes

| Symptom | Fix |
|---|---|
| `Port 8756 already in use — pass --port <other>` | Another helper is running: stop it (`systemctl --user stop ytd-helper`), or start with `ytd-helper --port 8757` and update the extension’s Helper URL + Settings port. |
| `yt-dlp not found — … install.sh` | Run `bash install.sh` — it downloads the standalone yt-dlp binary when none is on `PATH`. |
| `ffmpeg not found — merging and subtitle embedding will be unavailable` | Install `ffmpeg` with your distro’s package manager, or re-run `install.sh` and accept the static ffmpeg download. |
| `Sign in to confirm you're not a bot` (YouTube) | YouTube’s bot check. Set **Settings → Cookie browser** to your logged-in browser (e.g. `firefox`), or update yt-dlp (`--update-ytdlp`). This also applies to probing — the web UI and popup send the cookie browser. |
| `unable to download video data: HTTP Error 403` / partial failures mid-download | Update yt-dlp; retry; if it persists, try the Cookie browser setting. |
| Extension says **helper not running** | Start it: `ytd-helper` (or `systemctl --user start ytd-helper`). The popup’s helper-down panel also offers a **Copy yt-dlp command** fallback. |
| Extension says **Token rejected (401)** | Copy the token again from web UI **Settings → API token**, paste into the extension **Options**, **Test connection**, **Save**. The token changes if `~/.config/ytd-helper/config.json` is deleted. |
| Web UI shows stale page / old behaviour after updating | Hard-refresh (`Ctrl+Shift+R`); after a code update make sure you re-ran `install.sh` + restarted the service (see above). |
| Helper won’t start / exits immediately | Run `ytd-helper --foreground` to see the error; check `journalctl --user -u ytd-helper -e`; the port may be taken (see first row). |
| Changed port or concurrency in Settings, nothing happened | Both take effect after a helper **restart** (`systemctl --user restart ytd-helper`). Parallel fragments, quality, output dir etc. apply to new jobs immediately. |

The long-form guide is [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md).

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
  Probing runs `yt-dlp -J` (no stream download) with the saved **Settings →
  Cookie browser** selection; results are cached in memory for about 10
  minutes per URL and cookie browser (shared with the job runner).
- **Queue** — jobs that are queued, probing, downloading or post-processing,
  with their status and a **Cancel** button (cancels a queued job or kills the
  running yt-dlp process group).
- **History** — every job ever recorded (persisted in SQLite), with date,
  title, status and size. Finished jobs can be opened with your default
  application (only paths recorded in the history DB are opened).
- **Settings** — port (takes effect after a helper restart), concurrency
  (default 2 parallel downloads; the rest queue; also takes effect after a
  helper restart), parallel fragments (default 4 fragments per download via
  `yt-dlp -N`; 1 disables parallelism; applies to new jobs immediately),
  default quality/codec/container, cookie browser, output
  directory/subfolder/filename template/restrict-filenames (the output
  directory defaults to `~/Downloads/Video` and is created automatically if
  missing), subtitle defaults, playlist defaults, post-processing defaults,
  and the **API token** (display + **Copy**) used to pair the extension.
  When the helper is reachable the extension popup reads these Settings on
  open and uses them for popup downloads too.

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
  helper (title, available quality ladder, subtitle languages) using the
  effective cookie browser (the helper's Settings when reachable), shows the
  options form pre-filled from the helper's Settings — falling back to the
  extension's saved defaults when the helper is unreachable — → **Download**
  queues the job → **Open queue** opens the web UI.
- **Popup on any other page** — lists the YouTube videos embedded on the page
  (title via YouTube oEmbed); pick one → same options form.
- **Toolbar badge** — number of YouTube embeds detected on the current tab.
- **Context menu "Download with YTD"** — on a link, frame or video element:
  opens the web UI Add tab prefilled with that URL
  (`http://127.0.0.1:8756/#add?url=…`). If the helper is not running, it opens
  the extension Options with a "helper was not running" banner instead.
- **Helper stopped** — the popup shows start instructions (`helper/ytd-helper`)
  and a **Copy yt-dlp command** button that builds the equivalent terminal
  command from your saved default options (on a YouTube video page; the
  helper-down panel has no options form), so you can still download without
  the helper.
- **Token rejected (401)** — shows "Token rejected — open options and re-paste
  it".
- **Options page** — Helper URL + Token + **Test connection**; default
  download options (quality, codec, container, subtitle mode/auto, output
  directory/subfolder, embed thumbnail, add metadata) used to pre-fill the
  popup when the helper is unreachable (while it is running, the web UI
  Settings take priority, including the Download directory).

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
| `url` | YouTube watch / `youtu.be` / Shorts / embed / playlist URL | — (required per job) | Video or playlist to download. Canonicalized by the helper; accepted hosts are `youtube.com`, `www.youtube.com`, `m.youtube.com`, `music.youtube.com`, `youtube-nocookie.com`, `www.youtube-nocookie.com` and `youtu.be`; other hosts are rejected. |
| `quality` | `best`, `2160`, `1440`, `1080`, `720`, `480`, `360`, `audio` | `best` | Target maximum height (`bestvideo[height<=N]…`), `best` for the best available, or `audio` for audio-only (`bestaudio/best`). |
| `codec` | `compatible`, `best` | `compatible` | `compatible` prefers MP4 video + M4A audio; the selector restricts containers, not codecs — the MP4 video may be H.264, AV1 or VP9 (commonly H.264; audio is AAC in M4A). `best` ignores container preference for the highest quality. |
| `container` | `mp4`, `mkv`, `webm`, `same` | `mp4` | Merged output container (`--merge-output-format`); `same` leaves yt-dlp's default. Embedding subtitles into `webm` is rejected. |
| `fragments` | integer `1`–`16` | `4` | Parallel fragment downloads, passed to yt-dlp as `-N <n>` (only when > 1). Default `4`; `1` disables parallelism and emits no `-N` flag. Optional in a job payload (missing means `4`); any other type/range is rejected with `400`. The web UI Add tab and the extension popup send the current default (Settings → Parallel fragments, which the popup syncs on open; the extension options value is the offline fallback) with each new job, so changes apply immediately without a restart; the `yt-dlp -J` probe is unaffected. |
| `subtitles.langs` | list of language codes from the probe, e.g. `["en","bn"]` | `[]` | Subtitle languages to fetch. Required (or `subtitles.auto`) when mode is not `none`. |
| `subtitles.auto` | boolean | `false` | Also download auto-generated captions (`--write-auto-subs`). |
| `subtitles.mode` | `none`, `sidecar`, `embed` | `none` | No subtitles, sidecar files next to the video, or embedded into the container. |
| `subtitles.sidecar_format` | `srt`, `vtt`, `ass` | `srt` | Conversion format for sidecar subtitles (`--convert-subs`). |
| `playlist.mode` | `all`, `range`, `none` | `all` | For playlist URLs: download every entry, a range (`--playlist-items`), or `--no-playlist` (this video only). |
| `playlist.range` | `3-10` or `5` | `""` | Entry range, used when `playlist.mode` is `range`. |
| `cookies.browser` | `none`, `firefox`, `chrome`, `chromium`, `edge`, `brave`, `opera`, `vivaldi`, `safari` | `none` | Pass `--cookies-from-browser <name>` from your logged-in browser profile (age-restricted / members-only videos, or private videos you own) to both the job's probe and its download. The web UI Add tab probes with the saved Settings cookie browser; the popup syncs the helper's Settings on open, so its probe uses that cookie browser too (falling back to its stored default when the helper is unreachable). |
| `output.dir` | path string (supports `~`) | `~/Downloads/Video` | Destination directory and the allowed output root, created automatically if missing (at helper startup, when a job starts, and when saved in Settings). Not limited to your home directory (mounts/external drives are fine), but output must stay inside it: an absolute or `..`-containing `output.template`, or a template path that resolves outside it (including via a symlink), is rejected. |
| `output.subfolder` | `none`, `channel`, `playlist` | `none` | One of the three values (validated). `channel`/`playlist` prefix the filename template with `%(channel)s/` or `%(playlist_title)s/`. |
| `output.template` | yt-dlp output template | `%(title)s [%(id)s].%(ext)s` | Output filename template. Must be relative and must not contain `..` path segments; validated before queueing and again when building the yt-dlp command. |
| `output.restrict_filenames` | boolean | `false` | Restrict filenames to ASCII (`--restrict-filenames`). |
| `postprocess.embed_thumbnail` | boolean | `true` | Embed the video thumbnail (`--embed-thumbnail`). |
| `postprocess.add_metadata` | boolean | `true` | Add metadata to the file (`--add-metadata`). |

Helper-level settings (Settings tab / `config.json`), not per-job options:

| Setting | Default | Meaning |
|---|---|---|
| `port` | `8756` | Port the web UI/API listens on (127.0.0.1 only). Changing it takes effect after a helper restart; update the extension's Helper URL too. |
| `concurrency` | `2` | Number of parallel download workers (1–16; the helper rejects other values with `400`); extra jobs wait in the queue. Changing it takes effect after a helper restart. |
| `token` | random 32-hex, generated on first run | API auth token. Read-only via the API (`PUT /api/settings` rejects unknown keys) and shown in Settings for pairing. All other settings are type/range/enum-checked by `PUT /api/settings`; invalid values are rejected with `400` and not persisted. |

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
Cookie settings cover probing too: the web UI Add tab probes with the saved
Settings cookie browser, the extension popup syncs the helper's Settings on
open (so its probe uses the Settings cookie browser, falling back to its
stored default when the helper is unreachable), a queued job probes with the
job's own `cookies.browser`, and the probe API accepts
`GET /api/probe?url=…&cookies=<browser>` (invalid values → `400`). Probe results
are cached in memory for about 10 minutes per URL and effective cookie
browser. Live/premiere downloads depend entirely on yt-dlp and are
experimental in v1. The extension's embed scanner detects `<iframe>` embeds
only (v1 scope).

---

## Security notes

- **Localhost only.** The helper binds `127.0.0.1` and never listens on the
  LAN or another interface. Every request must also carry a loopback `Host`
  header (`127.0.0.1`, `localhost` or `[::1]`, optionally with `:port`);
  anything else is refused with `403 {"error":{"code":"bad_host",…}}`, which
  blocks DNS-rebinding pages from reading the token injected into the web
  UI.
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
  in the helper's history database, via `xdg-open` with a 10-second timeout;
  a missing, failed or non-zero `xdg-open` returns `500 reveal_failed` instead
  of a false success.
- **Output root guard.** Downloads are confined to the configured output
  directory: `output.template` must be relative with no `..` segments, and
  `build_command` resolves it against the realpath'd output dir and rejects
  paths that escape it (including through a pre-existing symlinked
  subdirectory). `output.subfolder` is limited to `none`/`channel`/
  `playlist`.
- **Settings validation.** `PUT /api/settings` type-, range- and enum-checks
  its payload (`port` 1–65535, `concurrency` 1–16, `fragments` 1–16,
  booleans, enum values,
  subtitle language lists, safe templates) and rejects bad bodies with `400`
  without persisting them.
- **No telemetry.** The only outbound requests are to YouTube (via yt-dlp)
  and — only if you confirm during `install.sh` — the static ffmpeg and yt-dlp
  downloads. Request bodies are capped at 1 MiB.
- **Keep `config.json` private.** It holds your token and settings; the
  authenticated Settings API returns the token so the web UI can show it for
  pairing.

---

## Disclaimer

- **Unofficial — not affiliated with YouTube, Google, or any third party.**
  This is an independent, open-source tool that drives the third-party `yt-dlp`
  downloader; it is not endorsed by or connected to YouTube.
- **Copyright & Terms of Service.** Downloading videos may violate YouTube’s
  Terms of Service and/or copyright law where you live. **You** are
  responsible for what you download: only download content you are entitled
  to — courses you are enrolled in, your own uploads, CC-licensed material,
  personal archiving. The tool adds no scraping or rate-limit evasion beyond
  yt-dlp’s defaults.
- **No DRM circumvention.** The tool only wraps yt-dlp; it does not bypass
  paid access, memberships, or DRM. Age-restricted / members-only / private
  videos require your own logged-in browser cookies (imported via yt-dlp’s
  `--cookies-from-browser`).
- **No warranty.** Provided “as is”, without warranty of any kind, express or
  implied. The authors are not liable for any damages, data loss, account
  restrictions, or other consequences of using this software.
- **Use at your own risk.** Rate limiting, bot checks, throttling, or account
  restrictions are possible — especially with heavy or automated use, or from
  shared/datacenter IP addresses. Keep `concurrency` / `fragments` moderate.
- **Third-party software.** `yt-dlp` and `ffmpeg` are separate projects with
  their own licenses; `install.sh` only fetches them from their official
  release channels. Your use of YouTube is governed by YouTube’s own terms.
- **Privacy.** No telemetry, no cloud service, no accounts: everything runs on
  `127.0.0.1`. Your settings and API token live in
  `~/.config/ytd-helper/config.json`, job history in
  `~/.local/share/ytd-helper/history.sqlite`, and downloads in the folder you
  configure (`~/Downloads/Video` by default). The only outbound traffic is to
  YouTube (via yt-dlp) and, if you approve it during `install.sh`, the
  yt-dlp/ffmpeg download hosts.
- **No support guarantee.** This is a hobby project at v0.1.x — APIs and
  features may change.

---

## Development

Run from the repository without installing:

```bash
helper/ytd-helper --port 8756          # serves http://127.0.0.1:8756/
helper/ytd-helper --open               # opens the web UI once ready
helper/ytd-helper --config /tmp/c.json --data-dir /tmp/d   # isolated state
helper/ytd-helper --version            # ytd-helper 0.1.1
```

Tests (run from the repo root; the Python suite runs in a subshell so the
following lines stay in the repo root):

```bash
(cd helper && python3 -m unittest discover -s tests -v)
node --test extension/tests/*.test.js
bash tests/test-install.sh
```

- `helper/tests` — 192 `unittest` tests covering config, binary resolution,
  option validation, yt-dlp command building, store, probe, job runner
  (including output-directory creation), HTTP server, CLI (including startup
  output-directory creation) and web UI surface.
- `extension/tests` — 61 Node tests for the URL helpers, the yt-dlp command
  builder, popup subtitle-mode coercion, parallel-fragments wiring, probe
  cookie forwarding and popup helper-Settings sync, sharing
  golden cases with Python in `tests/fixtures/option-cases.json`.
- `tests/test-install.sh` — offline installer/uninstaller test (63 checks; fake
  `yt-dlp`/`systemctl`, no network, including installer/uninstaller safety
  guards).

The end-to-end evidence for this release is recorded in
[`docs/e2e-report.md`](docs/e2e-report.md). Mykel's manual Firefox acceptance
steps are in [`docs/acceptance-checklist.md`](docs/acceptance-checklist.md).
Publishing to GitHub: `git remote add origin <your-repo-url> && git push -u origin main`.

---

## Project layout

```text
youtube-downloader/
├── helper/
│   ├── ytd-helper             # repo wrapper: PYTHONPATH=self, python3 -m ytd_helper "$@"
│   ├── ytd_helper/
│   │   ├── __init__.py        # __version__ = "0.1.1"
│   │   ├── __main__.py
│   │   ├── cli.py             # argparse entry, binary resolution, serve, shutdown
│   │   ├── config.py          # DEFAULTS, config.json load/save (0600), token
│   │   ├── ytdlp.py           # resolution, validate_options, format_selector, build_command, normalize_url
│   │   ├── store.py           # sqlite job store
│   │   ├── probe.py           # yt-dlp -J probe (cookie-aware), extract_fields, TTL cache
│   │   ├── jobs.py            # JobRunner: queue, subprocess, progress, cancel, orphan recovery
│   │   └── server.py          # ThreadingHTTPServer, Host+token auth, routes, static files + token injection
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
│   └── tests/                 # yt-urls.test.js, cmd.test.js, popup-subtitles.test.js, probe-cookies.test.js, fragments.test.js, settings-sync.test.js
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
