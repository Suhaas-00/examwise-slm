"""E2.6: FastAPI service package (never imports oracle or sampling)."""
from .app import create_app

__all__ = ['create_app']
