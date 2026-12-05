---
name: worqueue
description: Read and update the user's task queue in Worqueue (ワーキュー) with the `wq` CLI - show the queue and reorder suggestions, add, edit, reorder, log, and close tasks, keep notes of meetings and emails, and manage labels and buckets. Use when the user asks about their own tasks, priorities, or the work they handed to team members, or wants to keep or find a note, e.g. "次なにやる？", "キューを見せて", "タスクに追加して", "これ佐藤さんに振った", "42 を完了にして", "並びを見直して", "今日の定例をメモして".
---

# Worqueue

Worqueue is the user's task manager. The user is a player-manager: one queue
holds both their own work and the work they handed to team members.

- The order of the queue is the priority. Worqueue never reorders by itself;
  `wq suggest` only points out tasks that may deserve a higher place.
- Each task has a kind (`manage` or `implement`), an assignee (`me` is the
  user; anything else is a team member's name), a status, an optional bucket,
  an optional due date, dependencies, labels, links, a body, and a history.
- A bucket is a group that splits tasks without overlap (by customer, project,
  team, ...: the user decides). A task has at most one; labels are separate and
  a task has any number of them.
- Open statuses are `todo`, `doing`, `waiting` (waiting for someone's reply or
  another task). Closed statuses are `done` and `canceled`. Only open tasks are
  in the queue.
- A note (メモ) is a one-off record, often of a meeting or an email, apart
  from the tasks: it is never in the queue. It has a title, a date (the day of
  the meeting or email), people, an optional bucket, labels, related tasks,
  links, a body, and an archived flag. Notes are numbered apart from tasks
  (`メモ 12` is not task 12). Only a note holds its relations; a task, label,
  or bucket finds its notes by reading them.

The full decisions (with reasons) are in `docs/spec.md`. This skill covers what
you need to operate the CLI; read the spec section of a command when you need a
detail not written here.

## Running the CLI

- Run from the Worqueue repository (the main checkout or a worktree):
  `uv run wq <command> ... --json`. This skill is installed for every
  session, but `wq` is only available there; if the current directory is not
  the Worqueue repository, tell the user instead of searching for it.
- Always pass `--json` and parse stdout. Every command supports it.
- Exit codes: `0` success; `1` error, with `{"error": "<message>"}` on stderr;
  `2` wrong arguments, with argparse's text on stderr.
- Every write is committed to the `data/` git repository automatically, one
  commit per command. Do NOT edit files under `data/` by hand and do NOT run git
  in `data/`; go through `wq` so the history and commits stay consistent.
- This skill is for operating the user's real queue at their request. When you
  are developing or testing Worqueue itself, never run `wq` against the real
  data: set `WORQUEUE_DATA` to a temporary directory.

## Reading

| Command | Output (`--json`) |
| --- | --- |
| `wq list` | `{"tasks": [<task>...]}` in queue order |
| `wq list --state closed` | closed tasks, newest ID first, `position` is `null` |
| `wq list --label <name> --assignee <name> --bucket <name> --kind <kind> --status <status> --search <text>` | filters, combined with AND; `--label` repeatable; `--bucket None` matches tasks without a bucket; `--search` matches the title, case-insensitive |
| `wq show <ID>` | `{"task": <task + "markdown">, "notes": [{"id", "title", "date", "archived"}...]}`; `markdown` holds the body and the `## 履歴` (history) section as written; `notes` are the notes relating to the task (archived ones too), newest date first |
| `wq suggest` | `{"suggestions": [{"task": <task>, "reasons": [...]}]}` |
| `wq label list` / `wq label show <name>` | labels with their task count (`count`), note count (`note_count`), color, and links; a name only a note has is a label too |
| `wq bucket list` | `{"buckets": [{"name": <name>, "count": <tasks>, "note_count": <notes>, "links": [{"url", "title"}...]}...]}`, closed tasks and archived notes counted too, by name; a name with links only (no task or note) is a bucket too |
| `wq bucket show <name>` | `{"bucket": {"name", "count", "note_count", "links"}}`; a name nowhere has counts of 0 and no links. Task and note JSON do not carry the bucket's links: read them here |
| `wq note list` | `{"notes": [<note>...]}`, newest `date` first (then larger ID); archived notes are left out unless `--state archived` or `--state all` |
| `wq note list --person <name> --bucket <name> --label <name> --search <text>` | filters, combined with AND; `--person` and `--label` repeatable; `--bucket None` matches notes without a bucket; `--search` matches the title and the body, case-insensitive |
| `wq note show <ID>` | `{"note": <note + "body">}` |

A task in JSON:

```json
{
  "id": 42,
  "position": 2,
  "title": "API の設計をレビューする",
  "status": "waiting",
  "kind": "manage",
  "assignee": "佐藤",
  "bucket": "案件X",
  "due": "2026-11-27",
  "depends_on": [38],
  "labels": ["バグ", "調査"],
  "links": [{"url": "https://example.com/spec", "title": "設計書"}],
  "created": "2026-11-24T09:10:00+09:00"
}
```

- `position` is the 1-based place in the unfiltered queue, or `null` when the
  task is not in the queue. Filtering does not renumber it, so it is always the
  number `wq move --to` takes.
- `bucket` is the bucket's name, or `null` for none.
- A task's JSON has no notes; only `wq show` lists them, beside `task`.
- A note in JSON:

  ```json
  {
    "id": 12,
    "title": "案件X 定例",
    "date": "2026-12-04",
    "people": ["佐藤", "鈴木"],
    "bucket": "案件X",
    "labels": ["設計"],
    "tasks": [42, 45],
    "links": [{"url": "https://example.com/mail/1", "title": "招集メール"}],
    "archived": false,
    "created": "2026-12-04T18:00:00+09:00"
  }
  ```

  `tasks` may hold the ID of a task whose file was deleted by hand.
- Suggestion `reasons[].kind`: `due_soon` (`days_left`; negative when overdue),
  `unblocked` (all dependencies are closed), `stale` (a member's task with no
  history entry for `days` days, since `since`), `blocking` (`blocked_ids`:
  tasks higher in the queue that wait for this one).
- Images in a body (pasted in the Web UI) are written as
  `![<alt>](../images/<name>)`: the file is `images/<name>` in the data
  directory (`data/`, or `WORQUEUE_DATA`). To see an image's content, read
  that file. `wq` has no command to add images.
- A table in a body is a GFM table; each cell is one line. Write a line break
  in a cell as `<br>` (e.g. `・a<br>・b` for a list in a cell); other HTML is
  shown as text. The Web UI edits top-level tables in a dialog and writes them
  back compact (`| a | b |`, `| --- | :---: |`), without aligning widths.
- A body (and the history) may format text with these tags, each closed in
  the same paragraph, heading, or table cell and nested in order; the Web UI
  shows them formatted:

  | Write | Shown as |
  | --- | --- |
  | `<u>…</u>` | underline |
  | `<b>…</b>` | bold (as `**`; use it where `**` does not work, e.g. `<b>「重要」</b>です`) |
  | `<i>…</i>` | italic (as `*`) |
  | `<s>…</s>` | strikethrough (as `~~`) |
  | `<span style="color: #cc3336">…</span>` | text color |
  | `<span style="background-color: #ffd6d2">…</span>` | background color |

  A color must be a `light` value of `text` (text color) or `background`
  (background color) in `worqueue/web/static/palette.json` of the installed
  package; the Web UI shows its dark value in the dark scheme. Any other
  color, a tag with other attributes, a tag not closed, and any other HTML
  are shown as text.

## Writing

| Intent | Command |
| --- | --- |
| Add a task (goes to the end of the queue) | `wq add <title> --kind {manage,implement} [--assignee <name>] [--bucket <name>] [--due YYYY-MM-DD] [--depends-on <ID>]... [--label <name>]... [--link <place> [<title>]]... [--status {todo,doing,waiting}] [--body <text>]` |
| Add a task based on another one | `wq add [<title>] --from <ID> [...]` (copies the title, kind, assignee, bucket, due date, dependencies, labels, links, and body; a repeatable option replaces that field; `--no-bucket` and `--no-due` drop the bucket and the due date. The status is `--status`, default `todo`, not the source's; the ID, `created`, and the history are new) |
| Add a task from a note | `wq add <title> --kind {manage,implement} --note <ID> [...]` (copies only the note's bucket and labels; `--bucket`, `--no-bucket`, or `--label` override them. The task's ID is added to the note's `tasks`; the history says `作成（メモ <ID> をもとに）`. Not with `--from`) |
| Change fields | `wq edit <ID> [--title] [--status {todo,doing,waiting}] [--kind] [--assignee] [--bucket <name> \| --no-bucket] [--due \| --no-due] [--add-label/--remove-label/--clear-labels] [--add-depends-on/--remove-depends-on/--clear-depends-on] [--add-link/--remove-link/--clear-links] [--body] [--reason <why>]` |
| Reorder | `wq move <ID> (--to <N> \| --top \| --bottom \| --before <ID2> \| --after <ID2>) [--reason <why>]` |
| Write progress or a decision to the history | `wq log <ID> <one line>` |
| Close | `wq close <ID> [--as {done,canceled}] [--reason <why>]` (default `done`) |
| Reopen a closed task | `wq edit <ID> --status todo` (returns to the end of the queue) |
| Label links and color | `wq label edit <name> [--add-link ...] [--remove-link ...] [--color #rrggbb \| --no-color]` |
| Rename or merge a label on every task and note | `wq label rename <old> <new> [--merge]` (`{"label": {...}, "tasks": [<ID>...], "notes": [<note ID>...]}`) |
| Remove a label from every task and note | `wq label delete <name> --yes` (`{"name", "tasks": [<ID>...], "notes": [<note ID>...]}`) |
| Bucket links | `wq bucket edit <name> [--add-link <place> [<title>]]... [--remove-link <place>]... [--clear-links]` (`{"bucket": {"name", "count", "note_count", "links"}, "changed": true\|false}`; the bucket needs no task) |
| Rename or merge a bucket on every task and note (its links move too) | `wq bucket rename <old> <new> [--merge]` (`{"bucket": {"name", "count", "note_count", "links"}, "tasks": [<ID>...], "notes": [<note ID>...]}`) |
| Add a note | `wq note add [<title>] [--date YYYY-MM-DD] [--person <name>]... [--bucket <name>] [--label <name>]... [--task <ID>]... [--link <place> [<title>]]... [--body <text>]` (`{"note": <note>}`; the title defaults to the time of writing, e.g. `2026-12-04T18:00:00`, the date to today) |
| Change a note | `wq note edit <ID> [--title] [--date] [--add-person/--remove-person/--clear-people] [--bucket <name> \| --no-bucket] [--add-label/--remove-label/--clear-labels] [--add-task/--remove-task/--clear-tasks] [--add-link/--remove-link/--clear-links] [--body] [--archive \| --unarchive]` (`{"note": <note>, "changed": [<field>...]}`) |
| Delete a note | `wq note delete <ID> --yes` (`{"id": <ID>}`) |

- `--kind` is required for `wq add` (without `--from`). `manage` is managing
  work (deciding, reviewing, coordinating, following up on handed-off work);
  `implement` is hands-on work. The ratio between the two is shown to the user,
  so do not guess when it is unclear: ask.
- A bucket name is free text, but not empty, not with `,` or a newline, and not
  exactly `.`, `..`, or `None` (`None` means no bucket in filters). Reuse the
  names already in `wq bucket list`.
- A person's name in a note is free text, but not empty and not with `,` or a
  newline. Use the same name as the task's assignee (e.g. `佐藤`) so the user
  can find both.
- Relate a note to tasks from the note's side (`wq note add --task`,
  `wq note edit --add-task`); there is no option on the task's side. Archiving
  a note only hides it from `wq note list`; its relations stay.
- `--assignee` defaults to `me`. Use the member's name as the user writes it
  (e.g. `佐藤`), and keep it consistent with the names already in the queue.
- The add/remove options of `wq edit` change only what you name; you do not
  need to read the current lists first. Several fields change in one command,
  one commit, and one history line.
- Titles, reasons, and `wq log` contents are one line (no newlines). Only
  `--body` may span lines, and it replaces the whole body.
- `wq move` and `wq edit` that change nothing write nothing (exit code 0).

## Opening the Web UI

- `wq serve --json [--port <N>] [--no-browser]` prints
  `{"url": "http://127.0.0.1:<port>/", "started": <bool>}` and opens the
  browser unless `--no-browser`. The default port is `[serve] port` of
  `config/settings.local.toml` or `config/settings.toml`, else `8765`.
- `started: true`: it started the server and keeps running until Ctrl+C, so
  run it in the background; stop it when you are done only if you started it.
- `started: false`: a Worqueue of the same `data/` was already serving on that
  port; it only opened the URL and exited with `0`. Do not stop that server.
- Exit `1` when a Worqueue of another `data/` serves on the port, when a
  settings file is invalid, or when another program holds the port.

## How to work with the user

- The priority judgment is the user's. Do not reorder, close, cancel, or
  reassign on your own judgment. When `wq suggest` or your reading of the
  queue says something should change, propose it, and run the command after
  the user agrees.
- When the user gives a reason ("先方の返事待ちだから下げて"), pass it as
  `--reason` so it is kept in the task's history. Write progress and decisions
  the user tells you about with `wq log`.
- Turn relative dates ("金曜まで", "来週頭") into `YYYY-MM-DD` from today's
  date, and say which date you used.
- `wq label delete`, `wq label rename --merge`, and `wq bucket rename --merge`
  change every task and note with that label or bucket, and a merge cannot be
  split again. `wq note delete --yes` removes the note for good. Confirm with
  the user before running them.
- After a write, report what changed in a short line (ID, title, and the
  change). When showing the queue, keep the queue order and include position,
  ID, status, assignee, due date, and title.
