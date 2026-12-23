#!/usr/bin/env python3
"""Phase 00: offline environment report -> .agent/preflight.json. Makes NO network calls."""
import importlib.util, json, os, platform, shutil, sys
from pathlib import Path

def mem_gb():
    try:
        for l in open('/proc/meminfo'):
            if l.startswith('MemTotal'):
                return round(int(l.split()[1]) / 1048576, 1)
    except OSError:
        return None

mods = {m: importlib.util.find_spec(m) is not None for m in ('yaml', 'pytest', 'llama_cpp', 'gradio', 'pydantic')}
rep = {'python': platform.python_version(), 'python_ok': sys.version_info >= (3, 10), 'os': platform.platform(),
       'cpu_count': os.cpu_count(), 'ram_gb': mem_gb(), 'free_disk_gb': round(shutil.disk_usage('.').free / 1e9, 1),
       'modules_present': mods, 'notes': 'llama_cpp/gradio are only needed from Phase 06/07; pytest+yaml from Phase 01.'}
Path('.agent').mkdir(exist_ok=True); json.dump(rep, open('.agent/preflight.json', 'w'), indent=2)
print(json.dumps(rep, indent=2)); sys.exit(0 if rep['python_ok'] else 1)
