import tempfile
import unittest
from pathlib import Path

from android_telegram import install_modules
install_modules()

from extera_utils.get_caller import get_plugin_id
from extera_utils.metadata_parser import get_metadata


class ExteraUtilsTests(unittest.TestCase):
	def test_metadata_parser_returns_known_fields_without_execution(self):
		with tempfile.TemporaryDirectory() as directory:
			path = Path(directory) / "sample.plugin"
			marker = Path(directory) / "executed"
			path.write_text(
				'__id__ = "sample"\n__name__ = "Sample"\n'
				f'open({str(marker)!r}, "w").close()\n', encoding="utf-8")
			self.assertEqual(get_metadata(path), {"id": "sample", "name": "Sample"})
			self.assertFalse(marker.exists())

	def test_get_plugin_id_for_plugin_callable(self):
		namespace = {}
		exec(compile("def callback(): pass", "ElyxPlugins/example/main.py", "exec"), namespace)
		prefix, plugin_id = get_plugin_id(namespace["callback"])
		self.assertEqual(plugin_id, "example")
		self.assertEqual(prefix, "[main.py:callback:1] ")

	def test_settings_registry_opens_desktop_settings_and_preserves_ayu_alias(self):
		from com.exteragram.messenger.preferences.utils import SettingsRegistry
		from desktop_effects import collect_effects

		registry = SettingsRegistry.getInstance()
		self.assertIs(registry, SettingsRegistry.getInstance())
		with collect_effects() as effects:
			self.assertTrue(registry.handleLink("mainMenuSettings"))
			self.assertTrue(registry.handleLink("ayu/ghostMode"))
		self.assertEqual(effects, [
			{"type": "open_url", "url": "tg://ayusettings"},
			{"type": "open_url", "url": "tg://ayusettings?s=ghostMode"},
		])

	def test_settings_registry_can_open_plugin_settings(self):
		from com.exteragram.messenger.preferences.utils import SettingsRegistry
		from desktop_effects import collect_effects

		with collect_effects() as effects:
			self.assertTrue(SettingsRegistry.getInstance().handleLink(
				"pluginSettings", "legacygram"))
		self.assertEqual(effects, [{
			"type": "open_plugin_settings", "plugin_id": "legacygram",
		}])

	def test_settings_registry_rejects_malformed_identifiers(self):
		from com.exteragram.messenger.preferences.utils import SettingsRegistry

		registry = SettingsRegistry.getInstance()
		with self.assertRaises(ValueError):
			registry.handleLink("")
		with self.assertRaises(ValueError):
			registry.handleLink("drawer", "")


if __name__ == "__main__":
	unittest.main()
