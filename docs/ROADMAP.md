# Frame: where we are and what's next

**Last updated:** 2026-11-30. **Audience:** collaborators and their coding agents. Read this before suggesting
product, business or infrastructure work: it records decisions already made, so please don't re-propose them.

## Where we are

Frame began as a personal tool and works well for one person on one Mac (see `README.md`, `AGENTS.md`,
`docs/ARCHITECTURE.md`). The goal now is a product for **labels and entertainment IP holders**: teams that own
music and footage and run many short-form accounts (artist pages, fan/clip pages) for marketing. Clipping tools
like OpusClip serve one creator turning one long video into clips. Frame's angle is operating a whole network
of accounts from owned IP, with rights tracked and within platform rules.

The planned shape is **hybrid**:
- a **desktop app** (Mac first, Windows later) that does the heavy clipping and rendering locally;
- a **web app / cloud layer** for logins, teams, approvals, scheduling through official APIs, analytics and
  billing, and cloud rendering for users working in the browser.

What exists today is this repo: the local Mac app. There is no cloud component yet.

## Decisions already made (don't re-suggest)

| Decision | Detail |
|---|---|
| **This repo stays public for now, but it is NOT open source.** | It is under a proprietary license (`LICENSE`): viewing only, everything else needs the owner's written permission. Making it private is deferred until fundraising or when access control is needed. Don't raise it, and don't suggest open-source licenses. |
| **YouTube import (yt-dlp) is not part of the product.** | Customers bring their own files. The code stays in this repo for now (`clipping_app.py` import route, `setup.command`) by the owner's choice; it is left out of the commercial build. Don't remove it unasked, and don't build product features on it. |
| **TikTok posting moves to the official TikTok Content Posting API.** | The current TikTok Studio browser automation (`schedule_studio.py`, Playwright) is a stopgap. Getting API access is routine paperwork (app registration and review), **not a real blocker**. Instagram (Graph API) and YouTube (Data API) follow the same pattern. Until approval: export and post manually, or use Send to phone. |
| **JSON state files move to a SQL database.** | Planned and agreed; see "Data" below. Don't re-propose it as a new idea. Help design or implement it. |
| **Don't write our own video encoder.** | See "Encoding" below for why and what we're doing instead. |
| **Hybrid desktop + web, not desktop-only or cloud-only.** | Settled; see "Where we are". |

## Roadblocks and status

Labels: 🔴 must change before selling · 🟡 needed for a paid beta · 🟢 later / at scale · ✅ done.

### Platform rules and rights

| | Item | Where | Plan |
|---|---|---|---|
| 🟡 | TikTok posting by browser automation | `schedule_studio.py`, `studio_capture.py`, `check_schedule_browser.py`, `requirements-schedule.txt` | Replace with the TikTok Content Posting API once access is approved. Low risk to the timeline. Keep the dry-run and live gates for the API path. |
| 🔴 | TikTok sound downloads (fetches sound pages and CDN audio with a browser user agent) | `tiktok_audio.py` | Out of the product: customers upload audio they own (labels own their catalog). A TikTok sound **link** can stay as metadata. |
| 🔴 | YouTube import | `clipping_app.py` (YouTube import), `setup.command` | Stays in this repo for now; left out of the commercial build (decided above). The product imports from local files, Dropbox, Google Drive, Frame.io or a DAM (digital asset library) link. |
| 🟡 | Hook research depends on an external TikTok monitor | `hook_research.py`, `frame_config.RESEARCH_FOLDER` | Product version uses each customer's own analytics through official APIs, plus hooks they enter. |

### Encoding (open problem: needs a decision)

**The problem.** Final exports and some clipping use FFmpeg with **`libx264`** (`assembly_worker.py`, `clipper.py`).
x264 is GPL. Bundling a GPL encoder in a closed-source app we *distribute* would force us to release our source
under GPL. Apple's built-in encoder (`h264_videotoolbox`, already used for some steps) avoids that, but it only
exists on Macs, and we also need Windows and a web app.

**Why not write our own encoder.** The obstacle is x264's *copyright license*, not H.264 itself. A home-made
H.264 encoder would take years to match x264's quality and would still owe the same H.264 patent royalties as any
other encoder. The licensing can be solved with existing encoders:

| Surface | Recommended approach |
|---|---|
| **Web app** | **Render on our servers with the current FFmpeg + x264 pipeline.** GPL obligations apply when software is *distributed*. Running it on our own servers to make files for users is not distribution, so the existing export code and its quality tests carry over unchanged. Optional: in-browser previews with the WebCodecs `VideoEncoder` API (uses the browser's own encoder, nothing for us to license). |
| **Desktop app (Mac + Windows)** | Ship an **LGPL-only FFmpeg build** (no `--enable-gpl`, so no x264) and encode with the operating system's or GPU's encoder: `h264_videotoolbox` (Mac), `h264_mf` / Media Foundation, `h264_nvenc`, `h264_qsv`, `h264_amf` (Windows). LGPL allows use from a closed-source app if FFmpeg stays a separate, replaceable library. For machines without a usable hardware encoder, either fall back to Cisco's **OpenH264** (BSD-licensed; Cisco covers patent royalties only when its prebuilt binary is downloaded at runtime, not when we bundle or compile it), or send the job to cloud rendering. |
| **Alternative** | Buy a **commercial x264 license** (offered by x264's developers). Then x264 can ship everywhere and output matches today's exactly. Worth pricing before committing to the hardware-encoder route. |

Whichever route: keep the existing export-spec checks (H.264 High, 30 fps CFR, 1 s closed GOPs, bt709 limited
range, AAC-LC 48 kHz, faststart; see `assembly_worker.py` and `test_photo_render.py`) and run them against each
encoder, because hardware encoders differ in quality and in which settings they honour. Separately, H.264 patent
royalties (the Via LA AVC pool) can apply to encoders we ship. There are free thresholds, but **confirm all of
this with a lawyer before launch.**

### Packaging and install

| | Item | Plan |
|---|---|---|
| 🔴 | Install today is `setup.command`: Homebrew, FFmpeg, Python 3.13, Ollama and a manual model pull. | One installer per platform, with Python and FFmpeg bundled and a guided model download. |
| 🔴 | No code signing or notarization (the window is compiled with `clang` on first launch). | Apple Developer account; signed and notarized `.app`. Windows: code-signing certificate. |
| 🟡 | Local AI: Ollama `qwen3.5` (vision) for grouping, tags and captions; faster-whisper for speech. | Check the model licenses allow commercial use; publish minimum specs; offer cloud processing for weaker machines. |
| 🟡 | Vocal isolation needs a second Python 3.12 environment (`requirements-music.txt`). | Bundle it or leave it out of v1. |
| 🟢 | Mac-only pieces: the WebKit window (`desktop/Clipper.m`), native pickers, Trash, Send to phone (AppleScript + Messages). | Cross-platform shell for Windows; Send to phone becomes a share link / mobile handoff, with iMessage as a Mac option. |
| ✅ | Fonts | All bundled fonts are SIL OFL, with license files in `ui/fonts/`. |

### Per-user assumptions left over from the single-user version

| | Item | Where | Plan |
|---|---|---|---|
| 🟡 | Scheduling time zone is fixed to US Eastern | `schedule_studio.EASTERN`, used by `schedule.py`, `phone_handoff.py`, `clipping_app.py` | Per-user and per-account time zone. |
| 🟡 | One TikTok account per install | `frame_config.TIKTOK_ACCOUNT`, `schedule.ACCOUNT` | Many accounts per workspace (one per artist / fan page). |
| 🟡 | Owner's batch script | `sports_batch.py` | Remove. |
| 🟢 | Library is a folder convention (aesthetics are `!name` folders in one library folder) | `library.py`, `photo_library.py` | Becomes a project / brand / artist model in the database. |
| ✅ | Paths and accounts in config, not code | `frame_config.py` (`frame.json`, `FRAME_*` env vars) | Done. |

### Data

| | Item | Plan |
|---|---|---|
| 🟡 | **State lives in ~30 JSON files under `output/`** (calendar, banks, collections, photos, recipes, drafts, exports, hooks, app state, per-source analysis…). | **Move to SQL.** A storage layer behind the current read/write helpers, so callers stop touching files directly. **SQLite** locally first, **Postgres** for the cloud layer, same schema where possible. One-time migration that imports existing JSON and backs it up first (`output/` is user data; see `AGENTS.md` rule 2). Large media and caches stay as files; only state and metadata move. |
| 🟢 | No users, teams, roles, approvals or audit trail. | Cloud layer: workspaces, roles, approval before anything posts, brand kits per artist, a "who posted what" log, a rights record per asset (owner, territories). |
| ✅ | Local server security | Bound to 127.0.0.1, random port, per-launch token in every URL, `Origin` checks on POST. Fine for the desktop app. |

### Business plumbing

| | Item | Plan |
|---|---|---|
| 🟡 | No licensing or billing | License keys for the desktop beta; Stripe in the cloud layer. |
| 🟡 | No crash reporting or usage tracking | Add both before the paid beta (opt-in where the law requires). |
| 🟢 | No analytics per post or account | Official platform analytics APIs → per-post and per-account dashboards. This is what labels renew for. |
| ✅ | License | Proprietary `LICENSE` added 2026-11-30 (all rights reserved, view-only without written permission). Switch the copyright holder to the company once it is incorporated, and have a lawyer review it. |

## Order of work

1. Remove TikTok sound downloads and `sports_batch.py` from the commercial build (YouTube import stays in this repo for now).
2. Apply for TikTok, Meta and YouTube API access now (approval takes weeks) and build the TikTok posting adapter
   behind the existing schedule gates.
3. Per-user time zone and multiple accounts.
4. Storage layer + SQLite migration of the JSON state.
5. Decide the encoding route (price a commercial x264 license vs LGPL FFmpeg + hardware encoders), then build
   signed installers with bundled Python and FFmpeg.
6. License keys, crash reporting, usage tracking → private beta with 2–3 design partners (labels, artist
   managers, fan-page agencies).
7. Cloud layer: logins, teams, approvals, API scheduling, analytics, cloud rendering, Postgres.

When an item ships, update its row here (✅ plus a short note) so this page stays the single source of truth.
