"""Which formats each file can become, and how to make them."""
import os
import shutil
import subprocess
import tempfile
import time

from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))

IMAGES = {"png", "jpg", "webp", "avif", "tiff", "bmp", "ico", "gif"}
ALIASES = {"jpeg": "jpg", "jfif": "jpg", "tif": "tiff"}
ORDER = ["png", "jpg", "webp", "pdf", "docx", "txt", "avif", "tiff", "bmp", "ico"]


def kind(path):
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    return ALIASES.get(ext, ext)


def targets_for(path):
    k = kind(path)
    if k in IMAGES:
        out = (IMAGES - {"gif"}) | {"pdf", "docx"}
    elif k == "pdf":
        out = {"docx", "png", "jpg", "txt"}
    elif k in ("docx", "doc", "rtf", "odt"):
        out = {"pdf", "docx", "txt"}
    elif k in ("txt", "md"):
        out = {"pdf", "docx"}
    else:
        out = set()
    return out - {k}


def common_targets(paths):
    sets = [targets_for(p) for p in paths]
    shared = set.intersection(*sets) if sets else set()
    return [t for t in ORDER if t in shared]


def free_path(path):
    """Never overwrite: add (1), (2)... until the name is free."""
    stem, ext = os.path.splitext(path)
    n, candidate = 0, path
    while os.path.exists(candidate):
        n += 1
        candidate = f"{stem} ({n}){ext}"
    return candidate


def _windows(mode, src, dst):
    env = dict(os.environ, CC_MODE=mode, CC_SRC=src, CC_DST=dst)
    for attempt in (1, 2):
        run = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(HERE, "office.ps1")],
            env=env, capture_output=True, text=True, errors="replace", timeout=300,
            creationflags=subprocess.CREATE_NO_WINDOW)
        if run.returncode == 0:
            return
        # Word sometimes drops the connection while an earlier copy is still closing
        if "0x800706BA" not in run.stderr or attempt == 2:
            break
        time.sleep(3)
    raise RuntimeError((run.stderr.strip().splitlines() or ["conversion failed"])[0])


def _flatten(im):
    """Put see-through areas on white for formats without transparency."""
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        back = Image.new("RGB", im.size, "white")
        back.paste(im, mask=im.getchannel("A"))
        return back
    return im.convert("RGB")


def _save_image(im, dst, target):
    if target == "jpg":
        _flatten(im).save(dst, "JPEG", quality=70)
    elif target == "pdf":
        _flatten(im).save(dst, "PDF", resolution=150)
    elif target == "bmp":
        _flatten(im).save(dst, "BMP")
    elif target == "ico":
        im = im.convert("RGBA")
        side = max(im.size)
        square = Image.new("RGBA", (side, side))
        square.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
        square.resize((256, 256), Image.LANCZOS).save(dst, "ICO")
    else:
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA")
        im.save(dst, {"png": "PNG", "webp": "WEBP", "avif": "AVIF", "tiff": "TIFF"}[target])


def _read_text(path):
    with open(path, "rb") as f:
        data = f.read()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", "replace")


def convert(src, target):
    """Convert one file, saving next to it. Returns the new path (the first one for multi-page PDFs)."""
    src = os.path.abspath(src)
    k = kind(src)
    if target not in targets_for(src):
        raise ValueError(f"{k} cannot become {target}")
    stem = os.path.splitext(src)[0]
    dst = free_path(f"{stem}.{target}")

    if k in IMAGES:
        with Image.open(src) as opened:
            im = ImageOps.exif_transpose(opened)
            if target == "docx":
                import docx
                from docx.shared import Inches
                with tempfile.TemporaryDirectory() as tmp:
                    png = os.path.join(tmp, "image.png")
                    im.convert("RGBA").save(png)
                    document = docx.Document()
                    # fit inside the page, keeping the shape
                    if im.width / im.height > 6 / 8.5:
                        document.add_picture(png, width=Inches(6))
                    else:
                        document.add_picture(png, height=Inches(8.5))
                    document.save(dst)
            else:
                _save_image(im, dst, target)
    elif k == "pdf" and target in ("png", "jpg"):
        with tempfile.TemporaryDirectory() as tmp:
            _windows("render", src, tmp)
            pages = sorted(os.listdir(tmp))
            made = []
            for i, name in enumerate(pages, 1):
                suffix = f" page {i}" if len(pages) > 1 else ""
                out = free_path(f"{stem}{suffix}.{target}")
                page = os.path.join(tmp, name)
                if target == "png":
                    shutil.copyfile(page, out)
                else:
                    with Image.open(page) as im:
                        _save_image(im, out, "jpg")
                made.append(out)
            dst = made[0]
    elif k == "pdf" and target == "txt":
        from pypdf import PdfReader
        text = "\n\n".join(page.extract_text() or "" for page in PdfReader(src).pages)
        with open(dst, "w", encoding="utf-8") as f:
            f.write(text)
    elif k in ("txt", "md") and target == "docx":
        import docx
        document = docx.Document()
        for line in _read_text(src).splitlines():
            document.add_paragraph("".join(c for c in line if c >= " " or c == "\t"))
        document.save(dst)
    elif k in ("txt", "md") and target == "pdf":
        # go through Word so that every language's characters come out right
        with tempfile.TemporaryDirectory() as tmp:
            middle = os.path.join(tmp, "text.docx")
            import docx
            document = docx.Document()
            for line in _read_text(src).splitlines():
                document.add_paragraph("".join(c for c in line if c >= " " or c == "\t"))
            document.save(middle)
            _windows("pdf", middle, dst)
    else:
        _windows(target, src, dst)
    return dst


def rename(src, new_name):
    new_name = new_name.strip()
    if not new_name or any(c in new_name for c in '\\/:*?"<>|'):
        raise ValueError('A name cannot be empty or contain \\ / : * ? " < > |')
    dst = os.path.join(os.path.dirname(src), new_name + os.path.splitext(src)[1])
    if os.path.exists(dst) and os.path.normcase(dst) != os.path.normcase(src):
        raise ValueError("A file with that name already exists")
    os.rename(src, dst)
    return dst
