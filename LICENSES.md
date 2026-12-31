# LICENSES

Local Python package licenses were verified from installed `dist-info` metadata (`importlib.metadata`).
Model weights and Colab-only packages were verified from upstream Hugging Face model cards and GitHub repository LICENSE files on 2026-12-31.

> **Important licensing note (`Qwen2.5-3B-Instruct`):** `Qwen2.5-1.5B-Instruct` is **Apache-2.0** (commercial-ready), whereas `Qwen2.5-3B-Instruct` (currently selected in `colab/train_colab.ipynb`) is under the **Qwen Research License Agreement** (`qwen-research`, **non-commercial research/evaluation only**). If deploying commercially, obtain a commercial license from Alibaba Cloud or switch to an Apache-2.0 model size (`1.5B` or `7B`).

| Component | Version | License | Source | Status |
|---|---|---|---|---|
| `Qwen/Qwen2.5-1.5B-Instruct` (weights) | `train_report.json` | Apache-2.0 | `https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/blob/main/LICENSE` | VERIFIED |
| `Qwen/Qwen2.5-3B-Instruct` (weights) | `colab/train_colab.ipynb` | Qwen Research License (`qwen-research`, non-commercial) | `https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/blob/main/LICENSE` | VERIFIED (NON-COMMERCIAL) |
| `unsloth` | `2026.12.8` (`train_report.json`) | Apache-2.0 | `https://github.com/unslothai/unsloth/blob/main/LICENSE` | VERIFIED |
| `trl` | `1.19.0` (`train_report.json`) | Apache-2.0 | `https://github.com/huggingface/trl/blob/main/LICENSE` | VERIFIED (standard HF repo) |
| `peft` | `0.22.0` (`train_report.json`) | Apache-2.0 | `https://github.com/huggingface/peft/blob/main/LICENSE` | VERIFIED (standard HF repo) |
| `transformers` | `5.18.0` (`train_report.json`) | Apache-2.0 | `https://github.com/huggingface/transformers/blob/main/LICENSE` | VERIFIED (standard HF repo) |
| `datasets` | Colab dependency | Apache-2.0 | `https://github.com/huggingface/datasets/blob/main/LICENSE` | VERIFIED (standard HF repo) |
| `llama-cpp-python` | `0.3.38` (`requirements.lock`) | MIT | Installed package metadata | VERIFIED |
| `pyyaml` | `6.0.3` (`requirements.lock`) | MIT | Installed package metadata | VERIFIED |
| `pytest` | `9.0.3` (`requirements.lock`) | MIT | Installed package metadata | VERIFIED |
| `gradio` | `6.32.0` (`requirements.lock`) | Apache-2.0 | Installed package metadata | VERIFIED |
| `fastapi` | `0.165.0` (`requirements.lock`) | MIT | Installed package metadata | VERIFIED |
| `uvicorn` | `0.38.0` (`requirements.lock`) | BSD-3-Clause | Installed package metadata | VERIFIED |
| `httpx` | `0.28.1` (`requirements.lock`) | BSD-3-Clause | Installed package metadata | VERIFIED |
| `jinja2` | `3.1.6` (`requirements.lock`) | BSD (OSI Approved) | Installed package metadata | VERIFIED |
| `python-multipart` | `0.0.22` (`requirements.lock`) | Apache-2.0 | Installed package metadata | VERIFIED |
| `pymysql` | `1.2.4` (`requirements.lock`) | MIT | Installed package metadata | VERIFIED |
| SQLite (`sqlite3`) | stdlib | Public Domain (SQLite) / PSF-2.0 | Python stdlib | VERIFIED |
