"""Deterministic 0.1 core. Model inference is intentionally not a dependency."""
from .codec import CoreError, canonical, decode, encode
from .graph import validate, run
