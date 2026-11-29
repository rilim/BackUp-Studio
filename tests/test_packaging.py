"""Version consistency of the portable package (runs only in the source tree)."""
from pathlib import Path
import re
import struct
import sys
import tempfile
import unittest

PACKAGING = Path(__file__).resolve().parents[1] / "packaging"


@unittest.skipUnless((PACKAGING / "versioning.py").is_file(), "packaging/ is not shipped in the portable ZIP")
class PackagingVersionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(PACKAGING))
        import versioning, stamp_version
        cls.versioning, cls.stamp_version = versioning, stamp_version

    def test_launcher_resources_follow_app_version(self):
        from config import APP_VERSION
        with tempfile.TemporaryDirectory() as directory:
            rc = self.versioning.render_resources(Path(directory))
            resource = rc.read_text(encoding="utf-8")
            manifest = (Path(directory) / "launcher.manifest").read_text(encoding="utf-8")
        numbers = ",".join(map(str, self.versioning.version_numbers()))
        self.assertIn(f"FILEVERSION {numbers}", resource)
        self.assertIn(f"PRODUCTVERSION {numbers}", resource)
        self.assertIn(f'"ProductVersion", "{APP_VERSION}', resource)
        self.assertIn(f'assemblyIdentity version="{APP_VERSION}.0"', manifest)
        self.assertFalse(re.findall(r"@[A-Z0-9_]+@", resource + manifest))

    def test_templates_contain_no_hardcoded_version(self):
        for name in ("launcher.rc", "launcher.manifest", "build_portable.py", "update_portable.py"):
            text = (PACKAGING / name).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"[\"']2[.,][0-9]+[.,][0-9]+", text), name)

    def test_version_numbers_are_validated(self):
        self.assertEqual(self.versioning.version_numbers("2.7.0"), (2, 7, 0, 0))
        for bad in ("2.7", "2.7.0-beta", "70000.0.0"):
            with self.assertRaises(ValueError):
                self.versioning.version_numbers(bad)

    def test_version_resource_layout(self):
        data = self.stamp_version.version_resource("3.12.5")
        length, value_length, kind = struct.unpack_from("<HHH", data)
        self.assertEqual((length, value_length, kind), (len(data), 52, 0))
        key = "VS_VERSION_INFO".encode("utf-16-le") + bytes(2)
        self.assertEqual(data[6:6 + len(key)], key)
        offset = (6 + len(key) + 3) // 4 * 4
        fixed = struct.unpack_from("<13I", data, offset)
        self.assertEqual(fixed[0], 0xFEEF04BD)
        self.assertEqual(fixed[2:6], ((3 << 16) | 12, 5 << 16, (3 << 16) | 12, 5 << 16))
        self.assertIn("3.12.5.0".encode("utf-16-le"), data)

    def test_every_application_module_is_packaged(self):
        source = PACKAGING.parent
        modules = {path.name for path in source.glob("*.py")}
        self.assertEqual(set(self.versioning.APP_MODULES), modules)
        self.assertEqual(len(self.versioning.APP_MODULES), len(set(self.versioning.APP_MODULES)))

    def test_self_test_minimum_is_not_above_suite_size(self):
        import portable_bootstrap
        suite = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent))
        self.assertLessEqual(portable_bootstrap.MINIMUM_SELF_TESTS, suite.countTestCases())


if __name__ == "__main__":
    unittest.main()
