import json
import tempfile
import unittest
from pathlib import Path

from runtime import PluginRuntime, _read_plugin_string_arrays


class AndroidResourceArrayTests(unittest.TestCase):
	def test_elyx_resources_reach_array_adapter_during_plugin_load(self):
		with tempfile.TemporaryDirectory() as temporary:
			project = Path(temporary) / "elyx"
			(project / "src").mkdir(parents=True)
			values = project / "res" / "values"
			values.mkdir(parents=True)
			(values / "strings.xml").write_text(
				'<resources><string name="second">Two &amp; more</string></resources>',
				encoding="utf-8")
			(values / "arrays.xml").write_text(
				'<resources><string-array name="choices">'
				'<item>One</item><item>@string/second</item>'
				'</string-array></resources>', encoding="utf-8")
			(project / "refmap.yml").write_text(json.dumps({
				"metainfo": "metainfo.yml", "main": "src/main.py"}),
				encoding="utf-8")
			(project / "metainfo.yml").write_text(json.dumps({
				"id": "resource_array_test", "name": "Resource Array Test"}),
				encoding="utf-8")
			(project / "src" / "main.py").write_text('''
from base_plugin import BasePlugin
from org.telegram.messenger import ApplicationLoader, R
from android_views import ArrayAdapter, ListView
class Plugin(BasePlugin):
    def on_plugin_load(self):
        context = ApplicationLoader.applicationContext
        adapter = ArrayAdapter.createFromResource(context, R.array.choices, 23)
        self.list_view = ListView(context)
        self.list_view.setAdapter(adapter)
        self.values = [child.text for child in self.list_view.children]
''', encoding="utf-8")
			runtime = PluginRuntime()
			try:
				runtime.load(project, dependency_requirements=[])
				plugin = runtime._plugins["resource_array_test"][0]
				self.assertEqual(plugin.values, ["One", "Two & more"])
			finally:
				runtime.close()

	def test_elyx_integer_arrays_resolve_integer_references(self):
		with tempfile.TemporaryDirectory() as temporary:
			project = Path(temporary) / "elyx"
			(project / "src").mkdir(parents=True)
			values = project / "res" / "values"
			values.mkdir(parents=True)
			(values / "integers.xml").write_text(
				'<resources><integer name="answer">42</integer></resources>',
				encoding="utf-8")
			(values / "arrays.xml").write_text(
				'<resources><integer-array name="counts">'
				'<item>1</item><item>0x10</item><item>@integer/answer</item>'
				'</integer-array></resources>', encoding="utf-8")
			(project / "refmap.yml").write_text(json.dumps({
				"metainfo": "metainfo.yml", "main": "src/main.py"}),
				encoding="utf-8")
			(project / "metainfo.yml").write_text(json.dumps({
				"id": "integer_array_test", "name": "Integer Array Test"}),
				encoding="utf-8")
			(project / "src" / "main.py").write_text('''
from base_plugin import BasePlugin
from org.telegram.messenger import ApplicationLoader, R
class Plugin(BasePlugin):
    def on_plugin_load(self):
        context = ApplicationLoader.applicationContext
        self.values = context.getResources().getIntArray(R.array.counts)
''', encoding="utf-8")
			runtime = PluginRuntime()
			try:
				runtime.load(project, dependency_requirements=[])
				plugin = runtime._plugins["integer_array_test"][0]
				self.assertEqual(plugin.values, [1, 16, 42])
			finally:
				runtime.close()

	def test_missing_plugin_array_has_a_specific_error(self):
		with tempfile.TemporaryDirectory() as temporary:
			project = Path(temporary)
			values = project / "res" / "values"
			values.mkdir(parents=True)
			(values / "arrays.xml").write_text(
				'<resources><string-array name="present">'
				'<item>ok</item></string-array></resources>', encoding="utf-8")
			runtime = PluginRuntime()
			runtime._plugin_string_arrays["no_array_plugin"] = \
				_read_plugin_string_arrays(project)
			try:
				with self.assertRaisesRegex(ValueError, "R.array.missing_choices"):
					runtime.get_plugin_string_array(
						"no_array_plugin", "missing_choices")
			finally:
				runtime.close()

	def test_invalid_android_values_xml_is_rejected(self):
		with tempfile.TemporaryDirectory() as temporary:
			values = Path(temporary) / "res" / "values"
			values.mkdir(parents=True)
			(values / "arrays.xml").write_text(
				"<resources><string-array", encoding="utf-8")
			with self.assertRaisesRegex(ValueError, "Invalid Android values resource"):
				_read_plugin_string_arrays(temporary)


if __name__ == "__main__":
	unittest.main()
