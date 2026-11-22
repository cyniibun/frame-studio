# Grouping benchmark — November 13, 2026

The source is the saved Arteta/Guardiola compilation analysis. Two 12-target-shot batches (36–47 and 48–59) were requested in both formats, alternating request order, with the same Qwen3.5 model, images, transcript slices, temperature, context size, and semantic rules. The sports queue had completed before this comparison. Diagnostics are separate from production scene plans under `output/benchmarks/grouping_compact_v2/`.

| Across 24 assessed target shots | Readable JSON | Compact JSON |
|---|---:|---:|
| Output tokens | 668 | 500 |
| Ollama reported total time | 104.9s | 43.5s |
| Image/prompt + generation time | 45.7s | 43.2s |
| Content classifications agree | Yes | Yes |
| Boundary selections agree | No | No |

Compact saved 25% of output tokens. The reported total-time improvement is not a validated general speedup: most of the difference is outside the reported prompt/generation fields, and only two samples were measured. More importantly, compact changed boundary choices, so it is **not the production default**.

During testing, continuation and new-scene schema alternatives were found to have different property order. Readable output consistently chose the order that forced new_scene=true; the first compact candidate consistently chose the order that forced false. Both alternatives now share their three-field prefix, and corrected readable output returned mixed decisions on the sample. A regression test checks that shared prefix. Model quality still needs representative review by content mode; matching schema or timing alone does not prove accurate scene grouping.

Existing normalized caches and completed sources were not regrouped. The short Mourinho source was repaired separately as one complete 8.521-second clip, preserving the prior 13 cuts in a local repair backup. The HILARIOUS comparison source still has its original 77 scenes.
