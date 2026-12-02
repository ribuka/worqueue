# Worqueue

Worqueue（ワーキュー）は、プレイングマネージャー向けのタスク管理アプリです。自分の実装の仕事とチームに振った仕事を 1 つのキューに並べ、次に何をするかを決めます。CLI（エージェント向けに JSON も出す）で操作し、手元の Web UI で見ます。

## Quickstart

```sh
git clone https://github.com/ribuka/worqueue.git
cd worqueue
# タスクを足す（初回は uv が依存を入れる。データはリポジトリ直下の data/ に置かれる）
uv run wq add "API の設計をレビューする" --kind manage
# キューを見る
uv run wq list
# Web UI を開く（http://127.0.0.1:8765/ 。Ctrl+C で止まる）
uv run wq serve
```

## Docs

- [エージェントから使う](docs/agent-skill.md)：Claude Code・Codex・GitHub Copilot にスキル `worqueue` を読ませる手順
- [開発の準備](docs/development.md)：クローンした後の hook の設定、worktree で試すときの注意
- [仕様](docs/spec.md)：設計判断とその理由、確かめた事実。コマンドの引数と JSON、設定のキーと既定値（「設定」「アプリの設定」）、`wq serve` の動き
