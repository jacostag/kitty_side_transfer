#!/usr/bin/env sh
set -eu

PREFIX="${PREFIX:-/usr/local}"
DESTDIR="${DESTDIR:-}"

rm -rf \
    "$DESTDIR$PREFIX/share/kitty-side-transfer" \
    "$DESTDIR$PREFIX/share/doc/kitty-side-transfer" \
    "$DESTDIR$PREFIX/share/licenses/kitty-side-transfer"
rm -f "$DESTDIR$PREFIX/bin/kitty-side-transfer-setup"

echo "Uninstalled kitty-side-transfer from $DESTDIR$PREFIX"
