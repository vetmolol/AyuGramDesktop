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
        modules = {
            path.relative_to(compat).as_posix()
            for path in compat.rglob("*.py")
            if not any(part in {"__pycache__", "fixtures", "test"}
                for part in path.relative_to(compat).parts)
            and not path.name.startswith("test_")
            and path.name not in {"generate_tl_event_names.py", "inspect_plugin.py"}
        }
        self.assertEqual(modules - packaged, set())


if __name__ == "__main__":
    unittest.main()
