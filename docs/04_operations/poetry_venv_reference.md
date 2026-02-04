# Poetry + Virtualenv Reference (Devaccess / SentinelWAF)

This document defines the standard way Python environments are managed
on devaccess and related SentinelWAF systems.

Goals:

- Always use an in-project virtual environment: ./.venv
- Avoid global Python packages
- Ensure reproducibility
- Eliminate “wrong Python” problems
- Support both scripted and interactive work

============================================================

## 0) Install Poetry (one-time per machine)

Install using the official installer:

```bash
curl -sSL https://install.python-poetry.org | python3 -
```

Ensure Poetry is on PATH:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

(Optional: add to ~/.bashrc)

Verify:

```bash
poetry --version
```

============================================================

## 1) Force in-project virtualenvs (one-time)

Run once:

```bash
poetry config virtualenvs.in-project true
```

============================================================

## 2) Initialize environment (per repository)

```bash
cd <repo-root>
poetry env use python3
poetry install
```

============================================================

## 3) Standard command execution

```bash
poetry run <command>
```

============================================================

## 4) Interactive shell

```bash
poetry shell
```

============================================================

## 5) Reset environment

```bash
poetry env remove <env>
rm -rf .venv
poetry install
```

============================================================

Last updated: 2026
