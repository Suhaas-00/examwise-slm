"""Fallback runner for machines WITHOUT pytest (collects test_* functions). Run from the repo root. Prefer: pytest -q"""
import importlib, sys, traceback, pathlib
sys.path.insert(0, 'tests')
fails = n = 0
for f in sorted(pathlib.Path('tests').glob('test_*.py')):
    m = importlib.import_module(f.stem)
    for name in dir(m):
        if name.startswith('test_'):
            n += 1
            try:
                getattr(m, name)(); print('PASS', f.stem, name)
            except Exception:
                fails += 1; print('FAIL', f.stem, name); traceback.print_exc()
print(f'{n - fails}/{n} passed')
sys.exit(1 if fails else 0)
