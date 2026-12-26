# ログイン用ブラウザの確認用 exe の、PyInstaller の設定。tools/build.py から使う。
import json
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

SERVICES = Path(SPECPATH).parent
NAME = "login-check"

a = Analysis(
    [str(SERVICES / "windows/src/login_check.py")],
    pathex=[str(SERVICES / p) for p in ("windows/src", "browser/src", "common")],
    datas=[(str(SERVICES / "web/src"), "web"),
           (str(SERVICES / "common/presets.json"), "."),
           *collect_data_files("tldextract", includes=[".tld_set_snapshot"])],
    # 使わないものを入れない(入れるとライセンス文の対象も増える)
    excludes=["ctypes.macholib", "tkinter", "_tkinter", "setuptools", "pkg_resources", "pip", "PIL",
              "test", "unittest", "pydoc", "lib2to3"],
)
# Windows 10 以降が自分で持つものは、再配布しない
a.binaries = [b for b in a.binaries
              if not Path(b[0]).name.lower().startswith(("ucrtbase", "api-ms-win-"))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name=NAME, console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)

# 組み込んだものの一覧。ライセンス文がそろっているかの検査(tools/licensing.py)に使う
Path(os.environ["INVENTORY"]).write_text(json.dumps({
    "inside": [[n, s] for n, s, _ in [*a.scripts, *a.pure]],
    "files": [[n, s] for n, s, _ in [*a.binaries, *a.datas]],
}, ensure_ascii=False, indent=1), encoding="utf-8")
