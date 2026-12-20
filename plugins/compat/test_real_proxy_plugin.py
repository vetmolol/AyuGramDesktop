import os
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from android_telegram import ConnectionsManager
from hook_utils import dynamic_proxy
from tl_shims import RequestTimeDelegate


class _FakeSocket:
	def __init__(self, replies):
		self.replies = list(replies)
		self.sent = []
	def settimeout(self, _timeout):
		pass
	def sendall(self, value):
		self.sent.append(value)
	def recv(self, size):
		value = self.replies.pop(0)
		if len(value) > size:
			self.replies.insert(0, value[size:])
			return value[:size]
		return value
	def __enter__(self):
		return self
	def __exit__(self, *_args):
		return False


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
			connect.return_value = _FakeSocket([
				b"\x05\x00", b"\x05\x00\x00\x01", b"\x00\x00\x00\x00\x00\x00"])
			thread = manager.checkProxy("proxy.example", 1080, "", "", "",
				Callback())
			self.assertIsInstance(thread, threading.Thread)
			self.assertTrue(finished.wait(2))
		self.assertGreaterEqual(result[0], 0)

	def test_socks5_probe_authenticates_and_connects_to_telegram(self):
		from android_telegram import _socks5_connect
		connection = _FakeSocket([
			b"\x05\x02", b"\x01\x00", b"\x05\x00\x00\x01",
			b"\x00\x00\x00\x00\x00\x00"])

		_socks5_connect(connection, "user", "pass")

		self.assertEqual(connection.sent[0], b"\x05\x02\x00\x02")
		self.assertEqual(connection.sent[1], b"\x01\x04user\x04pass")
		self.assertTrue(connection.sent[2].startswith(b"\x05\x01\x00\x01"))

	def test_socks5_probe_rejects_bad_credentials(self):
		from android_telegram import _socks5_connect
		connection = _FakeSocket([b"\x05\x02", b"\x01\x01"])
		with self.assertRaises(OSError):
			_socks5_connect(connection, "user", "wrong")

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
