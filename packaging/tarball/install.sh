#!/usr/bin/env sh
set -eu

PREFIX="${PREFIX:-/usr/local}"
DESTDIR="${DESTDIR:-}"
ROOT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"

APP_DIR="$DESTDIR$PREFIX/share/kitty-side-transfer"
BIN_DIR="$DESTDIR$PREFIX/bin"
DOC_DIR="$DESTDIR$PREFIX/share/doc/kitty-side-transfer"
LIC_DIR="$DESTDIR$PREFIX/share/licenses/kitty-side-transfer"

install -d "$APP_DIR" "$BIN_DIR" "$DOC_DIR" "$LIC_DIR"
install -m 0644 "$ROOT_DIR/side_transfer.py" "$ROOT_DIR/side_transfer_core.py" "$ROOT_DIR/side_transfer_ui.py" "$APP_DIR/"
install -m 0755 "$ROOT_DIR/kitty-side-transfer-setup" "$BIN_DIR/"
install -m 0644 "$ROOT_DIR/README.md" "$DOC_DIR/"
install -m 0644 "$ROOT_DIR/LICENSE" "$LIC_DIR/"

echo "Installed kitty-side-transfer to $DESTDIR$PREFIX"
echo "Run 'kitty-side-transfer-setup' to symlink it into ~/.config/kitty/side_transfer."
