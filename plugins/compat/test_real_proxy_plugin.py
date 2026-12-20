import os
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from android_telegram import ConnectionsManager
from hook_utils import dynamic_proxy
from tl_shims import RequestTimeDelegate


class RequestTimeDelegateTests(unittest.TestCase):
	def test_callback_interface_can_be_implemented_by_desktop_python_proxy(self):
		seen = []

		class Callback(dynamic_proxy(RequestTimeDelegate)):
			def run(self, time_ms):
				seen.append(time_ms)

		callback = Callback()
		callback.run(27)
		self.assertEqual(seen, [27])

	def test_check_proxy_calls_delegate_asynchronously_with_latency(self):
		finished = threading.Event()
		result = []

		class Callback:
			def run(self, time_ms):
				result.append(time_ms)
				finished.set()

		manager = ConnectionsManager.getInstance(0)
		with patch("android_telegram.socket.create_connection") as connect:
			connect.return_value.__enter__.return_value = object()
			thread = manager.checkProxy("proxy.example", 1080, "", "", "",
				Callback())
			self.assertIsInstance(thread, threading.Thread)
			self.assertTrue(finished.wait(2))
		self.assertGreaterEqual(result[0], 0)

	def test_check_proxy_reports_unreachable_endpoint(self):
		finished = threading.Event()
		result = []
		manager = ConnectionsManager.getInstance(0)
		def callback(time_ms):
			result.append(time_ms)
			finished.set()
		with patch("android_telegram.socket.create_connection", side_effect=OSError):
			manager.checkProxy("proxy.example", 1080, "", "", "", callback)
			self.assertTrue(finished.wait(2))
		self.assertEqual(result, [-1])

	def test_check_proxy_validates_arguments(self):
		manager = ConnectionsManager.getInstance(0)
		with self.assertRaises(ValueError):
			manager.checkProxy("proxy.example", 0, "", "", "", lambda _ms: None)
		with self.assertRaises(TypeError):
			manager.checkProxy("proxy.example", 1080, "", "", "", object())

	@unittest.skipUnless(os.environ.get("AYUGRAM_REAL_PROXY_PLUGIN"),
		"Set AYUGRAM_REAL_PROXY_PLUGIN to Th3ProxyTools.plugin")
	def test_real_th3_proxy_tools_plugin_loads(self):
		from runtime import PluginRuntime
		path = Path(os.environ["AYUGRAM_REAL_PROXY_PLUGIN"])
		self.assertTrue(path.is_file())
		runtime = PluginRuntime()
		try:
			runtime.load(path)
			self.assertIn("th3_proxy_tools", runtime._plugins)
			plugin = runtime._plugins["th3_proxy_tools"][0]
			self.assertEqual(plugin.__class__.__name__, "Th3ProxyTools")
			self.assertEqual(len(plugin.create_settings()), 15)
		finally:
			runtime.close()


if __name__ == "__main__":
	unittest.main()
