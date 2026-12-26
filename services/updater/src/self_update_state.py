"""更新の進み具合の記録。`.git/ytdlp-updater/state.json` に置く。書くのは実行役だけ。

  deployed           動かしているコミット
  run                更新の途中の記録。終わると消える。残ったまま実行役がいなければ、途中で止まっている
  interrupted        途中で止まった回数 {更新の対象: 回数}
  failed_commit      失敗したコミット
  failed_images      失敗した外部のイメージ {サービス: イメージの ID}
  images_checked_at  外部のイメージを最後に確かめた時刻
  last               最後の結果の文
"""
from __future__ import annotations

import json
from pathlib import Path


class State:
    def __init__(self, repo_dir: str | Path) -> None:
        self.dir = Path(repo_dir) / ".git" / "ytdlp-updater"
        self.path = self.dir / "state.json"
        self.data: dict = {}
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as e:
            print("WARNING: 更新の記録を読めないため、初回として扱います:", e)
            data = {}
        self.data = data if isinstance(data, dict) else {}

    def save(self, **changes: object) -> None:
        """changes を反映して書く。値が None の項目は消す。"""
        for key, value in changes.items():
            if value is None:
                self.data.pop(key, None)
            else:
                self.data[key] = value
        self.dir.mkdir(mode=0o700, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def step(self, **changes: object) -> None:
        """途中の記録 (run) の一部を変える。"""
        self.save(run={**self.data["run"], **changes})
