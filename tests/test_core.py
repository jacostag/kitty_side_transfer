import os
import shlex
import tempfile
import unittest

from side_transfer_core import (
    Entry,
    has_remote_command,
    join_remote,
    local_listing,
    parse_fzf_output,
    parse_listing,
    remote_cmd,
    transfer_cmd,
)


class TestCommands(unittest.TestCase):
    def test_remote_cmd_strips_kitten_opts_and_keeps_ssh_opts(self) -> None:
        kssh = [
            'kitten',
            'ssh',
            '--kitten=cwd=/tmp',
            '--kitten',
            'share_connections=yes',
            '-Av',
            '-p',
            '2222',
            '-p2222',
            '-i',
            '/key',
            '-J',
            'jump',
            'user@host',
        ]
        cmd = remote_cmd(kssh, ['ls', '-1Ap', '--', '/a b'])
        self.assertEqual(
            cmd[:13],
            [
                'ssh',
                '-o',
                'BatchMode=yes',
                '-Av',
                '-p',
                '2222',
                '-p2222',
                '-i',
                '/key',
                '-J',
                'jump',
                'user@host',
                '--',
            ],
        )
        self.assertEqual(shlex.split(cmd[-1]), ['ls', '-1Ap', '--', '/a b'])

    def test_remote_cmd_kitty_plus_kitten_prefix_and_quoting(self) -> None:
        kssh = ['kitty', '+kitten', 'ssh', 'localhost']
        inner = ['ls', '-1Ap', '--', "/tmp/it's a \"test\" $HOME"]
        cmd = remote_cmd(kssh, inner)
        self.assertEqual(cmd[:-1], ['ssh', '-o', 'BatchMode=yes', 'localhost', '--'])
        self.assertEqual(shlex.split(cmd[-1]), inner)

    def test_transfer_cmd_download_and_upload(self) -> None:
        kssh = ['kitten', 'ssh', '--kitten=cwd=/r', '-p', '2222', 'user@host']
        dl = transfer_cmd(kssh, 'download', '/r/dir/', '/local/dest')
        self.assertEqual(
            dl[:-1],
            ['kitten', 'ssh', '-t', '--kitten=cwd=/r', '-p', '2222', 'user@host'],
        )
        self.assertEqual(
            shlex.split(dl[-1]),
            ['kitten', 'transfer', '/r/dir', '/local/dest/'],
        )

        ul = transfer_cmd(kssh, 'upload', '/local/file', '/r/dest/')
        self.assertEqual(
            ul[:-1],
            ['kitten', 'ssh', '-t', '--kitten=cwd=/r', '-p', '2222', 'user@host'],
        )
        self.assertEqual(
            shlex.split(ul[-1]),
            ['kitten', 'transfer', '--direction=upload', '/local/file', '/r/dest/'],
        )

    def test_transfer_cmd_no_duplicate_t_and_quotes_specials(self) -> None:
        src = "/tmp/my file's \"dir\" $HOME/"
        dest = "/dst/sub dir $USER"
        for kssh in (
            ['kitten', 'ssh', '-t', 'host'],
            ['kitten', 'ssh', '-4t', 'host'],
        ):
            cmd = transfer_cmd(kssh, 'upload', src, dest)
            self.assertEqual(cmd[:-1], kssh)
            self.assertEqual(
                shlex.split(cmd[-1]),
                [
                    'kitten',
                    'transfer',
                    '--direction=upload',
                    src.rstrip('/'),
                    f'{dest}/',
                ],
            )

    def test_command_validation_and_embedded_remote_cmd(self) -> None:
        self.assertFalse(has_remote_command(['kitten', 'ssh', 'host']))
        self.assertTrue(has_remote_command(['kitten', 'ssh', 'host', 'echo', 'hi']))
        self.assertFalse(has_remote_command(['kitten', 'ssh', '-p', '22', '--', 'host']))

        with self.assertRaises(ValueError):
            remote_cmd(['kitten', 'ssh', 'host', 'uptime'], ['ls'])
        with self.assertRaises(ValueError):
            transfer_cmd(['kitten', 'ssh', 'host', 'uptime'], 'download', '/a', '/b')
        with self.assertRaises(ValueError):
            transfer_cmd(['kitten', 'ssh', 'host'], 'download', 'rel/a', '/b')
        with self.assertRaises(ValueError):
            transfer_cmd(['kitten', 'ssh', 'host'], 'upload', '/a', 'rel/b')
        with self.assertRaises(ValueError):
            transfer_cmd(['kitten', 'ssh', 'host'], 'sideways', '/a', '/b')
        with self.assertRaises(ValueError):
            remote_cmd(['kitten', 'ssh'], ['ls'])


class TestListings(unittest.TestCase):
    def test_parse_listing_sorts_dirs_first_and_handles_crlf(self) -> None:
        raw = 'z.txt\r\n.env\r\nBeta/\r\nalpha/\r\n./\r\n../\r\nA.txt\r\n\r\n'
        entries = parse_listing(raw, '/home/user')
        self.assertEqual(
            entries,
            [
                Entry('..', True),
                Entry('alpha', True),
                Entry('Beta', True),
                Entry('.env', False),
                Entry('A.txt', False),
                Entry('z.txt', False),
            ],
        )
        self.assertEqual(
            [e.label for e in entries],
            ['..', 'alpha/', 'Beta/', '.env', 'A.txt', 'z.txt'],
        )

    def test_parse_listing_empty_and_root(self) -> None:
        self.assertEqual(parse_listing('', '/tmp/empty'), [Entry('..', True)])
        self.assertEqual(parse_listing('', '/'), [])
        self.assertEqual(parse_listing('etc/\nbin\n', '/'), [Entry('etc', True), Entry('bin', False)])

    def test_local_listing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, 'Sub'))
            os.mkdir(os.path.join(tmp, 'aaa'))
            open(os.path.join(tmp, '.hidden'), 'w').close()
            open(os.path.join(tmp, 'file.txt'), 'w').close()
            self.assertEqual(
                local_listing(tmp),
                [
                    Entry('..', True),
                    Entry('aaa', True),
                    Entry('Sub', True),
                    Entry('.hidden', False),
                    Entry('file.txt', False),
                ],
            )
            empty = os.path.join(tmp, 'aaa')
            self.assertEqual(local_listing(empty), [Entry('..', True)])
        self.assertNotIn(Entry('..', True), local_listing('/'))

    def test_join_remote(self) -> None:
        self.assertEqual(join_remote('/a//b/', 'docs/'), '/a/b/docs')
        self.assertEqual(join_remote('/a/b', 'file.txt'), '/a/b/file.txt')
        self.assertEqual(join_remote('/a/b', '..'), '/a')
        self.assertEqual(join_remote('/a', '..'), '/')
        self.assertEqual(join_remote('/', '..'), '/')
        self.assertEqual(join_remote('/', 'etc/'), '/etc')


class TestFzfOutput(unittest.TestCase):
    def test_parse_fzf_output(self) -> None:
        self.assertEqual(parse_fzf_output('tab\ndocs/\n'), ('tab', 'docs/'))
        self.assertEqual(parse_fzf_output('tab\n'), ('tab', ''))
        self.assertEqual(parse_fzf_output('ctrl-t\n  spaced file  \n'), ('ctrl-t', '  spaced file  '))
        self.assertEqual(parse_fzf_output('esc\nitem\n'), ('esc', 'item'))
        self.assertEqual(parse_fzf_output('esc\n'), ('esc', ''))
        self.assertEqual(parse_fzf_output('\ndocs/\n'), ('enter', 'docs/'))
        self.assertEqual(parse_fzf_output('\n'), ('enter', ''))
        self.assertEqual(parse_fzf_output(''), ('', ''))


if __name__ == '__main__':
    unittest.main()
