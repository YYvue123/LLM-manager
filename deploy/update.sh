#!/usr/bin/env bash
# Fetch the current Git branch safely, then deploy it. ZIP installs require REPO_URL.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
if [[ ! -e "$ROOT/.git" && -f "$ROOT/deploy-settings.json" ]]; then
    SOURCE="$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("SOURCE_DIR", ""))' "$ROOT/deploy-settings.json")"
    if [[ -n "$SOURCE" && -e "$SOURCE/.git" ]]; then ROOT="$SOURCE"; fi
fi
OWNER="${SUDO_USER:-$(id -un)}"
git_user() { if [[ $(id -u) == 0 && "$OWNER" != root ]]; then sudo -u "$OWNER" -H git "$@"; else git "$@"; fi; }
if [[ -e "$ROOT/.git" ]]; then
    [[ -z "$(git_user -C "$ROOT" status --porcelain --untracked-files=no)" ]] || {
        echo 'Tracked files have local changes; commit or reconcile them before updating.' >&2; exit 1;
    }
    git_user -C "$ROOT" pull --ff-only
else
    [[ -n "${REPO_URL:-}" ]] || { echo 'ZIP installation: specify REPO_URL (Git URL accessible to your SSH/login account).' >&2; exit 1; }
    STAGE="$(mktemp -d "${TMPDIR:-/var/tmp}/llm-update.XXXXXX")"
    if [[ $(id -u) == 0 ]]; then chown "$OWNER" "$STAGE"; fi
    git_user clone --depth 1 --branch "${BRANCH:-main}" "$REPO_URL" "$STAGE/source"
    ROOT="$STAGE/source"
    # Keep downloaded source for diagnostics; no broad recursive cleanup.
    echo "Downloaded source: $ROOT"
fi
exec bash "$ROOT/deploy/deploy.sh" --update "$@"
