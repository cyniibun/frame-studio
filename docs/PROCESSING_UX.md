# Processing feedback

User requirement: every new user-facing operation that performs processing must show feedback.

- Stage: say what is happening (waiting, preparing, isolating vocals, transcribing, exporting).
- Measured work: show completed/total units and a percentage when the operation exposes a real denominator. For transcription, units are processed audio seconds in the selected range, not total song length unless the whole song is selected.
- Unknown duration: use an indeterminate indicator and elapsed time, without a made-up percentage or finish estimate.
- Waiting: distinguish a queued task from active processing; local heavy work shares the clipping lock.
- Cancellation: offer cancellation on longer jobs where practical; make cancellation pending and completed states distinct.
- Persistence: navigating between tabs must not lose job progress or manual edits. Completion and failure must remain visible on return/reopen.
- Errors: explain what failed and how to retry or choose an available fallback; do not silently switch processing methods.

Current audio UI refreshes active job progress every 1.8 seconds. Transcription reports audio-time percentage; waveform building reports audio-time progress; vocal isolation and compatibility preview generation are indeterminate. Model setup and separation run locally, and first-use model setup time is included in elapsed processing time. No ETA is promised.

Flowstage reference inspection (2026-11-14): the song player remains shared between overview, captions and sections; phrase list is distinct from the detailed word editor; saved section cards show names, ranges, duration and lyric context. Keep these workflow boundaries visible as Frame develops. Navigation was inspected without saving changes to Flowstage projects.
