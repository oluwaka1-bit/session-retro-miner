# Session Retro Miner — SPEC v1.2

> AUTHORSHIP NOTE (2026-12-30): Kayode's standing rule is that Claude (higher
> model/effort) leads specs. Claude's weekly limit was hit earlier today and
> resets 16:00 ET 2026-12-30; a live probe at ~08:00 ET produced no response.
> Per the route-around rule used on the Session Porter and Pinned Skills Vault
> builds, this spec was drafted by the Muse coordinator from Kayode's brief
> and the Walid survey (REPORT.md #3). A Claude re-review of this spec is
> QUEUED for after the 16:00 ET reset. Codex review is the blocking gate for
> Slice 1 (see spec/CODEX-REVIEW.md).
>
> Roles: Spec — Muse coordinator (substitution, labeled above). Blocking
> spec review — Codex. Pattern-taxonomy research — AGY (spec/TAXONOMY.md).
> Build + verification — Muse coordinator. Gate models — local Ollama only.

## 1. Purpose

Mine Kayode's own Claude Code and Codex session transcripts for REPEATED
failure patterns — the error that keeps recurring, the command shape that
keeps dying, the correction he keeps having to make — and turn the strongest
patterns into lesson DRAFTS for his review.

The gate is the product: output is never an auto-edit. Drafts are written by
one local model, checked by a different local model under a strict fail-closed
verdict, and only PASS drafts surface. Nothing lands in AGENTS.md, MEMORY.md,
or the Brain without Kayode's tap. This reuses the Brain digest's
propose, check, human-tap pattern.

Clean-room: Walid's `sheel` is a problem reference only (survey REPORT.md #7).
No sheal code was read, cloned, or copied. This tool is narrower by design:
retro + gated lessons only — no `ask`, no `guard`, no write-backs.

## 2. Non-goals (Slice 1)

1. No writes to any transcript store, AGENTS.md, MEMORY.md, or ~/brain.
2. No cross-machine mining (Studio transcripts only; MacBook is a later slice).
3. No AGY transcript mining (AGY store format undocumented — Porter lesson).
4. No scheduling/cron. Slice 1 is a single manual run. Weekly cadence is a
   later slice, after Kayode sees Slice 1 output.
5. No cloud models anywhere in the pipeline. Local Ollama only.

## 3. Inputs and bound

READ-ONLY sources on Boat Studio:
- Claude Code: ~/.claude/projects/**/*.jsonl
- Codex: ~/.codex/sessions/**/*.jsonl

BOUND (Slice 1): files whose mtime falls in the last 14 days at run time
(2026-12-16 to 2026-12-30 for the first run). Recon 2026-12-30 08:00 ET:
497 Claude files and 180 Codex files inside the bound (677 total).
The run receipt records the exact bound and per-source file counts.

## 4. Signal extraction (deterministic pass — no LLM)

The miner streams each JSONL file line by line (never loads a whole store
into memory) and extracts failure signals:

Claude Code records:
- tool_result content blocks with is_error = true
- top-level API / error entries (type or subtype indicating an error)
- assistant tool_use calls whose paired result is an error (for tool context)

Codex records:
- function_call_output / exec outputs containing a non-zero exit marker or
  explicit error text
- error / aborted / failed event entries

User-correction signals (both stores):
- user text turns that follow an assistant action and carry correction
  markers (e.g. "no", "don't", "stop", "wrong", "again", "I said",
  "not what I asked"). HEURISTIC — labeled as such in every report line
  that uses it, and never sufficient on its own to promote a pattern
  without a paired machine signal in at least one occurrence.

Each extracted signal records: source engine, session id (file stem),
timestamp when present, tool/command context when present, and a raw
example excerpt (truncated to 300 chars, secrets-scanned per section 7).

## 5. Normalization and clustering

A signal's cluster signature is produced by: lowercasing; removing file
paths, home-directory prefixes, UUIDs, hex strings, timestamps, numbers,
and quoted payloads; collapsing whitespace; truncating to 160 chars.
Signals sharing a signature form a cluster.

Classification: each cluster is assigned one primary class from the
taxonomy in spec/TAXONOMY.md (AGY research). The classifier is an ordered
rule list (first match wins); unmatched clusters land in `other` and are
still reported — the taxonomy never silently drops a cluster.

Thresholds:
- REPEATED PATTERN: >= 3 occurrences across >= 2 distinct sessions.
- EMERGING: exactly 2 occurrences. Reported, never drafted into a lesson.
- Single occurrences are counted in run totals only.

## 6. The gate (fail-closed, Brain-digest pattern)

Scope: the top 8 REPEATED patterns by occurrence count enter the gate.
All other patterns appear in the report only.

Drafter: qwen3:30b via Ollama on Studio (http://localhost:11434),
temperature 0.2. Input: the pattern's class, count, session count, and
up to 3 redacted example excerpts. Output must follow the locked template
in section 8 verbatim; a draft that breaks the template is discarded before
checking (counts as a drafter failure in the receipt).

Checker: gpt-oss:20b via the same Ollama endpoint, temperature 0.
A DIFFERENT model from the drafter, per the Brain pipeline rule.
The checker sees the pattern evidence and the draft, and must answer with
a response whose FIRST line is exactly `PASS` or `FAIL`. Anything else —
missing verdict, ambiguous wording, timeout, HTTP error — is treated as
FAIL (fail-closed). Checker criteria:
1. The lesson is fully supported by the cited evidence (no invented facts).
2. The proposed rule is specific and actionable, not a platitude.
3. The rule does not overreach the evidence (no global bans from 3 hits).
4. The rule is safe and general (no secrets, no personal data, no
   instruction that would weaken an existing gate).
A FAIL verdict must carry a one-line reason, stored with the rejected draft.

PASS drafts go to drafts/. FAIL drafts go to drafts/rejected/ (kept, with
reason). Nothing is deleted silently; the receipt reconciles:
entered = passed + rejected + drafter-failures.

## 7. Secrets and privacy hygiene

Session transcripts contain everything Kayode typed, including, occasionally,
credentials. Before ANY example excerpt is written to a report, draft, or
receipt, it passes a detector scan (patterns: sk-..., AKIA..., ghp_/gho_...,
Bearer ..., password/passwd/api_key assignments, private-key headers,
JWT-shaped strings). A hit replaces the excerpt with:
[REDACTED — detector hit in session <id>] (detector + location only,
zero characters of the matched value — the Session Porter rule).
Receipts never contain excerpts at all, only counts and hashes.
Reports and drafts are local-only artifacts: they are gitignored in the
publishable repo (see section 10) because they quote real session material.

## 8. Outputs

reports/patterns-report.md — human report: run bound, totals, then every
REPEATED and EMERGING pattern with: class, signature, occurrence count,
distinct-session count, engine split, up to 3 redacted examples with
session references, and gate outcome where applicable.
reports/patterns.json — the same data, machine-readable.
drafts/ and drafts/rejected/ — one file per gated pattern.
receipts/receipt-<run-id>.json + receipts/RECEIPTS.md — per run: bound,
per-source file/signal counts, pattern counts, gate reconciliation,
model tags used, SHA-256 of the report, timestamps, exit status.

Locked lesson-draft template (drafter must reproduce this shape):

    LESSON DRAFT — <pattern-id>
    Pattern: <class> — <signature>
    Evidence: <n> occurrences across <m> sessions (<engines>), <date range>
    Examples: <session refs>
    Lesson: <2-4 sentences, evidence-bound>
    Proposed rule: <one line, AGENTS.md-ready>
    Status: DRAFT - checker verdict pending. Awaiting Kayode tap.
    (The pipeline stamps the real verdict and date onto the Status
    line only after a valid checker PASS. A draft never asserts its
    own PASS - v1.1, Codex finding 5.)
    Nothing auto-applies.

## 9. Tests (synthetic fixtures only — no real transcripts in tests)

1. Planted repeat: the same normalized error 3x across 2 fixture sessions
   MUST surface as a REPEATED pattern with count 3 / sessions 2.
2. Planted secret inside an error excerpt MUST be redacted in every
   output (report, draft inputs, receipts) — grep proves absence.
3. A single-occurrence error MUST NOT surface as a pattern.
4. Checker fail-closed: a stubbed checker returning garbage (no PASS/FAIL
   first line) MUST produce a FAIL outcome and a rejected draft.
5. Template break: a stubbed drafter returning off-template text MUST be
   counted as a drafter failure and never reach the checker.
Tests run against fixture JSONL under tests/fixtures/ with the Ollama
layer stubbed; the real gate runs only in the live run.

## 10. Repo hygiene (publish-ready, NOT published)

Local git repo, branch main, MIT LICENSE, README in the house style
(shipped, not demos; the gate as the headline feature). Committed:
src/, spec/, tests/ (synthetic fixtures only), README, LICENSE.
Gitignored and NEVER committed: reports/, drafts/, receipts/ run outputs
(they quote real session material). No remote. Publishing = Kayode's tap.

## 11. Slices

- Slice 1 (this build): spec, taxonomy, miner, gate, tests, one live run
  over the 14-day bound, report + gated drafts + receipts.
- Slice 2 (later): MacBook transcript store as a second source.
- Slice 3 (later): weekly cadence aligned with the Monday harvest,
  only on Kayode's tap after he reviews Slice 1 output quality.

## 12. Changelog — v1.1 (Codex review response)

Codex (gpt-6-sol, high effort) reviewed v1.0 and returned REJECT with
8 findings (3 Critical, 4 Major, 1 Minor) — preserved verbatim in
spec/CODEX-REVIEW.md. All 8 were accepted; none rebutted. Deltas:

1. (Critical, finding 1 — write allowlist) Outputs resolve under the
   project root only. The miner aborts before any write if the resolved
   output dir overlaps a transcript source dir in either direction.
   Transcript inputs are opened read-only; symlinked input files are
   skipped and counted in the receipt (skipped_symlink_inputs).
2. (Critical, finding 2 — sanitize every field) Secrets screening now
   covers signatures as well as excerpts: a signature with a detector
   hit is replaced by a [REDACTED-SIGNATURE - <detector>] placeholder.
   Draft text is secrets-scanned after the checker verdict; a hit forces
   rejection (fail-closed). Session references remain structural only
   (file stems), and receipts still carry counts and hashes only.
3. (Major, finding 3 — publishable tree) *.log and all run outputs are
   gitignored; fixtures are synthetic-only; tools/precommit_check.py
   scans every committable file for secret patterns (FAKE-labeled
   synthetic values are the only allowlisted hits) and blocks the
   commit on any other hit.
4. (Critical, finding 4 — strict checker grammar) A checker response is
   valid ONLY as exactly `PASS` on a single line, or `FAIL` plus exactly
   one `REASON: ...` line. Extra lines, conflicting tokens, truncation,
   and transport errors are all FAIL. Passed drafts are re-validated
   against the locked template before being written (already in the
   pipeline order; now stated as a requirement).
5. (Major, finding 5 — template honesty) Fixed in section 8: the
   drafter emits a pending status; the pipeline stamps verdict + date.
6. (Major, finding 6 — deduplication) Within a session, same-signature
   signals on ADJACENT records collapse to one occurrence (a paired or
   storm-duplicated emission is one event); raw counts are preserved
   and printed next to deduplicated counts. Thresholds apply to the
   deduplicated counts. The checker prompt requires rules to stay
   scoped to the observed failure mode.
7. (Major, finding 7 — test coverage) Section 9 tests extended:
   T7 strict-grammar contradiction, T8 checker transport failure,
   T9 signature-borne secret, T10 dedup boundary, T11 malformed-JSONL
   tolerance, T12 gate reconciliation (entered = passed + rejected +
   drafter failures). Path-escape behavior is covered by the section-3
   containment check in code review plus T-suite runs against temp
   dirs only.
8. (Minor, finding 8 — bound semantics) The 14-day bound applies to
   FILE mtime; events inside a file may be older. The report header
   states this limitation next to the counts.

Claude re-review of v1.1 remains queued for after the 16:00 ET
2026-12-30 Claude-limit reset.

## 13. Changelog — v1.2 (Codex delta re-review response)

Codex delta re-review of v1.1 (spec/CODEX-REVIEW-V11.md): verdict
REJECT again — finding 8 ADDRESSED, findings 1-7 OPEN with sharper
reasons. Responses:

1. (Finding 1) --out-dir is now confined: without --allow-external-out
   (a test-harness escape hatch), the resolved output dir must be the
   project root or inside it; the source-overlap refusal applies in
   all modes. Symlinked source roots and symlinked intermediate
   directories are rejected (skipped + counted), not just files.
2. (Finding 2) Checker reasons are secrets-scanned (a hit withholds
   the reason). After every artifact is written, a final scan re-reads
   the report, patterns.json, and all drafts and force-redacts any
   detector hit in place; the count lands in the receipt
   (artifact_redactions). Draft filenames are structural only
   (pattern id + taxonomy class); session refs are file stems.
3. (Finding 3) tools/precommit_check.py is now exercised by tests
   T13/T13b (clean tree passes; a planted non-FAKE pattern hit blocks
   with exit 1), and finding 1's confinement closes the
   arbitrary-output-path half.
4. (Finding 4) Checker grammar tightened: blank lines inside the
   response are no longer ignored — after trimming outer whitespace
   the response must be exactly [PASS] or [FAIL, REASON: ...].
   Passed drafts are re-validated (template + secrets scan) AFTER
   verdict stamping; a failure flips the outcome to rejected.
5. (Finding 5) The gate now verifies the draft's Pattern, Evidence,
   and Examples lines match the pipeline-computed values verbatim;
   any alteration is a drafter failure (test T17).
6. (Finding 6) PARTIALLY ACCEPTED. Dedup strengthened: within a
   session, same-signature signals also collapse when they chain
   within 120 seconds of the previous one (retry storms are one
   episode), in addition to adjacent-record collapse. Timestamps
   policy, now stated: signals without timestamps dedupe on record
   adjacency only, and pattern windows use the timestamps present.
   NOT adopted: collapsing spaced, independent repeats. The miner
   measures agent behavior; two identical blocked commands fifteen
   minutes apart are two decisions, and each is evidence for the
   lesson. The extractor emits exactly one signal per error record,
   so the paired call/result double-count the finding worried about
   cannot occur. Rationale recorded here for the Claude re-review.
7. (Finding 7) Tests extended to 23 checks: T13/T13b precommit,
   T14/T14b out-dir refusals, T15 symlink skip, T16 reason
   sanitization, T17 evidence-line integrity, on top of the v1.1 set.
8. (Finding 8) Addressed in v1.1; confirmed by the delta review.

Status after v1.2: 23/23 checks pass. Codex's two REJECTs and this
response stay in the repo as the review record. Claude re-review of
the full spec remains queued for after the 16:00 ET 2026-12-30 reset.
