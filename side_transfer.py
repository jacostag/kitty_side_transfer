"""Kitty custom kitten entry point for side transfer (glue only)."""

import json
import os
import subprocess
import sys
from typing import Any

from kittens.tui.handler import result_handler
from kitty.constants import kitty_exe
from kitty.utils import path_from_osc7_url

# Top-level import required: kittens/runner.py restores sys.path after import
# and execs custom .py kittens without __file__.
import side_transfer_core

_UI_PATH = os.path.join(
    os.path.dirname(os.path.realpath(side_transfer_core.__file__)),
    'side_transfer_ui.py',
)


def main(args: list[str]) -> None:
    pass


@result_handler(no_ui=True)
def handle_result(args: list[str], answer: str, target_window_id: int, boss: Any) -> None:
    window = boss.window_id_map.get(target_window_id)
    if window is None:
        return

    pid, kssh_argv = window.ssh_kitten_cmdline_with_pid()
    if not kssh_argv:
        boss.show_error(
            'Side transfer requires kitten ssh',
            'The active window is not running `kitten ssh`. Local shells, plain ssh, mosh, and tmux are not supported.',
        )
        return

    try:
        embedded = side_transfer_core.has_remote_command(kssh_argv)
    except ValueError as err:
        boss.show_error('Side transfer unsupported session', str(err))
        return
    if embedded:
        boss.show_error(
            'Side transfer unsupported session',
            'The active `kitten ssh` window was started with an embedded remote command, which is not supported.',
        )
        return

    local_cwd = os.path.expanduser('~')
    if pid > 0:
        try:
            candidate = os.readlink(f'/proc/{pid}/cwd')
            if os.path.isdir(candidate):
                local_cwd = candidate
        except OSError:
            if sys.platform == 'darwin':
                try:
                    out = subprocess.check_output(
                        ('lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'),
                        stderr=subprocess.DEVNULL,
                        text=True,
                    )
                    for line in out.splitlines():
                        if line.startswith('n') and os.path.isdir(line[1:]):
                            local_cwd = line[1:]
                            break
                except (OSError, subprocess.SubprocessError):
                    pass

    remote_cwd = '~'
    if window.at_prompt and window.screen.last_reported_cwd:
        reported = path_from_osc7_url(window.screen.last_reported_cwd)
        if reported:
            remote_cwd = reported

    control_path: str | None = None
    fg_procs = getattr(getattr(window, 'child', None), 'foreground_processes', ())
    for proc in sorted(fg_procs, key=lambda p: p.get('pid', 0), reverse=True):
        candidate = side_transfer_core.extract_control_path(proc.get('cmdline') or ())
        if candidate:
            control_path = candidate
            break

    payload = json.dumps({
        'kssh_argv': kssh_argv,
        'local_cwd': local_cwd,
        'remote_cwd': remote_cwd,
        'control_path': control_path,
    })
    boss.call_remote_control(
        window,
        ('launch', '--type=overlay', '--cwd', local_cwd, kitty_exe(), '+launch', _UI_PATH, payload),
    )
