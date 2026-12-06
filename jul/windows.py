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


def listen_hotkey(stop, callback, report):
    if os.name != "nt":
        report(False)
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    hotkey_id, wm_hotkey = 1, 0x0312
    control_alt_no_repeat = 0x0002 | 0x0001 | 0x4000
    registered = user32.RegisterHotKey(None, hotkey_id, control_alt_no_repeat, ord("J"))
    report(bool(registered))
    if not registered:
        return
    try:
        msg = wintypes.MSG()
        while not stop.wait(0.05):
            if user32.PeekMessageW(ctypes.byref(msg), None, wm_hotkey, wm_hotkey, 1):
                if msg.wParam == hotkey_id:
                    callback()
    finally:
        user32.UnregisterHotKey(None, hotkey_id)

