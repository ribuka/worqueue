# Worqueue

Worqueue（ワーキュー）は、プレイングマネージャー向けの、優先順位の可視化とタスク管理を統合したアプリです。自分の実装の仕事と、チームに振った仕事を 1 か所で俯瞰し、次に何をするかを決めます。

開発中です。仕様は [docs/spec.md](docs/spec.md) を参照してください。

## Web UI を開く

```sh
uv run wq serve
```

`http://127.0.0.1:8765/` でサーバーが立ち、ブラウザが開きます。Ctrl+C で止まります。

同じ `data/` の Worqueue がそのポートでもう動いていれば、サーバーは立てずに、その画面をブラウザで開いてすぐ終わります（何回起動してもよい）。別の `data/` の Worqueue が動いていればエラーで終わります。

- `--port <番号>`：ポートを変えます。
- `--no-browser`：ブラウザを開きません。

既定のポートは `8765` です。引数なしで変えるには、リポジトリ直下の `config/settings.toml`（追跡する）か `config/settings.local.toml`（追跡しない。手元だけの値）に書きます。`settings.local.toml` は `settings.toml` をキーごとに上書きし、`--port` はどちらも上書きします。

```toml
[serve]
port = 8800
```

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

- クローンしたら 1 回、`git config core.hooksPath .githooks` を実行します。`git worktree add` で作った worktree の `data/` が、メインのチェックアウトの `data/` へのジャンクションに、`config/settings.local.toml` がメインのチェックアウトの `config/settings.local.toml` へのシンボリックリンクになります（メインにまだファイルが無くても作ります）。
  - ファイルへのシンボリックリンクには、Windows の開発者モードか管理者の権限が要ります。作れないときは警告が出るだけで、チェックアウトは続きます。
  - hook を有効にする前からある worktree では、その worktree で `pwsh -NoProfile -File .githooks/_link-main.ps1` を実行します。
- worktree で新しいコードの画面を試すときは、`wq serve --port <別の番号>` にします。メインのサーバーが動いていると、同じ `data/` なのでメインの画面が開くためです。
