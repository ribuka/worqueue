# Worqueue

Worqueue（ワーキュー）は、プレイングマネージャー向けの、優先順位の可視化とタスク管理を統合したアプリです。自分の実装の仕事と、チームに振った仕事を 1 か所で俯瞰し、次に何をするかを決めます。

開発中です。仕様は [docs/spec.md](docs/spec.md) を参照してください。

## Web UI を開く

```sh
uv run wq serve
```

`http://127.0.0.1:8765/` でサーバーが立ち、ブラウザが開きます。Ctrl+C で止まります。

- `--port <番号>`：ポートを変えます（既定 `8765`）。
- `--no-browser`：ブラウザを開きません。

タスクのデータはリポジトリ直下の `data/` に置かれます（環境変数 `WORQUEUE_DATA` で変えられます）。

## エージェントから使う

エージェント（Claude Code・Codex）は、CLI `wq` を `--json` 付きで実行してタスクを読み書きします。使い方はスキル `worqueue`（[skills/worqueue/SKILL.md](skills/worqueue/SKILL.md)）にまとめてあります。エージェントはこのリポジトリで起動します。

スキルは、ユーザーのスキルのフォルダからリンク（ジャンクション）を張って読ませます。1 回だけ、PowerShell で張ります。

```powershell
$skill = "<メインのチェックアウト>\skills\worqueue"
New-Item -ItemType Junction -Path "$HOME\.claude\skills\worqueue" -Target $skill  # Claude Code
New-Item -ItemType Junction -Path "$HOME\.agents\skills\worqueue" -Target $skill  # Codex・GitHub Copilot
```

| エージェント | 読む場所 |
| --- | --- |
| Claude Code | `~/.claude/skills/` |
| Codex | `~/.agents/skills/` |
| GitHub Copilot（CLI・VS Code のエージェントモード） | `~/.copilot/skills/` か `~/.agents/skills/`。上の `~/.agents/skills` のリンクで読めるので、別に張らなくてよい |

- リンク先は worktree ではなくメインのチェックアウトにします（worktree は消えることがあるため）。
- ジャンクションは管理者の権限なしで作れます。

## 開発の準備

- クローンしたら 1 回、`git config core.hooksPath .githooks` を実行します。`git worktree add` で作った worktree の `data/` が、メインのチェックアウトの `data/` へのジャンクションになります。
