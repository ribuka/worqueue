# エージェントから使う

エージェント（Claude Code・Codex・GitHub Copilot）に、スキル `worqueue`（[skills/worqueue/SKILL.md](../skills/worqueue/SKILL.md)）を読ませる手順です。

- エージェントは、CLI `wq` を `--json` 付きで実行してタスクを読み書きします。使い方はスキルに書いてあります。
- エージェントはこのリポジトリ（メインのチェックアウトか worktree）で起動します。

## スキルを読ませる

ユーザーのスキルのフォルダから、リンク（ジャンクション）を張ります。1 回だけ、PowerShell で実行します。

```powershell
# <メインのチェックアウト> を、このリポジトリをクローンしたフォルダに置き換える
$skill = "<メインのチェックアウト>\skills\worqueue"
# Claude Code
New-Item -ItemType Junction -Path "$HOME\.claude\skills\worqueue" -Target $skill
# Codex・GitHub Copilot（Copilot は ~/.agents/skills も読むので、~/.copilot/skills には張らなくてよい）
New-Item -ItemType Junction -Path "$HOME\.agents\skills\worqueue" -Target $skill
```

- リンク先は worktree ではなく、メインのチェックアウトにします（worktree は消えることがあるため）。
- ジャンクションは管理者の権限なしで作れます。
- この置き方にした理由は、[仕様](spec.md)の「エージェント向けのスキル」にあります。
