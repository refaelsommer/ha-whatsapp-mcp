#!/bin/sh
# Host verifies this entry's SHA and the immutable runtime inventory first.
# All arguments are trusted installation/session values. No media or credentials.
set -efu
[ "$#" -eq 9 ] || exit 40
python=$1 python_sha=$2 bundle=$3 manifest=$4 app=$5 pins=$6
shift 6
regular() {
    case $1 in /*) ;; *) return 1 ;; esac
    case $1 in *[!A-Za-z0-9_./-]*) return 1 ;; esac
    [ -f "$1" ] && [ ! -L "$1" ] && [ "$(/usr/bin/readlink -f -- "$1")" = "$1" ]
}
match() {
    regular "$1" && [ "${#2}" -eq 64 ] || return 1
    case $2 in *[!a-f0-9]*) return 1 ;; esac
    printf '%s  %s\n' "$2" "$1" | /usr/bin/sha256sum --check --status -
}
match "$python" "$python_sha" && [ -x "$python" ] || exit 41
match "$bundle/manifest.json" "$manifest" || exit 42
match "$bundle/dot_voice_service.py" ef2f156239b2f93f691a5cc438af5f67c9cfe6b2fec044ee8ea84b0c8601476a || exit 43
match "$app/note.sha256" "$pins" || exit 44
for item in dot_voice_whole.py dot_voice_note.py audio_check_wide.ogg; do
    regular "$app/$item" || exit 45
done
cd "$app"
/usr/bin/sha256sum --check --strict --status note.sha256 || exit 46
exec /usr/bin/env -i LANG=C.UTF-8 UCX_VFS_ENABLE=n "$python" -I -B "$app/dot_voice_note.py" "$bundle" "$manifest" "$@"
