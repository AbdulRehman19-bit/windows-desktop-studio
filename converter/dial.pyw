"""Double right-click a file in Explorer to open a circular converter dial."""
import ctypes
import json
import math
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from ctypes import wintypes as w

from PIL import Image, ImageDraw, ImageFont

import convert

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except OSError:
    pass

LRESULT = w.LPARAM
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)


class MSLL(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_void_p)]


class KBLL(ctypes.Structure):
    _fields_ = [("vk", w.DWORD), ("scan", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_void_p)]


class BLEND(ctypes.Structure):
    _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_byte)]


class BMIH(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD),
                ("compression", w.DWORD), ("image", w.DWORD), ("xppm", w.LONG), ("yppm", w.LONG),
                ("used", w.DWORD), ("important", w.DWORD)]


def sig(fn, res, *args):
    fn.restype, fn.argtypes = res, args


sig(user32.SetWindowsHookExW, w.HHOOK, ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD)
sig(user32.CallNextHookEx, LRESULT, w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM)
sig(user32.GetForegroundWindow, w.HWND)
sig(user32.WindowFromPoint, w.HWND, w.POINT)
sig(user32.GetAncestor, w.HWND, w.HWND, w.UINT)
sig(user32.GetClassNameW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
sig(user32.GetParent, w.HWND, w.HWND)
sig(user32.GetWindowLongW, w.LONG, w.HWND, ctypes.c_int)
sig(user32.SetWindowLongW, w.LONG, w.HWND, ctypes.c_int, w.LONG)
sig(user32.SetForegroundWindow, w.BOOL, w.HWND)
sig(user32.GetDC, w.HDC, w.HWND)
sig(user32.ReleaseDC, ctypes.c_int, w.HWND, w.HDC)
sig(user32.UpdateLayeredWindow, w.BOOL, w.HWND, w.HDC, ctypes.POINTER(w.POINT), ctypes.POINTER(w.SIZE),
    w.HDC, ctypes.POINTER(w.POINT), w.COLORREF, ctypes.POINTER(BLEND), w.DWORD)
sig(gdi32.CreateCompatibleDC, w.HDC, w.HDC)
sig(gdi32.CreateDIBSection, w.HBITMAP, w.HDC, ctypes.c_void_p, w.UINT, ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD)
sig(gdi32.SelectObject, w.HGDIOBJ, w.HDC, w.HGDIOBJ)
sig(gdi32.DeleteObject, w.BOOL, w.HGDIOBJ)
sig(gdi32.DeleteDC, w.BOOL, w.HDC)

events = queue.Queue()
dial_rect = None  # (centre x, centre y, radius) while the dial is open


def explorer_window(point):
    """Handle for the Explorer window under the point, 0 for the desktop, None for anything else."""
    root = user32.GetAncestor(user32.WindowFromPoint(point), 2)
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(root, name, 64)
    if name.value == "CabinetWClass":
        return root
    if name.value in ("Progman", "WorkerW"):
        return 0
    return None


def hooks():
    """Watch the mouse and Esc. Runs on its own thread so the interface can never stall input."""
    last = {"time": 0, "pt": (0, 0), "window": None}
    swallow_up = [False]

    def mouse(code, wparam, lparam):
        if code == 0 and wparam != 0x200:  # plain movement is passed straight on
            info = ctypes.cast(lparam, ctypes.POINTER(MSLL)).contents
            x, y = info.pt.x, info.pt.y
            if wparam == 0x204:  # right button down
                window = explorer_window(info.pt)
                near = abs(x - last["pt"][0]) <= 8 and abs(y - last["pt"][1]) <= 8
                if last["window"] is not None and near and info.time - last["time"] <= user32.GetDoubleClickTime():
                    # second click: keep it from Windows and open the dial
                    events.put(("open", last["window"], x, y))
                    last["window"] = None
                    swallow_up[0] = True
                    return 1
                last.update(time=info.time, pt=(x, y), window=window)
            elif wparam == 0x205 and swallow_up[0]:
                swallow_up[0] = False
                return 1
            elif wparam == 0x201 and dial_rect:  # left click outside the dial closes it
                cx, cy, r = dial_rect
                if math.hypot(x - cx, y - cy) > r:
                    events.put(("close",))
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def keys(code, wparam, lparam):
        if code == 0 and dial_rect:
            info = ctypes.cast(lparam, ctypes.POINTER(KBLL)).contents
            if info.vk == 0x1B and not info.flags & 0x10:  # a real Esc, not the one we send
                if wparam in (0x100, 0x104):
                    events.put(("close",))
                return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    mouse_proc, key_proc = HOOKPROC(mouse), HOOKPROC(keys)
    user32.SetWindowsHookExW(14, mouse_proc, None, 0)
    user32.SetWindowsHookExW(13, key_proc, None, 0)
    msg = w.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        pass


def font(size, bold=False):
    return ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", int(size))


def draw_dial(options, hover, title, subtitle, scale):
    """The ring of options, drawn at 3x and shrunk for smooth edges."""
    size = int(360 * scale)
    k = scale * 3
    big = Image.new("RGBA", (size * 3, size * 3))
    d = ImageDraw.Draw(big)
    c = size * 1.5
    step = 360 / max(len(options), 1)

    def point(angle, radius):
        a = math.radians(angle)
        return c + radius * math.cos(a), c + radius * math.sin(a)

    def wedge(start, end, outer, inner, fill):
        n = max(int((end - start) / 3), 2)
        angles = [start + (end - start) * i / n for i in range(n + 1)]
        d.polygon([point(a, outer) for a in angles] + [point(a, inner) for a in reversed(angles)], fill=fill)

    for i, option in enumerate(options):
        mid = -90 + i * step
        gap = 1.0 if len(options) > 1 else 0
        on = i == hover
        outer = (172 if on else 160) * k
        wedge(mid - step / 2 + gap, mid + step / 2 - gap, outer, 68 * k,
              (128, 118, 220, 255) if on else (244, 242, 238, 250))
        x, y = point(mid, 114 * k)
        ink = (255, 255, 255, 255) if on else (45, 45, 48, 255)
        if option == "jpg":
            d.text((x, y - 7 * k), "JPG", font=font(15 * k, True), fill=ink, anchor="mm")
            d.text((x, y + 11 * k), "70%", font=font(11 * k), fill=ink, anchor="mm")
        else:
            label = "Rename" if option == "rename" else option.upper()
            d.text((x, y), label, font=font(15 * k, True), fill=ink, anchor="mm")

    d.ellipse([c - 66 * k, c - 66 * k, c + 66 * k, c + 66 * k], fill=(208, 212, 210, 255))
    d.ellipse([c - 59 * k, c - 59 * k, c + 59 * k, c + 59 * k], fill=(255, 255, 255, 255))
    d.text((c, c - 8 * k), title, font=font(15 * k, True), fill=(35, 35, 38, 255), anchor="mm")
    d.text((c, c + 13 * k), subtitle, font=font(11 * k), fill=(120, 120, 125, 255), anchor="mm")
    return big.resize((size, size), Image.LANCZOS)


def paint(hwnd, image, x, y):
    """Show an image with real transparency on a layered window."""
    width, height = image.size
    data = image.convert("RGBa").tobytes("raw", "BGRa")
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    header = BMIH(ctypes.sizeof(BMIH), width, -height, 1, 32)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(screen, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    ctypes.memmove(bits, data, len(data))
    old = gdi32.SelectObject(memory, bitmap)
    user32.UpdateLayeredWindow(hwnd, screen, ctypes.byref(w.POINT(x, y)), ctypes.byref(w.SIZE(width, height)),
                               memory, ctypes.byref(w.POINT(0, 0)), 0, ctypes.byref(BLEND(0, 0, 255, 1)), 2)
    gdi32.SelectObject(memory, old)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(None, screen)


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.scale = self.root.winfo_fpixels("1i") / 96
        self.helper = None
        self.window = None
        self.files, self.options, self.hover = [], [], -1
        self.lock = threading.Lock()
        self.idle = None
        threading.Thread(target=hooks, daemon=True).start()
        self.root.after(50, self.poll)

    def start_helper(self):
        self.helper = subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
             os.path.join(convert.HERE, "selection.ps1")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW)

    def selected(self, window):
        """Ask the helper for the selection. It uses far more memory than the app, so it only runs while needed."""
        with self.lock:
            if self.idle:
                self.idle.cancel()
            if self.helper is None or self.helper.poll() is not None:
                self.start_helper()
            self.helper.stdin.write(f"{window}\n")
            self.helper.stdin.flush()
            files = json.loads(self.helper.stdout.readline().lstrip("﻿") or "[]")
            self.idle = threading.Timer(30, self.stop_helper)
            self.idle.daemon = True
            self.idle.start()
            return files

    def stop_helper(self):
        with self.lock:
            if self.helper:
                self.helper.stdin.close()  # the script ends when its input does
                self.helper.wait()
                self.helper = None

    def poll(self):
        try:
            while True:
                event = events.get_nowait()
                if event[0] == "open":
                    # close the context menu that the first right-click opened
                    self.root.after(60, self.open, *event[1:])
                elif event[0] == "close":
                    self.close()
                elif event[0] == "files":
                    self.open_dial(*event[1:])
                elif event[0] == "done":
                    self.toast(*event[1:])
        except queue.Empty:
            pass
        self.root.after(50, self.poll)

    def open(self, window, x, y):
        self.close()
        user32.keybd_event(0x1B, 0, 0, 0)
        user32.keybd_event(0x1B, 0, 2, 0)
        threading.Thread(target=lambda: events.put(("files", self.selected(window), x, y)), daemon=True).start()

    def open_dial(self, files, x, y):
        global dial_rect
        self.close()
        if not files:
            self.toast("Select a file first", x, y)
            return
        self.files = files
        self.options = convert.common_targets(files) + (["rename"] if len(files) == 1 else [])
        if not self.options:
            self.toast("These files share no format", x, y)
            return
        size = int(360 * self.scale)
        left, top = x - size // 2, y - size // 2
        # keep the whole dial on the screen it was opened on
        monitor = user32.MonitorFromPoint
        monitor.restype, monitor.argtypes = w.HANDLE, (w.POINT, w.DWORD)

        class MI(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("screen", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

        info = MI(ctypes.sizeof(MI))
        user32.GetMonitorInfoW.argtypes = (w.HANDLE, ctypes.c_void_p)
        user32.GetMonitorInfoW(monitor(w.POINT(x, y), 2), ctypes.byref(info))
        left = max(info.work.left, min(left, info.work.right - size))
        top = max(info.work.top, min(top, info.work.bottom - size))
        self.pos = (left, top)

        self.window = tk.Toplevel(self.root)
        self.window.overrideredirect(True)
        self.window.geometry(f"{size}x{size}+{left}+{top}")
        self.window.attributes("-topmost", True)
        self.window.config(cursor="hand2")
        self.window.update_idletasks()
        self.hwnd = user32.GetParent(self.window.winfo_id()) or self.window.winfo_id()
        user32.SetWindowLongW(self.hwnd, -20, user32.GetWindowLongW(self.hwnd, -20) | 0x80000 | 0x80)
        self.window.bind("<Motion>", self.motion)
        self.window.bind("<Leave>", lambda e: self.set_hover(-1))
        self.window.bind("<ButtonRelease-1>", self.click)
        self.hover = -1
        self.redraw()
        dial_rect = (left + size // 2, top + size // 2, 172 * self.scale)

    def redraw(self):
        kinds = {convert.kind(f).upper() or "FILE" for f in self.files}
        title = f"{len(self.files)} {kinds.pop() if len(kinds) == 1 else 'FILES'}"
        paint(self.hwnd, draw_dial(self.options, self.hover, title, "Esc to close", self.scale), *self.pos)

    def sector(self, event):
        c = 180 * self.scale
        dx, dy = event.x - c, event.y - c
        distance = math.hypot(dx, dy) / self.scale
        if distance < 68:
            return None
        if distance > 172:
            return -1
        step = 360 / len(self.options)
        return int(((math.degrees(math.atan2(dy, dx)) + 90 + step / 2) % 360) // step)

    def set_hover(self, index):
        if self.window and index != self.hover:
            self.hover = index
            self.redraw()

    def motion(self, event):
        index = self.sector(event)
        self.set_hover(-1 if index is None else index)

    def click(self, event):
        index = self.sector(event)
        if index == -1:
            return
        files, option = self.files, None if index is None else self.options[index]
        x, y = event.x_root, event.y_root
        self.close()
        if option == "rename":
            self.ask_name(files[0], x, y)
        elif option:
            self.toast(f"Converting to {option.upper()}...", x, y)
            threading.Thread(target=self.work, args=(files, option, x, y), daemon=True).start()

    def work(self, files, target, x, y):
        made, errors = 0, []
        for path in files:
            try:
                convert.convert(path, target)
                made += 1
            except Exception as error:
                errors.append(f"{os.path.basename(path)}: {error}")
        text = f"Saved {made} {target.upper()} file{'s' if made != 1 else ''}"
        if errors:
            text = f"{len(errors)} failed. {errors[0][:120]}"
        events.put(("done", text, x, y))

    def close(self):
        global dial_rect
        dial_rect = None
        if self.window:
            self.window.destroy()
            self.window = None

    def card(self, x, y):
        top = tk.Toplevel(self.root, bg="#8076dc", padx=2, pady=2)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.geometry(f"+{x - 100}+{y + 20}")
        body = tk.Frame(top, bg="#f4f2ee", padx=14, pady=10)
        body.pack()
        return top, body

    def toast(self, text, x, y):
        if getattr(self, "note", None) and self.note.winfo_exists():
            self.note.destroy()
        self.note, body = self.card(x, y)
        tk.Label(body, text=text, bg="#f4f2ee", fg="#2d2d30", font=("Segoe UI", 10), wraplength=360).pack()
        self.note.after(5000 if "failed" in text else 2500, self.note.destroy)

    def ask_name(self, path, x, y):
        top, body = self.card(x, y)
        stem, ext = os.path.splitext(os.path.basename(path))
        tk.Label(body, text=f"Rename ({ext} is kept)", bg="#f4f2ee", fg="#2d2d30",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        entry = tk.Entry(body, width=34, font=("Segoe UI", 11), relief="flat")
        entry.insert(0, stem)
        entry.select_range(0, "end")
        entry.pack(pady=6, ipady=4)
        message = tk.Label(body, text="Enter to save, Esc to cancel", bg="#f4f2ee", fg="#78787d",
                           font=("Segoe UI", 9), wraplength=270)
        message.pack(anchor="w")

        def save(_):
            try:
                convert.rename(path, entry.get())
                top.destroy()
            except (OSError, ValueError) as error:
                message.config(text=str(error), fg="#b3261e")

        entry.bind("<Return>", save)
        entry.bind("<Escape>", lambda e: top.destroy())
        top.update()
        user32.SetForegroundWindow(user32.GetParent(top.winfo_id()) or top.winfo_id())
        entry.focus_force()


if __name__ == "__main__":
    mutex = kernel32.CreateMutexW(None, False, "CircleConverterDial")
    if ctypes.get_last_error() == 183:  # already running
        sys.exit()
    App().root.mainloop()
