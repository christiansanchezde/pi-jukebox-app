#!/bin/bash
# Control the installed web service; never run this repository script as root.
set -euo pipefail

WEB=pi-jukebox-web.service
WINDOW=pi-jukebox-web-window.service
SYSTEMCTL=/usr/bin/systemctl
SYSTEMD_RUN=/usr/bin/systemd-run
SLEEP=/usr/bin/sleep

usage() {
    cat <<'EOF'
Usage: bash scripts/web-access.sh manual
       bash scripts/web-access.sh open [minutes] [--health-host HOST] [--health-port PORT]
       bash scripts/web-access.sh close
       bash scripts/web-access.sh status

Run as the ordinary account used by the installed web service.
manual disables and stops the web service at boot. open starts a timed window
(default 15 minutes; range 1-120). close ends it. status makes no changes.
The health check connects to 127.0.0.1:8080 with Host: localhost by default.
Use --health-host / --health-port if your loopback web configuration differs.
Logout does not close a window; the systemd timer remains active independently.
HTTP remains unencrypted, and closing the web backend does not stop Caddy.
EOF
}

die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

property() {
    systemctl show --all --value --property="$2" "$1"
}

loaded_web() {
    local state
    state=$(property "$WEB" LoadState) || die "Cannot query systemd."
    [[ $state == loaded ]] || die "Web service is not loaded; install it first."
}

# One canonical lock per service account, regardless of caller-supplied HOME or
# XDG_RUNTIME_DIR. Only that account may use this tool; other sudo/systemctl
# commands are outside the lock's protection.
lock_operations() {
    local uid entry name entry_uid home ignored group gecos shell dir metadata owner mode
    uid=$(id -u)
    [[ $uid =~ ^[0-9]+$ && $uid != 0 ]] || die "Run as the ordinary service account, not root."
    entry=$(getent passwd "$uid") || die "Cannot find the service account."
    IFS=: read -r name ignored entry_uid group gecos home shell <<< "$entry"
    [[ $entry_uid == "$uid" && -n $name && $home == /* ]] || die "Invalid account home."
    [[ $(property "$WEB" User) == "$name" ]] || die "Run as the installed web service's account."

    # A writable ancestor could let another account replace the home directory,
    # bypassing its private lock. A root-owned sticky directory is also safe
    # against such replacement (for example, /tmp in isolated test setups).
    dir=${home%/*}
    [[ -n $dir ]] || dir=/
    while :; do
        [[ -d $dir && ! -L $dir ]] || die "Unsafe home directory ancestor."
        metadata=$(stat -c '%u %a' -- "$dir") || die "Cannot inspect home directory ancestor."
        read -r owner mode <<< "$metadata"
        [[ ( $owner == 0 || $owner == "$uid" ) && $mode =~ ^[0-7]{3,4}$ ]] ||
            die "Unsafe home directory ancestor owner or mode."
        if (( (8#$mode & 8#022) != 0 )); then
            [[ $owner == 0 ]] && (( (8#$mode & 8#1000) != 0 )) ||
                die "Home directory ancestor is writable by another account."
        fi
        [[ $dir == / ]] && break
        dir=${dir%/*}
        [[ -n $dir ]] || dir=/
    done

    # Do not follow symlinks or trust a group/other-writable directory.
    for dir in "$home" "$home/.local" "$home/.local/state" "$home/.local/state/jukebox-web-access"; do
        if [[ ! -e $dir && ! -L $dir ]]; then
            mkdir -m 700 -- "$dir" 2>/dev/null || [[ -d $dir ]] || die "Cannot create private lock directory."
        fi
        [[ -d $dir && ! -L $dir ]] || die "Unsafe lock directory."
        metadata=$(stat -c '%u %a' -- "$dir") || die "Cannot inspect lock directory."
        read -r owner mode <<< "$metadata"
        [[ $owner == "$uid" && $mode =~ ^[0-7]{3,4}$ ]] || die "Unsafe lock directory owner or mode."
        (( (8#$mode & 8#022) == 0 )) || die "Lock directory is writable by another account."
    done
    dir="$home/.local/state/jukebox-web-access"
    [[ ! -L $dir/window.lock ]] || die "Unsafe lock file."
    umask 077
    exec {lock_fd}>> "$dir/window.lock"
    flock -x -w 60 "$lock_fd" || die "Another web-access operation is busy; try again."
}

window_is_ours() {
    local load transient description
    load=$(property "$WINDOW" LoadState) || return 1
    [[ $load == loaded ]] || return 1
    transient=$(property "$WINDOW" Transient) || return 1
    description=$(property "$WINDOW" Description) || return 1
    [[ $transient == yes && $description =~ ^Jukebox\ web\ access\ [0-9a-f-]{36}$ ]]
}

window_matches() {
    local description
    window_is_ours || return 1
    description=$(property "$WINDOW" Description) || return 1
    [[ $description == "Jukebox web access $1" ]]
}

stopped() {
    local unit=$1 state substate job
    state=$(property "$unit" ActiveState) || return 1
    substate=$(property "$unit" SubState) || return 1
    job=$(property "$unit" Job) || return 1
    [[ -z $job || $job == 0 ]] || return 1
    case "$state:$substate" in
        inactive:dead|failed:failed) return 0 ;;
        *) return 1 ;;
    esac
}

stop_web() {
    sudo "$SYSTEMCTL" stop "$WEB" || {
        echo "Could not request web service stop." >&2
        return 1
    }
    stopped "$WEB" || {
        echo "Web service is not confirmed stopped; check systemctl status." >&2
        return 1
    }
}

close_window() {
    local load result=0
    load=$(property "$WINDOW" LoadState) || return 1
    case "$load" in
        not-found) ;;
        loaded)
            window_is_ours || {
                echo "A different unit uses the window name; refusing to stop it." >&2
                return 1
            }
            sudo "$SYSTEMCTL" stop "$WINDOW" || result=1
            ;;
        *) echo "Cannot safely determine the window unit state." >&2; return 1 ;;
    esac
    # Always request a backend stop, including when the controller is absent.
    stop_web || result=1
    load=$(property "$WINDOW" LoadState) || return 1
    if [[ $load == loaded ]]; then
        window_is_ours && stopped "$WINDOW" || result=1
    elif [[ $load != not-found ]]; then
        result=1
    fi
    (( result == 0 ))
}

cleanup_owned_window() {
    local token=$1
    if window_matches "$token"; then
        echo "Closing the window created by this attempt." >&2
        close_window || echo "Cleanup failed; run the close command and check status." >&2
    else
        echo "Cannot confirm ownership of a window; no other window was stopped." >&2
        echo "Check status and use close if the backend needs to be stopped." >&2
    fi
}

(( $# >= 1 )) || { usage; exit 2; }
action=$1
shift
case $action in
    -h|--help|help) (( $# == 0 )) || die "Unexpected arguments."; usage; exit 0 ;;
    session) die "Logout-based sessions are not supported; use a timed open window." ;;
    manual|close|status) (( $# == 0 )) || die "Unexpected arguments." ;;
    open) ;;
    *) usage >&2; exit 2 ;;
esac

minutes=15
health_host=localhost
health_port=8080
if [[ $action == open ]]; then
    if (( $# )) && [[ $1 != --* ]]; then minutes=$1; shift; fi
    [[ $minutes =~ ^[0-9]{1,3}$ ]] || die "Minutes must be an integer from 1 to 120."
    minutes=$((10#$minutes))
    (( minutes >= 1 && minutes <= 120 )) || die "Minutes must be from 1 to 120."
    while (( $# )); do
        case $1 in
            --health-host) (( $# >= 2 )) || die "Missing health host."; health_host=$2; shift 2 ;;
            --health-port) (( $# >= 2 )) || die "Missing health port."; health_port=$2; shift 2 ;;
            *) die "Unexpected open argument." ;;
        esac
    done
    [[ ${#health_host} -le 253 && $health_host =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] ||
        die "Health host must be a literal hostname or IPv4 address."
    [[ $health_port =~ ^[0-9]{1,5}$ ]] || die "Invalid health port."
    health_port=$((10#$health_port))
    (( health_port >= 1024 && health_port <= 65535 )) || die "Invalid health port."
fi

loaded_web
if [[ $action == status ]]; then
    printf 'Web service: %s (%s); boot: %s\n' \
        "$(property "$WEB" ActiveState)" "$(property "$WEB" SubState)" "$(property "$WEB" UnitFileState)"
    window_load=$(property "$WINDOW" LoadState) || die "Cannot query the window."
    if [[ $window_load == not-found ]]; then
        echo "Timed window: absent."
    elif [[ $window_load == loaded ]] && window_is_ours; then
        printf 'Timed window: %s (%s).\n' "$(property "$WINDOW" ActiveState)" "$(property "$WINDOW" SubState)"
    else
        echo "Timed window: unknown or conflicting unit; inspect it with systemctl."
    fi
    echo "Status does not test HTTP health or Caddy."
    exit 0
fi

lock_operations
loaded_web

case $action in
    manual)
        # systemctl disable follows Also= and could disable unrelated services.
        unit_text=$(systemctl cat "$WEB") || die "Cannot inspect the web unit."
        [[ ! $unit_text =~ (^|$'\n')[[:space:]]*Also[[:space:]]*= ]] ||
            die "Web unit has Also= entries; review them before disabling it."
        sudo -v || die "Administrator authentication failed."
        close_window || die "Could not close the existing window; no disable was requested."
        sudo "$SYSTEMCTL" disable --now "$WEB" || die "Could not disable the web service."
        [[ $(property "$WEB" UnitFileState) == disabled ]] || die "Web service is not confirmed disabled."
        stopped "$WEB" || die "Web service is not confirmed stopped."
        echo "Web service stopped and disabled at boot."
        ;;
    close)
        sudo -v || die "Administrator authentication failed."
        close_window || die "Closure could not be confirmed; check systemctl status."
        echo "Web service is stopped. Caddy was not changed."
        ;;
    open)
        [[ $(property "$WEB" UnitFileState) == disabled ]] ||
            die "Web service must be disabled at boot; run manual first."
        stopped "$WEB" || die "Web service is already running or changing state; close it first."
        [[ $(property "$WINDOW" LoadState) == not-found ]] ||
            die "A window unit already exists or is still stopping; check status."
        command -v curl >/dev/null || die "Install curl for the loopback health check."
        IFS= read -r token < /proc/sys/kernel/random/uuid || die "Cannot create a window identifier."
        [[ $token =~ ^[0-9a-f-]{36}$ ]] || die "Invalid window identifier."
        sudo -v || die "Administrator authentication failed."
        if ! sudo "$SYSTEMD_RUN" --collect --unit="$WINDOW" \
            --description="Jukebox web access $token" \
            --property=Type=exec --property=Restart=no \
            --property="RuntimeMaxSec=${minutes}m" \
            --property=TimeoutStartSec=30s --property=TimeoutStopSec=30s \
            --property="ExecStartPre=$SYSTEMCTL start $WEB" \
            --property="ExecStopPost=$SYSTEMCTL stop $WEB" \
            "$SLEEP" infinity; then
            cleanup_owned_window "$token"
            die "Window did not start; inspect the web service and systemd journal."
        fi
        ready=0
        for ((attempt = 0; attempt < 10; attempt++)); do
            if ! window_matches "$token" || [[ $(property "$WINDOW" ActiveState) != active ]]; then
                break
            fi
            response=$(curl -q --noproxy '*' --silent --show-error --fail \
                --connect-timeout 1 --max-time 2 -H "Host: $health_host" \
                --write-out '%{http_code}' \
                "http://127.0.0.1:$health_port/health" 2>/dev/null) || response=
            response=${response//$'\n'/}
            if [[ $response == '{"ok":true}200' ]] &&
                window_matches "$token" &&
                [[ $(property "$WINDOW" ActiveState) == active ]] &&
                [[ $(property "$WEB" ActiveState) == active ]]; then
                ready=1
                break
            fi
            sleep 1
        done
        if (( ! ready )); then
            cleanup_owned_window "$token"
            die "Loopback health check failed. Check the allowed Host, port, service and journal."
        fi
        echo "Web health check passed; systemd will time out the controller after $minutes minutes."
        echo "Startup and shutdown can add time; check status if closure is not confirmed."
        echo "Logout does not close it. HTTP is unencrypted; close it early with the close command."
        ;;
esac
