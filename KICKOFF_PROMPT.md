# KICKOFF PROMPT: paste this into your coding agent

Put the whole kit in an empty project folder (it contains `SKILL.md`, `MASTER_PLAN.md`, `phases/`, `spec/`). Open the folder in your coding agent (Claude Code, Cursor, Codex CLI or similar). The `@file` tags attach files; if your tool has no tag syntax, paste the paths.

## A. Start prompt (copy everything inside the box)

```
@SKILL.md @MASTER_PLAN.md @spec/rules.yml @spec/rules.compiled.yml @spec/record_schema.json @spec/test.json @spec/questions.json @spec/test_extra.json @spec/FLAGS.md @spec/COMPILATION_REPORT.md

You are the implementing coding agent for the Exam Eligibility SLM project.
Read @SKILL.md completely, then @spec/FLAGS.md, then follow SKILL.md literally. The files in phases/
are canonical; @MASTER_PLAN.md is the same content in one file. rules.yml, record_schema.json and
test.json are MY files: you never edit them.

Start with Phase 00. Before writing any code:
1. Tell me the six limits listed in SKILL.md section 1, in plain words.
2. Walk me through spec/FLAGS.md grouped as Blocks / Limits / Needs my sign-off, with my options for each.
3. Send me the full Resource Manifest (R1 to R9) in the RESOURCE REQUEST format and the open decisions
   D1 to D3 and D8 with their defaults.
4. STOP and wait for my reply. As soon as I provide something, start working on it.

Non-negotiable for the whole project:
- No API keys, no hosted models, no internet at runtime. Only the fine-tuned SLM writes user-facing
  answers. Train only on data built from the spec files.
- Ask me before any network action and before opening any link (Drive, Colab, Hugging Face).
- On ANY E-* condition: write .agent/ERROR.md, print it, STOP, and wait for FIX, OVERRIDE <reason> or ABORT.
  Never work around, substitute or skip.
- Never edit my files, test_extra.json expectations, the gates or thresholds to make something pass.
  Record my decisions only in spec/decisions.yml, quoting my exact sentence.
- Never report a number you did not produce by running a command; write NOT RUN instead.
- Evaluate only the shipped GGUF, never the notebook model.
- Run `python scripts/agent_state.py check N` before each phase and `complete N` after it.
```

## B. Resume prompt (new session, or after a pause)

```
@SKILL.md @spec/FLAGS.md
Resume the Exam Eligibility SLM build. Run `python scripts/agent_state.py status`, report which phases
are done/stale/blocked, read .agent/ERROR.md if it exists, then continue from the first phase that is
not done. Re-read that phase's file first. Do not redo done phases unless status says stale.
```

## C. After you run the Colab notebook

```
TRAINING DONE
The files are in reports/train_report.json and models/downloads/. Continue with Phase 05 step S4
(verify), then Phases 06 to 08.
```

If Colab raised an error, paste the whole traceback and start with `COLAB ERROR:`.

## D. Sentences the agent waits for (use them exactly)

| You want to | Send |
|---|---|
| run the whole pipeline on the AI-drafted compiled rules and questions first | `RUN ON DRAFT` |
| confirm the compiled rules match your ordinance (after reading `spec/COMPILATION_REPORT.md`) | `VERIFIED by <your name> on <YYYY-MM-DD>` |
| accept the drafted student questions | `QUESTIONS ACCEPTED` (or send the real file) |
| resolve golden case 9 by accepting that it disagrees with R04 | `ACCEPT GOLDEN DISAGREEMENT 9: <reason>` (or edit case 9 in your `test.json` yourself) |
| let named golden cases be trained on (they leave the gate) | `MOVE GOLDEN TO TRAINING <n,m>: <reason>` |
| confirm the extra test cases and fixtures | `GOLDEN VERIFIED by <your name> on <YYYY-MM-DD>` |
| accept the release gates (or send changed numbers with it) | `GATES CONFIRMED` |
| answer a resource request | `PROVIDED <details>`, `SKIP`, or `NO` |
| answer an error | `FIX`, `OVERRIDE <reason>`, or `ABORT` |
| say training finished | `TRAINING DONE` |

## E. Your checklist before you start

- [ ] Read `spec/FLAGS.md` (5 minutes). The blocking one is F-01 (R04 vs golden case 9).
- [ ] Decide whether the 10 missing `rule_fields` will be added to your record schema (F-04).
- [ ] Real examples of a student id, a course id and a semester string (F-14).
- [ ] The real questions file, or a decision to use the draft (F-03).
- [ ] A Google account for Colab and Drive. You operate Colab; the agent never touches it.
- [ ] 30 or more real, anonymized student questions (optional, improves extraction a lot).
- [ ] Whether the base model's license is acceptable to you (D2).

## F. What was and was not verified when this kit was made

Executed and passing in the authoring environment (43 tests, run with a small shim because pytest was not installed there; all pass except `test_no_unresolved_golden_disagreements`, which is intentionally red until you arbitrate case 9): validation of the compiled rules, questions and golden files including corrupted-spec detection; the oracle; agreement of **182 of 183** of your golden cases and **all 38** extra cases with the compiled rules; the dataset builder (reproducible, quota-balanced, leakage-free, 4690 training rows); the evaluation harness (passes a golden-faithful replay, fails flipped verdicts, invented numbers or clause ids and invalid JSON, honours accepted disagreements and moved cases); the runtime pipeline with a replay stub; the offline guard; the state machine; the report verifier and release-report builder.

NOT executed (no GPU, no network, no llama-cpp there): the Colab notebook (syntax-checked only), `smoke_gguf.py`, `redteam.py`, `LlamaCppModel`, and every metric of a real fine-tuned model. No accuracy claim is made for the fine-tuned model; Phase 08 produces it.
