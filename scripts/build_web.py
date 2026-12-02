"""Build the Pyxel HTML app consumed by the Cloudflare Worker assets binding."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from pyxel_mp_demo.web import guard_browser_tab_shortcuts

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "src" / "pyxel_mp_demo"
PUBLIC_DIR = ROOT / "public"
APP_NAME = "pyxel_mp_demo"


def main() -> None:
    PUBLIC_DIR.mkdir(exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="pyxel-mp-demo-") as temp_dir:
        build_dir = Path(temp_dir)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pyxel",
                "package",
                str(APP_DIR),
                str(APP_DIR / "main.py"),
            ],
            check=True,
            cwd=build_dir,
        )
        app_file = build_dir / f"{APP_NAME}.pyxapp"
        subprocess.run(
            [sys.executable, "-m", "pyxel", "app2html", str(app_file)],
            check=True,
            cwd=build_dir,
        )
        html = (build_dir / f"{APP_NAME}.html").read_text(encoding="utf-8")
        (PUBLIC_DIR / "index.html").write_text(
            guard_browser_tab_shortcuts(html), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
