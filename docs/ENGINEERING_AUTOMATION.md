# Engineering & Automation

How this project is built: **human-directed, AI-assisted, and verified end to end**.

The interesting part of this repository is not only the editor — it is the engineering
process behind it. A single developer directs a semi-autonomous automation pipeline that
plans, implements, verifies and documents changes in small, auditable slices.

---

## Principles

1. **The human owns the irreversible actions.** Scope, UX, domain rules, releases and
   anything that leaves the machine are decided by a person, not by the pipeline.
2. **Nothing is claimed that was not executed.** A step that could not run is reported as
   *not run* in the round report — never silently skipped, never dressed up as a pass.
3. **No fake green.** No mocked success, no placeholder data, no source-text pattern
   matching pretending to be a real UI or engine test.
4. **Small slices, verified.** One roadmap item per round, with regression tests and a
   full suite run before anything is committed.
5. **Structure is protected too.** The codebase is guarded against turning back into
   monoliths (see *Monolith guard* below).

---

## Pipeline overview

```
HUMAN            job definition as Markdown (goal, scope, hard rules, report format)
  │              + an explicit model choice — never an automatic one
  ▼
┌──────────────┐   ┌────────────────────┐   ┌───────────────────────────────┐
│ Job runner   │──▶│ Model catalog      │──▶│ Local routing proxy           │
│ validate/run │   │ (single source of  │   │ free-tier pools, load         │
│ /status      │   │  truth for models) │   │ balancing, 429 failover, caps │
└──────┬───────┘   └────────────────────┘   └───────────────┬───────────────┘
       │ builds an isolated harness config per run            │
       ▼                                                     ▼
┌─────────────────────┐                        ┌──────────────────────────┐
│ Agentic session     │  reads, writes, tests  │ Agent harness            │
│ (one topic per      │───────────────────────▶│ (working dir = the real  │
│  round)             │                        │  repository checkout)    │
└─────────┬───────────┘                        └──────────────────────────┘
          ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ VERIFICATION GATES — nothing is believed, everything is checked          │
│  • monolith guard   — ratchet baseline: no existing file may grow        │
│  • syntax           — py_compile + node --check                          │
│  • test suite       — Python unittests + Node tests, 100% green required │
│  • release gate     — project release check                              │
│  • clean-checkout   — the same suite repeated in a fresh CI worktree     │
└───────────────────────────────┬──────────────────────────────────────────┘
                                ▼
                 ┌───────────────────────────────────────┐
                 │ LEDGER + DASHBOARD                    │
                 │ every round logged: topic, model,     │
                 │ duration, exit status, verify result  │
                 └───────────────────┬───────────────────┘
                                     ▼
                       commit only when green · push only on approval
```

### Design decisions worth calling out

- **Model choice is explicit.** The pipeline never picks a model by itself. The catalog is
  the only place models are defined; a run names one.
- **Routing is local and separate.** A small local proxy fans out across free-tier
  provider pools with round-robin and failover, and exposes metrics. The agent harness only
  ever talks to `127.0.0.1`.
- **Cost discipline.** Work is pushed to free tiers by default; paid models are opt-in and
  are never an automatic fallback.
- **Per-run isolation.** Each round gets its own generated harness configuration, so a run
  cannot silently inherit another run's settings.

---

## Verification gates

| Gate | What it enforces |
|---|---|
| **Monolith guard** | A ratchet baseline over every hand-written source file: an existing file may never grow, new files have a hard line cap. Prevents the codebase from drifting back into monoliths. |
| **Syntax** | `py_compile` on touched Python, `node --check` on touched JavaScript. |
| **Test suite** | `python3 -m unittest discover -s tests` and the Node test files — a single failure stops the round. |
| **Release gate** | The project's own release-readiness check. |
| **Clean-checkout gate** | The full suite is repeated in a fresh detached worktree, so a green run on a dirty working copy cannot hide an uncommitted dependency. |

---

## Continuous rotation (the "endless" loop)

Beyond milestone work, the pipeline runs an endless rotation that keeps every engineering
discipline exercised, so that none starves:

| Topic | What the round does |
|---|---|
| `refactor` | Split the largest monolith into focused modules — behaviour unchanged |
| `bughunt` | Hunt real bugs, prove each with a failing test first, then fix |
| `hardening` | Harden one subsystem: malformed input, path traversal, unchecked state |
| `selfreview` | Adversarially re-read the pipeline's own recent changes |
| `ux` | Improve UI flows and consistency |
| `inbox` | Work down outstanding review items |
| `release` | Check and improve release readiness |
| `visionfindings` | Fold in findings from the separate screenshot review pass |
| `testshonesty` | Strengthen the weakest tests; expose fake tests |

Two adaptive behaviours matter here:

- **Refactor pressure.** While more than a few hand-written files sit above the size
  threshold, a refactoring round is pulled forward — but never twice in a row, so bug and
  hardening work keeps progressing.
- **Refactor exhaustion.** When nothing meaningful is left to split, the round switches to
  strengthening the weakest test file instead of performing a pointless split.

---

## Guardrails

- **No automatic push, tag or release.** The loop may commit; publishing requires a human.
- **Protected data.** User and game data directories are never written to. The tool reads
  game archives read-only.
- **Forbidden game tree.** A configurable guard refuses to read, stage or launch a
  designated game tree.
- **Graceful stop.** Runs are stopped via a stop file, never hard-killed, so in-flight work
  can be finished or explicitly discarded.
- **Secret discipline.** No keys in the repository; all credentials live outside the tree.
  A key/token/private-key scan over the entire Git history is part of the hygiene checks.
- **Portable paths.** No absolute developer paths in tracked files; machine-specific
  locations come from environment variables with portable defaults.

---

## By the numbers

| Metric | Value |
|---|---|
| Commits | 445+ |
| Python tests | 2,200+ (all green) |
| Node test files | 50+ |
| Hand-written source files under the size guard | 350+ |
| Automated rounds executed | 215+ |
| Median round duration | ~17 minutes |
| Secrets in the Git history | 0 |

---

## Honest limits

- This is an **alpha**: `v0.2.0-alpha` is pre-release QA, not a finished product.
- The adversarial QA sign-off is **not claimed** yet.
- Some browser checks depend on tool timeouts and system load; when such a check cannot
  pass for environmental reasons it is reported as an environment limitation, not as a pass.
- The pipeline is only as good as the chosen model, which is why review and implementation
  deliberately run on different models.
