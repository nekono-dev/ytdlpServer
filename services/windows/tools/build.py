"""exe を作り、ライセンス文を付けて zip にし、中身を検査する。Windows で動かす。

使い方: python services/windows/tools/build.py login_check
結果は build/windows/dist/<名前>/ と build/windows/<名前>.zip にできる。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import licensing

ROOT = licensing.ROOT
OUT = ROOT / "build/windows"
# 配布してはいけないもの(利用者が自分で用意する)
FORBIDDEN = re.compile(r"(^|/)(yt[-_]dlp|ffmpeg|ffprobe|deno)([./_-]|$)", re.IGNORECASE)


def files_in(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def app_version() -> str:
    """exe に組み込む版。タグから作るときだけ、そのタグ。"""
    return os.environ.get("GITHUB_REF_NAME", "") if os.environ.get("GITHUB_REF_TYPE") == "tag" else ""


def main(spec: str) -> None:
    name = spec.replace("_", "-")
    work, inventory_file = OUT / "work", OUT / f"{name}-inventory.json"
    OUT.mkdir(parents=True, exist_ok=True)
    resolver = licensing.Resolver(work)
    errors = licensing.check_versions(resolver.table)
    if errors:
        raise licensing.LicenseError("\n".join(errors))
    version_file = OUT / licensing.VERSION_FILE
    version_file.write_text(app_version(), encoding="utf-8")
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--distpath", str(OUT / "dist"), "--workpath", str(work),
         str(ROOT / f"services/windows/{spec}.spec")],
        check=True, env={**os.environ, "INVENTORY": str(inventory_file), "VERSION_FILE": str(version_file)})

    folder = OUT / "dist" / name
    inventory = json.loads(inventory_file.read_text(encoding="utf-8"))
    built = files_in(folder)
    inner = [f.removeprefix("_internal/") for f in built if f != f"{name}.exe"]
    components = licensing.collect(inventory, inner, resolver)
    licensing.write(components, folder)

    inside = [n.replace(".", "/") for n, _ in inventory["inside"]]
    banned = [f for f in [*built, *inside] if FORBIDDEN.search(f)]
    if banned:
        msg = f"配布してはいけないものが含まれています: {banned}"
        raise SystemExit(msg)

    archive = OUT / f"{name}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files_in(folder):
            z.write(folder / f, f)   # Windows の「すべて展開」は zip の名前のフォルダを作るため、中には作らない
    with zipfile.ZipFile(archive) as z:
        licensing.verify(z.namelist(), z.read, components)
    print(f"OK: {archive} ({archive.stat().st_size // 1024} KB)")
    for c in components:
        print(f"  {c.name} {c.version} [{c.license}] {', '.join(sorted(c.texts))}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1])
