# 開発の準備

Worqueue を git でクローンして開発するときの準備と、worktree で試すときの注意です。

## hook を有効にする

```sh
# クローンごとに 1 回、メインのチェックアウトで実行する（すべての worktree に効く）
git config core.hooksPath "$(git rev-parse --show-toplevel)/.githooks"
```

- 絶対パスで設定します。相対パスだと、外部の PR を worktree にチェックアウトしただけで、PR が書き換えた hook が動くためです。メインのチェックアウトには、外部の PR をチェックアウトしません。
- 以前の手順で相対パス（`.githooks`）を設定したクローンでも、上のコマンドをもう一度実行します。
- 有効にすると、`git worktree add` で作った worktree で次の 2 つがメインのチェックアウトへのリンクになります。
  - `data/`：ジャンクション
  - `config/settings.local.toml`：シンボリックリンク（メインにまだファイルが無くても作る）
- ファイルへのシンボリックリンクには、Windows の開発者モードか管理者の権限が要ります。作れないときは警告が出るだけで、チェックアウトは続きます。
- hook を有効にする前からある worktree では、その worktree で次を実行します。

```sh
# worktree の中で実行する。スクリプトは、メインのチェックアウトにあるものを使う
pwsh -NoProfile -File "$(git rev-parse --path-format=absolute --git-common-dir)/../.githooks/_link-main.ps1"
```

- 仕組みと確かめたことは、[仕様](spec.md)の「worktree の `data/` と `config/settings.local.toml`」にあります。

## worktree で試す

- worktree で新しいコードの画面を試すときは、メインと別のポートで立てます。

```sh
uv run wq serve --port <別の番号>
```

- 理由：メインのサーバーが動いていると、worktree の `data/` は同じ場所なので、メインの（古いコードの）画面が開くため（[仕様](spec.md)の「`wq serve`」）。
- テストや実験では本物の `data/` に書かず、環境変数 `WORQUEUE_DATA` に一時ディレクトリを渡します。
