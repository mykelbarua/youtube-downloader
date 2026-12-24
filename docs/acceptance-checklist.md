# Manual Acceptance Checklist — Firefox (v0.1.0)

For Mykel's own end-to-end check of the browser extension in Firefox. The
automated helper/API run is in [`e2e-report.md`](e2e-report.md); this sheet
covers the interactive Firefox flows.

Tick one checkbox per flow after confirming every expected result listed for
it. If a flow fails, capture the URL (or video id), what you saw, the helper
terminal output, and the extension console (`about:debugging` → the add-on →
**Inspect**), and attach it to an issue.

---

## Setup (do once)

1. **Start the helper.** In a terminal, from the repo:

   ```bash
   helper/ytd-helper --port 8756
   ```

   (or `ytd-helper` if you installed it). Leave it running.
2. **Open the web UI**: <http://127.0.0.1:8756/> — the Add tab should load.
3. **Load the extension in Firefox**:
   - Go to `about:debugging#/runtime/this-firefox`.
   - Click **Load Temporary Add-on…**.
   - Select `extension/manifest.json` from this repository.
   - The YTD icon appears in the toolbar (pin it via the puzzle-piece menu if
     it is hidden in the overflow).
   - Reminder: temporary add-ons are removed when Firefox restarts. Reload
     with the same steps after a restart.
4. **Pair the token**:
   - Web UI → **Settings** → **API token** → click **Copy**.
   - Click the YTD toolbar icon → **Options**.
   - Helper URL: `http://127.0.0.1:8756`. Token: paste. Click **Test
     connection** (expect a success message), then **Save**.

Setup notes

- [ ] Helper running at `http://127.0.0.1:8756/` and extension loaded + paired.

---

## Flow 1 — Watch-page popup download

1. Open a YouTube watch page, e.g.
   <https://www.youtube.com/watch?v=dQw4w9WgXcQ> (public, manual English
   subtitles, 2160p–144p ladder), or one of your course videos.
2. Click the YTD toolbar icon.
3. Confirm the popup shows the video **title** and an options form with
   **Quality** (Best, Audio only, plus the ladder heights the video has —
   e.g. 720p), **Subtitles** (mode None/Sidecar/Embed, Manual and
   Auto-generated language lists), and **Advanced**.
4. Pick **Quality: 720p** (or Best), **Subtitles → Mode: Sidecar files**,
   tick **en** under Manual (if listed), then click **Download**.
5. Confirm the **Queued** panel shows a job id; click **Open queue**. The job
   appears in the web UI Queue tab and finishes as `done` in History.
6. Open the downloaded file from your output directory
   (default `~/Downloads/Video`; created automatically if missing). Confirm it
   plays with sound and is 720p or lower.
   Optional check:
   `ffprobe -v error -show_entries stream=codec_type,height -of csv=p=0 "<file>"`
   should list a video stream with `height<=720` and an audio stream; when
   sidecar subtitles were chosen, a `.en.srt` file sits next to the video.

Expected: popup probes + queues correctly; the web UI shows the job and
History records it as done; the file has video ≤ 720p plus audio; sidecar
subtitles exist when requested.

- [ ] Flow 1 passes

---

## Flow 2 — Embed scanner on a real banglabeed course page

1. In Firefox (logged in to your banglabeed account), open a course page that
   shows an embedded video.
2. Wait for the video embed to appear. The YTD toolbar **badge** should show
   the number of YouTube embeds found on the page (e.g. `1`).
3. Click the YTD toolbar icon. The popup should show **"YouTube videos on
   this page"** with the detected video(s) (title/id).
4. Pick the course video → the options form opens → choose quality/subtitles
   → **Download** → **Open queue** and confirm it downloads and finishes.

Expected: the embed is detected automatically (no copying URLs by hand); the
badge shows the count; picking it probes through the helper and queues the
download successfully.

Notes: v1 scans `<iframe>` embeds only (`youtube.com/embed/…`,
`youtube-nocookie.com/embed/…`), including lazily loaded ones. If the course
player is not an iframe and nothing is detected, note what the player is
(that is documented v1 scope, not a regression).

- [ ] Flow 2 passes

---

## Flow 3 — Context menu on a link / frame

With the helper running and the token paired:

1. On any web page (e.g. YouTube search results, a page with a YouTube link,
   or a page with a YouTube iframe), right-click a **YouTube link** → choose
   **"Download with YTD"**.
2. Confirm a new tab opens the web UI Add tab with the URL already filled in
   (`http://127.0.0.1:8756/#add?url=…`).
3. Click **Probe** → pick options → **Add to queue** → confirm the job is
   queued and finishes.
4. Repeat by right-clicking inside an embedded **frame** (e.g. the
   banglabeed course iframe) → **"Download with YTD"**, and on a video
   element if one is offered.

Expected: the context menu item appears on links/frames/videos, opens the web
UI with that URL prefilled, and the job queues after probing.

- [ ] Flow 3 passes

---

## Flow 4 — Helper-stopped fallback + copied yt-dlp command

1. Stop the helper: press `Ctrl-C` in its terminal (or
   `systemctl --user stop ytd-helper.service` if you use the service).
2. In Firefox, open a YouTube watch page (e.g.
   <https://www.youtube.com/watch?v=dQw4w9WgXcQ>) and click the YTD toolbar
   icon.
3. Confirm the popup shows **"YTD helper is not running"** with start
   instructions (`helper/ytd-helper`) and the buttons **Copy yt-dlp command**
   / **Open options**.
4. Click **Copy yt-dlp command**. Paste the clipboard into a terminal or text
   editor (e.g. `xclip -o -selection clipboard` or `wl-paste`) and confirm it
   is a complete `yt-dlp …` command containing the options (built from your
   saved default options) and the video URL. Optionally run it in a terminal
   — it should download the video.
5. Also check: right-click a link → **"Download with YTD"** with the helper
   stopped opens the extension Options page with the "helper was not running"
   banner.
6. Restart the helper (`helper/ytd-helper --port 8756`) and reopen the popup
   — it should probe normally again.

Expected: a clear offline message and a correct copyable yt-dlp command;
restarting the helper restores normal behaviour.

- [ ] Flow 4 passes

---

## Flow 5 — Options connection test

1. Make sure the helper is running.
2. Open the extension **Options** (toolbar icon → **Options**, or via
   `about:debugging` → YTD → **Options**).
3. Enter Helper URL `http://127.0.0.1:8756` and paste the token from web UI →
   Settings → API token → Copy. Click **Test connection**.
   - Expect a success/connected message.
4. Negative check: change one character of the token → **Test connection** —
   expect a token-rejected / 401 error message. Restore the correct token.
5. Negative check: stop the helper → **Test connection** — expect a
   connection-failure message (not a crash). Restart the helper.
6. With the correct URL/token, set a default (e.g. Quality: 720p), click
   **Save**, close and reopen the popup while the helper is reachable — the
   popup pre-fills from the helper's **Settings** (the web UI), so change
   **Settings → Quality** to 720p too to see it; the extension Options
   defaults are the fallback used when the helper is unreachable.
7. Sync check: in the web UI **Settings**, set **Download directory** to a
   custom folder (e.g. `~/Downloads/ClipTest`) → **Save**, then reopen the
   popup on a video page — the popup's **Advanced → Output directory** should
   show that folder, and a popup-started download should land in it. Set it
   back to `~/Downloads/Video` afterwards.

Expected: Test connection distinguishes success, bad token and helper-down;
the popup follows the helper's Settings, with the extension Options defaults
kept as the offline fallback.

- [ ] Flow 5 passes

---

## Sign-off

| Item | Value |
|---|---|
| Date | |
| Firefox version (`about:support`) | |
| Helper version (`ytd-helper --version` → `ytd-helper 0.1.0`) | |
| Flows 1–5 all pass | yes / no |
| Re-check of known issues (Queue % / post-processing status, long-download stall — both fixed in 0.1.0; see `docs/TROUBLESHOOTING.md`) | pass / fail / n/a |
| Notes / issues filed | |

Overall: [ ] **Accepted for v0.1.0** · [ ] **Changes requested**
