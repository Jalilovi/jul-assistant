import os
import subprocess
import sys

from .settings import ROOT

PREFERENCES = r"Software\JulAssistant"


def get_preference(name, default):
    if os.name != "nt":
        return default
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PREFERENCES) as key:
            return bool(winreg.QueryValueEx(key, name)[0])
    except OSError:
        return default


def set_preference(name, value):
    if os.name != "nt":
        return
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, PREFERENCES, access=winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(value))


def set_windows_startup(enabled):
    if os.name != "nt":
        return
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, access=winreg.KEY_SET_VALUE) as key:
        if enabled:
            executable = sys.executable
            if executable.lower().endswith("python.exe"):
                executable = executable[:-4] + "w.exe"
            value = subprocess.list2cmdline([executable, str(ROOT / "main.py"), "--tray"])
            winreg.SetValueEx(key, "JulAssistant", 0, winreg.REG_SZ, value)
        else:
            try:
                winreg.DeleteValue(key, "JulAssistant")
            except FileNotFoundError:
                pass


def acquire_instance():
    if os.name != "nt":
        return True
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel.CreateMutexW(None, False, r"Local\JulAssistantV1")
    return handle if ctypes.get_last_error() != 183 else None

