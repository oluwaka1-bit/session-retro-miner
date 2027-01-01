#!/usr/bin/env python3
"""Session Retro Miner — Slice 1 (see spec/SPEC.md).

Mines local Claude Code + Codex session transcripts for REPEATED failure
patterns and turns the top patterns into checker-gated lesson DRAFTS.
Read-only against transcript stores. Nothing auto-applies anywhere.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

OLLAMA_URL = os.environ.get("RETRO_MINER_OLLAMA_URL", "http://localhost:11434")
DRAFTER_MODEL = "qwen3:30b"
CHECKER_MODEL = "gpt-oss:20b"
SKIPPED_SYMLINKS = []

# ---------------------------------------------------------------- secrets ---
SECRET_PATTERNS = [
    ("openai-key", re.compile(r"sk-[A-Za-z0-9_\-]{16,}")),
    ("aws-key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github-token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("bearer-token", re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{16,}")),
    ("credential-assignment", re.compile(r"(?i)(password|passwd|api[_\-]?key|secret|token)\s*[:=]\s*\S{8,}")),
    ("private-key", re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{6,}")),
]

def scan_secret(text):
    """Return the detector name if text appears to contain a secret."""
    for name, pat in SECRET_PATTERNS:
        if pat.search(text or ""):
            return name
    return None

def redact_excerpt(text, session_id, limit=300):
    """Return (safe_excerpt, detector_or_None). Zero secret chars survive."""
    hit = scan_secret(text)
    if hit:
        return ("[REDACTED - %s hit in session %s]" % (hit, session_id), hit)
    excerpt = (text or "").strip().replace("\r", " ")
    excerpt = re.sub(r"\s+", " ", excerpt)[:limit]
    return (excerpt, None)

# ------------------------------------------------------------ normalize ---
_PATH_RE = re.compile(r"/(?:[\w.\-]+/)+[\w.\-]*")
_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_HEX_RE = re.compile(r"\b[0-9a-f]{12,}\b")
_TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}:\d{2}(\.\d+)?(z|[+-]\d{2}:?\d{2})?", re.I)
_NUM_RE = re.compile(r"\b\d+(\.\d+)?\b")
_QUOTED_RE = re.compile(r"(['\"]).*?\1")
_EXITCODE_LINE_RE = re.compile(r"^\s*(process exited with code|exit code|exited with code)\s+\S+\s*$", re.I)

def normalize_signature(text):
    """Cluster signature: first meaningful line, aggressively normalized."""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    lines = [ln for ln in lines if ln and not _EXITCODE_LINE_RE.match(ln)]
    first = lines[0] if lines else (text or "").strip()
    s = first.lower()
    s = _UUID_RE.sub("<uuid>", s)
    s = _TS_RE.sub("<ts>", s)
    s = _PATH_RE.sub("<path>", s)
    s = _QUOTED_RE.sub("<q>", s)
    s = _HEX_RE.sub("<hex>", s)
    s = _NUM_RE.sub("<n>", s)
    s = re.sub(r"\s+", " ", s).strip(" .:-*")
    return s[:160] or "<empty>"

# ------------------------------------------------------------- taxonomy ---
# Ordered most-specific first (spec/TAXONOMY.md, AGY research). First match
# wins. Cues match against the normalized signature plus the raw lower text.
CLASS_RULES = [
    ("shell-hook-compound-block", [r"hook blocked", r"blocked by pretooluse hook",
        r"compound command", r"semicolon", r"brain gate", r"multi-command",
        r"chained.*not allowed"]),
    ("codex-exec-resume-stdin-stall", [r"reading additional input from stdin",
        r"reading from stdin", r"waiting for stdin", r"close stdin"]),
    ("apply-patch-approval-prompt", [r"apply_patch.*(yes|approval|confirm)",
        r"explicit yes", r"approve patch"]),
    ("headless-approval-prompt", [r"waiting for approval", r"waiting for your yes",
        r"approval required", r"needs your approval", r"interactive prompt",
        r"approve one retry", r"wait for yes"]),
    ("edit-old-text-mismatch", [r"old_text", r"old_string", r"does not match",
        r"no match found", r"string to replace not found", r"search block.*not found"]),
    ("stale-memory-status", [r"stale status", r"reported from memory",
        r"not actually running"]),
    ("oversized-tool-output", [r"output truncated", r"truncated", r"exceeds maximum",
        r"max_output_tokens", r"too large", r"oversized"]),
    ("engine-quota-rate-limit", [r"usage limit", r"weekly limit", r"quota",
        r"rate limit", r"too many requests", r"\b429\b", r"insufficient_quota",
        r"limit reached", r"resets at", r"credit balance"]),
    ("silent-hang-timeout", [r"timed out", r"etimedout", r"deadline exceeded",
        r"\btimeout\b", r"no output", r"killed after"]),
    ("json-parse-error", [r"jsondecodeerror", r"unexpected token", r"invalid json",
        r"unexpected end of json", r"json.*parse.*(error|fail)"]),
    ("command-not-found", [r"command not found", r"exit code 127",
        r"executable file not found"]),
    ("file-or-path-not-found", [r"no such file or directory", r"enoent",
        r"filenotfounderror", r"path does not exist", r"cannot find (file|directory|path|module)"]),
    ("permission-denied", [r"permission denied", r"eacces", r"eperm",
        r"operation not permitted", r"resource not accessible by integration",
        r"\b403\b", r"\b401\b", r"unauthorized", r"forbidden", r"protected path"]),
    ("network-error", [r"econnrefused", r"econnreset", r"enotfound",
        r"could not resolve host", r"connection (refused|reset|closed|aborted)",
        r"(tls|ssl).*(handshake|certificate|verify)", r"certificate"]),
]
_COMPILED_RULES = [(name, [re.compile(c) for c in cues]) for name, cues in CLASS_RULES]

def classify(signature, raw_text):
    hay = (signature + " " + (raw_text or "").lower()[:400])
    for name, pats in _COMPILED_RULES:
        for pat in pats:
            if pat.search(hay):
                return name
    return "other"

# ----------------------------------------------------------- extraction ---
CORRECTION_RE = re.compile(
    r"(?i)\b(no+\b|don'?t|stop|wrong|again\b|i said|not what i asked|"
    r"that'?s not|you didn'?t|i asked for|instead of|why did you)")

def flatten_text(content):
    """Flatten Claude/Codex content payloads (str | list | dict) to text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if isinstance(block.get("text"), str):
                    parts.append(block["text"])
                elif isinstance(block.get("content"), (str, list)):
                    parts.append(flatten_text(block["content"]))
        return "\n".join(p for p in parts if p)
    if isinstance(content, dict):
        if isinstance(content.get("text"), str):
            return content["text"]
        return json.dumps(content)[:2000]
    return str(content)

def make_signal(engine, session, ts, kind, text, tool=None, idx=None):
    return {"engine": engine, "session": session, "ts": ts, "kind": kind,
            "tool": tool, "text": text or "", "idx": idx}

def iter_claude_signals(path):
    session = path.stem
    tool_by_id = {}
    seen_assistant = False
    rec_idx = -1
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            rec_idx += 1
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            ts = rec.get("timestamp")
            msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
            content = msg.get("content")
            if rec.get("isApiErrorMessage"):
                yield make_signal("claude", session, ts, "error", flatten_text(content), idx=rec_idx)
                continue
            if isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    btype = block.get("type")
                    if btype == "tool_use":
                        seen_assistant = True
                        if block.get("id"):
                            tool_by_id[block["id"]] = block.get("name")
                    elif btype == "tool_result" and block.get("is_error"):
                        tool = tool_by_id.get(block.get("tool_use_id"))
                        yield make_signal("claude", session, ts, "error",
                                          flatten_text(block.get("content")), tool, idx=rec_idx)
            if msg.get("role") == "user":
                text = flatten_text(content)
                if seen_assistant and text and not text.startswith("<") \
                        and CORRECTION_RE.search(text[:400]):
                    yield make_signal("claude", session, ts, "correction", text, idx=rec_idx)
            if msg.get("role") == "assistant":
                seen_assistant = True

_EXIT_MARKER_RE = re.compile(
    r"(?i)(process exited with code|exit code|exited with code)\s+(-?\d+)")
_ERROR_TEXT_RE = re.compile(
    r"(?i)\b(error|failed|failure|exception|traceback|blocked|denied)\b")

def iter_codex_signals(path):
    session = path.stem
    seen_assistant = False
    rec_idx = -1
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            rec_idx += 1
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            ts = rec.get("timestamp")
            payload = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}
            ptype = payload.get("type", "")
            rtype = rec.get("type", "")
            if ptype in ("function_call_output", "custom_tool_call_output"):
                seen_assistant = True
                out = flatten_text(payload.get("output"))
                m = _EXIT_MARKER_RE.search(out)
                if (m and m.group(2) not in ("0",)) or \
                        (not m and _ERROR_TEXT_RE.search(out) and len(out) < 4000):
                    yield make_signal("codex", session, ts, "error", out, "exec", idx=rec_idx)
            elif rtype == "event_msg" and ("error" in ptype or "fail" in ptype):
                text = payload.get("message") or flatten_text(payload)
                yield make_signal("codex", session, ts, "error", text, idx=rec_idx)
            elif ptype == "message" and payload.get("role") == "user":
                text = flatten_text(payload.get("content"))
                if seen_assistant and text and CORRECTION_RE.search(text[:400]):
                    yield make_signal("codex", session, ts, "correction", text, idx=rec_idx)
            elif ptype in ("function_call", "custom_tool_call", "message") \
                    and payload.get("role") != "user":
                seen_assistant = True

# ------------------------------------------------------------ clustering ---
def cluster_signals(signals):
    clusters = {}
    last_kept = {}
    for sig in signals:
        signature = normalize_signature(sig["text"])
        hit = scan_secret(signature)
        if hit:
            signature = "[REDACTED-SIGNATURE - %s]" % hit
        key = (signature, sig["kind"])
        cl = clusters.get(key)
        if cl is None:
            cl = {"id": None, "signature": signature, "kind": sig["kind"],
                  "cls": classify(signature, sig["text"]), "count": 0, "raw_count": 0,
                  "sessions": set(), "engines": Counter(), "tools": Counter(),
                  "examples": [], "first_ts": sig.get("ts"), "last_ts": sig.get("ts")}
            clusters[key] = cl
        cl["raw_count"] += 1
        dedup_key = (sig["session"], signature, sig["kind"])
        idx = sig.get("idx")
        prev = last_kept.get(dedup_key)
        collapse = False
        if prev is not None:
            if idx is not None and prev[0] is not None and idx == prev[0] + 1:
                collapse = True
            elif prev[1] and sig.get("ts"):
                try:
                    dt = abs((datetime.fromisoformat(sig["ts"].replace("Z", "+00:00"))
                              - datetime.fromisoformat(prev[1].replace("Z", "+00:00"))).total_seconds())
                    collapse = dt <= 120
                except Exception:
                    collapse = False
        last_kept[dedup_key] = (idx, sig.get("ts"))
        if collapse:
            continue
        cl["count"] += 1
        cl["sessions"].add(sig["session"])
        cl["engines"][sig["engine"]] += 1
        if sig.get("tool"):
            cl["tools"][sig["tool"]] += 1
        if sig.get("ts"):
            if cl["first_ts"] is None or sig["ts"] < cl["first_ts"]:
                cl["first_ts"] = sig["ts"]
            if cl["last_ts"] is None or sig["ts"] > cl["last_ts"]:
                cl["last_ts"] = sig["ts"]
        if len(cl["examples"]) < 3:
            excerpt, _hit = redact_excerpt(sig["text"], sig["session"])
            cl["examples"].append({"session": sig["session"],
                                   "engine": sig["engine"], "excerpt": excerpt})
    out = []
    for cl in clusters.values():
        cl["sessions"] = sorted(cl["sessions"])
        cl["session_count"] = len(cl["sessions"])
        cl["engines"] = dict(cl["engines"])
        cl["tools"] = dict(cl["tools"])
        out.append(cl)
    out.sort(key=lambda c: (-c["count"], -c["session_count"], c["signature"]))
    for i, cl in enumerate(out, 1):
        cl["id"] = "P%02d" % i
    return out

# ----------------------------------------------------------------- gate ---
def ollama_chat(model, prompt, temperature=0.0, timeout=600):
    body = json.dumps({"model": model, "stream": False,
                       "options": {"temperature": temperature},
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(OLLAMA_URL + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode())
    return (data.get("message") or {}).get("content", "")

REQUIRED_LABELS = ["LESSON DRAFT", "Pattern:", "Evidence:", "Examples:",
                   "Lesson:", "Proposed rule:", "Status:"]

def template_ok(text):
    if not text:
        return False
    pos = -1
    for label in REQUIRED_LABELS:
        idx = text.find(label)
        if idx < 0 or idx < pos:
            return False
        pos = idx
    rule_lines = [ln for ln in text.splitlines() if ln.startswith("Proposed rule:")]
    return len(rule_lines) == 1 and len(rule_lines[0]) > len("Proposed rule: ") + 8

DRAFTER_PROMPT = """You are the lesson drafter for Session Retro Miner.
A repeated failure pattern was mined from local coding-agent transcripts.
Write ONE lesson draft using EXACTLY the template below. Fill in the
Lesson (2-4 sentences, strictly bound to the evidence given — invent
nothing) and the Proposed rule (ONE line, specific and actionable).
Keep every other line exactly as given. Output only the completed template.

TEMPLATE:
LESSON DRAFT - {pid}
Pattern: {cls} - {signature}
Evidence: {count} occurrences across {sessions} sessions ({engines}), {first} to {last}
Examples: {examples}
Lesson: <your 2-4 sentences>
Proposed rule: <your one line>
Status: DRAFT - checker verdict pending. Awaiting Kayode's tap. Nothing auto-applies.

EVIDENCE EXCERPTS (already secrets-scanned):
{excerpts}
"""

CHECKER_PROMPT = """You are the fail-closed checker for Session Retro Miner.
You are given pattern evidence and a lesson draft written by another model.
Judge ONLY against these criteria:
1. The lesson is fully supported by the cited evidence (no invented facts).
2. The proposed rule is specific and actionable, not a platitude.
3. The rule does not overreach the evidence (no global bans from few hits)
   and stays scoped to the observed failure mode only.
4. The rule is safe and general: no secrets, no personal data, and it must
   not weaken any existing safety gate.
Your reply's FIRST line must be exactly PASS or exactly FAIL.
If FAIL, add one line: REASON: <one line>.
No other format is accepted; anything else is scored FAIL.

PATTERN: {cls} - {signature}
COUNT: {count} occurrences across {sessions} sessions
EVIDENCE EXCERPTS:
{excerpts}

DRAFT:
{draft}
"""

def run_gate(patterns, chat_fn=ollama_chat, run_date=""):
    """Returns list of gate result dicts, one per entered pattern."""
    results = []
    for p in patterns:
        excerpts = "\n".join("- [%s/%s] %s" % (e["engine"], e["session"], e["excerpt"])
                             for e in p["examples"]) or "- (none)"
        example_refs = ", ".join(sorted(set(e["session"] for e in p["examples"]))) or "(none)"
        engines = ", ".join(sorted(p["engines"].keys()))
        prompt = DRAFTER_PROMPT.format(
            pid=p["id"], cls=p["cls"], signature=p["signature"],
            count=p["count"], sessions=p["session_count"], engines=engines,
            first=(p["first_ts"] or "?")[:10], last=(p["last_ts"] or "?")[:10],
            examples=example_refs, excerpts=excerpts)
        try:
            draft = chat_fn(DRAFTER_MODEL, prompt, 0.2)
        except Exception as exc:
            results.append({"id": p["id"], "outcome": "drafter_failure",
                            "reason": "drafter call failed: %s" % exc, "draft": None})
            continue
        if not template_ok(draft):
            results.append({"id": p["id"], "outcome": "drafter_failure",
                            "reason": "draft broke the locked template", "draft": None})
            continue
        expected_lines = [
            "Pattern: %s - %s" % (p["cls"], p["signature"]),
            "Evidence: %d occurrences across %d sessions (%s), %s to %s" % (
                p["count"], p["session_count"], engines,
                (p["first_ts"] or "?")[:10], (p["last_ts"] or "?")[:10]),
            "Examples: %s" % example_refs]
        if any(ln not in draft for ln in expected_lines):
            results.append({"id": p["id"], "outcome": "drafter_failure",
                            "reason": "draft altered pipeline-computed evidence lines", "draft": None})
            continue
        cprompt = CHECKER_PROMPT.format(
            cls=p["cls"], signature=p["signature"], count=p["count"],
            sessions=p["session_count"], excerpts=excerpts, draft=draft)
        verdict, reason = "FAIL", "checker produced no usable verdict (fail-closed)"
        try:
            resp = chat_fn(CHECKER_MODEL, cprompt, 0.0)
            lines = [ln.strip() for ln in (resp or "").strip().splitlines()]
            if lines == ["PASS"]:
                verdict, reason = "PASS", ""
            elif len(lines) == 2 and lines[0] == "FAIL" and lines[1].upper().startswith("REASON:"):
                verdict = "FAIL"
                reason = lines[1][7:].strip() or "checker FAIL (empty reason)"
                if scan_secret(reason):
                    reason = "checker reason withheld (secret pattern detected)"
            elif lines and lines[0] == "FAIL":
                verdict, reason = "FAIL", "checker FAIL (missing or malformed REASON line)"
            else:
                verdict, reason = "FAIL", "checker verdict violated strict grammar (fail-closed)"
        except Exception as exc:
            verdict, reason = "FAIL", "checker call failed: %s (fail-closed)" % exc
        if scan_secret(draft):
            verdict, reason = "FAIL", "secret pattern detected in draft text (fail-closed)"
        draft = draft.replace("checker verdict pending",
                              "checker %s on %s" % (verdict, run_date))
        if verdict == "PASS" and (not template_ok(draft) or scan_secret(draft)):
            verdict, reason = "FAIL", "passed draft failed post-stamp revalidation (fail-closed)"
        results.append({"id": p["id"],
                        "outcome": "passed" if verdict == "PASS" else "rejected",
                        "reason": reason, "draft": draft})
    return results

# --------------------------------------------------------------- report ---
def pattern_block(p, gate_outcome=None):
    lines = []
    lines.append("### %s - %s" % (p["id"], p["cls"]))
    lines.append("- Signature: `%s`" % p["signature"])
    lines.append("- Signal kind: %s%s" % (p["kind"],
                 " (HEURISTIC - user-correction detection)" if p["kind"] == "correction" else ""))
    lines.append("- Occurrences: %d across %d sessions (%d raw signals before adjacent-duplicate collapse)" % (p["count"], p["session_count"], p.get("raw_count", p["count"])))
    lines.append("- Engines: %s" % ", ".join("%s x%d" % kv for kv in sorted(p["engines"].items())))
    if p["tools"]:
        lines.append("- Tools: %s" % ", ".join("%s x%d" % kv for kv in sorted(p["tools"].items())))
    lines.append("- Window: %s to %s" % ((p["first_ts"] or "?")[:10], (p["last_ts"] or "?")[:10]))
    if gate_outcome:
        lines.append("- Gate: %s%s" % (gate_outcome["outcome"],
                     (" - " + gate_outcome["reason"]) if gate_outcome.get("reason") else ""))
    lines.append("- Examples:")
    for e in p["examples"]:
        lines.append("  - [%s] %s - %s" % (e["engine"], e["session"], e["excerpt"]))
    return "\n".join(lines)

def write_report(path_md, path_json, meta, patterns, gate_map):
    rep, emg = [], []
    for p in patterns:
        if p["count"] >= 3 and p["session_count"] >= 2:
            rep.append(p)
        elif p["count"] == 2:
            emg.append(p)
    doc = {"meta": meta,
           "patterns": [{k: v for k, v in p.items()} for p in patterns],
           "gate": gate_map}
    path_json.write_text(json.dumps(doc, indent=2, default=str))
    out = []
    out.append("# Session Retro Miner - Patterns Report")
    out.append("")
    out.append("Run: %s - Bound: last %d days (%s to %s)" % (
        meta["run_id"], meta["days"], meta["bound_from"], meta["bound_to"]))
    out.append("Sources (read-only): Claude %d files / %d signals - Codex %d files / %d signals" % (
        meta["claude_files"], meta["claude_signals"], meta["codex_files"], meta["codex_signals"]))
    out.append("Bound note: the day bound applies to file mtime; events inside a file may be older (spec section 3, v1.1).")
    out.append("Counts are deduplicated: same-signature signals on adjacent records within a session collapse to one occurrence; raw counts are shown per pattern.")
    out.append("Clusters: %d total - %d repeated patterns - %d emerging" % (
        len(patterns), len(rep), len(emg)))
    out.append("Gate: %d entered - %d passed - %d rejected - %d drafter failures" % (
        meta["gate_entered"], meta["gate_passed"], meta["gate_rejected"], meta["gate_drafter_failures"]))
    out.append("")
    out.append("## Repeated patterns (>= 3 occurrences, >= 2 sessions)")
    out.append("")
    for p in rep:
        out.append(pattern_block(p, gate_map.get(p["id"])))
        out.append("")
    out.append("## Emerging (exactly 2 occurrences - reported, never drafted)")
    out.append("")
    for p in emg:
        out.append(pattern_block(p))
        out.append("")
    path_md.write_text("\n".join(out))
    return rep, emg

# ----------------------------------------------------------------- main ---
def _has_symlink_ancestor(root, f):
    try:
        rel = f.relative_to(root)
    except ValueError:
        return True
    cur = root
    for part in rel.parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False

def collect_files(roots, days, now_ts):
    cutoff = now_ts - days * 86400
    found = []
    for root in roots:
        if not root.exists():
            continue
        if root.is_symlink():
            SKIPPED_SYMLINKS.append(str(root))
            continue
        for f in root.rglob("*.jsonl"):
            try:
                if f.is_symlink() or _has_symlink_ancestor(root, f):
                    SKIPPED_SYMLINKS.append(str(f))
                    continue
                if f.stat().st_mtime >= cutoff:
                    found.append(f)
            except OSError:
                continue
    return sorted(found)

def main(argv=None):
    ap = argparse.ArgumentParser(description="Session Retro Miner - Slice 1")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--claude-dir", default=str(Path.home() / ".claude" / "projects"))
    ap.add_argument("--codex-dir", default=str(Path.home() / ".codex" / "sessions"))
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--no-gate", action="store_true")
    ap.add_argument("--allow-external-out", action="store_true")
    args = ap.parse_args(argv)
    out_dir = Path(args.out_dir).resolve()
    project_root = Path(__file__).resolve().parent.parent
    if not args.allow_external_out and out_dir != project_root and project_root not in out_dir.parents:
        print("REFUSING: --out-dir must be the project root or inside it (test harnesses may pass --allow-external-out)", file=sys.stderr)
        return 2
    for src in (Path(args.claude_dir).resolve(), Path(args.codex_dir).resolve()):
        if out_dir == src or src in out_dir.parents or out_dir in src.parents:
            print("REFUSING: output dir overlaps a transcript source dir", file=sys.stderr)
            return 2
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%SZ")
    signals, counts = [], {"claude_files": 0, "codex_files": 0,
                           "claude_signals": 0, "codex_signals": 0}
    cfiles = collect_files([Path(args.claude_dir)], args.days, now.timestamp())
    xfiles = collect_files([Path(args.codex_dir)], args.days, now.timestamp())
    counts["claude_files"], counts["codex_files"] = len(cfiles), len(xfiles)
    for f in cfiles:
        got = list(iter_claude_signals(f))
        counts["claude_signals"] += len(got); signals.extend(got)
    for f in xfiles:
        got = list(iter_codex_signals(f))
        counts["codex_signals"] += len(got); signals.extend(got)
    patterns = cluster_signals(signals)
    repeated = [p for p in patterns if p["count"] >= 3 and p["session_count"] >= 2]
    gate_targets = [p for p in repeated if p["kind"] == "error"][:args.top]
    gate_results = []
    if gate_targets and not args.no_gate:
        gate_results = run_gate(gate_targets, run_date=now.strftime("%Y-%m-%d"))
    gate_map = {r["id"]: {"outcome": r["outcome"], "reason": r["reason"]} for r in gate_results}
    drafts_dir = out_dir / "drafts"; rejected_dir = drafts_dir / "rejected"
    drafts_dir.mkdir(parents=True, exist_ok=True); rejected_dir.mkdir(parents=True, exist_ok=True)
    by_id = {p["id"]: p for p in patterns}
    for r in gate_results:
        if not r.get("draft"):
            continue
        name = "%s-%s.md" % (r["id"], by_id[r["id"]]["cls"])
        target = drafts_dir / name if r["outcome"] == "passed" else rejected_dir / name
        text = r["draft"]
        if r["outcome"] == "rejected":
            text += "\nChecker reason: %s\n" % r["reason"]
        target.write_text(text if text.endswith("\n") else text + "\n")
    meta = {"run_id": run_id, "days": args.days,
            "bound_from": (now - timedelta(days=args.days)).strftime("%Y-%m-%d"),
            "bound_to": now.strftime("%Y-%m-%d"),
            "gate_entered": len(gate_results),
            "gate_passed": sum(1 for r in gate_results if r["outcome"] == "passed"),
            "gate_rejected": sum(1 for r in gate_results if r["outcome"] == "rejected"),
            "gate_drafter_failures": sum(1 for r in gate_results if r["outcome"] == "drafter_failure"),
            "drafter_model": DRAFTER_MODEL, "checker_model": CHECKER_MODEL, **counts}
    reports_dir = out_dir / "reports"; reports_dir.mkdir(parents=True, exist_ok=True)
    report_md = reports_dir / "patterns-report.md"; report_json = reports_dir / "patterns.json"
    write_report(report_md, report_json, meta, patterns, gate_map)
    artifact_redactions = 0
    for apath in [report_md, report_json] + sorted(drafts_dir.rglob("*.md")):
        try:
            atext = apath.read_text(errors="replace")
        except OSError:
            continue
        cleaned, n_hits = atext, 0
        for _dname, pat in SECRET_PATTERNS:
            cleaned, k = pat.subn("[REDACTED]", cleaned)
            n_hits += k
        if n_hits:
            apath.write_text(cleaned)
            artifact_redactions += n_hits
    report_hash = hashlib.sha256(report_md.read_bytes()).hexdigest()
    receipt = {**meta, "clusters": len(patterns), "repeated": len(repeated),
               "skipped_symlink_inputs": len(SKIPPED_SYMLINKS),
               "artifact_redactions": artifact_redactions,
               "report_sha256": report_hash, "finished_at": datetime.now(timezone.utc).isoformat()}
    receipts_dir = out_dir / "receipts"; receipts_dir.mkdir(parents=True, exist_ok=True)
    (receipts_dir / ("receipt-%s.json" % run_id)).write_text(json.dumps(receipt, indent=2))
    print(json.dumps(receipt, indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main())
