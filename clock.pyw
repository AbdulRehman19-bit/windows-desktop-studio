"""Stacked clock that sits on the wallpaper, with an optional overlay mode. Plain Win32 + Pillow, no GUI toolkit."""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes as w

from PIL import Image, ImageDraw

import glass
import render

HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "icon.ico")

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32")

LRESULT = w.LPARAM
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", WNDPROC), ("clsextra", ctypes.c_int), ("wndextra", ctypes.c_int),
                ("instance", w.HINSTANCE), ("icon", w.HICON), ("cursor", w.HANDLE), ("brush", w.HBRUSH),
                ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class BLEND(ctypes.Structure):
    _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_byte)]


class BMIH(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD),
                ("compression", w.DWORD), ("image", w.DWORD), ("xppm", w.LONG), ("yppm", w.LONG),
                ("used", w.DWORD), ("important", w.DWORD)]


class WINDOWPOS(ctypes.Structure):
    _fields_ = [("hwnd", w.HWND), ("after", w.HWND), ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("cx", ctypes.c_int), ("cy", ctypes.c_int), ("flags", w.UINT)]


class NOTIFYICON(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("hwnd", w.HWND), ("id", w.UINT), ("flags", w.UINT), ("message", w.UINT),
                ("icon", w.HICON), ("tip", w.WCHAR * 128), ("state", w.DWORD), ("statemask", w.DWORD),
                ("info", w.WCHAR * 256), ("version", w.UINT), ("title", w.WCHAR * 64), ("infoflags", w.DWORD),
                ("guid", ctypes.c_byte * 16), ("balloon", w.HICON)]


def sig(fn, res, *args):
    fn.restype, fn.argtypes = res, args


sig(kernel32.GetModuleHandleW, w.HMODULE, w.LPCWSTR)
sig(user32.RegisterClassW, w.ATOM, ctypes.POINTER(WNDCLASS))
sig(user32.CreateWindowExW, w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
sig(user32.DefWindowProcW, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
sig(user32.DestroyWindow, w.BOOL, w.HWND)
sig(user32.UnregisterClassW, w.BOOL, w.LPCWSTR, w.HINSTANCE)
sig(user32.SetWindowRgn, ctypes.c_int, w.HWND, w.HRGN, w.BOOL)
sig(user32.IsWindow, w.BOOL, w.HWND)
sig(user32.ShowWindow, w.BOOL, w.HWND, ctypes.c_int)
sig(user32.SetWindowPos, w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT)
sig(user32.GetWindowRect, w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
sig(user32.FindWindowW, w.HWND, w.LPCWSTR, w.LPCWSTR)
sig(user32.IsWindowVisible, w.BOOL, w.HWND)
sig(user32.SetWindowLongPtrW, w.LPARAM, w.HWND, ctypes.c_int, w.LPARAM)
sig(user32.SetTimer, w.WPARAM, w.HWND, w.WPARAM, w.UINT, w.LPVOID)
sig(user32.LoadCursorW, w.HANDLE, w.HINSTANCE, w.LPVOID)
sig(user32.LoadImageW, w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT)
sig(user32.CreatePopupMenu, w.HMENU)
sig(user32.AppendMenuW, w.BOOL, w.HMENU, w.UINT, w.WPARAM, w.LPCWSTR)
sig(user32.TrackPopupMenu, ctypes.c_int, w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID)
sig(user32.DestroyMenu, w.BOOL, w.HMENU)
sig(user32.SetForegroundWindow, w.BOOL, w.HWND)
sig(user32.PostMessageW, w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
sig(user32.MonitorFromRect, w.HANDLE, ctypes.POINTER(w.RECT), w.DWORD)
sig(user32.RegisterHotKey, w.BOOL, w.HWND, ctypes.c_int, w.UINT, w.UINT)
sig(user32.GetDC, w.HDC, w.HWND)
sig(user32.ReleaseDC, ctypes.c_int, w.HWND, w.HDC)
sig(user32.UpdateLayeredWindow, w.BOOL, w.HWND, w.HDC, ctypes.POINTER(w.POINT), ctypes.POINTER(w.SIZE),
    w.HDC, ctypes.POINTER(w.POINT), w.COLORREF, ctypes.POINTER(BLEND), w.DWORD)
sig(gdi32.CreateCompatibleDC, w.HDC, w.HDC)
sig(gdi32.CreateDIBSection, w.HBITMAP, w.HDC, ctypes.c_void_p, w.UINT, ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD)
sig(gdi32.SelectObject, w.HGDIOBJ, w.HDC, w.HGDIOBJ)
sig(gdi32.DeleteObject, w.BOOL, w.HGDIOBJ)
sig(gdi32.DeleteDC, w.BOOL, w.HDC)
sig(shell32.Shell_NotifyIconW, w.BOOL, w.DWORD, ctypes.POINTER(NOTIFYICON))

def paint(hwnd, image, position=None):
    width, height = image.size
    data = image.convert("RGBa").tobytes("raw", "BGRa")
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    header = BMIH(ctypes.sizeof(BMIH), width, -height, 1, 32)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(screen, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    ctypes.memmove(bits, data, len(data))
    old = gdi32.SelectObject(memory, bitmap)
    user32.UpdateLayeredWindow(hwnd, screen, ctypes.byref(w.POINT(*position)) if position else None, ctypes.byref(w.SIZE(width, height)),
                               memory, ctypes.byref(w.POINT(0, 0)), 0, ctypes.byref(BLEND(0, 0, 255, 1)), 2)
    gdi32.SelectObject(memory, old)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(None, screen)


def make_icon():
    image = Image.new("RGBA", (256, 256))
    ImageDraw.Draw(image).rounded_rectangle([8, 8, 248, 248], 56, fill=(236, 234, 238, 255))
    config = dict(render.load_settings(), font="Condensed", layout="Stacked", fill="Solid", colour=[22, 22, 24],
                  opacity=100, scale=1.0, stretch=1.0, date=False, hours24=False)
    clock = render.draw_clock(config, 190, time.strptime("12:07", "%H:%M"))
    image.alpha_composite(clock, ((256 - clock.width) // 2, (256 - clock.height) // 2))
    image.save(ICON, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)])


class Clock:
    def __init__(self):
        self.config = render.load_settings()
        self.stamp = None
        self.hwnd = None
        self.shown = None
        self.layer = None
        self.line = None
        self.line_key = None
        self.editor = None
        self.parts = {}  # the top bar and music card, while they are switched on
        self.retry = {}
        self.retired = []
        self.instance = kernel32.GetModuleHandleW(None)
        self.proc = WNDPROC(self.handle)
        cursor = user32.LoadCursorW(None, 32512)
        for name in ("ClockWidgetControl", "ClockWidgetFace"):
            user32.RegisterClassW(ctypes.byref(WNDCLASS(0, self.proc, 0, 0, self.instance, None, cursor,
                                                        None, None, name)))
        # a hidden window owns the tray icon and timer, so they survive if the face is destroyed
        self.control = user32.CreateWindowExW(0x80, "ClockWidgetControl", "Clock Widget", 0x80000000,
                                              0, 0, 0, 0, None, None, self.instance, None)
        self.taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        if not os.path.exists(ICON):
            make_icon()
        self.add_tray()
        self.create_face()
        self.glass = glass.Glass(self.config)
        user32.SetTimer(self.control, 1, 500, None)

    def save(self, *keys):
        render.save_settings({key: self.config[key] for key in keys})

    def add_tray(self):
        data = NOTIFYICON(ctypes.sizeof(NOTIFYICON), self.control, 1, 0x1 | 0x2 | 0x4, 0x8001)
        data.icon = user32.LoadImageW(None, ICON, 1, 16, 16, 0x10)
        data.tip = "Desktop Studio"
        shell32.Shell_NotifyIconW(0, ctypes.byref(data))

    def remove_tray(self):
        shell32.Shell_NotifyIconW(2, ctypes.byref(NOTIFYICON(ctypes.sizeof(NOTIFYICON), self.control, 1)))

    def create_face(self):
        self.hwnd = user32.CreateWindowExW(0x80000 | 0x80 | 0x20, "ClockWidgetFace", "Clock", 0x80000000,
                                           0, 0, 1, 1, None, None, self.instance, None)
        self.redraw()
        user32.ShowWindow(self.hwnd, 4 if self.config["clock"] else 0)  # show without taking focus
        self.apply_mode()

    def apply_mode(self):
        overlay = self.config["overlay"]
        # owned by the desktop, the clock stays visible through Win+D
        owner = 0 if overlay else (user32.FindWindowW("Progman", None) or 0)
        user32.SetWindowLongPtrW(self.hwnd, -8, owner)
        style = 0x80000 | 0x80 | 0x20 | 0x08000000  # layered, no taskbar button, clicks pass through, never focused
        user32.SetWindowLongPtrW(self.hwnd, -20, style | (0x8 if overlay else 0))
        user32.SetWindowPos(self.hwnd, -1 if overlay else -2, 0, 0, 0, 0, 0x13)
        if not overlay:
            user32.SetWindowPos(self.hwnd, 1, 0, 0, 0, 0, 0x13)

    def minute(self):
        return time.strftime("%d %H%M")

    def update_line(self):
        """Recompute the depth line only when the wallpaper or its settings change."""
        if not self.config["depth"]:
            self.line, self.line_key = None, None
            return False
        key = (render.wallpaper_key(), self.config["sensitivity"], str(self.config["trace"]))
        if key == self.line_key:
            return False
        self.line, self.line_key = render.horizon_for(self.config), key
        return True

    def redraw(self):
        """Draw the digits again and place them."""
        self.update_line()
        self.shown = self.minute()
        self.layer = render.draw_clock(self.config, render.screen_size()[1])
        cx, top = self.config["cx"], self.config["y"]
        # reset if never placed, or if the saved spot is on a screen that is gone
        if cx is None or not user32.MonitorFromRect(ctypes.byref(w.RECT(cx - 20, top + 20, cx + 20, top + 60)), 0):
            cx, top = render.default_position(self.config, self.layer.size, self.line)
            self.config["cx"], self.config["y"] = cx, top
            self.save("cx", "y")
        self.compose((cx - self.layer.width // 2, top), move=True)

    def compose(self, position, move=False):
        """Mask the digits for where they are now."""
        image = render.apply_depth(self.layer, self.line, *position)
        paint(self.hwnd, image, position if move else None)

    def position(self):
        rect = w.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
        return rect.left, rect.top

    def run_parts(self):
        """The top bar and music card live in this process, loaded only while switched on.
        Each closes its own window when switched off."""
        for name in ("topbar", "media"):
            part = self.parts.get(name)
            if part and not user32.IsWindow(part.hwnd):
                self.release(name)
            if name not in self.parts and self.config[name] and time.time() > self.retry.get(name, 0):
                try:
                    if name == "topbar":
                        import topbar
                        self.parts[name] = topbar.TopBar()
                    else:
                        import media
                        import nowplaying
                        self.parts[name] = media.Card(nowplaying.Media())
                except Exception:  # the clock carries on; try again later, not twice a second
                    self.retry[name] = time.time() + 30

    def release(self, name):
        part = self.parts.pop(name)
        # the next one registers its own window procedure; keep this one, it may still be running
        user32.UnregisterClassW(part.CLASS, self.instance)
        self.retired.append(part.proc)

    def tick(self):
        self.run_parts()
        if not user32.IsWindow(self.hwnd):  # Explorer restarted and took the face with it
            self.create_face()
            return
        try:
            stamp = os.path.getmtime(render.SETTINGS)
        except OSError:
            stamp = None
        if stamp != self.stamp:  # changed in the customise window
            self.stamp = stamp
            old, self.config = self.config, render.load_settings()
            if old != self.config:
                self.redraw()
                user32.ShowWindow(self.hwnd, 4 if self.config["clock"] else 0)
                if any(old[k] != self.config[k] for k in self.config if k.startswith("glass_")):
                    self.glass.apply(self.config)
                self.glass.config = self.config
                if old["overlay"] != self.config["overlay"]:
                    self.apply_mode()
        if self.shown != self.minute():
            self.redraw()
        elif time.localtime().tm_sec % 5 == 0 and self.update_line():
            self.compose(self.position())

    def toggle(self, key):
        self.config[key] = not self.config[key]
        self.save(key)
        self.redraw()
        self.apply_mode()
        user32.ShowWindow(self.hwnd, 4 if self.config["clock"] else 0)
        self.glass.apply(self.config)

    def customise(self):
        if self.editor and self.editor.poll() is None:
            window = user32.FindWindowW(None, "Desktop Studio")
            if window:
                user32.SetForegroundWindow(window)
            return
        # a separate process, so its memory is given back when it closes
        self.editor = subprocess.Popen([sys.executable, os.path.join(HERE, "customise.pyw")])

    def menu(self):
        config = self.config
        menu = user32.CreatePopupMenu()
        actions = []

        def item(text, action, checked=False, enabled=True):
            actions.append(action)
            user32.AppendMenuW(menu, (0x8 if checked else 0) | (0 if enabled else 0x1), len(actions), text)

        def line():
            user32.AppendMenuW(menu, 0x800, 0, None)

        def reset():
            config["cx"] = config["y"] = None
            self.redraw()

        item("Open Desktop Studio", self.customise)
        line()
        item("Overlay mode (above all windows)", lambda: self.toggle("overlay"), config["overlay"])
        item("Status icons at the top", lambda: self.toggle("topbar"), config["topbar"])
        item("Media popup", lambda: self.toggle("media"), config["media"])
        item("Show clock", lambda: self.toggle("clock"), config["clock"])
        item("Translucent File Explorer", lambda: self.toggle("glass_apps"), config["glass_apps"])
        item("Translucent right-click menus", lambda: self.toggle("glass_popups"), config["glass_popups"])
        item("Wallpaper depth effect", lambda: self.toggle("depth"), config["depth"])
        item("Lock clock position", lambda: self.toggle("locked"), config["locked"])
        item("Fit to wallpaper", reset, enabled=not config["locked"])
        line()
        item("Quit Desktop Studio", lambda: user32.DestroyWindow(self.control))

        point = w.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        user32.SetForegroundWindow(self.control)  # lets the menu close on an outside click
        picked = user32.TrackPopupMenu(menu, 0x100 | 0x2, point.x, point.y, 0, self.control, None)
        user32.DestroyMenu(menu)
        user32.PostMessageW(self.control, 0, 0, 0)
        if picked:
            actions[picked - 1]()

    def handle(self, hwnd, message, wparam, lparam):
        face = hwnd == self.hwnd
        if face and message == 0x46 and not self.config["overlay"]:  # desktop mode never rises
            position = ctypes.cast(lparam, ctypes.POINTER(WINDOWPOS)).contents
            position.after = 1
            position.flags &= ~0x4
        if message == 0x113:
            self.tick()
            return 0
        if message == 0x8002:  # the app was opened again
            self.customise()
            return 0
        if message == 0x8001 and lparam == 0x202:  # tray click
            self.customise()
            return 0
        if message == 0x8001 and lparam == 0x205:
            self.menu()
            return 0
        if message == getattr(self, "taskbar_created", None) and not face:
            self.add_tray()
        if message == 0x2 and hwnd == getattr(self, "control", None):
            user32.KillTimer(self.control, 1)
            self.remove_tray()
            self.glass.restore_all()
            for part in self.parts.values():
                if user32.IsWindow(part.hwnd):
                    user32.DestroyWindow(part.hwnd)  # gives the taskbar its corner back
            if user32.IsWindow(self.hwnd):
                user32.DestroyWindow(self.hwnd)
            user32.PostQuitMessage(0)
            return 0
        if message == 0x10:  # Alt+F4 on the face closes the whole app
            user32.DestroyWindow(self.control)
            return 0
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def run(self):
        message = w.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))


if __name__ == "__main__":
    sys.modules["clock"] = sys.modules[__name__]  # so the parts share this copy
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass
    mutex = kernel32.CreateMutexW(None, False, "StackedClockWidget")
    quiet = "--startup" in sys.argv
    if ctypes.get_last_error() == 183:  # already running: opening the app shows the customise window
        if not quiet:
            user32.AllowSetForegroundWindow(-1)
            user32.PostMessageW(user32.FindWindowW("ClockWidgetControl", None), 0x8002, 0, 0)
        sys.exit()
    if not render.load_settings()["topbar"]:  # in case the app was ever ended with the corner cut off
        user32.SetWindowRgn(user32.FindWindowW("Shell_TrayWnd", None), None, True)
    clock = Clock()
    if not quiet:
        clock.customise()
    clock.run()
