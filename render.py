"""Shared by the clock and its customise window: settings, drawing and the wallpaper depth mask."""
import ctypes
import json
import os
import time
import winreg

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(HERE, "settings.json")
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# name: (font file, variation)
FONTS = {name: (path, variation) for name, path, variation in [
    ("Condensed", "bahnschrift.ttf", "Bold Condensed"),
    ("Slim", "bahnschrift.ttf", "Light Condensed"),
    ("Wide", "bahnschrift.ttf", "Bold"),
    ("Classic", "segoeuib.ttf", None),
    ("Thin", "segoeuil.ttf", None),
    ("Rounded", "ARLRDBD.TTF", None),
    ("Serif", "georgiab.ttf", None),
    ("Slab", "ROCKEB.TTF", None),
    ("Poster", "impact.ttf", None),
] if os.path.exists(os.path.join(os.environ["WINDIR"], "Fonts", path))}


def uses_24_hour():
    value = ctypes.create_unicode_buffer(4)
    kernel32.GetLocaleInfoEx(None, 0x23, value, 4)  # LOCALE_ITIME
    return value.value == "1"


def screen_size():
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


_cache = [None, None]  # (file time and size, settings)


def load_settings():
    """Read often by the clock, top bar and music card, so the file is only parsed when it changes."""
    try:
        info = os.stat(SETTINGS)
        key = info.st_mtime_ns, info.st_size
    except OSError:
        key = None
    if key is None or key != _cache[0]:
        _cache[0] = key
        _cache[1] = read_settings()
    return {name: list(value) if isinstance(value, list) else value for name, value in _cache[1].items()}


def read_settings():
    config = {"overlay": False, "hours24": uses_24_hour(),
              "font": "Condensed", "layout": "Stacked", "fill": "Solid", "colour": [22, 22, 24],
              "colour2": [120, 110, 220], "opacity": 100, "scale": 0.30, "stretch": 1.0, "date": False,
              "clock": True, "media": True, "media_x": None, "media_y": None, "media_w": None, "media_h": None, "locked": False, "topbar": False, "glass_apps": False, "glass_popups": False, "glass_level": 85,
              "depth": True, "sensitivity": 50, "trace": [], "cx": None, "y": None}
    try:
        with open(SETTINGS, encoding="utf-8") as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        _cache[0] = None  # caught mid-write: read it again next time
        return config
    if "size" in saved:  # settings from the first version
        saved["scale"] = {"Small": 0.18, "Large": 0.44}.get(saved.pop("size"), 0.30)
        saved["colour"] = [250, 250, 250] if saved.get("colour") == "White" else config["colour"]
        saved["depth"] = True
        if saved.get("x") is not None:
            saved["cx"] = saved["x"] + 108
        saved.pop("x", None)
    config.update(saved)
    return config


def save_settings(changes):
    """Merge into the file, so the clock and the customise window don't undo each other."""
    config = read_settings()  # straight from the file, never the cached copy
    config.update(changes)
    temp = f"{SETTINGS}.{os.getpid()}"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(config, handle)
    try:
        os.replace(temp, SETTINGS)
    except OSError:  # the other process is reading it this instant
        time.sleep(0.05)
        os.replace(temp, SETTINGS)
    _cache[0] = None


def load_font(name, size):
    path, variation = FONTS.get(name, FONTS["Condensed"])
    font = ImageFont.truetype(path, size)
    if variation:
        font.set_variation_by_name(variation)
    return font


def draw_clock(config, screen_height, now=None):
    """The clock as an RGBA image. Its size doesn't depend on the time, so it never shifts."""
    now = now or time.localtime()
    hours = time.strftime("%H" if config["hours24"] else "%I", now)
    minutes = time.strftime("%M", now)
    stacked = config["layout"] == "Stacked"
    height = max(40, int(screen_height * config["scale"]))
    digit = int(height / 2.1) if stacked else int(height / 1.7)
    gap = max(2, int(digit * 0.1))

    zero = load_font(config["font"], 100).getbbox("0", anchor="ls")
    font = load_font(config["font"], max(8, round(100 * digit / -zero[1])))
    pad = max(6, height // 20)
    pair = max(font.getlength(d * 2) for d in "0123456789")
    width = int(pair if stacked else pair * 2 + font.getlength(":")) + pad * 2
    tall = digit * 2 + gap if stacked else digit
    mask = Image.new("L", (width, tall + pad * 2))
    pen = ImageDraw.Draw(mask)
    if stacked:
        pen.text((width / 2, pad + digit), hours, font=font, fill=255, anchor="ms")
        pen.text((width / 2, pad + tall), minutes, font=font, fill=255, anchor="ms")
    else:
        pen.text((width / 2, pad + digit), f"{hours}:{minutes}", font=font, fill=255, anchor="ms")
    if config["stretch"] != 1:
        mask = mask.resize((width, int(mask.height * config["stretch"])), Image.LANCZOS)

    if config["date"]:
        text = time.strftime("%A, ", now) + str(now.tm_mday) + time.strftime(" %B", now)
        small = ImageFont.truetype("segoeuib.ttf", max(11, height // 14))
        line = int(small.size * 1.6)
        full = max(width, int(small.getlength("Wednesday, 30 September")) + pad * 2)
        canvas = Image.new("L", (full, mask.height + line))
        canvas.paste(mask, ((full - width) // 2, line))
        ImageDraw.Draw(canvas).text((full / 2, line * 0.7), text, font=small, fill=255, anchor="mm")
        mask = canvas

    first = tuple(config["colour"])
    colour = Image.new("RGB", mask.size, first)
    alpha = mask
    if config["fill"] == "Gradient":
        ramp = Image.linear_gradient("L").resize(mask.size)
        colour = Image.composite(Image.new("RGB", mask.size, tuple(config["colour2"])), colour, ramp)
    elif config["fill"] == "Glass":  # see-through body with a bright rim
        rim = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(5)))
        alpha = ImageChops.lighter(mask.point(lambda v: v * 38 // 100), rim.point(lambda v: v * 9 // 10))
        colour = Image.composite(Image.new("RGB", mask.size, (255, 255, 255)), colour, rim)
    elif config["fill"] == "Outline":
        alpha = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(7)))
    if config["opacity"] < 100:
        alpha = alpha.point(lambda v: v * config["opacity"] // 100)
    image = colour.convert("RGBA")
    image.putalpha(alpha)
    return image


def wallpaper_key():
    path = ctypes.create_unicode_buffer(520)
    user32.SystemParametersInfoW(0x73, 520, path, 0)
    try:
        stamp = os.path.getmtime(path.value)
    except OSError:
        stamp = 0
    return path.value, stamp, screen_size()


def wallpaper_image():
    """The wallpaper as it appears on the main screen, or None for a plain colour."""
    path, stamp, (width, height) = wallpaper_key()
    if not stamp:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            style = winreg.QueryValueEx(key, "WallpaperStyle")[0]
        image = Image.open(path)
        image.draft("RGB", (width, height))  # decode big JPEGs small
        image = image.convert("RGB")
    except OSError:
        return None
    if style == "2":  # stretch
        return image.resize((width, height))
    pick = min if style == "6" else max  # fit, otherwise fill
    ratio = pick(width / image.width, height / image.height)
    image = image.resize((round(image.width * ratio), round(image.height * ratio)), Image.LANCZOS)
    screen = Image.new("RGB", (width, height))
    screen.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
    return screen


def find_horizon(image, sensitivity):
    """For each screen column, the first row from the top where the foreground starts, to the pixel.

    Walks down each column keeping track of the sky's colour as it slowly changes, and stops where the colour
    leaves it and stays away (so stars and specks don't count). Works for a calm sky above hills or mountains."""
    width, height = image.size
    pixels = image.convert("RGB").tobytes()
    limit = 30 - sensitivity * 0.2
    row, start, run = width * 3, int(height * 0.08), 6
    line = []
    for x in range(width):
        at = x * 3 + start * row
        red, green, blue = pixels[at], pixels[at + 1], pixels[at + 2]
        found, count = height, 0
        for y in range(start, height):
            r, g, b = pixels[at], pixels[at + 1], pixels[at + 2]
            at += row
            if abs(r - red) + abs(g - green) + abs(b - blue) > limit:
                count += 1
                if count == run:
                    found = y - run + 1
                    break
            else:
                count = 0
                red += (r - red) * 0.1
                green += (g - green) * 0.1
                blue += (b - blue) * 0.1
        line.append(found)
    # where snow or haze matches the sky, single columns fall deep into the foreground: lift those back up
    def window(values, pick, reach=30):
        return [pick(values[max(0, x - reach):x + reach + 1]) for x in range(width)]

    level = window(window(line, min), max)
    line = [level[x] if line[x] - level[x] > 18 else line[x] for x in range(width)]
    return [sorted(line[max(0, x - 2):x + 3])[len(line[max(0, x - 2):x + 3]) // 2] for x in range(width)]


def horizon_for(config, image=None):
    """The depth line in screen pixels: hand traced if there is a trace, otherwise detected."""
    width, height = screen_size()
    points = sorted(config["trace"])
    if len(points) > 1:
        points = [(0, points[0][1])] + points + [(1, points[-1][1])]
        line = [height] * width
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            for x in range(int(ax * width), min(width, int(bx * width) + 1)):
                share = (x / width - ax) / (bx - ax) if bx > ax else 0
                line[x] = int((ay + (by - ay) * share) * height)
        return line
    image = image or wallpaper_image()
    return find_horizon(image, config["sensitivity"]) if image else None


def apply_depth(layer, line, left, top):
    """Hide the part of the clock that sits below the wallpaper's foreground."""
    if not line:
        return layer
    width, height = layer.size
    edge = [(x, (line[min(max(left + x, 0), len(line) - 1)] - top) * 2) for x in range(0, width, 2)]
    edge.append((width, edge[-1][1]))
    keep = Image.new("L", (width * 2, height * 2), 255)  # drawn 2x and shrunk for a smooth edge
    ImageDraw.Draw(keep).polygon([(x * 2, y) for x, y in edge] + [(width * 2, height * 2), (0, height * 2)], fill=0)
    result = layer.copy()
    result.putalpha(ImageChops.multiply(layer.getchannel("A"), keep.resize(layer.size, Image.BOX)))
    return result


def default_position(config, size, line):
    """Centred, with the foreground covering the bottom of the digits."""
    width, height = screen_size()
    left = (width - size[0]) // 2
    top = int(height * 0.16)
    if line:
        covered = sorted(line[left:left + size[0]])
        top = max(0, min(covered[len(covered) // 4] - int(size[1] * 0.82), height - size[1]))
    return left + size[0] // 2, top
