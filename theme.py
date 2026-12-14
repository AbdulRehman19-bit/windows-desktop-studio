"""Charcoal dark theme for the taskbar, Start and apps, using Windows' own colour settings.

The previous values are saved first, so turning it off puts everything back."""
import ctypes
import json
import os
import winreg

BACKUP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "theme_backup.json")
ROOT = r"Software\Microsoft\Windows"
PERSONAL = ROOT + r"\CurrentVersion\Themes\Personalize"
ACCENT = ROOT + r"\CurrentVersion\Explorer\Accent"
DWM = ROOT + r"\DWM"

# eight accent shades, light to dark; the taskbar and Start use the darker end
SHADES = [(0xB4, 0xB4, 0xBA), (0x96, 0x96, 0x9C), (0x78, 0x78, 0x7E), (0x5A, 0x5A, 0x60),
          (0x48, 0x48, 0x4C), (0x2C, 0x2C, 0x2E), (0x1C, 0x1C, 0x1E), (0x88, 0x88, 0x8E)]
VALUES = [
    (PERSONAL, "AppsUseLightTheme", winreg.REG_DWORD, 0),
    (PERSONAL, "SystemUsesLightTheme", winreg.REG_DWORD, 0),
    (PERSONAL, "EnableTransparency", winreg.REG_DWORD, 1),
    (PERSONAL, "ColorPrevalence", winreg.REG_DWORD, 1),
    (ACCENT, "AccentPalette", winreg.REG_BINARY, bytes(v for shade in SHADES for v in (*shade, 0))),
    (ACCENT, "AccentColorMenu", winreg.REG_DWORD, 0xFF4C4848),
    (ACCENT, "StartColorMenu", winreg.REG_DWORD, 0xFF2E2C2C),
    (DWM, "AccentColor", winreg.REG_DWORD, 0xFF2E2C2C),
    (DWM, "ColorizationColor", winreg.REG_DWORD, 0xC42C2C2E),
]


def enabled():
    return os.path.exists(BACKUP)


def read(path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            value, kind = winreg.QueryValueEx(key, name)
    except FileNotFoundError:
        return None
    return [kind, value.hex() if isinstance(value, bytes) else value]


def write(path, name, kind, value):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        winreg.SetValueEx(key, name, 0, kind, value)


def announce():
    for area in ("ImmersiveColorSet", "WindowsThemeElement"):
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, area, 2, 200, None)


def apply():
    if not enabled():  # never overwrite the saved originals with our own colours
        with open(BACKUP, "w", encoding="utf-8") as handle:
            json.dump([[path, name, read(path, name)] for path, name, _, _ in VALUES], handle)
    for value in VALUES:
        write(*value)
    announce()


def restore():
    if not enabled():
        return
    with open(BACKUP, encoding="utf-8") as handle:
        saved = json.load(handle)
    for path, name, old in saved:
        if old is None:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
                try:
                    winreg.DeleteValue(key, name)
                except FileNotFoundError:
                    pass
        else:
            kind, value = old
            write(path, name, kind, bytes.fromhex(value) if kind == winreg.REG_BINARY else value)
    os.remove(BACKUP)
    announce()
