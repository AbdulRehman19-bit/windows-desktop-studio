"""A small now-playing card that appears when browser media is playing and you switch away from the browser.

Drag it to move it, drag a border to resize it. The cross hides it until you next leave the browser again."""
import ctypes
import functools
import io
import os
import time
from ctypes import wintypes as w

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

import clock
import render

user32, kernel32 = clock.user32, clock.kernel32
clock.sig(user32.GetForegroundWindow, w.HWND)
clock.sig(user32.IsIconic, w.BOOL, w.HWND)
clock.sig(user32.SwitchToThisWindow, None, w.HWND, w.BOOL)
clock.sig(user32.SetCursor, w.HANDLE, w.HANDLE)
clock.sig(user32.SetCapture, w.HWND, w.HWND)
clock.sig(user32.GetCursorPos, w.BOOL, ctypes.POINTER(w.POINT))
clock.sig(user32.ScreenToClient, w.BOOL, w.HWND, ctypes.POINTER(w.POINT))

BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
# all at 100% scaling
DEFAULT, SMALLEST, LARGEST = (300, 124), (220, 112), (640, 400)
FULL = (260, 120)  # from this size the thumbnail fills the card; below it sits at the side
CURSORS = {"": 32512, "l": 32644, "r": 32644, "t": 32645, "b": 32645, "tl": 32642, "br": 32642,
           "tr": 32643, "bl": 32643}


def is_browser_media(app):
    app = app.lower()
    return any(name in app for name in ("chrome", "msedge", "firefox", "brave", "opera", "vivaldi",
                                        "308046b0af4a39cb"))  # the last is Firefox's id


def front_program():
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return ""
    path, length = ctypes.create_unicode_buffer(520), w.DWORD(520)
    kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(length))
    kernel32.CloseHandle(process)
    return os.path.basename(path.value).lower()


@functools.lru_cache(maxsize=None)
def font(name, size):
    return ImageFont.truetype(name, size)


def youtube_window(title):
    """The browser window whose front tab is this YouTube video, or None."""
    found = []

    def visit(hwnd, _):
        text = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, text, 512)
        if title in text.value and "- YouTube" in text.value and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return not found

    user32.EnumWindows(ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)(visit), 0)
    return found[0] if found and title else None


def youtube_next(window):
    """Chrome offers Windows no "next" for a single video, so press YouTube's own Shift+N:
    bring the browser forward for a moment, press it, and put everything back."""
    before, minimised = user32.GetForegroundWindow(), user32.IsIconic(window)
    if minimised:
        user32.ShowWindow(window, 9)
    user32.SetForegroundWindow(window)
    if user32.GetForegroundWindow() != window:
        # Windows only lets a program move the focus while it counts as the one receiving keys.
        # Only when needed: an Alt that reaches the browser would move its focus to the toolbar.
        user32.keybd_event(0x12, 0, 0, 0)
        user32.SetForegroundWindow(window)
        user32.keybd_event(0x12, 0, 2, 0)
    if user32.GetForegroundWindow() != window:
        user32.SwitchToThisWindow(window, True)
    for _ in range(20):
        time.sleep(0.03)
        if user32.GetForegroundWindow() == window:
            time.sleep(0.6 if minimised else 0.15)  # a restored page takes a moment to listen
            # check again right before typing: the keys must never land in another program, or another tab
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(window, title, 512)
            if user32.GetForegroundWindow() != window or "- YouTube" not in title.value:
                break
            for key, flags in ((0x10, 0), (0x4E, 0), (0x4E, 2), (0x10, 2)):
                user32.keybd_event(key, user32.MapVirtualKeyW(key, 0), flags, 0)
            time.sleep(0.15)
            break
    if minimised:
        user32.ShowWindow(window, 6)
    if before:
        user32.SetForegroundWindow(before)


def stamp(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"


class Card:
    CLASS = "DesktopStudioMedia"

    def __init__(self, media):
        self.media = media
        self.k = ctypes.windll.shcore.GetScaleFactorForDevice(0) / 100
        config = render.load_settings()
        self.size = self.limit(config["media_w"] or DEFAULT[0] * self.k, config["media_h"] or DEFAULT[1] * self.k)
        self.resizing = None
        self.visible = self.dismissed = False
        self.data, self.next_look = None, 0
        self.drawn = None
        self.youtube = None
        self.state, self.track, self.art, self.background = None, None, None, None
        instance = kernel32.GetModuleHandleW(None)
        self.proc = clock.WNDPROC(self.handle)
        user32.RegisterClassW(ctypes.byref(clock.WNDCLASS(0, self.proc, 0, 0, instance, None,
                                                          user32.LoadCursorW(None, 32512), None, None,
                                                          "DesktopStudioMedia")))
        self.hwnd = user32.CreateWindowExW(0x80000 | 0x80 | 0x8 | 0x08000000, "DesktopStudioMedia", "Now playing",
                                           0x80000000, 0, 0, 1, 1, None, None, instance, None)
        user32.SetTimer(self.hwnd, 1, 600, None)

    def limit(self, width, height):
        return tuple(int(min(max(value, low * self.k), high * self.k))
                     for value, low, high in zip((width, height), SMALLEST, LARGEST))

    def full(self):
        return self.size[0] >= FULL[0] * self.k and self.size[1] >= FULL[1] * self.k

    def place(self):
        config = render.load_settings()
        width, height = render.screen_size()
        x, y = config["media_x"], config["media_y"]
        if x is None or not (-self.size[0] // 2 < x < width - 40 and 0 <= y < height - 40):
            x, y = int(14 * self.k), height - self.size[1] - int(64 * self.k)
        # a saved spot from a smaller card must not push this one off the bottom
        y = min(y, height - self.size[1])
        user32.SetWindowPos(self.hwnd, -1, x, y, 0, 0, 0x1 | 0x10)

    # what to show
    def load_track(self):
        """Chrome often hands over its own logo first and the real thumbnail a moment later,
        so the picture is looked at again every couple of seconds, not just when the song changes."""
        try:
            track = self.media.track()
        except OSError:
            return
        if track == self.track and time.monotonic() < self.next_look:
            return
        self.next_look = time.monotonic() + 2
        data = self.media.picture()
        if track == self.track and (data == self.data or data is None):
            return
        self.track, self.data, self.art = track, data, None
        try:
            self.art = Image.open(io.BytesIO(data)).convert("RGB") if data else None
        except OSError:
            pass
        self.background = self.make_background()

    def make_background(self):
        """The thumbnail across the whole card, shaded where the text and buttons go.
        A small card uses a dim blur of it instead, with the picture at the side."""
        width, height = self.size
        base = Image.new("RGB", self.size, (30, 30, 34))
        if self.art:
            ratio = max(width / self.art.width, height / self.art.height)
            cover = self.art.resize((max(width, round(self.art.width * ratio)),
                                     max(height, round(self.art.height * ratio))), Image.LANCZOS)
            x, y = (cover.width - width) // 2, (cover.height - height) // 2
            cover = cover.crop((x, y, x + width, y + height))
            if ratio > 1:  # the browser's picture is tiny: bring back some edge after enlarging it
                cover = cover.filter(ImageFilter.UnsharpMask(radius=1.6, percent=90, threshold=2))
            if self.full():
                # darkness by height: strong at the top and bottom, light across the middle
                stops = [(0, 190), (0.38, 40), (0.52, 60), (0.75, 190), (1, 220)]
                column = []
                for row in range(height):
                    at = row / max(1, height - 1)
                    (a, low), (b, high) = next((p, q) for p, q in zip(stops, stops[1:]) if at <= q[0])
                    column.append(int(low + (high - low) * (at - a) / (b - a)))
                shade = Image.new("L", (1, height))
                shade.putdata(column)
                base = Image.composite(Image.new("RGB", self.size), cover, shade.resize(self.size))
            else:
                cover = ImageEnhance.Brightness(cover.filter(ImageFilter.GaussianBlur(10 * self.k))).enhance(0.45)
                base = Image.blend(base, cover, 0.75)
        shape = Image.new("L", (width * 3, height * 3))
        ImageDraw.Draw(shape).rounded_rectangle([0, 0, width * 3 - 1, height * 3 - 1], int(14 * self.k) * 3, fill=255)
        base = base.convert("RGBA")
        base.putalpha(shape.resize(self.size, Image.LANCZOS))
        return base

    def draw(self, position=None):
        k, state = self.k, self.state
        height = self.size[1]
        image = (self.background or self.make_background()).copy()
        pen = ImageDraw.Draw(image)
        white, grey = (255, 255, 255, 255), (190, 190, 196, 255)
        title, artist = self.track or ("Playing", "")
        bold = font("segoeuib.ttf", int(13 * k))
        small = font("segoeui.ttf", int(11 * k))
        tiny = font("segoeui.ttf", int(9 * k))
        icons = font("SegoeIcons.ttf", int(16 * k))

        def fit(value, font, room):
            if font.getlength(value) <= room:
                return value
            while value and font.getlength(value + "...") > room:
                value = value[:-1]
            return value + "..."

        left, art_side = int(14 * k), int(46 * k)
        art_side = int(36 * k)
        art_x = self.size[0] - left - art_side
        side_art = self.art and not self.full()
        room = (art_x - int(10 * k) if side_art else self.size[0] - int(34 * k)) - left
        pen.text((left, int(20 * k)), fit(title, bold, room), font=bold, fill=white, anchor="ls")
        pen.text((left, int(39 * k)), fit(artist, small, room), font=small, fill=grey, anchor="ls")
        if side_art:
            side = min(self.art.size)
            box = ((self.art.width - side) // 2, (self.art.height - side) // 2)
            picture = self.art.crop((*box, box[0] + side, box[1] + side)).resize((art_side, art_side), Image.LANCZOS)
            image.paste(picture, (art_x, int(28 * k)))
        pen.text((self.size[0] - int(19 * k), int(17 * k)), chr(0xE8BB),
                 font=font("SegoeIcons.ttf", int(9 * k)), fill=white, anchor="mm")

        # progress
        y, right = height - int(52 * k), self.size[0] - left
        share = state["position"] / state["length"] if state["length"] else 0
        pen.line([left, y, right, y], fill=(150, 150, 156, 255), width=max(2, int(2 * k)))
        pen.line([left, y, left + (right - left) * share, y], fill=(40, 140, 255, 255), width=max(2, int(2 * k)))
        dot, x = int(4 * k), left + (right - left) * share
        pen.ellipse([x - dot, y - dot, x + dot, y + dot], fill=(40, 140, 255, 255))
        pen.text((left, y + int(12 * k)), stamp(state["position"]), font=tiny, fill=grey, anchor="lm")
        pen.text((right, y + int(12 * k)), stamp(state["length"]), font=tiny, fill=grey, anchor="rm")

        middle, y = self.size[0] // 2, height - int(20 * k)
        for offset, name, glyph in ((-52, "previous", ""), (0, "toggle", "" if state["playing"] else ""), (52, "next", "")):
            if state.get(name, True):
                pen.text((middle + int(offset * k), y), glyph, font=icons, fill=white, anchor="mm")
            else:  # nothing to jump to: these skip within the video instead
                pen.text((middle + int(offset * k), y), "-10s" if offset < 0 else "+10s", font=bold, fill=white,
                         anchor="mm")
        clock.paint(self.hwnd, image, position)

    def edge_at(self, x, y):
        """Which border the point is on: "", "l", "tr" and so on."""
        margin = 8 * self.k
        vertical = "t" if y < margin else "b" if y > self.size[1] - margin else ""
        return vertical + ("l" if x < margin else "r" if x > self.size[0] - margin else "")

    def part_at(self, x, y):
        k, (width, height) = self.k, self.size
        if self.edge_at(x, y):
            return None
        if x > width - 31 * k and y < 29 * k:
            return "close"
        if abs(y - (height - 52 * k)) < 10 * k:
            return "seek"
        if y > height - 36 * k:
            for offset, name in ((-52, "previous"), (0, "toggle"), (52, "next")):
                if abs(x - width / 2 - offset * k) < 22 * k:
                    return name
        return None

    def window_rect(self):
        rect = w.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
        return rect.left, rect.top, rect.right, rect.bottom

    def cursor_position(self):
        point = w.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def resize_to(self, cursor):
        """Follow the mouse; the borders not being dragged stay where they are."""
        edge, start, (left, top, right, bottom) = self.resizing
        dx, dy = cursor[0] - start[0], cursor[1] - start[1]
        width, height = right - left, bottom - top
        width += dx if "r" in edge else -dx if "l" in edge else 0
        height += dy if "b" in edge else -dy if "t" in edge else 0
        size = self.limit(width, height)
        if size == self.size:
            return
        self.size = size
        self.background = self.make_background()
        self.draw((right - size[0] if "l" in edge else left, bottom - size[1] if "t" in edge else top))

    def finish_resize(self):
        if not self.resizing:
            return
        self.resizing = None
        user32.ReleaseCapture()
        left, top, _, _ = self.window_rect()
        render.save_settings({"media_x": left, "media_y": top, "media_w": self.size[0], "media_h": self.size[1]})

    # behaviour
    def show(self, visible):
        if visible and not self.visible:
            self.place()
        self.visible = visible
        user32.ShowWindow(self.hwnd, 4 if visible else 0)

    def tick(self):
        if not render.load_settings()["media"] or not user32.FindWindowW("ClockWidgetControl", None):
            user32.DestroyWindow(self.hwnd)
            return
        if self.resizing:
            return
        in_browser = front_program() in BROWSERS
        if in_browser:
            self.dismissed = False
        state = None if in_browser or self.dismissed else self.media.status()
        # appears for something playing; once up, it stays while paused so it can be resumed
        if not state or not is_browser_media(state["app"]) or not (state["playing"] or self.visible and state["paused"]):
            self.show(False)
            return
        self.state = state
        self.load_track()
        self.youtube = None
        if not state.get("next", True) and self.track:
            self.youtube = youtube_window(self.track[0])
            state["next"] = bool(self.youtube)
        # only paint when something on the card has changed: nothing does while paused
        look = (self.track, id(self.background), self.size, int(state["position"]), int(state["length"]), state["playing"],
                state.get("next"), state.get("previous"))
        if look != self.drawn or not self.visible:
            self.drawn = look
            self.draw()
        self.show(True)

    def click(self, x, y):
        part = self.part_at(x, y)
        if part == "close":
            self.dismissed = True
            self.show(False)
            return
        if part == "seek":
            share = min(1, max(0, (x - 14 * self.k) / (self.size[0] - 28 * self.k)))
            self.media.command("seek", share * self.state["length"])
        elif part == "next" and self.youtube:
            youtube_next(self.youtube)
        elif part and not self.state.get(part, True):
            jump = 10 if part == "next" else -10
            self.media.command("seek", min(self.state["length"], max(0, self.state["position"] + jump)))
        elif part:
            self.media.command(part)
        self.tick()

    def handle(self, hwnd, message, wparam, lparam):
        x, y = ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short(lparam >> 16 & 0xFFFF).value
        if message == 0x84:  # anywhere that is not a control drags the card
            point = w.POINT(x, y)
            user32.ScreenToClient(hwnd, ctypes.byref(point))
            return 1 if self.part_at(point.x, point.y) or self.edge_at(point.x, point.y) else 2
        if message == 0x20 and lparam & 0xFFFF == 1:  # resize arrows over the borders
            point = w.POINT(*self.cursor_position())
            user32.ScreenToClient(hwnd, ctypes.byref(point))
            user32.SetCursor(user32.LoadCursorW(None, CURSORS[self.edge_at(point.x, point.y)]))
            return 1
        if message == 0x113:
            self.tick()
        elif message == 0x201 and self.edge_at(x, y):
            self.resizing = self.edge_at(x, y), self.cursor_position(), self.window_rect()
            user32.SetCapture(hwnd)
        elif message == 0x200 and self.resizing:
            self.resize_to(self.cursor_position())
        elif message == 0x215:  # lost the mouse
            self.finish_resize()
        elif message == 0x202:
            if self.resizing:
                self.finish_resize()
            else:
                self.click(x, y)
        elif message == 0x232:  # finished moving
            rect = w.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            render.save_settings({"media_x": rect.left, "media_y": rect.top})
        elif message == 0xA3:  # no maximising on double click
            pass
        elif message == 0x2:
            pass
        else:
            return user32.DefWindowProcW(hwnd, message, wparam, lparam)
        return 0
