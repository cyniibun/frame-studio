# Local scene clipper

Budget workflow for downloaded TV scenepacks: detect shots, transcribe original audio with multilingual Whisper Small, then ask the existing local Qwen3.5 vision model to propose complete narrative scenes. No paid API. Sources are read only.

## Frame desktop app

Double-click **Video Clipper.command**. This opens Frame, a native Mac window with a local clip library and clipping queue. Browse scene thumbnails, open timestamped silent video previews, or switch to **Full shotlists** for the original contact sheets. Existing sports and archived show reviews appear automatically. No account, cloud uploads, chat, or paid API is required.

To clip: choose **New batch**, choose a folder, scan its subfolders, select videos, choose Sports or Narrative, and click **Start clipping**. Keep Ollama running with `qwen3.5:latest` available. Every selected source is analyzed and exported sequentially; failures are reported while other sources continue. **Stop queue** stops the worker and its child processes; finished clips and cached analysis remain saved. **Resume queue** restores the last stopped selection, per-video modes and transcription setting, including after reopening Frame.

Clips save beside each original in `clips/<source-name-and-id>/`. Scans skip generated `clips` folders, legacy manual `_CLIPS` folders, hidden files, and unfinished downloads. Sources stay untouched. Automatic scene boundaries may still need review. Source changes are rejected rather than using stale analysis. Queue state and `latest.log` live under `output/queues/`, or `output/sports/` for the existing sports folder. Idle sleep is prevented while the launcher is open.

**Storage:** shotlist JPEGs and shot timings are preserved in batch review folders. New archives use hard links where possible, so retaining them does not duplicate the image data. Thumbnails are cropped from those boards in a bounded memory cache, with no thumbnail files written. Existing video previews are streamed directly with seeking support, without making another video copy. Retain review `scenes.json`, `shots.json`, `board_*.jpg`, and any desired `preview.mp4` when pruning. This app does not automatically delete media or watch for new downloads.

**Transcription:** CPU/int8 remains the default. The optional **Apple GPU · experimental** setting uses MPS/float32 and falls back to CPU on failure. On a 12-second sports sample on this Mac, complete process time was 7.82 s for CPU and 10.43 s for MPS; that includes model startup and does not establish performance on long videos. The installed CTranslate2 4.9.0 supports MPS. PySceneDetect is limited to OpenCV in the analysis process to avoid loading competing FFmpeg libraries; Whisper/PyAV run separately.

The interface uses local HTML/CSS inside Apple's built-in WebKit, hosted on loopback with a fresh session token. There are no frontend packages or hosted assets. The small native host is compiled from `desktop/Clipper.m` using the installed Command Line Tools. For browser diagnostics, run `.venv/bin/python clipping_app.py --browser` and open the printed local address.

## Setup

Python 3.13, FFmpeg/FFprobe and a running Ollama installation are required. The existing project environment is `.venv`; dependencies are in `requirements.txt`. The default local vision model is `qwen3.5:latest` and must already be installed in Ollama. Thinking is disabled for concise decisions. The installed `qwen3-vl:8b` entry exhausted its response budget without final decisions, so it is not the default.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The first analysis downloads Whisper Small, approximately 486 MB. Models and Hugging Face cache stay under this project's `.cache/`. CPU transcription uses int8 and four threads. Transcription runs in a separate process and reads PCM samples directly to avoid PyAV audio-decoding API differences. `requirements.lock.txt` records the installed dependency versions.

## Analyze one video

From this project folder:

```bash
.venv/bin/python clipper.py analyze "/path/to/your/videos/YOUR VIDEO.mp4"
```

Analysis writes into `output/<source-name>_<path-hash>/`:

- `review.html`: proposed scene table and shot contact sheets. Open in a browser.
- `scenes.json`: editable start/end seconds, names and reasons.
- `transcript.json`: timestamped dialogue in its detected language.
- `shots.json`: camera-cut candidates, distinct from narrative scenes.
- `preview.mp4`: low-resolution silent preview.
- `group_*.json`: cached local AI results. Reruns resume from completed stages.

No full-resolution clips are exported during analysis. The temporary mono WAV is removed after successful transcription. `--regroup` reruns AI grouping while retaining transcription and shot detection. `--confidence 0.65` is the default selection threshold. Confidence is model-reported, not calibrated accuracy. If changing models or thresholds, pass `--regroup`.

Language detection samples beyond the first 30 seconds (or the first quarter for short videos), to avoid English uploader intros biasing foreign-language dialogue. Override with `--language fr` or `--language en` when known. Use `--retranscribe` to replace cached transcription and regenerate scene decisions; changing the language option alone does not replace cached work. Muted or music-only sections rely on visual analysis, and speech recognition may be inaccurate on those sections.

To analyze all completed videos directly in a folder (sequential analysis keeps memory use down):

```bash
.venv/bin/python clipper.py batch '/path/to/your/videos'
```

Every batch now gets a permanent entry in `output/index.html`, with its own batch page under `output/batches/<batch-id>/`. Use `--batch-name 'Off Campus · November batch'` for a friendly label and `--output output/off_campus` to group one show's analysis. Earlier batch review pages and scene-plan snapshots are preserved when another batch runs. Preview images/video are referenced rather than copied into each history entry.

Use `--batch-id` with an existing batch ID to resume publishing into that same entry instead of creating a new history entry. Completed source analyses and image batches are reused automatically. Review snapshots route exports back to the source video's own clip directory.

Each source video has a separate analysis folder and its own `clips/` directory. Nineteen input videos therefore produce nineteen separate export folders, never one mixed clip bucket. The library links each source's review and clips separately.

Alternatively, double-click `scenes.command` and drag a video into its Terminal window when prompted. This launches one-video analysis.

For a quick model/prompt check, add `--pilot --regroup` to evaluate only the first shot batch. This writes pilot decisions without generating a new full scene manifest. A normal run afterward reuses that completed batch.

The source path, size and modification time are checked against cached analysis. If a source changes, choose a fresh `--output` directory.

## Review and export

Review the contact sheets and original/preview video. Adjust `scenes.json` as needed: each scene's end must equal the next scene's start; the timeline must cover the whole source without gaps or overlaps. Scene titles are descriptive rather than verified character identities. AI can miss a subtle setting change or over-split a montage; this is a proposal workflow, not guaranteed semantic segmentation.

```bash
.venv/bin/python clipper.py export "output/SOURCE_FOLDER/scenes.json" --limit 3
```

Remove `--limit 3` to export all scenes. Clips go to a `clips/` subfolder alongside the analysis. Default output is H.264/AAC MP4 with two parallel workers using Apple's VideoToolbox hardware encoder, at 8 Mbps. Resolution and frame rate come from the source. Use `--mute` for video only, or `--encoder libx264` for software encoding at CRF 18 if hardware encoding is unavailable. `--jobs 1` reduces load while another conversion is running; maximum is four.

The AI classifies every shot as footage, text card, blank, or credits, including the first shot. Content-type transitions form boundaries so cards are kept separate from useful footage. Text cards, blank screens, credits, and clips explicitly marked `"render": false` are excluded from export. Legacy title/reason labels are also checked. Text over narrative footage remains footage. They remain visible in the review with an exclusion label so the original timeline stays intact. This rule does not delete or alter source footage. Existing manually moved exports are not automatically deleted. Use `--output '/path/to/this-source-clips'` when exporting to a different drive; choose a distinct directory for each source.

For a drag-and-drop launch, double-click `export-scenes.command`, then drag your reviewed `scenes.json` into its Terminal window. It exports all proposed scenes with two parallel workers. The original sources are never overwritten.

For an entire reviewed batch, drag its `batch.json` file into the same launcher, or run:

```bash
.venv/bin/python clipper.py export-batch 'output/batches/BATCH_ID/batch.json' --jobs 2
```

The renderer checks that all sources have finished analysis and that every source has a distinct export directory. It processes the sources in sequence with two parallel clip exports per source, skipping excluded text cards and completed clips. It never puts all sources' clips in one folder.

Exports use the original video, never the low-resolution preview. Accurate cuts require re-encoding and introduce some compression loss. Completed clips are skipped; changed scene boundaries or settings generate different filenames. Each clip is written to a `.partial.mp4` file and receives its final name only after a successful encode and duration/stream check. Failed partial files can be overwritten on retry. Don't import partial files into CapCut.

## Scope

The desktop launcher recursively scans a supplied folder and processes selected videos. It does not watch folders, download videos, install an MCP server, or automatically process the entire drive. All AI requests go to local Ollama at `127.0.0.1:11434`; the initial model download needs internet access. Running a vision model and transcription can still be slower than real time depending on the Mac.

## Checks

```bash
.venv/bin/python -m unittest -v test_clipper.py test_library.py test_clipping_queue.py test_clipping_app.py
```

Completed source folders have been consolidated to `clips/` only. Saved reviews, preview assets, scene plans, and analysis evidence live under `output/batches/<batch-id>/reviews/<source>/`. The latest post-cleanup counts are in `output/batches/pruned_verification.json`.

## Grouping performance and response validation

AI grouping runs up to two 12-shot batches concurrently within one source queue. Each retains its surrounding context; results merge in shot order, and completed batch files are reused after stopping. Ollama needs `OLLAMA_NUM_PARALLEL=2` in its launch environment and a restart for real server concurrency. This Mac is configured accordingly. Use `FRAME_GROUPING_WORKERS=1` when launching Frame/its queue, or `--grouping-workers 1` with the analysis CLI, to return to serial requests. Pilot runs and local DJ camera cuts remain single-worker.

Grouping logs now separate image/prompt time from response-generation time. The model response parser checks that every target shot appears once, in the requested order, with valid content labels and decisions. Continuation and new-scene JSON alternatives share the same field order, preventing the choice of a field name from forcing the boundary flag.

A compact response format is implemented for controlled diagnostics but is **not enabled by default**: the initial paired samples produced different scene boundaries. The production default remains the readable format. Existing cached reviews and completed exports are reused; this change does not regroup them automatically. The repaired short Mourinho source retains its manually reviewed single-clip plan.

See `docs/grouping-benchmark-results.md` for measured results and `docs/superpowers/specs/2026-11-13-clipping-modes-design.md` for the proposed nine-mode expansion. These proposed modes are not yet implemented.

### DJ sets and live processing logs

**DJ Sets / Camera Cuts** is a dedicated tenth mode for fixed-angle DJ recordings. It uses local shot detection and camera geometry, skips speech and AI grouping, preserves original audio, and keeps returning camera views as separate clips. Matching neighboring views merge; short near-blank flashes bracketed by the same angle stay within that angle. Uncertain dark/bright intervals remain footage for review. General **DJ / Performance** AI grouping remains available.

**Choose folder** opens the standard macOS directory picker in both the native window and browser view. Processing details retain your reading position during updates; when you are at the bottom, they follow new lines. Reloading the UI recovers an active queue without stopping its worker. Restart Frame after the current queue finishes to load newly added backend modes.

Queue activity follows preparation, transcription, shot grouping and clip export. Each stage has its own progress indicator; transcription uses audio time, grouping uses completed shots, and export uses finished clips excluding filtered scenes. Preparation and shot detection are indeterminate. Workers started before this update use approximate log-based counters until their run finishes.

## Clip banks and collections

Each exported source automatically becomes a clip bank, with its own clip count. Open **Clip banks**, choose a source, search or filter folders, and preview individual saved clips with original audio. Banks index validated export manifests; they do not duplicate media. New queue completions refresh the bank view. **Refresh clips** picks up other changes.

Optional named collections combine selected clips across banks. Select clips, choose a destination and click **Add clips**. In a collection, **Remove from this collection** removes membership only. Missing clips remain in collection records and are reported as unavailable. Records live in `output/collections.json`; no source or exported video is moved or deleted. Saved shotlists supply thumbnails; if cleared, one small frame is decoded on demand with a bounded memory cache and no new preview files.

The Crime 101 export review is in `output/reviews/crime-101/README.md`. Its technically valid exports include editorial issues; the flagged examples are saved in **Crime 101 — review cuts**. Audio/hook selection, timeline assembly and finished-draft rendering remain the next phase.


### Audio library

Open **Audio library → Add songs** to choose local audio files. Songs stay on their original drive; the app stores metadata and small removable waveform/playback caches. Overview holds song details, **Sections** saves named overlapping ranges with precise times and looped audition, and **Lyrics** supports SRT import and editable timed words. Split imported lines to estimate word timings, then correct them against playback. Undo/redo applies to edits; **Save changes** makes them durable.

**Auto-transcribe locally** creates a separate candidate for review; adopting it is explicit and does not silently replace saved corrections. Music transcription accuracy varies, so check words and timing by ear. Heavy audio work waits behind clipping and can be cancelled. Playback and editing remain available while clipping runs. No new dependencies or paid services are used.

**Use this section for assembly** saves an immutable section and relative lyric snapshot. Video assembly and hooks are the next phase. **Clear preview cache** preserves original audio, lyrics and sections. If a source disappears or changes, playback and edits are blocked until its original version is restored.

Verification: 50 Python tests plus JavaScript checks, native picker compilation, and browser checks with a generated speech fixture cover range playback, overlapping sections, SRT import, word corrections, undo/redo, save/reload, snapshot creation and queued-task cancellation. Singing transcription quality has not yet been verified on a real song. A running app needs reopening after its clipping queue finishes to load the new audio backend.


The Lyrics tab now includes **Lyric lines** for phrase playback and **Word timing** for duration-sized waveform blocks, synchronized highlighting, a current-word display and selected-word looping. Drag a word edge or focus it and use arrow keys for 10ms adjustments; neighbor boundaries prevent overlap. Exact numeric edits and undo/redo remain available. **Follow playhead** keeps playback centered; moving Position turns follow off. Zoom reaches 64× and playback supports 0.25×.

The isolated decoding comparison is in `output/validation/music-benchmark/REVIEW.md`. Run `scripts/benchmark_music.py` with the project Python and an audio source to repeat a bounded comparison; it refuses to compete with clipping, uses cached Whisper Small and writes separate results. Recognition accuracy still requires checked reference lyrics. More returned words and a faster single run do not establish a better model. Vocal isolation/alignment remain future work.

Development requirement: every operation that performs processing must expose its current stage, progress when measurable, elapsed time while working or waiting, and a clear completion/error state. Longer cancellable jobs must expose cancellation. When percentage cannot be measured, show an indeterminate indicator rather than invented progress. Audio transcription reports processed audio time and percentage; vocal isolation reports its stage and elapsed time.


Optional music transcription: choose **Fast** (beam 1) or **More thorough** (beam 5), then **Full mix** or **Isolate vocals first**. Music now defaults to More thorough/Full mix after a regression showed Fast skipping the opening 30 seconds of the reference dub. Fast remains an explicit option. Vocal isolation accepts up to five-minute ranges, uses the shared processing slot and records provenance in the reviewable candidate. It adds a separate `.venv-music` environment (~1.3 GB) and one reusable ~64 MB model under `.cache/music`; selected-range stems are temporary and deleted on success, failure or cancellation. It does not modify the clipping Python environment or upload audio. Optional dependencies and installed versions are in requirements-music.txt and requirements-music.lock.txt.

The 45s reference experiment produced 153 timed words from isolated vocals with beam 5 versus 136 from full mix with beam 5. Separation took 29.34s including first setup/model loading; subsequent transcription took 6.25s. These are single-run measurements and word counts, not verified lyric accuracy. Results: output/validation/music-benchmark/isolated-beam-5.json, with a compact 45s audition stem isolated-vocals-30-75.m4a. User lyric edits/candidates were not adopted by the benchmark.


Music intro regression (2026-11-14): testing the actual0–30s passage reproduced an empty Fast result. Beam5 returned89 word entries across10 segments, including positive-duration words at0s. Disabling the no-speech gate or shortening windows did not show a demonstrated advantage, so the existing gate remains. Music UI, job defaults and direct audio-worker defaults now use beam5; video/dialogue settings are untouched. A candidate with15s or more unrecognized opening audio displays an explicit coverage notice. This does not prove the recognized lyrics are correct; checked lyrics are still required for accuracy scoring.

Audio beat grids: in Lyrics → Word timing, expand Beat grid. Detect BPM locally or enter tempo; set First beat at playhead and Cut every to choose timing markers. Settings autosave, and section snapshots include relative cut times for assembly. Detection checks the first3 minutes and is an estimate: review first-beat alignment and half/double tempo. Fixed grids can drift on variable-tempo material. Current word follows playback while keeping focused text edits steady.
