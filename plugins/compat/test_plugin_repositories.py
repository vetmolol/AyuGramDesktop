import hashlib
import json
import tempfile
import unittest
import io
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import plugin_repositories


class PluginRepositoryMirrorTests(unittest.TestCase):
	def setUp(self):
		plugin_repositories.RepositoryIndex._cache.clear()

	def tearDown(self):
		plugin_repositories.RepositoryIndex._cache.clear()

	def test_version_key_orders_prereleases_before_stable_releases(self):
		self.assertGreater(
			plugin_repositories.version_key("1.10.0-beta.3"),
			plugin_repositories.version_key("1.9.9"))
		self.assertLess(plugin_repositories.version_key("2.0.0-beta.3"),
			plugin_repositories.version_key("2.0.0"))
		self.assertLess(plugin_repositories.version_key("2.0.0rc1"),
			plugin_repositories.version_key("2.0.0"))
		self.assertEqual(plugin_repositories.version_key("2.0"),
			plugin_repositories.version_key("2.0.0"))
		with self.assertRaisesRegex(ValueError, "numeric PEP 440"):
			plugin_repositories.version_key("beta")

	def test_updates_for_offers_stable_release_over_installed_prerelease(self):
		repository = plugin_repositories.RepositoryIndex(
			"https://example.com/catalog/extera-plugins.json",
			{"schema": 1, "name": "Example", "plugins": [{
				"id": "demo_plugin", "name": "Demo", "version": "2.0.0",
				"file": "demo.plugin", "size": 1, "sha256": "0" * 64,
			}]})
		registry = type("Registry", (), {"entries": {
			"demo_plugin": {"metadata": {"version": "2.0.0-beta.3"}},
		}})()
		self.assertEqual([item.plugin_id for item in repository.updates_for(registry)],
			["demo_plugin"])

	def test_github_ref_directory_maps_to_jsdelivr_index(self):
		self.assertEqual(
			plugin_repositories._github_mirror_index_url(
				"https://github.com/example/plugins/tree/v2/catalog"),
			"https://cdn.jsdelivr.net/gh/example/plugins@v2/catalog/extera-plugins.json")
		self.assertIsNone(plugin_repositories._github_mirror_index_url(
			"https://github.com/example/plugins"))
		self.assertIsNone(plugin_repositories._github_mirror_index_url(
			"https://example.com/plugins"))

	def test_load_falls_back_to_mirror_for_index_and_plugin(self):
		plugin = b'__id__ = "demo_plugin"\n__name__ = "Demo"\n__version__ = "2.1"\n'
		entry = {
			"id": "demo_plugin", "name": "Demo", "version": "2.1",
			"file": "plugins/demo.plugin", "size": len(plugin),
			"sha256": hashlib.sha256(plugin).hexdigest(),
		}
		index = json.dumps({"schema": 1, "name": "Demo catalog",
			"plugins": [entry]}).encode()
		mirror_index = (
			"https://cdn.jsdelivr.net/gh/example/plugins@v2/catalog/"
			"extera-plugins.json")
		mirror_plugin = (
			"https://cdn.jsdelivr.net/gh/example/plugins@v2/catalog/"
			"plugins/demo.plugin")
		requests = []
		def read_url(url, _limit):
			requests.append(url)
			if url.startswith("https://raw.githubusercontent.com/"):
				raise URLError("raw GitHub is unreachable")
			if url == mirror_index:
				return index
			if url == mirror_plugin:
				return plugin
			self.fail(f"Unexpected repository request {url}")

		with patch.object(plugin_repositories, "_read_https", side_effect=read_url):
			repository = plugin_repositories.RepositoryIndex.load(
				"https://github.com/example/plugins/tree/v2/catalog")
			self.assertEqual(repository.source_url, mirror_index)
			self.assertEqual(repository.download_verified(repository.plugins[0]), plugin)
			self.assertIs(repository, plugin_repositories.RepositoryIndex.load(
				"https://github.com/example/plugins/tree/v2/catalog"))
		self.assertEqual(requests, [
			"https://raw.githubusercontent.com/example/plugins/v2/catalog/extera-plugins.json",
			mirror_index,
			mirror_plugin,
		])

	def test_direct_index_does_not_fall_back_to_github_mirror(self):
		with patch.object(plugin_repositories, "_read_https",
			side_effect=URLError("offline")) as read_url:
			with self.assertRaises(URLError):
				plugin_repositories.RepositoryIndex.load(
					"https://plugins.example.org/catalog/extera-plugins.json")
			self.assertEqual(read_url.call_count, 1)

	def test_updates_for_recovers_from_malformed_installed_version(self):
		repository = plugin_repositories.RepositoryIndex(
			"https://example.com/catalog/extera-plugins.json",
			{"schema": 1, "name": "Example", "plugins": [{
				"id": "demo_plugin", "name": "Demo", "version": "2.0",
				"file": "demo.plugin", "size": 1, "sha256": "0" * 64,
			}]})
		registry = type("Registry", (), {"entries": {
			"demo_plugin": {"metadata": {"version": "broken"}},
		}})()
		self.assertEqual([item.plugin_id for item in repository.updates_for(registry)],
			["demo_plugin"])

	def test_download_verified_accepts_elyx_zip_catalog_entry(self):
		archive_stream = io.BytesIO()
		with zipfile.ZipFile(archive_stream, "w") as archive:
			archive.writestr("refmap.yml", json.dumps({"main": "main.py", "metainfo": "metainfo.yml"}))
			archive.writestr("metainfo.yml", json.dumps({
				"__id__": "archive_demo", "__name__": "Archive Demo",
				"__version__": "1.0"}))
			archive.writestr("main.py", '''
from base_plugin import BasePlugin
class Plugin(BasePlugin):
    def on_plugin_load(self): self.set_setting("started", True)
''')
		payload = archive_stream.getvalue()
		entry = {
			"id": "archive_demo", "name": "Archive Demo", "version": "1.0",
			"file": "plugins/archive_demo.elyx.zip", "size": len(payload),
			"sha256": hashlib.sha256(payload).hexdigest(),
		}
		repository = plugin_repositories.RepositoryIndex(
			"https://example.com/catalog/extera-plugins.json",
			{"schema": 1, "name": "Example", "plugins": [entry]})
		from registry import PluginRegistry
		from runtime import PluginRuntime
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			registry = PluginRegistry(root / "registry.json")
			runtime = PluginRuntime()
			try:
				with patch("file_utils._data_root", root / "data"), patch.object(
					plugin_repositories, "_read_https", return_value=payload):
					target = repository.install(
						repository.plugins[0], registry, runtime, enable=True)
				self.assertEqual(target.suffix, ".zip")
				self.assertTrue(registry.entries["archive_demo"]["enabled"])
				self.assertTrue(runtime._plugins["archive_demo"][0].get_setting("started"))
			finally:
				runtime.close()

	def test_install_updates_running_plugin_across_file_extensions(self):
		from registry import PluginRegistry
		from runtime import PluginRuntime

		old_source = b'''\
from base_plugin import BasePlugin
from ui.settings import Input
__id__ = "update_demo"
__name__ = "Update Demo"
__version__ = "1.0"
class Plugin(BasePlugin):
    def create_settings(self): return [Input(key="saved", text="Saved", default="init")]
'''
		new_source = b'''\
from base_plugin import BasePlugin
from ui.settings import Input
__id__ = "update_demo"
__name__ = "Update Demo"
__version__ = "2.0"
class Plugin(BasePlugin):
    def create_settings(self): return [Input(key="saved", text="Saved", default="init")]
    def on_plugin_load(self): self.set_setting("loaded_version", 2)
'''
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			plugin_dir = root / "data" / "plugins"
			plugin_dir.mkdir(parents=True)
			old_path = plugin_dir / "update_demo.plugin"
			old_path.write_bytes(old_source)
			registry = PluginRegistry(root / "registry.json")
			runtime = PluginRuntime()
			try:
				registry.register(old_path)
				registry.enable("update_demo", runtime)
				registry.set_setting("update_demo", "saved", "keep", runtime)
				entry = {
					"id": "update_demo", "name": "Update Demo", "version": "2.0",
					"file": "plugins/update_demo.py", "size": len(new_source),
					"sha256": hashlib.sha256(new_source).hexdigest(),
				}
				repository = plugin_repositories.RepositoryIndex(
					"https://example.com/catalog/extera-plugins.json",
					{"schema": 1, "name": "Example", "plugins": [entry]})
				with patch("file_utils._data_root", root / "data"), patch.object(
					plugin_repositories, "_read_https", return_value=new_source):
					target = repository.install(
						repository.plugins[0], registry, runtime, enable=True)

				self.assertEqual(target.suffix, ".py")
				self.assertNotEqual(target, old_path)
				self.assertFalse(old_path.exists())
				self.assertEqual(registry.entries["update_demo"]["path"], str(target))
				self.assertTrue(registry.entries["update_demo"]["enabled"])
				self.assertEqual(registry.entries["update_demo"]["settings"]["saved"], "keep")
				self.assertEqual(runtime._plugins["update_demo"][0].get_setting(
					"loaded_version"), 2)
			finally:
				runtime.close()

	def test_install_updates_running_python_plugin_to_elyx_archive(self):
		from registry import PluginRegistry
		from runtime import PluginRuntime

		old_source = b'''\
from base_plugin import BasePlugin
from ui.settings import Input
__id__ = "cross_format"
__name__ = "Cross Format"
__version__ = "1.0"
class Plugin(BasePlugin):
    def create_settings(self): return [Input(key="saved", text="Saved", default="init")]
    def on_plugin_load(self): self.set_setting("loaded_version", 1)
'''
		archive_stream = io.BytesIO()
		with zipfile.ZipFile(archive_stream, "w") as archive:
			archive.writestr("refmap.yml", json.dumps({
				"main": "main.py", "metainfo": "metainfo.yml"}))
			archive.writestr("metainfo.yml", json.dumps({
				"__id__": "cross_format", "__name__": "Cross Format",
				"__version__": "2.0"}))
			archive.writestr("main.py", '''
from base_plugin import BasePlugin
from ui.settings import Input
class Plugin(BasePlugin):
    def create_settings(self): return [Input(key="saved", text="Saved", default="init")]
    def on_plugin_load(self): self.set_setting("loaded_version", 2)
''')
		new_archive = archive_stream.getvalue()
		entry = {
			"id": "cross_format", "name": "Cross Format", "version": "2.0",
			"file": "plugins/cross_format.elyx.zip", "size": len(new_archive),
			"sha256": hashlib.sha256(new_archive).hexdigest(),
		}
		repository = plugin_repositories.RepositoryIndex(
			"https://example.com/catalog/extera-plugins.json",
			{"schema": 1, "name": "Example", "plugins": [entry]})
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			plugin_dir = root / "data" / "plugins"
			plugin_dir.mkdir(parents=True)
			old_path = plugin_dir / "cross_format.plugin"
			old_path.write_bytes(old_source)
			registry = PluginRegistry(root / "registry.json")
			runtime = PluginRuntime()
			try:
				registry.register(old_path)
				registry.enable("cross_format", runtime)
				registry.set_setting("cross_format", "saved", "keep", runtime)
				with patch("file_utils._data_root", root / "data"), patch.object(
					plugin_repositories, "_read_https", return_value=new_archive):
					target = repository.install(
						repository.plugins[0], registry, runtime, enable=True)
				self.assertEqual(target.suffixes[-2:], [".elyx", ".zip"])
				self.assertTrue(target.name.startswith("cross_format-"))
				self.assertFalse(old_path.exists())
				self.assertEqual(registry.entries["cross_format"]["settings"]["saved"], "keep")
				self.assertEqual(runtime._plugins["cross_format"][0].get_setting(
					"loaded_version"), 2)
			finally:
				runtime.close()

	def test_install_updates_running_elyx_archive_to_python_plugin(self):
		from registry import PluginRegistry
		from runtime import PluginRuntime

		archive_stream = io.BytesIO()
		with zipfile.ZipFile(archive_stream, "w") as archive:
			archive.writestr("refmap.yml", json.dumps({
				"main": "main.py", "metainfo": "metainfo.yml"}))
			archive.writestr("metainfo.yml", json.dumps({
				"__id__": "elyx_to_python", "__name__": "Elyx to Python",
				"__version__": "1.0"}))
			archive.writestr("main.py", '''
from base_plugin import BasePlugin
from ui.settings import Input
class Plugin(BasePlugin):
    def create_settings(self): return [Input(key="saved", text="Saved", default="init")]
    def on_plugin_load(self): self.set_setting("loaded_version", 1)
''')
		old_archive = archive_stream.getvalue()
		new_source = b'''\
from base_plugin import BasePlugin
from ui.settings import Input
__id__ = "elyx_to_python"
__name__ = "Elyx to Python"
__version__ = "2.0"
class Plugin(BasePlugin):
    def create_settings(self): return [Input(key="saved", text="Saved", default="init")]
    def on_plugin_load(self): self.set_setting("loaded_version", 2)
'''
		entry = {
			"id": "elyx_to_python", "name": "Elyx to Python", "version": "2.0",
			"file": "plugins/elyx_to_python.plugin", "size": len(new_source),
			"sha256": hashlib.sha256(new_source).hexdigest(),
		}
		repository = plugin_repositories.RepositoryIndex(
			"https://example.com/catalog/extera-plugins.json",
			{"schema": 1, "name": "Example", "plugins": [entry]})
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			plugin_dir = root / "data" / "plugins"
			plugin_dir.mkdir(parents=True)
			old_path = plugin_dir / "elyx_to_python.elyx.zip"
			old_path.write_bytes(old_archive)
			registry = PluginRegistry(root / "registry.json")
			runtime = PluginRuntime()
			try:
				registry.register(old_path)
				registry.enable("elyx_to_python", runtime)
				registry.set_setting("elyx_to_python", "saved", "keep", runtime)
				with patch("file_utils._data_root", root / "data"), patch.object(
					plugin_repositories, "_read_https", return_value=new_source):
					target = repository.install(
						repository.plugins[0], registry, runtime, enable=True)
				self.assertEqual(target.suffix, ".plugin")
				self.assertFalse(old_path.exists())
				self.assertEqual(registry.entries["elyx_to_python"]["settings"]["saved"],
					"keep")
				self.assertEqual(runtime._plugins["elyx_to_python"][0].get_setting(
					"loaded_version"), 2)
			finally:
				runtime.close()

	def test_failed_update_restores_previous_running_plugin(self):
		from registry import PluginRegistry
		from runtime import PluginRuntime

		old_source = b'''\
from base_plugin import BasePlugin
from ui.settings import Input
__id__ = "rollback_demo"
__name__ = "Rollback Demo"
__version__ = "1.0"
class Plugin(BasePlugin):
    def create_settings(self): return [Input(key="saved", text="Saved", default="init")]
    def on_plugin_load(self): self.set_setting("loaded_version", 1)
'''
		new_source = b'''\
from base_plugin import BasePlugin
__id__ = "rollback_demo"
__name__ = "Rollback Demo"
__version__ = "2.0"
class Plugin(BasePlugin):
    def on_plugin_load(self): raise RuntimeError("load-failed")
'''
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			plugin_dir = root / "data" / "plugins"
			plugin_dir.mkdir(parents=True)
			old_path = plugin_dir / "rollback_demo.plugin"
			old_path.write_bytes(old_source)
			registry = PluginRegistry(root / "registry.json")
			runtime = PluginRuntime()
			try:
				registry.register(old_path)
				registry.enable("rollback_demo", runtime)
				registry.set_setting("rollback_demo", "saved", "keep", runtime)
				entry = {
					"id": "rollback_demo", "name": "Rollback Demo", "version": "2.0",
					"file": "plugins/rollback_demo.py", "size": len(new_source),
					"sha256": hashlib.sha256(new_source).hexdigest(),
				}
				repository = plugin_repositories.RepositoryIndex(
					"https://example.com/catalog/extera-plugins.json",
					{"schema": 1, "name": "Example", "plugins": [entry]})
				with patch("file_utils._data_root", root / "data"), patch.object(
					plugin_repositories, "_read_https", return_value=new_source):
					with self.assertRaisesRegex(RuntimeError, "load-failed"):
						repository.install(repository.plugins[0], registry, runtime, enable=True)

				self.assertTrue(old_path.exists())
				self.assertEqual(registry.entries["rollback_demo"]["path"], str(old_path))
				self.assertTrue(registry.entries["rollback_demo"]["enabled"])
				self.assertEqual(registry.entries["rollback_demo"]["settings"]["saved"], "keep")
				self.assertEqual(runtime._plugins["rollback_demo"][0].get_setting(
					"loaded_version"), 1)
				self.assertEqual(list(plugin_dir.glob("rollback_demo*")), [old_path])
			finally:
				runtime.close()

	def test_failed_cross_format_update_restores_running_python_plugin(self):
		from registry import PluginRegistry
		from runtime import PluginRuntime

		old_source = b'''\
from base_plugin import BasePlugin
from ui.settings import Input
__id__ = "cross_format_rollback"
__name__ = "Cross Format Rollback"
__version__ = "1.0"
class Plugin(BasePlugin):
    def create_settings(self): return [Input(key="saved", text="Saved", default="init")]
    def on_plugin_load(self): self.set_setting("loaded_version", 1)
'''
		archive_stream = io.BytesIO()
		with zipfile.ZipFile(archive_stream, "w") as archive:
			archive.writestr("refmap.yml", json.dumps({
				"main": "main.py", "metainfo": "metainfo.yml"}))
			archive.writestr("metainfo.yml", json.dumps({
				"__id__": "cross_format_rollback",
				"__name__": "Cross Format Rollback", "__version__": "2.0"}))
			archive.writestr("main.py", '''
from base_plugin import BasePlugin
class Plugin(BasePlugin):
    def on_plugin_load(self): raise RuntimeError("elyx-load-failed")
''')
		bad_archive = archive_stream.getvalue()
		entry = {
			"id": "cross_format_rollback", "name": "Cross Format Rollback",
			"version": "2.0", "file": "plugins/cross_format_rollback.elyx.zip",
			"size": len(bad_archive), "sha256": hashlib.sha256(bad_archive).hexdigest(),
		}
		repository = plugin_repositories.RepositoryIndex(
			"https://example.com/catalog/extera-plugins.json",
			{"schema": 1, "name": "Example", "plugins": [entry]})
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			plugin_dir = root / "data" / "plugins"
			plugin_dir.mkdir(parents=True)
			old_path = plugin_dir / "cross_format_rollback.plugin"
			old_path.write_bytes(old_source)
			registry = PluginRegistry(root / "registry.json")
			runtime = PluginRuntime()
			try:
				registry.register(old_path)
				registry.enable("cross_format_rollback", runtime)
				registry.set_setting("cross_format_rollback", "saved", "keep", runtime)
				with patch("file_utils._data_root", root / "data"), patch.object(
					plugin_repositories, "_read_https", return_value=bad_archive):
					with self.assertRaisesRegex(RuntimeError, "elyx-load-failed"):
						repository.install(repository.plugins[0], registry, runtime,
							enable=True)
				self.assertTrue(old_path.exists())
				self.assertEqual(registry.entries["cross_format_rollback"]["path"],
					str(old_path))
				self.assertTrue(registry.entries["cross_format_rollback"]["enabled"])
				self.assertEqual(registry.entries["cross_format_rollback"]["settings"]["saved"],
					"keep")
				self.assertEqual(runtime._plugins["cross_format_rollback"][0].get_setting(
					"loaded_version"), 1)
				self.assertEqual(list(plugin_dir.glob("cross_format_rollback*")),
					[old_path])
			finally:
				runtime.close()


if __name__ == "__main__":
	unittest.main()
