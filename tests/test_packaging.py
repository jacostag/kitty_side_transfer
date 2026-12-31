import glob
import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel: str) -> str:
    with open(os.path.join(REPO_ROOT, rel), encoding='utf-8') as fh:
        return fh.read()


class TestPackagingManifests(unittest.TestCase):
    def test_version_is_semver(self) -> None:
        version = _read('VERSION').strip()
        self.assertRegex(version, r'^\d+\.\d+\.\d+$')

    def test_changelog_has_current_version_section(self) -> None:
        version = _read('VERSION').strip()
        changelog = _read('CHANGELOG.md')
        m = re.search(rf'^## \[v{re.escape(version)}\].*?\n(.*?)(?=^## \[|\Z)', changelog, re.M | re.S)
        self.assertIsNotNone(m, f'Missing CHANGELOG.md section for v{version}')
        assert m is not None
        self.assertTrue(m.group(1).strip(), f'Empty CHANGELOG.md section for v{version}')

    def test_pkgbuild_matches_version(self) -> None:
        version = _read('VERSION').strip()
        pkgbuild = _read('packaging/arch/PKGBUILD')
        self.assertRegex(pkgbuild, rf'(?m)^pkgver={re.escape(version)}$')

    def test_homebrew_matches_version_and_installs_license(self) -> None:
        version = _read('VERSION').strip()
        formula = _read('packaging/homebrew/kitty-side-transfer.rb')
        expected_url = f'v{version}/kitty-side-transfer-{version}.tar.gz'
        self.assertIn(expected_url, formula)
        self.assertIn('"LICENSE"', formula)

    def test_flake_reads_version_and_has_actionlint(self) -> None:
        flake = _read('flake.nix')
        self.assertIn('./VERSION', flake)
        self.assertIn('lib.trim', flake)
        self.assertIn('actionlint', flake)

    def test_yaml_manifests_parse(self) -> None:
        try:
            import yaml
        except ImportError:
            self.skipTest('PyYAML not installed')
        paths = sorted(
            glob.glob(os.path.join(REPO_ROOT, '.github', '**', '*.yml'), recursive=True)
            + [os.path.join(REPO_ROOT, 'packaging', 'nfpm.yaml')]
        )
        self.assertTrue(paths)
        for path in paths:
            with open(path, encoding='utf-8') as fh:
                self.assertIsNotNone(yaml.safe_load(fh), path)


if __name__ == '__main__':
    unittest.main()
