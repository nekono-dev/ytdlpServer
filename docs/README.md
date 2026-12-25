# 文書の目次

| 文書                                 | 読む人           | 内容                                                       |
| ------------------------------------ | ---------------- | ---------------------------------------------------------- |
| [使い方](manual/README.md)           | 利用者・運用者   | 導入、ダウンロード、ログイン、API、設定、困ったとき |
| [アーキテクチャ](architecture.md)    | 開発者           | 構成要素と役割、処理の流れ、データの置き場、設計の理由     |
| [開発ガイド](development.md)         | 開発者           | ディレクトリ構成、開発環境、テスト、変更の進め方           |
| [ランディングページ](landing.md)     | 開発者           | 紹介ページの直し方と公開                                   |
| [ブランチ運用](branch-rule_ja.md)    | 開発者           | ブランチの種類と作業の流れ（自動生成。直接編集しない）     |
| [ライセンス](license_ja.md)          | 利用者・開発者   | BSD Zero Clause License の参考訳                           |

## 書く場所の決まり

- 利用者の操作や設定に関わることは `manual/`、仕組みと理由は `architecture.md`、開発の手順は `development.md` に書く。
- 動作・設定・構成を変えるときは、同じ変更の中で該当する文書も直す。
- 直下の `LICENSE` は、GitHub が種類を認識できるよう、雛形の文面と並びのままにする。`LICENSE-jp` のような似た名前のファイルも直下に置かない（置くと「Other」と表示される）。
- 直下の [README.md](../README.md) は概要だけにし、詳細はここへ書く。
- 英語版があるのは、直下の README（[README_en.md](../README_en.md)）、[導入](manual/install.md)（[install_en.md](manual/install_en.md)）、[画面で操作する](manual/webui.md)（[webui_en.md](manual/webui_en.md)）だけ。日本語版を直したら、英語版も直す。
