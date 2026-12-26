"""exe に組み込まれたソフトウェアを割り出し、それぞれのライセンス文を集める。

対象は、依存の宣言ではなく、PyInstaller が実際に組み込んだものの一覧(inventory)から決める。
どのソフトウェアのものか分からないファイルや、ライセンス文の無いものがあれば失敗にする。
"""
from __future__ import annotations

import fnmatch
import importlib.metadata
import json
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
TEXTS = ROOT / "services/windows/licenses"
NOTICES = "THIRD-PARTY-NOTICES.md"
APP = "ytdlp-server"
LICENSE_NAME = re.compile(r"(licen[cs]e|copying|notice|copyright)", re.IGNORECASE)
MIN_TEXT = 80   # これより短いものは、本文とみなさない
# 起動部分(bootloader)は exe そのものなので、一覧に無くても必ず対象にする
ALWAYS = ("pyinstaller",)
PSL = "public-suffix-list"
# 短い告知だけで本文の無い配布物があるため、本文にしか無い文があることを確かめる
BODY_MARKS = {
    "APACHE": "TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION",
    "MPL": "Mozilla Public License Version 2.0",
    "GPL": "GNU GENERAL PUBLIC LICENSE",
}
# ソースの入手先を必ず示すライセンス
NEEDS_SOURCE = ("MPL", "LGPL")

VERSION_FILE = "version.txt"   # このアプリの版。作成時に作る


class LicenseError(RuntimeError):
    """ライセンス文がそろっていない。"""


@dataclass
class Component:
    id: str
    name: str
    version: str
    license: str
    source: str
    texts: dict[str, str] = field(default_factory=dict)   # ファイル名 -> 本文


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _key(path: str | Path) -> str:
    return str(Path(path).resolve()).lower()


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


class Resolver:
    """組み込まれたファイルが、どのソフトウェアのものかを答える。"""

    def __init__(self, work_dir: Path) -> None:
        self.table = json.loads(_read(TEXTS / "bundled.json"))
        self.work_dir = _key(work_dir)
        self.python = _key(sys.base_prefix)
        self.dists = {normalize(d.metadata["Name"]): d
                      for d in importlib.metadata.distributions()}
        self.owner = {_key(d.locate_file(f)): name
                      for name, d in self.dists.items() for f in d.files or ()}

    def owners(self, name: str, src: str) -> set[str]:
        """1 つのファイルに関わるソフトウェア。分からなければ空。"""
        path = name.replace("\\", "/").lower()
        base = PurePosixPath(path).name
        found = {c["id"] for c in self.table["components"]
                 if any(fnmatch.fnmatch(n, p.lower()) for p in c["files"] for n in (base, path))}
        if base == ".tld_set_snapshot":
            found.add(PSL)
        if path == VERSION_FILE:
            return {APP}
        if not src or src == "-":   # 名前空間パッケージなど、ファイルの無いもの
            return found | {"python"}
        key = _key(src)
        if key in self.owner:
            found.add(self.owner[key])
        elif key.startswith(_key(ROOT / "services")) and not key.startswith(self.work_dir):
            found.add(APP)
        elif key.startswith((self.work_dir, self.python)) and "site-packages" not in key:
            found.add("python")   # 作業フォルダのものは、標準の部品をまとめた base_library.zip
        return found

    def refused(self, name: str) -> bool:
        """組み込まないと決めたものか。"""
        path = name.replace("\\", "/").lower()
        return any(fnmatch.fnmatch(path, p.lower()) for p in self.table["refused"]["files"])

    # ---- ライセンス文 -----------------------------------------------------
    def component(self, cid: str, snapshot: str = "") -> Component:
        entry = next((c for c in self.table["components"] if c["id"] == cid), None)
        if entry:
            return Component(cid, entry["name"], entry["version"], entry["license"],
                             entry["source"], {t: _read(TEXTS / t) for t in entry["texts"]})
        if cid == "python":
            return self._python()
        if cid == APP:
            return Component(APP, "ytdlp Server", "", "0BSD",
                             "https://github.com/nekono-dev/ytdlpServer",
                             {"LICENSE": _read(ROOT / "LICENSE")})
        if cid == PSL:
            return self._suffix_list(snapshot)
        return self._package(cid)

    def _python(self) -> Component:
        version = sys.version.split()[0]
        name = Path(sys.base_prefix) / "LICENSE.txt"
        texts = {"incorporated-software.txt": _read(TEXTS / "python-incorporated-software.txt")}
        if name.is_file():
            texts["LICENSE.txt"] = _read(name)
        return Component("python", "Python", version, "PSF-2.0",
                         f"https://www.python.org/downloads/source/ (v{version})", texts)

    @staticmethod
    def _suffix_list(snapshot: str) -> Component:
        head = _read(Path(snapshot))[:2000] if snapshot else ""
        version = re.search(r"VERSION: (\S+)", head)
        commit = re.search(r"COMMIT: (\w+)", head)
        source = (f"https://github.com/publicsuffix/list/tree/{commit.group(1)}"
                  if commit else "")
        return Component(PSL, "Public Suffix List", version.group(1) if version else "",
                         "MPL-2.0", source, {"mpl-2.0.txt": _read(TEXTS / "mpl-2.0.txt")})

    def _package(self, cid: str) -> Component:
        dist = self.dists[cid]
        meta, version = dist.metadata, dist.version
        texts: dict[str, str] = {}
        for f in dist.files or ():
            if ".dist-info/" in f.as_posix() and LICENSE_NAME.search(f.name):
                inner = f.as_posix().split(".dist-info/", 1)[1].removeprefix("licenses/")
                texts[inner.replace("/", "-")] = _read(Path(dist.locate_file(f)))
        extra = self.table["python_packages"].get(cid, {})
        for t in extra.get("extra_texts", ()):
            texts[t] = _read(TEXTS / t)
        kinds = [c.rsplit(" :: ", 1)[-1] for c in meta.get_all("Classifier") or ()
                 if c.startswith("License ::")]
        kind = (extra.get("license") or meta.get("License-Expression") or ", ".join(kinds)
                or (meta.get("License") or "").strip().split("\n")[0][:60])
        source = extra.get("source", "https://pypi.org/project/{name}/{version}/")
        return Component(cid, meta["Name"], version, kind,
                         source.format(name=meta["Name"], version=version), texts)


def check_versions(table: dict) -> list[str]:
    """手で置いた本文の版が、実際に組み込む Python のものと合っているか。"""
    import pyexpat
    import sqlite3
    import ssl
    import tkinter
    import unicodedata
    import zlib
    from decimal import __libmpdec_version__ as mpdec

    tcl = tkinter.Tcl().eval("info patchlevel")   # Tk は、Tcl と同じ版がそろえて出る
    actual = {"tcl": tcl, "tk": tcl, "unicode-data": unicodedata.unidata_version,
              "openssl": ssl.OPENSSL_VERSION.split()[1], "sqlite": sqlite3.sqlite_version,
              "zlib": zlib.ZLIB_RUNTIME_VERSION, "libmpdec": mpdec,
              "expat": pyexpat.EXPAT_VERSION.removeprefix("expat_")}
    python = sys.version.split()[0]
    errors = [] if python == table["python"] else [
        f"Python {python} は、licenses/bundled.json の {table['python']} と違います"]
    errors += [f"{c['name']} {actual[c['id']]} は、licenses/bundled.json の {c['version']} と違います"
               for c in table["components"]
               if c["id"] in actual and actual[c["id"]] != c["version"]]
    return errors


def problems(c: Component) -> list[str]:
    """1 つのソフトウェアの、足りないもの。"""
    errors = []
    if not any(len(t.strip()) >= MIN_TEXT for t in c.texts.values()):
        errors.append(f"{c.name}: ライセンス文がありません")
    kind, body = c.license.upper(), "\n".join(c.texts.values())
    errors += [f"{c.name}: {k} のライセンスの本文がありません"
               for k, mark in BODY_MARKS.items() if k in kind and mark not in body]
    if not c.license:
        errors.append(f"{c.name}: ライセンスの種類が分かりません")
    if not c.source and any(k in c.license.upper() for k in NEEDS_SOURCE):
        errors.append(f"{c.name}: ソースの入手先がありません")
    return errors


def collect(inventory: dict, dist_files: list[str], resolver: Resolver) -> list[Component]:
    """組み込まれたソフトウェアの一覧。足りないものがあれば LicenseError。

    dist_files は、出来上がったフォルダの全ファイル(_internal からの相対パス。exe は除く)。
    """
    errors: list[str] = []
    ids: set[str] = {"python", APP, *ALWAYS} | {
        c["id"] for c in resolver.table["components"] if c.get("always")}
    snapshot = ""
    for name, src in [*inventory["inside"], *inventory["files"]]:
        owners = resolver.owners(name, src)
        if resolver.refused(name):
            errors.append(f"組み込まないと決めたものです: {name}")
        if not owners:
            errors.append(f"どのソフトウェアのものか分かりません: {name} ({src})")
        if PSL in owners:
            snapshot = src
        ids |= owners
    known = {n.replace("\\", "/").lower() for n, _ in inventory["files"]}
    errors += [f"一覧に無いファイルがあります: {f}" for f in dist_files if f.lower() not in known]
    components = [resolver.component(i, snapshot) for i in sorted(ids)]
    for c in components:
        errors += problems(c)
    if errors:
        raise LicenseError("\n".join(errors))
    return components


def write(components: list[Component], out: Path) -> None:
    """licenses/<ソフトウェア>/ に本文を、その上に目次を書く。"""
    shutil.rmtree(out / "licenses", ignore_errors=True)
    lines = [
        "# 組み込まれているソフトウェアとライセンス", "",
        "この配布物には、次のソフトウェアが含まれます。著作権表示とライセンスの本文は、"
        "`licenses/` の各フォルダにあります。",
        "Microsoft Visual C++ Runtime には、`licenses/microsoft-runtime/` の利用条件が適用されます。", "",
        "This distribution contains the software listed below. The copyright notices and full "
        "license texts are in the folders under `licenses/`.", "",
        "| Name | Version | License | Source | Texts |", "| --- | --- | --- | --- | --- |"]
    if any(c.id == "pystray" for c in components):
        lines[4:4] = ["通知領域の表示に pystray を使っています。pystray には GNU LGPL v3 が適用されます。"
                      "`_internal/pystray/` にソースのまま入っていて、差し替えられます。",
                      "This application uses pystray, which is covered by the GNU LGPL v3. "
                      "Its source is in `_internal/pystray/` and can be replaced."]
    if any(c.id == "pillow" for c in components):   # libjpeg-turbo のライセンスが、この文を求める
        lines[4:4] = ["This software is based in part on the work of the Independent JPEG Group."]
    for c in components:
        folder = out / "licenses" / c.id
        folder.mkdir(parents=True)
        for name, text in c.texts.items():
            (folder / name).write_text(text, encoding="utf-8", newline="\n")
        links = " ".join(f"[{n}](licenses/{c.id}/{n})" for n in sorted(c.texts))
        lines.append(f"| {c.name} | {c.version or '-'} | {c.license} | {c.source} | {links} |")
    (out / NOTICES).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def verify(names: list[str], read: object, components: list[Component]) -> None:
    """出来上がった zip に、すべての本文が入っているか。read は名前から中身を返す関数。"""
    present = set(names)
    notices = read(NOTICES).decode("utf-8") if NOTICES in present else ""
    errors = [] if notices else [f"{NOTICES} がありません"]
    for c in components:
        if f"| {c.name} |" not in notices:
            errors.append(f"{c.name}: 目次にありません")
        for t, body in c.texts.items():
            path = f"licenses/{c.id}/{t}"
            if path not in present or read(path).decode("utf-8") != body.replace("\r\n", "\n"):
                errors.append(f"{c.name}: {path} がないか、内容が違います")
    if errors:
        raise LicenseError("\n".join(errors))
