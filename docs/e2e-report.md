# End-to-End Acceptance Report — v0.1.0

**Date:** 2026-12-24 (UTC+06)
**Commit under test:** `ea969e6` — `Merge branch 'feature/ytd-ext' into feature/ytd-helper` (branch `feature/ytd-helper`)
**Overall:** every required E2E assertion **passed**. Two real product defects
were additionally found while observing the queue (D1, D2 — see
[Defects found during E2E — history and resolution](#defects-found-during-e2e--history-and-resolution)).
Both were reported as concerns and are **fixed in 0.1.0**: the job-runner fix
in `6755ce6` reads progress/post-process markers from stdout and drains both
pipes concurrently (D2), and `9d122ff` adds `--no-quiet` after `--print` so
yt-dlp actually emits those lines for the shipped invocation (D1 residual —
`--print` implies `--quiet`). The
[final post-fix re-check](#final-post-fix-re-check-addendum--2026-12-24-head-9d122ff)
against real YouTube confirmed progress rising above 0 and reaching 100 %,
`postprocessing` observed, `done`, and the merged, thumbnail-embedded file on
disk. Release tag `v0.1.0` is created at this state.

> **Post-E2E fixes not covered by the real-network runs below:** after this
> E2E run, the final-review fixes landed in `bb4f7f2` (`install.sh` `rm`
> guard), `f4ff66f` (popup subtitle-mode coercion), `bca4c2e` (cookie-aware
> probe, shared probe cache, output-root guard, settings/Host validation,
> extra YouTube hosts, reveal error handling) and `a04940d` (web UI Add-tab
> and popup probe pass the saved/stored cookie browser to `/api/probe`). They
> are pinned by unit tests (Python 177, Node 43, `test-install.sh` 63 at
> `a04940d`) and listed in `CHANGELOG.md`; the evidence dated below was
> recorded at `ea969e6`, `6755ce6` and `9d122ff`.

Every command below was run against the real helper on this machine; the
output is copied verbatim from the captured run logs. `$TOKEN` is the
ephemeral 32-hex token from the throwaway E2E config; its literal value is
redacted as `<TOKEN>` in this report. Downloaded media files were deleted at
the end of the run (30 MB); the logs themselves live in the ephemeral scratch
directory `$HOME/.hermes/cache/scratch/task15-e2e.VKl7ht/logs/`.

## Environment

| Item | Value |
|---|---|
| Host / OS | Fedora Linux 45, kernel `7.3.9-300.fc45.x86_64`, x86_64 |
| Python | 3.14.9 (venv `python3` on PATH) |
| Node | v22.23.4 |
| yt-dlp | 2026.12.06 (`/home/mykel/.local/bin/yt-dlp`) |
| ffmpeg / ffprobe | 9.0.3 (`/usr/sbin/ffmpeg`, `/usr/sbin/ffprobe`) |
| Helper under test | `ytd-helper 0.1.0`, run from the repo: `helper/ytd-helper --port 8756` |
| State dirs | throwaway `task15-e2e.VKl7ht/{config,data,out}` under `$HOME/.hermes/cache/scratch/` (the user's real `~/.config/ytd-helper` and data dir were not touched) |
| Listener | `127.0.0.1:8756` only |

## Summary of results

| # | Check | Result |
|---|---|---|
| 1 | Probe: public video with CC subtitles (`dQw4w9WgXcQ`) | PASS |
| 2 | Probe: no-subs case (`TwssnWvBqws`, no manual captions) | PASS |
| 3 | Probe: public playlist (`PL590L5WQmH8dpP0RyH5pCfIaDEdt9nk7r`, 10 entries) | PASS |
| 4 | Probe: Shorts URL (`J38Yq85ZoyY`) | PASS |
| 5 | Web UI HTTP surface (`/`, `/app.js`, `/style.css`, token injection, tab markup, 404, bad URL → 400) | PASS |
| 6 | 401 without token; 401 with wrong token; 200 with token; no CORS headers | PASS |
| 7 | Settings round-trip (`PUT` → `GET`: concurrency 2 → 3 → 2; unknown key rejected) | PASS |
| 8 | 720p-compatible download → `ffprobe` height 720 (≤ 720) **and** audio stream present | PASS |
| 9 | Audio-only download → `ffprobe` reports **no** video stream | PASS |
| 10 | Sidecar subtitles → `.en.srt` exists, non-empty (4401 bytes, 61 cues) | PASS |
| 11 | Cancel mid-download → status `cancelled`, process gone, queue empty | PASS |
| 12 | Orphan recovery → seeded `downloading` row becomes `error` / `helper restarted mid-job` after restart | PASS |
| 13 | Queue ordering → 3 jobs, concurrency 2, never more than 2 `downloading` | PASS |
| 14 | Existing suites: Python 150/150 OK, Node 32/32 pass, `test-install.sh` 52/52 | PASS |
| 15 | Queue progress / `postprocessing` updates with real yt-dlp | **FAIL at `ea969e6` — D1**; fixed in `6755ce6` (stdout parsing) + `9d122ff` (`--no-quiet` after `--print`); verified by the [final re-check](#final-post-fix-re-check-addendum--2026-12-24-head-9d122ff) |
| 16 | Long download with large stdout volume | **FAIL at `ea969e6` — D2**; **fixed in `6755ce6`** (concurrent pipe drain; regression test `test_large_stdout_does_not_deadlock`) |

## Environment workaround: YouTube bot-check (NOT a product change)

At the start of this task the controller verified that from this host's IP
YouTube bot-challenges yt-dlp's default client ("Sign in to confirm you're not
a bot"), while `yt-dlp --cookies-from-browser firefox` works. The helper was
therefore started with a temporary `yt-dlp` wrapper first on `PATH`:

```sh
# $E2E/bin/yt-dlp
#!/bin/sh
exec /home/mykel/.local/bin/yt-dlp --cookies-from-browser firefox "$@"
```

The helper resolves `yt-dlp` from `PATH` first (`resolve_ytdlp`), so its
probes and downloads ran through this wrapper. Job options kept
`cookies.browser: "none"` — the workaround lived only in the environment; no
product code was changed. (The controller also noted
`--extractor-args "youtube:player_client=web_embedded"` works for `-J`
probes; it was not needed in this run.)

The challenge is intermittent: a later bare probe **without** the wrapper
succeeded, so the workaround should be read as an environment/IP-reputation
measure, not a requirement of the product:


```
$ /home/mykel/.local/bin/yt-dlp -J --no-playlist "https://www.youtube.com/watch?v=dQw4w9WgXcQ" > /dev/null; echo "exit=$?"
exit=0
--- stderr (tail) ---
```

(`--- stderr (tail) ---` is followed by nothing: stderr was empty and the
process exited 0.)

## Fixtures (probe-verified before use)

Candidates were first checked with `yt-dlp --list-subs` / `yt-dlp -J` through
the same wrapper, then through the helper's `/api/probe` (section 3).

| | Fixture | URL | Why it qualifies | Probe outcome |
|---|---|---|---|---|
| (a) | CC-subs video | `https://www.youtube.com/watch?v=dQw4w9WgXcQ` | Public; **manual** subtitles `en`, `de-DE`, `ja`, `pt-BR`, `es-419`; ladder 2160→144 incl. 720; 213 s (short) | 200; manual 5 langs, 157 auto; 720p mp4 present |
| (b) | No-subs case | `https://www.youtube.com/watch?v=TwssnWvBqws` | Public course video "Borno 1" (বাংলাবিদ, 3481 s); **manual subtitle list empty** (158 auto only) → no uploaded CC; ladder 1080→144. The real-world motivating video from the design spec | 200; manual `[]`, 158 auto |
| (c) | Playlist | `https://www.youtube.com/playlist?list=PL590L5WQmH8dpP0RyH5pCfIaDEdt9nk7r` | Public YouTube-owned playlist "How Search Works" (Google), 10 entries | 200; `is_playlist: true`, `entry_count: 10` |
| (d) | Shorts | `https://www.youtube.com/shorts/J38Yq85ZoyY` | Public Short "Introducing YouTube Shorts" (YouTube), 41 s; `/shorts/` URL form | 200; title ok; ladder 1280→27 |
| (e) | Small audio-only source | `https://www.youtube.com/watch?v=jNQXAC9IVRw` | Public 19 s "Me at the zoo"; only heights 240/144 so **not** 720-compatible; tiny → audio-only download | pre-checked via `yt-dlp -J`: heights `[240, 144]` |

Notes on fixture selection:

- `dQw4w9WgXcQ` was used for the 720p-compatible download, the 360p sidecar
  subtitle download, and the 1080p job in the queue-ordering test.
- `TwssnWvBqws` (58 min, 1080p max) was used for the cancel-mid-download test
  and the 720p job in the queue-ordering test — large enough to cancel/observe
  in flight.
- `M7lc1UVf-VE` (manual `en`, ladder 720→144) was pre-checked and used as the
  720p job in the queue-ordering test.
- `aqz-KE-bpKQ` was checked and rejected as a CC fixture: manual subtitle list
  empty (auto only).
- Other playlist candidates probed and rejected only for size:
  `PLBCF2DAC6FFB574DE` ("Google Search Stories", 13 entries) and
  `PLbpi6ZahtOH6Blw3RGYpWkSByi_T7Rygb` (19 entries).
- `J38Yq85ZoyY` (Shorts) and the playlist were probed only (not downloaded).

## Setup and helper start

```sh
E2E=$(mktemp -d "$HOME/.hermes/cache/scratch/task15-e2e.XXXXXX")   # -> .../task15-e2e.VKl7ht
mkdir -p "$E2E/bin" "$E2E/data" "$E2E/config" "$E2E/out"
cat > "$E2E/bin/yt-dlp" <<'EOF'
#!/bin/sh
exec /home/mykel/.local/bin/yt-dlp --cookies-from-browser firefox "$@"
EOF
chmod +x "$E2E/bin/yt-dlp"

cd "/run/media/mykel/New Volume1/Playground/Test/youtube-downloader"
PATH="$E2E/bin:$PATH" helper/ytd-helper --port 8756 \
  --config "$E2E/config/config.json" --data-dir "$E2E/data"
```

Helper health and state right after start:


```text
$ curl -s -i http://127.0.0.1:8756/api/health
HTTP/1.0 200 OK
Server: ytd-helper/0.1.0 Python/3.14.9
Date: Thu, 24 Dec 2026 05:39:29 GMT
Content-Type: application/json; charset=utf-8
Content-Length: 32

{"ok": true, "version": "0.1.0"}

$ python3 -c "import json;c=json.load(open('$E2E/config/config.json')); ..."
keys: ['codec', 'concurrency', 'container', 'cookies', 'output', 'playlist', 'port', 'postprocess', 'quality', 'subtitles', 'token']
token_len: 32 port: 8756 concurrency: 2

$ ss -ltn | grep 8756
LISTEN 0      5     127.0.0.1:8756      0.0.0.0:*

$ cat "$E2E/logs/helper.log"
(empty)
```

## 1. Authentication — 401 without a token, 200 with it


```text
### A. 401 without token
$ curl -s -i http://127.0.0.1:8756/api/history
HTTP/1.0 401 Unauthorized
Server: ytd-helper/0.1.0 Python/3.14.9
Date: Thu, 24 Dec 2026 05:39:38 GMT
Content-Type: application/json; charset=utf-8
Content-Length: 77

{"error": {"code": "bad_token", "message": "missing or invalid X-YTD-Token"}}

$ curl -s -o /dev/null -w "%{http_code}\n" -X POST http://127.0.0.1:8756/api/jobs -H "Content-Type: application/json" -d "{\"url\":\"https://www.youtube.com/watch?v=jNQXAC9IVRw\"}"
401

$ curl -s -i http://127.0.0.1:8756/api/settings -H "X-YTD-Token: wrong-token"
HTTP/1.0 401 Unauthorized
Server: ytd-helper/0.1.0 Python/3.14.9
Date: Thu, 24 Dec 2026 05:39:38 GMT
Content-Type: application/json; charset=utf-8
Content-Length: 77

{"error": {"code": "bad_token", "message": "missing or invalid X-YTD-Token"}}

### B. 200 with token
$ curl -s -i http://127.0.0.1:8756/api/settings -H "X-YTD-Token: $TOKEN"
HTTP/1.0 200 OK
Server: ytd-helper/0.1.0 Python/3.14.9
Date: Thu, 24 Dec 2026 05:39:38 GMT
Content-Type: application/json; charset=utf-8
Content-Length: 487

{"port": 8756, "concurrency": 2, "output": {"dir": "~/Downloads", "subfolder": "none", "template": "%(title)s [%(id)s].%(ext)s", "restrict_filenames": false}, "quality": "best", "codec": "compatible", "container": "mp4", "subtitles": {"langs": [], "auto": false, "mode": "none", "sidecar_format": "srt"}, "playlist": {"mode": "all", "range": ""}, "cookies": {"browser": "none"}, "postprocess": {"embed_thumbnail": true, "add_metadata": true}, "token": "<TOKEN>"}
```

CORS check: `curl -s -D - -o /dev/null http://127.0.0.1:8756/api/health | grep -i access-control`
printed nothing — no `Access-Control-*` headers are sent.

## 2. Web UI HTTP surface


```text
### C. Web UI surface
$ curl -s -o /dev/null -w "%{http_code} %{content_type} %{size_download}\n" http://127.0.0.1:8756/
200 text/html; charset=utf-8 10997
$ curl -s -o /dev/null -w "%{http_code} %{content_type} %{size_download}\n" http://127.0.0.1:8756/app.js
200 text/javascript; charset=utf-8 27427
$ curl -s -o /dev/null -w "%{http_code} %{content_type} %{size_download}\n" http://127.0.0.1:8756/style.css
200 text/css; charset=utf-8 7084
$ curl -s http://127.0.0.1:8756/ | grep -o "window.YTD_TOKEN=[^;]*;" | sed "s/=\"[0-9a-f]\{32\}\"/=\"<token redacted>\"/"
window.YTD_TOKEN="<token redacted>";
$ curl -s http://127.0.0.1:8756/ | grep -o "data-tab=\"[a-z]*\"" | sort -u
data-tab="add"
data-tab="history"
data-tab="queue"
data-tab="settings"
$ curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8756/nope
404
$ curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:8756/api/probe?url=https://example.com/video" -H "X-YTD-Token: $TOKEN"
400
```

`GET /` is 10997 bytes (server-side token injection adds the 32-hex token to
`window.YTD_TOKEN`), `/app.js` 27427 bytes, `/style.css` 7084 bytes; unknown
paths 404; a non-YouTube URL on `/api/probe` is 400 `bad_request`. The token
value in the page is real and redacted here.

## 3. Probes — four fixtures

All four requests: `curl -s -H "X-YTD-Token: $TOKEN" --get --data-urlencode "url=<URL>" http://127.0.0.1:8756/api/probe`
(with `-w '\n%{http_code}\n'`). Raw response bodies are shown verbatim
(single-line JSON); key fields are summarized below each.


### 3.1 — https://www.youtube.com/watch?v=dQw4w9WgXcQ

```text
$ curl -s -w '\n%{http_code}\n' -H "X-YTD-Token: $TOKEN" --get --data-urlencode "url=https://www.youtube.com/watch?v=dQw4w9WgXcQ" http://127.0.0.1:8756/api/probe
{"title": "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)", "duration": 213, "channel": "Rick Astley", "thumbnail": "https://i.ytimg.com/vi_webp/dQw4w9WgXcQ/maxresdefault.webp", "is_playlist": false, "entry_count": null, "qualities": [{"height": 2160, "label": "2160p", "ext": "webm", "vcodec": "vp9", "tbr": 13466.333}, {"height": 1440, "label": "1440p", "ext": "webm", "vcodec": "vp9", "tbr": 5674.177}, {"height": 1080, "label": "1080p", "ext": "mp4", "vcodec": "avc1.640028", "tbr": 3038.377}, {"height": 720, "label": "720p", "ext": "mp4", "vcodec": "avc1.4D401F", "tbr": 993.461}, {"height": 480, "label": "480p", "ext": "mp4", "vcodec": "avc1.4D401E", "tbr": 529.61}, {"height": 360, "label": "360p", "ext": "mp4", "vcodec": "avc1.42001E", "tbr": 444.226}, {"height": 240, "label": "240p", "ext": "mp4", "vcodec": "avc1.4D4015", "tbr": 161.852}, {"height": 144, "label": "144p", "ext": "mp4", "vcodec": "avc1.4D400C", "tbr": 77.286}], "audio_only": [{"ext": "webm", "abr": 46.234, "acodec": "opus"}, {"ext": "webm", "abr": 61.149, "acodec": "opus"}, {"ext": "m4a", "abr": 129.502, "acodec": "mp4a.40.2"}, {"ext": "webm", "abr": 128.93, "acodec": "opus"}], "subtitles": {"manual": [{"lang": "en", "name": "en"}, {"lang": "de-DE", "name": "de-DE"}, {"lang": "ja", "name": "ja"}, {"lang": "pt-BR", "name": "pt-BR"}, {"lang": "es-419", "name": "es-419"}], "auto": [{"lang": "ab", "name": "ab"}, {"lang": "aa", "name": "aa"}, {"lang": "af", "name": "af"}, {"lang": "ak", "name": "ak"}, {"lang": "sq", "name": "sq"}, {"lang": "am", "name": "am"}, {"lang": "ar", "name": "ar"}, {"lang": "hy", "name": "hy"}, {"lang": "as", "name": "as"}, {"lang": "ay", "name": "ay"}, {"lang": "az", "name": "az"}, {"lang": "bn", "name": "bn"}, {"lang": "ba", "name": "ba"}, {"lang": "eu", "name": "eu"}, {"lang": "be", "name": "be"}, {"lang": "bho", "name": "bho"}, {"lang": "bs", "name": "bs"}, {"lang": "br", "name": "br"}, {"lang": "bg", "name": "bg"}, {"lang": "my", "name": "my"}, {"lang": "ca", "name": "ca"}, {"lang": "ceb", "name": "ceb"}, {"lang": "zh-Hans", "name": "zh-Hans"}, {"lang": "zh-Hant", "name": "zh-Hant"}, {"lang": "co", "name": "co"}, {"lang": "hr", "name": "hr"}, {"lang": "cs", "name": "cs"}, {"lang": "da", "name": "da"}, {"lang": "dv", "name": "dv"}, {"lang": "nl", "name": "nl"}, {"lang": "dz", "name": "dz"}, {"lang": "en-orig", "name": "en-orig"}, {"lang": "en", "name": "en"}, {"lang": "eo", "name": "eo"}, {"lang": "et", "name": "et"}, {"lang": "ee", "name": "ee"}, {"lang": "fo", "name": "fo"}, {"lang": "fj", "name": "fj"}, {"lang": "fil", "name": "fil"}, {"lang": "fi", "name": "fi"}, {"lang": "fr", "name": "fr"}, {"lang": "gaa", "name": "gaa"}, {"lang": "gl", "name": "gl"}, {"lang": "lg", "name": "lg"}, {"lang": "ka", "name": "ka"}, {"lang": "de", "name": "de"}, {"lang": "el", "name": "el"}, {"lang": "gn", "name": "gn"}, {"lang": "gu", "name": "gu"}, {"lang": "ht", "name": "ht"}, {"lang": "ha", "name": "ha"}, {"lang": "haw", "name": "haw"}, {"lang": "iw", "name": "iw"}, {"lang": "hi", "name": "hi"}, {"lang": "hmn", "name": "hmn"}, {"lang": "hu", "name": "hu"}, {"lang": "is", "name": "is"}, {"lang": "ig", "name": "ig"}, {"lang": "id", "name": "id"}, {"lang": "iu", "name": "iu"}, {"lang": "ga", "name": "ga"}, {"lang": "it", "name": "it"}, {"lang": "ja", "name": "ja"}, {"lang": "jv", "name": "jv"}, {"lang": "kl", "name": "kl"}, {"lang": "kn", "name": "kn"}, {"lang": "kk", "name": "kk"}, {"lang": "kha", "name": "kha"}, {"lang": "km", "name": "km"}, {"lang": "rw", "name": "rw"}, {"lang": "ko", "name": "ko"}, {"lang": "kri", "name": "kri"}, {"lang": "ku", "name": "ku"}, {"lang": "ky", "name": "ky"}, {"lang": "lo", "name": "lo"}, {"lang": "la", "name": "la"}, {"lang": "lv", "name": "lv"}, {"lang": "ln", "name": "ln"}, {"lang": "lt", "name": "lt"}, {"lang": "lua", "name": "lua"}, {"lang": "luo", "name": "luo"}, {"lang": "lb", "name": "lb"}, {"lang": "mk", "name": "mk"}, {"lang": "mg", "name": "mg"}, {"lang": "ms", "name": "ms"}, {"lang": "ml", "name": "ml"}, {"lang": "mt", "name": "mt"}, {"lang": "gv", "name": "gv"}, {"lang": "mi", "name": "mi"}, {"lang": "mr", "name": "mr"}, {"lang": "mn", "name": "mn"}, {"lang": "mfe", "name": "mfe"}, {"lang": "ne", "name": "ne"}, {"lang": "new", "name": "new"}, {"lang": "nso", "name": "nso"}, {"lang": "no", "name": "no"}, {"lang": "ny", "name": "ny"}, {"lang": "oc", "name": "oc"}, {"lang": "or", "name": "or"}, {"lang": "om", "name": "om"}, {"lang": "os", "name": "os"}, {"lang": "pam", "name": "pam"}, {"lang": "ps", "name": "ps"}, {"lang": "fa", "name": "fa"}, {"lang": "pl", "name": "pl"}, {"lang": "pt", "name": "pt"}, {"lang": "pt-PT", "name": "pt-PT"}, {"lang": "pa", "name": "pa"}, {"lang": "qu", "name": "qu"}, {"lang": "ro", "name": "ro"}, {"lang": "rn", "name": "rn"}, {"lang": "ru", "name": "ru"}, {"lang": "sm", "name": "sm"}, {"lang": "sg", "name": "sg"}, {"lang": "sa", "name": "sa"}, {"lang": "gd", "name": "gd"}, {"lang": "sr", "name": "sr"}, {"lang": "crs", "name": "crs"}, {"lang": "sn", "name": "sn"}, {"lang": "sd", "name": "sd"}, {"lang": "si", "name": "si"}, {"lang": "sk", "name": "sk"}, {"lang": "sl", "name": "sl"}, {"lang": "so", "name": "so"}, {"lang": "st", "name": "st"}, {"lang": "es", "name": "es"}, {"lang": "su", "name": "su"}, {"lang": "sw", "name": "sw"}, {"lang": "ss", "name": "ss"}, {"lang": "sv", "name": "sv"}, {"lang": "tg", "name": "tg"}, {"lang": "ta", "name": "ta"}, {"lang": "tt", "name": "tt"}, {"lang": "te", "name": "te"}, {"lang": "th", "name": "th"}, {"lang": "bo", "name": "bo"}, {"lang": "ti", "name": "ti"}, {"lang": "to", "name": "to"}, {"lang": "ts", "name": "ts"}, {"lang": "tn", "name": "tn"}, {"lang": "tum", "name": "tum"}, {"lang": "tr", "name": "tr"}, {"lang": "tk", "name": "tk"}, {"lang": "uk", "name": "uk"}, {"lang": "ur", "name": "ur"}, {"lang": "ug", "name": "ug"}, {"lang": "uz", "name": "uz"}, {"lang": "ve", "name": "ve"}, {"lang": "vi", "name": "vi"}, {"lang": "war", "name": "war"}, {"lang": "cy", "name": "cy"}, {"lang": "fy", "name": "fy"}, {"lang": "wo", "name": "wo"}, {"lang": "xh", "name": "xh"}, {"lang": "yi", "name": "yi"}, {"lang": "yo", "name": "yo"}, {"lang": "zu", "name": "zu"}]}}
200
```

- HTTP 200; title: `Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)`; duration: 213; channel: `Rick Astley`
- is_playlist: `False`; entry_count: `None`
- qualities (height, ext, vcodec): `[(2160, 'webm', 'vp9'), (1440, 'webm', 'vp9'), (1080, 'mp4', 'avc1.640028'), (720, 'mp4', 'avc1.4D401F'), (480, 'mp4', 'avc1.4D401E'), (360, 'mp4', 'avc1.42001E'), (240, 'mp4', 'avc1.4D4015'), (144, 'mp4', 'avc1.4D400C')]`
- audio_only formats: 4; manual subtitles: `['en', 'de-DE', 'ja', 'pt-BR', 'es-419']`; auto-generated languages: 157
- Fixture (a): manual CC present; 720p ladder height present.

### 3.2 — https://www.youtube.com/watch?v=TwssnWvBqws

```text
$ curl -s -w '\n%{http_code}\n' -H "X-YTD-Token: $TOKEN" --get --data-urlencode "url=https://www.youtube.com/watch?v=TwssnWvBqws" http://127.0.0.1:8756/api/probe
{"title": "Borno 1", "duration": 3481, "channel": "\u09ac\u09be\u0982\u09b2\u09be\u09ac\u09bf\u09a6", "thumbnail": "https://i.ytimg.com/vi/TwssnWvBqws/maxresdefault.jpg", "is_playlist": false, "entry_count": null, "qualities": [{"height": 1080, "label": "1080p", "ext": "mp4", "vcodec": "avc1.640028", "tbr": 2193.093}, {"height": 720, "label": "720p", "ext": "mp4", "vcodec": "avc1.64001F", "tbr": 1135.972}, {"height": 480, "label": "480p", "ext": "mp4", "vcodec": "av01.0.04M.08", "tbr": 355.678}, {"height": 360, "label": "360p", "ext": "mp4", "vcodec": "avc1.42001E", "tbr": 373.415}, {"height": 240, "label": "240p", "ext": "mp4", "vcodec": "av01.0.00M.08", "tbr": 124.302}, {"height": 144, "label": "144p", "ext": "mp4", "vcodec": "avc1.4D400C", "tbr": 86.046}], "audio_only": [{"ext": "m4a", "abr": 129.472, "acodec": "mp4a.40.2"}, {"ext": "m4a", "abr": 129.473, "acodec": "mp4a.40.2"}, {"ext": "webm", "abr": 114.782, "acodec": "opus"}, {"ext": "webm", "abr": 110.299, "acodec": "opus"}], "subtitles": {"manual": [], "auto": [{"lang": "ab", "name": "ab"}, {"lang": "aa", "name": "aa"}, {"lang": "af", "name": "af"}, {"lang": "ak", "name": "ak"}, {"lang": "sq", "name": "sq"}, {"lang": "am", "name": "am"}, {"lang": "ar", "name": "ar"}, {"lang": "hy", "name": "hy"}, {"lang": "as", "name": "as"}, {"lang": "ay", "name": "ay"}, {"lang": "az", "name": "az"}, {"lang": "bn-orig", "name": "bn-orig"}, {"lang": "bn", "name": "bn"}, {"lang": "ba", "name": "ba"}, {"lang": "eu", "name": "eu"}, {"lang": "be", "name": "be"}, {"lang": "bho", "name": "bho"}, {"lang": "bs", "name": "bs"}, {"lang": "br", "name": "br"}, {"lang": "bg", "name": "bg"}, {"lang": "my", "name": "my"}, {"lang": "ca", "name": "ca"}, {"lang": "ceb", "name": "ceb"}, {"lang": "zh-Hans", "name": "zh-Hans"}, {"lang": "zh-Hant", "name": "zh-Hant"}, {"lang": "co", "name": "co"}, {"lang": "hr", "name": "hr"}, {"lang": "cs", "name": "cs"}, {"lang": "da", "name": "da"}, {"lang": "dv", "name": "dv"}, {"lang": "nl", "name": "nl"}, {"lang": "dz", "name": "dz"}, {"lang": "en", "name": "en"}, {"lang": "eo", "name": "eo"}, {"lang": "et", "name": "et"}, {"lang": "ee", "name": "ee"}, {"lang": "fo", "name": "fo"}, {"lang": "fj", "name": "fj"}, {"lang": "fil", "name": "fil"}, {"lang": "fi", "name": "fi"}, {"lang": "fr", "name": "fr"}, {"lang": "gaa", "name": "gaa"}, {"lang": "gl", "name": "gl"}, {"lang": "lg", "name": "lg"}, {"lang": "ka", "name": "ka"}, {"lang": "de", "name": "de"}, {"lang": "el", "name": "el"}, {"lang": "gn", "name": "gn"}, {"lang": "gu", "name": "gu"}, {"lang": "ht", "name": "ht"}, {"lang": "ha", "name": "ha"}, {"lang": "haw", "name": "haw"}, {"lang": "iw", "name": "iw"}, {"lang": "hi", "name": "hi"}, {"lang": "hmn", "name": "hmn"}, {"lang": "hu", "name": "hu"}, {"lang": "is", "name": "is"}, {"lang": "ig", "name": "ig"}, {"lang": "id", "name": "id"}, {"lang": "iu", "name": "iu"}, {"lang": "ga", "name": "ga"}, {"lang": "it", "name": "it"}, {"lang": "ja", "name": "ja"}, {"lang": "jv", "name": "jv"}, {"lang": "kl", "name": "kl"}, {"lang": "kn", "name": "kn"}, {"lang": "kk", "name": "kk"}, {"lang": "kha", "name": "kha"}, {"lang": "km", "name": "km"}, {"lang": "rw", "name": "rw"}, {"lang": "ko", "name": "ko"}, {"lang": "kri", "name": "kri"}, {"lang": "ku", "name": "ku"}, {"lang": "ky", "name": "ky"}, {"lang": "lo", "name": "lo"}, {"lang": "la", "name": "la"}, {"lang": "lv", "name": "lv"}, {"lang": "ln", "name": "ln"}, {"lang": "lt", "name": "lt"}, {"lang": "lua", "name": "lua"}, {"lang": "luo", "name": "luo"}, {"lang": "lb", "name": "lb"}, {"lang": "mk", "name": "mk"}, {"lang": "mg", "name": "mg"}, {"lang": "ms", "name": "ms"}, {"lang": "ml", "name": "ml"}, {"lang": "mt", "name": "mt"}, {"lang": "gv", "name": "gv"}, {"lang": "mi", "name": "mi"}, {"lang": "mr", "name": "mr"}, {"lang": "mn", "name": "mn"}, {"lang": "mfe", "name": "mfe"}, {"lang": "ne", "name": "ne"}, {"lang": "new", "name": "new"}, {"lang": "nso", "name": "nso"}, {"lang": "no", "name": "no"}, {"lang": "ny", "name": "ny"}, {"lang": "oc", "name": "oc"}, {"lang": "or", "name": "or"}, {"lang": "om", "name": "om"}, {"lang": "os", "name": "os"}, {"lang": "pam", "name": "pam"}, {"lang": "ps", "name": "ps"}, {"lang": "fa", "name": "fa"}, {"lang": "pl", "name": "pl"}, {"lang": "pt", "name": "pt"}, {"lang": "pt-PT", "name": "pt-PT"}, {"lang": "pa", "name": "pa"}, {"lang": "qu", "name": "qu"}, {"lang": "ro", "name": "ro"}, {"lang": "rn", "name": "rn"}, {"lang": "ru", "name": "ru"}, {"lang": "sm", "name": "sm"}, {"lang": "sg", "name": "sg"}, {"lang": "sa", "name": "sa"}, {"lang": "gd", "name": "gd"}, {"lang": "sr", "name": "sr"}, {"lang": "crs", "name": "crs"}, {"lang": "sn", "name": "sn"}, {"lang": "sd", "name": "sd"}, {"lang": "si", "name": "si"}, {"lang": "sk", "name": "sk"}, {"lang": "sl", "name": "sl"}, {"lang": "so", "name": "so"}, {"lang": "st", "name": "st"}, {"lang": "es", "name": "es"}, {"lang": "su", "name": "su"}, {"lang": "sw", "name": "sw"}, {"lang": "ss", "name": "ss"}, {"lang": "sv", "name": "sv"}, {"lang": "tg", "name": "tg"}, {"lang": "ta", "name": "ta"}, {"lang": "tt", "name": "tt"}, {"lang": "te", "name": "te"}, {"lang": "th", "name": "th"}, {"lang": "bo", "name": "bo"}, {"lang": "ti", "name": "ti"}, {"lang": "to", "name": "to"}, {"lang": "ts", "name": "ts"}, {"lang": "tn", "name": "tn"}, {"lang": "tum", "name": "tum"}, {"lang": "tr", "name": "tr"}, {"lang": "tk", "name": "tk"}, {"lang": "uk", "name": "uk"}, {"lang": "ur", "name": "ur"}, {"lang": "ug", "name": "ug"}, {"lang": "uz", "name": "uz"}, {"lang": "ve", "name": "ve"}, {"lang": "vi", "name": "vi"}, {"lang": "war", "name": "war"}, {"lang": "cy", "name": "cy"}, {"lang": "fy", "name": "fy"}, {"lang": "wo", "name": "wo"}, {"lang": "xh", "name": "xh"}, {"lang": "yi", "name": "yi"}, {"lang": "yo", "name": "yo"}, {"lang": "zu", "name": "zu"}, {"lang": "en-orig", "name": "en-orig"}]}}
200
```

- HTTP 200; title: `Borno 1`; duration: 3481; channel: `বাংলাবিদ`
- is_playlist: `False`; entry_count: `None`
- qualities (height, ext, vcodec): `[(1080, 'mp4', 'avc1.640028'), (720, 'mp4', 'avc1.64001F'), (480, 'mp4', 'av01.0.04M.08'), (360, 'mp4', 'avc1.42001E'), (240, 'mp4', 'av01.0.00M.08'), (144, 'mp4', 'avc1.4D400C')]`
- audio_only formats: 4; manual subtitles: `[]`; auto-generated languages: 158
- Fixture (b): manual subtitles `[]` (no uploaded CC); auto captions still exist, matching the no-subs case.

### 3.3 — https://www.youtube.com/playlist?list=PL590L5WQmH8dpP0RyH5pCfIaDEdt9nk7r

```text
$ curl -s -w '\n%{http_code}\n' -H "X-YTD-Token: $TOKEN" --get --data-urlencode "url=https://www.youtube.com/playlist?list=PL590L5WQmH8dpP0RyH5pCfIaDEdt9nk7r" http://127.0.0.1:8756/api/probe
{"title": "How Search Works", "duration": null, "channel": "Google", "thumbnail": "", "is_playlist": true, "entry_count": 10, "qualities": [], "audio_only": [], "subtitles": {"manual": [], "auto": []}}
200
```

- HTTP 200; title: `How Search Works`; duration: None; channel: `Google`
- is_playlist: `True`; entry_count: `10`
- qualities (height, ext, vcodec): `[]`
- audio_only formats: 0; manual subtitles: `[]`; auto-generated languages: 0
- Fixture (c): playlist detected with 10 entries.

### 3.4 — https://www.youtube.com/shorts/J38Yq85ZoyY

```text
$ curl -s -w '\n%{http_code}\n' -H "X-YTD-Token: $TOKEN" --get --data-urlencode "url=https://www.youtube.com/shorts/J38Yq85ZoyY" http://127.0.0.1:8756/api/probe
{"title": "Introducing YouTube Shorts", "duration": 41, "channel": "YouTube", "thumbnail": "https://i.ytimg.com/vi/J38Yq85ZoyY/hq2.jpg?sqp=-oaymwEoCOADEOgC8quKqQMcGADwAQH4Ac4FgAKACooCDAgAEAEYVCBIKHIwDw==&rs=AOn4CLD5gMNTRXWhyLEMpItIawcSPh9dIw", "is_playlist": false, "entry_count": null, "qualities": [{"height": 1280, "label": "1280p", "ext": "mp4", "vcodec": "avc1.4D401F", "tbr": 1367.261}, {"height": 1080, "label": "1080p", "ext": "webm", "vcodec": "vp9", "tbr": 704.764}, {"height": 854, "label": "854p", "ext": "webm", "vcodec": "vp9", "tbr": 695.534}, {"height": 640, "label": "640p", "ext": "mp4", "vcodec": "avc1.42001E", "tbr": 451.243}, {"height": 426, "label": "426p", "ext": "mp4", "vcodec": "avc1.4D4015", "tbr": 168.375}, {"height": 256, "label": "256p", "ext": "mp4", "vcodec": "avc1.4D400C", "tbr": 83.103}], "audio_only": [{"ext": "webm", "abr": 44.459, "acodec": "opus"}, {"ext": "webm", "abr": 58.061, "acodec": "opus"}, {"ext": "webm", "abr": 44.208, "acodec": "opus"}, {"ext": "webm", "abr": 57.722, "acodec": "opus"}, {"ext": "m4a", "abr": 129.639, "acodec": "mp4a.40.2"}, {"ext": "webm", "abr": 113.968, "acodec": "opus"}, {"ext": "m4a", "abr": 129.639, "acodec": "mp4a.40.2"}, {"ext": "webm", "abr": 113.311, "acodec": "opus"}], "subtitles": {"manual": [], "auto": []}}
200
```

- HTTP 200; title: `Introducing YouTube Shorts`; duration: 41; channel: `YouTube`
- is_playlist: `False`; entry_count: `None`
- qualities (height, ext, vcodec): `[(1280, 'mp4', 'avc1.4D401F'), (1080, 'webm', 'vp9'), (854, 'webm', 'vp9'), (640, 'mp4', 'avc1.42001E'), (426, 'mp4', 'avc1.4D4015'), (256, 'mp4', 'avc1.4D400C')]`
- audio_only formats: 8; manual subtitles: `[]`; auto-generated languages: 0
- Fixture (d): Shorts URL accepted and probed.

## 4. 720p-compatible download

Subtitles none, codec compatible, container mp4, playlist none, post-process
defaults (embed thumbnail + metadata). Job options/output dir in the body.


```text
POST /api/jobs body:
{"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "options": {"quality": "720", "codec": "compatible", "container": "mp4", "subtitles": {"langs": [], "auto": false, "mode": "none", "sidecar_format": "srt"}, "playlist": {"mode": "none", "range": ""}, "cookies": {"browser": "none"}, "output": {"dir": "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/720", "subfolder": "none", "template": "%(title)s [%(id)s].%(ext)s", "restrict_filenames": false}, "postprocess": {"embed_thumbnail": true, "add_metadata": true}}}

$ curl -s -X POST http://127.0.0.1:8756/api/jobs -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" -d "<body above>"
{"job_id": "9ff57b8f6dbf4eae88396b720c44cdcb"}
```

Polling `GET /api/history` until the job reached a terminal status (statuses are printed on change):

```text
  t=  0.0s status=probing progress=0.0
  t=  6.8s status=downloading progress=0.0
  t= 27.7s status=done progress=0.0
FINAL: {
  "id": "9ff57b8f6dbf4eae88396b720c44cdcb",
  "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  "title": "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)",
  "options": {
    "quality": "720",
    "codec": "compatible",
    "container": "mp4",
    "subtitles": {
      "langs": [],
      "auto": false,
      "mode": "none",
      "sidecar_format": "srt"
    },
    "playlist": {
      "mode": "none",
      "range": ""
    },
    "cookies": {
      "browser": "none"
    },
    "output": {
      "dir": "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/720",
      "subfolder": "none",
      "template": "%(title)s [%(id)s].%(ext)s",
      "restrict_filenames": false
    },
    "postprocess": {
      "embed_thumbnail": true,
      "add_metadata": true
    }
  },
  "status": "done",
  "progress": 0.0,
  "speed": "",
  "eta": "",
  "downloaded": "",
  "total": "",
  "file_paths": [
    "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/720/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4"
  ],
  "file_size": 21466898,
  "duration": 213.0,
  "error": "",
  "created_at": 1798090873.995578,
  "updated_at": 1798090901.4282234
}
```

`ffprobe` of the resulting file:

```text
$ ls -l "<file>"
-rw-r--r--. 1 mykel mykel 21466898 Dec 24 11:41 /home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/720/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4

$ ffprobe -v error -show_entries stream=index,codec_type,codec_name,height,width -show_entries format=format_name,duration,size -of json "<file>"
{
    "programs": [

    ],
    "stream_groups": [

    ],
    "streams": [
        {
            "index": 0,
            "codec_name": "av1",
            "codec_type": "video",
            "width": 1280,
            "height": 720
        },
        {
            "index": 1,
            "codec_name": "aac",
            "codec_type": "audio"
        },
        {
            "index": 2,
            "codec_name": "png",
            "codec_type": "video",
            "width": 1280,
            "height": 720
        }
    ],
    "format": {
        "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
        "duration": "213.089524",
        "size": "21466898"
    }
}

$ ffprobe -v error -select_streams v:0 -show_entries stream=height -of default=nw=1:nk=1 "<file>"
720
$ ffprobe -v error -select_streams a -show_entries stream=index,codec_name -of csv=p=0 "<file>"
1,aac
```

Assertions: video stream `height: 720` (≤ 720 ✓), audio stream `aac`
present ✓, container `mov,mp4,…` ✓; the third video stream (`png`,
1280×720) is the embedded thumbnail (post-process ran). File size
21,466,898 bytes. (The “compatible” selector picks the highest-TBR MP4
video at ≤720p — here AV1 in MP4 — plus AAC/M4A audio, per the pinned
`format_selector`.)

## 5. Audio-only download

Fixture (e) `jNQXAC9IVRw` (19 s, tiny). `quality: audio`. `embed_thumbnail`
is set to `false` so the assertion tests stream selection, not cover art;
`add_metadata` stays true.


```text
POST /api/jobs body:
{"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "options": {"quality": "audio", "codec": "compatible", "container": "mp4", "subtitles": {"langs": [], "auto": false, "mode": "none", "sidecar_format": "srt"}, "playlist": {"mode": "none", "range": ""}, "cookies": {"browser": "none"}, "output": {"dir": "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/audio", "subfolder": "none", "template": "%(title)s [%(id)s].%(ext)s", "restrict_filenames": false}, "postprocess": {"embed_thumbnail": false, "add_metadata": true}}}

$ curl -s -X POST http://127.0.0.1:8756/api/jobs -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" -d "<body above>"
{"job_id": "04b2d7b470ef419c8451403ca8c39a03"}
```

```text
  t=  0.0s status=probing progress=0.0
  t=  6.0s status=downloading progress=0.0
  t= 13.7s status=done progress=0.0
FINAL: {
  "id": "04b2d7b470ef419c8451403ca8c39a03",
  "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
  "title": "Me at the zoo",
  "options": {
    "quality": "audio",
    "codec": "compatible",
    "container": "mp4",
    "subtitles": {
      "langs": [],
      "auto": false,
      "mode": "none",
      "sidecar_format": "srt"
    },
    "playlist": {
      "mode": "none",
      "range": ""
    },
    "cookies": {
      "browser": "none"
    },
    "output": {
      "dir": "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/audio",
      "subfolder": "none",
      "template": "%(title)s [%(id)s].%(ext)s",
      "restrict_filenames": false
    },
    "postprocess": {
      "embed_thumbnail": false,
      "add_metadata": true
    }
  },
  "status": "done",
  "progress": 0.0,
  "speed": "",
  "eta": "",
  "downloaded": "",
  "total": "",
  "file_paths": [
    "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/audio/Me at the zoo [jNQXAC9IVRw].webm"
  ],
  "file_size": 253355,
  "duration": 19.0,
  "error": "",
  "created_at": 1798090915.2525988,
  "updated_at": 1798090928.7372017
}
```

`ffprobe` of the resulting file:

```text
$ ls -l "<file>"
-rw-r--r--. 1 mykel mykel 253355 Dec 24 11:42 /home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/audio/Me at the zoo [jNQXAC9IVRw].webm

$ ffprobe -v error -show_entries stream=index,codec_type,codec_name -show_entries format=format_name,duration,size -of json "<file>"
{
    "programs": [

    ],
    "stream_groups": [

    ],
    "streams": [
        {
            "index": 0,
            "codec_name": "opus",
            "codec_type": "audio"
        }
    ],
    "format": {
        "format_name": "matroska,webm",
        "duration": "19.021000",
        "size": "253355"
    }
}

$ ffprobe -v error -select_streams v -show_entries stream=index -of csv=p=0 "<file>" | wc -l
0
```

Assertion: only one stream, `codec_type: audio` (opus) — **no video stream**
(`-select_streams v` count = 0 ✓). yt-dlp chose the best audio-only format
(webm/opus) and left it un-remuxed, so the file is `.webm` even though the
container option says mp4 (container applies only to merges).

## 6. Sidecar subtitles

`dQw4w9WgXcQ` at 360p with `subtitles: {langs: ["en"], auto: false, mode:
"sidecar", sidecar_format: "srt"}`. Manual English CC exists for this video.


```text
POST /api/jobs body:
{"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "options": {"quality": "360", "codec": "compatible", "container": "mp4", "subtitles": {"langs": ["en"], "auto": false, "mode": "sidecar", "sidecar_format": "srt"}, "playlist": {"mode": "none", "range": ""}, "cookies": {"browser": "none"}, "output": {"dir": "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/subs", "subfolder": "none", "template": "%(title)s [%(id)s].%(ext)s", "restrict_filenames": false}, "postprocess": {"embed_thumbnail": false, "add_metadata": true}}}

$ curl -s -X POST http://127.0.0.1:8756/api/jobs -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" -d "<body above>"
{"job_id": "96ff7425aa574d6a8b83961263bb2d6a"}
```

```text
  t=  0.0s status=probing progress=0.0
  t=  7.2s status=downloading progress=0.0
  t= 22.5s status=done progress=0.0
FINAL: {
  "id": "96ff7425aa574d6a8b83961263bb2d6a",
  "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  "title": "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)",
  "options": {
    "quality": "360",
    "codec": "compatible",
    "container": "mp4",
    "subtitles": {
      "langs": [
        "en"
      ],
      "auto": false,
      "mode": "sidecar",
      "sidecar_format": "srt"
    },
    "playlist": {
      "mode": "none",
      "range": ""
    },
    "cookies": {
      "browser": "none"
    },
    "output": {
      "dir": "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/subs",
      "subfolder": "none",
      "template": "%(title)s [%(id)s].%(ext)s",
      "restrict_filenames": false
    },
    "postprocess": {
      "embed_thumbnail": false,
      "add_metadata": true
    }
  },
  "status": "done",
  "progress": 0.0,
  "speed": "",
  "eta": "",
  "downloaded": "",
  "total": "",
  "file_paths": [
    "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/subs/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4"
  ],
  "file_size": 9179999,
  "duration": 213.0,
  "error": "",
  "created_at": 1798090940.34371,
  "updated_at": 1798090962.8648703
}
```

Files written:

```text
total 8976
drwxr-xr-x. 1 mykel mykel     350 Dec 24 11:42 .
drwxr-xr-x. 1 mykel mykel      24 Dec 24 11:42 ..
-rw-r--r--. 1 mykel mykel    4401 Dec 24 11:42 Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].en.srt
-rw-r--r--. 1 mykel mykel 9179999 Dec 24 11:42 Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4
```

```text
$ find "<out/subs>" -name "*.srt" -printf "%f  %s bytes\n"
Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].en.srt  4401 bytes

$ head -n 8 "<srt>"
1
00:00:01,360 --> 00:00:03,040
[♪♪♪]

2
00:00:18,640 --> 00:00:21,880
♪ We're no strangers to love ♪


$ grep -c "^[0-9][0-9]*$" "<srt>"
61
```

Assertion: `…[dQw4w9WgXcQ].en.srt` exists next to the video, is non-empty
(4401 bytes, 61 subtitle cues, readable SRT with timestamps) and carries the
requested language code `en` in its filename ✓. The job's `file_paths` lists
only the media file — sidecar files are not recorded in `file_paths`.

## 7. Cancel mid-download

Submitted `TwssnWvBqws` at 1080p (large, 58 min) and cancelled as soon as the
job reached `downloading`.


```text
POST /api/jobs body:
{"url": "https://www.youtube.com/watch?v=TwssnWvBqws", "options": {"quality": "1080", "codec": "compatible", "container": "mp4", "subtitles": {"langs": [], "auto": false, "mode": "none", "sidecar_format": "srt"}, "playlist": {"mode": "none", "range": ""}, "cookies": {"browser": "none"}, "output": {"dir": "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/out/cancel", "subfolder": "none", "template": "%(title)s [%(id)s].%(ext)s", "restrict_filenames": false}, "postprocess": {"embed_thumbnail": false, "add_metadata": false}}}

$ curl -s -X POST http://127.0.0.1:8756/api/jobs -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" -d "<body above>"
{"job_id": "5d773fe638094b82b2ce935efa929bbc"}
```

Polling until `downloading` was observed:

```text
t=  0.0s status=probing progress=0.0
t=  0.3s status=probing progress=0.0
t=  0.6s status=probing progress=0.0
t=  0.9s status=probing progress=0.0
t=  1.2s status=probing progress=0.0
t=  1.5s status=probing progress=0.0
t=  1.8s status=probing progress=0.0
t=  2.1s status=probing progress=0.0
t=  2.4s status=probing progress=0.0
t=  2.7s status=probing progress=0.0
t=  3.0s status=probing progress=0.0
t=  3.3s status=probing progress=0.0
t=  3.6s status=probing progress=0.0
t=  3.9s status=probing progress=0.0
t=  4.2s status=probing progress=0.0
t=  4.5s status=probing progress=0.0
t=  4.8s status=probing progress=0.0
t=  5.1s status=probing progress=0.0
t=  5.4s status=probing progress=0.0
t=  5.7s status=probing progress=0.0
t=  6.0s status=probing progress=0.0
t=  6.3s status=probing progress=0.0
t=  6.7s status=probing progress=0.0
t=  7.0s status=probing progress=0.0
t=  7.3s status=probing progress=0.0
t=  7.6s status=downloading progress=0.0
```

```text
$ curl -s -X POST "http://127.0.0.1:8756/api/jobs/$JOB_ID/cancel" -H "X-YTD-Token: $TOKEN"
{"cancelled": true}

$ curl -s "http://127.0.0.1:8756/api/jobs" -H "X-YTD-Token: $TOKEN"
{"jobs": []}

$ python3 -c "...GET /api/history, print job status/error/progress..."
id: '5d773fe638094b82b2ce935efa929bbc'
title: 'Borno 1'
status: 'cancelled'
error: ''
progress: 0.0
file_paths: []

$ ps -eo pid,args | grep yt-dlp | grep -v grep | grep -v "bash -c" || echo "(no yt-dlp processes)"
(no yt-dlp processes)

$ ls -la "<out/cancel>"
total 0
drwxr-xr-x. 1 mykel mykel  0 Dec 24 11:43 .
drwxr-xr-x. 1 mykel mykel 36 Dec 24 11:43 ..
```

Assertion: cancel response `{"cancelled": true}`; the job's History row is
`status: 'cancelled'`, the active queue (`GET /api/jobs`) is empty, no yt-dlp
process remains, and the output dir is empty (the partial file was removed
by yt-dlp's cleanup on SIGTERM) ✓.

## 8. Orphan recovery

Stopped the helper with SIGTERM, seeded a `downloading` row into the same
SQLite store via `sqlite3`, then restarted the helper with the same
config/data dirs.


```text
$ python3 -c "
import sqlite3, time
conn = sqlite3.connect('$E2E/data/history.sqlite')
now = time.time()
conn.execute("""INSERT INTO jobs (id, url, title, options, status, progress, speed, eta,
                downloaded, total, file_paths, file_size, duration, error, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 0, '', '', '', '', '[]', 0, NULL, '', ?, ?)""",
             ('orphan-e2e-0001', 'https://www.youtube.com/watch?v=jNQXAC9IVRw',
              'Seeded orphan row', '{}', 'downloading', now, now))
conn.commit()
print(conn.execute(\"SELECT id, status, error FROM jobs WHERE id='orphan-e2e-0001'\").fetchone())
"
seeded row: ('orphan-e2e-0001', 'downloading', '')

```

Helper stopped (`kill -TERM <pid>` → exited; port 8756 free), then restarted:

```text
$ PATH="$E2E/bin:$PATH" helper/ytd-helper --port 8756 --config "$E2E/config/config.json" --data-dir "$E2E/data"
(background; helper2.log empty)
```

```text
### Orphan recovery: helper restarted after seeding a 'downloading' row
$ python3 -c "(sqlite3: INSERT job orphan-e2e-0001 with status=downloading)"
seeded row: ('orphan-e2e-0001', 'downloading', '')

$ curl -s http://127.0.0.1:8756/api/health
{"ok": true, "version": "0.1.0"}

$ curl -s "http://127.0.0.1:8756/api/history?limit=200" -H "X-YTD-Token: $TOKEN" | python3 -c "...find orphan-e2e-0001..."
id: 'orphan-e2e-0001'
title: 'Seeded orphan row'
status: 'error'
error: 'helper restarted mid-job'

$ curl -s "http://127.0.0.1:8756/api/jobs" -H "X-YTD-Token: $TOKEN"
{"jobs": []}
```

Assertion: after the restart the seeded row is `status: 'error'` with
`error: 'helper restarted mid-job'`, and it is no longer listed in the active
queue ✓.

## 9. Queue ordering — 3 jobs, concurrency 2

Settings concurrency is 2. Three large jobs were submitted back-to-back
(1080p `dQw4w9WgXcQ`, 720p `M7lc1UVf-VE`, 720p `TwssnWvBqws`), then
`GET /api/jobs` was sampled every ~0.7 s; the script printed each snapshot,
tracked the maximum number of `downloading` jobs, printed a raw peak snapshot,
then cancelled all three to save bandwidth.


```text
settings concurrency: 2
submitted q1: job_id=9d61a012efab4cfb98472a70f61f03f9 (quality=1080, url=https://www.youtube.com/watch?v=dQw4w9WgXcQ)
submitted q2: job_id=81b7c056fdca42b885ac0b03897c23c9 (quality=720, url=https://www.youtube.com/watch?v=M7lc1UVf-VE)
submitted q3: job_id=735fa425c56d482d9eaad06f5a27dddd (quality=720, url=https://www.youtube.com/watch?v=TwssnWvBqws)
t= 0.0s snapshot=['queued', 'queued', 'queued'] counts={'queued': 3}
t= 0.7s snapshot=['queued', 'probing', 'probing'] counts={'queued': 1, 'probing': 2}
t= 1.4s snapshot=['queued', 'probing', 'probing'] counts={'queued': 1, 'probing': 2}
t= 2.1s snapshot=['queued', 'probing', 'probing'] counts={'queued': 1, 'probing': 2}
t= 2.8s snapshot=['queued', 'probing', 'probing'] counts={'queued': 1, 'probing': 2}
t= 3.5s snapshot=['queued', 'probing', 'probing'] counts={'queued': 1, 'probing': 2}
t= 4.2s snapshot=['queued', 'probing', 'probing'] counts={'queued': 1, 'probing': 2}
t= 4.9s snapshot=['queued', 'probing', 'probing'] counts={'queued': 1, 'probing': 2}
t= 5.6s snapshot=['queued', 'probing', 'probing'] counts={'queued': 1, 'probing': 2}
t= 6.3s snapshot=['queued', 'downloading', 'probing'] counts={'queued': 1, 'downloading': 1, 'probing': 1}
t= 7.0s snapshot=['queued', 'downloading', 'probing'] counts={'queued': 1, 'downloading': 1, 'probing': 1}
t= 7.7s snapshot=['queued', 'downloading', 'probing'] counts={'queued': 1, 'downloading': 1, 'probing': 1}
t= 8.4s snapshot=['queued', 'downloading', 'probing'] counts={'queued': 1, 'downloading': 1, 'probing': 1}
t= 9.1s snapshot=['queued', 'downloading', 'downloading'] counts={'queued': 1, 'downloading': 2}
t= 9.8s snapshot=['queued', 'downloading', 'downloading'] counts={'queued': 1, 'downloading': 2}
t=10.5s snapshot=['queued', 'downloading', 'downloading'] counts={'queued': 1, 'downloading': 2}
t=11.2s snapshot=['queued', 'downloading', 'downloading'] counts={'queued': 1, 'downloading': 2}
t=11.9s snapshot=['queued', 'downloading', 'downloading'] counts={'queued': 1, 'downloading': 2}
t=12.6s snapshot=['queued', 'downloading', 'downloading'] counts={'queued': 1, 'downloading': 2}

max simultaneous downloading: 2
max simultaneous running (probing+downloading+postprocessing): 2
saw two downloading with a third queued: True

RAW GET /api/jobs snapshot at peak:
{
  "jobs": [
    {
      "id": "735fa425c56d482d9eaad06f5a27dddd",
      "status": "queued",
      "title": "",
      "progress": 0.0
    },
    {
      "id": "81b7c056fdca42b885ac0b03897c23c9",
      "status": "downloading",
      "title": "YouTube Developers Live: Embedded Web Player Customization",
      "progress": 0.0
    },
    {
      "id": "9d61a012efab4cfb98472a70f61f03f9",
      "status": "downloading",
      "title": "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)",
      "progress": 0.0
    }
  ]
}

cancelling all queued/active jobs
cancel 9d61a012efab4cfb98472a70f61f03f9 -> {'cancelled': True}
cancel 81b7c056fdca42b885ac0b03897c23c9 -> {'cancelled': True}
cancel 735fa425c56d482d9eaad06f5a27dddd -> {'cancelled': True}
active after cancel: []
history statuses for the 3 jobs: {'735fa425c56d482d9eaad06f5a27dddd': 'cancelled', '81b7c056fdca42b885ac0b03897c23c9': 'cancelled', '9d61a012efab4cfb98472a70f61f03f9': 'cancelled'}
```

Assertion: `max simultaneous downloading: 2`; the third job stayed `queued`
throughout; `max simultaneous running (probing+downloading+postprocessing):
2`; all three jobs cancelled cleanly at the end ✓.

## 10. Settings round-trip


```text
### Settings round-trip (authed)
$ curl -s -X PUT http://127.0.0.1:8756/api/settings -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" -d "{\"concurrency\": 3}"
{"ok": true}
$ curl -s http://127.0.0.1:8756/api/settings -H "X-YTD-Token: $TOKEN" | python3 -c "import json,sys; print(json.load(sys.stdin)[\"concurrency\"])"
3
$ curl -s -X PUT http://127.0.0.1:8756/api/settings -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" -d "{\"concurrency\": 2}"
{"ok": true}
$ curl -s http://127.0.0.1:8756/api/settings -H "X-YTD-Token: $TOKEN" | python3 -c "import json,sys; print(json.load(sys.stdin)[\"concurrency\"])"
2

$ curl -s -X PUT http://127.0.0.1:8756/api/settings -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" -d "{\"bogus\": 1}"
{"error": {"code": "bad_request", "message": "unknown setting(s): bogus"}}
```

## 11. History after the run (SQLite)


```text
('9ff57b8f6dbf4eae88396b720c44cdcb', 'done', 'Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)', '', 21466898)
('04b2d7b470ef419c8451403ca8c39a03', 'done', 'Me at the zoo', '', 253355)
('96ff7425aa574d6a8b83961263bb2d6a', 'done', 'Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)', '', 9179999)
('5d773fe638094b82b2ce935efa929bbc', 'cancelled', 'Borno 1', '', 0)
('orphan-e2e-0001', 'error', 'Seeded orphan row', 'helper restarted mid-job', 0)
('9d61a012efab4cfb98472a70f61f03f9', 'cancelled', 'Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)', '', 0)
('81b7c056fdca42b885ac0b03897c23c9', 'cancelled', 'YouTube Developers Live: Embedded Web Player Customization', '', 0)
('735fa425c56d482d9eaad06f5a27dddd', 'cancelled', '', '', 0)
```

## 12. Existing automated suites (no code changed by this task; re-run as a baseline)


Python (`cd helper && python3 -m unittest discover -s tests -v`) — tail:

```text
test_resolves_from_path (test_ytdlp_resolve.ResolveTest.test_resolves_from_path) ... ok

----------------------------------------------------------------------
Ran 150 tests in 8.600s

OK
```

Node (`node --test extension/tests/*.test.js`) — tail:

```text
ok 32 - UMD: defines the YTUrls global when module.exports is unavailable
  ---
  duration_ms: 1.490659
  type: 'test'
  ...
1..32
# tests 32
# suites 0
# pass 32
# fail 0
# cancelled 0
# skipped 0
# todo 0
# duration_ms 151.055784
```

Installer (`bash tests/test-install.sh`) — tail:

```text
ok - refuses data dir that is an ancestor of HOME
ok - ancestor dir preserved
ok - refuses non-directory target
ok - file preserved
test-install.sh: 52 passed, 0 failed
```

## Defects found during E2E — history and resolution

These were not required checks, but were observed while inspecting the queue
state of the real downloads at `ea969e6`. Both were reported as **product**
defects (no product code was changed in that docs task). They were fixed in
two commits: `6755ce6` (`fix: read yt-dlp progress from stdout; drain both
pipes concurrently (deadlock fix)`) and `9d122ff` (`fix: add --no-quiet after
--print so yt-dlp emits progress lines (D1 residual)`). Real-network re-checks
are recorded in the [first addendum](#post-fix-re-check-addendum--2026-12-24-head-6755ce6)
and the [final addendum](#final-post-fix-re-check-addendum--2026-12-24-head-9d122ff).
Summary: **both D1 and D2 are fixed in 0.1.0 and verified against real yt-dlp
in the shipped invocation.**

### D1 — Real yt-dlp writes progress and post-process lines to stdout, but the helper only reads stderr (original finding at `ea969e6`)

Evidence from the job runs above: every job's final record has
`"progress": 0.0`, `"speed": ""`, `"eta": ""`, `"downloaded": ""`,
`"total": ""` (see sections 4, 5, 6, 7), and no job ever entered
`postprocessing` — the 720p job that merged video+audio and embedded a
thumbnail went `probing → downloading → done` (section 4). The queue
snapshot in section 9 also shows `progress: 0.0` for two jobs that were
actively downloading.

Root cause: `JobRunner._stream()` iterates `proc.stderr` for
`[download] NN%` lines and `[Merger]`/`[EmbedSubtitle]`/`[Metadata]`/
`[Fixup]` markers, but real yt-dlp 2026.12.06 with `--newline` writes all of
those to **stdout**; stderr carries only errors. Direct probe (same binary,
same redirection the helper uses — stdout and stderr are pipes):


```text
### D1 evidence: where does real yt-dlp write progress/postprocess lines?

$ yt-dlp --newline -f "bestaudio/best" -P "$D" -o "%(title)s [%(id)s].%(ext)s" "https://www.youtube.com/watch?v=jNQXAC9IVRw" > stdout.txt 2> stderr.txt; echo "rc=$?"
rc=0

$ echo "stdout lines matching progress: $(grep -c "^\[download\]" stdout.txt)"; echo "stderr lines matching progress: $(grep -c "^\[download\]" stderr.txt)"
stdout lines matching progress: 10
stderr lines matching progress: 0

$ head -n 16 stdout.txt
Extracting cookies from firefox
Extracted 288 cookies from firefox
[youtube] Extracting URL: https://www.youtube.com/watch?v=jNQXAC9IVRw
[youtube] jNQXAC9IVRw: Downloading webpage
[youtube] jNQXAC9IVRw: Downloading tv downgraded client config
[youtube] jNQXAC9IVRw: Downloading player e03ac44d-tcl
[youtube] jNQXAC9IVRw: Downloading tv downgraded player API JSON
[youtube] [jsc:deno] Solving JS challenges using deno
[youtube] jNQXAC9IVRw: Downloading player e03ac44d-tv
[youtube] [jsc:deno] Solving JS challenges using deno
[info] jNQXAC9IVRw: Downloading 1 format(s): 251
[download] Destination: /home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/stream-probe.2cxT93/Me at the zoo [jNQXAC9IVRw].webm
[download]   0.4% of  246.27KiB at  Unknown B/s ETA Unknown
[download]   1.2% of  246.27KiB at  Unknown B/s ETA Unknown
[download]   2.8% of  246.27KiB at    6.28MiB/s ETA 00:00
[download]   6.1% of  246.27KiB at   10.40MiB/s ETA 00:00

$ wc -l stdout.txt stderr.txt
  21 /home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/stream-probe.2cxT93/stdout.txt
   0 /home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/stream-probe.2cxT93/stderr.txt
  21 total

### markers probe: merge + embed-thumbnail + add-metadata on jNQXAC9IVRw
$ yt-dlp --newline -f "bestvideo[height<=240]+bestaudio/best" --merge-output-format mp4 --embed-thumbnail --add-metadata -P "$D2" -o "%(title)s [%(id)s].%(ext)s" URL > stdout2.txt 2> stderr2.txt; echo "rc=$?"
rc=0

$ grep -n "Merger\|EmbedThumbnail\|Metadata\|Fixup" stdout.txt || echo "(none)"
46:[Merger] Merging formats into "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/stream-probe2.HCUvr0/Me at the zoo [jNQXAC9IVRw].mp4"
49:[Metadata] Adding metadata to "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/stream-probe2.HCUvr0/Me at the zoo [jNQXAC9IVRw].mp4"
51:[EmbedThumbnail] mutagen: Adding thumbnail to "/home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/stream-probe2.HCUvr0/Me at the zoo [jNQXAC9IVRw].mp4"
$ grep -n "Merger\|EmbedThumbnail\|Metadata\|Fixup" stderr.txt || echo "(none)"
(none)

$ wc -l stdout.txt stderr.txt
  51 /home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/stream-probe2.HCUvr0/stdout.txt
   0 /home/mykel/.hermes/cache/scratch/task15-e2e.VKl7ht/stream-probe2.HCUvr0/stderr.txt
  51 total
```

(At `ea969e6` the repository's job-runner tests used a fake yt-dlp that
emitted progress on stderr, so the suite passed while real downloads showed
no progress. Commit `6755ce6` updated the fake to emit progress and
post-process markers on stdout like the real binary.)

User impact: the web UI Queue shows status but percentage/speed/ETA stay at
0/blank; the `postprocessing` state is never displayed; error surfacing still
works (yt-dlp writes `ERROR:` lines to stderr).

**Fix (commit `6755ce6`):** `JobRunner._consume_output()` now drains stdout
and stderr concurrently and parses `[download] NN%` lines plus the
post-process markers from **stdout** (non-progress stdout lines are returned
for `_collect_files()`); stderr is still read for the error candidate.
Regression tests added in `helper/tests/test_jobs.py`:
`test_progress_parsed_from_stdout` (progress > 0 observed via the snapshot,
final `progress == 100.0`) and `test_postprocess_marker_from_stdout` (a stdout
`[Merger]` marker moves the job to `postprocessing`). The fake `yt-dlp` in
the tests now writes progress to stdout like the real binary.

**Post-fix re-check at `6755ce6` (real yt-dlp 2026.12.06) — residual issue
found and fixed in `9d122ff`:** run A in the
[first addendum](#post-fix-re-check-addendum--2026-12-24-head-6755ce6) used
the shipped helper invocation at `6755ce6` and still observed `progress: 0.0`
in every `/api/jobs` and `/api/history` sample and no `postprocessing` state
(`probing → downloading → done`), even though the 360p job merged formats and
embedded a thumbnail (ffprobe shows the PNG thumbnail stream). Root cause of
the residual symptom: `JobRunner._run()` appends `--print after_move:filepath`
to the yt-dlp command, and yt-dlp documents `--print` as "Implies `--quiet`".
Quiet mode suppresses the `[download] NN%` progress lines and the
`[Merger]`/`[Metadata]`/`[EmbedThumbnail]` markers; the helper's exact
download command produced one stdout line (the final file path) and empty
stderr. Adding `--progress` restores only progress lines; adding `--no-quiet`
restores both progress and markers (raw comparison in the addendum). When the
same fixed `6755ce6` helper ran with an environment wrapper that appends
`--no-quiet` to download invocations (run B — not a product change), the Queue
API showed progress rising to `100.0` and the job passed through
`postprocessing` before `done`: the runner-side stdout parsing worked; the
shipped flags suppressed the output.

**Fix (commit `9d122ff`):** `JobRunner._run()` now appends `--no-quiet`
**after** `--print after_move:filepath` for download invocations (the `-J`
probe command is untouched, since it expects pure JSON). Regression test
`test_download_args_append_no_quiet_after_print` in `helper/tests/test_jobs.py`
checks the argument order and that the probe has no `--no-quiet`; the suite
count grew from 153 to 154 tests.

**Status: fixed in `9d122ff` and verified in the shipped invocation** by the
[final post-fix re-check](#final-post-fix-re-check-addendum--2026-12-24-head-9d122ff):
with the helper's own command (only the bot-check cookies wrapper on `PATH`,
no extra yt-dlp flags), `GET /api/jobs` showed progress rising
`0.6 → … → 100.0`, the job was observed in `postprocessing` for 7 samples
(`t=22.38–22.87 s`), and it reached `done` with the merged, metadata-tagged,
thumbnail-embedded file on disk (`ffprobe` identical to runs A/B).

### D2 — stdout is not drained until after the process exits → long downloads can deadlock (original finding at `ea969e6`; fixed in `6755ce6`)

`JobRunner._run()` spawns yt-dlp with `stdout=PIPE`, streams only stderr to
EOF, then calls `proc.wait()` and reads stdout afterwards
(`_collect_files`). Because D1's progress output goes to stdout, once the
bytes yt-dlp has written to stdout exceed the pipe buffer (64 KiB on Linux),
yt-dlp blocks on write forever, stderr never reaches EOF, and the worker
blocks forever in `_stream()` — the job hangs in `downloading` until
cancelled.

Reproduced with the real `JobRunner` + `Store` from `helper/ytd_helper` and a
scratch fake `yt-dlp` that replies to `-J` with the repo fixture and, for a
download, writes 2500 `[download] …%` lines (~87 KB) to **stdout** (exactly
how the real binary behaves) and then exits:


```text
t= 0.0s status=queued progress=0.0 file_paths=[]
t= 1.0s status=downloading progress=0.0 file_paths=[]
t= 2.0s status=downloading progress=0.0 file_paths=[]
t= 3.0s status=downloading progress=0.0 file_paths=[]
t= 4.0s status=downloading progress=0.0 file_paths=[]
t= 5.0s status=downloading progress=0.0 file_paths=[]
after 6s wait: downloading | stdout from fake was ~87500 bytes
after cancel: cancelled
observer note: status 'downloading' at 6s means the worker never saw EOF on stderr -> stdout pipe blocked the child
```

The job never left `downloading` after 6 s (the fake exits in milliseconds if
stdout is drained); cancelling killed the process group and the job became
`cancelled`. Note the 720p 21 MB download in section 4 completed — its stdout
stayed under the 64 KiB pipe buffer — which makes the failure intermittent
and size/speed dependent, and likely to hit long videos such as the 58-minute
course fixture.

**Fix (commit `6755ce6`):** `_consume_output()` starts a reader thread for
stdout and one for stderr immediately and joins both, so the child can never
block on a full stdout pipe while the worker waits for stderr EOF;
`_collect_files()` consumes the collected stdout lines instead of calling
`proc.stdout.read()` after `proc.wait()`. Regression test added in
`helper/tests/test_jobs.py`: `test_large_stdout_does_not_deadlock` — the fake
`yt-dlp` writes 5000 filler lines to stdout (well over the 64 KiB pipe
buffer) and the job must reach `done` with its file path. Post-fix suites at
`6755ce6`: `Ran 153 tests in 11.399s / OK`, Node `# tests 32 # pass 32 #
fail 0`, `test-install.sh: 52 passed, 0 failed`.

**Status: fixed in `6755ce6`** (unit regression test plus real re-check runs
that completed without hanging).

### Minor observations (not defects)

- `cli.py` accepts `--foreground` as a no-op ("always the case") — as designed.
- The design spec's security note about rejecting `..`/template escapes inside
  the configured output root was not enforced in `validate_options()` at the
  `ea969e6` state this report tested (only `output.dir` non-emptiness was
  validated; the template was passed to yt-dlp as-is). It was added later in
  the final-review fix `bca4c2e`: absolute or `..`-containing templates are
  rejected and `build_command` verifies (after `realpath`) that the template
  resolves inside the output root (see `CHANGELOG.md`).

## 13. Cleanup and teardown

```sh
$ kill -TERM 324801            # helper (second instance) -> exited
$ ss -ltn | grep 8756 || echo "port 8756 free"
port 8756 free
$ ps -eo pid,args | grep -E "ytd_helper|yt-dlp" | grep -v grep | grep -v 'bash -c'
(no helper/yt-dlp processes left)
$ du -sh "$E2E/out"
30M     .../task15-e2e.VKl7ht/out
$ python3 -c "import shutil; shutil.rmtree('$E2E/out')"
removed .../out (downloaded media fixture files)
```

- Both helper instances were stopped with SIGTERM; the port was verified free
  and no helper or yt-dlp process was left running.
- Downloaded media (30 MB: the 720p mp4, the 360p sidecar mp4, the audio file)
  was deleted; the logs and throwaway config/data dirs remain under
  `$HOME/.hermes/cache/scratch/task15-e2e.VKl7ht/` (idempotent scratch, safe
  to delete).
- No product code was modified by this task. The only repository changes are
  documentation files.

## Post-fix re-check addendum — 2026-12-24, HEAD `6755ce6`

Real-network re-check of D1/D2 against the fixed code, run after commit
`6755ce6` (`fix: read yt-dlp progress from stdout; drain both pipes
concurrently (deadlock fix)`). Environment: Fedora 45, python3 3.14.9,
yt-dlp 2026.12.06, ffmpeg 9.0.3. The helper was started from the repo as
`helper/ytd-helper --port 8756` with throwaway `--config`/`--data-dir` under
`$HOME/.hermes/cache/scratch/task15b-e2e.332158/`; `$SC` below is that scratch
directory. No product code or tests were changed by this re-check.

Environment workaround (NOT a product change): the same YouTube bot-check
wrapper as the main run was used for `PATH` (`$SC/bin/yt-dlp`):

```sh
#!/bin/sh
exec /home/mykel/.local/bin/yt-dlp --cookies-from-browser firefox "$@"
```

Job options in both runs: `quality: "360"`, `codec: "compatible"`,
`container: "mp4"`, subtitles/playlist none, cookies none, template
`%(title)s [%(id)s].%(ext)s`, post-process `embed_thumbnail: true` +
`add_metadata: true` (a 360p merge + metadata + thumbnail embed via ffmpeg is
expected, i.e. post-processing steps that should move the job to
`postprocessing`). URL: `https://www.youtube.com/watch?v=dQw4w9WgXcQ`
(213 s).

### Run A — shipped helper invocation (no extra yt-dlp flags)

```sh
$ SC=/home/mykel/.hermes/cache/scratch/task15b-e2e.332158
$ cd "/run/media/mykel/New Volume1/Playground/Test/youtube-downloader"
$ PATH="$SC/bin:$PATH" helper/ytd-helper --port 8756 \
    --config "$SC/config/config.json" --data-dir "$SC/data"

$ curl -s -X POST http://127.0.0.1:8756/api/jobs \
    -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" \
    -d @"$SC/job.json"
{"job_id": "108a1424fdcf4e1881254c6578179176"}
```

Polling `GET /api/history?limit=50` and `GET /api/jobs` every ~0.08 s
(verbatim from `$SC/poll_summary.txt`; every sample in `$SC/poll.ndjson`):

```text
samples=311 elapsed=25.73s
statuses_seen: ['probing', 'downloading', 'done']
downloading_samples=157 positive_progress_history_samples=0 positive_progress_active_jobs_samples=0
postprocessing_samples=0
```

Final job record (excerpt from the same output; job reached `done`, file
written):

```text
"status": "done",
"progress": 0.0,
"speed": "",
"eta": "",
"downloaded": "",
"total": "",
"file_paths": [
  "/home/mykel/.hermes/cache/scratch/task15b-e2e.332158/out/360/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4"
],
"file_size": 9547495,
"duration": 213.0,
"error": ""
```

`ffprobe` of the resulting file shows post-processing did run (embedded PNG
thumbnail stream), yet the job never entered `postprocessing`:

```text
$ ffprobe -v error -show_entries stream=index,codec_type,codec_name,height,width -show_entries format=format_name,duration,size -of json "$SC/out/360/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4"
{
    "programs": [

    ],
    "stream_groups": [

    ],
    "streams": [
        {
            "index": 0,
            "codec_name": "av1",
            "codec_type": "video",
            "width": 640,
            "height": 360
        },
        {
            "index": 1,
            "codec_name": "aac",
            "codec_type": "audio"
        },
        {
            "index": 2,
            "codec_name": "png",
            "codec_type": "video",
            "width": 1280,
            "height": 720
        }
    ],
    "format": {
        "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
        "duration": "213.089524",
        "size": "9547495"
    }
}
```

Root-cause probe — the exact download command shape the helper emits
(`JobRunner._run()` appends `--print after_move:filepath`), run manually with
real yt-dlp on the short fixture `jNQXAC9IVRw` (240p merge +
embed-thumbnail + add-metadata):

```sh
$ PATH="$SC/bin:$PATH" yt-dlp --newline --no-playlist \
    -f "bestvideo[height<=240][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=240]+bestaudio/best" \
    --merge-output-format mp4 -P "$SC/out/manual_pp" \
    --output "%(title)s [%(id)s].%(ext)s" --embed-thumbnail --add-metadata \
    --print after_move:filepath "https://www.youtube.com/watch?v=jNQXAC9IVRw" \
    > "$SC/manual_pp_stdout.txt" 2> "$SC/manual_pp_stderr.txt"; echo "rc=$?"
rc=0

$ wc -l "$SC/manual_pp_stdout.txt" "$SC/manual_pp_stderr.txt"
  1 /home/mykel/.hermes/cache/scratch/task15b-e2e.332158/manual_pp_stdout.txt
  0 /home/mykel/.hermes/cache/scratch/task15b-e2e.332158/manual_pp_stderr.txt

$ cat "$SC/manual_pp_stdout.txt"
/home/mykel/.hermes/cache/scratch/task15b-e2e.332158/out/manual_pp/Me at the zoo [jNQXAC9IVRw].mp4
```

`yt-dlp --help` documents `-O, --print [WHEN:]TEMPLATE ... Implies --quiet`.
Flag comparison on the same command, counting raw stdout lines (`$SC/mp_*.out`):

```text
flags added after --print             stdout lines  [download] lines  markers  stderr lines
(none — shipped invocation)               1              0              0         0
--progress                               20             19              0         0
--no-quiet                               53             21              3         0
```

The three `--no-quiet` markers were `[Merger] Merging formats into ...`,
`[Metadata] Adding metadata to ...` and `[EmbedThumbnail] mutagen: Adding
thumbnail to ...`. So `--print`'s implied `--quiet` — not stdout parsing —
is what hides progress and post-process markers from the helper as shipped.

### Run B — environment wrapper re-enabling output (`--no-quiet` for downloads)

To confirm the fixed runner against real yt-dlp output, the helper was
restarted with `$SC/bin_noquiet` first on `PATH`. Its wrapper is the same
cookies wrapper except that download invocations (anything without `-J`)
append `--no-quiet` after the helper's arguments:

```sh
#!/bin/sh
for a in "$@"; do
  if [ "$a" = "-J" ] || [ "$a" = "--dump-single-json" ]; then
    exec /home/mykel/.local/bin/yt-dlp --cookies-from-browser firefox "$@"
  fi
done
exec /home/mykel/.local/bin/yt-dlp --cookies-from-browser firefox "$@" --no-quiet
```

(Exempting `-J` is required because `-J` implies quiet JSON output for the
probe; appending `--no-quiet` there broke the probe with `yt-dlp -J returned
invalid JSON` — an environment-harness mistake, not a product issue.)

```sh
$ PATH="$SC/bin_noquiet:$PATH" helper/ytd-helper --port 8756 \
    --config "$SC/config/config.json" --data-dir "$SC/data"

$ curl -s -X POST http://127.0.0.1:8756/api/jobs \
    -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" \
    -d @"$SC/job3.json"
{"job_id": "dad7a4d7821d487b8858ef759e1ba5b0"}
```

Poll output (verbatim from `$SC/poll3_summary.txt`, ~0.08 s samples):

```text
samples=237 elapsed=19.62s
statuses_seen: ['probing', 'downloading', 'postprocessing', 'done']
downloading_samples=152 positive_progress_history_samples=15 positive_progress_active_jobs_samples=23
first 5 positive progress (history):
  t=17.7s progress=9.2 speed=8.34MiB/s eta=00:00 downloaded= total=5.42MiB
  t=17.78s progress=18.4 speed=8.46MiB/s eta=00:00 downloaded= total=5.42MiB
  t=17.86s progress=36.9 speed=8.51MiB/s eta=00:00 downloaded= total=5.42MiB
  t=17.95s progress=36.9 speed=8.51MiB/s eta=00:00 downloaded= total=5.42MiB
  t=18.03s progress=36.9 speed=8.51MiB/s eta=00:00 downloaded= total=5.42MiB
last 3 positive progress (history):
  t=18.7s progress=30.4 speed=8.97MiB/s eta=00:00 downloaded= total=3.29MiB
  t=18.78s progress=30.4 speed=8.97MiB/s eta=00:00 downloaded= total=3.29MiB
  t=18.87s progress=60.8 speed=8.50MiB/s eta=00:00 downloaded= total=3.29MiB
max progress (history): 100.0
first 5 positive progress (/api/jobs snapshot):
  t=17.7s status=downloading progress=9.2 speed=8.34MiB/s eta=00:00 downloaded= total=5.42MiB
  t=17.78s status=downloading progress=18.4 speed=8.46MiB/s eta=00:00 downloaded= total=5.42MiB
  t=17.86s status=downloading progress=36.9 speed=8.51MiB/s eta=00:00 downloaded= total=5.42MiB
  t=17.95s status=downloading progress=36.9 speed=8.51MiB/s eta=00:00 downloaded= total=5.42MiB
  t=18.03s status=downloading progress=36.9 speed=8.51MiB/s eta=00:00 downloaded= total=5.42MiB
max progress (/api/jobs): 100.0
postprocessing_samples=8
  t=18.96s status=postprocessing progress=100.0
  t=19.04s status=postprocessing progress=100.0
  t=19.12s status=postprocessing progress=100.0
  t=19.2s status=postprocessing progress=100.0
  t=19.28s status=postprocessing progress=100.0
last postprocessing sample: t=19.53s status=postprocessing progress=100.0
```

Raw `GET /api/jobs` response at the first positive-progress sample
(`$SC/evidence/active_positive_t17.7.json`, verbatim):

```json
{"jobs": [{"id": "dad7a4d7821d487b8858ef759e1ba5b0", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "title": "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)", "options": {"quality": "360", "codec": "compatible", "container": "mp4", "subtitles": {"langs": [], "auto": false, "mode": "none", "sidecar_format": "srt"}, "playlist": {"mode": "none", "range": ""}, "cookies": {"browser": "none"}, "output": {"dir": "/home/mykel/.hermes/cache/scratch/task15b-e2e.332158/out/360_noquiet2", "subfolder": "none", "template": "%(title)s [%(id)s].%(ext)s", "restrict_filenames": false}, "postprocess": {"embed_thumbnail": true, "add_metadata": true}}, "status": "downloading", "progress": 9.2, "speed": "8.34MiB/s", "eta": "00:00", "downloaded": "", "total": "5.42MiB", "file_paths": [], "file_size": 0, "duration": 213.0, "error": "", "created_at": 1798092412.3895533, "updated_at": 1798092430.1410384}]}
```

Raw `GET /api/history` entry at the first `postprocessing` sample
(`$SC/evidence/history_postprocessing_t18.96.json`, verbatim job entry):

```json
{
  "id": "dad7a4d7821d487b8858ef759e1ba5b0",
  "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  "title": "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)",
  "options": {
    "quality": "360",
    "codec": "compatible",
    "container": "mp4",
    "subtitles": {
      "langs": [],
      "auto": false,
      "mode": "none",
      "sidecar_format": "srt"
    },
    "playlist": {
      "mode": "none",
      "range": ""
    },
    "cookies": {
      "browser": "none"
    },
    "output": {
      "dir": "/home/mykel/.hermes/cache/scratch/task15b-e2e.332158/out/360_noquiet2",
      "subfolder": "none",
      "template": "%(title)s [%(id)s].%(ext)s",
      "restrict_filenames": false
    },
    "postprocess": {
      "embed_thumbnail": true,
      "add_metadata": true
    }
  },
  "status": "postprocessing",
  "progress": 100.0,
  "speed": "8.49MiB/s",
  "eta": "00:00",
  "downloaded": "",
  "total": "3.29MiB",
  "file_paths": [],
  "file_size": 0,
  "duration": 213.0,
  "error": "",
  "created_at": 1798092412.3895533,
  "updated_at": 1798092431.4036503
}
```

Final record of the run B job (excerpt from `$SC/poll3_summary.txt`):

```text
"status": "done",
"progress": 100.0,
"speed": "8.49MiB/s",
"eta": "00:00",
"downloaded": "",
"total": "3.29MiB",
"file_paths": [
  "/home/mykel/.hermes/cache/scratch/task15b-e2e.332158/out/360_noquiet2/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4"
],
"file_size": 9547495,
"duration": 213.0,
"error": ""
```

`ffprobe` of the run B file was identical to run A (video `av1` 640×360,
audio `aac`, embedded `png` thumbnail 1280×720; format `mov,mp4,m4a,3gp,3g2,mj2`;
duration `213.089524`; size `9547495`).

### Post-fix re-check outcome

- **D1 (at `6755ce6` — superseded by the final addendum):** the fixed runner
  parses real yt-dlp stdout correctly when yt-dlp emits the lines: run B
  showed progress `9.2 → … → 100.0` via `GET /api/jobs` and `GET /api/history`,
  8 samples in `postprocessing`, then `done` with the file present (`ffprobe`
  above). However, the shipped invocation (run A) still showed `progress: 0.0`
  and never entered `postprocessing` because `--print after_move:filepath`
  implies `--quiet`. That residual was fixed in `9d122ff` (append `--no-quiet`
  after `--print`) and verified by the
  [final re-check](#final-post-fix-re-check-addendum--2026-12-24-head-9d122ff).
- **D2:** no hang in either real download; the concurrent stdout/stderr drain
  and `test_large_stdout_does_not_deadlock` (5000 filler stdout lines) pass in
  the 153-test suite. **Fixed in `6755ce6`.**
- **Suites at `6755ce6`:** `python3 -W error -m unittest discover -s tests`
  → `Ran 153 tests in 11.399s / OK`; `node --test extension/tests/*.test.js`
  → `# tests 32 # pass 32 # fail 0`; `bash tests/test-install.sh` →
  `test-install.sh: 52 passed, 0 failed`.
- **Cleanup:** both helper instances were stopped with SIGTERM; port 8756 was
  verified free and no helper/yt-dlp processes were left; downloaded media
  under `$SC/out` was removed. Poll logs, probe captures and evidence JSON
  remain in `$SC` (scratch, safe to delete). No product code or tests were
  modified by this re-check.

## Final post-fix re-check addendum — 2026-12-24, HEAD `9d122ff`

Real-network re-check of the **shipped invocation** after commit `9d122ff`
(`fix: add --no-quiet after --print so yt-dlp emits progress lines (D1
residual)`), which completes the D1 fix. Environment: Fedora 45, python3
3.14.9, node v22.23.4, yt-dlp 2026.12.06, ffmpeg 9.0.3. Scratch dir
`$SC=/home/mykel/.hermes/cache/scratch/task15c-e2e`; `$SC` below is that
directory. No product code or tests were changed by this re-check.

Only the YouTube bot-check workaround was on `PATH` — it injects cookies and
**nothing else** (in particular no `--no-quiet`, no `--progress`; the helper
must emit progress itself):

```sh
# $SC/bin/yt-dlp
#!/bin/sh
exec /home/mykel/.local/bin/yt-dlp --cookies-from-browser firefox "$@"
```

Job body (`$SC/job3.json`): url `https://www.youtube.com/watch?v=dQw4w9WgXcQ`,
`quality: "360"`, `codec: "compatible"`, `container: "mp4"`, subtitles none,
playlist `none`, cookies `none`, postprocess `embed_thumbnail: true` +
`add_metadata: true`, output dir `$SC/out/360_r3`. (Merge + metadata +
thumbnail embed ⇒ post-processing steps that should move the job to the
`postprocessing` state.)

Helper start, health and submit (real commands and raw output):

```text
$ cd "/run/media/mykel/New Volume1/Playground/Test/youtube-downloader"
$ PATH="$SC/bin:$PATH" helper/ytd-helper --port 8756 \
    --config "$SC/config/config.json" --data-dir "$SC/data"

$ curl -s --max-time 2 http://127.0.0.1:8756/api/health
{"ok": true, "version": "0.1.0"}

$ curl -s -D - -X POST http://127.0.0.1:8756/api/jobs \
    -H "X-YTD-Token: $TOKEN" -H "Content-Type: application/json" \
    -d @"$SC/job3.json"
HTTP/1.0 201 Created
{"job_id": "09ee66acfe6e451586971409d2753ecb"}
```

Polling `GET /api/jobs` (active jobs only) and `GET /api/history?limit=50`
every ~0.08 s (verbatim from `$SC/poll_summary.txt`; every sample in
`$SC/evidence_run3.jsonl`):

```text
samples=280 elapsed=23.57s
statuses_seen: ['probing', 'downloading', 'postprocessing', 'done']
downloading_samples=189 positive_progress_history_samples=41 positive_progress_active_jobs_samples=41
postprocessing_samples=7
first 5 positive progress (GET /api/jobs snapshot while active):
  t=19.87s status=downloading progress=0.6 speed=1.07MiB/s eta=00:05 downloaded= total=5.42MiB
  t=19.95s status=downloading progress=4.6 speed=2.16MiB/s eta=00:02 downloaded= total=5.42MiB
  t=20.04s status=downloading progress=9.2 speed=3.01MiB/s eta=00:01 downloaded= total=5.42MiB
  t=20.12s status=downloading progress=9.2 speed=3.01MiB/s eta=00:01 downloaded= total=5.42MiB
  t=20.21s status=downloading progress=18.4 speed=3.48MiB/s eta=00:01 downloaded= total=5.42MiB
last 3 positive progress (GET /api/jobs snapshot while active):
  t=23.16s status=done progress=100.0 speed=4.08MiB/s eta=00:00 downloaded= total=3.29MiB
  t=23.36s status=done progress=100.0 speed=4.08MiB/s eta=00:00 downloaded= total=3.29MiB
  t=23.57s status=done progress=100.0 speed=4.08MiB/s eta=00:00 downloaded= total=3.29MiB
max progress (/api/jobs): 100.0
max progress (/api/history): 100.0
postprocessing samples:
  t=22.38s status=postprocessing hist_status=postprocessing progress=100.0 hist_progress=100.0
  t=22.46s status=postprocessing hist_status=postprocessing progress=100.0 hist_progress=100.0
  t=22.54s status=postprocessing hist_status=postprocessing progress=100.0 hist_progress=100.0
  t=22.62s status=postprocessing hist_status=postprocessing progress=100.0 hist_progress=100.0
  t=22.71s status=postprocessing hist_status=postprocessing progress=100.0 hist_progress=100.0
  t=22.79s status=postprocessing hist_status=postprocessing progress=100.0 hist_progress=100.0
  t=22.87s status=postprocessing hist_status=postprocessing progress=100.0 hist_progress=100.0
final job record (excerpt):
"id": "09ee66acfe6e451586971409d2753ecb",
"status": "done",
"progress": 100.0,
"speed": "4.08MiB/s",
"eta": "00:00",
"downloaded": "",
"total": "3.29MiB",
"file_paths": ["/home/mykel/.hermes/cache/scratch/task15c-e2e/out/360_r3/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4"],
"file_size": 9547495,
"duration": 213.0,
"error": "",
```

(The last three "positive progress" rows are the trailing samples taken
*after* `done` — once a job finishes it leaves `GET /api/jobs`, which only
lists active jobs, so the poller kept reading it from `/api/history`. Within
the `downloading` phase the observed sequence was `0.6 → 4.6 → 9.2 → 18.4 →
36.9 → 73.8 → 100.0` for the 5.42 MiB video stream, then `7.6 → 15.2 → 30.4 →
60.8` for the 3.29 MiB audio stream; `postprocessing` showed `100.0` once both
streams were in. Status transitions observed: `probing` from `t=0.0 s`,
`downloading` at `t=6.66 s`, `postprocessing` at `t=22.38 s`, `done` at
`t=22.95 s` — the whole job took 23.0 s.)

Raw `GET /api/history` entry for the finished job (excerpt from
`$SC/final_history.json`; `GET /api/jobs` was `{"jobs": []}` by then):

```json
{
  "id": "09ee66acfe6e451586971409d2753ecb",
  "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  "status": "done",
  "progress": 100.0,
  "speed": "4.08MiB/s",
  "eta": "00:00",
  "total": "3.29MiB",
  "file_paths": [
    "/home/mykel/.hermes/cache/scratch/task15c-e2e/out/360_r3/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4"
  ],
  "file_size": 9547495,
  "duration": 213.0,
  "error": ""
}
```

`ffprobe` of the resulting file (raw):

```text
$ ls -l ".../out/360_r3/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4"
-rw-r--r--. 1 mykel mykel 9547495 Dec 24 12:26 .../out/360_r3/Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster) [dQw4w9WgXcQ].mp4

$ ffprobe -v error -show_entries stream=index,codec_type,codec_name,height,width -show_entries format=format_name,duration,size -of json "<file>"
{
    "programs": [

    ],
    "stream_groups": [

    ],
    "streams": [
        {
            "index": 0,
            "codec_name": "av1",
            "codec_type": "video",
            "width": 640,
            "height": 360
        },
        {
            "index": 1,
            "codec_name": "aac",
            "codec_type": "audio"
        },
        {
            "index": 2,
            "codec_name": "png",
            "codec_type": "video",
            "width": 1280,
            "height": 720
        }
    ],
    "format": {
        "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
        "duration": "213.089524",
        "size": "9547495"
    }
}
```

The file is the merged 360p mp4 (video `av1` 640×360 + audio `aac`) with the
embedded `png` thumbnail 1280×720 — i.e. merge, metadata and thumbnail embed
actually ran, and this time the job was in `postprocessing` while they did.

### Final re-check outcome

- **D1: fixed in `9d122ff` and verified in the shipped invocation.** With the
  helper's own yt-dlp arguments (only the bot-check cookies wrapper on `PATH`;
  no extra `--no-quiet`/`--progress`), `GET /api/jobs` showed positive progress
  for 30 downloading samples and `100.0` for both `/api/jobs` and
  `/api/history`; `postprocessing` was observed for 7 consecutive samples
  (`t=22.38–22.87 s`); the job reached `done` at `t=22.95 s` with the file on
  disk and `ffprobe` matching runs A/B.
- **D2:** no hang; job completed in 23.0 s. Covered by
  `test_large_stdout_does_not_deadlock`.
- **Suites at `9d122ff`:** `python3 -W error -m unittest discover -s tests`
  → `Ran 154 tests in 11.936s / OK`; `node --test extension/tests/*.test.js`
  → `# tests 32 # pass 32 # fail 0`; `bash tests/test-install.sh` →
  `test-install.sh: 52 passed, 0 failed`.
- **Harness note (not a product issue):** the poller's first iteration read
  only `GET /api/jobs`; because that endpoint lists active jobs only, it spun
  after the job finished even though the job was `done` (`progress: 100.0` in
  `/api/history`). The poller was fixed to fall back to `/api/history` for
  terminal state; earlier attempts in the same scratch dir
  (`evidence_run1.jsonl`, `evidence_run2.jsonl`) showed the same progress and
  `postprocessing` behaviour.
- **Cleanup:** the helper was stopped with SIGTERM (`helper exited on
  SIGTERM`), port 8756 was verified free, no `ytd_helper`/`yt-dlp` processes
  were left, and the downloaded media under `$SC/out` (`360`, `360_r2`,
  `360_r3`) was removed. Logs, evidence and `ffprobe.json` remain in `$SC`
  (scratch, safe to delete). No product code or tests were modified by this
  re-check.
