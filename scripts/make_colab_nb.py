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
('code', "from unsloth import FastLanguageModel, is_bfloat16_supported\nMAX_LEN = 2048\nBASE = 'unsloth/Qwen2.5-3B-Instruct-bnb-4bit'  # upgraded from 1.5B per E-SUIT-001 FIX (decision D2)\nmodel, tok = FastLanguageModel.from_pretrained(model_name=BASE, max_seq_length=MAX_LEN, load_in_4bit=True)"),
('code', "from datasets import load_dataset\nds = load_dataset('json', data_files={'train': D + '/data/train.jsonl', 'val': D + '/data/val.jsonl'})\ndef to_text(b):\n    return {'text': [tok.apply_chat_template(m, tokenize=False, add_generation_prompt=False) for m in b['messages']]}\nds = ds.map(to_text, batched=True, remove_columns=['messages'])\nlens = [len(tok(t)['input_ids']) for t in ds['train']['text']]\nprint('examples:', len(lens), 'max tokens:', max(lens))\nassert max(lens) <= MAX_LEN, 'E-DATA-CTX: some examples exceed MAX_LEN; stop and report to the user'"),
('code', "model = FastLanguageModel.get_peft_model(model, r=16, lora_alpha=16, lora_dropout=0, bias='none',\n    target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj'],\n    use_gradient_checkpointing='unsloth', random_state=3407)"),
('code', "import glob\nfrom trl import SFTTrainer, SFTConfig\nfrom unsloth.chat_templates import train_on_responses_only\nEPOCHS, LR = 2, 2e-4  # starting values; change only via the agent's retrain loop (Phase 08)\ncfg = SFTConfig(output_dir=D + '/checkpoints_3b', dataset_text_field='text', max_seq_length=MAX_LEN,\n    per_device_train_batch_size=4, gradient_accumulation_steps=4, num_train_epochs=EPOCHS, learning_rate=LR,\n    lr_scheduler_type='cosine', warmup_ratio=0.03, logging_steps=20, eval_strategy='steps', eval_steps=200,\n    save_steps=200, save_total_limit=2, fp16=not is_bfloat16_supported(), bf16=is_bfloat16_supported(),\n    optim='adamw_8bit', seed=3407, report_to='none')\ntrainer = SFTTrainer(model=model, tokenizer=tok, train_dataset=ds['train'], eval_dataset=ds['val'], args=cfg)\ntrainer = train_on_responses_only(trainer, instruction_part='<|im_start|>user\\n', response_part='<|im_start|>assistant\\n')\nlast = sorted(glob.glob(D + '/checkpoints_3b/checkpoint-*'), key=lambda p: int(p.split('-')[-1]))\nstats = trainer.train(resume_from_checkpoint=last[-1] if last else None)\nprint(stats.metrics)"),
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
