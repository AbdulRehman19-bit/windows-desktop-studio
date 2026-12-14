"""The taskbar's status corner as a macOS-style bar at the top of the screen.

Only that corner is clipped off the Windows taskbar; Start and the apps stay where they are.
It runs inside the clock's process, and closes and puts the corner back when switched off or when Desktop Studio quits."""
import ctypes
import time
from ctypes import wintypes as w

from PIL import Image, ImageDraw, ImageFont, ImageStat

import clock
import render

user32, gdi32, kernel32, shell32 = clock.user32, clock.gdi32, clock.kernel32, clock.shell32
sig = clock.sig
dwm = ctypes.WinDLL("dwmapi")


class APPBAR(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("hwnd", w.HWND), ("message", w.UINT), ("edge", w.UINT), ("rect", w.RECT),
                ("lparam", w.LPARAM)]


class POWER(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("life", w.DWORD), ("full", w.DWORD)]


sig(shell32.SHAppBarMessage, ctypes.c_size_t, w.DWORD, ctypes.POINTER(APPBAR))
sig(user32.FindWindowExW, w.HWND, w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR)
sig(user32.SetWindowRgn, ctypes.c_int, w.HWND, w.HRGN, w.BOOL)
sig(user32.GetForegroundWindow, w.HWND)
sig(user32.GetWindowLongW, w.LONG, w.HWND, ctypes.c_int)
sig(user32.IsIconic, w.BOOL, w.HWND)
sig(user32.IsZoomed, w.BOOL, w.HWND)
sig(dwm.DwmGetWindowAttribute, ctypes.c_long, w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD)
sig(user32.GetClassNameW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
sig(gdi32.CreateRectRgn, w.HRGN, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)


def taskbar():
    return user32.FindWindowW("Shell_TrayWnd", None)


def clip_corner(hide):
    """Cut the status corner off the Windows taskbar, or give it back."""
    bar = taskbar()
    corner = user32.FindWindowExW(bar, None, "TrayNotifyWnd", None)
    if not hide or not corner:
        user32.SetWindowRgn(bar, None, True)
        return
    whole, part = w.RECT(), w.RECT()
    user32.GetWindowRect(bar, ctypes.byref(whole))
    user32.GetWindowRect(corner, ctypes.byref(part))
    # Windows owns the region once it is set
    user32.SetWindowRgn(bar, gdi32.CreateRectRgn(0, 0, part.left - whole.left, whole.bottom - whole.top), True)


def tap(*keys):
    for key in keys:
        user32.keybd_event(key, 0, 0, 0)
    for key in reversed(keys):
        user32.keybd_event(key, 0, 2, 0)


class TopBar:
    CLASS = "DesktopStudioTopBar"

    def __init__(self):
        self.k = ctypes.windll.shcore.GetScaleFactorForDevice(0) / 100
        self.height = int(28 * self.k)
        self.refit = set()  # maximised windows already re-fitted once
        self.hits, self.shown, self.wallpaper, self.ink = [], None, None, (255, 255, 255)
        instance = kernel32.GetModuleHandleW(None)
        self.proc = clock.WNDPROC(self.handle)
        user32.RegisterClassW(ctypes.byref(clock.WNDCLASS(0, self.proc, 0, 0, instance, None,
                                                          user32.LoadCursorW(None, 32512), None, None,
                                                          "DesktopStudioTopBar")))
        self.hwnd = user32.CreateWindowExW(0x80000 | 0x80 | 0x8 | 0x08000000, "DesktopStudioTopBar", "Top bar",
                                           0x80000000, 0, 0, 1, 1, None, None, instance, None)
        # reserve the strip, so maximised windows start below it
        rect = w.RECT(0, 0, render.screen_size()[0], self.height)
        for action in (0, 2, 3):
            data = APPBAR(ctypes.sizeof(APPBAR), self.hwnd, 0x8010, 1, rect)
            shell32.SHAppBarMessage(action, ctypes.byref(data))
        self.tick()
        user32.SetTimer(self.hwnd, 1, 500, None)

    def text_colour(self):
        """Dark on a light wallpaper, white on a dark one."""
        image = render.wallpaper_image()
        if image is None:
            return 255, 255, 255
        corner = image.crop((image.width - int(360 * self.k), 0, image.width, self.height)).convert("L")
        return (20, 20, 22) if ImageStat.Stat(corner).mean[0] > 140 else (255, 255, 255)

    def hidden_icons(self):
        """Open Windows' own hidden-icons list and bring it up under the arrow."""
        flyout = user32.FindWindowW("TopLevelWindowForOverflowXamlIsland", None)
        if flyout and user32.IsWindowVisible(flyout):
            tap(0x1B)
            return
        # Windows slides the list up from the taskbar: keep it unseen until that is over,
        # move it, then reveal it from the top down
        if flyout:
            user32.SetWindowRgn(flyout, gdi32.CreateRectRgn(0, 0, 0, 0), True)
        try:
            tap(0x5B, ord("B"))  # focuses the taskbar's own arrow
            time.sleep(0.1)
            tap(0x0D)
            for _ in range(30):
                time.sleep(0.03)
                flyout = user32.FindWindowW("TopLevelWindowForOverflowXamlIsland", None)
                if flyout and user32.IsWindowVisible(flyout):
                    break
            else:
                return
            user32.SetWindowRgn(flyout, gdi32.CreateRectRgn(0, 0, 0, 0), True)
            time.sleep(0.3)
            rect = w.RECT()
            user32.GetWindowRect(flyout, ctypes.byref(rect))
            width, height = rect.right - rect.left, rect.bottom - rect.top
            arrow = next(a for a, _, name in self.hits if name == "more")
            left = min(arrow, render.screen_size()[0] - width - 8)
            user32.SetWindowPos(flyout, None, left, self.height + 4, 0, 0, 0x1 | 0x4 | 0x10)
            start = time.perf_counter()
            while (progress := (time.perf_counter() - start) / 0.16) < 1:
                shown = int(height * (1 - (1 - progress) ** 3))  # fast, then easing out
                user32.SetWindowRgn(flyout, gdi32.CreateRectRgn(0, 0, width, shown), True)
                dwm.DwmFlush()  # one step per screen refresh
        finally:
            if flyout:
                user32.SetWindowRgn(flyout, None, True)  # whole again, rounded corners included

    def draw(self, time_text, power):
        k, h = self.k, self.height
        width = render.screen_size()[0]
        image = Image.new("RGBA", (width, h), (0, 0, 0, 1))
        ink = self.ink + (255,)
        pen = ImageDraw.Draw(image)
        icons = ImageFont.truetype("SegoeIcons.ttf", int(15 * k))
        text = ImageFont.truetype("segoeui.ttf", int(13 * k))
        level = min(10, round(power.percent / 10)) if power.percent <= 100 else 10
        # battery glyphs run from empty to full, with a second set while plugged in
        if power.ac == 1:
            battery = "" if level == 10 else chr(0xE85A + level)
        else:
            battery = "" if level == 10 else chr(0xE850 + level)
        self.hits = []
        x = width - int(8 * k)
        # right to left: bell, date and time, battery, volume, Wi-Fi, hidden icons
        for name, glyph, font in (("notes", "", icons), ("notes", time_text, text), ("quick", battery, icons),
                                  ("quick", "", icons), ("quick", "", icons), ("more", "", icons)):
            span = int(font.getlength(glyph)) + int(18 * k)
            x -= span
            pen.text((x + span // 2, h // 2), glyph, font=font, fill=ink, anchor="mm")
            self.hits.append((x, x + span, name))
        clock.paint(self.hwnd, image, (0, 0))

    def full_screen(self):
        front = user32.GetForegroundWindow()
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(front, name, 64)
        if not front or name.value in ("Progman", "WorkerW", "Windows.UI.Core.CoreWindow"):
            return False
        rect = w.RECT()
        user32.GetWindowRect(front, ctypes.byref(rect))
        width, height = render.screen_size()
        return rect.left <= 0 and rect.top <= 0 and rect.right >= width and rect.bottom >= height

    def push_down(self, front=None):
        """Move the window in front out from under the bar, once the mouse has let go of it."""
        front = front or user32.GetForegroundWindow()
        if not front or user32.GetAsyncKeyState(1) & 0x8000 or user32.GetAsyncKeyState(2) & 0x8000:
            return
        if not user32.IsWindowVisible(front) or user32.IsIconic(front):
            return
        # ordinary application windows only: not menus, flyouts or the desktop
        if not user32.GetWindowLongW(front, -16) & (0xC00000 | 0x40000 | 0x20000):
            return
        if user32.GetWindowLongW(front, -20) & 0x80:
            return
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(front, name, 64)
        if name.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"):
            return
        outer, seen = w.RECT(), w.RECT()
        user32.GetWindowRect(front, ctypes.byref(outer))
        if dwm.DwmGetWindowAttribute(front, 9, ctypes.byref(seen), ctypes.sizeof(seen)):  # without the shadow
            seen = outer
        screen_width = render.screen_size()[0]
        if seen.top >= self.height or seen.bottom <= 0 or seen.right <= 0 or seen.left >= screen_width:
            return  # clear of the bar, or on another screen
        work = w.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(work), 0)
        if user32.IsZoomed(front):
            # some apps (Chrome, Electron) maximise over the strip: maximise again, now the strip is known
            if front not in self.refit:
                self.refit.add(front)
                user32.ShowWindow(front, 9)
                user32.ShowWindow(front, 3)
            return
        down = self.height - seen.top
        width, height = outer.right - outer.left, outer.bottom - outer.top
        too_tall = max(0, seen.bottom + down - work.bottom)  # keep the bottom above the taskbar
        user32.SetWindowPos(front, None, outer.left, outer.top + down, width, height - too_tall, 0x4 | 0x10)

    def tick(self):
        config = render.load_settings()
        if not config["topbar"] or not user32.FindWindowW("ClockWidgetControl", None):
            user32.DestroyWindow(self.hwnd)
            return
        clip_corner(True)  # repeated, because Explorer can reset it
        full = self.full_screen()
        user32.ShowWindow(self.hwnd, 0 if full else 4)
        if not full:
            self.push_down()
        now = time.localtime()
        stamp = time.strftime("%a %d %b   " + ("%H:%M" if config["hours24"] else "%I:%M %p"), now)
        power = POWER()
        kernel32.GetSystemPowerStatus(ctypes.byref(power))
        wallpaper = render.wallpaper_key()
        if wallpaper != self.wallpaper:
            self.wallpaper, self.ink = wallpaper, self.text_colour()
        if self.shown != (stamp, power.percent, power.ac, wallpaper):
            self.shown = (stamp, power.percent, power.ac, wallpaper)
            self.draw(stamp, power)

    def handle(self, hwnd, message, wparam, lparam):
        if message == 0x113:
            self.tick()
        elif message == 0x202:
            x = ctypes.c_short(lparam & 0xFFFF).value
            name = next((n for a, b, n in self.hits if a <= x < b), None)
            if name == "quick":
                tap(0x5B, ord("A"))
            elif name == "notes":
                tap(0x5B, ord("N"))
            elif name == "more":
                self.hidden_icons()
        elif message == 0x205:
            menu = user32.CreatePopupMenu()
            user32.AppendMenuW(menu, 0, 1, "Put these back on the taskbar")
            point = w.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            user32.SetForegroundWindow(hwnd)
            picked = user32.TrackPopupMenu(menu, 0x100, point.x, point.y, 0, hwnd, None)
            user32.DestroyMenu(menu)
            if picked:
                render.save_settings({"topbar": False})
                user32.DestroyWindow(hwnd)
        elif message == 0x2:
            shell32.SHAppBarMessage(1, ctypes.byref(APPBAR(ctypes.sizeof(APPBAR), hwnd)))
            clip_corner(False)
        else:
            return user32.DefWindowProcW(hwnd, message, wparam, lparam)
        return 0
