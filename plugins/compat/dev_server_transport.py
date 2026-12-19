"""Authenticated Windows named-pipe transport for the exteraGram dev server."""

from __future__ import annotations

import base64
import json
import os
import secrets
import socket
import threading
import time
import uuid
from multiprocessing.connection import Client, Listener
from pathlib import Path


_LOCK = threading.RLock()


def _state_path():
	local_app_data = os.environ.get("LOCALAPPDATA")
	if not local_app_data:
		local_app_data = str(Path.home() / "AppData" / "Local")
	return Path(local_app_data) / "AyuGramDesktop" / "exteragram-dev-server.json"


class _PipeClient:
	def __init__(self, connection, server):
		self.connection = connection
		self.server = server
		self.timeout = None
		self.closed = False
		self.buffer = bytearray()

	def settimeout(self, timeout):
		self.timeout = timeout

	def recv(self, size):
		if self.closed:
			return b""
		if not self.buffer:
			deadline = (None if self.timeout is None else
				time.monotonic() + self.timeout)
			while True:
				try:
					if self.connection.poll(0.25):
						break
				except (EOFError, OSError):
					return b""
				if self.server.closed:
					return b""
				if deadline is not None and time.monotonic() >= deadline:
					raise socket.timeout("named pipe receive timed out")
			try:
				self.buffer.extend(self.connection.recv_bytes())
			except (EOFError, OSError):
				return b""
		chunk = bytes(self.buffer[:size])
		del self.buffer[:size]
		return chunk

	def sendall(self, data):
		self.connection.send_bytes(data)

	def close(self):
		if not self.closed:
			self.closed = True
			self.connection.close()


class _PipeServer:
	def __init__(self, listener, state_path, address, authkey):
		self.listener = listener
		self.state_path = state_path
		self.address = address
		self.authkey = authkey
		self.closed = False

	def settimeout(self, _timeout):
		return None

	def accept(self):
		while not self.closed:
			try:
				return _PipeClient(self.listener.accept(), self), None
			except OSError:
				if self.closed:
					break
				raise
			except Exception as error:
				if error.__class__.__name__ == "AuthenticationError":
					continue
				if self.closed:
					break
				raise
		raise OSError("development server is closed")

	def _remove_endpoint(self):
		try:
			state = json.loads(self.state_path.read_text(encoding="utf-8"))
		except (OSError, ValueError):
			state = None
		if isinstance(state, dict) and state.get("address") == self.address:
			self.state_path.unlink(missing_ok=True)

	def close(self, *, wake=True):
		if self.closed:
			return
		self.closed = True
		if wake:
			def wake_listener():
				try:
					client = Client(self.address, family="AF_PIPE", authkey=self.authkey)
					client.close()
				except Exception:
					pass

			wake_thread = threading.Thread(target=wake_listener, daemon=True)
			wake_thread.start()
			wake_thread.join(1)
		self.listener.close()
		try:
			self._remove_endpoint()
		except OSError:
			pass


def connect():
	"""Connect a local development client using the current user's endpoint file."""
	state = json.loads(_state_path().read_text(encoding="utf-8"))
	address = state.get("address")
	key = state.get("authkey")
	if not isinstance(address, str) or not isinstance(key, str):
		raise ValueError("invalid exteraGram development server endpoint")
	return Client(address, family="AF_PIPE", authkey=base64.b64decode(key, validate=True))


def install(sdk_module):
	"""Patch a loaded SDK module with an authenticated Windows pipe transport."""
	if os.name != "nt" or getattr(sdk_module, "_ayugram_transport_installed", False):
		return False
	server_class = getattr(sdk_module, "DevServer", None)
	if server_class is None:
		return False

	get_plugins_map = getattr(server_class, "_get_plugins_map", None)
	if callable(get_plugins_map):
		def desktop_get_plugins_map():
			controller = getattr(sdk_module, "PluginsController", None)
			get_instance = getattr(controller, "getInstance", None)
			instance = get_instance() if callable(get_instance) else None
			if instance is not None:
				sync_plugins = getattr(instance, "_sync_plugins", None)
				if callable(sync_plugins):
					sync_plugins(include_registered=True)
			plugins = get_plugins_map()
			if instance is not None and callable(sync_plugins):
				sync_plugins(include_registered=True)
			return plugins
		server_class._get_plugins_map = staticmethod(desktop_get_plugins_map)

	def start_server(cls):
		with _LOCK:
			if cls._is_running and cls._server_thread and cls._server_thread.is_alive():
				return cls._server_thread
			state_path = _state_path()
			state_path.parent.mkdir(parents=True, exist_ok=True)
			controller = getattr(sdk_module, "PluginsController", None)
			get_instance = getattr(controller, "getInstance", None)
			instance = get_instance() if callable(get_instance) else None
			if instance is not None:
				sync_plugins = getattr(instance, "_sync_plugins", None)
				if callable(sync_plugins):
					sync_plugins(include_registered=True)
			address = rf"\\.\pipe\exteragram-{uuid.uuid4().hex}"
			authkey = secrets.token_bytes(32)
			listener = Listener(address, family="AF_PIPE", authkey=authkey)
			temporary = state_path.with_name(
				state_path.name + "." + uuid.uuid4().hex + ".tmp")
			try:
				temporary.write_text(json.dumps({
					"address": address,
					"authkey": base64.b64encode(authkey).decode("ascii"),
				}), encoding="utf-8")
				os.replace(temporary, state_path)
			except BaseException:
				listener.close()
				temporary.unlink(missing_ok=True)
				raise
			cls._server_socket = _PipeServer(
				listener, state_path, address, authkey)
			cls._is_running = True
			cls._server_thread = threading.Thread(
				target=cls._server_thread_function,
				daemon=True,
				name="exteragram-dev-server",
			)
			cls._server_thread.start()
			try:
				module_log = getattr(sdk_module, "log", None)
				if callable(module_log):
					module_log("Server started on an authenticated Windows named pipe")
				set_dev_mode = getattr(sdk_module, "_set_dev_mode", None)
				if callable(set_dev_mode):
					set_dev_mode(True)
			except BaseException:
				cls._server_socket.close()
				cls._is_running = False
				raise
			return cls._server_thread

	def server_thread(cls):
		server = cls._server_socket
		try:
			while cls._is_running and server is not None:
				try:
					connection, _address = server.accept()
					if not cls._is_running:
						connection.close()
						break
					try:
						cls._handle_client(connection)
					except Exception as error:
						module_log = getattr(sdk_module, "log", None)
						if callable(module_log):
							module_log(f"Development-server client failed: {error}")
				except OSError:
					if not cls._is_running:
						break
					module_log = getattr(sdk_module, "log", None)
					if callable(module_log):
						module_log("Development-server named pipe stopped unexpectedly")
					cls._is_running = False
					server.close(wake=False)
					set_dev_mode = getattr(sdk_module, "_set_dev_mode", None)
					if callable(set_dev_mode):
						set_dev_mode(False)
					break
				except Exception as error:
					module_log = getattr(sdk_module, "log", None)
					if callable(module_log):
						module_log(f"Development-server transport failed: {error}")
					cls._is_running = False
					server.close(wake=False)
					set_dev_mode = getattr(sdk_module, "_set_dev_mode", None)
					if callable(set_dev_mode):
						set_dev_mode(False)
					break
		finally:
			if not cls._is_running and cls._server_socket is server:
				cls._server_socket = None

	def stop_server(cls):
		with _LOCK:
			if not cls._is_running:
				return False
			cls._is_running = False
			active_platform = getattr(cls, "_active_platform", None)
			if getattr(cls, "_active_debugging", False) and active_platform:
				cls.stop_remote_debugging(active_platform)
			server = cls._server_socket
			cls._server_socket = None
			if server is not None:
				server.close()
			set_dev_mode = getattr(sdk_module, "_set_dev_mode", None)
			if callable(set_dev_mode):
				set_dev_mode(False)
			engine = getattr(sdk_module, "PluginsController", None)
			engines = engine.getEngines() if engine is not None else {}
			python_engine = engines.get("python") if hasattr(engines, "get") else None
			debugger_listener = getattr(python_engine, "debuggerListener", None)
			if debugger_listener:
				python_engine.setDebuggerListener(None)
			return True

	server_class.start_server = classmethod(start_server)
	server_class._server_thread_function = classmethod(server_thread)
	server_class.stop_server = classmethod(stop_server)
	sdk_module._ayugram_transport_installed = True
	return True
