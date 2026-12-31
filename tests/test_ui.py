import io
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import side_transfer_ui as ui
from side_transfer_core import Entry, LIST_SEP

KSSH = ['kitten', 'ssh', 'user@host']


class TestPeekItem(unittest.TestCase):
    def test_parent_and_directory_labels(self) -> None:
        self.assertEqual(ui._peek_item('local', '/tmp', '..', KSSH, None), 'Parent directory (..)')
        self.assertIn('Directory: docs/', ui._peek_item('remote', '/srv', 'docs/', KSSH, None))

    def test_local_file_empty_and_binary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text_path = os.path.join(tmp, 'note.txt')
            with open(text_path, 'w', encoding='utf-8') as fh:
                fh.write('\n'.join(f'line {i}' for i in range(100)))
            peeked = ui._peek_item('local', tmp, 'note.txt', KSSH, None)
            self.assertEqual(len(peeked.splitlines()), 80)
            self.assertTrue(peeked.startswith('line 0'))

            open(os.path.join(tmp, 'empty.txt'), 'wb').close()
            self.assertEqual(ui._peek_item('local', tmp, 'empty.txt', KSSH, None), '(empty file)')

            with open(os.path.join(tmp, 'blob.bin'), 'wb') as fh:
                fh.write(b'abc\x00def')
            self.assertIn('Binary file: blob.bin', ui._peek_item('local', tmp, 'blob.bin', KSSH, None))

            self.assertIn('Error reading missing.txt', ui._peek_item('local', tmp, 'missing.txt', KSSH, None))

    def test_remote_file_error_and_binary(self) -> None:
        with mock.patch.object(ui, '_remote_run', return_value=(True, 'hello\n', '')):
            self.assertEqual(ui._peek_item('remote', '/srv', 'a.txt', KSSH, None), 'hello')
        with mock.patch.object(ui, '_remote_run', return_value=(True, '', '')):
            self.assertEqual(ui._peek_item('remote', '/srv', 'a.txt', KSSH, None), '(empty file)')
        with mock.patch.object(ui, '_remote_run', return_value=(True, 'a\x00b', '')):
            self.assertEqual(ui._peek_item('remote', '/srv', 'a.bin', KSSH, None), 'Binary file: a.bin')
        with mock.patch.object(ui, '_remote_run', return_value=(False, '', 'boom')):
            self.assertIn('boom', ui._peek_item('remote', '/srv', 'a.txt', KSSH, None))


class TestRemoteHelpers(unittest.TestCase):
    def test_remote_run_returns_tuple(self) -> None:
        fake = subprocess.CompletedProcess(args=[], returncode=0, stdout='ok\n', stderr=' warn \n')
        with mock.patch.object(ui.subprocess, 'run', return_value=fake) as run_mock:
            res = ui._remote_run(KSSH, ['pwd'], control_path='/tmp/cm.sock')
        self.assertEqual(res, (True, 'ok\n', 'warn'))
        self.assertIn('ControlPath=/tmp/cm.sock', run_mock.call_args[0][0])

    def test_resolve_remote_home(self) -> None:
        with mock.patch.object(ui, '_remote_run', return_value=(True, '/home/alice\n', '')):
            self.assertEqual(ui._resolve_remote_home(KSSH), ('/home/alice', ''))
        with mock.patch.object(ui, '_remote_run', return_value=(False, '', 'denied')):
            self.assertEqual(ui._resolve_remote_home(KSSH), (None, 'denied'))
        with mock.patch.object(ui, '_remote_run', return_value=(True, 'relative', '')):
            self.assertEqual(ui._resolve_remote_home(KSSH)[0], None)

    def test_list_remote(self) -> None:
        listing = f'drwxr-xr-x 2 0 0 4096 1700000000 docs/\n{LIST_SEP}\n'
        with mock.patch.object(ui, '_remote_run', return_value=(True, listing, '')):
            entries, err = ui._list_remote(KSSH, '/srv')
        self.assertEqual(err, '')
        self.assertEqual(entries, [Entry('..', True), Entry('docs', True, None, 1700000000)])
        with mock.patch.object(ui, '_remote_run', return_value=(False, '', 'no such dir')):
            entries, err = ui._list_remote(KSSH, '/nope')
        self.assertIsNone(entries)
        self.assertEqual(err, 'no such dir')


class TestRemoteErrorAction(unittest.TestCase):
    def test_has_prev_returns_back(self) -> None:
        with mock.patch.object(ui, '_wait_for_key'), mock.patch('sys.stderr', new_callable=io.StringIO):
            self.assertEqual(ui._remote_error_action('err', has_prev=True), 'back')

    def test_non_tty_returns_quit(self) -> None:
        fake_in = mock.Mock()
        fake_in.isatty.return_value = False
        with mock.patch('sys.stdin', fake_in), mock.patch('sys.stderr', new_callable=io.StringIO):
            self.assertEqual(ui._remote_error_action('err', has_prev=False), 'quit')

    def test_key_dispatch(self) -> None:
        fake_in = mock.Mock()
        fake_in.isatty.return_value = True
        for ch, expected in (('r', 'retry'), ('R', 'retry'), ('o', 'switch'), ('\t', 'switch'), ('q', 'quit')):
            with (
                mock.patch('sys.stdin', fake_in),
                mock.patch('sys.stderr', new_callable=io.StringIO),
                mock.patch.object(ui, '_read_key', return_value=ch),
            ):
                self.assertEqual(ui._remote_error_action('err', has_prev=False), expected)


class TestActionHelpers(unittest.TestCase):
    def test_delete_requires_word(self) -> None:
        self.assertFalse(ui._delete_requires_word('local', '/tmp', ['a.txt']))
        self.assertTrue(ui._delete_requires_word('local', '/tmp', ['a.txt', 'b.txt']))
        self.assertTrue(ui._delete_requires_word('remote', '/srv', ['dir/']))
        with tempfile.TemporaryDirectory() as tmp:
            empty = os.path.join(tmp, 'empty')
            full = os.path.join(tmp, 'full')
            os.mkdir(empty)
            os.mkdir(full)
            open(os.path.join(full, 'x'), 'wb').close()
            self.assertFalse(ui._delete_requires_word('local', tmp, ['empty/']))
            self.assertTrue(ui._delete_requires_word('local', tmp, ['full/']))

    def test_handle_mkdir_local_and_remote(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(ui, '_prompt_line', return_value='sub/dir'):
                ok, msg = ui._handle_mkdir('local', tmp, tmp, KSSH, None)
            self.assertEqual((ok, msg), (True, 'Created sub/dir/'))
            self.assertTrue(os.path.isdir(os.path.join(tmp, 'sub', 'dir')))

            with (
                mock.patch.object(ui, '_prompt_line', return_value='../bad'),
                mock.patch.object(ui, '_wait_for_key'),
                mock.patch('sys.stderr', new_callable=io.StringIO),
            ):
                self.assertEqual(ui._handle_mkdir('local', tmp, tmp, KSSH, None), (False, ''))

        with (
            mock.patch.object(ui, '_prompt_line', return_value='exports'),
            mock.patch.object(ui, '_remote_run', return_value=(True, '', '')) as remote_mock,
        ):
            ok, msg = ui._handle_mkdir('remote', '/srv', '/srv', KSSH, None)
        self.assertEqual((ok, msg), (True, 'Created exports/'))
        self.assertEqual(remote_mock.call_args[0][1], ['mkdir', '-p', '--', '/srv/exports'])

    def test_handle_rename_local_and_remote(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old = os.path.join(tmp, 'old.txt')
            open(old, 'wb').close()
            with mock.patch.object(ui, '_prompt_line', return_value='new.txt'):
                ok, msg = ui._handle_rename('local', tmp, 'old.txt', KSSH, None)
            self.assertEqual((ok, msg), (True, 'Renamed old.txt -> new.txt'))
            self.assertTrue(os.path.exists(os.path.join(tmp, 'new.txt')))
            self.assertEqual(ui._handle_rename('local', tmp, '..', KSSH, None), (False, ''))

        with (
            mock.patch.object(ui, '_prompt_line', return_value='b.txt'),
            mock.patch.object(ui, '_remote_run', return_value=(True, '', '')) as remote_mock,
        ):
            ok, msg = ui._handle_rename('remote', '/srv', 'a.txt', KSSH, None)
        self.assertEqual((ok, msg), (True, 'Renamed a.txt -> b.txt'))
        self.assertEqual(remote_mock.call_args[0][1], ['mv', '-n', '--', '/srv/a.txt', '/srv/b.txt'])

    def test_handle_delete_local_and_remote(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = os.path.join(tmp, 'a.txt')
            d = os.path.join(tmp, 'sub')
            open(f, 'wb').close()
            os.mkdir(d)
            open(os.path.join(d, 'nested'), 'wb').close()

            with mock.patch.object(ui, '_prompt_line', return_value='n'):
                self.assertEqual(ui._handle_delete('local', tmp, ['a.txt'], KSSH, None), (False, ''))
            self.assertTrue(os.path.exists(f))

            with mock.patch.object(ui, '_prompt_line', return_value='y'):
                ok, msg = ui._handle_delete('local', tmp, ['a.txt'], KSSH, None)
            self.assertEqual((ok, msg), (True, 'Deleted 1 item(s) on local'))
            self.assertFalse(os.path.exists(f))

            with mock.patch.object(ui, '_prompt_line', return_value='y'):
                self.assertEqual(ui._handle_delete('local', tmp, ['sub/'], KSSH, None), (False, ''))
            self.assertTrue(os.path.isdir(d))

            with mock.patch.object(ui, '_prompt_line', return_value='DELETE'):
                ok, msg = ui._handle_delete('local', tmp, ['sub/'], KSSH, None)
            self.assertEqual((ok, msg), (True, 'Deleted 1 item(s) on local'))
            self.assertFalse(os.path.exists(d))

        with (
            mock.patch.object(ui, '_prompt_line', return_value='DELETE'),
            mock.patch.object(ui, '_remote_run', return_value=(True, '', '')) as remote_mock,
        ):
            ok, msg = ui._handle_delete('remote', '/srv', ['a.txt', 'dir/'], KSSH, None)
        self.assertEqual((ok, msg), (True, 'Deleted 2 item(s) on remote'))
        self.assertEqual(remote_mock.call_args[0][1], ['rm', '-rf', '--', '/srv/a.txt', '/srv/dir'])

    def test_build_and_execute_transfer(self) -> None:
        req = ui._build_transfer_request('remote', '/local', '/srv', '/srv', ['a.txt'], KSSH, None)
        self.assertIsNotNone(req)
        assert req is not None
        direction, srcs, dest, cmd, remote_cwd, remote_home = req
        self.assertEqual((direction, srcs, dest, remote_cwd, remote_home), ('download', ['/srv/a.txt'], '/local', '/srv', '/srv'))
        self.assertIn('kitten', cmd)

        with mock.patch.object(ui.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)):
            self.assertEqual(ui._execute_transfer(cmd, 'download', 1), (True, 'Transferred 1 item(s) -> local'))
        with (
            mock.patch.object(ui.subprocess, 'run', return_value=subprocess.CompletedProcess([], 127)),
            mock.patch.object(ui, '_wait_for_key'),
            mock.patch('sys.stderr', new_callable=io.StringIO) as err_buf,
        ):
            self.assertEqual(ui._execute_transfer(cmd, 'upload', 2), (False, ''))
        self.assertIn('remote_kitty', err_buf.getvalue())


if __name__ == '__main__':
    unittest.main()
