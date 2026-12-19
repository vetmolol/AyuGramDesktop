import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from multiprocessing.connection import AuthenticationError, Client

import dev_server_transport
from plugin_imports import PluginLocalImporter


@unittest.skipUnless(os.name == "nt", "Windows named pipes are required")
class WindowsDevServerTransportTests(unittest.TestCase):
	def test_sdk_dev_server_ping_uses_authenticated_named_pipe(self):
		from android_telegram import install_modules
		install_modules()
		import dev_server

		state_root = tempfile.TemporaryDirectory()
		self.addCleanup(state_root.cleanup)
		with patch.dict(os.environ, {"LOCALAPPDATA": state_root.name}):
			self.assertTrue(dev_server_transport.install(dev_server))
			thread = dev_server.DevServer.start_server()
			client = None
			try:
				client = dev_server_transport.connect()
				client.send_bytes(b'{"@":"ping","#":917}')
				self.assertEqual(json.loads(client.recv_bytes().decode("utf-8")),
					{"#": 917, "pong": True})
				client.send_bytes(b'{"@":"get_plugins","#":918}')
				self.assertEqual(json.loads(client.recv_bytes().decode("utf-8")),
					{"#": 918})
				client.send_bytes(
					b'{"@":"enable_plugin","#":919,"plugin_id":"missing"}')
				self.assertEqual(json.loads(client.recv_bytes().decode("utf-8")),
					{"#": 919, "error": "Plugin not found"})
			finally:
				if client is not None:
					client.close()
				dev_server.DevServer.stop_server()
				thread.join(2)
			self.assertFalse(thread.is_alive())

	def test_client_peer_close_is_reported_as_eof(self):
		class Connection:
			def poll(self, _timeout):
				raise BrokenPipeError("peer closed")

		class Server:
			closed = False

		client = dev_server_transport._PipeClient(Connection(), Server())
		self.assertEqual(client.recv(4096), b"")

	def test_sdk_plugin_lookup_refreshes_registered_disabled_plugins(self):
		plugin_map = {}
		class Controller:
			def getInstance(self):
				self._sync_plugins()
				return self

			def _sync_plugins(self, include_registered=False):
				plugin_map.clear()
				if include_registered:
					plugin_map["demo"] = object()

		controller = Controller()
		class FakeDevServer:
			@staticmethod
			def _get_plugins_map():
				return module.PluginsController.getInstance().plugins

		controller.plugins = plugin_map
		module = SimpleNamespace(DevServer=FakeDevServer,
			PluginsController=SimpleNamespace(getInstance=controller.getInstance))
		with patch("dev_server_transport.os.name", "nt"):
			self.assertTrue(dev_server_transport.install(module))
		self.assertIs(module.DevServer._get_plugins_map(), plugin_map)
		self.assertIn("demo", plugin_map)

	def test_authenticated_pipe_runs_sdk_client_handler_and_stops_cleanly(self):
		state_root = tempfile.TemporaryDirectory()
		self.addCleanup(state_root.cleanup)
		with patch.dict(os.environ, {"LOCALAPPDATA": state_root.name}):
			self._exercise_authenticated_pipe(state_root.name)

	def _exercise_authenticated_pipe(self, directory):
		class FakeDevServer:
			_is_running = False
			_server_socket = None
			_server_thread = None
			_received = []

			@classmethod
			def _handle_client(cls, client):
				client.settimeout(2)
				payload = client.recv(4096)
				cls._received.append(payload)
				client.sendall(b'{"#":3,"pong":true}')
				client.close()

			@classmethod
			def _set_dev_mode(cls, enabled):
				cls._dev_mode = enabled

		class FakeModule(SimpleNamespace):
			pass

		module = FakeModule(DevServer=FakeDevServer, _set_dev_mode=lambda _enabled: None)
		self.assertTrue(dev_server_transport.install(module))
		thread = module.DevServer.start_server()
		state_path = Path(directory) / "AyuGramDesktop" / "exteragram-dev-server.json"
		state = json.loads(state_path.read_text(encoding="utf-8"))
		client = dev_server_transport.connect()
		client.send_bytes(b'{"@":"ping","#":3}')
		self.assertEqual(client.recv_bytes(), b'{"#":3,"pong":true}')
		client.close()
		self.assertEqual(FakeDevServer._received, [b'{"@":"ping","#":3}'])
		self.assertTrue(module.DevServer.stop_server())
		thread.join(2)
		self.assertFalse(thread.is_alive())
		self.assertFalse(FakeDevServer._is_running)
		self.assertFalse(state_path.exists())
		self.assertTrue(state["address"].startswith(r"\\.\pipe\exteragram-"))

	def test_invalid_pipe_authentication_cannot_send_commands(self):
		class FakeDevServer:
			_is_running = False
			_server_socket = None
			_server_thread = None
			_received = []

			@classmethod
			def _handle_client(cls, client):
				cls._received.append(client.recv(4096))

		with tempfile.TemporaryDirectory() as directory:
			module = SimpleNamespace(DevServer=FakeDevServer)
			with patch.dict(os.environ, {"LOCALAPPDATA": directory}):
				dev_server_transport.install(module)
				thread = module.DevServer.start_server()
				state = json.loads((Path(directory) / "AyuGramDesktop" / "exteragram-dev-server.json")
					.read_text(encoding="utf-8"))
				with self.assertRaises(AuthenticationError):
					Client(state["address"], family="AF_PIPE", authkey=b"invalid")
				self.assertEqual(FakeDevServer._received, [])
				module.DevServer.stop_server()
				thread.join(2)
				self.assertFalse(thread.is_alive())

	def test_stop_unblocks_an_idle_client_connection(self):
		started = threading.Event()
		class FakeDevServer:
			_is_running = False
			_server_socket = None
			_server_thread = None

			@classmethod
			def _handle_client(cls, client):
				client.settimeout(600)
				started.set()
				client.recv(4096)
				client.close()

		with tempfile.TemporaryDirectory() as directory:
			module = SimpleNamespace(DevServer=FakeDevServer)
			with patch.dict(os.environ, {"LOCALAPPDATA": directory}):
				dev_server_transport.install(module)
				thread = module.DevServer.start_server()
				client = dev_server_transport.connect()
				self.assertTrue(started.wait(2))
				self.assertTrue(module.DevServer.stop_server())
				thread.join(2)
				client.close()
				self.assertFalse(thread.is_alive())

	def test_plugin_import_patches_the_sdk_module(self):
		from types import ModuleType
		import sys

		module = ModuleType("dev_server")
		with tempfile.TemporaryDirectory() as directory:
			importer = PluginLocalImporter(directory, "_desktop_dev_server_test")
			with patch.dict(sys.modules, {"dev_server": module}), patch.object(
				dev_server_transport, "install", return_value=True) as install:
				self.assertIs(importer.import_module("dev_server"), module)
			install.assert_called_once_with(module)


if __name__ == "__main__":
	unittest.main()
