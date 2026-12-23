"""Pure stdlib helpers for the kitty side-transfer overlay."""

from collections.abc import Sequence
import os
import posixpath
import shlex
from typing import NamedTuple

_SSH_ARG_OPTS = frozenset('BbcDEeFIiJLlmOoPpQRSWw')


class Entry(NamedTuple):
    name: str
    is_dir: bool

    @property
    def label(self) -> str:
        if self.name == '..':
            return '..'
        return f'{self.name}/' if self.is_dir else self.name


def _parse_kssh_argv(
    kssh_argv: Sequence[str],
) -> tuple[list[str], list[str], list[str], bool, bool]:
    argv = list(kssh_argv)
    try:
        idx = argv.index('ssh', 1)
    except ValueError as err:
        raise ValueError('not a kitten ssh cmdline') from err

    prefix = argv[: idx + 1]
    tail = argv[idx + 1 :]
    ssh_args: list[str] = []
    host: str | None = None
    has_t = False
    has_remote_cmd = False
    after_dd = False

    i = 0
    while i < len(tail):
        arg = tail[i]
        if host is not None:
            has_remote_cmd = True
            break
        if not after_dd:
            if arg == '--':
                after_dd = True
                i += 1
                continue
            if arg == '--kitten':
                if i + 1 >= len(tail):
                    raise ValueError('missing value for --kitten')
                i += 2
                continue
            if arg.startswith('--kitten='):
                i += 1
                continue
            if arg.startswith('-') and len(arg) > 1:
                for j, ch in enumerate(arg[1:]):
                    if ch == 't':
                        has_t = True
                    if ch in _SSH_ARG_OPTS:
                        if j == len(arg) - 2:
                            if i + 1 >= len(tail):
                                raise ValueError(f'missing argument for {arg}')
                            ssh_args.extend((arg, tail[i + 1]))
                            i += 2
                        else:
                            ssh_args.append(arg)
                            i += 1
                        break
                else:
                    ssh_args.append(arg)
                    i += 1
                continue
        host = arg
        ssh_args.append(arg)
        i += 1

    if host is None:
        raise ValueError('missing ssh destination')
    return prefix, tail, ssh_args, has_t, has_remote_cmd


def has_remote_command(kssh_argv: Sequence[str]) -> bool:
    return _parse_kssh_argv(kssh_argv)[4]


def remote_cmd(kssh_argv: Sequence[str], argv: Sequence[str]) -> list[str]:
    if not argv:
        raise ValueError('remote command must not be empty')
    _, _, ssh_args, _, has_remote = _parse_kssh_argv(kssh_argv)
    if has_remote:
        raise ValueError('ssh cmdline already contains a remote command')
    return ['ssh', '-o', 'BatchMode=yes', *ssh_args, '--', shlex.join(argv)]


def transfer_cmd(
    kssh_argv: Sequence[str], direction: str, src: str, dest: str
) -> list[str]:
    if direction not in ('download', 'upload'):
        raise ValueError(f'invalid direction: {direction}')
    if not src.startswith('/') or not dest.startswith('/'):
        raise ValueError('src and dest must be absolute paths')
    prefix, tail, _, has_t, has_remote = _parse_kssh_argv(kssh_argv)
    if has_remote:
        raise ValueError('ssh cmdline already contains a remote command')
    src_path = src.rstrip('/') or '/'
    dest_path = dest if dest.endswith('/') else f'{dest}/'
    inner = ['kitten', 'transfer']
    if direction == 'upload':
        inner.append('--direction=upload')
    inner.extend((src_path, dest_path))
    return [*prefix, *([] if has_t else ['-t']), *tail, shlex.join(inner)]


def _sorted_entries(entries: list[Entry], is_root: bool) -> list[Entry]:
    entries.sort(key=lambda e: (not e.is_dir, e.name.lower(), e.name))
    if not is_root:
        entries.insert(0, Entry('..', True))
    return entries


def parse_listing(text: str, cwd: str) -> list[Entry]:
    entries: list[Entry] = []
    for raw in text.splitlines():
        line = raw.rstrip('\r')
        if not line or line in ('.', '..', './', '../'):
            continue
        if line.endswith('/'):
            entries.append(Entry(line[:-1], True))
        else:
            entries.append(Entry(line, False))
    return _sorted_entries(entries, posixpath.normpath(cwd or '/') == '/')


def local_listing(path: str) -> list[Entry]:
    entries: list[Entry] = []
    with os.scandir(path) as it:
        for de in it:
            entries.append(Entry(de.name, de.is_dir()))
    return _sorted_entries(entries, os.path.normpath(os.path.abspath(path)) == '/')


def join_remote(cwd: str, name: str) -> str:
    base = posixpath.normpath(cwd or '/')
    clean = name if name == '/' else name.rstrip('/')
    if clean == '..':
        return posixpath.dirname(base)
    return posixpath.normpath(posixpath.join(base, clean))


def parse_fzf_output(stdout: str) -> tuple[str, str]:
    lines = stdout.splitlines()
    if not lines:
        return ('', '')
    return (lines[0] or 'enter', lines[1] if len(lines) > 1 else '')
