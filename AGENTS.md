# instructions

- A repository for Worqueue (ワーキュー): a task manager for a player-manager that shows priorities across their own work and the work they hand to the team. Operated through a CLI (with JSON output for agents) and viewed in a local web UI.
- ALWAYS respond in Japanese.
- [docs/spec.md](docs/spec.md) holds design decisions (with their reasons) and verified facts. Read the relevant sections before changing code.
  - When you are making a change on a branch and a decision is made or a fact is verified (including measurement results), update `docs/spec.md` in the same change.
  - For investigation, questions, or review requests, NEVER edit `docs/spec.md`. Report findings in your reply (or an Issue comment) instead.
- This repository is in development (0.x); backward compatibility is NOT required.
  - NEVER add or keep compatibility layers, deprecated aliases, or re-exports for old import paths.
  - Exception: once the CLI's JSON output is decided in `docs/spec.md`, agents rely on it. Change it only together with `docs/spec.md`.
- [skills/worqueue/SKILL.md](skills/worqueue/SKILL.md) is the skill that tells agents how to operate the CLI. When you change a command, an option, or the JSON output, update it in the same change.
- Coding rules for every language (read before writing or changing code, tests included): [.agents/docs/coding.md](.agents/docs/coding.md)
- Writing READMEs and docs (read before editing any README.md, a file under docs/, AGENTS.md, or a file under .agents/docs/): [.agents/docs/docs.md](.agents/docs/docs.md)
- Choose the package for new code from "パッケージ構成" in `docs/spec.md`. `store` NEVER imports `cli`; `tests/test_layers.py` checks this direction.

## Working tree

- NEVER edit, create, or delete tracked files on the local `main` branch unless the user explicitly asks for that edit on `main`.
  - Investigation-only requests are read-only: no file edits at all, except scratch files under `tmp/<task-name>/`.
  - If a code or doc change seems necessary, propose it and wait for instructions, or create a branch or worktree first.
- `data/` holds the user's real task data. It is its own git repository, not tracked by this one, and in a worktree it is a junction to the main checkout's `data/` (made by `.githooks/post-checkout`; see "データの置き場所" in `docs/spec.md`).
  - NEVER write to `data/` from tests or experiments. Pass a temporary directory instead.
  - NEVER delete a worktree's `data` link with a recursive delete; it can reach the main checkout's data. Remove the link itself, or use `git worktree remove`.

## Python

- ALWAYS use `uv run -m`.
- NEVER use `python -m`.
- Python coding rules (read before writing or changing Python code): [.agents/docs/python.md](.agents/docs/python.md)
- Running pytest (read before running pytest): [.agents/docs/pytest.md](.agents/docs/pytest.md)

### Verification commands

- Run lint: `uv run -m ruff check .`
- Run type check: `uv run -m ty check`
- Run tests: `uv run -m pytest --tb=short -q -n auto`

## Github

- Commit messages (read before committing): [.agents/docs/commit.md](.agents/docs/commit.md)

## Temporary files

- Create all temporary scripts and investigation files under `tmp/<task-name>/` at the repository root (one subdirectory per task), NEVER directly in `tmp/`.
- When the task is complete, delete only the files you created, then the empty `tmp/<task-name>/` with `rmdir`. NEVER delete `tmp/` itself or other subdirectories: other agents may be using them.
