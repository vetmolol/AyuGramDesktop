import hashlib
import json
import unittest
from unittest.mock import patch
from urllib.error import URLError

import plugin_repositories


class PluginRepositoryMirrorTests(unittest.TestCase):
	def setUp(self):
		plugin_repositories.RepositoryIndex._cache.clear()

	def tearDown(self):
		plugin_repositories.RepositoryIndex._cache.clear()

	def test_version_key_ignores_non_numeric_suffix(self):
		self.assertGreater(
			plugin_repositories.version_key("1.10.0-beta.3"),
			plugin_repositories.version_key("1.9.9"))
		self.assertEqual(plugin_repositories.version_key("2.0.0-beta.3"),
			plugin_repositories.version_key("2.0.0"))
		self.assertEqual(plugin_repositories.version_key("2.0"),
			plugin_repositories.version_key("2.0.0"))
		with self.assertRaisesRegex(ValueError, "numeric component"):
			plugin_repositories.version_key("beta")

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


if __name__ == "__main__":
	unittest.main()
