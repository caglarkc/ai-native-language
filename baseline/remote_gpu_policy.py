"""Narrow user exception requires the reviewed, versioned decision and guard.

This does not measure GPU use or approve F00 economic thresholds. It permits
only the fixed NVIDIA DEV route after live evidence has authorized the process.
"""
import hashlib
from pathlib import Path

DECISION=Path(__file__).resolve().parents[1]/'docs/decisions/F03-T04-nvidia-gpu-exception-v1.md'
DECISION_SHA256='340c5e01c3a16fe754af17437196bc449730d5b1f99e07d14b78d0995a854266'


def require_supported():
    from baseline.guard_context import remote_model_authorized
    from baseline.launch_guard import _read
    from prototype.provider import NVIDIA_MODEL,NVIDIA_URL
    if not remote_model_authorized(): raise RuntimeError('reviewed remote user exception is not authorized')
    if (NVIDIA_MODEL!='nvidia/nemotron-3.5-super-vl-120b-a12b'
        or NVIDIA_URL!='https://integrate.api.nvidia.com/v1/chat/completions'):
        raise RuntimeError('provider outside user exception')
    if hashlib.sha256(_read(DECISION,32768)).hexdigest()!=DECISION_SHA256:
        raise RuntimeError('reviewed remote user decision changed')
