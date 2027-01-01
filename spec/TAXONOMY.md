# Session Retro Miner — Failure Pattern Taxonomy

> **Ordering Note:** Failure classes in this taxonomy are ordered from **most specific to most general**. Classifiers MUST evaluate classes in top-to-bottom order and assign the **first matching class** so that specialized fleet and tool signatures (such as `shell-hook-compound-block`, `codex-exec-resume-stdin-stall`, or `apply-patch-approval-prompt`) take precedence over broader OS, transport, or timeout fallbacks (such as `permission-denied`, `file-or-path-not-found`, or `silent-hang-timeout`).

---

## 1. `shell-hook-compound-block`

A pre-execution or tool-use shell hook rejects a command in a headless session because it chains multiple statements using semicolons (`;`), logical operators (`&&`, `||`), or compound subshell constructs instead of invoking a single simple command.

- **Detection cues** (matched against normalized lowercase error text):
  - `hook blocked`
  - `compound command`
  - `semicolon`
  - `/pretooluse.*(block|reject|deny)/`
  - `/(chained|compound|multi-command).*(not allowed|blocked|disallowed)/`
- **Example lesson shape:** Split compound or semicolon-separated shell commands into single-command tool calls when running under headless hook policies.

---

## 2. `codex-exec-resume-stdin-stall`

A `codex exec resume` invocation parks indefinitely while attempting to read additional prompt or control input from standard input (`stdin`) because stdin was left open or no explicit EOF/prompt argument was supplied.

- **Detection cues** (matched against normalized lowercase error text):
  - `codex exec resume`
  - `reading from stdin`
  - `waiting for stdin`
  - `/codex\s+exec\s+resume.*stdin/`
  - `/stdin.*(eof|hang|parked|waiting)/`
- **Example lesson shape:** Pass an explicit prompt or close standard input (`< /dev/null`) when invoking `codex exec resume` non-interactively.

---

## 3. `apply-patch-approval-prompt`

An `apply_patch` tool call pauses or fails by requesting an explicit interactive `Yes` confirmation from the operator even though auto-review or autonomous approval is expected to be active.

- **Detection cues** (matched against normalized lowercase error text):
  - `apply_patch`
  - `explicit yes`
  - `approve patch`
  - `/apply_patch.*(yes|confirm|approval)/`
  - `/(auto-review|auto_review).*approval/`
- **Example lesson shape:** Verify auto-approve configuration for `apply_patch` or use non-interactive file edit tools when running unattended sessions.

---

## 4. `headless-approval-prompt`

A headless or non-interactive Codex/agent session parks on an interactive approval or confirmation prompt (for shell execution, sandbox escalation, or tool permissions) that cannot be answered without a human TTY.

- **Detection cues** (matched against normalized lowercase error text):
  - `waiting for approval`
  - `approval required`
  - `interactive prompt`
  - `/(approval|confirm|allow).*(y\/n|yes\/no|enter to continue)/`
  - `/(headless|non-interactive).*(approval|prompt|parked)/`
- **Example lesson shape:** Run headless sessions with explicit non-interactive approval flags or pre-authorized sandbox policies so execution never blocks on TTY prompts.

---

## 5. `edit-old-text-mismatch`

A targeted file-editing tool call fails because the supplied `old_text` (or `old_string` / search block) does not match the current file contents on disk due to stale context, whitespace drift, or prior edits.

- **Detection cues** (matched against normalized lowercase error text):
  - `old_text`
  - `old_string`
  - `search block`
  - `/(old_text|old_string|target).*(not found|mismatch|does not match|no match)/`
  - `/could not find.*(exact|matching) (text|block|lines)/`
- **Example lesson shape:** Re-read the target line range immediately before calling an edit tool so `old_text` matches the current file contents verbatim.

---

## 6. `stale-memory-status`

An agent reports task, process, PR, or deployment status from earlier conversation memory or assumptions instead of executing a live verification command, resulting in inaccurate or contradicted state claims.

- **Detection cues** (matched against normalized lowercase error text):
  - `stale status`
  - `reported from memory`
  - `not actually running`
  - `/(status|state) mismatch.*(live|actual|observed)/`
  - `/(assumed|cached|stale).*(completed|passing|running|clean)/`
- **Example lesson shape:** Always run a live status check command before reporting job, test, or service state instead of relying on prior turns.

---

## 7. `oversized-tool-output`

A tool invocation produces output exceeding buffer or context limits, causing truncation, dropped tail/head lines, or tool-runner rejection that obscures the diagnostic signal needed for the next step.

- **Detection cues** (matched against normalized lowercase error text):
  - `output truncated`
  - `exceeds maximum`
  - `max_output_tokens`
  - `/(output|response|stdout).*(too large|oversized|truncated|exceeded)/`
  - `/truncated.*\d+\s*(bytes|lines|chars|tokens)/`
- **Example lesson shape:** Pipe or filter verbose command output (`head`, `tail`, `rg`, `--quiet`) before returning it to the agent context.

---

## 8. `engine-quota-rate-limit`

An LLM engine, API provider, or CLI runner rejects or halts a job mid-execution due to exhausted usage quotas, token/credit caps, or HTTP 429 rate-limit throttling.

- **Detection cues** (matched against normalized lowercase error text):
  - `usage limit`
  - `quota exceeded`
  - `rate limit`
  - `too many requests`
  - `/(status|http)\s*429/`
  - `/insufficient_quota|credit balance.*low/`
- **Example lesson shape:** Checkpoint long-running work frequently and respect retry-after backoff or switch models when usage/rate limits are encountered.

---

## 9. `silent-hang-timeout`

A session or subprocess stalls with no output until an idle watchdog, command deadline, or parent orchestrator timeout terminates it (`ETIMEDOUT`, deadline exceeded, or silent hang).

- **Detection cues** (matched against normalized lowercase error text):
  - `timed out`
  - `etimedout`
  - `deadline exceeded`
  - `no output`
  - `/(hung|stalled|silent).*(timeout|killed|no output)/`
  - `/killed after \d+\s*(s|sec|seconds|ms|m|min)/`
- **Example lesson shape:** Set explicit command timeouts and emit periodic progress heartbeats so stalled subprocesses fail fast instead of hanging silently.

---

## 10. `json-parse-error`

A tool, hook, or model-output consumer fails to deserialize structured JSON because the payload is truncated, wrapped in markdown fences, or contains invalid syntax.

- **Detection cues** (matched against normalized lowercase error text):
  - `jsondecodeerror`
  - `unexpected token`
  - `invalid json`
  - `/json\.?parse.*(error|fail)/`
  - `/unexpected end of json input/`
- **Example lesson shape:** Validate and strip non-JSON framing or enforce strict JSON schema output before parsing tool and hook payloads.

---

## 11. `command-not-found`

A shell or subprocess invocation fails because the target executable or CLI tool is not installed or is missing from `PATH`.

- **Detection cues** (matched against normalized lowercase error text):
  - `command not found`
  - `exit code 127`
  - `executable file not found in $path`
  - `/is not recognized as an internal or external command/`
  - `/spawn .* enoent/`
- **Example lesson shape:** Verify required CLI binaries are installed and present on `PATH` before invoking dependent build or test scripts.

---

## 12. `file-or-path-not-found`

A filesystem read, write, or working-directory operation fails because the referenced file, directory, or module path does not exist on disk.

- **Detection cues** (matched against normalized lowercase error text):
  - `no such file or directory`
  - `enoent`
  - `filenotfounderror`
  - `path does not exist`
  - `/(cannot find|missing) (file|directory|path|module)/`
- **Example lesson shape:** Confirm exact file paths with directory listing or search tools before reading, editing, or passing them to commands.

---

## 13. `permission-denied`

An OS, sandbox, or API operation fails due to insufficient filesystem permissions, read-only mounts, or rejected authorization credentials.

- **Detection cues** (matched against normalized lowercase error text):
  - `permission denied`
  - `eacces`
  - `eperm`
  - `operation not permitted`
  - `/(http|status)\s*(401|403)\b/`
  - `/unauthorized|forbidden/`
- **Example lesson shape:** Check file permissions, sandbox write boundaries, and active credentials before retrying operations that fail with access errors.

---

## 14. `network-error`

An outbound HTTP, git, package-registry, or RPC call fails due to DNS resolution failure, connection refusal, TLS handshake error, or mid-stream socket reset.

- **Detection cues** (matched against normalized lowercase error text):
  - `econnrefused`
  - `econnreset`
  - `enotfound`
  - `could not resolve host`
  - `/(tls|ssl).*(handshake|certificate|verify)/`
  - `/connection (refused|reset|closed|aborted)/`
- **Example lesson shape:** Verify network availability, proxy/sandbox rules, and endpoint reachability before retrying failed remote requests.
