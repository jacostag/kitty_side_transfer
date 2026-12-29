# Changelog

All notable user-facing changes to `kitty-side-transfer` are documented here.

## [v0.1.0] - 2026-12-29

- Initial versioned release of the kitty side transfer overlay for `kitten ssh` windows.
- Browse local and remote directories with `fzf`, showing human-readable file sizes and dotfiles hidden by default.
- Dual-pane preview shows the opposite side's cached directory listing without extra SSH calls on cursor moves (adapts to a bottom pane on narrow terminals).
- Multi-select (`Tab` / `Shift-Tab`), switch sides (`Ctrl-O`), transfer (`Ctrl-T` / `Enter`), create directory (`Ctrl-N`), and toggle dotfiles (`Alt-.`).
- Reuses `kitten ssh` `ControlMaster` sockets when available and falls back to `ssh -o BatchMode=yes` when `share_connections no`.
- Prints the exact `kitten ssh -t ... kitten transfer ...` command and asks `Proceed? [y/N]` before transferring; never bypasses kitty's own confirmation prompt.
- Adds packaging for `.deb`, `.rpm`, Arch Linux (`.pkg.tar.zst` / `PKGBUILD`), Homebrew, and portable `.tar.gz`, plus the `kitty-side-transfer-setup` symlink helper.
