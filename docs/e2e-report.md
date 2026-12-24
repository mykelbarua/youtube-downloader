# End-to-End Acceptance Report — v0.1.0

**Date:** 2026-12-24 (UTC+06)
**Commit under test:** `ea969e6` — `Merge branch 'feature/ytd-ext' into feature/ytd-helper` (branch `feature/ytd-helper`)
**Overall:** every required E2E assertion **passed**. Two real product defects
were additionally found while observing the queue (D1, D2 in
[Defects found during E2E](#defects-found-during-e2e)) — all required checks
still passed, but the release tag `v0.1.0` is intentionally deferred until
they are addressed.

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
| 15 | Queue progress / `postprocessing` updates with real yt-dlp | **FAIL — defect D1** |
| 16 | Long download with large stdout volume | **FAIL — defect D2 (hang reproduced)** |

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

## Defects found during E2E

These were not required checks, but were observed while inspecting the queue
state of the real downloads. They are **product** defects; per task rules no
product code was changed in this docs task — they are reported here as
concerns.

### D1 — Real yt-dlp writes progress and post-process lines to stdout, but the helper only reads stderr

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

(The repository's job-runner tests use a fake yt-dlp that emits progress on
stderr, so the suite passes while real downloads show no progress.)

User impact: the web UI Queue shows status but percentage/speed/ETA stay at
0/blank; the `postprocessing` state is never displayed; error surfacing still
works (yt-dlp writes `ERROR:` lines to stderr).

### D2 — stdout is not drained until after the process exits → long downloads can deadlock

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

### Minor observations (not defects)

- `cli.py` accepts `--foreground` as a no-op ("always the case") — as designed.
- The design spec's security note about rejecting `..`/template escapes inside
  the configured output root is not enforced in `validate_options()` (only
  `output.dir` non-emptiness is validated; the template is passed to yt-dlp
  as-is). The docs in this change do not claim such validation.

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

