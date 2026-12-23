# HANDOFF: run the training in Google Colab (Phase 05)

Only you can do this. The assistant cannot open Colab or touch your Drive, and it will not open any link.

## Steps
1. Google Drive > My Drive > create a folder named **eligibility-slm**.
2. Upload the *contents* of `colab_upload/eligibility-slm/` into it, so that Drive has:
   - `eligibility-slm/data/train.jsonl`, `val.jsonl`, `dataset_manifest.json`
   - (the notebook can live anywhere; upload `train_colab.ipynb` to Colab directly)
3. Open https://colab.research.google.com > File > Upload notebook > `colab/train_colab.ipynb`.
4. Runtime > Change runtime type > **T4 GPU**.
5. **Run all.** Approve the Drive access prompt. The notebook refuses to start if the uploaded data does not match the manifest (it prints `HASH MISMATCH`).
6. If any cell fails: stop and paste me the **full traceback** (start the message with `COLAB ERROR:`). Do not change package versions yourself. This notebook has never run on a GPU, so first-run API drift is possible and is expected to need one correction.
7. Please send me the first few training log lines (they show steps per second). I do not know the runtime and will not guess it.
8. When it finishes, download from Drive:
   - `eligibility-slm/reports/train_report.json` -> put in `reports/`
   - `eligibility-slm/models/gguf_q4/*.gguf` -> `models/downloads/gguf_q4/`
   - `eligibility-slm/models/gguf_q8/*.gguf` -> `models/downloads/gguf_q8/` (kept for decision D6)
9. Reply **TRAINING DONE**.

## Integrity (the uploaded data must match)
| file | sha256 (first 16) |
|---|---|
| `data/train.jsonl` | `1d800236826c4298` |
| `data/val.jsonl` | `63adba38fb2573b3` |

Free Colab sessions can disconnect. The notebook checkpoints to Drive every 200 steps and resumes if you re-run it.

## After TRAINING DONE the assistant runs
`python scripts/verify_train_report.py`, then Phase 06 (load the GGUF locally), 07 (runtime), 08 (golden evaluation on the shipped GGUF), 09 (red-team, licenses, release report). They need the GGUF, so none of them can be run before your Colab step.
