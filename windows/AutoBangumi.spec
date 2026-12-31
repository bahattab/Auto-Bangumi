# PyInstaller spec of the single-file Windows executable.
# Run through windows/build.ps1, which also builds webui/dist and sets the version.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "backend" / "src"
DIST = ROOT / "webui" / "dist"
if not (DIST / "index.html").is_file():
    raise SystemExit("webui/dist is missing: run `pnpm build` in webui first")
sys.path.insert(0, str(SRC))

# Plugins (built-in and user-installed) are loaded from files at run time, so
# PyInstaller cannot see what they import: ship the whole application, the SDK
# and the standard library.
SKIPPED_STDLIB = {
    "antigravity", "idlelib", "lib2to3", "test", "this", "tkinter", "turtle",
    "turtledemo",
}  # fmt: skip
stdlib = [
    name
    for name in sys.stdlib_module_names
    if name not in SKIPPED_STDLIB and not name.startswith("_")
]
hiddenimports = [
    "main",
    *stdlib,
    *collect_submodules("module"),
    *collect_submodules("ab_sdk"),
    *collect_submodules("uvicorn"),
    *collect_submodules("google.genai"),
    "aiosqlite",
    "jinja2",
    "socksio",
]

datas = [
    (str(DIST), "dist"),
    (str(SRC / "module" / "plugins"), "module/plugins"),
    (str(SRC / "module" / "plugin" / "ab_plugin_pubkey.pem"), "module/plugin"),
]
for package in ("mcp", "openai", "anthropic", "google-genai", "packaging"):
    datas += copy_metadata(package)

a = Analysis(
    [str(SRC / "windows_app.py")],
    pathex=[str(SRC)],
    hiddenimports=hiddenimports,
    datas=datas,
    excludes=sorted(SKIPPED_STDLIB),
)
exe = EXE(
    PYZ(a.pure),
    a.scripts,
    a.binaries,
    a.datas,
    # UTF-8 everywhere: titles and logs must not depend on the Windows code page
    [("X utf8_mode=1", None, "OPTION")],
    name="AutoBangumi",
    icon=str(Path(SPECPATH) / "AutoBangumi.ico"),
    console=True,
    upx=False,
)
