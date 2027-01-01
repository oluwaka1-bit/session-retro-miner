# session-retro-miner

*My agents' mistakes, mined. Every lesson passes a gate before it teaches anyone anything.*

Session Retro Miner reads my own Claude Code and Codex session transcripts — read-only — and mines them for **repeated** failure patterns: the error that keeps recurring, the command shape that keeps dying, the correction I keep having to make. Single occurrences are noise. The miner only surfaces repeats (>= 3 occurrences across >= 2 sessions, with adjacent duplicates collapsed so a retry storm counts once).

## The gate is the product

A pattern never becomes a lesson directly. Top patterns go through the same propose -> check -> human-tap gate as my Brain digest:

1. A local model (**qwen3:30b**, Ollama on my own hardware) drafts a lesson in a locked template.
2. A *different* local model (**gpt-oss:20b**) checks it under a strict grammar: its reply must be exactly `PASS`, or `FAIL` plus one reason line. Anything else — extra lines, contradictions, timeouts — is a FAIL. Fail-closed, always.
3. PASS drafts land in `drafts/` for my review. Nothing is ever auto-applied: not to AGENTS.md, not to memory, not anywhere. An approved lesson moves by hand, with my tap.

## Safety posture

- **Read-only inputs.** Transcripts are opened read-only; symlinked inputs are skipped and counted in the receipt. Outputs are confined to this project's tree — the miner refuses to run if the output path overlaps a transcript store.
- **Secrets hygiene.** Every transcript-derived field that can reach disk — excerpts *and* cluster signatures — passes a detector scan first. A hit is replaced with a redaction marker carrying only the detector name and session id, zero characters of the value. A draft containing a secret pattern is force-rejected by the gate.
- **Local only.** The only network calls go to Ollama on localhost. No cloud models anywhere in the pipeline.
- **Private by default.** Run outputs (`reports/`, `drafts/`, `receipts/`) quote real session material, so they are gitignored. This repo ships the tool, the spec, and synthetic-fixture tests — never the mined data. `tools/precommit_check.py` enforces that before any commit.

## Usage

    python3 src/retro_miner.py [--days 14] [--top 8] [--no-gate]

Outputs: `reports/patterns-report.md` (+ `patterns.json`), `drafts/` (checker-PASS lessons), `drafts/rejected/` (with the checker's reasons), `receipts/` (per-run receipt: counts, bound, models, report SHA-256).

## Tests

    python3 tests/run_tests.py

23 checks over synthetic fixtures only: planted repeats, cross-engine clustering, secret redaction (excerpt-borne and signature-borne), dedup boundaries, strict-grammar fail-closed behavior, checker transport failure, malformed-JSONL tolerance, and gate reconciliation (entered = passed + rejected + drafter failures).

## Status

Slice 1, 2026-12-30: spec v1.2 (Codex-reviewed twice — v1.0 REJECT with 8 findings, delta re-review REJECT with 7 still open; responses and one evidence-based partial rebuttal in `spec/SPEC.md` sections 12-13, reviews preserved in `spec/CODEX-REVIEW.md` and `spec/CODEX-REVIEW-V11.md`), miner + gate + tests running on my Studio. Weekly cadence is a later slice, gated on my review of Slice 1 output quality.

## License

MIT — see LICENSE.
