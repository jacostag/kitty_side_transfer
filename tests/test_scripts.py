import os
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestScripts(unittest.TestCase):
    def test_tarball_install_setup_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage = os.path.join(tmp, 'stage')
            destdir = os.path.join(tmp, 'dest')
            home = os.path.join(tmp, 'home')
            xdg = os.path.join(tmp, 'xdg')
            os.makedirs(stage)
            os.makedirs(home)
            os.makedirs(xdg)

            for name in (
                'side_transfer.py',
                'side_transfer_core.py',
                'side_transfer_ui.py',
                'README.md',
                'LICENSE',
            ):
                shutil.copy2(os.path.join(REPO_ROOT, name), os.path.join(stage, name))
            for src in (
                'scripts/kitty-side-transfer-setup',
                'packaging/tarball/install.sh',
                'packaging/tarball/uninstall.sh',
            ):
                dst = os.path.join(stage, os.path.basename(src))
                shutil.copy2(os.path.join(REPO_ROOT, src), dst)
                os.chmod(dst, 0o755)

            env = {
                **os.environ,
                'PREFIX': '/usr',
                'DESTDIR': destdir,
                'HOME': home,
                'XDG_CONFIG_HOME': xdg,
            }

            install_res = subprocess.run(
                ['sh', os.path.join(stage, 'install.sh')],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=True,
            )
            self.assertIn('Installed kitty-side-transfer', install_res.stdout)

            setup_bin = os.path.join(destdir, 'usr', 'bin', 'kitty-side-transfer-setup')
            share_dir = os.path.join(destdir, 'usr', 'share', 'kitty-side-transfer')
            self.assertTrue(os.path.isfile(os.path.join(share_dir, 'side_transfer.py')))
            self.assertTrue(os.path.isfile(os.path.join(destdir, 'usr', 'share', 'licenses', 'kitty-side-transfer', 'LICENSE')))

            help_res = subprocess.run([setup_bin, '--help'], env=env, stdout=subprocess.PIPE, text=True, check=True)
            self.assertIn('Usage: kitty-side-transfer-setup', help_res.stdout)

            link_path = os.path.join(xdg, 'kitty', 'side_transfer')
            subprocess.run([setup_bin], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            self.assertTrue(os.path.islink(link_path))
            self.assertEqual(os.readlink(link_path), os.path.realpath(share_dir))

            idem_res = subprocess.run([setup_bin], env=env, stdout=subprocess.PIPE, text=True, check=True)
            self.assertIn('Already linked', idem_res.stdout)

            # --check fails without kitty.conf mapping
            check_missing = subprocess.run([setup_bin, '--check'], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertNotEqual(check_missing.returncode, 0)
            self.assertIn('OK: linked', check_missing.stdout)

            # refuse to overwrite conflicting symlink
            os.unlink(link_path)
            os.symlink(tmp, link_path)
            conflict = subprocess.run([setup_bin], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertNotEqual(conflict.returncode, 0)
            self.assertIn('Refusing to overwrite existing symlink', conflict.stderr)

            # --uninstall removes symlink
            subprocess.run([setup_bin, '--uninstall'], env=env, stdout=subprocess.PIPE, text=True, check=True)
            self.assertFalse(os.path.lexists(link_path))

            # refuse to overwrite or uninstall regular directory
            os.mkdir(link_path)
            conflict_dir = subprocess.run([setup_bin], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertNotEqual(conflict_dir.returncode, 0)
            uninstall_dir = subprocess.run([setup_bin, '--uninstall'], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertNotEqual(uninstall_dir.returncode, 0)
            self.assertIn('Refusing to remove non-symlink', uninstall_dir.stderr)

            # tarball uninstall removes installed files
            subprocess.run(['sh', os.path.join(stage, 'uninstall.sh')], env=env, stdout=subprocess.PIPE, text=True, check=True)
            self.assertFalse(os.path.exists(setup_bin))
            self.assertFalse(os.path.exists(share_dir))


if __name__ == '__main__':
    unittest.main()
