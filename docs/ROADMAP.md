# Frame: where we are and what's next

**Last updated:** 2026-12-10. **Audience:** collaborators and their coding agents. Read this before suggesting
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

What exists today is this repo: the local Mac app, updated 2026-12-10 to the owner's current build (image drafts,
GIFToks, Giphy search and a GIF inbox, a review feed with platform overlays, Solarize, clip-audio mixing; see
[`CHANGELOG.md`](CHANGELOG.md)). There is no cloud component yet.

## Decisions already made (don't re-suggest)

| Decision | Detail |
|---|---|
| **This repo stays public for now, but it is NOT open source.** | It is under a proprietary license (`LICENSE`): viewing only, everything else needs the owner's written permission. Making it private is deferred until fundraising or when access control is needed. Don't raise it, and don't suggest open-source licenses. |
| **YouTube import (yt-dlp) is not part of the product.** | Customers bring their own files. The owner keeps YouTube import in a separate private build. The code is still in this snapshot (`clipping_app.py` import route, `setup.command`) and is slated for removal here; don't build on it. |
| **TikTok posting moves to the official TikTok Content Posting API.** | The current TikTok Studio browser automation (`schedule_studio.py`, Playwright) is a stopgap. Getting API access is routine paperwork (app registration and review), **not a real blocker**. Instagram (Graph API) and YouTube (Data API) follow the same pattern. Until approval: export and post manually, or use Send to phone. |
| **JSON state files move to a SQL database.** | Planned and agreed; see "Data" below. Don't re-propose it as a new idea. Help design or implement it. |
| **Encoding is an open decision, not settled.** | x264 (GPL) must not ship inside the desktop app. Hardware encoders, OpenH264, a commercial x264 license, AV1 and our own encoder are all on the table; see "Encoding" below for the findings and recommended sequence. Don't dismiss any of them without reading it. |
| **Hybrid desktop + web, not desktop-only or cloud-only.** | Settled; see "Where we are". |

## Roadblocks and status

Labels: 🔴 must change before selling · 🟡 needed for a paid beta · 🟢 later / at scale · ✅ done.

### Platform rules and rights

| | Item | Where | Plan |
|---|---|---|---|
| 🟡 | TikTok posting by browser automation | `schedule_studio.py`, `studio_capture.py`, `check_schedule_browser.py`, `requirements-schedule.txt` | Replace with the TikTok Content Posting API once access is approved. Low risk to the timeline. Keep the dry-run and live gates for the API path. |
| 🔴 | TikTok sound downloads (fetches sound pages and CDN audio with a browser user agent) | `tiktok_audio.py` | Out of the product: customers upload audio they own (labels own their catalog). A TikTok sound **link** can stay as metadata. |
| 🔴 | YouTube import | `clipping_app.py` (YouTube import), `setup.command` | Remove from this repo (decided above). Replace with import from local files, Dropbox, Google Drive, Frame.io or a DAM (digital asset library) link. |
| 🟡 | Hook research depends on an external TikTok monitor | `hook_research.py`, `frame_config.RESEARCH_FOLDER` | Product version uses each customer's own analytics through official APIs, plus hooks they enter. |
| 🟡 | GIF search and import (added 2026-12-10) | `giphy.py`, `hook_gifs.py`, `gif_inbox.py`, `single_shot.py` | Giphy search already uses Giphy's official API with a key, kept server-side and rate-capped. For a product: apply for a Giphy production key (Giphy reviews apps and requires its attribution), check Tenor's terms for link imports, and remember reaction GIFs of real people and shows are third-party content: fine for fan pages, a rights question for label-run commercial campaigns. |
| 🟢 | Review feed overlays imitate TikTok / Reels / Shorts screens | `ui/platform-chrome.js` | Fine as an internal safe-area preview. Don't use the platforms' logos or screens in marketing material. |

### Encoding (open: needs a decision)

**The problem is narrower than "replace FFmpeg".** FFmpeg does many jobs in Frame, and only one of them has a
license problem:

| Job | In Frame | License | Replace ourselves? |
|---|---|---|---|
| Decoding | Reads every input (MOV, MKV, iPhone HEVC, AV1…) | FFmpeg's own decoders: LGPL | No: supporting every format is decades of work. |
| Filters | 9:16 crop/scale, StretchTok stretch, photo flashes and stacks, colour conversion | LGPL | No. |
| Hook text (libass) | Burns in hooks; the editor preview is tuned to libass metrics (`assemblyFontHeight`) | ISC (permissive) | No. |
| Audio | Song cut and mix, AAC encoding | FFmpeg's native AAC encoder: LGPL | No. |
| MP4 muxing | Packs video + audio, faststart | LGPL | Not worth it. |
| **H.264 encoding** | **`libx264` for previews and final exports** | **GPL** | **The only piece in question.** |

Today's final export settings (`assembly_worker.py`): x264 High@4.1, `-preset medium -crf 18`, capped at
`-maxrate 12M -bufsize 24M`, 1 s closed GOPs (`-g 30 -keyint_min 30 -sc_threshold 0`), 30 fps CFR, bt709 limited
range. Previews use `-preset veryfast -crf 22/26`. Some clipping steps already use `h264_videotoolbox`
(`clipper.py`, `clipping_queue.py`).

So the job is: **ship an FFmpeg build without GPL parts (no `--enable-gpl`, no x264) and put a different H.264
encoder in x264's place.** LGPL allows a closed-source app to use FFmpeg as long as FFmpeg stays a separate,
replaceable library (dynamic linking) and we include its license and notices.

**Two facts shape every option:**
1. **Copyright and patents are separate problems.** Replacing x264 fixes the GPL *copyright* issue. H.264 itself
   is covered by *patents* (pooled by Via LA, formerly MPEG LA), which can apply to any H.264 encoder we ship,
   including one we write. There are royalty-free volume thresholds. **Confirm with a lawyer before launch.**
2. **TikTok, Instagram and YouTube re-encode every upload.** Our export is a master, not what viewers see.
   It needs to look clean, not be maximally efficient, so a less efficient encoder can make up the difference
   with more bitrate. This is what makes the options below viable.

#### Option A: the operating system's / GPU's hardware encoder (recommended default for desktop)

| Encoder (FFmpeg name) | Where it exists | Notes |
|---|---|---|
| Apple VideoToolbox (`h264_videotoolbox`) | Every Mac Frame supports (Apple silicon) | Already used in Frame's clipping steps. Very fast, low CPU. Supports High profile, bitrate targets and, on Apple silicon, a constant-quality mode (`-q:v`). Fewer tuning knobs than x264. |
| Windows Media Foundation (`h264_mf`) | Windows 10/11 | A wrapper that uses whatever H.264 encoder Windows provides: the GPU's if present, otherwise Microsoft's own software encoder. That makes it a fallback even on machines with no usable GPU encoder. "N" editions of Windows lack it until the Media Feature Pack is installed. |
| NVIDIA NVENC (`h264_nvenc`) | GeForce / RTX / Quadro GPUs | The best hardware H.264 quality on Windows on recent generations. Consumer cards cap how many encodes run at once; Frame's processing slot already runs one export at a time. |
| Intel Quick Sync (`h264_qsv`) | Most Intel CPUs with integrated graphics | Good quality on recent chips. Needs Intel's media runtime (oneVPL) and current drivers. |
| AMD AMF (`h264_amf`) | Radeon GPUs, Ryzen APUs | Historically the weakest H.264 quality of the three GPU vendors. Fine at a high bitrate. |

**Why it's the default:** nothing for us to license or bundle. The encoder comes with the OS or the GPU driver,
and its H.264 patent licensing is generally handled by the OS/hardware vendor (confirm with the lawyer). It's
also much faster than x264, which matters for batch recipes.

**What it costs us:**
- **Output differs by machine.** Each encoder honours a different subset of settings (B-frames, GOP length,
  profile/level, rate control), and quality varies by chip generation. A Mac and a Windows laptop won't produce
  byte-identical exports.
- **Lower quality per bit than x264 `medium`.** Compensate with bitrate. Instead of CRF 18 with a 12M cap, target
  a fixed high bitrate (starting point to measure: roughly 15–20 Mbps for 1080×1920 at 30 fps) and check that
  uploads still fit each platform's file-size limits.
- **Detection and fallback logic.** At startup, probe each candidate by encoding a tiny test clip, not just by
  checking whether FFmpeg lists it, because a listed encoder can still fail on a machine without the right
  driver. Order: Mac → VideoToolbox. Windows → NVENC, then QSV, then AMF, then `h264_mf`. Then Option B or cloud
  rendering.
- **Testing per encoder.** Run the existing export-spec checks (`test_photo_render.py`: High@4.1, 30 fps CFR,
  1 s closed GOPs, bt709 limited, AAC-LC 48 kHz, faststart) against each encoder, relaxing only what an encoder
  genuinely can't do. Add a visual-quality score (VMAF against an x264 reference) so "looks fine" is measured.

#### Option B: Cisco's OpenH264 (cross-platform software fallback)

- **What it is:** an open-source H.264 encoder from Cisco, BSD-licensed (permissive, fine for closed source).
  FFmpeg supports it as `libopenh264`. Firefox uses it for video calls.
- **The patent catch:** Cisco pays the H.264 patent royalties **only for its own prebuilt binaries, downloaded
  from Cisco by the end user's machine**, for example on first launch. If we compile it ourselves or bundle the
  binary in our installer, Cisco's coverage doesn't apply and the royalties are ours. So the app would download
  Cisco's binary at setup, with a clear notice, the way Firefox does.
- **Quality:** built for real-time video calls, not mastering. It's less efficient than x264, has fewer
  features (historically Baseline-class, no B-frames), and our High-profile spec check would have to allow
  Baseline/Main for this path. As with Option A, a higher bitrate makes up for most of it, since platforms
  re-encode anyway.
- **Where it fits:** the universal fallback when no hardware encoder works (old Intel Macs, unusual Windows
  machines, Linux), and the same encoder on every platform when we want consistency.

#### Option C: commercial x264 license

x264's developers sell a commercial license that removes the GPL obligation. Exports would match today's exactly,
on every platform, with no detection logic. Patent royalties still apply separately. **Get a price before
committing to A + B**: it may be cheaper than the engineering time.

#### Option D (web app): x264 on our own servers

GPL obligations apply when software is *distributed*. Running x264 on our servers to render files for users
isn't distribution, so the cloud renderer can keep today's FFmpeg + x264 pipeline and its tests unchanged.
Optional: in-browser previews with the WebCodecs `VideoEncoder` API, which uses the browser's own encoder, so
there's nothing for us to license.

#### Research track 1: AV1 instead of H.264

AV1 was designed to be royalty-free, and its main encoders (SVT-AV1, rav1e, libaom) are permissively licensed,
so a closed-source app could bundle one. That would remove *both* the copyright and the patent problem.
**Open question:** whether TikTok, Instagram and YouTube all reliably accept AV1 uploads (and through their
posting APIs). Check each platform's documented upload specs and API-accepted formats. Per `AGENTS.md`, never
test by publishing a real post. AV1 encoding is also slower than hardware H.264.

#### Research track 2: our own encoder

Not ruled out, but last in line. What it involves: colour conversion, macroblock prediction (intra + motion
search), transform and quantization, entropy coding (CAVLC first; CABAC is harder), rate control and a valid
bitstream.
- **Effort:** a basic working encoder is roughly 1–3 months for someone who already knows codecs. Matching x264's
  efficiency is years. But because platforms re-encode, we'd target **high-bitrate masters**, not x264's
  efficiency.
- **Upsides:** identical output on every machine; one codebase that compiles to native and to WebAssembly for
  the web app; proprietary technology.
- **Downsides:** H.264 patent royalties still apply (a home-made AV1 encoder would avoid them); and it competes
  for engineering time with the TikTok API, the SQL move and the cloud layer, which is what customers pay for.
- **Language:** Rust or C with SIMD, so the same code targets Mac, Windows and WebAssembly.

#### Recommended sequence

1. **Now:** price Option C. In parallel, prototype A + B behind one `encoder` setting in `assembly_worker.py`
   (and the preview/clipping paths), with startup probing and per-encoder spec + VMAF tests.
2. Pick C, or A + B, based on price and the measured quality at the chosen bitrate.
3. Web app: Option D from the start.
4. Research track 1 (AV1 acceptance) on paper, in parallel. Research track 2 only if A–D all fall short.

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

1. Remove YouTube import and TikTok sound downloads from this repo; remove `sports_batch.py`.
2. Apply for TikTok, Meta and YouTube API access now (approval takes weeks) and build the TikTok posting adapter
   behind the existing schedule gates.
3. Per-user time zone and multiple accounts.
4. Storage layer + SQLite migration of the JSON state.
5. Decide the encoding route (see "Encoding": price a commercial x264 license, prototype hardware encoders +
   OpenH264), then build signed installers with bundled Python and an LGPL FFmpeg.
6. License keys, crash reporting, usage tracking → private beta with 2–3 design partners (labels, artist
   managers, fan-page agencies).
7. Cloud layer: logins, teams, approvals, API scheduling, analytics, cloud rendering, Postgres.

When an item ships, update its row here (✅ plus a short note) so this page stays the single source of truth.
