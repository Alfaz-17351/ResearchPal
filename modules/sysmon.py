"""Lightweight system stats: CPU, RAM, GPU (NVIDIA). No heavy deps."""

import shutil
import subprocess

try:
    import psutil
except Exception:
    psutil = None

_NVIDIA = shutil.which("nvidia-smi")
_CREATE_NO_WINDOW = 0x08000000


def cpu_ram():
    if not psutil:
        return None, None
    try:
        return psutil.cpu_percent(interval=None), psutil.virtual_memory().percent
    except Exception:
        return None, None


def gpu():
    """Return (util%, vram_used_mb, vram_total_mb) or (None, None, None)."""
    if not _NVIDIA:
        return None, None, None
    try:
        out = subprocess.run(
            [_NVIDIA, "--query-gpu=utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=4, creationflags=_CREATE_NO_WINDOW,
        ).stdout.strip().splitlines()
        if not out:
            return None, None, None
        util, used, total = (x.strip() for x in out[0].split(","))
        return float(util), float(used), float(total)
    except Exception:
        return None, None, None


def snapshot():
    c, r = cpu_ram()
    gu, vu, vt = gpu()
    return {"cpu": c, "ram": r, "gpu": gu, "vram_used": vu, "vram_total": vt}


def prime():
    """Call once at startup so the first cpu_percent reading is meaningful."""
    if psutil:
        try:
            psutil.cpu_percent(interval=None)
        except Exception:
            pass
