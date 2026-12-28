import unittest

from tests.image_inventory import package_problems, parse_packages

CLEAN = """P:musl
V:1.2
p:so:libc.musl-x86_64.so.1=1

P:.python-rundeps
V:1
D:so:libc.musl-x86_64.so.1"""


class ImageInventoryTests(unittest.TestCase):
    def test_satisfied_packages_pass(self):
        packages = parse_packages(CLEAN)
        self.assertEqual(packages["musl"][0], "1.2")
        self.assertEqual(package_problems(packages), [])

    def test_sqlite_package_and_dependency_are_rejected(self):
        packages = parse_packages(CLEAN + " so:libsqlite3.so.0\n\nP:sqlite-libs\nV:3\np:so:libsqlite3.so.0=3")
        self.assertEqual(package_problems(packages),
                         ["package sqlite-libs", ".python-rundeps needs so:libsqlite3.so.0"])

    def test_library_removed_behind_apk_is_rejected(self):
        packages = parse_packages(CLEAN + " so:libz.so.1")
        self.assertEqual(package_problems(packages), [".python-rundeps is missing so:libz.so.1"])


if __name__ == "__main__":
    unittest.main()
