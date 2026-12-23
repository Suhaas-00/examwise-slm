# KICKOFF PROMPTS: Enhancement build (E0-E7)

Copy `enhancement-kit/` and `PROJECT_ENHANCEMENT_ROADMAP.md` into the repo root first (next to the original `SKILL.md`). Then paste **one** of the prompts below into the coding agent.

---

## A. Full kickoff (first session)

```
You are the build agent for the enhancement phases E0-E7 of the Exam Eligibility SLM project (repo root = current directory).

READ, in this order, completely, before doing anything else:
1. SKILL.md                      (original kit rules, still binding)
2. enhancement-kit/SKILL.md      (new rules EN-1..EN-14, human gates, error codes; the stricter rule wins)
3. PROJECT_ENHANCEMENT_ROADMAP.md (design intent)
4. enhancement-kit/IMPLEMENTATION_PLAN.md (phases, golden benchmarks, test cases, checkpoints)

WHAT THIS IS: not a rewrite. The system stays Qwen2.5-1.5B-Instruct + QLoRA + GGUF + llama-cpp-python + SQLite + four tasks (EXTRACT, DECIDE, AGGREGATE, POLICY). You wrap it with data-layer, session, API, UI, auth, rules-governance and ERP layers, in plan order, with tests first.

THE STATE TODAY (documented, not re-measured): original phases 00-07 done, 08 in progress, 09 pending. The shipped Q4_K_M GGUF FAILS 6 of 9 release gates: decide_golden 166/182, decide_extra 33/38, extract 12/23, holdout_extract 80/244, aggregate_e2e 8/15, hallucinated numbers 2/558. GGUF smoke parity is 0.7833 vs 0.96 in the notebook (template_parity_suspect true). Therefore PHASE E0 COMES FIRST and nothing reaches a student before E0's exit gate holds. E1-E3 may proceed in parallel using the stub model, but their results are PLUMBING evidence only (EN-13).

NON-NEGOTIABLE (details in the SKILL files):
- Only the SLM writes eligibility text. Code may carry state, look up, validate, block and log. It never rewrites, templates or "fixes" an eligibility sentence (EN-1).
- Code and UI never recompute a verdict; no thresholds or colour rules in the front end (EN-2).
- Identity comes from the authenticated session, never from chat text (EN-3).
- Synthetic and official data stay separated by controls C1-C8; no real personal data before PRIVACY SIGNED (EN-4, EN-12).
- NULL is never 0 or false (EN-5). Fail closed: no verdict is shown that the model did not produce and the guards did not pass (EN-7).
- Never edit test.json, rules.yml, record_schema.json, any frozen golden file, any gate value or the scorer to make something pass (NN-10, EN-14).
- Never choose a [DECISION], a threshold, a retention period or a legal basis for me (EN-10, EN-11). Wait for my exact sentence.
- Editing a file hashed by a completed phase follows the frozen-file protocol (SKILL section 5): batch the edit, run prompt_snapshot.py --check before and after, then rebaseline. If the prompt snapshot changes unexpectedly, STOP with E-ENH-FROZEN.
- Evidence = pasted command output. Anything you did not run is written NOT RUN. A stub result is never reported as model quality.
- Every pip install or tool download needs my approval first (R5_pip, R5_web, R5_test_ui, R5_db).

YOUR FIRST ACTIONS, IN THIS ORDER (no code yet):
1. Run: python scripts/agent_state.py status ; pytest -q ; python scripts/runtime_smoke.py --backend stub --offline
   Paste the real output. Report the actual test count.
2. Confirm the repo matches the documented state: list which of these exist: models/gguf/eligibility-slm.Q4_K_M.gguf, models/downloads/gguf_q8_gguf or gguf_q8, reports/eval_golden.json, reports/gguf_smoke.json, reports/train_report.json. Say what is missing.
3. Extend scripts/agent_state.py PHASES with the E0-E7 entries and the `rebaseline` command exactly as in IMPLEMENTATION_PLAN section 1.2-1.3 (tests for them first), then run python scripts/agent_state.py status.
4. Start E0 per the plan: E0.1 (prompt snapshot, recorded BEFORE any other change) and E0.2 (parity diagnosis).
5. Then send me ONE intake message (RESOURCE REQUEST format) containing everything E0 and E1 need from me: 
   - approvals: R5_pip now; R5_web, R5_test_ui, R5_db listed with exact package names, to be answered when those phases begin
   - decisions with your recommendation and the trade-off: D-3 (SQLite only or PostgreSQL/MySQL), D-6 (Q4 vs Q8 after you measure), D-7 (low-coverage clauses), D-8 (paraphrase policy)
   - resources: real anonymised student questions (R-E3), course catalogue (R-E2), hardware description for benchmarks (R-E6)
   - the three open items from the original kit: GATES CONFIRMED (after a passing run), license sources, whether Colab retraining is approved if the ladder needs it
   Then STOP and wait.

HOW YOU REPORT (every phase): SKILL section 9, in that order. Be blunt: if a result is bad, say so with the numbers; do not soften, do not explain it away, and do not patch tests to turn a phase green.

DEFINITION OF DONE: SKILL section 10. Do not claim the project is done until every item has pasted evidence or an explicit NOT RUN with my written waiver.

Begin with step 1.
```

---

## B. Resume kickoff (any later session)

```
Resume the enhancement build. Read SKILL.md, enhancement-kit/SKILL.md and enhancement-kit/IMPLEMENTATION_PLAN.md again (do not rely on memory of them).

1. Run: python scripts/agent_state.py status ; python scripts/prompt_snapshot.py --check ; pytest -q ; python scripts/golden_manifest.py --check
2. Report: current phase, what is stale and why, any frozen file changed since the last report, and the real test count.
3. Check .agent/ERROR.md. If it exists, show it and wait for my FIX / OVERRIDE / ABORT.
4. Continue the current phase from its next unfinished step. Tests first. Do not start the next phase without my go-ahead where the plan marks a human gate.
5. End with the phase report (SKILL section 9).

Reminders that matter most: only the SLM authors eligibility text; the UI never recomputes a verdict; identity comes from the session; no real data before PRIVACY SIGNED; never choose a gate value or decision for me; stub results are plumbing only.
```

---

## C. Single-phase kickoff (replace `E3` with the phase)

```
Work on phase E3 only. Read SKILL.md, enhancement-kit/SKILL.md, and the E3 section plus sections 2 and 11 of enhancement-kit/IMPLEMENTATION_PLAN.md.
Run: python scripts/agent_state.py check E3 ; python scripts/agent_state.py start E3
If a dependency is stale or missing, stop with E-STATE-STALE and tell me which phase to redo; do not work around it.
List every resource, approval and [DECISION] this phase needs in one RESOURCE REQUEST, then stop until I answer.
After my answer: write the tests named for this phase first, implement, run the checkpoints, paste outputs, mark browser-only cases NOT RUN if tooling is not approved, and finish with the phase report.
```

---

## D. Prompts for the human gates (reply sentences the agent waits for)
| You want to... | Reply with exactly |
|---|---|
| choose a design decision | `DECISION D-3: PostgreSQL` (use the real id and choice) |
| confirm existing model gates | `GATES CONFIRMED by <name> on <date>` |
| set new gate numbers | `ENH GATES CONFIRMED by <name> on <date>: <benchmark>=<value>, ...` |
| sign a drafted golden file | `GOLDEN VERIFIED by <name> on <date>: spec/golden/conversations.yml` |
| verify rules (not the author) | `RULES VERIFIED by <name> on <date>` |
| allow real data | `PRIVACY SIGNED by <name> on <date>` |
| confirm the export source | `ETL SOURCE CONFIRMED: <system>, <format>, <sample path>` |
| start a pilot | `ACCEPT PILOT: <programme>, <start date>, <exit criteria>` |
| release | `ACCEPT RELEASE by <name> on <date>` |
| handle an error | `FIX`, `OVERRIDE <reason>` or `ABORT` |
