"""Loader for Vibe-Trading modules.

Adds the Vibe-Trading repo to Python path so all modules are importable.
"""
import sys
import os

_VIBE_TRADING_PATH = "/workspace/github__HKUDS__Vibe-Trading/agent"

if _VIBE_TRADING_PATH not in sys.path:
    sys.path.insert(0, _VIBE_TRADING_PATH)

# Also add parent for 'agent' package imports
_PARENT = "/workspace/github__HKUDS__Vibe-Trading"
if _PARENT not in sys.path:
    sys.path.insert(0, _PARENT)
