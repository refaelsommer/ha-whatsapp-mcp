#!/bin/sh
# The host verifies this file's release digest before invoking /bin/sh in
# a clean environment. Arguments are trusted installation data, never media.
set -efu
[ "$#" -eq 11 ] || exit 40
python=$1 python_sha=$2 caller_sha=$3
shift 3
service=$1 service_sha=$2 caller=$3 index_sha=$4 helper_sha=$5
# Use exact, canonical paths. A virtualenv symlink isn't a stable interpreter.
regular() {
    case $1 in
        /*) ;;
        *) return 1 ;;
    esac
    case $1 in *[!A-Za-z0-9_./-]*) return 1 ;; esac
    [ -f "$1" ] && [ ! -L "$1" ] && [ "$(/usr/bin/readlink -f -- "$1")" = "$1" ]
}
matches() {
    [ "${#2}" -eq 64 ] || return 1
    case $2 in *[!a-f0-9]*) return 1 ;; esac
    printf '%s  %s\n' "$2" "$1" | /usr/bin/sha256sum --check --status -
}
regular "$python" && [ -x "$python" ] || exit 41
matches "$python" "$python_sha" || exit 42
regular "$caller/short.py" && matches "$caller/short.py" "$caller_sha" || exit 43
regular "$caller/rehearse.py" && matches "$caller/rehearse.py" "$helper_sha" || exit 44
regular "$caller/short-pins.json" && matches "$caller/short-pins.json" "$index_sha" || exit 45
regular "$service/manifest.json" && matches "$service/manifest.json" "$service_sha" || exit 46
exec /usr/bin/env -i LANG=C.UTF-8 UCX_VFS_ENABLE=n "$python" -I -B "$caller/short.py" "$@"
