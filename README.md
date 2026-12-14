# Desktop Studio for Windows 11: depth clock widget, right-click file converter and more

A small, free desktop customisation app for Windows 11. A big clock that sits **behind the hills in your
wallpaper**, a **circular file converter** that opens on double right-click, a music popup, a macOS-style top bar
and see-through File Explorer. Written in Python with plain Win32 calls, so there is no Electron and no browser engine.

![Depth effect clock widget on a Windows 11 desktop](docs/clock.png)

## Features

### Desktop clock widget
- Depth effect: the foreground of your wallpaper covers the bottom of the digits (detected automatically, or traced by hand)
- Stacked or one-line layout, several fonts, colours, gradient, glass and outline styles
- Stays on the wallpaper, or switch on **overlay mode** to keep it above every window

### Circular file converter
Select a file in Explorer or on the desktop, then **double right-click** it.

![Radial menu file converter for Windows](docs/converter.png)

| You have | You can make |
|---|---|
| PNG, JPG, WEBP, AVIF, TIFF, BMP, ICO, GIF | the other image formats, PDF, DOCX |
| PDF | DOCX, PNG, JPG, TXT |
| DOCX, DOC, RTF, ODT | PDF, DOCX, TXT |
| TXT, Markdown | PDF, DOCX |

It can also rename a single file. Files are converted on your own PC and never uploaded, and originals are never overwritten.
Microsoft Word is needed for conversions from Word documents, from PDF to DOCX, and from text to PDF.

### Also included
- Music popup with play, pause, seek and next for media playing in your browser
- Status icons and time in a bar at the top of the screen
- See-through File Explorer and classic right-click menus
- Charcoal dark theme, and your wallpaper on the lock screen

## Install

You need Windows 11 and [Python 3.11 or newer](https://www.python.org/downloads/). In PowerShell:

```powershell
git clone https://github.com/AbdulRehman19-bit/windows-desktop-studio.git
cd windows-desktop-studio
pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File install.ps1
```

This adds Desktop Studio to the Start menu, the desktop and Windows startup, then opens it.
Turn the file converter on in the **Converter** page of the app.

To build a single setup file that includes Python, run `python build/build.py`.

## Uninstall

Switch the converter and charcoal theme off in the app, quit it from the tray icon, then delete the
"Desktop Studio" shortcuts and this folder.

## Good to know
- The converter watches for a double right-click using a Windows mouse hook. It reads no typed text; while the dial is open it listens for Esc.
- For a single YouTube video, the next button briefly brings the browser forward and presses YouTube's Shift+N shortcut.

## License
[MIT](LICENSE)

If you find it useful, a star helps other people find it.
