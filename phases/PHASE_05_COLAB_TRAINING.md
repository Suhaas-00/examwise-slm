# PHASE 05: Colab Fine-Tuning (hand-off to the user)

> Agent-only file. Read `SKILL.md` first. Follow literally. **You cannot run Colab. You generate the notebook, hand off precise steps, and verify what the user brings back.**

| | |
|---|---|
| Depends on | Phase 04 |
| Produces | `scripts/make_colab_nb.py`, `scripts/verify_train_report.py`, `colab/train_colab.ipynb`, `reports/train_report.json` (from Colab), `models/downloads/**/*.gguf` (from Colab) |
| Needs from user | R3 (operate Colab on a T4), R4 (Drive folder + upload), `R5_model_download` (the notebook downloads the base model inside Colab), optional `R5_docs` |
| Exit gate | CP-05-1 to CP-05-6 PASS |

## 1. Entry checks
```bash
python scripts/agent_state.py check 05
python scripts/agent_state.py start 05
python scripts/agent_state.py need R5_model_download
```

## 2. What the notebook does
Mounts Drive; verifies `train.jsonl`/`val.jsonl` hashes against `dataset_manifest.json`; loads `unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit`; tokenises every example and **asserts none exceeds `MAX_LEN = 2048`**; attaches LoRA (r=16, alpha=16); trains with `train_on_responses_only` so the loss covers only the JSON answer; checkpoints to Drive every 200 steps and resumes; saves the adapter; exports GGUF `Q4_K_M` and `Q8_0`; runs a 100-row exact-match check on `val.jsonl`; writes `reports/train_report.json` (dataset hashes, GGUF hashes, package versions, GPU, loss, runtime).

Starting values: `EPOCHS=2`, `LR=2e-4`, batch 8 x accumulation 2. They are starting values, not tuned results; change them only through the Phase 08 ladder. The training set is about 4690 rows with long EXTRACT prompts. **Training time is unknown:** ask the user to send the first training log lines (they show steps per second) and give an estimate from those, not from a guess.

## 3. Steps

**S1. Create the generator and the verifier.**

**`scripts/make_colab_nb.py`**

```python
#!/usr/bin/env python3
"""Phase 05: generate colab/train_colab.ipynb. UNTESTED ON A GPU IN THIS KIT: first-run API drift is expected.
On ANY error in Colab: STOP, copy the full traceback to the user (E-ENV-COLAB). Do not improvise fixes."""
import json
from pathlib import Path

CELLS = [
('markdown', '# Exam Eligibility SLM: QLoRA fine-tune (free Colab T4)\nRun cells top to bottom. Needs: Runtime > GPU (T4). Drive folder `MyDrive/eligibility-slm` with `data/` copied from the repo. Last cell writes `reports/train_report.json` to Drive: send it back to the coding agent.'),
('code', '%%capture\n!pip install unsloth\n# If install or import fails: STOP and report the full error. Do not change versions by guesswork.'),
('code', "from google.colab import drive\ndrive.mount('/content/drive')\nimport os\nD = '/content/drive/MyDrive/eligibility-slm'\nfor f in ('train.jsonl', 'val.jsonl', 'dataset_manifest.json'):\n    assert os.path.exists(f'{D}/data/{f}'), f'missing {D}/data/{f}'\nos.makedirs(D + '/reports', exist_ok=True)"),
('code', "import hashlib, json\nman = json.load(open(D + '/data/dataset_manifest.json'))\nsha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()\nfor n in ('train.jsonl', 'val.jsonl'):\n    assert sha(f'{D}/data/{n}') == man['sha256'][n], f'HASH MISMATCH {n}: dataset on Drive differs from the manifest (E-STATE-STALE)'\nprint('dataset hashes match manifest')"),
('code', "from unsloth import FastLanguageModel, is_bfloat16_supported\nMAX_LEN = 2048\nBASE = 'unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit'  # confirm name + license on the model card (decision D2)\nmodel, tok = FastLanguageModel.from_pretrained(model_name=BASE, max_seq_length=MAX_LEN, load_in_4bit=True)"),
('code', "from datasets import load_dataset\nds = load_dataset('json', data_files={'train': D + '/data/train.jsonl', 'val': D + '/data/val.jsonl'})\ndef to_text(b):\n    return {'text': [tok.apply_chat_template(m, tokenize=False, add_generation_prompt=False) for m in b['messages']]}\nds = ds.map(to_text, batched=True, remove_columns=['messages'])\nlens = [len(tok(t)['input_ids']) for t in ds['train']['text']]\nprint('examples:', len(lens), 'max tokens:', max(lens))\nassert max(lens) <= MAX_LEN, 'E-DATA-CTX: some examples exceed MAX_LEN; stop and report to the user'"),
('code', "model = FastLanguageModel.get_peft_model(model, r=16, lora_alpha=16, lora_dropout=0, bias='none',\n    target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj'],\n    use_gradient_checkpointing='unsloth', random_state=3407)"),
('code', "import glob\nfrom trl import SFTTrainer, SFTConfig\nfrom unsloth.chat_templates import train_on_responses_only\nEPOCHS, LR = 2, 2e-4  # starting values; change only via the agent's retrain loop (Phase 08)\ncfg = SFTConfig(output_dir=D + '/checkpoints', dataset_text_field='text', max_seq_length=MAX_LEN,\n    per_device_train_batch_size=8, gradient_accumulation_steps=2, num_train_epochs=EPOCHS, learning_rate=LR,\n    lr_scheduler_type='cosine', warmup_ratio=0.03, logging_steps=20, eval_strategy='steps', eval_steps=200,\n    save_steps=200, save_total_limit=2, fp16=not is_bfloat16_supported(), bf16=is_bfloat16_supported(),\n    optim='adamw_8bit', seed=3407, report_to='none')\ntrainer = SFTTrainer(model=model, tokenizer=tok, train_dataset=ds['train'], eval_dataset=ds['val'], args=cfg)\ntrainer = train_on_responses_only(trainer, instruction_part='<|im_start|>user\\n', response_part='<|im_start|>assistant\\n')\nlast = sorted(glob.glob(D + '/checkpoints/checkpoint-*'), key=lambda p: int(p.split('-')[-1]))\nstats = trainer.train(resume_from_checkpoint=last[-1] if last else None)\nprint(stats.metrics)"),
('code', "model.save_pretrained(D + '/models/adapter'); tok.save_pretrained(D + '/models/adapter')\nmodel.save_pretrained_gguf(D + '/models/gguf_q4', tok, quantization_method='q4_k_m')\nmodel.save_pretrained_gguf(D + '/models/gguf_q8', tok, quantization_method='q8_0')\nprint(glob.glob(D + '/models/gguf_*/*'))"),
('code', "FastLanguageModel.for_inference(model)\nrows = [json.loads(l) for l in open(D + '/data/val.jsonl')][:100]\ndef gen(system, user):\n    ids = tok.apply_chat_template([{'role': 'system', 'content': system}, {'role': 'user', 'content': user}], add_generation_prompt=True, return_tensors='pt').to('cuda')\n    out = model.generate(input_ids=ids, max_new_tokens=1536, do_sample=False)\n    return tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True).strip()\nhits = sum(gen(r['messages'][0]['content'], r['messages'][1]['content']) == r['messages'][2]['content'] for r in rows)\nprint('val exact-match on first 100 rows (in-notebook, fp16/4bit):', hits, '/', len(rows))"),
('code', "import torch, importlib.metadata as md\nrep = {'schema': 1, 'base_model': BASE, 'max_seq_length': MAX_LEN, 'epochs': EPOCHS, 'learning_rate': LR,\n  'train_runtime_s': stats.metrics.get('train_runtime'), 'final_train_loss': stats.metrics.get('train_loss'),\n  'val_exact_match_first100': hits / len(rows), 'dataset_sha256': man['sha256'],\n  'gguf_sha256': {p: sha(p) for p in glob.glob(D + '/models/gguf_*/*.gguf')},\n  'gpu': torch.cuda.get_device_name(0),\n  'versions': {k: md.version(k) for k in ('unsloth', 'trl', 'transformers', 'peft', 'torch')}}\njson.dump(rep, open(D + '/reports/train_report.json', 'w'), indent=2)\nprint(json.dumps(rep, indent=2))\n# NEXT: download models/gguf_q4/*.gguf (and gguf_q8 if asked) and reports/train_report.json from Drive to the repo."),
]

def cell(kind, src):
    base = {'cell_type': kind, 'metadata': {}, 'source': src.splitlines(keepends=True)}
    if kind == 'code':
        base.update({'outputs': [], 'execution_count': None})
    return base

nb = {'cells': [cell(k, s) for k, s in CELLS], 'metadata': {'accelerator': 'GPU', 'colab': {'provenance': []},
      'kernelspec': {'name': 'python3', 'display_name': 'Python 3'}}, 'nbformat': 4, 'nbformat_minor': 5}
Path('colab').mkdir(exist_ok=True)
json.dump(nb, open('colab/train_colab.ipynb', 'w'), indent=1)
print('wrote colab/train_colab.ipynb with', len(CELLS), 'cells')
```

**`scripts/verify_train_report.py`**

```python
#!/usr/bin/env python3
"""Phase 05: verify reports/train_report.json (returned by the user from Colab) against local data and downloaded GGUF files."""
import glob, hashlib, json, math, sys
from pathlib import Path

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
errs = []
try:
    rep = json.load(open('reports/train_report.json')); man = json.load(open('data/dataset_manifest.json'))
except FileNotFoundError as e:
    print('E-RES-MISSING:', e); sys.exit(1)
for n in ('train.jsonl', 'val.jsonl'):
    if rep.get('dataset_sha256', {}).get(n) != man['sha256'][n]:
        errs.append(f'E-STATE-STALE: training used a different {n} than data/dataset_manifest.json')
loss = rep.get('final_train_loss')
if not isinstance(loss, (int, float)) or not math.isfinite(loss):
    errs.append(f'E-ENV-COLAB: final_train_loss is not a finite number: {loss}')
for k in ('versions', 'gpu', 'val_exact_match_first100', 'train_runtime_s', 'base_model', 'epochs'):
    if rep.get(k) is None:
        errs.append(f'E-DATA-REPORT: train_report.json lacks {k}')
files = glob.glob('models/downloads/**/*.gguf', recursive=True)
if not files:
    errs.append('E-RES-MISSING: no .gguf under models/downloads/')
reported = set((rep.get('gguf_sha256') or {}).values())
for f in files:
    if sha(f) not in reported:
        errs.append(f'E-STATE-STALE: {f} sha256 is not listed in train_report.json (corrupt or wrong file)')
print('\n'.join(errs) if errs else 'TRAIN REPORT OK')
print(json.dumps({k: rep.get(k) for k in ('base_model', 'epochs', 'final_train_loss', 'val_exact_match_first100', 'train_runtime_s', 'gpu')}, indent=2))
sys.exit(1 if errs else 0)
```

```bash
python scripts/make_colab_nb.py
python - <<'PY'
import json, ast
nb = json.load(open('colab/train_colab.ipynb')); bad = 0
for i, c in enumerate(nb['cells']):
    if c['cell_type'] != 'code':
        continue
    src = '\n'.join(l for l in ''.join(c['source']).splitlines() if not l.strip().startswith(('%', '!')))
    try:
        ast.parse(src)
    except SyntaxError as e:
        bad += 1; print('SYNTAX ERROR in cell', i, e)
print('ALL CELLS PARSE' if not bad else f'{bad} bad cells')
PY
```
Syntax parsing is all you can verify locally; the notebook has never run on a GPU in the authoring environment.

**S2. Optional docs check.** The Unsloth/TRL API changes between releases. Ask `R5_docs`: "May I read the current Unsloth Qwen2.5 notebook at docs.unsloth.ai to compare with `train_colab.ipynb`?" If yes, compare cell by cell and report differences; do not edit the notebook without telling the user which lines and why. If no, continue.

**S3. Hand-off message (send exactly this structure, then STOP).**
```
RESOURCE REQUEST R3 + R4: please run the training in Google Colab
What I need: you operate Colab; I cannot open it.
Steps:
 1. Google Drive > My Drive > create folder  eligibility-slm
 2. Upload from this repo into it:  data/train.jsonl, data/val.jsonl, data/dataset_manifest.json  (inside a subfolder named data)
 3. colab.research.google.com > File > Upload notebook > colab/train_colab.ipynb
 4. Runtime > Change runtime type > T4 GPU
 5. Run all. Approve the Drive access prompt. If a cell fails, STOP and paste me the full traceback.
 6. When it finishes, download from Drive:
      eligibility-slm/reports/train_report.json   -> reports/train_report.json
      eligibility-slm/models/gguf_q4/*.gguf       -> models/downloads/gguf_q4/
      eligibility-slm/models/gguf_q8/*.gguf       -> models/downloads/gguf_q8/   (kept for decision D6)
 7. Reply: TRAINING DONE
What I will NOT do: open any link, touch your Drive, or upload anything.
Free Colab sessions can disconnect; the notebook checkpoints every 200 steps and resumes if you re-run it.
Please send me the first training log lines so I can estimate the duration.
```

**S4. On `TRAINING DONE`, verify.**
```bash
python scripts/verify_train_report.py
```
It checks: the dataset hashes used in Colab equal the current manifest; loss is finite; required report fields exist; every downloaded `.gguf` hash is listed in the report. A failure is an error to report, not to repair.

**S5. If Colab failed:** raise `E-ENV-COLAB` with the pasted traceback. Classify it (install/import, API signature drift, out of memory, session disconnect, dataset hash). Propose the smallest fix as a diff to the generator, get approval, regenerate, hand off again. Never guess a fix without the traceback. Out of memory: first ask the user before lowering batch size; sequence length cannot go below the measured maximum.

**S6. Complete.** `python scripts/agent_state.py complete 05`

## 4. Tests
No pytest here. The evidence is the verifier output and the user's confirmation.

## 5. Checkpoints

| ID | Command / evidence | PASS when |
|---|---|---|
| CP-05-1 | notebook syntax script | `ALL CELLS PARSE` |
| CP-05-2 | `python scripts/make_colab_nb.py` | writes 11 cells |
| CP-05-3 | the user's reply | contains `TRAINING DONE` |
| CP-05-4 | `python scripts/verify_train_report.py` | `TRAIN REPORT OK` |
| CP-05-5 | `cat reports/train_report.json` | finite `final_train_loss`; `val_exact_match_first100` present; versions listed |
| CP-05-6 | `ls models/downloads/gguf_q4/` | at least one `.gguf` |

`val_exact_match_first100` is a sanity signal only (in-notebook). It does NOT count toward the release gates (NN-9).

## 6. Errors

| Code | Condition | Action |
|---|---|---|
| `E-RES-DENIED` | `R5_model_download` refused | stop |
| `E-ENV-COLAB` | traceback or non-finite loss | S5 |
| `E-STATE-STALE` | dataset hash in the report differs from the manifest | the user trained on old data: ask which `data/` was uploaded and redo the hand-off |
| `E-DATA-CTX` | the notebook's token-length assertion fired | back to Phase 04, decision D7 |
| `E-RES-MISSING` | no `.gguf` or no report | re-ask |

## 7. Exit
Phase report: report fields, GGUF names and sha256 (12 chars), what the user ran.
