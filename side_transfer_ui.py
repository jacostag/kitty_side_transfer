"""Overlay UI loop for kitty side transfer using fzf."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import termios
import tty
from typing import Any

# kitty +launch uses runpy.run_path, which does not add the script dir to sys.path.
_HERE = os.path.dirname(os.path.realpath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from side_transfer_core import (
    Entry,
    MARKED_SENTINEL,
    REMOTE_LIST_SCRIPT,
    ROW_DELIM,
    filter_entries,
    format_entry_row,
    format_preview_lines,
    join_remote,
    local_listing,
    parse_fzf_output,
    parse_listing,
    remote_cmd,
    transfer_cmd,
    validate_mkdir_name,
)


def _read_key() -> str:
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        return sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _wait_for_key(prompt: str = 'Press any key to continue...') -> None:
    if not sys.stdin.isatty():
        return
    sys.stderr.write(f'{prompt} ')
    sys.stderr.flush()
    _read_key()
    sys.stderr.write('\n')
    sys.stderr.flush()


def _prompt_line(prompt: str) -> str | None:
    sys.stderr.write(prompt)
    sys.stderr.flush()
    if not sys.stdin.isatty():
        line = sys.stdin.readline()
        return None if not line else line.rstrip('\r\n')

    buf: list[str] = []
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        while True:
            ch = sys.stdin.read(1)
            if ch in ('\x1b', '\x03', '\x04'):
                sys.stderr.write('\r\n')
                sys.stderr.flush()
                return None
            if ch in ('\r', '\n'):
                sys.stderr.write('\r\n')
                sys.stderr.flush()
                return ''.join(buf)
            if ch in ('\x7f', '\x08'):
                if buf:
                    buf.pop()
                    sys.stderr.write('\b \b')
                    sys.stderr.flush()
            elif ch >= ' ':
                buf.append(ch)
                sys.stderr.write(ch)
                sys.stderr.flush()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _confirm_transfer(direction: str, srcs: list[str], dest: str, cmd: list[str]) -> bool:
    label = 'Download (remote -> local)' if direction == 'download' else 'Upload (local -> remote)'
    dest_display = dest if dest.endswith('/') else f'{dest}/'
    if len(srcs) == 1:
        src_block = f'  Source:      {srcs[0]}\n'
    else:
        items = '\n'.join(f'    - {s}' for s in srcs)
        src_block = f'  Sources ({len(srcs)}):\n{items}\n'
    sys.stderr.write(
        f'\n{label}\n'
        f'{src_block}'
        f'  Destination: {dest_display}\n'
        f'  Command:     {shlex.join(cmd)}\n'
    )
    answer = _prompt_line('Proceed? [y/N] ')
    return answer is not None and answer.strip().lower() in ('y', 'yes')


def _remote_run(
    kssh_argv: list[str], argv: list[str], control_path: str | None = None
) -> tuple[bool, str, str]:
    proc = subprocess.run(
        remote_cmd(kssh_argv, argv, control_path=control_path),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return proc.returncode == 0, proc.stdout, proc.stderr.strip()


def _resolve_remote_home(
    kssh_argv: list[str], control_path: str | None = None
) -> tuple[str | None, str]:
    ok, out, err = _remote_run(kssh_argv, ['pwd'], control_path=control_path)
    home = out.strip()
    if ok and home.startswith('/'):
        return home, ''
    return None, err or 'failed to resolve remote home directory'


def _list_remote(
    kssh_argv: list[str], cwd: str, control_path: str | None = None
) -> tuple[list[Entry] | None, str]:
    ok, out, err = _remote_run(
        kssh_argv, ['sh', '-c', REMOTE_LIST_SCRIPT, '_', cwd], control_path=control_path
    )
    if ok:
        return parse_listing(out, cwd), ''
    return None, err or f'failed to list remote directory: {cwd}'


def _write_preview(preview_path: str, content: str) -> None:
    with open(preview_path, 'w', encoding='utf-8') as fh:
        fh.write(content)


def _run_fzf(
    entries: list[Entry],
    side: str,
    cwd: str,
    other_cwd: str,
    preview_path: str,
    show_hidden: bool,
) -> tuple[str, list[str], bool]:
    other = 'local' if side == 'remote' else 'remote'
    hidden_state = 'on' if show_hidden else 'off'
    header = (
        f'[{side.upper()}] {cwd}  ->  {other}: {other_cwd}  (hidden: {hidden_state})\n'
        'Enter: open/send | Tab: mark | Ctrl-O: side | Ctrl-T: send | Ctrl-N: mkdir | Alt-.: hidden | Esc: quit'
    )
    data = '\n'.join(format_entry_row(e) for e in entries) + ('\n' if entries else '')
    bind_enter = (
        f'enter:transform:[ "${{FZF_SELECT_COUNT:-0}}" -gt 0 ] '
        f'&& echo "print({MARKED_SENTINEL})+accept" || echo accept'
    )
    env = {**os.environ, 'SHELL': '/bin/sh'}
    proc = subprocess.run(
        [
            'fzf',
            '--multi',
            '--sync',
            '--layout=reverse',
            f'--delimiter={ROW_DELIM}',
            '--with-nth=2',
            '--expect=ctrl-o,ctrl-t,ctrl-n,alt-.,esc',
            f'--bind={bind_enter}',
            '--preview',
            f'cat -- {shlex.quote(preview_path)}',
            '--preview-label',
            f' {other.upper()}: {other_cwd} ',
            '--preview-window',
            'right:45%,<80(down:35%)',
            '--header',
            header,
            '--prompt',
            f'{side}> ',
        ],
        input=data,
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    return parse_fzf_output(proc.stdout)


def _remote_error_action(err: str, has_prev: bool) -> str:
    sys.stderr.write(f'Remote listing error: {err}\n')
    sys.stderr.flush()
    if has_prev:
        _wait_for_key()
        return 'back'
    if not sys.stdin.isatty():
        return 'quit'
    sys.stderr.write('Press [r] to retry, [o/Tab] to switch to local, or [q/Esc] to quit: ')
    sys.stderr.flush()
    ch = _read_key()
    sys.stderr.write('\n')
    sys.stderr.flush()
    if ch in ('r', 'R'):
        return 'retry'
    if ch in ('\t', 'o', 'O', '\x0f'):
        return 'switch'
    return 'quit'


def run_overlay(payload: dict[str, Any]) -> int:
    kssh_argv = payload['kssh_argv']
    control_path: str | None = payload.get('control_path') or None
    local_cwd = os.path.abspath(payload.get('local_cwd') or os.path.expanduser('~'))
    remote_cwd = payload.get('remote_cwd') or '~'
    side = 'remote'
    show_hidden = False
    prev_remote_cwd: str | None = None
    prev_local_cwd: str | None = None
    remote_entries: list[Entry] | None = None
    local_entries: list[Entry] | None = None

    fd, preview_path = tempfile.mkstemp(prefix='kst_preview_', suffix='.txt')
    os.close(fd)
    try:
        while True:
            if side == 'remote':
                if not remote_cwd.startswith('/'):
                    home, err = _resolve_remote_home(kssh_argv, control_path)
                    if home is None:
                        action = _remote_error_action(err, has_prev=False)
                        if action == 'retry':
                            continue
                        if action == 'switch':
                            side = 'local'
                            continue
                        return 1
                    remote_cwd = home
                if remote_entries is None:
                    entries, err = _list_remote(kssh_argv, remote_cwd, control_path)
                    if entries is None:
                        action = _remote_error_action(err, has_prev=prev_remote_cwd is not None)
                        if action == 'back' and prev_remote_cwd is not None:
                            remote_cwd = prev_remote_cwd
                            prev_remote_cwd = None
                            remote_entries = None
                            continue
                        if action == 'retry':
                            continue
                        if action == 'switch':
                            side = 'local'
                            continue
                        return 1
                    remote_entries = entries

                if local_entries is None:
                    try:
                        local_entries = local_listing(local_cwd)
                    except OSError as err:
                        _write_preview(preview_path, f'LOCAL: {local_cwd}\n(error: {err})')
                    else:
                        _write_preview(
                            preview_path,
                            format_preview_lines(
                                filter_entries(local_entries, show_hidden),
                                f'LOCAL: {local_cwd}',
                            ),
                        )
                else:
                    _write_preview(
                        preview_path,
                        format_preview_lines(
                            filter_entries(local_entries, show_hidden),
                            f'LOCAL: {local_cwd}',
                        ),
                    )
                cur_entries = filter_entries(remote_entries, show_hidden)
                cur_cwd, other_cwd = remote_cwd, local_cwd
            else:
                if local_entries is None:
                    try:
                        local_entries = local_listing(local_cwd)
                    except OSError as err:
                        sys.stderr.write(f'Local listing error: {err}\n')
                        sys.stderr.flush()
                        _wait_for_key()
                        if prev_local_cwd is not None:
                            local_cwd = prev_local_cwd
                            prev_local_cwd = None
                            local_entries = None
                            continue
                        return 1

                if remote_entries is None and remote_cwd.startswith('/'):
                    fetched, err = _list_remote(kssh_argv, remote_cwd, control_path)
                    if fetched is None:
                        _write_preview(preview_path, f'REMOTE: {remote_cwd}\n(error: {err})')
                    else:
                        remote_entries = fetched
                        _write_preview(
                            preview_path,
                            format_preview_lines(
                                filter_entries(remote_entries, show_hidden),
                                f'REMOTE: {remote_cwd}',
                            ),
                        )
                elif remote_entries is not None:
                    _write_preview(
                        preview_path,
                        format_preview_lines(
                            filter_entries(remote_entries, show_hidden),
                            f'REMOTE: {remote_cwd}',
                        ),
                    )
                else:
                    _write_preview(preview_path, f'REMOTE: {remote_cwd}\n(switch to load)')

                cur_entries = filter_entries(local_entries, show_hidden)
                cur_cwd, other_cwd = local_cwd, remote_cwd

            key, labels, was_marked = _run_fzf(
                cur_entries, side, cur_cwd, other_cwd, preview_path, show_hidden
            )
            if key in ('', 'esc'):
                return 0
            if key == 'ctrl-o':
                side = 'local' if side == 'remote' else 'remote'
                continue
            if key == 'alt-.':
                show_hidden = not show_hidden
                continue
            if key == 'ctrl-n':
                raw_name = _prompt_line(f'New {side} directory (relative to {cur_cwd}): ')
                if raw_name is None:
                    continue
                try:
                    rel = validate_mkdir_name(raw_name)
                except ValueError as err:
                    sys.stderr.write(f'Invalid directory name: {err}\n')
                    sys.stderr.flush()
                    _wait_for_key()
                    continue
                if side == 'local':
                    target = os.path.join(local_cwd, rel)
                    try:
                        os.makedirs(target, exist_ok=True)
                    except OSError as err:
                        sys.stderr.write(f'mkdir failed: {err}\n')
                        sys.stderr.flush()
                        _wait_for_key()
                        continue
                    local_entries = None
                else:
                    if not remote_cwd.startswith('/'):
                        home, err = _resolve_remote_home(kssh_argv, control_path)
                        if home is None:
                            sys.stderr.write(f'Remote error: {err}\n')
                            sys.stderr.flush()
                            _wait_for_key()
                            continue
                        remote_cwd = home
                    target = join_remote(remote_cwd, rel)
                    ok, _, err = _remote_run(
                        kssh_argv, ['mkdir', '-p', '--', target], control_path
                    )
                    if not ok:
                        sys.stderr.write(f'Remote mkdir failed: {err or target}\n')
                        sys.stderr.flush()
                        _wait_for_key()
                        continue
                    remote_entries = None
                continue

            selected_for_transfer: list[str] | None = None
            if key == 'enter':
                if not was_marked:
                    if not labels:
                        continue
                    sel = labels[0]
                    if sel == '..':
                        if side == 'remote':
                            prev_remote_cwd = remote_cwd
                            remote_cwd = join_remote(remote_cwd, '..')
                            remote_entries = None
                        else:
                            prev_local_cwd = local_cwd
                            local_cwd = os.path.dirname(os.path.normpath(local_cwd))
                            local_entries = None
                        continue
                    if sel.endswith('/'):
                        if side == 'remote':
                            prev_remote_cwd = remote_cwd
                            remote_cwd = join_remote(remote_cwd, sel)
                            remote_entries = None
                        else:
                            prev_local_cwd = local_cwd
                            local_cwd = os.path.normpath(os.path.join(local_cwd, sel.rstrip('/')))
                            local_entries = None
                        continue
                    selected_for_transfer = [sel]
                else:
                    selected_for_transfer = [item for item in labels if item != '..']
            elif key == 'ctrl-t':
                selected_for_transfer = [item for item in labels if item != '..']

            if not selected_for_transfer:
                continue

            if side == 'remote':
                direction = 'download'
                srcs = [join_remote(remote_cwd, item) for item in selected_for_transfer]
                dest = os.path.abspath(local_cwd)
            else:
                direction = 'upload'
                if not remote_cwd.startswith('/'):
                    home, err = _resolve_remote_home(kssh_argv, control_path)
                    if home is None:
                        sys.stderr.write(f'Remote error: {err}\n')
                        sys.stderr.flush()
                        _wait_for_key()
                        continue
                    remote_cwd = home
                base_local = os.path.abspath(local_cwd)
                srcs = [
                    os.path.normpath(os.path.join(base_local, item.rstrip('/')))
                    for item in selected_for_transfer
                ]
                dest = remote_cwd

            cmd = transfer_cmd(kssh_argv, direction, srcs, dest)
            if not _confirm_transfer(direction, srcs, dest, cmd):
                continue

            proc = subprocess.run(cmd)
            if proc.returncode == 0:
                if direction == 'download':
                    local_entries = None
                else:
                    remote_entries = None
                continue
            if proc.returncode == 127:
                sys.stderr.write(
                    "Error: remote 'kitten' was not found on PATH (exit 127).\n"
                    "Check kitty's 'remote_kitty' option in ssh.conf (set 'remote_kitty yes' or 'if-needed').\n"
                )
            else:
                sys.stderr.write(f'Transfer failed with exit status {proc.returncode}.\n')
            sys.stderr.flush()
            _wait_for_key('Press any key to continue...')
            continue
    finally:
        try:
            os.unlink(preview_path)
        except OSError:
            pass


def main(argv: list[str]) -> int:
    if shutil.which('fzf') is None:
        sys.stderr.write(
            "Error: 'fzf' is not installed or not on PATH.\n"
            'Install fzf (e.g. pacman -S fzf / apt install fzf / dnf install fzf) and try again.\n'
        )
        sys.stderr.flush()
        _wait_for_key('Press any key to close...')
        return 1

    if len(argv) < 2:
        sys.stderr.write('Error: missing session payload argument.\n')
        sys.stderr.flush()
        _wait_for_key('Press any key to close...')
        return 1

    try:
        payload = json.loads(argv[1])
    except json.JSONDecodeError as err:
        sys.stderr.write(f'Error: invalid session payload JSON: {err}\n')
        sys.stderr.flush()
        _wait_for_key('Press any key to close...')
        return 1

    if not isinstance(payload, dict) or not payload.get('kssh_argv'):
        sys.stderr.write('Error: session payload must contain kssh_argv.\n')
        sys.stderr.flush()
        _wait_for_key('Press any key to close...')
        return 1

    return run_overlay(payload)


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
