"""Chal rahe apps ki list (Windows API, koi extra package nahi)."""
import ctypes as C
import os
from ctypes import wintypes as W


class PROCESSENTRY32W(C.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD),
                ("th32DefaultHeapID", C.c_size_t), ("th32ModuleID", W.DWORD),
                ("cntThreads", W.DWORD), ("th32ParentProcessID", W.DWORD),
                ("pcPriClassBase", W.LONG), ("dwFlags", W.DWORD),
                ("szExeFile", W.WCHAR * 260)]


def processes():
    """{pid: (parent_pid, exe_name)}"""
    k = C.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = C.c_void_p
    for f in (k.Process32FirstW, k.Process32NextW):
        f.argtypes = [C.c_void_p, C.POINTER(PROCESSENTRY32W)]
    k.CloseHandle.argtypes = [C.c_void_p]
    snap = k.CreateToolhelp32Snapshot(2, 0)
    entry = PROCESSENTRY32W()
    entry.dwSize = C.sizeof(entry)
    found = {}
    ok = k.Process32FirstW(snap, C.byref(entry))
    while ok:
        found[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile)
        ok = k.Process32NextW(snap, C.byref(entry))
    k.CloseHandle(snap)
    return found


def windowed_apps():
    """Jin apps ki window khuli hai: [(exe_name, window_title)]"""
    u = C.WinDLL("user32")
    callback = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    u.EnumWindows.argtypes = [callback, W.LPARAM]
    u.IsWindowVisible.argtypes = [W.HWND]
    u.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
    u.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
    procs, apps = processes(), {}

    def each(hwnd, _):
        title = C.create_unicode_buffer(256)
        u.GetWindowTextW(hwnd, title, 256)
        if u.IsWindowVisible(hwnd) and title.value:
            pid = W.DWORD()
            u.GetWindowThreadProcessId(hwnd, C.byref(pid))
            if pid.value in procs and pid.value != os.getpid():
                apps.setdefault(procs[pid.value][1], title.value)
        return True

    u.EnumWindows(callback(each), 0)
    return sorted(apps.items(), key=lambda a: a[0].lower())


def find_root_pid(exe_name, procs=None):
    """Is naam ka sabse upar wala process (uske children bhi capture honge)."""
    procs = procs if procs is not None else processes()
    name = exe_name.lower()
    matches = [p for p, (_, n) in procs.items() if n.lower() == name]
    for pid in matches:
        parent = procs[pid][0]
        if parent not in matches:
            return pid
    return matches[0] if matches else None
