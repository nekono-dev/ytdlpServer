# Windows 版アプリの、PyInstaller の設定。tools/build.py から使う。
import json
import os
from pathlib import Path

import pystray
from PyInstaller.utils.hooks import collect_data_files

SERVICES = Path(SPECPATH).parent
NAME = "ytdlp-server"
PYSTRAY = Path(pystray.__file__).parent

a = Analysis(
    [str(SERVICES / "windows/src/ytdlp_server.py")],
    pathex=[str(SERVICES / p) for p in ("windows/src", "api/src", "worker/src", "browser/src", "common")],
    datas=[(str(SERVICES / "web/src"), "web"),
           (str(SERVICES / "common/presets.json"), "."),
           (str(SERVICES / "common/site_modules.json"), "."),
           (str(SERVICES / "windows/src/welcome.png"), "."),   # 初回のダイアログの絵
           (os.environ["VERSION_FILE"], "."),
           *collect_data_files("tldextract", includes=[".tld_set_snapshot"])],
    # 使わないものを入れない(入れるとライセンス文の対象も増える)。licenses/bundled.json の refused も合わせる
    excludes=["PIL._avif", "PIL._imagingft", "PIL._imagingcms", "PIL._imagingtk", "ctypes.macholib",
              "setuptools", "pkg_resources", "pip", "numpy",
              "test", "unittest", "pydoc", "lib2to3"],
)
# Windows 10 以降が自分で持つものは、再配布しない
a.binaries = [b for b in a.binaries
              if not Path(b[0]).name.lower().startswith(("ucrtbase", "api-ms-win-"))]
# pystray (LGPL) は、利用者が差し替えられるよう、exe の中にまとめず .py のままフォルダに置く
a.pure = [m for m in a.pure if m[0].split(".")[0] != "pystray"]
a.datas += [((Path("pystray") / p.relative_to(PYSTRAY)).as_posix(), str(p), "DATA")
            for p in sorted(PYSTRAY.rglob("*.py"))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name=NAME, console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)

# 組み込んだものの一覧。ライセンス文がそろっているかの検査(tools/licensing.py)に使う
Path(os.environ["INVENTORY"]).write_text(json.dumps({
    "inside": [[n, s] for n, s, _ in [*a.scripts, *a.pure]],
    "files": [[n, s] for n, s, _ in [*a.binaries, *a.datas]],
}, ensure_ascii=False, indent=1), encoding="utf-8")
