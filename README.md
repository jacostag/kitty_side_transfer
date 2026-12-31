# kitty side transfer

[![Release](https://img.shields.io/github/v/release/jacostag/kitty_side_transfer)](https://github.com/jacostag/kitty_side_transfer/releases/latest)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue.svg)](LICENSE)
![Platform: Linux | macOS best-effort](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20best--effort-lightgrey.svg)

A kitty kitten that opens an overlay on a `kitten ssh` window so you can browse local and remote directories with `fzf` and copy one or more files or directories either way with `kitten transfer`.

![Demo of kitty side transfer](assets/demo.gif)

| Remote Browse & Dual-Pane Preview | Multi-Select Transfer |
| --- | --- |
| ![Remote browse screenshot](assets/screenshots/remote-browse.png) | ![Multi-select screenshot](assets/screenshots/multi-select.png) |

| Confirmation Prompt | Local Browse |
| --- | --- |
| ![Transfer confirmation screenshot](assets/screenshots/confirm-transfer.png) | ![Local browse screenshot](assets/screenshots/local-browse.png) |

| On-Demand File Peek (`Ctrl-P`) |
| --- |
| ![File peek screenshot](assets/screenshots/peek-file.png) |

## Requirements

- Linux (macOS best-effort; see Limitations), kitty ≥ 0.51, Python ≥ 3.10 (satisfied by kitty ≥ 0.51)
- `fzf` on `PATH`
- The window must be running `kitten ssh`
- `kitten ssh` shared `ControlMaster` connection (enabled by default via `share_connections`), or non-interactive ssh auth (key or agent) as fallback for remote commands when `share_connections no`
- `kitten` on the remote `PATH` (the default with kitty's `remote_kitty` ssh option)

## Install

Download packages from the [latest GitHub Release](https://github.com/jacostag/kitty_side_transfer/releases/latest), then link the kitten into kitty's config directory with `kitty-side-transfer-setup`.

### Debian / Ubuntu (`.deb`)

```bash
sudo apt install ./kitty-side-transfer_*_all.deb
kitty-side-transfer-setup
```

### Fedora / RHEL (`.rpm`)

```bash
sudo dnf install ./kitty-side-transfer-*.noarch.rpm
kitty-side-transfer-setup
```

### Arch Linux (`.pkg.tar.zst`)

```bash
sudo pacman -U ./kitty-side-transfer-*-any.pkg.tar.zst
kitty-side-transfer-setup
```

### Homebrew (macOS / Linuxbrew)

```bash
brew install --formula packaging/homebrew/kitty-side-transfer.rb
kitty-side-transfer-setup
```

*(You can also download `kitty-side-transfer.rb` directly from the release assets.)*

### Nix (flake)

```bash
nix profile install github:jacostag/kitty_side_transfer
kitty-side-transfer-setup
```

Or run the setup helper directly:

```bash
nix run github:jacostag/kitty_side_transfer
```

### Portable `.tar.gz`

```bash
tar -xzf kitty-side-transfer-*.tar.gz
cd kitty-side-transfer-*
sudo ./install.sh
kitty-side-transfer-setup
```

### From Source (manual symlink)

```bash
mkdir -p ~/.config/kitty
ln -s "$(pwd)" ~/.config/kitty/side_transfer
```

### Keybinding

There is no default keybinding. Add one to `~/.config/kitty/kitty.conf`; `kitty_mod+y` is unbound in kitty 0.51 defaults:

```conf
map kitty_mod+y kitten side_transfer/side_transfer.py
```

Reload kitty config (`ctrl+shift+f5`) or restart kitty.

## Usage

Focus a window running `kitten ssh` and press your mapped key (`kitty_mod+y` in the example above). The overlay opens on the remote side with human-readable file sizes, dotfiles hidden by default, and a dual-pane preview showing the other side's cached directory listing (no SSH calls on cursor moves; adapts to a bottom pane on narrow terminals). Remote directory symlinks can be opened like directories, and broken symlinks do not fail listings.

- `Enter`: if items are marked, transfer all marked items (ignoring `..`); otherwise open a directory / `..` or transfer the highlighted regular file
- `Tab` / `Shift-Tab`: mark or unmark items for multi-select transfer
- `Ctrl-O`: switch between remote and local (each side keeps its last directory)
- `Ctrl-T`: transfer the marked items (or highlighted item) to the other side's current directory (download when browsing remote, upload when browsing local)
- `Ctrl-Y`: print the exact dry-run `kitten ssh -t ... kitten transfer ...` command and copy it via OSC 52
- `Ctrl-S`: cycle sort order (`name` → `size` → `mtime`) using cached metadata
- `Ctrl-P`: peek at the highlighted file (up to 80 lines / 32 KB, binary-safe) on demand
- `Ctrl-N`: create a relative directory (`mkdir -p`) on the active side
- `Ctrl-R`: rename the highlighted item on the active side
- `Ctrl-D`: delete marked/highlighted item(s) (`y/N` for a single file/empty dir; type `DELETE` for multiple items or non-empty dirs)
- `Ctrl-G` / `Ctrl-B`: jump to home (`~`) or back to the previous directory on the active side
- `Alt-.`: toggle hidden dotfiles on both active and preview panes (served from cache)
- `Esc` / `Ctrl-C`: close the overlay

Before transferring, the overlay prints the source path(s), destination directory, and exact `kitten ssh -t ... kitten transfer ...` command and asks `Proceed? [y/N]`. Pressing `N` or `Esc` returns to the browser without transferring.

After a transfer completes successfully, the overlay stays open and refreshes the destination listing. If a transfer fails, its exit status (and `remote_kitty` guidance on exit `127`) is displayed until you press a key, then you return to the browser.

By default, kitty asks for confirmation on every file transfer; this kitten does not bypass it. To skip kitty's prompt, you can optionally configure `file_transfer_confirmation_bypass` in `~/.config/kitty/kitty.conf` (see kitty's docs).

## Reproducing Demo Media

The GIF and screenshots are captured from the real UI against temporary lorem-ipsum sample directories using a fake `ssh`/`kitten` shim:

```bash
vhs assets/demo.tape
```

## Limitations

- Only works on windows running `kitten ssh` (no plain `ssh`, `mosh`, or `tmux`).
- Refuses `kitten ssh` windows started with an embedded remote command.
- Reuses `kitten ssh`'s `ControlMaster` socket when active; when `share_connections no`, remote listings and `mkdir` fall back to plain `ssh -o BatchMode=yes` and require non-interactive auth (SSH key or agent).
- Requires `kitten` on the remote `PATH` (controlled by `remote_kitty` in kitty's `ssh.conf`).
- Falls back to remote `~` when the remote shell is not at a prompt or OSC 7 has not reported a directory.
- Preview pane shows the other side's cached directory listing (not remote file contents on cursor move).
- Filenames containing newlines are not supported.
- No queue, resume, recursive search, or move operations.
- Linux primary, kitty ≥ 0.51. On macOS (best-effort), local working directory detection falls back to `lsof` (then `~`) because `/proc/<pid>/cwd` is Linux-only.

## License

Licensed under the [GPL-3.0-or-later](LICENSE).
