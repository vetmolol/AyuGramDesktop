import re
import unittest
from pathlib import Path


class RuntimePackagingTests(unittest.TestCase):
    def test_runtime_modules_are_copied_by_the_application_build(self):
        root = Path(__file__).resolve().parents[2]
        compat = root / "plugins" / "compat"
        cmake = (root / "Telegram" / "CMakeLists.txt").read_text(
            encoding="utf-8")
        packaged = set(re.findall(
            r'ayu_plugin_worker_dir\}/([^"\s]+\.py)', cmake))
        packaged.update(
            path.relative_to(compat).as_posix()
            for path in (compat / "debugpy").rglob("*.py"))
        modules = {
            path.relative_to(compat).as_posix()
            for path in compat.rglob("*.py")
            if not any(part in {"__pycache__", "fixtures", "test"}
                for part in path.relative_to(compat).parts)
            and not path.name.startswith("test_")
            and path.name not in {"generate_tl_event_names.py", "inspect_plugin.py"}
        }
        self.assertEqual(modules - packaged, set())
        self.assertIn("debugpy/__init__.py", packaged)

    def test_debugpy_runtime_is_copied_as_a_package_directory(self):
        root = Path(__file__).resolve().parents[2]
        cmake = (root / "Telegram" / "CMakeLists.txt").read_text(
            encoding="utf-8")
        self.assertIn(
            '"${ayu_plugin_worker_dir}/debugpy"', cmake)
        self.assertIn(
            '"$<TARGET_FILE_DIR:Telegram>/modules/plugins/compat/debugpy"',
            cmake)


if __name__ == "__main__":
    unittest.main()
