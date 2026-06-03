# Codex Setup

This folder contains project-local Codex assets that can be committed with the repository.

## What Is Included

- `skills/`: Codex skills converted from the Cursor Playwright agents and commands.
- `mcp.playwright-test.toml`: Reference MCP configuration for the Playwright test MCP server.
- `install.ps1`: Installs the skills into the current user's Codex home and merges the MCP server into `~/.codex/config.toml`.

## Install

From the repository root on Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .codex\install.ps1
```

Then restart Codex or open a new Codex thread so the newly installed skills and MCP server are loaded.

## Usage

After installation, ask Codex with the imported command names:

```text
pw-plan datasets
pw-generate frontend/specs/datasets.plan.md 1.1
pw-heal
pw-coverage model management
```

The MCP server uses this repository's `frontend` directory and runs:

```powershell
cmd /c "cd /d <repo>\frontend && npx playwright run-test-mcp-server"
```

