"""Builds dist/DesktopStudio-Setup.exe from the app, the converter and the Python on this PC.

Run:  python build.py"""
import importlib.metadata
import os
import subprocess
import sys
import zipfile

BUILD = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(BUILD)
CONVERTER = os.path.join(APP, "converter")
PYTHON = sys.base_prefix
DIST = os.path.join(APP, "dist")

# listed one by one, so that settings, backups and other personal files can never slip in
APP_FILES = ["clock.pyw", "customise.pyw", "topbar.pyw", "media.pyw", "render.py", "glass.py", "theme.py",
             "nowplaying.py", "lockscreen.ps1", "icon.ico"]
CONVERTER_FILES = ["dial.pyw", "convert.py", "office.ps1", "selection.ps1", "icon.ico"]
PACKAGES = ["pillow", "python-docx", "pypdf", "lxml", "typing_extensions"]
SKIP = {"__pycache__", "site-packages", "test", "tests", "idlelib", "ensurepip", "lib2to3", "pydoc_data", "venv",
        "turtledemo", "demos"}


def add_tree(zip_file, source, target):
    for folder, folders, files in os.walk(source):
        folders[:] = [f for f in folders if f not in SKIP]
        for name in files:
            if name.endswith((".pyc", ".lib")) or name.startswith("_test"):
                continue
            path = os.path.join(folder, name)
            zip_file.write(path, f"{target}/{os.path.relpath(path, source)}".replace("\\", "/"))


os.makedirs(DIST, exist_ok=True)
payload = os.path.join(DIST, "payload.zip")
with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as z:
    for name in APP_FILES:
        z.write(os.path.join(APP, name), "app/" + name)
    for name in CONVERTER_FILES:
        z.write(os.path.join(CONVERTER, name), "app/converter/" + name)
    for name in ["python.exe", "pythonw.exe", "python3.dll", "python311.dll", "vcruntime140.dll",
                 "vcruntime140_1.dll", "LICENSE.txt"]:
        z.write(os.path.join(PYTHON, name), "runtime/" + name)
    for name in ["DLLs", "Lib", "tcl"]:
        add_tree(z, os.path.join(PYTHON, name), "runtime/" + name)
    # only the packages the app uses
    for package in PACKAGES:
        for file in importlib.metadata.distribution(package).files:
            path = str(file.locate())
            if not (file.parts[0] == ".." or "__pycache__" in file.parts or "tests" in file.parts) and os.path.isfile(path):
                z.write(path, "runtime/Lib/site-packages/" + file.as_posix())
    # a closed search path: the bundled Python ignores anything else installed on the PC
    z.writestr("runtime/python311._pth", "DLLs\nLib\nLib\\site-packages\n..\\app\n..\\app\\converter\n")

setup = os.path.join(DIST, "DesktopStudio-Setup.exe")
framework = os.path.join(os.environ["WINDIR"], r"Microsoft.NET\Framework64\v4.0.30319")
subprocess.run([os.path.join(framework, "csc.exe"), "/nologo", "/target:winexe", "/platform:x64", "/out:" + setup,
                "/win32icon:" + os.path.join(APP, "icon.ico"), f"/resource:{payload},payload.zip",
                "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll",
                "/r:System.Windows.Forms.dll", os.path.join(BUILD, "Setup.cs")], check=True)
os.remove(payload)
print(setup, round(os.path.getsize(setup) / 1e6, 1), "MB")
