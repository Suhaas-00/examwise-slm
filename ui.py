#!/usr/bin/env python3
"""Root launcher for Gradio UI."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))

from elig.ui import main

if __name__ == '__main__':
    main()
