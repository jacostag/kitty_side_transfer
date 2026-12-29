"""Pure stdlib helpers for the kitty side-transfer overlay."""

import base64
from collections.abc import Sequence
import os
import posixpath
import re
import shlex
import stat
from typing import NamedTuple

_SSH_ARG_OPTS = frozenset('BbcDEeFIiJLlmOoPpQRSWw')

ROW_DELIM = '\x1f'
MARKED_SENTINEL = '__marked__'
LIST_SEP = '\x1e'

REMOTE_LIST_SCRIPT = (
    'cd -- "$1" || exit 1; '
    'LC_ALL=C ls -lnAp --time-style=+%s 2>/dev/null || LC_ALL=C ls -lnAp; '
    'printf "\\036\\n"; '
    'for f in .* *; do [ -L "$f" ] && [ -d "$f" ] && printf "%s\\n" "$f"; done; '
    'exit 0'
)

SORT_MODES = ('name', 'size', 'mtime')

_LS_LINE_RE = re.compile(
    r'^([bcdflps-])\S+\s+\d+\s+\d+\s+\d+\s+(\d+|\d+,\s*\d+)\s+'
    r'(?:(\d{9,})|[A-Za-z]{3}\s+\d+\s+(?:\d{2}:\d{2}|\d{4}))\s(.*)$'
)


class Entry(NamedTuple):
    name: str
    is_dir: bool
    size: int | None = None
    mtime: int | None = None

    @property
    def label(self) -> str:
        if self.name == '..':
            return '..'
        return f'{self.name}/' if self.is_dir else self.name


def extract_control_path(cmdline: Sequence[str]) -> str | None:
    i = 0
    n = len(cmdline)
    while i < n:
        arg = cmdline[i]
        val: str | None = None
        if arg == '-o' and i + 1 < n:
            val = cmdline[i + 1]
            i += 2
        elif arg.startswith('-o') and len(arg) > 2:
            val = arg[2:]
            i += 1
        else:
            i += 1
            continue
        if val.lower().startswith('controlpath='):
            path = val.split('=', 1)[1].strip()
            if path:
                return path
    return None


def format_size(size: int | None) -> str:
    if size is None or size < 0:
        return '-'
    if size < 1024:
        return f'{size}B'
    value = float(size)
    for unit in ('K', 'M', 'G', 'T', 'P'):
        value /= 1024.0
        if value < 1024.0 or unit == 'P':
            return f'{value:.1f}{unit}' if value < 10 else f'{value:.0f}{unit}'
    return f'{value:.0f}P'


def shorten_home(path: str, home: str | None) -> str:
    if not home or not home.startswith('/'):
        return path
    base = home.rstrip('/')
    if not base:
        return path
    if path == base:
        return '~'
    if path.startswith(base + '/'):
        return '~' + path[len(base):]
    return path


def format_total_size(entries: Sequence[Entry]) -> str | None:
    sizes = [e.size for e in entries if e.size is not None]
    if not sizes:
        return None
    return format_size(sum(sizes))


def next_sort_mode(mode: str) -> str:
    try:
        return SORT_MODES[(SORT_MODES.index(mode) + 1) % len(SORT_MODES)]
    except ValueError:
        return SORT_MODES[0]


def sort_entries(entries: Sequence[Entry], mode: str = 'name') -> list[Entry]:
    parent = [e for e in entries if e.name == '..']
    rest = [e for e in entries if e.name != '..']
    if mode == 'size':
        rest.sort(key=lambda e: (not e.is_dir, -(e.size if e.size is not None else -1), e.name.lower(), e.name))
    elif mode == 'mtime':
        rest.sort(key=lambda e: (not e.is_dir, -(e.mtime if e.mtime is not None else -1), e.name.lower(), e.name))
    else:
        rest.sort(key=lambda e: (not e.is_dir, e.name.lower(), e.name))
    return parent + rest


def osc52_copy(text: str) -> str:
    encoded = base64.b64encode(text.encode('utf-8')).decode('ascii')
    return f'\x1b]52;c;{encoded}\x07'


def _display_label(entry: Entry) -> str:
    return f'\x1b[36m{entry.label}\x1b[0m' if entry.is_dir and entry.name != '..' else entry.label


def format_entry_row(entry: Entry) -> str:
    sz = f'\x1b[2m{format_size(entry.size):>6}\x1b[0m'
    return f'{entry.label}{ROW_DELIM}{sz}  {_display_label(entry)}'


def format_preview_lines(entries: Sequence[Entry], header: str) -> str:
    if not entries:
        return f'{header}\n(empty)'
    lines = [header]
    lines.extend(f'\x1b[2m{format_size(e.size):>6}\x1b[0m  {_display_label(e)}' for e in entries)
    return '\n'.join(lines)


def filter_entries(entries: Sequence[Entry], show_hidden: bool) -> list[Entry]:
    if show_hidden:
        return list(entries)
    return [e for e in entries if e.name == '..' or not e.name.startswith('.')]


def validate_mkdir_name(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError('directory name must not be empty')
    if cleaned.startswith('/'):
        raise ValueError('directory path must be relative')
    if any(ch in cleaned for ch in ('\x00', '\n', '\r')):
        raise ValueError('directory name contains invalid control characters')
    trimmed = cleaned.rstrip('/')
    if not trimmed:
        raise ValueError('directory path must be relative')
    parts = trimmed.split('/')
    if any(p in ('', '.', '..') for p in parts):
        raise ValueError('directory path must not contain empty, ".", or ".." segments')
    return '/'.join(parts)


def validate_rename_name(raw: str) -> str:
    cleaned = validate_mkdir_name(raw)
    if '/' in cleaned:
        raise ValueError('new name must not contain "/"')
    return cleaned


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


def remote_cmd(
    kssh_argv: Sequence[str],
    argv: Sequence[str],
    control_path: str | None = None,
) -> list[str]:
    if not argv:
        raise ValueError('remote command must not be empty')
    _, _, ssh_args, _, has_remote = _parse_kssh_argv(kssh_argv)
    if has_remote:
        raise ValueError('ssh cmdline already contains a remote command')
    opts = ['-o', 'BatchMode=yes']
    if control_path:
        opts.extend(('-o', f'ControlPath={control_path}', '-o', 'ControlMaster=no'))
    return ['ssh', *opts, *ssh_args, '--', shlex.join(argv)]


def transfer_cmd(
    kssh_argv: Sequence[str],
    direction: str,
    srcs: str | Sequence[str],
    dest: str,
) -> list[str]:
    if direction not in ('download', 'upload'):
        raise ValueError(f'invalid direction: {direction}')
    src_list = [srcs] if isinstance(srcs, str) else list(srcs)
    if not src_list:
        raise ValueError('at least one source path is required')
    if not dest.startswith('/') or any(not s.startswith('/') for s in src_list):
        raise ValueError('src and dest must be absolute paths')
    prefix, tail, _, has_t, has_remote = _parse_kssh_argv(kssh_argv)
    if has_remote:
        raise ValueError('ssh cmdline already contains a remote command')
    norm_srcs = [s.rstrip('/') or '/' for s in src_list]
    dest_path = dest if dest.endswith('/') else f'{dest}/'
    inner = ['kitten', 'transfer']
    if direction == 'upload':
        inner.append('--direction=upload')
    inner.extend((*norm_srcs, dest_path))
    return [*prefix, *([] if has_t else ['-t']), *tail, shlex.join(inner)]


def _sorted_entries(entries: list[Entry], is_root: bool) -> list[Entry]:
    entries.sort(key=lambda e: (not e.is_dir, e.name.lower(), e.name))
    if not is_root:
        entries.insert(0, Entry('..', True))
    return entries


def parse_listing(text: str, cwd: str) -> list[Entry]:
    ls_part, _, sym_part = text.partition(LIST_SEP)
    dir_symlinks = {
        line.rstrip('\r') for line in sym_part.splitlines() if line.rstrip('\r')
    }
    entries: list[Entry] = []
    for raw in ls_part.splitlines():
        line = raw.rstrip('\r')
        if not line or line.startswith('total '):
            continue
        m = _LS_LINE_RE.match(line)
        if not m:
            continue
        ftype, sz_str, ts_str, rest = m.groups()
        mtime = int(ts_str) if ts_str else None
        if ftype == 'l':
            name: str | None = None
            for sym in dir_symlinks:
                if rest.startswith(f'{sym} -> '):
                    name = sym
                    break
            if name is None:
                name = rest.split(' -> ', 1)[0]
            if not name or name in ('.', '..'):
                continue
            entries.append(Entry(name, name in dir_symlinks, None, mtime))
        else:
            is_dir = ftype == 'd' or rest.endswith('/')
            name = rest[:-1] if rest.endswith('/') else rest
            if not name or name in ('.', '..'):
                continue
            size = None if (is_dir or ',' in sz_str) else int(sz_str)
            entries.append(Entry(name, is_dir, size, mtime))
    return _sorted_entries(entries, posixpath.normpath(cwd or '/') == '/')


def local_listing(path: str) -> list[Entry]:
    entries: list[Entry] = []
    with os.scandir(path) as it:
        for de in it:
            is_dir = de.is_dir()
            size: int | None = None
            mtime: int | None = None
            try:
                st = de.stat()
                mtime = int(st.st_mtime)
                if not is_dir and stat.S_ISREG(st.st_mode):
                    size = st.st_size
            except OSError:
                pass
            entries.append(Entry(de.name, is_dir, size, mtime))
    return _sorted_entries(entries, os.path.normpath(os.path.abspath(path)) == '/')


def join_remote(cwd: str, name: str) -> str:
    base = posixpath.normpath(cwd or '/')
    clean = name if name == '/' else name.rstrip('/')
    if clean == '..':
        return posixpath.dirname(base)
    return posixpath.normpath(posixpath.join(base, clean))


def parse_fzf_output(stdout: str) -> tuple[str, list[str], bool]:
    lines = stdout.splitlines()
    if not lines:
        return ('', [], False)
    key = lines[0] or 'enter'
    rest = lines[1:]
    was_marked = False
    if key == MARKED_SENTINEL:
        key = 'enter'
        was_marked = True
    elif rest and rest[0] == MARKED_SENTINEL:
        was_marked = True
        rest = rest[1:]
    labels = [line.split(ROW_DELIM, 1)[0] for line in rest if line]
    if len(labels) > 1:
        was_marked = True
    return (key, labels, was_marked)
