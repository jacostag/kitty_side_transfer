"""Overlay UI loop for kitty side transfer using fzf."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import termios
import tty
from typing import Any

# kitty +launch uses runpy.run_path, which does not add the script dir to sys.path.
_HERE = os.path.dirname(os.path.realpath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from side_transfer_core import (
    Entry,
    join_remote,
    local_listing,
    parse_fzf_output,
    parse_listing,
    remote_cmd,
    transfer_cmd,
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


def _confirm_transfer(direction: str, src: str, dest: str, cmd: list[str]) -> bool:
    label = 'Download (remote -> local)' if direction == 'download' else 'Upload (local -> remote)'
    dest_display = dest if dest.endswith('/') else f'{dest}/'
    sys.stderr.write(
        f'\n{label}\n'
        f'  Source:      {src}\n'
        f'  Destination: {dest_display}\n'
        f'  Command:     {shlex.join(cmd)}\n'
        f'Proceed? [y/N] '
    )
    sys.stderr.flush()

    if not sys.stdin.isatty():
        return sys.stdin.readline().strip().lower() in ('y', 'yes')

    buf: list[str] = []
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        while True:
            ch = sys.stdin.read(1)
            if ch in ('\x1b', '\x03', '\x04'):
                sys.stderr.write('N\r\n')
                sys.stderr.flush()
                return False
            if ch in ('\r', '\n'):
                sys.stderr.write('\r\n')
                sys.stderr.flush()
                return ''.join(buf).strip().lower() in ('y', 'yes')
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


def _remote_run(kssh_argv: list[str], argv: list[str]) -> tuple[bool, str, str]:
    proc = subprocess.run(
        remote_cmd(kssh_argv, argv),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return proc.returncode == 0, proc.stdout, proc.stderr.strip()


def _resolve_remote_home(kssh_argv: list[str]) -> tuple[str | None, str]:
    ok, out, err = _remote_run(kssh_argv, ['pwd'])
    home = out.strip()
    if ok and home.startswith('/'):
        return home, ''
    return None, err or 'failed to resolve remote home directory'


def _list_remote(kssh_argv: list[str], cwd: str) -> tuple[list[Entry] | None, str]:
    ok, out, err = _remote_run(kssh_argv, ['ls', '-1Ap', '--', cwd])
    if ok:
        return parse_listing(out, cwd), ''
    return None, err or f'failed to list remote directory: {cwd}'


def _run_fzf(entries: list[Entry], side: str, cwd: str, other_cwd: str) -> tuple[str, str]:
    other = 'local' if side == 'remote' else 'remote'
    header = (
        f'[{side.upper()}] {cwd}  ->  {other}: {other_cwd}\n'
        'Enter: open  |  Tab: switch side  |  Ctrl-T: transfer  |  Esc: quit'
    )
    data = '\n'.join(e.label for e in entries) + ('\n' if entries else '')
    proc = subprocess.run(
        [
            'fzf',
            '--no-multi',
            '--layout=reverse',
            '--expect=tab,ctrl-t,esc',
            '--header',
            header,
            '--prompt',
            f'{side}> ',
        ],
        input=data,
        stdout=subprocess.PIPE,
        text=True,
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
    sys.stderr.write('Press [r] to retry, [Tab] to switch to local, or [q/Esc] to quit: ')
    sys.stderr.flush()
    ch = _read_key()
    sys.stderr.write('\n')
    sys.stderr.flush()
    if ch in ('r', 'R'):
        return 'retry'
    if ch == '\t':
        return 'switch'
    return 'quit'


def run_overlay(payload: dict[str, Any]) -> int:
    kssh_argv = payload['kssh_argv']
    local_cwd = os.path.abspath(payload.get('local_cwd') or os.path.expanduser('~'))
    remote_cwd = payload.get('remote_cwd') or '~'
    side = 'remote'
    prev_remote_cwd: str | None = None
    prev_local_cwd: str | None = None

    while True:
        if side == 'remote':
            if not remote_cwd.startswith('/'):
                home, err = _resolve_remote_home(kssh_argv)
                if home is None:
                    action = _remote_error_action(err, has_prev=False)
                    if action == 'retry':
                        continue
                    if action == 'switch':
                        side = 'local'
                        continue
                    return 1
                remote_cwd = home
            entries, err = _list_remote(kssh_argv, remote_cwd)
            if entries is None:
                action = _remote_error_action(err, has_prev=prev_remote_cwd is not None)
                if action == 'back' and prev_remote_cwd is not None:
                    remote_cwd = prev_remote_cwd
                    prev_remote_cwd = None
                    continue
                if action == 'retry':
                    continue
                if action == 'switch':
                    side = 'local'
                    continue
                return 1
            cur_cwd, other_cwd = remote_cwd, local_cwd
        else:
            try:
                entries = local_listing(local_cwd)
            except OSError as err:
                sys.stderr.write(f'Local listing error: {err}\n')
                sys.stderr.flush()
                _wait_for_key()
                if prev_local_cwd is not None:
                    local_cwd = prev_local_cwd
                    prev_local_cwd = None
                    continue
                return 1
            cur_cwd, other_cwd = local_cwd, remote_cwd

        key, selection = _run_fzf(entries, side, cur_cwd, other_cwd)
        if key in ('', 'esc'):
            return 0
        if key == 'tab':
            side = 'local' if side == 'remote' else 'remote'
            continue
        if key == 'enter':
            if not selection:
                continue
            if selection == '..':
                if side == 'remote':
                    prev_remote_cwd = remote_cwd
                    remote_cwd = join_remote(remote_cwd, '..')
                else:
                    prev_local_cwd = local_cwd
                    local_cwd = os.path.dirname(os.path.normpath(local_cwd))
            elif selection.endswith('/'):
                if side == 'remote':
                    prev_remote_cwd = remote_cwd
                    remote_cwd = join_remote(remote_cwd, selection)
                else:
                    prev_local_cwd = local_cwd
                    local_cwd = os.path.normpath(os.path.join(local_cwd, selection.rstrip('/')))
            continue
        if key == 'ctrl-t':
            if not selection or selection == '..':
                continue
            if side == 'remote':
                direction = 'download'
                src = join_remote(remote_cwd, selection)
                dest = os.path.abspath(local_cwd)
            else:
                direction = 'upload'
                if not remote_cwd.startswith('/'):
                    home, err = _resolve_remote_home(kssh_argv)
                    if home is None:
                        sys.stderr.write(f'Remote error: {err}\n')
                        sys.stderr.flush()
                        _wait_for_key()
                        continue
                    remote_cwd = home
                src = os.path.normpath(os.path.join(os.path.abspath(local_cwd), selection.rstrip('/')))
                dest = remote_cwd

            cmd = transfer_cmd(kssh_argv, direction, src, dest)
            if not _confirm_transfer(direction, src, dest, cmd):
                continue

            proc = subprocess.run(cmd)
            if proc.returncode == 0:
                return 0
            if proc.returncode == 127:
                sys.stderr.write(
                    "Error: remote 'kitten' was not found on PATH (exit 127).\n"
                    "Check kitty's 'remote_kitty' option in ssh.conf (set 'remote_kitty yes' or 'if-needed').\n"
                )
            else:
                sys.stderr.write(f'Transfer failed with exit status {proc.returncode}.\n')
            sys.stderr.flush()
            _wait_for_key('Press any key to close...')
            return proc.returncode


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
