#!/usr/bin/env python3
"""Slice 1 tests for Session Retro Miner (spec section 9).
Synthetic fixtures only; the Ollama layer is stubbed for gate tests.
Run: python3 tests/run_tests.py  (exit 0 = all pass)
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "retro_miner.py"
FIX = ROOT / "tests" / "fixtures"
FAKE_SECRET = "sk-FAKEPLANTEDSECRET0000000001"
RESULTS = []

def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print("%s %s %s" % ("PASS" if ok else "FAIL", name, detail))

def run_miner(claude_dir, codex_dir, out_dir):
    cmd = [sys.executable, str(SRC), "--days", "3650", "--no-gate", "--allow-external-out",
           "--claude-dir", str(claude_dir), "--codex-dir", str(codex_dir),
           "--out-dir", str(out_dir)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads((Path(out_dir) / "reports" / "patterns.json").read_text())

def main():
    empty = Path(tempfile.mkdtemp())
    # --- Test 1: planted repeat surfaces with exact counts (claude only)
    out1 = Path(tempfile.mkdtemp())
    doc = run_miner(FIX / "claude", empty, out1)
    hook = [p for p in doc["patterns"] if "hook blocked" in p["signature"]]
    check("T1 planted repeat surfaces (3x, 2 sessions)",
          len(hook) == 1 and hook[0]["count"] == 3 and hook[0]["session_count"] == 2
          and hook[0]["cls"] == "shell-hook-compound-block",
          json.dumps(hook[0] if hook else {}))
    # --- Test 1b: codex occurrence joins the same cluster cross-engine
    out1b = Path(tempfile.mkdtemp())
    doc_b = run_miner(FIX / "claude", FIX / "codex", out1b)
    hook_b = [p for p in doc_b["patterns"] if "hook blocked" in p["signature"]]
    check("T1b cross-engine cluster (4x, 3 sessions, both engines)",
          len(hook_b) == 1 and hook_b[0]["count"] == 4 and hook_b[0]["session_count"] == 3
          and set(hook_b[0]["engines"].keys()) == {"claude", "codex"},
          json.dumps(hook_b[0] if hook_b else {}))
    # --- Test 2: planted secret redacted in every output artifact
    blob = ""
    for f in sorted(out1b.rglob("*")):
        if f.is_file():
            blob += f.read_text(errors="replace")
    check("T2 planted secret absent from all outputs", FAKE_SECRET not in blob)
    check("T2b redaction marker present", "[REDACTED" in blob)
    # --- Test 3: single-occurrence error never surfaces in the report
    report = (out1b / "reports" / "patterns-report.md").read_text()
    check("T3 single occurrence not in report",
          "something totally unique happened once" not in report)
    # --- correction heuristic is captured and labeled
    corr = [p for p in doc_b["patterns"] if p["kind"] == "correction"]
    check("T3b correction signal captured (heuristic kind)", len(corr) >= 1)

    # --- Gate tests with a stubbed Ollama layer
    sys.path.insert(0, str(ROOT / "src"))
    import retro_miner as rm
    pattern = {"id": "P01", "cls": "shell-hook-compound-block",
               "signature": "error: hook blocked: compound command",
               "count": 5, "session_count": 3,
               "engines": {"claude": 5},
               "examples": [{"engine": "claude", "session": "s1",
                             "excerpt": "Error: hook blocked: compound command"}],
               "first_ts": "2026-12-20T00:00:00Z", "last_ts": "2026-12-29T00:00:00Z"}
    good_draft = ("LESSON DRAFT - P01\n"
                  "Pattern: shell-hook-compound-block - error: hook blocked: compound command\n"
                  "Evidence: 5 occurrences across 3 sessions (claude), 2026-12-20 to 2026-12-29\n"
                  "Examples: s1\n"
                  "Lesson: Headless sessions die when commands are chained. The hook blocks them every time.\n"
                  "Proposed rule: In headless sessions, issue one simple command per tool call - never chain with semicolons.\n"
                  "Status: DRAFT - checker verdict pending. Awaiting Kayode's tap. Nothing auto-applies.\n")
    # Test 4: checker garbage verdict -> fail-closed rejection
    def chat_garbage(model, prompt, temp=0.0):
        return good_draft if model == rm.DRAFTER_MODEL else "I think this looks fine overall."
    res = rm.run_gate([pattern], chat_fn=chat_garbage, run_date="2026-12-30")
    check("T4 checker garbage verdict fails closed",
          res[0]["outcome"] == "rejected", res[0]["outcome"])
    # Test 5: off-template draft -> drafter failure, checker never called
    calls = {"checker": 0}
    def chat_bad_draft(model, prompt, temp=0.0):
        if model == rm.DRAFTER_MODEL:
            return "total garbage with no template at all"
        calls["checker"] += 1
        return "PASS"
    res = rm.run_gate([pattern], chat_fn=chat_bad_draft, run_date="2026-12-30")
    check("T5 off-template draft is a drafter failure, checker untouched",
          res[0]["outcome"] == "drafter_failure" and calls["checker"] == 0,
          res[0]["outcome"])
    # Test 6: clean PASS path + FAIL-with-reason path
    def chat_pass(model, prompt, temp=0.0):
        return good_draft if model == rm.DRAFTER_MODEL else "PASS"
    res = rm.run_gate([pattern], chat_fn=chat_pass, run_date="2026-12-30")
    check("T6 checker PASS passes the draft", res[0]["outcome"] == "passed", res[0]["outcome"])
    def chat_fail(model, prompt, temp=0.0):
        return good_draft if model == rm.DRAFTER_MODEL else "FAIL\nREASON: rule overreaches the evidence"
    res = rm.run_gate([pattern], chat_fn=chat_fail, run_date="2026-12-30")
    check("T6b checker FAIL stores the reason",
          res[0]["outcome"] == "rejected" and "overreaches" in res[0]["reason"],
          res[0]["reason"])
    # --- v1.1 tests (Codex finding 7)
    # T7: PASS followed by contradictory text violates strict grammar
    def chat_contradict(model, prompt, temp=0.0):
        return good_draft if model == rm.DRAFTER_MODEL else "PASS\nFAIL\nREASON: contradictory"
    res = rm.run_gate([pattern], chat_fn=chat_contradict, run_date="2026-12-30")
    check("T7 PASS+contradiction fails strict grammar",
          res[0]["outcome"] == "rejected" and "strict grammar" in res[0]["reason"], res[0]["reason"])
    # T8: checker transport failure -> fail-closed rejection
    def chat_timeout(model, prompt, temp=0.0):
        if model == rm.DRAFTER_MODEL:
            return good_draft
        raise RuntimeError("simulated timeout")
    res = rm.run_gate([pattern], chat_fn=chat_timeout, run_date="2026-12-30")
    check("T8 checker exception fails closed",
          res[0]["outcome"] == "rejected" and "fail-closed" in res[0]["reason"], res[0]["reason"])
    # T9: secret in the signature line itself is redacted at cluster level
    sig_text = "Error: auth failed for key " + FAKE_SECRET + " now"
    sigs = [rm.make_signal("claude", "sess-x", "2026-12-28T00:00:00Z", "error", sig_text, idx=0),
            rm.make_signal("claude", "sess-x", "2026-12-28T01:00:00Z", "error", sig_text, idx=5),
            rm.make_signal("claude", "sess-y", "2026-12-29T00:00:00Z", "error", sig_text, idx=0)]
    cl = rm.cluster_signals(sigs)
    check("T9 signature-borne secret redacted",
          len(cl) == 1 and FAKE_SECRET not in cl[0]["signature"]
          and "REDACTED-SIGNATURE" in cl[0]["signature"] and cl[0]["count"] == 3,
          cl[0]["signature"] if cl else "no cluster")
    # T10: adjacent duplicates collapse (dedup boundary)
    import tempfile as _tf
    droot = Path(_tf.mkdtemp())
    (droot / "claude").mkdir()
    err = "Error: dedup probe failure"
    def claude_line(role, content):
        return json.dumps({"type": role, "timestamp": "2026-12-29T00:00:00Z",
                           "message": {"role": role, "content": content}})
    tu = [{ "type": "tool_use", "id": "t1", "name": "Bash", "input": {}}]
    tr = [{ "type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": err}]
    (droot / "claude" / "session-d.jsonl").write_text("\n".join([
        claude_line("user", "go"), claude_line("assistant", tu),
        claude_line("user", tr), claude_line("user", tr)]) + "\n")
    (droot / "claude" / "session-e.jsonl").write_text("\n".join([
        claude_line("user", "go"), claude_line("assistant", tu),
        claude_line("user", tr)]) + "\n")
    out10 = Path(_tf.mkdtemp())
    doc10 = run_miner(droot / "claude", empty, out10)
    dd = [q for q in doc10["patterns"] if "dedup probe" in q["signature"]]
    check("T10 adjacent duplicates collapse (deduped 2, raw 3)",
          len(dd) == 1 and dd[0]["count"] == 2 and dd[0]["raw_count"] == 3
          and dd[0]["session_count"] == 2, json.dumps(dd[0] if dd else {}))
    # T11: malformed JSONL lines are tolerated
    (droot / "claude" / "session-f.jsonl").write_text(
        "{not json at all\n" + claude_line("assistant", tu) + "\n" +
        claude_line("user", [{ "type": "tool_result", "tool_use_id": "t1",
                                "is_error": True, "content": "Error: lone malformed-file error"}]) + "\n")
    out11 = Path(_tf.mkdtemp())
    doc11 = run_miner(droot / "claude", empty, out11)
    lone = [q for q in doc11["patterns"] if "lone malformed-file" in q["signature"]]
    check("T11 malformed JSONL tolerated", len(lone) == 1 and lone[0]["count"] == 1)
    # T12: gate reconciliation - entered = passed + rejected + drafter failures
    import re as _re
    def make_pat(pid):
        q = dict(pattern); q["id"] = pid; return q
    def chat_mixed(model, prompt, temp=0.0):
        m = _re.search(r"LESSON DRAFT - (P\d+)", prompt)
        pid = m.group(1) if m else "P01"
        if model == rm.DRAFTER_MODEL:
            if pid == "P03":
                return "garbage, no template"
            return good_draft.replace("P01", pid)
        return "PASS" if "P01" in prompt else "FAIL\nREASON: not supported"
    res = rm.run_gate([make_pat("P01"), make_pat("P02"), make_pat("P03")],
                      chat_fn=chat_mixed, run_date="2026-12-30")
    tally = {"passed": 0, "rejected": 0, "drafter_failure": 0}
    for r in res:
        tally[r["outcome"]] += 1
    check("T12 gate reconciliation (1/1/1 of 3)",
          len(res) == 3 and tally == {"passed": 1, "rejected": 1, "drafter_failure": 1},
          json.dumps(tally))
    # --- v1.2 tests (Codex delta review)
    # T13: precommit guard passes clean tree, blocks a planted non-FAKE hit
    pc = subprocess.run([sys.executable, str(ROOT / "tools" / "precommit_check.py")],
                        capture_output=True, text=True, timeout=120)
    check("T13 precommit clean on the real tree", pc.returncode == 0, pc.stdout.strip()[-80:])
    planted = ROOT / "tools" / "_planted_bad.txt"
    planted.write_text("api_key = sk-" + "X" * 24 + "\n")
    try:
        pc2 = subprocess.run([sys.executable, str(ROOT / "tools" / "precommit_check.py")],
                             capture_output=True, text=True, timeout=120)
        blocked = pc2.returncode == 1
    finally:
        planted.unlink()
    check("T13b precommit blocks a planted secret-pattern file", blocked)
    # T14: out-dir confinement and source-overlap refusals (exit 2)
    def miner_rc(extra, out_dir):
        cmd = [sys.executable, str(SRC), "--days", "3650", "--no-gate",
               "--claude-dir", str(FIX / "claude"), "--codex-dir", str(empty),
               "--out-dir", str(out_dir)] + extra
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120).returncode
    check("T14 external out-dir refused without the flag", miner_rc([], Path(tempfile.mkdtemp())) == 2)
    check("T14b out-dir inside a source store refused even with the flag",
          miner_rc(["--allow-external-out"], FIX / "claude") == 2)
    # T15: symlinked input file is skipped and counted in the receipt
    import os as _os
    sroot = Path(tempfile.mkdtemp())
    (sroot / "real.jsonl").write_text((FIX / "claude" / "session-a.jsonl").read_text())
    _os.symlink(FIX / "claude" / "session-b.jsonl", sroot / "linked.jsonl")
    sout = Path(tempfile.mkdtemp())
    proc = subprocess.run([sys.executable, str(SRC), "--days", "3650", "--no-gate",
                           "--allow-external-out", "--claude-dir", str(sroot),
                           "--codex-dir", str(empty), "--out-dir", str(sout)],
                          capture_output=True, text=True, timeout=300)
    receipt = json.loads(proc.stdout)
    check("T15 symlinked input skipped + counted",
          proc.returncode == 0 and receipt.get("skipped_symlink_inputs", 0) >= 1
          and receipt.get("claude_files") == 1, json.dumps(receipt)[:200])
    # T16: a secret inside a checker REASON is withheld
    def chat_reason_leak(model, prompt, temp=0.0):
        if model == rm.DRAFTER_MODEL:
            return good_draft
        return "FAIL\nREASON: saw key sk-" + "Y" * 24 + " in evidence"
    res = rm.run_gate([pattern], chat_fn=chat_reason_leak, run_date="2026-12-30")
    check("T16 checker reason sanitized",
          res[0]["outcome"] == "rejected" and "Y" * 24 not in res[0]["reason"]
          and "withheld" in res[0]["reason"], res[0]["reason"])
    # T17: drafter altering the evidence line is a drafter failure
    def chat_alter_evidence(model, prompt, temp=0.0):
        if model == rm.DRAFTER_MODEL:
            return good_draft.replace("5 occurrences", "99 occurrences")
        return "PASS"
    res = rm.run_gate([pattern], chat_fn=chat_alter_evidence, run_date="2026-12-30")
    check("T17 altered evidence line is a drafter failure",
          res[0]["outcome"] == "drafter_failure" and "evidence" in res[0]["reason"], res[0]["reason"])
    failed = [r for r in RESULTS if not r[1]]
    print("\n%d/%d checks passed" % (len(RESULTS) - len(failed), len(RESULTS)))
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
