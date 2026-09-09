# Server development and GitHub workflow

The canonical working directory is `/opt/llm-manager` on the Ubuntu server.
Make code changes and run relevant checks there, then commit and push explicitly.
Do not run automatic background commits, force-push, or stage all runtime files.

## Repository

- GitHub: https://github.com/YYvue123/LLM-manager
- Branch: `main`; use `git log -1 --oneline` for the current deployed revision.
- Git metadata: `/data/HxProject/git/llm-manager.git`; `/opt/llm-manager/.git` points there to save root disk space.
- Fetch and push both use the repository-specific SSH deploy key (host alias `github-llm-manager`). HTTPS fetch required interactive credentials, so both directions now use the verified deploy key.
- Deploy key and SSH configuration live outside this repository under `/data/HxProject/.ssh/`.
- The `yunhao` account belongs to the existing `llm` group; reconnect to refresh group membership.

The server's four outdated deployment/documentation files were backed up to
`/data/HxProject/backups/llm-manager-before-git-20260908.tar.gz` before updating
them to the upstream baseline. Application data, .env, installed dependencies,
and running services were preserved.

## Network

Direct SSH to `ssh.github.com:443` was verified on 2026-09-09. The repository now overrides the stale proxy command with `ProxyCommand=none`; fetch/push use the existing deploy key and strict host-key checking. No Windows proxy tunnel is required for the verified connection.

If connectivity changes, verify the server network first; do not assume the old loopback proxy ports are listening. Credentials remain outside Git.

## Daily workflow

```bash
cd /opt/llm-manager
git status --short
git fetch origin
git pull --ff-only
# Edit on this server; run checks appropriate to the changes.
git diff --check
git add path/to/explicitly-reviewed-file
git commit -m "Describe the concrete change"
git push origin main
```

If local work or upstream divergence exists, inspect and reconcile it first.
Use `codex/` branches for changes needing separate review. Pushing does not
restart the running app. Use `sudo bash deploy/update.sh --skip-apt` for fetch-and-deploy, or `sudo bash deploy/deploy.sh --update --skip-apt` to deploy already checked-out code. See [deployment instructions](deployment-ubuntu.md).

Keep `.env`, databases and sidecars, checkpoints, logs, and new uploads out of
commits. Some historical upload fixtures are already tracked upstream; ignore
rules do not untrack those files, so inspect staged paths rather than using
`git add .`. Follow `AGENTS.md` for permission-related changes.

## Fresh TinyLLaVA installation

- Source: `/data/HxProject/TinyLLaVA_Factory`
- Conda environment: `/data/HxProject/envs/tinyllava_factory`
- Installation logs: `/data/HxProject/setup-logs/`
- Cache and temporary files: `/data/HxProject/cache/`, `/data/HxProject/tmp/`
- The older training environment and existing inference environment are preserved.

Installation validation and exact dependency versions are recorded in `training/tinyllava/`.
The server now runs the P1 real training worker; see `docs/tinyllava-p1-operations.md`
for supported configurations, deployment and acceptance results. Historical simulator
tasks remain marked separately.
