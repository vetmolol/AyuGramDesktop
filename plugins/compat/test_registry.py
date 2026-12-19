import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from registry import PluginRegistry
from runtime import PluginRuntime
from worker import dispatch


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "hello.plugin"
        self.path.write_text('''
from base_plugin import BasePlugin, HookResult, HookStrategy
from ui.settings import Input, Text
__id__ = "hello"
__name__ = "Hello"
class Hello(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def create_settings(self): return [Input(key="prefix", text="Prefix", default="a"), Text(text="More", create_sub_fragment=self.create_more)]
    def create_more(self): return [Input(key="nested", text="Nested", default="n")]
    def on_send_message_hook(self, account, params):
        params.message = self.get_setting("prefix", "a") + params.message
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''', encoding="utf-8")
        self.state = self.root / "state" / "plugins.json"
        self.registry = PluginRegistry(self.state)
        self.runtime = PluginRuntime()

    def tearDown(self):
        self.runtime.close()
        self.temp.cleanup()

    def test_persistence_restore_and_disable(self):
        self.assertTrue(self.registry.register(self.path)["changed"])
        self.assertFalse(self.registry.entries["hello"]["enabled"])
        self.registry.enable("hello", self.runtime)
        self.registry.set_setting("hello", "prefix", "b", self.runtime)
        self.runtime.close()
        restarted = PluginRegistry(self.state)
        self.assertEqual(restarted.restore(self.runtime), {})
        self.assertEqual(self.runtime.send_message(0, "x")["message"], "bx")
        restarted.disable("hello", self.runtime)
        self.assertFalse(PluginRegistry(self.state).entries["hello"]["enabled"])
        self.assertFalse(self.runtime.is_loaded("hello"))

    def test_remove_disables_and_deletes_only_managed_plugin_files(self):
        managed_root = self.root / "managed"
        plugin_dir = managed_root / "plugins"
        plugin_dir.mkdir(parents=True)
        managed_plugin = plugin_dir / "hello.plugin"
        managed_plugin.write_bytes(self.path.read_bytes())
        with patch("file_utils._data_root", managed_root):
            self.registry.register(managed_plugin)
            self.registry.enable("hello", self.runtime)
            self.assertTrue(self.registry.remove("hello", self.runtime))
            self.assertFalse(self.runtime.is_loaded("hello"))
            self.assertNotIn("hello", self.registry.entries)
            self.assertFalse(managed_plugin.exists())
            self.assertFalse(self.registry.remove("hello", self.runtime))

    def test_remove_unregistered_external_plugin_keeps_source_file(self):
        self.registry.register(self.path)
        with patch("file_utils._data_root", self.root / "managed"):
            self.assertTrue(self.registry.remove("hello", self.runtime))
        self.assertTrue(self.path.exists())
        self.assertNotIn("hello", self.registry.entries)

    def test_unpacked_elyx_project_registers_enables_and_restores(self):
        project = self.root / "elyx_project"
        (project / "src").mkdir(parents=True)
        (project / "refmap.yml").write_text(
            'metainfo: metainfo.yml\nmain: src/main.py\n', encoding="utf-8")
        (project / "metainfo.yml").write_text(
            'id: registered_elyx\nname: Registered Elyx\nversion: "1"\n',
            encoding="utf-8")
        (project / "src" / "main.py").write_text('''
from base_plugin import BasePlugin
__id__ = "registered_elyx"
__name__ = "Registered Elyx"
class Plugin(BasePlugin):
    def on_plugin_load(self): self.set_setting("loaded", True)
''', encoding="utf-8")

        registration = self.registry.register(project)
        self.assertEqual(registration["inspection"]["main_file"], "src/main.py")
        self.registry.enable("registered_elyx", self.runtime)
        self.assertTrue(self.runtime.is_loaded("registered_elyx"))
        self.assertTrue(self.registry.entries["registered_elyx"]["settings"]["loaded"])

        self.runtime.close()
        restarted = PluginRegistry(self.state)
        self.assertEqual(restarted.restore(self.runtime), {})
        self.assertTrue(self.runtime.is_loaded("registered_elyx"))
        self.assertTrue(self.runtime._plugins["registered_elyx"][0]
            .get_setting("loaded"))

    def test_changed_file_is_disabled_without_execution(self):
        self.registry.register(self.path)
        self.registry.enable("hello", self.runtime)
        self.runtime.close()
        marker = self.root / "executed"
        with self.path.open("a", encoding="utf-8") as file:
            file.write(f'\nopen({str(marker)!r}, "w").close()\n')
        restarted = PluginRegistry(self.state)
        errors = restarted.restore(self.runtime)
        self.assertIn("hello", errors)
        self.assertFalse(marker.exists())
        self.assertFalse(PluginRegistry(self.state).entries["hello"]["enabled"])
        self.assertTrue(restarted.register(self.path)["changed"])
        self.assertFalse(restarted.entries["hello"]["enabled"])

    def test_duplicate_id_cannot_replace_existing_file(self):
        self.registry.register(self.path)
        other = self.root / "other.plugin"
        other.write_bytes(self.path.read_bytes())
        with self.assertRaises(ValueError):
            self.registry.register(other)

    def test_update_changes_path_and_version_while_preserving_settings(self):
        self.registry.register(self.path)
        self.registry.entries["hello"]["enabled"] = True
        self.registry.entries["hello"]["settings"] = {"prefix": "saved"}
        self.registry.save()
        updated = self.root / "hello.py"
        updated.write_text('''
__id__ = "hello"
__name__ = "Hello"
__version__ = "2.0"
''', encoding="utf-8")

        result = self.registry.update(updated)

        self.assertEqual(result["previous_path"], str(self.path.resolve()))
        self.assertEqual(self.registry.entries["hello"]["path"], str(updated.resolve()))
        self.assertEqual(self.registry.entries["hello"]["metadata"]["version"], "2.0")
        self.assertFalse(self.registry.entries["hello"]["enabled"])
        self.assertEqual(self.registry.entries["hello"]["settings"], {"prefix": "saved"})

    def test_update_requires_disabled_plugin_and_registered_id(self):
        self.registry.register(self.path)
        updated = self.root / "hello.py"
        updated.write_text('''
__id__ = "hello"
__name__ = "Hello"
__version__ = "2.0"
''', encoding="utf-8")
        self.registry.enable("hello", self.runtime)
        with self.assertRaisesRegex(ValueError, "Disable the running plugin"):
            dispatch(self.runtime, {"op": "update", "path": str(updated)}, self.registry)
        self.registry.disable("hello", self.runtime)
        self.assertTrue(dispatch(self.runtime,
            {"op": "update", "path": str(updated)}, self.registry)["changed"])

        orphan = self.root / "orphan.plugin"
        orphan.write_text('''
__id__ = "orphan"
__name__ = "Orphan"
__version__ = "1"
''', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "is not registered"):
            dispatch(self.runtime, {"op": "update", "path": str(orphan)}, self.registry)

    def test_known_android_import_warnings_are_saved_for_plugin_manager(self):
        path = self.root / "android.plugin"
        path.write_text('''
from android.widget import TextView
__id__ = "android"
__name__ = "Android API Example"
''', encoding="utf-8")
        registration = self.registry.register(path)
        warnings = registration["inspection"]["compatibility_warnings"]
        self.assertTrue(any("android.widget" in warning for warning in warnings))
        stored = PluginRegistry(self.state).entries["android"]
        self.assertEqual(stored["compatibility_warnings"], warnings)

    def test_existing_registry_entries_receive_compatibility_warnings(self):
        path = self.root / "existing.plugin"
        path.write_text('''
from android.widget import TextView
__id__ = "existing"
__name__ = "Existing"
''', encoding="utf-8")
        self.registry.register(path)
        self.registry.entries["existing"].pop("compatibility_warnings")
        self.registry.save()
        migrated = PluginRegistry(self.state)
        migrated.refresh_compatibility_warnings()
        self.assertIn("android.widget", migrated.entries["existing"]
            ["compatibility_warnings"][0])

    def test_running_plugin_cannot_be_reregistered(self):
        self.registry.register(self.path)
        self.registry.enable("hello", self.runtime)
        with self.assertRaisesRegex(ValueError, "Disable the running plugin"):
            dispatch(self.runtime, {"op": "register", "path": str(self.path)}, self.registry)
        self.assertTrue(self.registry.entries["hello"]["enabled"])

    def test_disabled_plugin_settings_are_editable_without_enabling(self):
        self.registry.register(self.path)
        rows = dispatch(self.runtime, {"op": "settings", "id": "hello"}, self.registry)
        self.assertEqual(rows[0]["value"], "a")
        self.assertFalse(self.runtime.is_loaded("hello"))
        self.assertFalse(self.registry.entries["hello"]["enabled"])
        result = dispatch(self.runtime, {
            "op": "save_setting", "id": "hello", "key": "prefix", "value": "z",
        }, self.registry)
        self.assertEqual(result["prefix"], "z")
        self.assertFalse(self.runtime.is_loaded("hello"))
        self.assertFalse(PluginRegistry(self.state).entries["hello"]["enabled"])
        self.assertEqual(PluginRegistry(self.state).entries["hello"]["settings"]["prefix"], "z")

    def test_disabled_plugin_nested_settings_are_editable_without_enabling(self):
        self.registry.register(self.path)
        rows = dispatch(self.runtime, {
            "op": "settings_sub_fragment", "id": "hello", "path": [1],
        }, self.registry)
        self.assertEqual(rows[0]["key"], "nested")
        result = dispatch(self.runtime, {
            "op": "save_setting", "id": "hello", "key": "nested",
            "value": "changed", "settings_path": [1],
        }, self.registry)
        self.assertEqual(result["nested"], "changed")
        self.assertFalse(self.runtime.is_loaded("hello"))
        self.assertFalse(self.registry.entries["hello"]["enabled"])
        self.assertEqual(PluginRegistry(self.state).entries["hello"]["settings"]["nested"], "changed")


if __name__ == "__main__":
    unittest.main()
