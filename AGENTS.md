# Processing UX requirement

User requirement (2026-11-14): every new user-facing operation that performs processing must provide progress feedback. Show current stage, elapsed time, and measurable completed/total progress when available. Use an indeterminate indicator when percentage is unavailable; do not invent percentages. Long-running jobs should support cancellation where practical, retain progress while navigating, and end in a clear completion or actionable error state. Keep heavy local audio/video jobs coordinated through the shared processing lock.
