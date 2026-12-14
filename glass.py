"""Makes File Explorer and right-click menus translucent, and puts them back exactly as they were.

Nothing else is touched. The Start menu and the Windows 11 context menu draw themselves and follow the
Windows "Transparency effects" setting instead."""
import ctypes
from ctypes import wintypes as w

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32")

EVENTPROC = ctypes.WINFUNCTYPE(None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD)
ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def sig(fn, res, *args):
    fn.restype, fn.argtypes = res, args


sig(user32.SetWinEventHook, w.HANDLE, w.DWORD, w.DWORD, w.HMODULE, EVENTPROC, w.DWORD, w.DWORD, w.DWORD)
sig(user32.EnumWindows, w.BOOL, ENUMPROC, w.LPARAM)
sig(user32.IsWindowVisible, w.BOOL, w.HWND)
sig(user32.GetAncestor, w.HWND, w.HWND, w.UINT)
sig(user32.GetWindow, w.HWND, w.HWND, w.UINT)
sig(user32.GetClassNameW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
sig(user32.GetWindowLongW, w.LONG, w.HWND, ctypes.c_int)
sig(user32.SetWindowLongW, w.LONG, w.HWND, ctypes.c_int, w.LONG)
sig(user32.GetWindowRect, w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
sig(user32.SetLayeredWindowAttributes, w.BOOL, w.HWND, w.COLORREF, w.BYTE, w.DWORD)
sig(user32.GetPropW, w.HANDLE, w.HWND, w.LPCWSTR)
sig(user32.SetPropW, w.BOOL, w.HWND, w.LPCWSTR, w.HANDLE)
sig(user32.RemovePropW, w.HANDLE, w.HWND, w.LPCWSTR)
sig(user32.GetWindowThreadProcessId, w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
sig(user32.RedrawWindow, w.BOOL, w.HWND, ctypes.c_void_p, w.HANDLE, w.UINT)
sig(kernel32.OpenProcess, w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
sig(kernel32.QueryFullProcessImageNameW, w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
sig(kernel32.CloseHandle, w.BOOL, w.HANDLE)

MARK = "DesktopStudioGlass"  # set on every window we change, so it can be restored even after a crash
LAYERED = 0x80000
TARGETS = {"CabinetWClass": "glass_apps", "#32768": "glass_popups"}  # File Explorer, classic menus


def wanted(hwnd, config):
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, name, 64)
    key = TARGETS.get(name.value)
    if not key or not config[key] or not user32.IsWindowVisible(hwnd):
        return False
    # leave alone anything that already manages its own transparency
    return bool(user32.GetPropW(hwnd, MARK)) or not user32.GetWindowLongW(hwnd, -20) & LAYERED


def restore(hwnd):
    if user32.GetPropW(hwnd, MARK):
        user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) & ~LAYERED)
        user32.RemovePropW(hwnd, MARK)
        user32.RedrawWindow(hwnd, None, None, 0x1 | 0x4 | 0x80 | 0x400)


def update(hwnd, config):
    if not wanted(hwnd, config):
        restore(hwnd)
        return
    ex = user32.GetWindowLongW(hwnd, -20)
    if not ex & LAYERED:
        user32.SetPropW(hwnd, MARK, 1)
        user32.SetWindowLongW(hwnd, -20, ex | LAYERED)
    user32.SetLayeredWindowAttributes(hwnd, 0, max(50, min(100, config["glass_level"])) * 255 // 100, 2)


def every_window(action):
    def visit(hwnd, _):
        action(hwnd)
        return True

    user32.EnumWindows(ENUMPROC(visit), 0)


class Glass:
    """Needs a message loop on the calling thread: Windows delivers the events there."""

    def __init__(self, config):
        self.config = config
        self.proc = EVENTPROC(self.event)
        # window shown, brought to front, finished resizing: no polling needed
        for first in (0x8002, 0x0003, 0x000B):
            user32.SetWinEventHook(first, first, None, self.proc, 0, 0, 0)
        self.apply(config)

    def event(self, hook, event, hwnd, object_id, child, thread, time):
        if hwnd and object_id == 0 and (self.config["glass_apps"] or self.config["glass_popups"]):
            update(hwnd, self.config)

    def apply(self, config):
        self.config = config
        every_window(lambda hwnd: update(hwnd, config))

    def restore_all(self):
        every_window(restore)
