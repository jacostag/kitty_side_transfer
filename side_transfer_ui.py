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
    format_total_size,
    join_remote,
    local_listing,
    next_sort_mode,
    osc52_copy,
    parse_fzf_output,
    parse_listing,
    remote_cmd,
    shorten_home,
    sort_entries,
    transfer_cmd,
    validate_mkdir_name,
    validate_rename_name,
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


def _confirm_transfer(
    direction: str, srcs: list[str], dest: str, cmd: list[str], total_size: str | None = None
) -> bool:
    label = 'Download (remote -> local)' if direction == 'download' else 'Upload (local -> remote)'
    dest_display = dest if dest.endswith('/') else f'{dest}/'
    sz_note = f', {total_size}' if total_size else ''
    if len(srcs) == 1:
        src_block = f'  Source (1{sz_note}):  {srcs[0]}\n'
    else:
        items = '\n'.join(f'    - {s}' for s in srcs)
        src_block = f'  Sources ({len(srcs)}{sz_note}):\n{items}\n'
    sys.stderr.write(
        f'\n{label}\n'
        f'{src_block}'
        f'  Destination: {dest_display}\n'
        f'  Command:     {shlex.join(cmd)}\n'
    )
    answer = _prompt_line('Proceed? [y/N] ')
    return answer is not None and answer.strip().lower() in ('y', 'yes')


def _peek_item(
    side: str,
    cwd: str,
    label: str,
    kssh_argv: list[str],
    control_path: str | None,
) -> str:
    if label == '..':
        return 'Parent directory (..)'
    if label.endswith('/'):
        return f'Directory: {label}\n(Press Enter to open it.)'
    if side == 'local':
        target = os.path.join(cwd, label)
        try:
            with open(target, 'rb') as fh:
                raw = fh.read(32768)
        except OSError as err:
            return f'Error reading {label}: {err}'
        if b'\x00' in raw:
            return f'Binary file: {label} ({len(raw)}+ bytes read)'
        lines = raw.decode('utf-8', errors='replace').splitlines()[:80]
        return '\n'.join(lines) or '(empty file)'
    target = join_remote(cwd, label)
    ok, out, err = _remote_run(
        kssh_argv,
        ['sh', '-c', 'head -c 32768 -- "$1" | head -n 80', '_', target],
        control_path=control_path,
    )
    if not ok:
        return f'Error reading {label}: {err or target}'
    if '\x00' in out:
        return f'Binary file: {label}'
    return out.rstrip('\n') or '(empty file)'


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


def _write_side_preview(
    preview_path: str,
    header: str,
    entries: list[Entry] | None,
    show_hidden: bool,
    sort_mode: str,
    fallback: str | None = None,
) -> None:
    if entries is None:
        _write_preview(preview_path, fallback if fallback is not None else header)
        return
    _write_preview(
        preview_path,
        format_preview_lines(sort_entries(filter_entries(entries, show_hidden), sort_mode), header),
    )


def _delete_requires_word(side: str, cwd: str, targets: list[str]) -> bool:
    has_dir = any(t.endswith('/') for t in targets)
    require_word = len(targets) > 1 or has_dir
    if side == 'local' and len(targets) == 1 and targets[0].endswith('/'):
        try:
            require_word = bool(os.listdir(os.path.join(cwd, targets[0].rstrip('/'))))
        except OSError:
            require_word = True
    return require_word


def _handle_mkdir(
    side: str,
    cwd: str,
    cur_display: str,
    kssh_argv: list[str],
    control_path: str | None,
) -> tuple[bool, str]:
    raw_name = _prompt_line(f'New {side} directory (relative to {cur_display}): ')
    if raw_name is None:
        return False, ''
    try:
        rel = validate_mkdir_name(raw_name)
    except ValueError as err:
        sys.stderr.write(f'Invalid directory name: {err}\n')
        sys.stderr.flush()
        _wait_for_key()
        return False, ''
    if side == 'local':
        target = os.path.join(cwd, rel)
        try:
            os.makedirs(target, exist_ok=True)
        except OSError as err:
            sys.stderr.write(f'mkdir failed: {err}\n')
            sys.stderr.flush()
            _wait_for_key()
            return False, ''
    else:
        target = join_remote(cwd, rel)
        ok, _, err = _remote_run(kssh_argv, ['mkdir', '-p', '--', target], control_path)
        if not ok:
            sys.stderr.write(f'Remote mkdir failed: {err or target}\n')
            sys.stderr.flush()
            _wait_for_key()
            return False, ''
    return True, f'Created {rel}/'


def _handle_rename(
    side: str,
    cwd: str,
    label: str,
    kssh_argv: list[str],
    control_path: str | None,
) -> tuple[bool, str]:
    if not label or label == '..':
        return False, ''
    old_name = label.rstrip('/')
    raw_new = _prompt_line(f'Rename "{old_name}" to: ')
    if raw_new is None:
        return False, ''
    try:
        new_name = validate_rename_name(raw_new)
    except ValueError as err:
        sys.stderr.write(f'Invalid name: {err}\n')
        sys.stderr.flush()
        _wait_for_key()
        return False, ''
    if side == 'local':
        try:
            os.rename(os.path.join(cwd, old_name), os.path.join(cwd, new_name))
        except OSError as err:
            sys.stderr.write(f'Rename failed: {err}\n')
            sys.stderr.flush()
            _wait_for_key()
            return False, ''
    else:
        src = join_remote(cwd, old_name)
        dst = join_remote(cwd, new_name)
        ok, _, err = _remote_run(kssh_argv, ['mv', '-n', '--', src, dst], control_path)
        if not ok:
            sys.stderr.write(f'Remote rename failed: {err or dst}\n')
            sys.stderr.flush()
            _wait_for_key()
            return False, ''
    return True, f'Renamed {old_name} -> {new_name}'


def _handle_delete(
    side: str,
    cwd: str,
    labels: list[str],
    kssh_argv: list[str],
    control_path: str | None,
) -> tuple[bool, str]:
    targets = [item for item in labels if item != '..']
    if not targets:
        return False, ''
    items_str = ', '.join(targets)
    if _delete_requires_word(side, cwd, targets):
        ans = _prompt_line(f'Delete ({len(targets)}) {items_str} on {side}? Type DELETE to confirm: ')
        if ans != 'DELETE':
            return False, ''
    else:
        ans = _prompt_line(f'Delete {items_str} on {side}? [y/N] ')
        if ans is None or ans.strip().lower() not in ('y', 'yes'):
            return False, ''
    if side == 'local':
        for item in targets:
            path = os.path.join(cwd, item.rstrip('/'))
            try:
                if os.path.isdir(path) and not os.path.islink(path):
                    shutil.rmtree(path)
                else:
                    os.unlink(path)
            except OSError as err:
                sys.stderr.write(f'Delete failed ({item}): {err}\n')
                sys.stderr.flush()
                _wait_for_key()
    else:
        paths = [join_remote(cwd, item) for item in targets]
        ok, _, err = _remote_run(kssh_argv, ['rm', '-rf', '--', *paths], control_path)
        if not ok:
            sys.stderr.write(f'Remote delete failed: {err}\n')
            sys.stderr.flush()
            _wait_for_key()
            return False, ''
    return True, f'Deleted {len(targets)} item(s) on {side}'


def _build_transfer_request(
    side: str,
    local_cwd: str,
    remote_cwd: str,
    remote_home: str | None,
    selected: list[str],
    kssh_argv: list[str],
    control_path: str | None,
) -> tuple[str, list[str], str, list[str], str, str | None] | None:
    if side == 'remote':
        direction = 'download'
        srcs = [join_remote(remote_cwd, item) for item in selected]
        dest = os.path.abspath(local_cwd)
    else:
        direction = 'upload'
        if not remote_cwd.startswith('/'):
            home, err = _resolve_remote_home(kssh_argv, control_path)
            if home is None:
                sys.stderr.write(f'Remote error: {err}\n')
                sys.stderr.flush()
                _wait_for_key()
                return None
            remote_home = home
            remote_cwd = home
        base_local = os.path.abspath(local_cwd)
        srcs = [
            os.path.normpath(os.path.join(base_local, item.rstrip('/')))
            for item in selected
        ]
        dest = remote_cwd
    cmd = transfer_cmd(kssh_argv, direction, srcs, dest)
    return direction, srcs, dest, cmd, remote_cwd, remote_home


def _execute_transfer(cmd: list[str], direction: str, count: int) -> tuple[bool, str]:
    proc = subprocess.run(cmd)
    if proc.returncode == 0:
        dest_side = 'local' if direction == 'download' else 'remote'
        return True, f'Transferred {count} item(s) -> {dest_side}'
    if proc.returncode == 127:
        sys.stderr.write(
            "Error: remote 'kitten' was not found on PATH (exit 127).\n"
            "Check kitty's 'remote_kitty' option in ssh.conf (set 'remote_kitty yes' or 'if-needed').\n"
        )
    else:
        sys.stderr.write(f'Transfer failed with exit status {proc.returncode}.\n')
    sys.stderr.flush()
    _wait_for_key('Press any key to continue...')
    return False, ''


def _run_fzf(
    entries: list[Entry],
    side: str,
    cwd_display: str,
    other_display: str,
    preview_path: str,
    show_hidden: bool,
    sort_mode: str,
    status_msg: str,
) -> tuple[str, list[str], bool]:
    other = 'local' if side == 'remote' else 'remote'
    hidden_state = 'on' if show_hidden else 'off'
    badge = '\x1b[35;1m[REMOTE]\x1b[0m' if side == 'remote' else '\x1b[32;1m[LOCAL]\x1b[0m'
    status_line = f'  |  \x1b[33m{status_msg}\x1b[0m' if status_msg else ''
    header = (
        f'{badge} {cwd_display}  ->  {other}: {other_display}  (hidden: {hidden_state}, sort: {sort_mode}){status_line}\n'
        'Enter: open/send | Tab: mark | ^O: side | ^T: send | ^Y: cmd | ^S: sort | ^P: peek\n'
        '^N: mkdir | ^R: rename | ^D: delete | ^G: home | ^B: back | Alt-.: hidden | Esc: quit'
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
            '--ansi',
            '--multi',
            '--sync',
            '--layout=reverse',
            f'--delimiter={ROW_DELIM}',
            '--with-nth=2',
            '--expect=ctrl-o,ctrl-t,ctrl-n,ctrl-s,ctrl-p,ctrl-r,ctrl-d,ctrl-g,ctrl-b,ctrl-y,alt-.,esc',
            f'--bind={bind_enter}',
            '--preview',
            f'cat -- {shlex.quote(preview_path)}',
            '--preview-label',
            f' {other.upper()}: {other_display} ',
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
    local_home = os.path.expanduser('~')
    remote_home: str | None = None
    local_cwd = os.path.abspath(payload.get('local_cwd') or local_home)
    remote_cwd = payload.get('remote_cwd') or '~'
    side = 'remote'
    show_hidden = False
    sort_mode = 'name'
    status_msg = ''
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
                    remote_home = home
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

                local_display = shorten_home(local_cwd, local_home)
                remote_display = shorten_home(remote_cwd, remote_home)
                if local_entries is None:
                    try:
                        local_entries = local_listing(local_cwd)
                    except OSError as err:
                        _write_side_preview(
                            preview_path, f'LOCAL: {local_display}', None, show_hidden, sort_mode,
                            fallback=f'LOCAL: {local_display}\n(error: {err})',
                        )
                    else:
                        _write_side_preview(
                            preview_path, f'LOCAL: {local_display}', local_entries, show_hidden, sort_mode
                        )
                else:
                    _write_side_preview(
                        preview_path, f'LOCAL: {local_display}', local_entries, show_hidden, sort_mode
                    )
                cur_entries = sort_entries(filter_entries(remote_entries, show_hidden), sort_mode)
                cur_cwd, cur_display, other_display = remote_cwd, remote_display, local_display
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

                local_display = shorten_home(local_cwd, local_home)
                remote_display = shorten_home(remote_cwd, remote_home)
                if remote_entries is None and remote_cwd.startswith('/'):
                    fetched, err = _list_remote(kssh_argv, remote_cwd, control_path)
                    if fetched is None:
                        _write_side_preview(
                            preview_path, f'REMOTE: {remote_display}', None, show_hidden, sort_mode,
                            fallback=f'REMOTE: {remote_display}\n(error: {err})',
                        )
                    else:
                        remote_entries = fetched
                        _write_side_preview(
                            preview_path, f'REMOTE: {remote_display}', remote_entries, show_hidden, sort_mode
                        )
                else:
                    _write_side_preview(
                        preview_path, f'REMOTE: {remote_display}', remote_entries, show_hidden, sort_mode,
                        fallback=f'REMOTE: {remote_display}\n(switch to load)',
                    )

                cur_entries = sort_entries(filter_entries(local_entries, show_hidden), sort_mode)
                cur_cwd, cur_display, other_display = local_cwd, local_display, remote_display

            key, labels, was_marked = _run_fzf(
                cur_entries, side, cur_display, other_display, preview_path, show_hidden, sort_mode, status_msg
            )
            status_msg = ''
            if key in ('', 'esc'):
                return 0
            if key == 'ctrl-o':
                side = 'local' if side == 'remote' else 'remote'
                continue
            if key == 'alt-.':
                show_hidden = not show_hidden
                continue
            if key == 'ctrl-s':
                sort_mode = next_sort_mode(sort_mode)
                status_msg = f'Sort: {sort_mode}'
                continue
            if key == 'ctrl-g':
                if side == 'local':
                    if local_cwd != local_home:
                        prev_local_cwd = local_cwd
                        local_cwd = local_home
                        local_entries = None
                else:
                    if remote_home is None:
                        home, err = _resolve_remote_home(kssh_argv, control_path)
                        if home is None:
                            status_msg = f'Home error: {err}'
                            continue
                        remote_home = home
                    if remote_cwd != remote_home:
                        prev_remote_cwd = remote_cwd
                        remote_cwd = remote_home
                        remote_entries = None
                continue
            if key == 'ctrl-b':
                if side == 'local' and prev_local_cwd is not None:
                    local_cwd, prev_local_cwd = prev_local_cwd, local_cwd
                    local_entries = None
                elif side == 'remote' and prev_remote_cwd is not None:
                    remote_cwd, prev_remote_cwd = prev_remote_cwd, remote_cwd
                    remote_entries = None
                else:
                    status_msg = 'No previous directory'
                continue
            if key == 'ctrl-p':
                if not labels:
                    continue
                content = _peek_item(side, cur_cwd, labels[0], kssh_argv, control_path)
                sys.stderr.write(f'\n--- {labels[0]} ---\n{content}\n')
                sys.stderr.flush()
                _wait_for_key('Press any key to return...')
                continue
            if key == 'ctrl-r':
                if not labels:
                    continue
                ok, msg = _handle_rename(side, cur_cwd, labels[0], kssh_argv, control_path)
                if ok:
                    if side == 'local':
                        local_entries = None
                    else:
                        remote_entries = None
                    status_msg = msg
                continue
            if key == 'ctrl-d':
                ok, msg = _handle_delete(side, cur_cwd, labels, kssh_argv, control_path)
                if ok:
                    if side == 'local':
                        local_entries = None
                    else:
                        remote_entries = None
                    status_msg = msg
                continue
            if key == 'ctrl-n':
                if side == 'remote' and not remote_cwd.startswith('/'):
                    home, err = _resolve_remote_home(kssh_argv, control_path)
                    if home is None:
                        sys.stderr.write(f'Remote error: {err}\n')
                        sys.stderr.flush()
                        _wait_for_key()
                        continue
                    remote_home = home
                    remote_cwd = home
                    cur_cwd = home
                ok, msg = _handle_mkdir(side, cur_cwd, cur_display, kssh_argv, control_path)
                if ok:
                    if side == 'local':
                        local_entries = None
                    else:
                        remote_entries = None
                    status_msg = msg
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
            elif key in ('ctrl-t', 'ctrl-y'):
                selected_for_transfer = [item for item in labels if item != '..']

            if not selected_for_transfer:
                continue

            req = _build_transfer_request(
                side, local_cwd, remote_cwd, remote_home, selected_for_transfer, kssh_argv, control_path
            )
            if req is None:
                continue
            direction, srcs, dest, cmd, remote_cwd, remote_home = req
            if key == 'ctrl-y':
                cmd_str = shlex.join(cmd)
                sys.stderr.write(f'{osc52_copy(cmd_str)}\nDry-run command (copied via OSC 52):\n  {cmd_str}\n')
                sys.stderr.flush()
                _wait_for_key('Press any key to return...')
                status_msg = 'Copied dry-run command'
                continue

            entry_map = {e.label: e for e in cur_entries}
            total_size = format_total_size([entry_map[item] for item in selected_for_transfer if item in entry_map])
            if not _confirm_transfer(direction, srcs, dest, cmd, total_size=total_size):
                continue

            ok, msg = _execute_transfer(cmd, direction, len(selected_for_transfer))
            if ok:
                if direction == 'download':
                    local_entries = None
                else:
                    remote_entries = None
                status_msg = msg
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
