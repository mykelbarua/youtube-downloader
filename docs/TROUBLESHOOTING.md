# Troubleshooting

Fixes for the problems you are most likely to hit with YTD Helper and the
browser extension. Commands assume the default paths; see "Where things live"
at the bottom.

---

## The helper exits with "Port 8756 already in use"

The message is:

```text
Port 8756 already in use — pass --port <other> or stop the other instance
```

Something else (usually another `ytd-helper`, or the installed systemd
service) is already listening on 8756.

- Stop the other instance, or
- start on another port:

  ```bash
  ytd-helper --port 8757                 # installed wrapper
  helper/ytd-helper --port 8757          # from the repo
  ```

  Then open `http://127.0.0.1:8757/` and update the extension's **Options →
  Helper URL** to match.

To see what holds the port: `ss -ltnp | grep 8756`.
If you installed the systemd user service, also check
`systemctl --user status ytd-helper.service`.

You can also change the port in the web UI **Settings → Port**, but a port
change only takes effect after you restart the helper. The same applies to a
**Concurrency** change — the worker pool is created at startup, so a new
concurrency also takes effect after a restart. **Parallel fragments** is
different: each new job carries the current value, so saving it applies to the
next download immediately (no restart).

---

## Requests fail with `403 bad_host`

The helper only answers requests whose `Host` header is a loopback name:
`127.0.0.1`, `localhost` or `[::1]` (optionally with `:port`). Anything else
— a LAN hostname, a reverse-proxy domain, a DNS-rebinding page — gets:

```json
{"error": {"code": "bad_host", "message": "Host header must be 127.0.0.1, localhost or [::1]"}}
```

This is deliberate hardening (it blocks DNS-rebinding pages from reading the
token injected into the web UI). Open the web UI as
`http://127.0.0.1:8756/` (or `http://localhost:8756/`) and set the
extension's **Helper URL** to one of the same loopback origins; the extension
Options page enforces the same rule.

---

## "python3 >= 3.9 is required" (Python too old or missing)

`install.sh` checks the Python version and prints distro hints, e.g.:

```text
error: python3 >= 3.9 is required (found 3.6)
YTD Helper needs Python 3.9 or newer. Install it with your package manager:
  Fedora:        sudo dnf install python3
  Debian/Ubuntu: sudo apt install python3
```

Install Python 3.9+ (`sudo dnf install python3`, `sudo apt install python3`,
or a newer Python via your preferred tool). The helper uses only the Python
standard library — there are no pip packages to install and no virtualenv
needed.

---

## yt-dlp broke after a YouTube change

Symptoms: probe or download fails with yt-dlp errors such as unsupported URL,
"Unable to extract", signature/player errors, or HTTP 403s from YouTube. The
job's error message in **History** shows yt-dlp's last error line, and the
probe API returns `422 {"error": {"code": "probe_failed", …}}`.

Fix: update yt-dlp.

```bash
bash install.sh --update-ytdlp     # re-downloads the managed standalone binary
# or simply re-run the installer, which re-resolves yt-dlp (and ffmpeg):
bash install.sh
```

`install.sh --update-ytdlp` refreshes `<data-dir>/bin/yt-dlp` and does
nothing else. **Important:** the helper's resolution order is `yt-dlp` on
`PATH` first, then `<data-dir>/bin/yt-dlp`. If you have a system/pip yt-dlp on
`PATH`, the helper uses that one — update it too (package manager or
`yt-dlp -U`), or remove it from `PATH` so the managed binary is used. The
`--update-ytdlp` action prints a note when a system yt-dlp exists.

### Environment hint: "Sign in to confirm you're not a bot"

YouTube sometimes bot-challenges the requesting IP address even for public
videos. yt-dlp reports something like:

```text
ERROR: [youtube] <id>: Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies for the authentication.
```

This is usually **IP reputation / YouTube-side**, not a YTD or yt-dlp bug. Two
things usually help:

- **Use cookies from a logged-in browser.** In the web UI set **Settings →
  Cookie browser → Firefox** — the Add tab probes with that saved cookie
  browser and the extension popup syncs the helper's Settings on open, so its
  initial probe uses it too. In the extension, you can also pick the cookie
  browser in the popup's **Advanced → Cookies from browser** before queuing;
  the stored default is only the fallback when the helper is unreachable.
  If the popup probe itself is bot-challenged, add the video in the web UI or
  probe via the API (below). This passes yt-dlp `--cookies-from-browser
  firefox` (or `chrome`, etc.) to both the probe (`yt-dlp -J`) and the
  download; a queued job's probe always uses that job's `cookies.browser`
  option.
- **Run the command by hand** with the same flag to confirm the diagnosis:

  ```bash
  yt-dlp --cookies-from-browser firefox -J "https://www.youtube.com/watch?v=<id>"
  ```

  The probe API accepts the same selector:
  `GET /api/probe?url=<url>&cookies=firefox` (with the `X-YTD-Token` header;
  invalid browser names return `400`). (For `-J` probes only,
  `--extractor-args "youtube:player_client=web_embedded"` is another
  workaround that sometimes works.)
- Waiting or switching networks (VPN/mobile hotspot) also clears it when the
  block is IP-based.

If it works manually with cookies but not from YTD, make sure a cookie browser
is set in **Settings** (web UI), **Options** (extension) or the job's
**Advanced** options — the product does not add cookies unless you select
one. Successful probe results are cached for about 10 minutes per URL and
cookie browser, so changing the cookie browser triggers a fresh probe.

---

## "ffmpeg not found" / merging or subtitle embedding fails

At startup the helper prints:

```text
ffmpeg not found — merging and subtitle embedding will be unavailable
```

ffmpeg is optional, but needed for: merging separate video+audio streams
(anything above low resolutions / most quality choices), converting sidecar
subtitles, embedding subtitles, embedding thumbnails and adding metadata.

Fixes:

- Install it from your distro:

  ```bash
  sudo dnf install ffmpeg          # Fedora
  sudo apt install ffmpeg          # Debian/Ubuntu
  ```

- Or re-run the installer and accept the static build offer (it downloads
  `ffmpeg` + `ffprobe` into `<data-dir>/bin/`; `amd64` and `arm64` supported;
  the URL is the vendor's current-release alias, not a version-pinned build):

  ```bash
  bash install.sh
  ```

Restart the helper after installing ffmpeg — binaries are resolved at
startup.

---

## Firefox: the extension disappeared after restarting Firefox

Temporary add-ons loaded through `about:debugging` are removed when Firefox
restarts. That is normal Firefox behaviour, not a bug.

Re-load it: `about:debugging#/runtime/this-firefox` → **Load Temporary Add-on…**
→ select `extension/manifest.json`. Your saved options (helper URL, token,
defaults) are stored in the extension's storage and are still there after the
reload. A signed/packaged install that survives restarts is future work.

---

## Cookies from Chrome fail while Chrome is running

yt-dlp cannot always read Chrome/Chromium's cookie database while the browser
is open — the browser holds a lock on its cookie SQLite file, so extraction
fails or returns stale/empty cookies.

Options:

- **Close Chrome/Chromium completely** and retry the job, or
- switch the job to Firefox cookies: **Add → Advanced → Cookies from browser →
  Firefox** (or **Settings → Cookie browser → Firefox**). Firefox's cookie
  store is normally readable while Firefox is running, and it only needs to be
  logged in to YouTube.
- Or run yt-dlp manually with `--cookies-from-browser firefox` / a copied
  `--cookies cookies.txt` file.

Remember to pick the browser profile that is actually logged in to YouTube.

---

## The helper won't start

Run it in the foreground to see the error directly:

```bash
ytd-helper --foreground                  # installed wrapper
helper/ytd-helper --foreground           # from the repo
```

(`--foreground` is accepted for clarity; the daemon always runs in the
foreground when started from a terminal.)

Common causes and messages:

- **Port in use** — see the first section (`--port <other>`).
- **`yt-dlp not found on PATH or in <data-dir>/bin; run install.sh to install
  it`** — install yt-dlp (`bash install.sh`, or your package manager).
- **Config/data permissions** — the helper needs to write
  `~/.config/ytd-helper/config.json` and `~/.local/share/ytd-helper/`.
- **Systemd service** — if you run the service, inspect its output:
  `systemctl --user status ytd-helper.service` and
  `journalctl --user -u ytd-helper.service -e`.

Check that it is alive with `curl -s http://127.0.0.1:8756/api/health`
(expects `{"ok": true, "version": "0.1.1"}`).

---

## The extension shows 401 / "Token rejected"

The extension and helper have mismatched tokens (or no token was saved).
The popup shows **"Token rejected — open options and re-paste it"**.

1. In the web UI (`http://127.0.0.1:8756/`): **Settings → API token → Copy**.
2. Extension **Options → Token**: paste it, click **Test connection**, then
   **Save**.
3. Make sure the Helper URL matches the port the helper is running on.

The token lives in `~/.config/ytd-helper/config.json`. It is regenerated if
that file is deleted, so re-copy after recreating your config.

---

## Downloads should go to an external drive

Set the destination in the web UI: **Settings → Download directory** (e.g.
`/run/media/mykel/New Volume1/Downloads`, or a `~/...` path) → **Save**. The
directory is created if it does not exist — and the configured directory (or
the default `~/Downloads/Video`) is also created automatically at helper
startup and before each job starts, so a fresh setup works without creating
it by hand. You can also set it per job in **Add → Advanced → Output
directory**, and the extension popup reads the saved Settings on open, so a
Download directory changed here is used for popup-started downloads too. A
job whose output directory cannot be created fails with
`cannot create output directory: …` (at startup the helper only prints a
warning and keeps running).

The configured output directory is the allowed destination root for
downloads: the helper does not restrict it to your home directory, so
mounts/external drives are legitimate locations. Output must stay inside that
root — a filename template that is absolute, contains `..` path segments, or
resolves outside the directory (for example through a pre-existing symlink) is
rejected with a validation error. (Reveal in the History tab only opens files
recorded in the helper's history database.)

If the drive is not mounted when a download starts, the directory will be
created on the underlying filesystem (often the root disk) — mount the drive
first, then queue the job.

---

## The quality dropdown only shows Best and some heights

By design. The probe may report other resolutions (e.g. 240p/144p on small
videos, or 1080p on a video whose ladder starts lower), but the web UI and
extension offer only **Best**, **Audio only**, and heights from the pinned
ladder `2160, 1440, 1080, 720, 480, 360` that the video actually has — the
helper's option model accepts only those values. **Best** covers the
lower-resolution formats (it picks the best available video+audio, whatever
the resolution).

If you specifically need a non-ladder height or custom format, download that
item by hand: run `yt-dlp` yourself and adjust the `-f` selector (e.g.
`-f "bestvideo[height<=240]+bestaudio/best"`). To get a starting command, the
extension's **Copy yt-dlp command** button copies one built from your saved
default options — it appears only in the popup's **"YTD helper is not
running"** panel (stop the helper, open the popup on a YouTube video page and
click it), not while the helper is running.

---

## Queue progress stays at 0% / post-processing status is not shown (fixed in 0.1.0)

This affected pre-release builds of the helper when running against real
yt-dlp (2026.12.06): the **Queue** tab showed job **status** correctly and
downloads finished, but percentage/speed/ETA stayed at 0 / blank and
post-processing jobs jumped straight from `downloading` to `done`.

It is **fixed in 0.1.0** (commits `6755ce6` and `9d122ff`):

- The job runner now reads yt-dlp's `[download] NN%` progress lines and
  `[Merger]` / `[Metadata]` / `[EmbedThumbnail]` markers from **stdout**,
  where real yt-dlp writes them (it previously read stderr).
- It drains stdout and stderr concurrently, so a long download whose output
  exceeds the pipe buffer can no longer hang in `downloading` (covered by the
  regression test `test_large_stdout_does_not_deadlock`).
- yt-dlp's `--print after_move:filepath` implies `--quiet`, which hides the
  progress and post-process lines; the helper now passes `--no-quiet` after
  `--print` for downloads (the `-J` probe is untouched), so the lines are
  emitted again.

The fix was verified on a real YouTube download in the shipped invocation:
progress rises to 100 %, the job is shown in `postprocessing` while yt-dlp
merges formats and embeds the thumbnail/metadata, and it finishes `done` — see
[`e2e-report.md`](e2e-report.md), "Final post-fix re-check addendum".

If you still see the progress bar stuck at 0 % in `ytd-helper` 0.1.0, check
`ytd-helper --version` and reinstall/update the helper. As a fallback, you can
copy a yt-dlp command from the popup's **"YTD helper is not running"** panel
(shown only while the helper is stopped; built from your saved default
options) and run it in a terminal.

---

## Where things live

| Path | Contents |
|---|---|
| `~/.config/ytd-helper/config.json` | Settings + API token (mode `0600`). |
| `~/.local/share/ytd-helper/` | Data dir: `app/`, `bin/`, `history.sqlite`. |
| `~/.local/bin/ytd-helper` | Wrapper written by `install.sh`. |
| `~/.config/systemd/user/ytd-helper.service` | Optional systemd user service. |
| `~/.config/ytd-helper/install.conf` | Install manifest (data/bin dirs). |

Reset settings by editing or deleting `config.json` (deleting it also makes a
new token and invalidates the extension pairing).
