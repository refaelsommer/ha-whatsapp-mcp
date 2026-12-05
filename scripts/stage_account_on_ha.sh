#!/bin/sh
# Run from an existing HA host operator shell. Do not enable remote Docker.
set -eu
umask 077
usage() {
    echo 'Usage: stage_account_on_ha.sh preflight|stage person-a|person-b SOURCE_SLUG DASHBOARD_SLUG' >&2
    exit 2
}
[ "$#" -eq 4 ] || usage
mode=$1
ref=$2
source_slug=$3
dashboard_slug=$4
case "$mode" in preflight|stage) ;; *) usage;; esac
case "$ref" in person-a|person-b) ;; *) usage;; esac
for slug in "$source_slug" "$dashboard_slug"; do
    case "$slug" in ''|*[!a-z0-9_]*) usage;; esac
done
[ "$source_slug" != "$dashboard_slug" ] || usage
source_app=addon_$source_slug
dashboard=addon_$dashboard_slug
data_mount() {
    docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' "$1"
}
source_dir=$(data_mount "$source_app")
dashboard_dir=$(data_mount "$dashboard")
image=$(docker inspect --format '{{.Image}}' "$dashboard")
case "$source_dir" in /*) ;; *) exit 1;; esac
case "$dashboard_dir" in /*) ;; *) exit 1;; esac
[ "$source_dir" != "$dashboard_dir" ]
# Verify the installed image contains the importer before scheduling downtime.
docker run --rm --network none --read-only --entrypoint python3 "$image" /app/single/stage_account.py --help >/dev/null
if [ "$mode" = preflight ]; then
    echo 'Source and dashboard have distinct data mounts. Installed importer available.'
    exit 0
fi
# Capture mount identity first: Supervisor can remove the source container on stop.
[ "$(docker inspect --format '{{.State.Running}}' "$source_app")" = true ]
[ -t 0 ] || { echo 'Supply the verified device identity interactively.' >&2; exit 1; }
printf 'Verified paired-device JID (input hidden): ' >&2
old_tty=$(stty -g)
trap 'stty "$old_tty"' EXIT
stty -echo
IFS= read -r device
stty "$old_tty"
trap - EXIT
printf '\n' >&2
[ -n "$device" ]
ha apps stop "$source_slug"
trap 'ha apps start "$source_slug" >&2' EXIT
running=$(docker ps --filter "name=^/${source_app}$" --format '{{.Names}}')
[ -z "$running" ] || { echo 'Source still running; no data staged.' >&2; exit 1; }
# This helper cannot reach WhatsApp or Docker. Only its staging directory is writable.
docker exec "$dashboard" sh -ec 'umask 077; mkdir -p /data/session-staging; chmod 700 /data/session-staging'
if ! printf '%s\n' "$device" | docker run --rm -i --network none --read-only \
    --mount "type=bind,source=$source_dir,target=/private/source,readonly" \
    --mount "type=bind,source=$dashboard_dir/session-staging,target=/private/staging" \
    --entrypoint python3 "$image" /app/single/stage_account.py "$ref" /private/source /private/staging; then
    echo 'Staging failed before registration. Restart the original app to restore service.' >&2
    exit 1
fi
trap - EXIT
echo 'Staged only. Source is stopped. Verify the profile and prepared slot before registration.' >&2
