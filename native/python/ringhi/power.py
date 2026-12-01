"""Automatic Windows workstation power protection during batch flashing.

Prevents OS sleep while a hardware batch is running and disables Windows USB
Selective Suspend on the active power scheme when permitted. Failures never
block or interrupt flashing, and no UAC elevation prompt is ever raised.
"""

from __future__ import annotations
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import threading

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
USB_SUBGROUP_GUID = "2a737441-1930-4402-8d77-b2bebba308a3"
USB_SELECTIVE_SUSPEND_GUID = "48e6b7a6-50f5-4782-a5d4-53bb8f07e226"

_usb_lock = threading.Lock()
_usb_attempted = False


class SleepGuard:
    """Keep the Windows host awake on the owning thread for an active batch."""

    def __init__(self, setter=None):
        self._setter = setter
        self.active = False

    def _call(self, flags):
        if self._setter is not None:
            return self._setter(flags)
        if sys.platform != "win32":
            return 0
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
        kernel.SetThreadExecutionState.restype = ctypes.c_uint32
        return kernel.SetThreadExecutionState(flags)

    def acquire(self):
        if self.active:
            return
        try:
            self._call(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
            self.active = True
        except OSError:
            self.active = False

    def release(self):
        if not self.active:
            return
        self.active = False
        try:
            self._call(ES_CONTINUOUS)
        except OSError:
            pass


def _powercfg_path():
    root = os.environ.get("SystemRoot", r"C:\Windows")
    candidate = Path(root) / "System32" / "powercfg.exe"
    return str(candidate) if candidate.exists() else "powercfg.exe"


def disable_usb_selective_suspend(runner=None):
    """Best-effort disable Windows USB Selective Suspend on AC and DC power."""
    if runner is None and sys.platform != "win32":
        return False
    exe = _powercfg_path() if runner is None else "powercfg.exe"
    commands = (
        [exe, "/setacvalueindex", "SCHEME_CURRENT", USB_SUBGROUP_GUID, USB_SELECTIVE_SUSPEND_GUID, "0"],
        [exe, "/setdcvalueindex", "SCHEME_CURRENT", USB_SUBGROUP_GUID, USB_SELECTIVE_SUSPEND_GUID, "0"],
        [exe, "/setactive", "SCHEME_CURRENT"],
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    ok = True
    for cmd in commands:
        try:
            if runner is not None:
                code = runner(cmd)
            else:
                result = subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    timeout=5,
                    creationflags=flags,
                    check=False,
                )
                code = result.returncode
            if code != 0:
                ok = False
        except (OSError, subprocess.SubprocessError):
            return False
    return ok


def ensure_usb_power_ready_async(runner=None):
    """Run USB Selective Suspend disablement once per process without blocking."""
    global _usb_attempted
    if runner is None and sys.platform != "win32":
        return
    with _usb_lock:
        if _usb_attempted and runner is None:
            return
        if runner is None:
            _usb_attempted = True
    thread = threading.Thread(
        target=disable_usb_selective_suspend,
        args=(runner,),
        name="RingHi-usb-power",
        daemon=True,
    )
    thread.start()
    return thread
