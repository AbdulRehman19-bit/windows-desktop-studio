"""Desktop Studio: one window for every feature. Changes take effect as you make them."""
import ctypes
import os
import subprocess
import sys
import tkinter as tk
from tkinter import colorchooser

from PIL import Image, ImageDraw, ImageFont, ImageTk

import render
import theme

BG, SIDE, CARD, FIELD, HOVER = "#111114", "#18181c", "#1e1e23", "#2b2b32", "#383841"
INK, DIM, ACCENT, ACCENT_HOVER = "#f5f5f7", "#9a9aa5", "#4f8cff", "#6b9fff"
SWATCHES = ["#161618", "#ffffff", "#8e8e93", "#ff453a", "#ff9f0a", "#ffd60a", "#30d158", "#64d2ff",
            "#0a84ff", "#bf5af2", "#ff375f", "#ac8e68"]
# name, icon, heading, what the page is for
SECTIONS = [("Clock", 0xE823, "Clock", "Style the clock on your wallpaper"),
            ("Top bar", 0xE90E, "Top bar", "Status icons and time at the top of the screen"),
            ("Glass", 0xE727, "Glass", "See-through File Explorer and menus"),
            ("Converter", 0xE8AB, "Converter", "Change file formats from Explorer"),
            ("General", 0xE713, "General", "Everything else")]
WIDTH, HEIGHT, SIDEBAR, CONTENT = 880, 600, 190, 642  # at 100% scaling


CONVERTER = os.path.join(render.HERE, "converter", "dial.pyw")
MENU = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs")
STARTUP = os.path.join(MENU, "Startup")


def converter_running():
    handle = ctypes.windll.kernel32.OpenMutexW(0x100000, False, "CircleConverterDial")
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
    return bool(handle)


def rgb(code):
    return [int(code[i:i + 2], 16) for i in (1, 3, 5)]


class Editor:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Desktop Studio")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        try:
            self.root.iconbitmap(os.path.join(render.HERE, "icon.ico"))
        except tk.TclError:
            pass
        self.screen = render.screen_size()
        area = (ctypes.c_long * 4)()  # the space left by the taskbar and the top bar
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, area, 0)
        # follow the display scaling, but never grow past the screen
        self.k = min(self.root.winfo_fpixels("1i") / 96, (area[3] - area[1] - 50) / HEIGHT,
                     (area[2] - area[0] - 20) / WIDTH)
        self.config = render.load_settings()
        self.original = dict(self.config)
        self.wallpaper = render.wallpaper_image()
        self.ratio = min(self.px(CONTENT) / self.screen[0], self.px(262) / self.screen[1])
        self.preview_size = (int(self.screen[0] * self.ratio), int(self.screen[1] * self.ratio))
        self.small = (self.wallpaper or Image.new("RGB", self.screen, (60, 60, 66))).resize(self.preview_size)
        self.tracing = False
        self.drag = None
        self.pending = None
        self.line_key = self.line = None
        self.images, self.choices, self.switches, self.tiles, self.swatches = {}, {}, [], {}, {}

        self.root.geometry(f"{self.px(WIDTH)}x{self.px(HEIGHT)}+"
                           f"{max(0, (self.screen[0] - self.px(WIDTH)) // 2)}+{area[1]}")
        side = tk.Frame(self.root, bg=SIDE, width=self.px(SIDEBAR))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        main = tk.Frame(self.root, bg=BG)
        main.pack(side="left", fill="both", expand=True)

        tk.Label(side, text="Desktop Studio", bg=SIDE, fg=INK, font=self.font(17, True)).pack(
            anchor="w", padx=self.px(18), pady=(self.px(20), self.px(18)))
        self.nav = {}
        for name, icon, _, _ in SECTIONS:
            item = tk.Label(side, bg=SIDE, bd=0, cursor="hand2")
            item.pack(pady=self.px(2))
            item.bind("<Button-1>", lambda e, n=name: self.section(n))
            self.nav[name] = item, icon
        tk.Label(side, text="Changes apply instantly", bg=SIDE, fg=DIM, font=self.font(11)).pack(
            side="bottom", pady=(0, self.px(14)))
        self.button(side, "Undo changes", self.cancel, 154).pack(side="bottom", pady=self.px(4))
        self.button(side, "Done", self.done, 154, accent=True).pack(side="bottom", pady=self.px(4))

        stack = tk.Frame(main, bg=BG)
        stack.pack(fill="both", expand=True, padx=self.px(24), pady=self.px(14))
        self.sections = {}
        for name, _, heading, about in SECTIONS:
            page = tk.Frame(stack, bg=BG)
            page.place(x=0, y=0, relwidth=1, relheight=1)
            self.sections[name] = page
            tk.Label(page, text=heading, bg=BG, fg=INK, font=self.font(22, True)).pack(anchor="w")
            tk.Label(page, text=about, bg=BG, fg=DIM, font=self.font(12)).pack(anchor="w", pady=(0, self.px(10)))

        self.clock_page(self.sections["Clock"])
        self.topbar_page(self.sections["Top bar"])
        self.glass_page(self.sections["Glass"])
        self.converter_page(self.sections["Converter"])
        self.general_page(self.sections["General"])
        self.root.protocol("WM_DELETE_WINDOW", self.done)
        self.show("Style")
        self.section("Clock")
        self.refresh()
        self.dark_title_bar()

    def dark_title_bar(self):
        self.root.update_idletasks()
        window = ctypes.windll.user32.GetParent(self.root.winfo_id())
        on = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(window), 20, ctypes.byref(on), 4)

    # drawing helpers
    def px(self, value):
        return int(round(value * self.k))

    def font(self, size, bold=False):
        return ("Segoe UI Semibold" if bold else "Segoe UI", -self.px(size))

    def picture(self, key, size, draw):
        """A smooth image drawn by Pillow at 3x, kept for reuse. size is in real pixels."""
        if key not in self.images:
            width, height = size
            image = Image.new("RGB", (width * 3, height * 3), key[0])
            draw(ImageDraw.Draw(image), width * 3, height * 3, self.k * 3)
            self.images[key] = ImageTk.PhotoImage(image.resize(size, Image.LANCZOS))
        return self.images[key]

    def pill(self, parent_bg, width, height, fill, radius=9):
        return self.picture((parent_bg, "pill", width, height, fill, radius), (width, height),
                            lambda d, w, h, k: d.rounded_rectangle([0, 0, w - 1, h - 1], radius * k, fill=fill))

    def button(self, parent, text, command, width, accent=False, height=32):
        back = parent["bg"]
        label = tk.Label(parent, text=text, bg=back, fg=INK, font=self.font(12, True), compound="center",
                         bd=0, cursor="hand2", padx=0, pady=0)
        size = self.px(width), self.px(height)

        def paint(hover=False, active=accent):
            fill = (ACCENT_HOVER if hover else ACCENT) if active else (HOVER if hover else FIELD)
            label.config(image=self.pill(back, *size, fill), fg="#ffffff" if active else INK)
            label.active = active

        label.paint = paint
        label.bind("<Enter>", lambda e: paint(True, label.active))
        label.bind("<Leave>", lambda e: paint(False, label.active))
        label.bind("<Button-1>", lambda e: command())
        paint()
        return label

    def card(self, parent, height, width=CONTENT):
        """A rounded panel; returns the frame to fill."""
        canvas = tk.Canvas(parent, width=self.px(width), height=self.px(height), bg=BG, highlightthickness=0)
        canvas.pack(anchor="w", pady=(0, self.px(10)))
        canvas.create_image(0, 0, anchor="nw", image=self.pill(BG, self.px(width), self.px(height), CARD, 14))
        inner = tk.Frame(canvas, bg=CARD)
        canvas.create_window(self.px(16), self.px(10), anchor="nw", window=inner,
                             width=self.px(width - 32), height=self.px(height - 20))
        return inner

    def switch_image(self, back, on):
        def draw(d, w, h, k):
            d.rounded_rectangle([0, 0, w - 1, h - 1], h / 2, fill=ACCENT if on else "#4a4a54")
            gap = 2 * k
            left = w - h + gap if on else gap
            d.ellipse([left, gap, left + h - 2 * gap, h - gap], fill="#ffffff")

        return self.picture((back, "switch", on), (self.px(40), self.px(22)), draw)

    def row(self, parent, text, about=""):
        """A line with its explanation on the left; returns the row for a control on the right."""
        row = tk.Frame(parent, bg=parent["bg"])
        row.pack(fill="x", pady=self.px(3))
        words = tk.Frame(row, bg=parent["bg"])
        words.pack(side="left")
        tk.Label(words, text=text, bg=parent["bg"], fg=INK, font=self.font(13)).pack(anchor="w")
        if about:
            tk.Label(words, text=about, bg=parent["bg"], fg=DIM, font=self.font(11), justify="left").pack(anchor="w")
        return row

    def switch(self, parent, text, value, change, about=""):
        """value() reads the state, change(bool) sets it."""
        row = self.row(parent, text, about)
        toggle = tk.Label(row, bg=parent["bg"], bd=0, cursor="hand2")
        toggle.pack(side="right")

        def paint():
            toggle.config(image=self.switch_image(parent["bg"], bool(value())))

        def flip(_):
            change(not value())
            paint()

        toggle.bind("<Button-1>", flip)
        paint()
        self.switches.append(paint)

    def check(self, parent, text, key, about=""):
        self.switch(parent, text, lambda: self.config[key], lambda on: self.set(key, on), about)

    def choice(self, parent, key, values, width=78):
        row = tk.Frame(parent, bg=parent["bg"])
        for value in values:
            button = self.button(row, value, lambda v=value: self.set(key, v), width, height=28)
            button.pack(side="left", padx=(0, self.px(4)))
            self.choices[key, value] = button
        return row

    def slider(self, parent, text, key, low, high, factor, width=210):
        back = parent["bg"]
        row = tk.Frame(parent, bg=back)
        row.pack(anchor="w", pady=self.px(2))
        tk.Label(row, text=text, width=9, anchor="w", bg=back, fg=INK, font=self.font(13)).pack(side="left")
        length, tall, radius = self.px(width), self.px(22), self.px(8)
        canvas = tk.Canvas(row, width=length, height=tall, bg=back, highlightthickness=0, cursor="hand2")
        canvas.pack(side="left")
        number = tk.Label(row, width=4, anchor="e", bg=back, fg=DIM, font=self.font(11))
        number.pack(side="left")
        knob = self.picture((back, "knob"), (radius * 2, radius * 2),
                            lambda d, w, h, k: d.ellipse([0, 0, w - 1, h - 1], fill="#ffffff"))

        def paint(value):
            x = radius + (length - 2 * radius) * (value - low) / (high - low)
            x = min(max(x, radius), length - radius)
            canvas.delete("all")
            for end, colour in ((length - radius, FIELD), (x, ACCENT)):
                canvas.create_line(radius, tall / 2, end, tall / 2, fill=colour, width=self.px(4), capstyle="round")
            canvas.create_image(x, tall / 2, image=knob)
            number.config(text=str(value))

        def drag(event):
            share = min(1, max(0, (event.x - radius) / (length - 2 * radius)))
            value = round(low + share * (high - low))
            paint(value)
            self.set(key, value / factor if factor != 1 else value)

        canvas.bind("<Button-1>", drag)
        canvas.bind("<B1-Motion>", drag)
        paint(round(self.config[key] * factor))

    # pages
    def clock_page(self, page):
        holder = tk.Frame(page, bg=BG, width=self.px(CONTENT), height=self.preview_size[1])
        holder.pack(anchor="w")
        holder.pack_propagate(False)
        self.canvas = tk.Canvas(holder, width=self.preview_size[0], height=self.preview_size[1], bg=BG,
                                highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<Button-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.move)

        tools = tk.Frame(page, bg=BG, width=self.px(CONTENT), height=self.px(34))
        tools.pack(anchor="w", pady=self.px(6))
        tools.pack_propagate(False)
        self.hint = tk.Label(tools, bg=BG, fg=DIM, font=self.font(12))
        self.hint.pack(side="left")
        self.lock_button = self.button(tools, "Lock position", lambda: self.set("locked", not self.config["locked"]),
                                       112, height=28)
        self.lock_button.pack(side="right")
        self.button(tools, "Fit to wallpaper", self.fit, 112, height=28).pack(side="right", padx=self.px(6))
        self.button(tools, "Centre", self.centre, 70, height=28).pack(side="right")

        bar = tk.Frame(page, bg=BG)
        bar.pack(anchor="w", pady=(0, self.px(6)))
        self.tabs = {}
        for name in ("Style", "Colour", "Layout", "Depth"):
            self.tabs[name] = self.button(bar, name, lambda n=name: self.show(n), 92, height=30)
            self.tabs[name].pack(side="left", padx=(0, self.px(4)))
        inner = self.card(page, 142)
        self.pages = {}
        for name in self.tabs:
            self.pages[name] = tk.Frame(inner, bg=CARD)
            self.pages[name].place(x=0, y=0, relwidth=1, relheight=1)

        self.font_row(self.pages["Style"])
        self.choice(self.pages["Style"], "fill", ["Solid", "Gradient", "Glass", "Outline"], 92).pack(
            anchor="w", pady=(self.px(8), 0))
        self.colour_tab(self.pages["Colour"])
        self.layout_tab(self.pages["Layout"])
        self.depth_tab(self.pages["Depth"])

    def font_row(self, parent):
        grid = tk.Frame(parent, bg=CARD)
        grid.pack(anchor="w")
        side = self.px(56)
        for i, name in enumerate(render.FONTS):
            tiles = []
            for selected in (False, True):
                def draw(d, w, h, k, name=name, selected=selected):
                    d.rounded_rectangle([0, 0, w - 1, h - 1], 12 * k, fill=ACCENT if selected else FIELD)
                    d.text((w / 2, h / 2), "12", font=render.load_font(name, int(h * 0.44)), fill="#ffffff",
                           anchor="mm")

                tiles.append(self.picture((CARD, "font", name, selected), (side, side), draw))
            tile = tk.Label(grid, bg=CARD, bd=0, cursor="hand2")
            tile.grid(row=0, column=i, padx=(0, self.px(5)))
            tile.bind("<Button-1>", lambda e, n=name: self.set("font", n))
            label = tk.Label(grid, text=name, bg=CARD, fg=DIM, font=self.font(10))
            label.grid(row=1, column=i, padx=(0, self.px(5)))
            self.tiles[name] = tile, label, tiles

    def colour_tab(self, page):
        row = tk.Frame(page, bg=CARD)
        row.pack(anchor="w", pady=(self.px(6), self.px(12)))
        side = self.px(34)
        for code in SWATCHES:
            images = []
            for selected in (False, True):
                def draw(d, w, h, k, code=code, selected=selected):
                    if selected:
                        d.ellipse([0, 0, w - 1, h - 1], outline=ACCENT, width=int(2.5 * k))
                    d.ellipse([4 * k, 4 * k, w - 4 * k, h - 4 * k], fill=code, outline="#6a6a74", width=int(k))

                images.append(self.picture((CARD, "swatch", code, selected), (side, side), draw))
            dot = tk.Label(row, bg=CARD, bd=0, cursor="hand2")
            dot.pack(side="left", padx=(0, self.px(9)))
            dot.bind("<Button-1>", lambda e, c=code: self.set("colour", rgb(c)))
            self.swatches[code] = dot, images
        buttons = tk.Frame(page, bg=CARD)
        buttons.pack(anchor="w")
        self.button(buttons, "Custom colour", lambda: self.pick("colour"), 130).pack(side="left")
        self.button(buttons, "Gradient end colour", lambda: self.pick("colour2"), 160).pack(side="left", padx=self.px(8))

    def layout_tab(self, page):
        left = tk.Frame(page, bg=CARD)
        left.pack(side="left", anchor="n")
        self.choice(left, "layout", ["Stacked", "One line"], 100).pack(anchor="w", pady=(0, self.px(6)))
        self.slider(left, "Size", "scale", 10, 60, 100)
        self.slider(left, "Stretch", "stretch", 70, 180, 100)
        self.slider(left, "Opacity", "opacity", 15, 100, 1)
        right = tk.Frame(page, bg=CARD, width=self.px(210))
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        self.check(right, "Show date", "date")
        self.check(right, "24-hour time", "hours24")
        self.check(right, "Above all windows", "overlay")

    def depth_tab(self, page):
        self.check(page, "Wallpaper covers the clock", "depth",
                   "Hills and mountains in the picture pass in front of the digits")
        self.slider(page, "Edge", "sensitivity", 0, 100, 1, 340)
        row = tk.Frame(page, bg=CARD)
        row.pack(anchor="w", pady=(self.px(4), 0))
        self.trace_button = self.button(row, "Trace edge by hand", self.toggle_trace, 150, height=28)
        self.trace_button.pack(side="left")
        self.button(row, "Find edge automatically", lambda: self.set("trace", []), 180, height=28).pack(
            side="left", padx=self.px(8))

    def topbar_page(self, page):
        box = self.card(page, 70)
        self.check(box, "Status icons at the top", "topbar", "Wi-Fi, volume, battery and time, like on a Mac")
        box = self.card(page, 84)
        tk.Label(box, text="The arrow on the bar opens your hidden icons.\nRight-click the bar to put everything "
                           "back on the taskbar.", bg=CARD, fg=DIM, font=self.font(12), justify="left").pack(
            anchor="w", pady=self.px(10))

    def glass_page(self, page):
        box = self.card(page, 150)
        self.check(box, "File Explorer", "glass_apps", "Folder windows become see-through")
        self.check(box, "Right-click menus", "glass_popups", "Classic-style menus only")
        self.slider(box, "Opacity", "glass_level", 50, 100, 1, 340)
        box = self.card(page, 84)
        tk.Label(box, text="The Start menu and the Windows 11 right-click menu are drawn by Windows,\nso the "
                           "opacity slider does not change them.", bg=CARD, fg=DIM, font=self.font(12),
                 justify="left").pack(anchor="w", pady=self.px(10))

    def converter_page(self, page):
        box = self.card(page, 70)
        if not os.path.exists(CONVERTER):
            self.row(box, "The converter is not installed", CONVERTER)
            return
        self.running = converter_running()

        def change(on):
            self.running = on
            self.converter(on)

        self.switch(box, "Circle converter", lambda: self.running, change, "Starts with Windows while it is on")
        box = self.card(page, 70)
        self.row(box, "How to use it", "Select a file in Explorer, then double right-click it")

    def converter(self, on):
        own = CONVERTER.startswith(render.HERE)
        link = os.path.join(STARTUP, "Desktop Studio Converter.lnk" if own else "Circle Converter.lnk")
        if on:
            pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
            subprocess.Popen([pythonw, CONVERTER], cwd=os.path.dirname(CONVERTER))
            script = ("$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK); "
                      "$l.TargetPath = $env:EXE; $l.Arguments = [char]34 + $env:SCRIPT + [char]34; $l.Save()")
            subprocess.run(["powershell", "-NoProfile", "-Command", script],
                           env=dict(os.environ, LINK=link, EXE=pythonw, SCRIPT=CONVERTER),
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            subprocess.Popen(["powershell", "-NoProfile", "-Command",
                              "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | "
                              "Where-Object CommandLine -like '*dial.pyw*' | "
                              "ForEach-Object { Stop-Process -Id $_.ProcessId }"],
                             creationflags=subprocess.CREATE_NO_WINDOW)
            if os.path.exists(link):
                os.remove(link)

    def lock_screen(self):
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          os.path.join(render.HERE, "lockscreen.ps1")], creationflags=subprocess.CREATE_NO_WINDOW)

    def general_page(self, page):
        box = self.card(page, 150)
        self.check(box, "Show the clock", "clock")
        self.check(box, "Music popup", "media", "Appears when you leave a browser that is playing")
        self.switch(box, "Charcoal dark theme", theme.enabled,
                    lambda on: theme.apply() if on else theme.restore(), "Taskbar, Start and apps")
        box = self.card(page, 70)
        row = self.row(box, "Lock screen", "Use your desktop wallpaper there too")
        self.button(row, "Set wallpaper", self.lock_screen, 130).pack(side="right")
        box = self.card(page, 70)
        self.row(box, "Desktop Studio stays in the tray",
                 "To quit, right-click its tray icon. Quitting makes every window solid again.")

    def show(self, name):
        self.pages[name].tkraise()
        for other, button in self.tabs.items():
            button.paint(False, other == name)

    def section(self, name):
        self.sections[name].tkraise()
        width, height = self.px(166), self.px(38)
        for other, (item, icon) in self.nav.items():
            fill = ACCENT if other == name else SIDE

            def draw(d, w, h, k, other=other, icon=icon, fill=fill):
                d.rounded_rectangle([0, 0, w - 1, h - 1], 10 * k, fill=fill)
                d.text((22 * k, h / 2), chr(icon), font=ImageFont.truetype("SegoeIcons.ttf", int(16 * k)),
                       fill="#ffffff", anchor="mm")
                d.text((42 * k, h / 2), other, font=ImageFont.truetype("seguisb.ttf", int(13 * k)),
                       fill="#ffffff", anchor="lm")

            item.config(image=self.picture((SIDE, "nav", other, fill), (width, height), draw))

    # actions
    def set(self, key, value):
        if self.config[key] == value:
            return
        self.config[key] = value
        self.save([key])

    def save(self, keys):
        """Redraw once the input settles, then hand the change to the clock."""
        self.changed = getattr(self, "changed", set()) | set(keys)
        if self.pending:
            self.root.after_cancel(self.pending)
        self.pending = self.root.after(40, self.flush)

    def flush(self):
        self.pending = None
        render.save_settings({key: self.config[key] for key in self.changed})
        self.changed = set()
        self.refresh()

    def pick(self, key):
        code = colorchooser.askcolor("#%02x%02x%02x" % tuple(self.config[key]), parent=self.root)[1]
        if code:
            self.set(key, rgb(code))

    def toggle_trace(self):
        self.tracing = not self.tracing
        if self.tracing:
            self.config["trace"] = []
            self.config["depth"] = True
            self.save(["trace", "depth"])
        self.refresh()

    def centre(self):
        if not self.config["locked"]:
            self.config["cx"], self.config["y"] = self.screen[0] // 2, self.top
            self.save(["cx", "y"])

    def fit(self):
        if self.config["locked"]:
            return
        layer = render.draw_clock(self.config, self.screen[1])
        self.config["cx"], self.config["y"] = render.default_position(
            self.config, layer.size, render.horizon_for(self.config, self.wallpaper))
        self.save(["cx", "y"])

    def press(self, event):
        if self.tracing:
            point = [event.x / self.preview_size[0], event.y / self.preview_size[1]]
            self.config["trace"] = self.config["trace"] + [point]
            self.save(["trace"])
        else:
            self.drag = None if self.config["locked"] else (
                event.x / self.ratio - self.cx, event.y / self.ratio - self.top)

    def move(self, event):
        if not self.tracing and self.drag:
            self.config["cx"] = int(event.x / self.ratio - self.drag[0])
            self.config["y"] = int(event.y / self.ratio - self.drag[1])
            self.save(["cx", "y"])

    def refresh(self):
        config = self.config
        key = (config["sensitivity"], str(config["trace"]), config["depth"])
        if key != self.line_key:
            self.line_key = key
            self.line = render.horizon_for(config, self.wallpaper) if config["depth"] else None
        layer = render.draw_clock(config, self.screen[1])
        if config["cx"] is None:
            self.cx, self.top = render.default_position(config, layer.size, self.line)
        else:
            self.cx, self.top = config["cx"], config["y"]
        left = self.cx - layer.width // 2
        layer = render.apply_depth(layer, self.line, left, self.top)
        layer = layer.resize((max(1, int(layer.width * self.ratio)), max(1, int(layer.height * self.ratio))),
                             Image.LANCZOS)
        view = self.small.copy()
        view.paste(layer, (int(left * self.ratio), int(self.top * self.ratio)), layer)
        self.photo = ImageTk.PhotoImage(view)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        if self.tracing:
            points = [(x * self.preview_size[0], y * self.preview_size[1]) for x, y in sorted(config["trace"])]
            if len(points) > 1:
                self.canvas.create_line(points, fill=ACCENT, width=2)
            for x, y in points:
                self.canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=ACCENT, outline="")
        self.trace_button.config(text="Finish tracing" if self.tracing else "Trace edge by hand")
        self.trace_button.paint(False, self.tracing)
        self.lock_button.config(text="Locked" if config["locked"] else "Lock position")
        self.lock_button.paint(False, config["locked"])
        self.hint.config(text="Click along the top of the foreground" if self.tracing
                         else "Position is locked" if config["locked"] else "Drag the clock to move it")
        for (setting, value), button in self.choices.items():
            button.paint(False, config[setting] == value)
        for name, (tile, label, images) in self.tiles.items():
            tile.config(image=images[config["font"] == name])
            label.config(fg=INK if config["font"] == name else DIM)
        for code, (dot, images) in self.swatches.items():
            dot.config(image=images[config["colour"] == rgb(code)])
        for paint in self.switches:
            paint()

    def done(self):
        if self.pending:
            self.root.after_cancel(self.pending)
            self.flush()
        self.root.destroy()

    def cancel(self):
        if self.pending:
            self.root.after_cancel(self.pending)
        render.save_settings(self.original)
        self.root.destroy()


if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "StackedClockCustomise")
    if ctypes.windll.kernel32.GetLastError() == 183:
        sys.exit()
    Editor().root.mainloop()
