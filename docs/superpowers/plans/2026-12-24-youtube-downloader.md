# YouTube Downloader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A localhost download manager (Python stdlib daemon + web UI) and an MV3 browser extension that download any YouTube video — public, unlisted, embedded on other sites — with quality, subtitle, and playlist options, on any Linux distro, validated on Firefox.

**Architecture:** One Python 3 stdlib HTTP daemon (`ytd-helper`) wraps yt-dlp: probes URLs, runs downloads as queued subprocesses, keeps sqlite history, serves a dependency-free web UI. One MV3 extension (single codebase, Firefox + Chromium) adds a watch-page popup, an embed scanner for any site, and a context menu; both surfaces talk to the daemon's token-authed localhost API and share one option-model JSON schema.

**Tech Stack:** Python ≥3.9 stdlib only (`http.server`, `sqlite3`, `subprocess`; tests via `unittest`), vanilla JS/CSS (no build, no CDN), MV3 WebExtension, `node --test` for JS unit tests, bash installer.

**Spec:** `docs/superpowers/specs/2026-12-24-youtube-downloader-design.md`

## Global Constraints

- Python ≥3.9, **stdlib only** — no pip dependencies anywhere in the daemon or its tests.
- Python test command (run from repo root): `cd helper && python3 -m unittest discover -s tests -v`
- JS test command (run from repo root): `node --test extension/tests/` — no npm packages; node ≥20 (machine has v22).
- Never `shell=True`; yt-dlp/ffmpeg invoked as argument lists only.
- Server binds `127.0.0.1` only. Every `/api/*` route except `/api/health` requires header `X-YTD-Token` equal to the config token (constant-time compare); mismatch/missing → 401 `{"error":{"code":"bad_token","message":...}}`. Never emit `Access-Control-Allow-Origin`.
- Option-model JSON schema is exactly the spec's (§Option model): `quality, codec, container, subtitles{langs,auto,mode,sidecar_format}, playlist{mode,range}, cookies{browser}, output{dir,subfolder,template,restrict_filenames}, postprocess{embed_thumbnail,add_metadata}`.
- Web UI: vanilla JS, works offline, zero external requests (only the daemon itself).
- Outbound network: YouTube via yt-dlp; `youtube.com/oembed` via daemon urllib; optional ffmpeg/yt-dlp static downloads in install.sh only with user confirmation (`--yes` waives).
- Validation browser: Firefox (v1). Chromium-family: best-effort, documented untested.
- Conventional commits (`feat:`/`test:`/`docs:`/`chore:`), one commit per task on `main` unless a task says otherwise.
- Never fabricate test results or fixture data. Fixtures recorded from real `yt-dlp -J` output or probe-verified before use.
- Shared golden fixtures live in `tests/fixtures/option-cases.json` and are consumed by BOTH `helper/tests/test_command.py` and `extension/tests/cmd.test.js`.

## Review Focus

Inputs/failure modes the spec implies that no single task's happy path exercises; each is pinned to a test in the owning task:

1. Garbage or non-YouTube URL pasted into probe/Add → expect 400 `bad_request` with a human message, no hang, no traceback. → T8 `test_probe_bad_url_400`.
2. Helper restarted while a job is mid-download → orphaned `downloading` job must be marked `error` ("helper restarted") at startup, never stuck. → T7 `test_recover_orphans`.
3. yt-dlp exits non-zero (private/geo-blocked/deleted video) → job status `error` with yt-dlp's stderr message stored and visible in Queue/History. → T7 `test_job_error_surfaces_stderr`.
4. Wrong or missing token (after config reset) → 401 `bad_token` JSON, and popup/options map it to specific "re-paste token" guidance, not a generic failure. → T8 `test_bad_token_401` + T12/T13 behavior steps.
5. Port already in use at startup → CLI exits code 2 with an actionable `--port` hint, not a Python traceback. → T9 `test_port_in_use_exit2`.

## File Structure

```
youtube-downloader/
├── helper/
│   ├── ytd_helper/
│   │   ├── __init__.py        # __version__ = "0.1.0"
│   │   ├── __main__.py        # sys.exit(main())
│   │   ├── cli.py             # argparse entry, resolution, serve, shutdown
│   │   ├── config.py          # DEFAULTS, load/save config.json (0600), token
│   │   ├── ytdlp.py           # binary resolution, validate_options, format_selector, build_command, normalize_url
│   │   ├── store.py           # sqlite job store
│   │   ├── probe.py           # yt-dlp -J probe, extract_fields, TTL cache
│   │   ├── jobs.py            # JobRunner: queue, subprocess, progress parse, cancel, orphan recovery
│   │   └── server.py          # ThreadingHTTPServer, auth, routes, static + token injection
│   ├── ytd-helper             # repo wrapper: PYTHONPATH=self-dir, python3 -m ytd_helper "$@"
│   ├── web/
│   │   ├── index.html         # tabs Add/Queue/History/Settings; injects window.YTD_TOKEN
│   │   ├── app.js             # API client, polling, forms
│   │   └── style.css
│   └── tests/
│       ├── test_config.py  test_ytdlp_resolve.py  test_options.py  test_command.py
│       ├── test_store.py   test_probe.py          test_jobs.py
│       ├── test_server.py  test_cli.py            test_webui.py
├── tests/
│   ├── fixtures/
│   │   ├── option-cases.json  # shared golden cases (python + node)
│   │   ├── ytinfo-single.json # recorded `yt-dlp -J` output (jNQXAC9IVRw "Me at the zoo")
│   │   └── embed-page.html    # local fixture: 2 YouTube iframes (1 lazy) + 1 non-YouTube
│   └── test-install.sh        # automated installer test (no network)
├── extension/
│   ├── manifest.json          # MV3 + browser_specific_settings.gecko.id
│   ├── icon.png               # simple placeholder action icon (generated, 128x128)
│   ├── background.js          # embed store (storage.local), badge, context menu
│   ├── content.js             # iframe scanner (all_frames, MutationObserver, debounced)
│   ├── popup.html  popup.js  popup.css
│   ├── options.html options.js
│   ├── lib/
│   │   ├── yt-urls.js         # pure URL helpers (UMD → global YTUrls)
│   │   ├── cmd.js             # buildYtdlpCommand(url, options) → string (UMD → global YtdCmd)
│   │   └── api.js             # helper client (UMD → global YtdApi)
│   └── tests/
│       ├── yt-urls.test.js
│       └── cmd.test.js        # golden cases from tests/fixtures/option-cases.json
├── install.sh                 # deps bootstrap, wrapper, optional systemd user service, smoke test, --update-ytdlp
├── uninstall.sh
├── README.md
├── CHANGELOG.md
└── docs/
    ├── TROUBLESHOOTING.md
    ├── e2e-report.md          # recorded E2E evidence (real outputs, T15)
    └── acceptance-checklist.md# manual extension checklist for Mykel (T15)
```

---

### Task 1: Scaffolding + config module

**Files:**
- Create: `helper/ytd_helper/__init__.py`, `helper/ytd_helper/config.py`, `helper/tests/test_config.py`

**Interfaces:**
- Produces:
  - `ytd_helper.__version__: str = "0.1.0"`
  - `config.DEFAULTS: dict` — exact value below
  - `config.CONFIG_PATH_DEFAULT: Path` = `~/.config/ytd-helper/config.json`
  - `config.DATA_DIR_DEFAULT: Path` = `~/.local/share/ytd-helper`
  - `config.load_config(path) -> dict` — missing file → DEFAULTS + fresh token, saved; existing → deep-merged over DEFAULTS
  - `config.save_config(cfg: dict, path) -> None` — JSON indent 2, file mode 0600
  - `config.ensure_token(cfg: dict) -> str` — 32-hex token (`secrets.token_hex(16)`), generated+saved if absent

```python
DEFAULTS = {
    "port": 8756,
    "concurrency": 2,
    "output": {"dir": "~/Downloads", "subfolder": "none",
               "template": "%(title)s [%(id)s].%(ext)s", "restrict_filenames": False},
    "quality": "best", "codec": "compatible", "container": "mp4",
    "subtitles": {"langs": [], "auto": False, "mode": "none", "sidecar_format": "srt"},
    "playlist": {"mode": "all", "range": ""},
    "cookies": {"browser": "none"},
    "postprocess": {"embed_thumbnail": True, "add_metadata": True},
}
```

- [ ] **Step 1: Write failing tests** — `helper/tests/test_config.py` (unittest):
  - `test_roundtrip`: save then load → equal dicts, token preserved.
  - `test_token_created_once`: load twice on same path → same 32-hex token.
  - `test_file_mode_0600`: after save, `path.stat().st_mode & 0o777 == 0o600`.
  - `test_load_creates_defaults`: missing file → returns DEFAULTS keys incl. nested `subtitles`/`output`; creates file.
  - `test_deep_merge`: saved file missing `postprocess` → load re-adds it from DEFAULTS.
- [ ] **Step 2: Run** `cd helper && python3 -m unittest discover -s tests -v` → FAIL (module missing).
- [ ] **Step 3: Implement** `config.py` (deep-merge helper `_merge(base, loaded)` recursing into known nested dicts; save writes atomically via temp+rename, then chmod 0600). Also `__init__.py` with `__version__`.
- [ ] **Step 4: Run tests** → PASS.
- [ ] **Step 5: Commit** `git add helper/ && git commit -m "feat: config module with defaults, 0600 persistence and token"`

---

### Task 2: Binary resolution (yt-dlp / ffmpeg)

**Files:**
- Create: `helper/ytd_helper/ytdlp.py`, `helper/tests/test_ytdlp_resolve.py`

**Interfaces:**
- Produces (in `ytdlp.py`):
  - `class ResolutionError(RuntimeError)`
  - `find_in_path(name: str) -> str | None` (wraps `shutil.which`)
  - `resolve_ytdlp(data_dir) -> str` — PATH first, then `<data_dir>/bin/yt-dlp` (executable); else `ResolutionError` whose message contains "install.sh"
  - `resolve_ffmpeg(data_dir) -> str | None` — same search; returns None when missing (ffmpeg is optional-but-warned)

- [ ] **Step 1: Write failing tests** — manipulate `os.environ["PATH"]` (save/restore in setUp/tearDown), tmp dirs:
  - `test_resolves_from_path`: fake `yt-dlp` executable in tmp PATH dir → resolve returns that path.
  - `test_resolves_from_data_dir`: no PATH hit; `<data>/bin/yt-dlp` exists+executable → returns it.
  - `test_missing_raises`: neither → `ResolutionError`, message contains "install.sh".
  - `test_ffmpeg_optional`: no ffmpeg anywhere → `resolve_ffmpeg` returns None (no raise).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `ytdlp.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -am "feat: yt-dlp/ffmpeg binary resolution"`

---

### Task 3: Option validation + format selectors

**Files:**
- Modify: `helper/ytd_helper/ytdlp.py` (add), `helper/tests/test_options.py` (create)

**Interfaces:**
- Produces:
  - `validate_options(options: dict) -> list[str]` — human-readable errors; empty list = valid. Rules (exact):
    - `quality` ∈ {`best`,`2160`,`1440`,`1080`,`720`,`480`,`360`,`audio`} → else `"quality must be one of …"`
    - `codec` ∈ {`compatible`,`best`}; `container` ∈ {`mp4`,`mkv`,`webm`,`same`}
    - `subtitles.mode` ∈ {`none`,`sidecar`,`embed`}; mode ≠ none and no langs and not auto → `"pick at least one subtitle language or enable auto-generated captions"`; mode == `embed` and container == `webm` → `"webm cannot embed subtitles — choose mp4 or mkv"`
    - `playlist.mode` ∈ {`all`,`range`,`none`}; mode == `range` and `range` doesn't match `^\d+(-\d+)?$` → `"playlist range must look like 3-10 or 5"`
    - `cookies.browser` ∈ {`none`,`firefox`,`chrome`,`chromium`,`edge`,`brave`,`opera`,`vivaldi`,`safari`}
    - `output.dir` non-empty after `expanduser().strip()` → else `"output.dir must not be empty"`
    - `postprocess.embed_thumbnail` / `add_metadata` are bools
  - `format_selector(options: dict) -> str`:
    - `quality == "audio"` → `bestaudio/best`
    - `quality == "best"`: compatible → `bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo*+bestaudio/best`; best → `bestvideo*+bestaudio/best`
    - numeric `quality` as `h`: compatible → `bestvideo[height<=h][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=h]+bestaudio/best`; best → `bestvideo[height<=h]+bestaudio/best`

- [ ] **Step 1: Write failing tests** — one test per rule above asserting the exact error substrings; exact-equality tests for all six `format_selector` outputs.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** in `ytdlp.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -am "feat: option validation and yt-dlp format selectors"`

---

### Task 4: Command builder + URL normalization + shared golden fixtures

**Files:**
- Modify: `helper/ytd_helper/ytdlp.py`; Create: `helper/tests/test_command.py`, `tests/fixtures/option-cases.json`

**Interfaces:**
- Produces:
  - `normalize_url(url: str) -> str` — `watch?v=ID`, `youtu.be/ID`, `/shorts/ID`, `/embed/ID` (hosts `youtube.com`, `www.youtube.com`, `m.youtube.com`, `youtube-nocookie.com`) → `https://www.youtube.com/watch?v=ID` where ID matches `^[A-Za-z0-9_-]{11}$` (else `ValueError`); `/playlist?list=X` → `https://www.youtube.com/playlist?list=X`; other `youtube.com` paths returned unchanged; non-YouTube host → `ValueError("not a YouTube URL")`.
  - `build_command(url: str, options: dict, ytdlp: str, ffmpeg: str | None = None) -> list[str]` — exact assembly:
    1. `[ytdlp, "--newline"]`
    2. playlist: `none` → `--no-playlist`; `range` → `--playlist-items <range>`; `all` → nothing
    3. `["-f", format_selector(options)]`
    4. container ≠ `same` → `["--merge-output-format", container]`
    5. subtitles: mode `none` → nothing; else `--write-subs`, plus `--write-auto-subs` if `auto`, plus `--convert-subs <sidecar_format>` if mode `sidecar`, plus `--embed-subs` if mode `embed`; langs non-empty → `["--sub-langs", ",".join(langs)]`
    6. cookies ≠ `none` → `["--cookies-from-browser", browser]`
    7. `["-P", expanduser(dir)]`
    8. **always** emit `["--output", template]`; subfolder `channel`/`playlist` → template becomes `"%(channel)s/" + template` / `"%(playlist_title)s/" + template`
    9. `restrict_filenames` → `--restrict-filenames`
    10. `postprocess.embed_thumbnail` → `--embed-thumbnail`; `add_metadata` → `--add-metadata`
    11. ffmpeg given AND `Path(ffmpeg).parent` not already on PATH resolution → `["--ffmpeg-location", str(Path(ffmpeg).parent)]`
    12. final element: `url`
    - `build_command` does NOT include `--print` (the runner appends `--print after_move:filepath` itself).
- `tests/fixtures/option-cases.json` — list of cases: `{"name", "url", "options", "must_contain": [tokens], "must_not_contain": [tokens]}`. ≥9 cases covering: best+compatible+mp4; 720+best-codec; audio-only; subs sidecar `bn,en`+auto; subs embed mkv; playlist range `3-10`; cookies firefox; restrict_filenames+custom template; subfolder channel. Token checks: single tokens (e.g. `"--merge-output-format"`, `"mp4"`, `"--no-playlist"`), never strings containing spaces (selectors contain no spaces, so they're safe as single tokens too, e.g. `"bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best"`).

- [ ] **Step 1: Write golden fixtures** `tests/fixtures/option-cases.json` (values must avoid spaces outside selectors).
- [ ] **Step 2: Write failing tests** `test_command.py`:
  - `test_golden_cases`: for each fixture case, `args = build_command(...)`; every `must_contain` token ∈ args; every `must_not_contain` token ∉ args.
  - `test_normalize_url`: each accepted pattern (incl. the real banglabeed embed src `https://www.youtube.com/embed/TwssnWvBqws?controls=0&rel=0`) → canonical watch URL; `https://vimeo.com/123` and `"hello"` → ValueError; 10-char id → ValueError.
- [ ] **Step 3: Run** → FAIL.
- [ ] **Step 4: Implement** `normalize_url` + `build_command` in `ytdlp.py`.
- [ ] **Step 5: Run** → PASS.
- [ ] **Step 6: Commit** `git add helper/ tests/ && git commit -m "feat: yt-dlp command builder, URL normalization, shared golden fixtures"`

---

### Task 5: SQLite job store

**Files:**
- Create: `helper/ytd_helper/store.py`, `helper/tests/test_store.py`

**Interfaces:**
- Produces: `class Store`:
  - `Store(path)` — opens a fresh `sqlite3.connect` per method call (thread-safe by construction); `row_factory = sqlite3.Row`
  - Schema `jobs`: `id TEXT PRIMARY KEY, url TEXT, title TEXT DEFAULT '', options TEXT DEFAULT '{}', status TEXT, progress REAL DEFAULT 0, speed TEXT DEFAULT '', eta TEXT DEFAULT '', downloaded TEXT DEFAULT '', total TEXT DEFAULT '', file_paths TEXT DEFAULT '[]', file_size INTEGER DEFAULT 0, duration REAL, error TEXT DEFAULT '', created_at REAL, updated_at REAL`
  - `ACTIVE_STATUSES = ("queued", "probing", "downloading", "postprocessing")`
  - `record_job(job: dict) -> str` (id = uuid4().hex if absent; created_at/updated_at = time.time())
  - `update_job(job_id: str, **fields)` — field names whitelisted to schema columns (minus id/created_at), sets `updated_at`
  - `get_job(job_id: str) -> dict | None`
  - `list_jobs(statuses: tuple | None = None, limit: int = 100, offset: int = 0) -> list[dict]` — `None` → all; ORDER BY `created_at DESC`
  - `path_for_job(job_id: str) -> str | None` — first entry of `file_paths` JSON that exists on disk, else None

- [ ] **Step 1: Write failing tests**: record→get roundtrip (options JSON survives); `test_update_whitelist`: `update_job(id, bogus=1)` raises `ValueError`; status filter list ordering newest-first; `path_for_job` returns first existing tmp file, None when none exist; `test_thread_stress`: 4 threads × 25 `update_job` on distinct ids → all persist, no exception.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `store.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -am "feat: sqlite job store"`

---

### Task 6: Probe (yt-dlp -J wrapper + field extraction + cache)

**Files:**
- Create: `helper/ytd_helper/probe.py`, `helper/tests/test_probe.py`, `tests/fixtures/ytinfo-single.json`

**Interfaces:**
- Produces:
  - `class ProbingError(Exception)`
  - `extract_fields(info: dict) -> dict` — pure. Output schema: `{title, duration, channel, thumbnail, is_playlist, entry_count, qualities, audio_only, subtitles}` where:
    - `title` = `info.get("title","")`; `duration` = `info.get("duration")`; `channel` = `info.get("channel") or info.get("uploader") or ""`; `thumbnail` = `info.get("thumbnail","")`
    - `is_playlist` = `info.get("_type") == "playlist"`; `entry_count` = `info.get("playlist_count")` or `len(info["entries"])` if entries present else None
    - `qualities`: from `info["formats"]` keep formats with `vcodec not in (None,"none")` and integer `height`; dedupe by height keeping max `tbr`; sort desc → `[{height, label: "<h>p", ext, vcodec, tbr}]`
    - `audio_only`: formats with `vcodec in (None,"none")` and `acodec not in (None,"none")` → `[{ext, abr, acodec}]`
    - `subtitles`: `{manual: [{lang, name: lang} for lang in info.get("subtitles", {})], auto: [...info.get("automatic_captions", {})...]}`
  - `probe_url(url: str, ytdlp: str, cache: dict | None = None, ttl: float = 600.0) -> dict` — key = `normalize_url(url)`; on hit younger than ttl return cached; else run `[ytdlp, "-J", url]` (capture stdout, timeout 120 s, non-zero exit or bad JSON → `ProbingError`), `extract_fields`, store in cache.

- [ ] **Step 1: Record fixture** — run `yt-dlp -J "https://www.youtube.com/watch?v=jNQXAC9IVRw"` (real, stable "Me at the zoo") and save stdout to `tests/fixtures/ytinfo-single.json`. If the network call fails, record from any real probe and note the substitution in the commit message — never hand-write the JSON.
- [ ] **Step 2: Write failing tests**: `test_extract_fields_real_fixture` (title == "Me at the zoo", qualities sorted desc with `p` labels, audio_only non-empty, subtitles keys exist); `test_extract_fields_playlist` (synthetic `{"_type":"playlist","playlist_count":3}` → is_playlist True, entry_count 3); `test_probe_url_uses_fake_binary` (fake yt-dlp shell script that `cat`s the fixture when argv contains `-J`); `test_probe_cache` (fake script appends a line per call to a counter file; second `probe_url` with shared cache → counter unchanged); `test_probe_error` (fake script exits 1 → ProbingError).
- [ ] **Step 3: Run** → FAIL.
- [ ] **Step 4: Implement** `probe.py`.
- [ ] **Step 5: Run** → PASS.
- [ ] **Step 6: Commit** `git add helper/ tests/ && git commit -m "feat: probe with field extraction and TTL cache"`

---

### Task 7: Job runner (queue, subprocess, progress, cancel, orphan recovery)

**Files:**
- Create: `helper/ytd_helper/jobs.py`, `helper/tests/test_jobs.py`

**Interfaces:**
- Produces:
  - `parse_progress(line: str) -> dict | None` — regex `r"\[download\]\s+(\d+(?:\.\d+)?)%(?:\s+of\s+(~?\S+))?(?:\s+at\s+(\S+))?(?:\s+ETA\s+(\S+))?"` → `{"percent": float, "total"?, "speed"?, "eta"?}` (optional groups omitted when absent), else None.
  - `class JobSubmitError(ValueError)`
  - `class JobRunner(store, ytdlp: str, ffmpeg: str | None = None, concurrency: int = 2)`:
    - `submit(url: str, options: dict) -> str` — `normalize_url` + `validate_options` (errors → `JobSubmitError("; ".join(...))`); record queued job; enqueue; return job_id
    - `start()` — first `recover_orphans()`: every job with status ∈ ACTIVE_STATUSES → `update_job(status="error", error="helper restarted mid-job")`; then spawn `concurrency` worker threads consuming a `queue.Queue`
    - `_run(job)`: status `probing` → `probe_url(job.url, self.ytdlp)` (ProbingError → status `error`, store message) → set `title`/`duration` → status `downloading` → `args = build_command(...) + ["--print", "after_move:filepath"]` → `subprocess.Popen(args, stdout=PIPE, stderr=PIPE, text=True, start_new_session=True)` → stream stderr lines: `parse_progress` → update progress fields; line containing any of `[Merger]`, `[EmbedSubtitle]`, `[Metadata]`, `[Fixup]`, `[ExtractAudio]` → status `postprocessing` → `proc.wait()`: rc 0 → collect stdout lines that are existing file paths → `file_paths` (JSON), `file_size` (sum of sizes), status `done`; rc ≠ 0 → status `error`, `error` = last stderr line not matching the progress regex, truncated to 500 chars
    - `cancel(job_id) -> bool` — queued: remove from queue + status `cancelled`; active: `os.killpg(os.getpgid(pid), SIGTERM)`, wait 5 s, SIGKILL if needed, status `cancelled`; unknown id → False
    - `snapshot() -> list[dict]` — active jobs (store.list_jobs(statuses=ACTIVE_STATUSES))
    - `stop(timeout: float = 10.0)` — set shutdown flag, drain queue, join workers

- [ ] **Step 1: Write failing tests** using fake yt-dlp shell scripts in tmp dirs (script inspects argv: `-J` → `cat` the probe fixture; else emit 3 progress lines to stderr spaced ~0.2 s, touch a result file and print its path to stdout, exit per a `FAKE_EXIT` env or marker file):
  - `test_happy_path`: submit → poll snapshot until done → `file_paths` has the file, progress reached 100.
  - `test_progress_parsed`: `parse_progress` unit cases incl. the no-ETA variant.
  - `test_job_error_surfaces_stderr` (Review Focus 3): fake exits 3 with stderr `ERROR: Video unavailable` → status `error`, error contains that string.
  - `test_cancel_mid_download`: long-running fake (sleep 5) → cancel → status `cancelled`, process gone.
  - `test_recover_orphans` (Review Focus 2): seed store row status `downloading` → `runner.start()` → row status `error`, error contains "helper restarted".
  - `test_concurrency_limit`: 3 jobs, fake sleeps 1 s, concurrency 2 → sample snapshot mid-run: never more than 2 in `downloading`.
  - `test_submit_validation`: bad quality → `JobSubmitError`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `jobs.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -am "feat: job runner with queue, progress parsing, cancel, orphan recovery"`

---

### Task 8: HTTP server + API + token auth

**Files:**
- Create: `helper/ytd_helper/server.py`, `helper/tests/test_server.py`

**Interfaces:**
- Produces: `create_server(host: str, port: int, cfg: dict, store: Store, runner, probe_fn, web_dir) -> ThreadingHTTPServer` — `probe_fn(url) -> dict` (raises `ProbingError`/`ValueError`); server exposes `.server_address` (tests bind port 0). `runner` needs only `submit(url, options) -> id` / `snapshot() -> list` / `cancel(id) -> bool` (real `JobRunner` or test stub).
- Routes (JSON; errors as `{"error": {"code", "message"}}`; codes below are exact):
  - `GET /api/health` → `{"ok": true, "version": __version__}` — **no auth**
  - `GET /api/probe?url=` → 200 fields | 400 `bad_request` (ValueError from normalize — Review Focus 1) | 422 `probe_failed`
  - `GET /api/oembed?url=` → normalize → urllib GET `https://www.youtube.com/oembed?url=<canonical>&format=json` (timeout 10 s, in-memory dict cache 600 s) → `{"title", "author_name", "thumbnail_url"}` | 422 `oembed_failed`
  - `POST /api/jobs` body `{url, options}` → 201 `{"job_id"}` | 400 `bad_request` (JobSubmitError, message = joined validation errors)
  - `GET /api/jobs` → `{"jobs": runner.snapshot()}`
  - `POST /api/jobs/<id>/cancel` → `{"cancelled": true}` | 404 `job_not_found`
  - `GET /api/history?limit=&offset=` → `{"jobs": [...]}` (ints parsed; invalid → 400 `bad_request`)
  - `GET /api/settings` → full cfg **including token** (same-origin only)
  - `PUT /api/settings` → body: subset of DEFAULTS top-level keys; unknown key → 400 `bad_request`; deep-merge; `output.dir` → expanduser + `os.makedirs(exist_ok=True)` (OSError → 400); `save_config` (0600); → `{"ok": true}`
  - `POST /api/reveal` body `{job_id}` → `store.path_for_job` → 404 `job_not_found` | 409 `file_missing` | else `subprocess.run(["xdg-open", path])` → `{"ok": true}`
  - Static: `GET /` → `web_dir/index.html` with literal `__YTD_TOKEN__` replaced by `cfg["token"]`; `GET /app.js`, `GET /style.css` from `web_dir`; anything else 404. No CORS headers on any response. Request bodies capped at 1 MiB → 413 `payload_too_large`. `log_message` silenced.
- Auth: every `/api/*` except `/api/health` requires `X-YTD-Token` header; compare with `hmac.compare_digest` against `cfg["token"]`; missing/wrong → 401 `bad_token` (Review Focus 4).

- [ ] **Step 1: Write failing tests** — `setUpClass`: tmp store/runner-stub/web dir (with a minimal `index.html` containing `__YTD_TOKEN__`), `create_server("127.0.0.1", 0, ...)`, serve in daemon thread, `base = f"http://127.0.0.1:{port}"`; `urllib.request` helpers. Cases:
  - `test_health_no_auth` → 200 `ok:true`
  - `test_bad_token_401` + `test_missing_token_401` on `/api/settings` → 401, code `bad_token`
  - `test_no_cors_header`: assert `Access-Control-Allow-Origin` absent on health, settings, and a 401
  - `test_probe_stub_ok` (probe_fn stub returns fields) and `test_probe_bad_url_400` (stub raises ValueError for "not a url") and `test_probe_failed_422` (raises ProbingError)
  - `test_create_job` (stub runner records options; assert 201 + job_id) and `test_create_job_invalid` (stub raises JobSubmitError → 400)
  - `test_cancel_unknown_404`
  - `test_settings_roundtrip`: PUT `{"quality":"720"}` → GET shows 720; config file mode 0600
  - `test_settings_unknown_key_400`
  - `test_reveal_unknown_404`
  - `test_static_index_injects_token`: GET `/` contains the real token, not `__YTD_TOKEN__`
  - `test_404_unknown_path`
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `server.py` (BaseHTTPRequestHandler subclass; route table; `_send_json`; `_read_json` with size cap).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -am "feat: localhost HTTP API with token auth and all routes"`

---

### Task 9: CLI entry + wrapper script

**Files:**
- Create: `helper/ytd_helper/cli.py`, `helper/ytd_helper/__main__.py`, `helper/ytd-helper` (chmod +x), `helper/tests/test_cli.py`

**Interfaces:**
- Produces: `cli.main(argv: list | None = None) -> int` with argparse flags `--port INT`, `--config PATH`, `--data-dir PATH`, `--open`, `--foreground` (accepted, no-op — daemon never self-backgrounds), `--version` (prints `ytd-helper <version>`, exit 0).
- Behavior: config path = `--config` or `CONFIG_PATH_DEFAULT`; data dir = `--data-dir` or `DATA_DIR_DEFAULT` (mkdir parents); `load_config` + `ensure_token`; port = `--port` or `cfg["port"]`; `resolve_ytdlp(data_dir)` → `ResolutionError` → stderr message + return 2; `resolve_ffmpeg(data_dir)` → None → stderr warning "ffmpeg not found — merging and subtitle embedding will be unavailable" (continue); build `Store(data_dir/"history.sqlite")`, `JobRunner(store, ytdlp, ffmpeg, concurrency=cfg["concurrency"])`, `probe_fn = lambda url: probe_url(url, ytdlp)`; `create_server("127.0.0.1", port, cfg, store, runner, probe_fn, web_dir=<repo>/helper/web)`; on `OSError` with `errno.EADDRINUSE` → stderr `"Port {port} already in use — pass --port <other> or stop the other instance"` → return 2 (Review Focus 5); `--open` → `threading.Timer(0.7, webbrowser.open, f"http://127.0.0.1:{port}/")`; SIGTERM → graceful shutdown; KeyboardInterrupt → shutdown, return 0; `serve_forever` on main thread.
- `__main__.py`: `import sys; from ytd_helper.cli import main; sys.exit(main())`
- Wrapper `helper/ytd-helper`:
```sh
#!/bin/sh
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec env PYTHONPATH="$HERE${PYTHONPATH:+:$PYTHONPATH}" python3 -m ytd_helper "$@"
```

- [ ] **Step 1: Write failing tests** (`test_cli.py`, subprocess-based with `env PYTHONPATH=helper`, tmp `--config`/`--data-dir`):
  - `test_version`: rc 0, stdout contains `0.1.0`
  - `test_port_in_use_exit2`: bind a socket to an ephemeral port in-test, run CLI with that `--port` (fake `yt-dlp` on PATH so resolution succeeds) → rc 2, stderr contains "already in use"
  - `test_missing_ytdlp_exit2`: PATH stripped of yt-dlp, empty data dir → rc 2, stderr contains "install.sh"
  - `test_wrapper_runs`: `helper/ytd-helper --version` → rc 0
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `cli.py`, `__main__.py`, wrapper.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git add helper/ && git commit -m "feat: CLI entry, wrapper script, port-in-use handling"`

---

### Task 10: Web UI (Add / Queue / History / Settings)

**Files:**
- Create: `helper/web/index.html`, `helper/web/app.js`, `helper/web/style.css`, `helper/tests/test_webui.py`

**Interfaces:**
- Consumes: daemon routes from T8; `window.YTD_TOKEN` injected by `GET /`.
- Produces (pinned structure — app.js is the only JS):
  - `index.html`: header "YTD"; 4 tab buttons with `data-tab` ∈ {add, queue, history, settings}; matching `<section>`s; `<script>window.YTD_TOKEN="__YTD_TOKEN__";</script>` before `<script src="app.js">`; `style.css` linked.
  - Hash routing: `#add`, `#queue`, `#history`, `#settings` (the extension deep-links `#add?url=…` and `#queue`).
  - **Add**: URL input + Probe button → `GET /api/probe?url=` → render: title/duration line; quality `<select>` (Best, probe heights desc as "720p"…, Audio only); subtitles checkbox list grouped Manual / Auto-generated; `<details>` Advanced: container (same/mp4/mkv/webm), codec (compatible/best), playlist mode+range (only when `is_playlist`), cookies browser select, output dir + subfolder select, embed-thumbnail + add-metadata checkboxes — pre-filled from `GET /api/settings` defaults. "Add to queue" → `POST /api/jobs` → success line + link to `#queue`. Prefill + auto-probe from the **hash fragment**: parse `url` out of `location.hash` (form `#add?url=<encoded>` — what the extension's context menu produces; not `location.search`).
  - **Queue**: polls `GET /api/jobs` every 2 s **only while the tab is visible**; job cards: title, status badge, progress bar (width = percent%), speed/ETA, Cancel button → `POST /api/jobs/<id>/cancel`.
  - **History**: `GET /api/history?limit=50` table (date, title, status, size) + per-row Re-download (fills Add) and Reveal (`POST /api/reveal`).
  - **Settings**: form from `GET /api/settings` → Save = `PUT /api/settings`; token shown masked with Copy button (`navigator.clipboard`, textarea fallback); note "port changes need a restart".
  - All fetches send `X-YTD-Token: ***`; a 401 anywhere shows a persistent red banner "Token rejected — check Settings".
  - **Zero external URLs**: no `http(s)://` references except `127.0.0.1`/`localhost` (test enforces).
- [ ] **Step 1: Write failing tests** `test_webui.py` — `create_server` with the real `web/` dir: `GET /` contains `window.YTD_TOKEN="<token>"`; `GET /app.js` contains `X-YTD-Token`; regex-scan `index.html`+`app.js` for `https?://` → only 127.0.0.1/localhost allowed; `GET /style.css` 200.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the three web files.
- [ ] **Step 4: Run** → PASS; also `node --check helper/web/app.js`.
- [ ] **Step 5: Manual verification (Firefox)** — start helper from repo on port 8756, open `http://127.0.0.1:8756/`: probe a real URL, queue a 360p download, watch progress, cancel it, see it in History, Reveal works, change Settings (e.g. quality default) and reload → persisted. Record result in the task commit message footer? No — record in E2E (T15). Just confirm and proceed.
- [ ] **Step 6: Commit** `git add helper/ && git commit -m "feat: web UI (add/queue/history/settings)"`

---

### Task 11: Extension skeleton + embed scanner + background

**Files:**
- Create: `extension/manifest.json`, `extension/lib/yt-urls.js`, `extension/tests/yt-urls.test.js`, `extension/content.js`, `extension/background.js`, `extension/popup.html` (stub), `extension/options.html` (stub), `extension/icon.png`

**Interfaces:**
- `lib/yt-urls.js` — UMD (browser global `YTUrls`, `module.exports` for node tests). Functions (exact):
  - `extractEmbedId(src) -> string | null` — iframe src matching `youtube(-nocookie)?\.com/embed/([A-Za-z0-9_-]{11})` (query params allowed)
  - `toVideoId(url) -> string | null` — `watch?v=`, `youtu.be/`, `/shorts/`, `/embed/`, `/v/` patterns
  - `isWatchUrl(url) -> bool` — host `youtube.com` (or `www.`) and path `/watch` or `/shorts/`
  - `canonicalWatchUrl(id) -> "https://www.youtube.com/watch?v=" + id`
  - `isHelperUrl(u) -> bool` — protocol `http:`, hostname exactly `127.0.0.1` or `localhost` (any port) — rejects `127.0.0.1.evil.com`
- `manifest.json` (MV3): name "YTD — YouTube Downloader", version "0.1.0", permissions `["contextMenus","storage"]`, host_permissions `["http://127.0.0.1/*","http://localhost/*"]`, background service_worker `background.js`, action default_popup `popup.html`, options_ui `options.html`, content_scripts `[{matches:["http://*/*","https://*/*"], js:["lib/yt-urls.js","content.js"], all_frames:true, run_at:"document_idle"}]`, `browser_specific_settings: {gecko: {id: "ytd-downloader@mykel.local", strict_min_version: "109.0"}}`, icons 128 → `icon.png`.
- `icon.png`: generate a simple 128×128 PNG (solid dark bg + white down-arrow) with a throwaway Python zlib/struct script — no image libraries.
- `content.js`: `collect()` → unique `{id, src}` from all iframes via `YTUrls.extractEmbedId`; send `chrome.runtime.sendMessage({type:"ytd-embeds", embeds})` (always, including empty array, so badges clear on SPA navigation); run at load + `MutationObserver(document.documentElement, {childList:true, subtree:true})` debounced 300 ms.
- `background.js`: onMessage `ytd-embeds` → store under `chrome.storage.local` key `embeds_<tabId>` (sender.tab.id); set badge: `chrome.action.setBadgeText` = count or "" when 0, color `#c4302b`. Also handle `{type:"ytd-get-embeds", tabId}` from the popup → reply `sendResponse(embeds)` (return true for the async reply). Cleanup: `tabs.onRemoved` and `tabs.onUpdated` (any URL change, `changeUrl:true` listener) → delete key + clear badge. Context menu: `chrome.contextMenus.removeAll()` then create `{id:"ytd-download", title:"Download with YTD", contexts:["link","frame","video"]}`; onClick → `url = info.srcUrl || info.linkUrl`; read `base`/`token` from storage (base default `http://127.0.0.1:8756`); `fetch(base+"/api/health")` → ok → `chrome.tabs.create(base + "/#add?url=" + encodeURIComponent(url))`; unreachable → `chrome.tabs.create({url: chrome.runtime.getURL("options.html?error=helper-down")})` (options shows the helper-down banner; **no notifications permission** — avoids icon requirements).
- Stubs: `popup.html`/`options.html` = minimal valid pages (replaced in T12/T13) so the add-on loads in Firefox now.

- [ ] **Step 1: Write failing tests** `extension/tests/yt-urls.test.js` (node:test): extractEmbedId — the real banglabeed src `https://www.youtube.com/embed/TwssnWvBqws?controls=0&rel=0&modestbranding=1` → `TwssnWvBqws`; nocookie variant; `https://example.com/v.mp4` → null; `https://player.vimeo.com/video/123` → null. toVideoId — watch with extra params, `youtu.be/ID`, `/shorts/ID`, `/embed/ID`, nocookie embed; `"hello"` → null; 10-char id → null. isWatchUrl true/false cases. isHelperUrl — `http://127.0.0.1:8756/x` true; `http://localhost` true; `http://127.0.0.1.evil.com` false; `https://127.0.0.1` false (protocol).
- [ ] **Step 2: Run** `node --test extension/tests/` → FAIL.
- [ ] **Step 3: Implement** the five extension files + manifest + icon + stubs.
- [ ] **Step 4: Run** → PASS; `node --check` on content.js, background.js.
- [ ] **Step 5: Create fixture page** `tests/fixtures/embed-page.html`: 2 YouTube iframes (one injected after 500 ms via inline script to exercise the MutationObserver — use `TwssnWvBqws` and any probe-verified id) + 1 non-YouTube iframe.
- [ ] **Step 6: Manual verification (Firefox)** — `about:debugging` → Load Temporary Add-on → `extension/manifest.json`; open the fixture page via `python3 -m http.server 8080 -d tests/fixtures` → badge shows "2"; navigate away → badge clears. Record what happened.
- [ ] **Step 7: Commit** `git add extension/ tests/ && git commit -m "feat: extension skeleton, embed scanner, background badge/context menu"`

---

### Task 12: Popup UI + yt-dlp command fallback

**Files:**
- Create: `extension/lib/cmd.js`, `extension/lib/api.js`, `extension/tests/cmd.test.js`, `extension/popup.html`, `extension/popup.js`, `extension/popup.css` (replaces stubs)

**Interfaces:**
- `lib/cmd.js` — UMD global `YtdCmd`: `buildYtdlpCommand(url: string, options: object) -> string` — mirrors Python `build_command` **exactly** (same flags, same order, same selector strings; values single-quoted with `'` escaped). Returns a runnable shell string.
- `lib/api.js` — UMD global `YtdApi`: `createApi(base: string, token: string)` → object with `health()`, `settings()`, `probe(url)`, `oembed(url)`, `addJob(url, options)`, `cancelJob(id)`, `history(limit, offset)`, `reveal(jobId)`, and `setAuth(base, token)`. Every method resolves `{ok:true, data}` or `{ok:false, code, message}`; fetch sends `X-YTD-Token`; HTTP 401 → code `bad_token`; network failure → code `unreachable`.
- `popup.js` flow (pinned):
  1. Load `{base, token, defaults}` from `chrome.storage.local`.
  2. `health()` → `{ok:false}`: show helper-down panel — start instructions, **[Copy yt-dlp command]** (builds `buildYtdlpCommand(url, defaults)` for the current tab's video id, via `YTUrls`), **[Open options]**.
  3. Else `chrome.tabs.query({active:true, currentWindow:true})`; `YTUrls.isWatchUrl(tab.url)` → `probe(tab.url)`; otherwise ask background for embeds (`sendMessage {type:"ytd-get-embeds", tabId}` — background answers from storage) → list embeds (title via `oembed(canonicalWatchUrl(id))`, cached in memory) → clicking one probes it.
  4. Render the options form (same fields as web UI Add tab; pre-filled from `defaults`).
  5. Download → `addJob` → success panel with job id + **[Open queue]** (`chrome.tabs.create(base + "/#queue")`).
  6. Error mapping: `addJob` 400 → show the validation messages; code `bad_token` → "Token rejected — open options and re-paste it" + button; `unreachable` → helper-down panel.
- `cmd.test.js` (node:test): load `../../tests/fixtures/option-cases.json`; for every case: `cmd = buildYtdlpCommand(url, options)`; assert each `must_contain` token appears (plain substring is safe — fixture tokens contain no spaces); each `must_not_contain` absent. Plus one quoting case: options with `output.dir = "/tmp/it's here"` → command contains `'/tmp/it'"'"'s here'`-equivalent (assert the shell string round-trips: `bash -c "printf %s <token>"`? Keep simple: assert the dir appears quoted and the test notes manual shell-check).

- [ ] **Step 1: Write failing tests** `cmd.test.js` (+ a `yt-urls` reuse note: popup uses T11's tested helpers).
- [ ] **Step 2: Run** `node --test extension/tests/` → FAIL (cmd.js missing).
- [ ] **Step 3: Implement** `cmd.js`, `api.js`, popup files.
- [ ] **Step 4: Run** → PASS; `node --check` popup.js, api.js, cmd.js.
- [ ] **Step 5: Manual verification (Firefox, helper running)**: (a) YouTube watch page → popup shows title+qualities → queue a 360p download → it appears in the web UI Queue; (b) fixture embed page → popup lists 2 embeds with titles → download one; (c) stop helper → popup shows down panel → Copy yt-dlp command → paste in terminal → the copied command actually runs (verify yt-dlp accepts it); (d) wrong token in options → popup shows "Token rejected" specifically (Review Focus 4).
- [ ] **Step 6: Commit** `git add extension/ && git commit -m "feat: extension popup, options form, yt-dlp command fallback"`

---

### Task 13: Options page + token pairing

**Files:**
- Create: `extension/options.html`, `extension/options.js` (replaces stub)

**Interface (pinned):**
- Fields: helper URL (text; validated with `YTUrls.isHelperUrl`, inline error "must be http://127.0.0.1 or http://localhost"); token (password input + show/hide toggle); **[Test connection]** → `createApi(base, token).settings()` → status line one of: `Connected — helper v<version>` (from `/api/health` version field; settings call proves the token) / `Token rejected (401) — copy the token from the web UI → Settings tab` / `Helper not running — start ytd-helper first`.
- Defaults section (pre-fills popup form): quality select, codec, container, subtitle mode + auto checkbox, output dir, subfolder, embed-thumbnail, add-metadata → **[Save]** writes `{base, token, defaults}` to `chrome.storage.local`.
- On load: populate from storage. If `location.search` contains `error=helper-down` → red banner "YTD helper was not running when you used the context menu — fix the connection above." (T11's background opens options this way; pass `?error=helper-down` there — adjust `openOptionsPage` call accordingly.)
- No token yet → hint: "Copy the token from the web UI → Settings tab".

- [ ] **Step 1: Implement** options.html/options.js.
- [ ] **Step 2: `node --check extension/options.js`**; reload add-on in Firefox.
- [ ] **Step 3: Manual verification**: invalid URL rejected inline; Test connection against running helper → "Connected"; with helper stopped → "Helper not running"; with wrong token → "Token rejected"; Save persists (reopen options → values there); popup picks up changed defaults (queue something, check the web UI job received them).
- [ ] **Step 4: Commit** `git commit -am "feat: extension options page with connection test"`

---

### Task 14: Installer, uninstaller, systemd user service

**Files:**
- Create: `install.sh`, `uninstall.sh`, `tests/test-install.sh`

**Interface (pinned behavior):**
- `install.sh` flags: `--yes` (no prompts), `--no-service`, `--data-dir PATH` (default `~/.local/share/ytd-helper`), `--bin-dir PATH` (default `~/.local/bin`). `set -euo pipefail`. Steps:
  1. python3 ≥ 3.9 check (version-parse; fail → distro hint: `dnf install python3` / `apt install python3`).
  2. Copy repo `helper/` → `$DATA_DIR/app` (`cp -a`, wipe old copy first).
  3. yt-dlp: `command -v yt-dlp` → use system; else download `https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp` → `$DATA_DIR/bin/yt-dlp`, `chmod +x` (prompt unless `--yes`).
  4. ffmpeg: `command -v ffmpeg` → use; else `uname -m` map (`x86_64`→`amd64`, `aarch64`→`arm64`; other → warn+skip), download `https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-<arch>-static.tar.xz`, extract `ffmpeg`+`ffprobe` into `$DATA_DIR/bin` (prompt unless `--yes`).
  5. Wrapper `$BIN_DIR/ytd-helper` with `PYTHONPATH="$DATA_DIR/app"` baked in (absolute); `chmod +x`; warn if `$BIN_DIR` not on PATH.
  6. systemd **user** service when `systemctl --user` works and not `--no-service` (prompt unless `--yes` → default yes): write `~/.config/systemd/user/ytd-helper.service`:
     ```ini
     [Unit]
     Description=YTD Helper (YouTube downloader daemon)
     [Service]
     ExecStart=<ABSOLUTE BIN_DIR>/ytd-helper --foreground
     Restart=on-failure
     [Install]
     WantedBy=default.target
     ```
     then `systemctl --user daemon-reload && systemctl --user enable --now ytd-helper.service`.
  7. Smoke test: start wrapper on port 18756 in background, poll `curl -sf http://127.0.0.1:18756/api/health` up to 5 tries → print `helper OK` or `helper FAILED`; kill it.
  8. `--update-ytdlp` mode (mutually exclusive with normal install): re-download the standalone binary into `$DATA_DIR/bin/yt-dlp` (never touches a system/PATH install), print result, exit. This is the spec's "Update yt-dlp" path, exposed as a CLI action (documented in README/TROUBLESHOOTING).
- `uninstall.sh` flags: `--yes`. Stops+disables the user service (ignore errors), removes unit file + wrapper; asks (unless `--yes`) before `rm -rf $DATA_DIR`; **never touches download folders**; prints what was removed.
- `tests/test-install.sh` (automated, **no network**): tmp HOME/data/bin; fake `yt-dlp` on PATH (`#!/bin/sh` + `exit 0`); ffmpeg exists on this machine → no download triggered; run `PATH=fakebin:$PATH bash install.sh --yes --no-service --data-dir $T/data --bin-dir $T/bin` → assert: wrapper exists+executable, `$T/data/app/ytd_helper/config.py` exists, output contains `helper OK`; then `bash uninstall.sh --yes` → assert wrapper and data dir gone.

- [ ] **Step 1: Write failing test** `tests/test-install.sh`.
- [ ] **Step 2: Run** `bash tests/test-install.sh` → FAIL.
- [ ] **Step 3: Implement** `install.sh`, `uninstall.sh`.
- [ ] **Step 4: Run** → PASS; also `bash -n install.sh uninstall.sh` (syntax).
- [ ] **Step 5: Real-machine check (this Fedora box, once)**: `bash install.sh --update-ytdlp --data-dir /tmp/ytd-update-test` → assert `~/.local/share/...` untouched and `/tmp/ytd-update-test/bin/yt-dlp --version` works; clean up. (Verifies the download path for real without touching the live config.)
- [ ] **Step 6: Commit** `git add install.sh uninstall.sh tests/ && git commit -m "feat: installer, uninstaller, systemd user service, --update-ytdlp"`

---

### Task 15: Docs, E2E acceptance, release tag

**Files:**
- Create: `README.md`, `CHANGELOG.md`, `docs/TROUBLESHOOTING.md`, `docs/e2e-report.md`, `docs/acceptance-checklist.md`

- [ ] **Step 1: README.md** — sections: what/why; prerequisites (python3 ≥3.9; ffmpeg optional-but-recommended); Quick start (`bash install.sh`, what it does, `--update-ytdlp`); Usage → web UI (start helper, open `http://127.0.0.1:8756/`, tabs explained); Usage → extension (Firefox: `about:debugging` → Load Temporary Add-on → `extension/manifest.json`, **note: temporary add-ons disappear on Firefox restart — reload, or keep using dev install**; Chromium: `chrome://extensions` → Developer mode → Load unpacked → `extension/`, documented untested for v1); pairing (web UI → Settings → copy token → extension Options); option reference table (every option-model field); supported-video-types matrix (copy the spec's table verbatim); security notes (localhost-only, token, no CORS, no telemetry); responsibility note (download only content you're entitled to); development (run from repo: `helper/ytd-helper --port 8756`; tests: `cd helper && python3 -m unittest discover -s tests -v` and `node --test extension/tests/`); project layout tree.
- [ ] **Step 2: CHANGELOG.md** — `## [0.1.0] - 2026-12-24` with `### Added` grouping (helper daemon + web UI; extension popup/embed-scanner/context menu; installer + systemd; docs), user-impact phrasing per the git-workflow skill.
- [ ] **Step 3: docs/TROUBLESHOOTING.md** — port in use (`--port`); python too old; **yt-dlp broken after a YouTube change → `install.sh --update-ytdlp` or re-run `install.sh`**; ffmpeg missing (installer static fallback or `dnf/apt install ffmpeg`); Firefox temporary add-on expires on restart; Chrome cookie DB locked while browser runs (close it, or use `firefox` cookies); helper won't start (run `ytd-helper --foreground` to see the error); extension 401 (re-paste token); downloads to an external drive (set output dir in Settings — the configured dir is the allowed root).
- [ ] **Step 4: E2E on this machine** (record real outputs into `docs/e2e-report.md`; never fabricate):
  - Fixtures, probe-verified first: (a) a public video **with CC subs** — candidate candidates via `yt-dlp --list-subs` until one verifies; record id+why; (b) `TwssnWvBqws` (no-subs case); (c) one public playlist URL (probe-verified); (d) one Shorts URL (probe-verified).
  - Start helper from repo (`helper/ytd-helper --port 8756`).
  - Via curl + Firefox web UI: 720p-compatible download → `ffprobe` asserts height ≤720 AND an audio stream; audio-only → `ffprobe` asserts NO video stream; sidecar subs → `.srt` exists, non-empty, correct lang; cancel mid-download → status `cancelled`; 401 without token; orphan recovery (seed a `downloading` row via sqlite → restart → `error`/"helper restarted"); queue ordering (3 jobs, concurrency 2 → never >2 `downloading`).
  - Save every command + raw output in `docs/e2e-report.md`.
- [ ] **Step 5: docs/acceptance-checklist.md** — exact steps for Mykel's own Firefox acceptance: install extension, pair token, (1) watch-page popup download, (2) embed scanner on a real banglabeed course page he's logged into, (3) context menu on a link, (4) helper-stopped fallback + copied command, (5) options connection test. One checkbox per flow.
- [ ] **Step 6: Commit + tag** — `git add README.md CHANGELOG.md docs/ && git commit -m "docs: README, changelog, troubleshooting, E2E report, acceptance checklist"` then `git tag -a v0.1.0 -m "v0.1.0 — first release (Linux, Firefox-validated)"`. (No remote configured — tag is local; note in README that a remote is future work.)

---

## Self-review notes (author)

- Spec coverage: G1→T4/T6/T10; G2→T11; G3→T3/T4/T10/T12; G4→T3/T4/T10/T12; G5→T3/T4/T5/T7/T8; G6→Global Constraints+T14; G7→shared option model + `option-cases.json` golden fixtures (T4/T12). Security items→T8 tests (token, CORS), T4/T8 (output root), T7 (orphans, error surfacing), T9 (port), T12/T13 (bad-token UX).
- Cross-task interface consistency checked: `probe_url(url, ytdlp, cache, ttl)` used by T7/T8/T9 identically; `JobRunner(store, ytdlp, ffmpeg, concurrency)` by T7/T9; `create_server(host, port, cfg, store, runner, probe_fn, web_dir)` by T8/T9/T10; store method names identical across T5/T7/T8; UMD globals `YTUrls`/`YtdCmd`/`YtdApi` consistent T11–T13.
- Deviation from spec, deliberate: "Update yt-dlp" ships as `install.sh --update-ytdlp` (CLI action) instead of a web-UI button in v1 — avoids a download-from-UI surface; documented in README/TROUBLESHOOTING.