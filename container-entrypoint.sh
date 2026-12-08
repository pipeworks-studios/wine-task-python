#!/bin/sh
# Copyright (c) 2026 Pipeworks Studios
# All rights reserved.

set -eu

# No initialized prefix is baked in. This also works with an arbitrary CI UID,
# even when that UID has no passwd entry or writable home directory.
if [ -z "${WINEPREFIX:-}" ]; then
    WINEPREFIX=$(mktemp -d "${TMPDIR:-/tmp}/wine-prefix.XXXXXXXX")
fi

case "$WINEPREFIX" in
    /*) ;;
    *) echo "WINEPREFIX must be an absolute Linux path" >&2; exit 1 ;;
esac

mkdir -p "$WINEPREFIX"
if [ ! -w "$WINEPREFIX" ] || [ "$(stat -c %u "$WINEPREFIX")" != "$(id -u)" ]; then
    echo "WINEPREFIX must be writable and owned by the runtime user" >&2
    exit 1
fi
export WINEPREFIX

exec "$@"
