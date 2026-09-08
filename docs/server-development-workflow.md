# Server development and GitHub workflow

The canonical working directory is `/opt/llm-manager` on the Ubuntu server.
Make code changes and run relevant checks there, then commit and push explicitly.
Do not run automatic background commits, force-push, or stage all runtime files.

## Repository

- GitHub: https://github.com/YYvue123/LLM-manager
- Current baseline: `1de8811` on `main` (2026-09-08).
- Git metadata: `/data/HxProject/git/llm-manager.git`; `/opt/llm-manager/.git` points there to save root disk space.
- Fetch and push both use the repository-specific SSH deploy key (host alias `github-llm-manager`). HTTPS fetch required interactive credentials, so both directions now use the verified deploy key.
- Deploy key and SSH configuration live outside this repository under `/data/HxProject/.ssh/`.
- The `yunhao` account belongs to the existing `llm` group; reconnect to refresh group membership.

The server's four outdated deployment/documentation files were backed up to
`/data/HxProject/backups/llm-manager-before-git-20260908.tar.gz` before updating
them to the upstream baseline. Application data, .env, installed dependencies,
and running services were preserved.

## Network

This server currently cannot connect directly to GitHub. Its repository proxy
uses a loopback-only SSH reverse tunnel to the Windows machine's existing proxy.
Keep this command running on Windows while fetching/pushing:

```powershell
ssh -o ExitOnForwardFailure=yes -R 127.0.0.1:17897:127.0.0.1:7897 yunhao@192.168.31.10
```

The local proxy must be listening on `127.0.0.1:7897`. The tunnel is session-bound;
if it closes, reconnect it before syncing. Do not open the proxy to the LAN.
A future server-side network configuration can replace this dependency.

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
restart the running app; deploy/restart separately when the change requires it.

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
