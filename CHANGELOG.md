# Changelog

All notable user-facing changes to `kitty-side-transfer` are documented here.

## [v0.2.0] - 2026-12-29

- Shortened home directory prefixes to `~` in headers and preview labels, with dimmed file sizes, colored directories, and colored `[REMOTE]` / `[LOCAL]` badges.
- Confirmation prompt now displays item count and total size when known; header shows a brief status message after transfers and file actions.
- Added cached sort cycling (`Ctrl-S`: `name` → `size` → `mtime`) without extra SSH calls.
- Added navigation shortcuts: `Ctrl-G` (jump to home) and `Ctrl-B` (jump back to previous directory).
- Added on-demand file peek (`Ctrl-P`, capped at 80 lines / 32 KB, binary-safe) and dry-run command copy via OSC 52 (`Ctrl-Y`).
- Added active-side rename (`Ctrl-R`) and delete (`Ctrl-D`, `y/N` for a single file or empty dir, `DELETE` confirmation for multiple items or non-empty dirs).
- Added macOS `lsof` fallback for local working directory detection when `/proc/<pid>/cwd` is unavailable.
- Added `kitty-side-transfer-setup --check` to verify `kitty`, `fzf`, symlink setup, and `kitty.conf` mapping.

## [v0.1.0] - 2026-12-29

- Initial versioned release of the kitty side transfer overlay for `kitten ssh` windows.
- Browse local and remote directories with `fzf`, showing human-readable file sizes and dotfiles hidden by default.
- Dual-pane preview shows the opposite side's cached directory listing without extra SSH calls on cursor moves (adapts to a bottom pane on narrow terminals).
- Multi-select (`Tab` / `Shift-Tab`), switch sides (`Ctrl-O`), transfer (`Ctrl-T` / `Enter`), create directory (`Ctrl-N`), and toggle dotfiles (`Alt-.`).
- Reuses `kitten ssh` `ControlMaster` sockets when available and falls back to `ssh -o BatchMode=yes` when `share_connections no`.
- Prints the exact `kitten ssh -t ... kitten transfer ...` command and asks `Proceed? [y/N]` before transferring; never bypasses kitty's own confirmation prompt.
- Adds packaging for `.deb`, `.rpm`, Arch Linux (`.pkg.tar.zst` / `PKGBUILD`), Homebrew, and portable `.tar.gz`, plus the `kitty-side-transfer-setup` symlink helper.
