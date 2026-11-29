"""Single source of the package version: config.APP_VERSION.

launcher.rc and launcher.manifest are templates; every build renders them with
the application version, so the EXE file properties always match the app.
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
if str(SOURCE) not in sys.path:
    sys.path.insert(0, str(SOURCE))
from config import APP_VERSION  # noqa: E402

# Application modules copied into _internal/app. Every top-level *.py of the
# source tree must be listed (tests/test_packaging.py checks this).
APP_MODULES = ("main.py", "config.py", "utils.py", "path_utils.py", "i18n.py", "file_ops.py",
               "retention.py", "integrity.py", "backup_state.py", "dpi.py", "file_icons.py",
               "ui.py", "ui_theme.py", "ui_dialogs.py", "ui_filelist.py", "ui_settings.py", "ui_history.py")

# Increase for every published ZIP, also when APP_VERSION stays the same.
PACKAGE_REVISION = 17


def version_numbers(version: str = APP_VERSION) -> tuple[int, int, int, int]:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version)
    if not match:
        raise ValueError(f"APP_VERSION must look like 2.7.0, got {version!r}")
    numbers = tuple(int(part) for part in match.groups()) + (0,)
    if any(number > 0xFFFF for number in numbers):
        raise ValueError(f"Version part too large for Windows resources: {version}")
    return numbers


def render_resources(work: Path, version: str = APP_VERSION) -> Path:
    """Write launcher.rc, launcher.manifest and app.ico into work; return the .rc path."""
    numbers = version_numbers(version)
    values = {"@VERSION@": version,
              "@VERSION4@": ".".join(map(str, numbers)),
              "@VERSION_COMMAS@": ",".join(map(str, numbers))}
    for name in ("launcher.rc", "launcher.manifest"):
        text = (HERE / name).read_text(encoding="utf-8")
        for placeholder, value in values.items():
            text = text.replace(placeholder, value)
        leftover = re.findall(r"@[A-Z0-9_]+@", text)
        if leftover:
            raise ValueError(f"Unfilled placeholders in {name}: {leftover}")
        (work / name).write_text(text, encoding="utf-8")
    shutil.copy2(HERE / "app.ico", work / "app.ico")
    return work / "launcher.rc"


def compile_launcher(gcc: str, windres: str, env: dict, work: Path, executable: Path):
    """Build BackUpStudio.exe with version resources rendered from APP_VERSION."""
    rc = render_resources(work)
    resource = work / "launcher.res"
    subprocess.run([windres, "--codepage=65001", "--preprocessor", gcc,
                    "--preprocessor-arg=-E", "--preprocessor-arg=-xc", "--preprocessor-arg=-DRC_INVOKED",
                    "-i", rc.name, "-o", str(resource), "-O", "coff"],
                   cwd=work, env=env, check=True)
    subprocess.run([gcc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-municode", "-mwindows", "-static", "-static-libgcc", "-s",
                    "-finput-charset=UTF-8", "-Wl,--dynamicbase,--nxcompat,--high-entropy-va",
                    "-Wl,--no-insert-timestamp", str(HERE / "launcher.c"), str(resource),
                    "-o", str(executable), "-lshell32", "-luser32"], env=env, check=True)
