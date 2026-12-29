import os
import shlex
import tempfile
import unittest

from side_transfer_core import (
    Entry,
    LIST_SEP,
    MARKED_SENTINEL,
    ROW_DELIM,
    extract_control_path,
    filter_entries,
    format_entry_row,
    format_preview_lines,
    format_size,
    has_remote_command,
    join_remote,
    local_listing,
    parse_fzf_output,
    parse_listing,
    remote_cmd,
    transfer_cmd,
    validate_mkdir_name,
)


class TestCommands(unittest.TestCase):
    def test_extract_control_path(self) -> None:
        self.assertEqual(
            extract_control_path(['ssh', '-o', 'ControlPath=/tmp/cm.sock', 'host']),
            '/tmp/cm.sock',
        )
        self.assertEqual(
            extract_control_path(['ssh', '-oControlPath=/tmp/cm2.sock', 'host']),
            '/tmp/cm2.sock',
        )
        self.assertEqual(
            extract_control_path(['ssh', '-o', 'controlpath=/tmp/lower.sock', 'host']),
            '/tmp/lower.sock',
        )
        self.assertIsNone(extract_control_path(['ssh', '-o', 'BatchMode=yes', 'host']))
        self.assertIsNone(extract_control_path(['ssh', '-o', 'ControlPath=', 'host']))
        self.assertIsNone(extract_control_path(['ssh', 'host']))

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

    def test_remote_cmd_with_control_path(self) -> None:
        kssh = ['kitten', 'ssh', '-p', '2222', 'user@host']
        cmd = remote_cmd(kssh, ['pwd'], control_path='/run/user/1000/kssh.sock')
        self.assertEqual(
            cmd[:-1],
            [
                'ssh',
                '-o',
                'BatchMode=yes',
                '-o',
                'ControlPath=/run/user/1000/kssh.sock',
                '-o',
                'ControlMaster=no',
                '-p',
                '2222',
                'user@host',
                '--',
            ],
        )
        self.assertEqual(shlex.split(cmd[-1]), ['pwd'])

    def test_remote_cmd_kitty_plus_kitten_prefix_and_quoting(self) -> None:
        kssh = ['kitty', '+kitten', 'ssh', 'localhost']
        inner = ['ls', '-1Ap', '--', "/tmp/it's a \"test\" $HOME"]
        cmd = remote_cmd(kssh, inner)
        self.assertEqual(cmd[:-1], ['ssh', '-o', 'BatchMode=yes', 'localhost', '--'])
        self.assertEqual(shlex.split(cmd[-1]), inner)

    def test_transfer_cmd_download_and_upload_single_and_multi(self) -> None:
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

        ul_multi = transfer_cmd(
            kssh,
            'upload',
            ['/local/one.txt', "/local/two file's/", '/local/dir/'],
            '/r/dest',
        )
        self.assertEqual(
            ul_multi[:-1],
            ['kitten', 'ssh', '-t', '--kitten=cwd=/r', '-p', '2222', 'user@host'],
        )
        self.assertEqual(
            shlex.split(ul_multi[-1]),
            [
                'kitten',
                'transfer',
                '--direction=upload',
                '/local/one.txt',
                "/local/two file's",
                '/local/dir',
                '/r/dest/',
            ],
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
            transfer_cmd(['kitten', 'ssh', 'host'], 'download', [], '/b')
        with self.assertRaises(ValueError):
            transfer_cmd(['kitten', 'ssh', 'host'], 'download', 'rel/a', '/b')
        with self.assertRaises(ValueError):
            transfer_cmd(['kitten', 'ssh', 'host'], 'upload', ['/a', 'rel/b'], '/c')
        with self.assertRaises(ValueError):
            transfer_cmd(['kitten', 'ssh', 'host'], 'sideways', '/a', '/b')
        with self.assertRaises(ValueError):
            remote_cmd(['kitten', 'ssh'], ['ls'])


class TestFormattingAndValidation(unittest.TestCase):
    def test_format_size(self) -> None:
        self.assertEqual(format_size(None), '-')
        self.assertEqual(format_size(-1), '-')
        self.assertEqual(format_size(0), '0B')
        self.assertEqual(format_size(512), '512B')
        self.assertEqual(format_size(1500), '1.5K')
        self.assertEqual(format_size(10 * 1024), '10K')
        self.assertEqual(format_size(5 * 1024 * 1024), '5.0M')
        self.assertEqual(format_size(2 * 1024**3), '2.0G')

    def test_format_entry_row_and_preview(self) -> None:
        row = format_entry_row(Entry('notes.txt', False, 1500))
        self.assertEqual(row, f'notes.txt{ROW_DELIM}\x1b[2m  1.5K\x1b[0m  notes.txt')
        dir_row = format_entry_row(Entry('docs', True))
        self.assertEqual(dir_row, f'docs/{ROW_DELIM}\x1b[2m     -\x1b[0m  \x1b[36mdocs/\x1b[0m')
        self.assertEqual(
            format_preview_lines([Entry('..', True), Entry('a.txt', False, 42)], 'LOCAL: /tmp'),
            'LOCAL: /tmp\n\x1b[2m     -\x1b[0m  ..\n\x1b[2m   42B\x1b[0m  a.txt',
        )
        self.assertEqual(format_preview_lines([], 'LOCAL: /tmp'), 'LOCAL: /tmp\n(empty)')

    def test_filter_entries(self) -> None:
        entries = [Entry('..', True), Entry('.env', False, 10), Entry('docs', True), Entry('a.txt', False, 1)]
        self.assertEqual(filter_entries(entries, False), [Entry('..', True), Entry('docs', True), Entry('a.txt', False, 1)])
        self.assertEqual(filter_entries(entries, True), entries)

    def test_validate_mkdir_name(self) -> None:
        self.assertEqual(validate_mkdir_name('exports'), 'exports')
        self.assertEqual(validate_mkdir_name('  exports/2026/  '), 'exports/2026')
        for bad in ('', '   ', '/abs', '/', '.', '..', 'a/../b', 'a/./b', 'a//b', 'a\nb'):
            with self.assertRaises(ValueError, msg=repr(bad)):
                validate_mkdir_name(bad)


class TestListings(unittest.TestCase):
    def test_parse_listing_gnu_bsd_busybox_spaces_symlinks_and_devices(self) -> None:
        raw = (
            'total 24\r\n'
            'drwxr-xr-x 2 1000 1000 4096 Dec 23 16:06 Beta/\r\n'
            'drwxr-xr-x. 2 0 0 4096 Jan  5  2024 alpha/\r\n'
            '-rw-r--r-- 1 1000 1000 1500 Dec 23 16:06   lead space.txt\r\n'
            '-rw-r--r-- 1 1000 1000 42 Dec 23 16:06 .env\r\n'
            'crw-rw-rw- 1 0 0 1, 3 Dec 23 16:06 null\r\n'
            'lrwxrwxrwx 1 1000 1000 10 Dec 23 16:06 link_to_dir -> /tmp/alpha\r\n'
            'lrwxrwxrwx 1 1000 1000 10 Dec 23 16:06 link_to_file -> /tmp/a\r\n'
            'lrwxrwxrwx 1 1000 1000 10 Dec 23 16:06 broken_link -> /nope\r\n'
            'lrwxrwxrwx 1 1000 1000 12 Dec 23 16:06 tricky -> a -> b\r\n'
            f'{LIST_SEP}\r\n'
            'link_to_dir\r\n'
            'tricky\r\n'
        )
        entries = parse_listing(raw, '/home/user')
        self.assertEqual(
            entries,
            [
                Entry('..', True, None),
                Entry('alpha', True, None),
                Entry('Beta', True, None),
                Entry('link_to_dir', True, None),
                Entry('tricky', True, None),
                Entry('  lead space.txt', False, 1500),
                Entry('.env', False, 42),
                Entry('broken_link', False, None),
                Entry('link_to_file', False, None),
                Entry('null', False, None),
            ],
        )

    def test_parse_listing_empty_and_root(self) -> None:
        self.assertEqual(parse_listing(f'total 0\n{LIST_SEP}\n', '/tmp/empty'), [Entry('..', True)])
        self.assertEqual(parse_listing('', '/'), [])
        raw = (
            'drwxr-xr-x 2 0 0 4096 Dec 23 16:06 etc/\n'
            '-rwxr-xr-x 1 0 0 123 Dec 23 16:06 bin\n'
        )
        self.assertEqual(
            parse_listing(raw, '/'),
            [Entry('etc', True, None), Entry('bin', False, 123)],
        )

    def test_local_listing_sizes_and_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sub = os.path.join(tmp, 'Sub')
            os.mkdir(sub)
            os.mkdir(os.path.join(tmp, 'aaa'))
            open(os.path.join(tmp, '.hidden'), 'wb').close()
            with open(os.path.join(tmp, 'file.txt'), 'wb') as fh:
                fh.write(b'hello')
            os.symlink(sub, os.path.join(tmp, 'dir_link'))
            os.symlink(os.path.join(tmp, 'missing'), os.path.join(tmp, 'broken'))
            listed = local_listing(tmp)
            self.assertEqual(
                [(e.name, e.is_dir, e.size) for e in listed],
                [
                    ('..', True, None),
                    ('aaa', True, None),
                    ('dir_link', True, None),
                    ('Sub', True, None),
                    ('.hidden', False, 0),
                    ('broken', False, None),
                    ('file.txt', False, 5),
                ],
            )
            self.assertIsInstance(listed[-1].mtime, int)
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
        self.assertEqual(
            parse_fzf_output(f'\na/{ROW_DELIM}     -  a/\n'),
            ('enter', ['a/'], False),
        )
        self.assertEqual(
            parse_fzf_output(f'\n{MARKED_SENTINEL}\na/{ROW_DELIM}     -  a/\n'),
            ('enter', ['a/'], True),
        )
        self.assertEqual(
            parse_fzf_output(
                f'\n{MARKED_SENTINEL}\na/{ROW_DELIM}     -  a/\nb.txt{ROW_DELIM}  1.0K  b.txt\n'
            ),
            ('enter', ['a/', 'b.txt'], True),
        )
        self.assertEqual(
            parse_fzf_output(f'ctrl-t\n  spaced file  {ROW_DELIM}    1B    spaced file  \n'),
            ('ctrl-t', ['  spaced file  '], False),
        )
        self.assertEqual(
            parse_fzf_output(f'ctrl-t\na/{ROW_DELIM}     -  a/\nb.txt{ROW_DELIM}  1.0K  b.txt\n'),
            ('ctrl-t', ['a/', 'b.txt'], True),
        )
        self.assertEqual(parse_fzf_output('ctrl-o\n'), ('ctrl-o', [], False))
        self.assertEqual(parse_fzf_output('ctrl-n\n'), ('ctrl-n', [], False))
        self.assertEqual(parse_fzf_output('alt-.\n'), ('alt-.', [], False))
        self.assertEqual(parse_fzf_output('esc\nitem\n'), ('esc', ['item'], False))
        self.assertEqual(parse_fzf_output(''), ('', [], False))


class TestV020Helpers(unittest.TestCase):
    def test_shorten_home(self) -> None:
        from side_transfer_core import shorten_home

        self.assertEqual(shorten_home('/home/alice', '/home/alice'), '~')
        self.assertEqual(shorten_home('/home/alice/docs', '/home/alice'), '~/docs')
        self.assertEqual(shorten_home('/home/alice2/docs', '/home/alice'), '/home/alice2/docs')
        self.assertEqual(shorten_home('/tmp/x', '/home/alice'), '/tmp/x')
        self.assertEqual(shorten_home('/tmp/x', None), '/tmp/x')

    def test_format_total_size(self) -> None:
        from side_transfer_core import format_total_size

        self.assertIsNone(format_total_size([Entry('d', True, None)]))
        self.assertEqual(
            format_total_size([Entry('a', False, 512), Entry('b', False, 1536), Entry('d', True, None)]),
            '2.0K',
        )

    def test_sort_entries_and_cycle(self) -> None:
        from side_transfer_core import next_sort_mode, sort_entries

        self.assertEqual(next_sort_mode('name'), 'size')
        self.assertEqual(next_sort_mode('size'), 'mtime')
        self.assertEqual(next_sort_mode('mtime'), 'name')
        items = [
            Entry('..', True),
            Entry('b.txt', False, 100, 300),
            Entry('a.txt', False, 500, 100),
            Entry('zdir', True, None, 200),
        ]
        self.assertEqual([e.name for e in sort_entries(items, 'name')], ['..', 'zdir', 'a.txt', 'b.txt'])
        self.assertEqual([e.name for e in sort_entries(items, 'size')], ['..', 'zdir', 'a.txt', 'b.txt'])
        self.assertEqual([e.name for e in sort_entries(items, 'mtime')], ['..', 'zdir', 'b.txt', 'a.txt'])

    def test_parse_listing_epoch_mtime(self) -> None:
        raw = '-rw-r--r-- 1 1000 1000 42 1700000000 report.txt\n'
        entries = parse_listing(raw, '/srv')
        self.assertEqual(entries[1], Entry('report.txt', False, 42, 1700000000))

    def test_validate_rename_name(self) -> None:
        from side_transfer_core import validate_rename_name

        self.assertEqual(validate_rename_name('new_name.txt'), 'new_name.txt')
        for bad in ('', '..', '.', 'a/b', '/abs', 'bad\nname'):
            with self.assertRaises(ValueError):
                validate_rename_name(bad)

    def test_osc52_copy(self) -> None:
        from side_transfer_core import osc52_copy

        self.assertEqual(osc52_copy('hi'), '\x1b]52;c;aGk=\x07')


if __name__ == '__main__':
    unittest.main()
