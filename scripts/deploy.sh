#!/bin/bash
# Transfer application code, audio, or tag mappings separately. Never delete files.
set -euo pipefail

PROJECT_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

usage() {
    cat <<'EOF'
Usage: bash scripts/deploy.sh <app|music|mappings> --host <SSH-alias> --path <directory> [--dry-run]

Examples:
  bash scripts/deploy.sh app --host jukebox-pi --path /home/chris/jukebox-dev --dry-run
  bash scripts/deploy.sh app --host jukebox-pi --path /home/chris/jukebox-dev
  bash scripts/deploy.sh music --host jukebox-pi --path /home/chris/jukebox
  bash scripts/deploy.sh mappings --host jukebox-pi --path /home/chris/jukebox

The path must be /home/<user>/jukebox or /home/<user>/jukebox-<suffix>.
Transfers never delete destination files, restart services, or install dependencies.
Application transfers exclude music, mappings, environments, logs, and local settings.
Music transfers may overwrite matching audio files. Mapping transfers replace mappings.cfg.
EOF
}

fail() {
    printf 'Error: %s\n' "$*" >&2
    exit 1
}

if [[ ${1:-} == "--help" || ${1:-} == "-h" ]]; then
    usage
    exit 0
fi

MODE=${1:-}
case "$MODE" in
    app|music|mappings) shift ;;
    *) usage >&2; exit 1 ;;
esac

HOST=""
REMOTE_DIR=""
DRY_RUN=false
while (($#)); do
    case "$1" in
        --host|--path)
            (($# >= 2)) || fail "$1 requires a value."
            [[ -n $2 && $2 != --* ]] || fail "$1 requires a value."
            if [[ $1 == "--host" ]]; then HOST=$2; else REMOTE_DIR=$2; fi
            shift 2
            ;;
        --dry-run) DRY_RUN=true; shift ;;
        *) fail "Unknown option: $1" ;;
    esac
done

# These values also reach the remote shell. Reject options and shell metacharacters.
[[ $HOST =~ ^[a-zA-Z0-9][a-zA-Z0-9._@-]*$ ]] || fail "Supply a valid --host SSH alias or user@host."
[[ $REMOTE_DIR =~ ^/home/[a-zA-Z0-9_-]+/jukebox(-[a-zA-Z0-9_-]+)?$ ]] ||
    fail "--path must be /home/<user>/jukebox or /home/<user>/jukebox-<suffix>."

command -v rsync >/dev/null || fail "Install rsync on your host (use Linux or WSL)."
command -v ssh >/dev/null || fail "Install an OpenSSH client on your host."

RSYNC_ARGS=(
    --recursive --times --compress --perms --chmod=D755,F644
    --omit-dir-times --itemize-changes --prune-empty-dirs
)
SOURCE="$PROJECT_ROOT/"
DESTINATION="$REMOTE_DIR"

case "$MODE" in
    app)
        [[ -d $PROJECT_ROOT/src && -d $PROJECT_ROOT/scripts && -f $PROJECT_ROOT/requirements.txt ]] ||
            fail "Missing application source, scripts, or requirements.txt."
        # Narrow allowlist: no local settings, secrets, music, or mappings.
        RSYNC_ARGS+=(
            '--include=/src/' '--include=/src/**/' '--include=/src/**.py'
            '--include=/src/webui/templates/*.html'
            '--include=/src/webui/static/*.css' '--include=/src/webui/static/*.js'
            '--include=/scripts/' '--include=/scripts/*.sh' '--include=/scripts/*.service'
            '--include=/scripts/configure_web.py'
            '--include=/requirements.txt' '--include=/requirements_web.txt' '--exclude=*'
        )
        ;;
    music)
        [[ -d $PROJECT_ROOT/music ]] || fail "Create music/ and add audio before synchronizing it."
        SOURCE="$PROJECT_ROOT/music/"
        DESTINATION="$REMOTE_DIR/music"
        RSYNC_ARGS+=(
            '--include=*/' '--include=*.[mM][pP]3' '--include=*.[wW][aA][vV]'
            '--include=*.[oO][gG][gG]' '--include=*.[fF][lL][aA][cC]' '--exclude=*'
        )
        ;;
    mappings)
        [[ -f $PROJECT_ROOT/mappings.cfg ]] || fail "Missing mappings.cfg."
        SOURCE="$PROJECT_ROOT/mappings.cfg"
        ;;
esac

printf 'Transfer: %s -> %s:%s/ (dry-run: %s)\n' "$MODE" "$HOST" "$DESTINATION" "$DRY_RUN"
if [[ $MODE == "mappings" ]]; then
    printf 'This action explicitly replaces the destination mappings.cfg.\n'
fi

if $DRY_RUN; then
    RSYNC_ARGS+=(--dry-run)
else
    # Never create directories during a preview.
    ssh "$HOST" "mkdir -p -- '$DESTINATION'"
fi

rsync "${RSYNC_ARGS[@]}" "$SOURCE" "$HOST:$DESTINATION/"
