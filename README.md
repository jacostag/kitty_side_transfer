# kitty side transfer

A kitty kitten that opens an overlay on a `kitten ssh` window so you can browse local and remote directories with fzf and copy one file or directory either way with `kitten transfer`.

## Requirements

- Linux, kitty ≥ 0.51
- `fzf` on PATH
- The window must be running `kitten ssh`
- Non-interactive ssh auth (key or agent) to the host, used for remote listings
- `kitten` on the remote PATH (the default with kitty's `remote_kitty` ssh option)

## Install

Symlink this directory into kitty's config directory:

```bash
mkdir -p ~/.config/kitty
ln -s "$(pwd)" ~/.config/kitty/side_transfer
```

There is no default keybinding (`ctrl+shift+t` is kitty's `new_tab`). Add one to `~/.config/kitty/kitty.conf`; `kitty_mod+y` is unbound in kitty 0.51 defaults:

```conf
map kitty_mod+y kitten side_transfer/side_transfer.py
```

Reload kitty config (`ctrl+shift+f5`) or restart kitty.

## Usage

Focus a window running `kitten ssh` and press your mapped key (`kitty_mod+y` in the example above). The overlay opens on the remote side and shows the current and destination directories in the header.

- `Enter`: open a directory or `..`
- `Tab`: switch between remote and local (each side keeps its last directory)
- `Ctrl-T`: transfer the highlighted file or directory to the other side's current directory (download when browsing remote, upload when browsing local)
- `Esc` / `Ctrl-C`: close the overlay

Before transferring, the overlay prints the source, destination, and exact `kitten ssh -t ... kitten transfer ...` command and asks `Proceed? [y/N]`. Pressing `N` or `Esc` returns to the browser without transferring.

By default, kitty asks for confirmation on every file transfer; this kitten does not bypass it. To skip kitty's prompt, you can optionally configure `file_transfer_confirmation_bypass` in `~/.config/kitty/kitty.conf` (see kitty's docs).

## Limitations

- Only works on windows running `kitten ssh` (no plain `ssh`, `mosh`, or `tmux`).
- Refuses `kitten ssh` windows started with an embedded remote command.
- Remote listings run via plain `ssh -o BatchMode=yes` and require non-interactive auth (SSH key or agent).
- Requires `kitten` on the remote `PATH` (controlled by `remote_kitty` in kitty's `ssh.conf`).
- Falls back to remote `~` when the remote shell is not at a prompt or OSC 7 has not reported a directory.
- Filenames containing newlines are not supported.
- Transfers one item at a time: no multi-select, queue, resume, preview, rename, delete, or mkdir.
- Linux only, kitty ≥ 0.51.
