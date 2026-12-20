"""Plugin lifecycle and outgoing-text hooks for the desktop bridge."""

from __future__ import annotations

import hashlib
import base64
import copy
import ctypes
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import types
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from contextlib import contextmanager
from zipfile import ZipFile

from base_plugin import AppEvent, BasePlugin, HookResult, HookStrategy, MenuItemType
from metadata import (
	MAX_ARCHIVE_BYTES,
	MAX_ARCHIVE_ENTRIES,
	_safe_member,
	is_elyx_archive,
	inspect_source,
	plugin_file_suffix,
	validate_sdk_version,
)
from ui.settings import Custom, Divider, EditText, Input, Text

_MISSING_MODULE = object()
_PERSISTENT_NATIVE_FALLBACK_ORIGINAL = None


@contextmanager
def _plugin_scope(plugin, account=None):
    # SDK plugins sometimes use plugin_settings directly instead of BasePlugin
    # helpers. Bind those calls to the plugin currently being invoked.
    from client_utils import account_scope
    from plugin_settings import bind_plugin
    from extera_utils.lifecycle import plugin_context
    with plugin_context(plugin.id), bind_plugin(plugin), account_scope(account):
        yield


def _materialize_custom_rows(plugin, rows):
    rows = list(rows)
    for row in rows:
        if not isinstance(row, Custom) or row.factory is None:
            continue
        build = getattr(row.factory, "_desktop_build", None)
        if callable(build):
            row.view, row.item = build(plugin, row)
            continue
        from extera_utils.classes import get_peer
        if get_peer(row.factory) is None:
            continue
        from client_utils import get_selected_account
        try:
            account = get_selected_account()
        except RuntimeError:
            account = 0
        from android_telegram import DesktopFragment
        context = DesktopFragment.getInstance(account).getParentActivity()
        item = row.factory.create(plugin, row, row.factory_args)
        view = row.factory.createView(context, None, account, 0, None)
        if not callable(getattr(view, "serialize", None)):
            raise TypeError("CustomSetting.Factory.createView must return an Android View")
        row.factory.bindView(view, item, False, None, None)
        row.factory.attachedView(None, view, item)
        row.view, row.item = view, item
    return rows


def _materialize_plugin_runtime_assets(project_root, plugin_id):
	"""Expose Elyx ``packit`` assets at the Android-compatible files path.

	Some exteraGram plugins resolve DEX and native resources through
	``ApplicationLoader.applicationContext.getFilesDir()`` instead of their
	module directory.  Desktop keeps the same path contract and persists a
	validated copy for the plugin lifetime and subsequent launches.
	"""
	if project_root is None or not re.fullmatch(
		 r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", str(plugin_id)):
		return None
	source = Path(project_root) / "packit"
	if not source.is_dir():
		return None
	from file_utils import get_files_dir
	target = Path(get_files_dir()) / "plugins" / "ElyxPlugins" / str(plugin_id)
	target.parent.mkdir(parents=True, exist_ok=True)
	staging = Path(tempfile.mkdtemp(prefix=f".{plugin_id}-assets-",
		dir=target.parent))
	try:
		shutil.copytree(source, staging / "packit", symlinks=False)
		if target.exists():
			shutil.rmtree(target)
		os.replace(staging, target)
		return target
	except BaseException:
		shutil.rmtree(staging, ignore_errors=True)
		raise


def _read_plugin_string_arrays(project_root):
	"""Read Android string arrays shipped with an Elyx project."""
	if project_root is None:
		return {}
	project_root = Path(project_root)
	strings = {}
	arrays = {}
	resource_roots = (project_root / "res", project_root / "src" / "main" / "res")
	for resource_root in resource_roots:
		values_dir = resource_root / "values"
		if not values_dir.is_dir():
			continue
		parsed = []
		for path in sorted(values_dir.glob("*.xml"), key=lambda item: item.name.casefold()):
			try:
				parsed.append((path, ET.parse(path).getroot()))
			except (ET.ParseError, OSError) as error:
				raise ValueError(f"Invalid Android values resource {path.name}: {error}") from error
		for _path, root in parsed:
			for entry in root:
				name = entry.attrib.get("name")
				if not name:
					continue
				if entry.tag == "string":
					strings[name] = "".join(entry.itertext())
		for _path, root in parsed:
			for entry in root:
				name = entry.attrib.get("name")
				if not name or entry.tag not in ("string-array", "array"):
					continue
				items = []
				for item in entry.findall("item"):
					value = "".join(item.itertext())
					if value.startswith("@string/"):
						value = strings.get(value[8:], value)
					if not isinstance(value, str):
						value = str(value)
					items.append(value)
				arrays[name] = tuple(items)
	return arrays


def _read_plugin_int_arrays(project_root):
	"""Read Android integer arrays shipped with an Elyx project."""
	if project_root is None:
		return {}
	project_root = Path(project_root)
	integers = {}
	arrays = {}
	resource_roots = (project_root / "res", project_root / "src" / "main" / "res")
	for resource_root in resource_roots:
		values_dir = resource_root / "values"
		if not values_dir.is_dir():
			continue
		parsed = []
		for path in sorted(values_dir.glob("*.xml"), key=lambda item: item.name.casefold()):
			try:
				parsed.append((path, ET.parse(path).getroot()))
			except (ET.ParseError, OSError) as error:
				raise ValueError(f"Invalid Android values resource {path.name}: {error}") from error
		for _path, root in parsed:
			for entry in root:
				name = entry.attrib.get("name")
				if not name or not (entry.tag == "integer"
						or entry.tag == "item" and entry.attrib.get("type") == "integer"):
					continue
				value = "".join(entry.itertext()).strip()
				try:
					integers[name] = int(value, 0)
				except ValueError as error:
					raise ValueError(
						f"Invalid Android integer resource {name!r}: {value!r}") from error
		for _path, root in parsed:
			for entry in root:
				name = entry.attrib.get("name")
				if not name or entry.tag != "integer-array":
					continue
				items = []
				for item in entry.findall("item"):
					value = "".join(item.itertext()).strip()
					if value.startswith("@integer/"):
						value = str(integers.get(value[9:], value))
					try:
						items.append(int(value, 0))
					except ValueError as error:
						raise ValueError(
							f"Invalid Android integer-array item in {name!r}: {value!r}") from error
				arrays[name] = tuple(items)
	return arrays


class _DesktopNativeFunction:
	"""Callable native-function stand-in that accepts ctypes metadata."""

	def __init__(self, function):
		self._function = function
		self.restype = None
		self.argtypes = None

	def __call__(self, *args):
		return self._function(*args)


class _DesktopUnavailableNative:
	"""Safe handle for Android-only ELF libraries on Windows.

	Loading an ARM ``.so`` through ``ctypes.CDLL`` can terminate the Python
	process with an access violation before the plugin can report a normal
	compatibility error.  Keep symbol setup import-compatible and fail only when
	a plugin actually calls an unavailable symbol.
	"""

	def __getattr__(self, name):
		if name.startswith("__"):
			raise AttributeError(name)
		return _DesktopNativeFunction(
			lambda *_args, _name=name: (_ for _ in ()).throw(
				OSError(f"Android native library symbol {_name!r} is unavailable on Desktop")))


class _DesktopScl:
	"""Pure-Python SCL ABI used when an Elyx plugin ships ARM ``libscl.so``.

	PackIt uses SCL for small configuration documents.  Keeping the same opaque
	handle ABI lets its existing ``scl.Doc`` and ``scl.Value`` wrappers work on
	Windows without loading an Android ELF library.
	"""

	NULL, STRING, INT, UINT, FLOAT, BOOL, BYTES = range(7)
	DATE, DATETIME, DURATION, LIST, MAP, STRUCT, UNION = range(7, 14)

	def __init__(self):
		self._objects = {}
		self._next = 1
		self._buffers = []
		for name, function in {
			"scl_version": self._version,
			"scl_parse_str": self._parse_str,
			"scl_parse_file": self._parse_file,
			"scl_parse_str_opts": self._parse_str,
			"scl_parse_file_opts": self._parse_file,
			"scl_result_free_warnings": lambda *_args: None,
			"scl_doc_free": self._free,
			"scl_get": self._get,
			"scl_get_path": self._get_path,
			"scl_each_key": self._each_key,
			"scl_value_type": self._value_type,
			"scl_value_string": self._value_string,
			"scl_value_int": self._value_int,
			"scl_value_uint": self._value_uint,
			"scl_value_float": self._value_float,
			"scl_value_bool": self._value_bool,
			"scl_value_date": self._value_string,
			"scl_value_datetime": self._value_string,
			"scl_value_duration": self._value_string,
			"scl_value_is_null": lambda value: self._value(value) is None,
			"scl_value_bytes": self._value_bytes,
			"scl_list_len": lambda value: len(self._value(value) or []),
			"scl_list_get": self._list_get,
			"scl_struct_get": self._struct_get,
			"scl_struct_each": self._each_key,
			"scl_doc_new": lambda: self._store({}),
			"scl_val_string": lambda _doc, value: self._store(self._text(value)),
			"scl_val_int": lambda _doc, value: self._store(int(value)),
			"scl_val_uint": lambda _doc, value: self._store(int(value)),
			"scl_val_float": lambda _doc, value: self._store(float(value)),
			"scl_val_bool": lambda _doc, value: self._store(bool(value)),
			"scl_val_null": lambda _doc: self._store(None),
			"scl_val_bytes": lambda _doc, value, size: self._store(bytes(value[:int(size)])),
			"scl_val_list_new": lambda _doc: self._store([]),
			"scl_val_struct_new": lambda _doc: self._store({}),
			"scl_doc_list_push": self._list_push,
			"scl_doc_struct_set": self._struct_set,
			"scl_doc_set": self._struct_set,
			"scl_serialize": self._serialize,
			"scl_to_json": self._to_json,
			"scl_to_toml": self._to_toml,
			"scl_str_free": lambda *_args: None,
			"scl_str_result_free": lambda *_args: None,
		}.items():
			setattr(self, name, _DesktopNativeFunction(function))

	@staticmethod
	def _text(value):
		return value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)

	@staticmethod
	def _handle(value):
		return int(getattr(value, "value", value) or 0)

	def _store(self, value):
		handle = self._next
		self._next += 1
		self._objects[handle] = value
		return handle

	def _value(self, value):
		return self._objects.get(self._handle(value))

	def _version(self, major, minor):
		major._obj.value = 1
		minor._obj.value = 0

	def _parse_value(self, raw):
		text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else str(raw)
		try:
			return json.loads(text)
		except (TypeError, json.JSONDecodeError):
			try:
				import yaml
				return yaml.safe_load(text)
			except Exception as error:
				raise ValueError(f"SCL parsing failed: {error}") from error

	def _result(self, value):
		for module in tuple(sys.modules.values()):
			try:
				result_type = getattr(module, "SclResult", None)
			except Exception:
				continue
			if result_type is not None and getattr(module, "__name__", "").endswith(".scl.Native"):
				return result_type(True, self._store(value), None, None, 0)
		return types.SimpleNamespace(ok=True, doc=self._store(value), error=None,
			warnings=None, warningCount=0)

	def _parse_str(self, raw, *_args):
		try:
			return self._result(self._parse_value(raw))
		except Exception:
			return self._result(None)

	def _parse_file(self, raw, *_args):
		return self._parse_str(Path(self._text(raw)).read_bytes())

	def _free(self, value):
		self._objects.pop(self._handle(value), None)

	def _get(self, value, key):
		obj = self._value(value)
		return self._store(obj.get(self._text(key))) if isinstance(obj, dict) and self._text(key) in obj else None

	def _get_path(self, value, path):
		current = self._value(value)
		for key in self._text(path).split("."):
			if not isinstance(current, dict) or key not in current:
				return None
			current = current[key]
		return self._store(current)

	def _each_key(self, value, callback, userdata):
		obj = self._value(value)
		if isinstance(obj, dict):
			for key, item in obj.items():
				if not callback(str(key).encode(), self._store(item), userdata):
					break

	def _value_type(self, value):
		obj = self._value(value)
		if obj is None: return self.NULL
		if isinstance(obj, bool): return self.BOOL
		if isinstance(obj, int): return self.INT if obj < 0 else self.UINT
		if isinstance(obj, float): return self.FLOAT
		if isinstance(obj, bytes): return self.BYTES
		if isinstance(obj, list): return self.LIST
		if isinstance(obj, dict): return self.STRUCT
		return self.STRING

	def _write(self, pointer, value, ctype):
		ctypes.cast(pointer, ctypes.POINTER(ctype))[0] = value

	def _value_string(self, value, output):
		obj = self._value(value)
		if not isinstance(obj, str): return False
		self._write(output, obj.encode(), ctypes.c_char_p); return True

	def _value_int(self, value, output):
		obj = self._value(value)
		if isinstance(obj, bool) or not isinstance(obj, int): return False
		self._write(output, obj, ctypes.c_int64); return True

	def _value_uint(self, value, output):
		obj = self._value(value)
		if isinstance(obj, bool) or not isinstance(obj, int) or obj < 0: return False
		self._write(output, obj, ctypes.c_uint64); return True

	def _value_float(self, value, output):
		obj = self._value(value)
		if not isinstance(obj, (int, float)) or isinstance(obj, bool): return False
		self._write(output, float(obj), ctypes.c_double); return True

	def _value_bool(self, value, output):
		obj = self._value(value)
		if not isinstance(obj, bool): return False
		self._write(output, obj, ctypes.c_bool); return True

	def _value_bytes(self, value, output, size):
		obj = self._value(value)
		if not isinstance(obj, bytes): return False
		buffer = (ctypes.c_uint8 * len(obj))(*obj); self._buffers.append(buffer)
		ctypes.cast(output, ctypes.POINTER(ctypes.POINTER(ctypes.c_uint8)))[0] = buffer
		ctypes.cast(size, ctypes.POINTER(ctypes.c_size_t))[0] = len(obj); return True

	def _list_get(self, value, index):
		obj = self._value(value); index = int(index)
		return self._store(obj[index]) if isinstance(obj, list) and 0 <= index < len(obj) else None

	def _struct_get(self, value, key):
		return self._get(value, key)

	def _list_push(self, _doc, target, value):
		obj = self._value(target)
		if isinstance(obj, list): obj.append(copy.deepcopy(self._value(value)))

	def _struct_set(self, target, key, value, maybe_value=None):
		if maybe_value is not None: target, key, value = key, value, maybe_value
		obj = self._value(target)
		if isinstance(obj, dict): obj[self._text(key)] = copy.deepcopy(self._value(value))

	def _string_result(self, value):
		for module in tuple(sys.modules.values()):
			try:
				result_type = getattr(module, "SclStr", None)
			except Exception:
				continue
			if result_type is not None and getattr(module, "__name__", "").endswith(".scl.Native"):
				buffer = ctypes.create_string_buffer(value); self._buffers.append(buffer)
				return result_type(ctypes.cast(buffer, ctypes.c_char_p), len(value))
		return types.SimpleNamespace(data=value, len=len(value))

	def _serialize(self, value):
		return self._string_result(json.dumps(self._value(value), ensure_ascii=False).encode())

	def _to_json(self, value):
		return self._serialize(value)

	def _to_toml(self, value):
		return types.SimpleNamespace(ok=False, str=self._string_result(b""), error=b"TOML serializer unavailable")


class _DesktopPackitDb:
	"""Portable implementation of PackIt's small packdb C ABI."""

	_MAGIC = b"AYUGRAM_PACKDB\x01"

	def __init__(self):
		self._functions = {
			"packdb_write_raw": self._write_raw,
			"packdb_read_raw": self._read_raw,
			"packdb_open_from_payload": self._open_from_payload,
			"packdb_serialize_to": self._serialize_to,
			"packdb_open": self._open,
			"packdb_close": lambda _db: 0,
			"packdb_get": self._get,
			"packdb_set": self._set,
			"packdb_increment": self._increment,
			"packdb_award_has": self._award_has,
			"packdb_award_add": self._award_add,
			"packdb_award_list": self._award_list,
			"packdb_award_count": lambda db: len(db.awards),
			"packdb_entry_count": lambda db: len(db.values),
		}
		for name, function in self._functions.items():
			setattr(self, name, _DesktopNativeFunction(function))

	class _Db:
		def __init__(self, path="", account="", values=None, awards=None):
			self.path = path
			self.account = account
			self.values = values or {}
			self.awards = set(awards or ())

	@staticmethod
	def _text(value):
		if isinstance(value, bytes):
			return value.decode("utf-8", "replace")
		return str(value or "")

	@staticmethod
	def _bytes(value, length=None):
		if value is None:
			return b""
		if isinstance(value, bytes):
			return value[:length] if length is not None else value
		if isinstance(value, bytearray):
			data = bytes(value)
			return data[:length] if length is not None else data
		native_restore = _install_native_fallbacks()
		try:
			data = bytes(value)
			return data[:length] if length is not None else data
		except (TypeError, ValueError):
			return b""

	@staticmethod
	def _set_length(pointer, value):
		ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32))[0] = int(value)

	@classmethod
	def _decode(cls, payload):
		data = cls._bytes(payload)
		if not data.startswith(cls._MAGIC):
			return {}, set()
		position = len(cls._MAGIC)
		try:
			count = int.from_bytes(data[position:position + 4], "little")
			position += 4
			values = {}
			for _ in range(count):
				key_size = int.from_bytes(data[position:position + 4], "little")
				position += 4
				key = data[position:position + key_size].decode("utf-8")
				position += key_size
				values[key] = int.from_bytes(data[position:position + 8], "little", signed=True)
				position += 8
			award_count = int.from_bytes(data[position:position + 4], "little")
			position += 4
			awards = set()
			for _ in range(award_count):
				key_size = int.from_bytes(data[position:position + 4], "little")
				position += 4
				awards.add(data[position:position + key_size].decode("utf-8"))
				position += key_size
			return values, awards
		except (IndexError, UnicodeDecodeError, ValueError):
			return {}, set()

	@classmethod
	def _encode(cls, db):
		payload = bytearray(cls._MAGIC)
		payload.extend(len(db.values).to_bytes(4, "little"))
		for key, value in db.values.items():
			encoded = str(key).encode("utf-8")
			payload.extend(len(encoded).to_bytes(4, "little"))
			payload.extend(encoded)
			payload.extend(int(value).to_bytes(8, "little", signed=True))
		payload.extend(len(db.awards).to_bytes(4, "little"))
		for award in sorted(db.awards):
			encoded = str(award).encode("utf-8")
			payload.extend(len(encoded).to_bytes(4, "little"))
			payload.extend(encoded)
		return bytes(payload)

	def _write_raw(self, path, _account, payload, length):
		path = self._text(path)
		Path(path).parent.mkdir(parents=True, exist_ok=True)
		Path(path).write_bytes(self._bytes(payload, int(length)))
		return 0

	def _read_raw(self, path, _account, output, length):
		try:
			data = Path(self._text(path)).read_bytes()
		except OSError:
			return -1
		capacity = int(length.contents.value) if hasattr(length, "contents") else int(
			ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))[0])
		if len(data) > capacity:
			self._set_length(length, len(data))
			return -2
		ctypes.memmove(output, data, len(data))
		self._set_length(length, len(data))
		return 0

	def _open_from_payload(self, path, account, payload, length):
		data = self._bytes(payload, int(length)) if payload else b""
		values, awards = self._decode(data)
		return self._Db(self._text(path), self._text(account), values, awards)

	def _serialize_to(self, db, output, length):
		data = self._encode(db)
		capacity = int(ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))[0])
		if len(data) > capacity:
			self._set_length(length, len(data))
			return -2
		ctypes.memmove(output, data, len(data))
		self._set_length(length, len(data))
		return 0

	def _open(self, path, account):
		path_text = self._text(path)
		try:
			import zlib
			data = zlib.decompress(Path(path_text).read_bytes())
		except (OSError, zlib.error):
			data = b""
		values, awards = self._decode(data)
		return self._Db(path_text, self._text(account), values, awards)

	def _get(self, db, key, default):
		return int(db.values.get(self._text(key), int(default)))

	def _set(self, db, key, value):
		db.values[self._text(key)] = int(value)
		return 0

	def _increment(self, db, key, amount):
		name = self._text(key)
		db.values[name] = int(db.values.get(name, 0)) + int(amount)
		return db.values[name]

	def _award_has(self, db, key):
		return int(self._text(key) in db.awards)

	def _award_add(self, db, key):
		db.awards.add(self._text(key))
		return 0

	def _award_list(self, db, output, capacity):
		data = "".join(f"{award}\n" for award in sorted(db.awards)).encode()
		data = data[:max(0, int(capacity) - 1)]
		ctypes.memmove(output, data, len(data))
		ctypes.memset(ctypes.cast(output, ctypes.c_void_p).value + len(data), 0, 1)
		return len(db.awards)


class _DesktopPackitKey:
	"""Portable key/value fallback for PackIt's encrypted-key ABI."""

	def __init__(self):
		self._functions = {
			"packitkey_store": self._store,
			"packitkey_load": self._load,
			"packitkey_delete": self._delete,
			"packitkey_exists": self._exists,
		}
		for name, function in self._functions.items():
			setattr(self, name, _DesktopNativeFunction(function))

	@staticmethod
	def _text(value):
		if isinstance(value, bytes):
			return value.decode("utf-8", "replace")
		return str(value or "")

	@classmethod
	def _file(cls, directory, account, name):
		import hashlib
		key = "\0".join((cls._text(account), cls._text(name))).encode()
		return Path(cls._text(directory)) / (hashlib.sha256(key).hexdigest() + ".key")

	@staticmethod
	def _protect(data):
		if os.name != "nt":
			return b"AYU-PLAINTEXT\x01" + data
		try:
			class _Blob(ctypes.Structure):
				_fields_ = [("cbData", ctypes.c_uint32),
					("pbData", ctypes.POINTER(ctypes.c_ubyte))]
			input_buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
			input_blob = _Blob(len(data), input_buffer)
			output_blob = _Blob()
			if not ctypes.windll.crypt32.CryptProtectData(
				ctypes.byref(input_blob), None, None, None, None, 0,
				ctypes.byref(output_blob)):
				raise ctypes.WinError()
			try:
				return b"AYU-DPAPI\x01" + ctypes.string_at(
					output_blob.pbData, output_blob.cbData)
			finally:
				ctypes.windll.kernel32.LocalFree(output_blob.pbData)
		except Exception:
			return b"AYU-PLAINTEXT\x01" + data

	@staticmethod
	def _unprotect(data):
		if data.startswith(b"AYU-PLAINTEXT\x01"):
			return data[len(b"AYU-PLAINTEXT\x01"):]
		if not data.startswith(b"AYU-DPAPI\x01") or os.name != "nt":
			return data
		try:
			class _Blob(ctypes.Structure):
				_fields_ = [("cbData", ctypes.c_uint32),
					("pbData", ctypes.POINTER(ctypes.c_ubyte))]
			payload = data[len(b"AYU-DPAPI\x01"):]
			input_buffer = (ctypes.c_ubyte * len(payload)).from_buffer_copy(payload)
			input_blob = _Blob(len(payload), input_buffer)
			output_blob = _Blob()
			if not ctypes.windll.crypt32.CryptUnprotectData(
				ctypes.byref(input_blob), None, None, None, None, 0,
				ctypes.byref(output_blob)):
				raise ctypes.WinError()
			try:
				return ctypes.string_at(output_blob.pbData, output_blob.cbData)
			finally:
				ctypes.windll.kernel32.LocalFree(output_blob.pbData)
		except Exception:
			return b""

	@staticmethod
	def _bytes(value, length=None):
		data = bytes(value) if value is not None else b""
		return data[:length] if length is not None else data

	@staticmethod
	def _number(value):
		return int(getattr(value, "value", value))

	@staticmethod
	def _set_length(pointer, value):
		ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32))[0] = int(value)

	def _store(self, directory, account, name, value, length):
		path = self._file(directory, account, name)
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_bytes(self._protect(self._bytes(value, self._number(length))))
		return 0

	def _load(self, directory, account, name, output, length):
		try:
			data = self._unprotect(self._file(directory, account, name).read_bytes())
		except OSError:
			return -1
		capacity = int(ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))[0])
		if len(data) > capacity:
			self._set_length(length, len(data))
			return -2
		ctypes.memmove(output, data, len(data))
		self._set_length(length, len(data))
		return 0

	def _delete(self, directory, account, name):
		try:
			self._file(directory, account, name).unlink()
		except FileNotFoundError:
			pass
		return 0

	def _exists(self, directory, account, name):
		return int(self._file(directory, account, name).is_file())


class _DesktopPackitExport:
	"""Portable PackIt export/import container with the native ABI."""

	_MAGIC = b"AYU-PACKIT-EXPORT\x01"

	def __init__(self):
		self._buffers = {}
		self._last_error = b""
		for name, function in {
			"packit_write_file": self._write_file,
			"packit_read_file": self._read_file,
			"packit_free_buf": self._free_buf,
			"packit_last_error": lambda: self._last_error,
		}.items():
			setattr(self, name, _DesktopNativeFunction(function))

	@staticmethod
	def _text(value):
		if isinstance(value, bytes):
			return value.decode("utf-8", "replace")
		return str(value or "")

	@staticmethod
	def _number(value):
		return int(getattr(value, "value", value))

	def _fail(self, message):
		self._last_error = str(message).encode("utf-8", "replace")
		return -1

	def _write_file(self, user_id, install_ts, timestamp, keys, payloads, path):
		try:
			import json
			data = {
				"user_id": self._number(user_id),
				"install_ts": self._number(install_ts),
				"timestamp": self._number(timestamp),
				"keys": json.loads(self._text(keys)),
				"payloads": json.loads(self._text(payloads)),
			}
			if not isinstance(data["keys"], list) or not isinstance(data["payloads"], list):
				return self._fail("PackIt export blocks must be arrays")
			path = Path(self._text(path))
			path.parent.mkdir(parents=True, exist_ok=True)
			path.write_bytes(self._MAGIC + json.dumps(
				data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
			return 0
		except (OSError, TypeError, ValueError) as error:
			return self._fail(error)

	def _read_file(self, path, user_id, install_ts, keys_out, keys_len,
			payloads_out, payloads_len, user_out, timestamp_out):
		try:
			import json
			raw = Path(self._text(path)).read_bytes()
			if not raw.startswith(self._MAGIC):
				return self._fail("Unsupported PackIt export container")
			data = json.loads(raw[len(self._MAGIC):].decode("utf-8"))
			keys = data.get("keys", [])
			payloads = data.get("payloads", [])
			if len(keys) != len(payloads):
				return self._fail("PackIt export keys and payloads differ in length")
			key_bytes = b"\0".join(str(item).encode("utf-8") for item in keys) + b"\0"
			payload_bytes = b"\0".join(str(item).encode("utf-8") for item in payloads) + b"\0"
			key_buffer = ctypes.create_string_buffer(key_bytes)
			payload_buffer = ctypes.create_string_buffer(payload_bytes)
			self._buffers[ctypes.addressof(key_buffer)] = key_buffer
			self._buffers[ctypes.addressof(payload_buffer)] = payload_buffer
			ctypes.cast(keys_out, ctypes.POINTER(ctypes.c_char_p))[0] = ctypes.cast(
				key_buffer, ctypes.c_char_p)
			ctypes.cast(payloads_out, ctypes.POINTER(ctypes.c_char_p))[0] = ctypes.cast(
				payload_buffer, ctypes.c_char_p)
			ctypes.cast(keys_len, ctypes.POINTER(ctypes.c_size_t))[0] = len(key_bytes)
			ctypes.cast(payloads_len, ctypes.POINTER(ctypes.c_size_t))[0] = len(payload_bytes)
			ctypes.cast(user_out, ctypes.POINTER(ctypes.c_int64))[0] = int(data.get("user_id", 0))
			ctypes.cast(timestamp_out, ctypes.POINTER(ctypes.c_uint32))[0] = int(data.get("timestamp", 0))
			return len(keys)
		except (OSError, TypeError, ValueError, UnicodeError) as error:
			return self._fail(error)

	def _free_buf(self, pointer):
		address = ctypes.cast(pointer, ctypes.c_void_p).value
		self._buffers.pop(address, None)


class _DesktopPackitLight:
	"""Python tokenizer implementing PackLight's token/range ABI."""

	def __init__(self):
		self._tokenizers = {
			"packlight_json": lambda text: self._regex_tokens(text, "json"),
			"packlight_python": lambda text: self._python_tokens(text),
			"packlight_java": lambda text: self._regex_tokens(text, "java"),
			"packlight_kotlin": lambda text: self._regex_tokens(text, "kotlin"),
		}
		for name, function in self._tokenizers.items():
			setattr(self, name, _DesktopNativeFunction(
				lambda data, length, output, limit, fn=function:
				self._write_tokens(data, length, output, limit, fn)))
		self.packlight_tokens_to_chars = _DesktopNativeFunction(
			self._tokens_to_chars)

	@staticmethod
	def _decode(data, length):
		return bytes(data[:int(length)]).decode("utf-8", "replace")

	@staticmethod
	def _byte_offset(text, line, column):
		lines = text.splitlines(keepends=True)
		return len("".join(lines[:line - 1]).encode("utf-8")) + len(
			lines[line - 1][:column].encode("utf-8")) if line > 0 else 0

	@classmethod
	def _python_tokens(cls, text):
		import io
		import tokenize as py_tokenize
		kinds = {
			py_tokenize.NAME: 5, py_tokenize.STRING: 2,
			py_tokenize.NUMBER: 3, py_tokenize.COMMENT: 4,
			py_tokenize.OP: 10,
		}
		result = []
		try:
			for token in py_tokenize.generate_tokens(io.StringIO(text).readline):
				token_type = kinds.get(token.type)
				if token_type is None or not token.string:
					continue
				start = cls._byte_offset(text, *token.start)
				end = cls._byte_offset(text, *token.end)
				result.append((start, end - start, token_type))
		except (IndentationError, SyntaxError, py_tokenize.TokenError):
			return cls._regex_tokens(text, "python")
		return result

	@staticmethod
	def _regex_tokens(text, language):
		import re
		keywords = {
			"python": {"def", "class", "return", "if", "else", "for", "while", "import", "from", "as", "True", "False", "None"},
			"json": set(),
			"java": {"class", "public", "private", "protected", "static", "void", "new", "return", "if", "else", "for", "while", "null", "true", "false"},
			"kotlin": {"class", "object", "fun", "val", "var", "return", "if", "else", "when", "for", "while", "null", "true", "false"},
		}.get(language, set())
		pattern = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|#[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b')
		result = []
		for match in pattern.finditer(text):
			value = match.group(0)
			if value.startswith(("//", "/*", "#")):
				kind = 4
			elif value[:1] in {"\"", "'"}:
				kind = 2
			elif value[0].isdigit():
				kind = 3
			elif value in keywords:
				kind = 1
			else:
				kind = 5 if match.end() < len(text) and text[match.end():].lstrip().startswith("(") else 7
			start = len(text[:match.start()].encode("utf-8"))
			result.append((start, len(value.encode("utf-8")), kind))
		return result

	@classmethod
	def _write_tokens(cls, data, length, output, limit, tokenizer):
		text = cls._decode(data, length)
		items = tokenizer(text)[:int(limit)]
		for index, (start, size, kind) in enumerate(items):
			output[index].start = start
			output[index].length = size
			output[index].type = kind
		return len(items)

	@staticmethod
	def _tokens_to_chars(data, length, tokens, count, ranges, limit):
		text = bytes(data[:int(length)]).decode("utf-8", "replace")
		for index in range(min(int(count), int(limit))):
			start = int(tokens[index].start)
			end = start + int(tokens[index].length)
			ranges[index].byte_start = start
			ranges[index].byte_end = end
			ranges[index].char_start = len(bytes(data[:start]).decode("utf-8", "replace"))
			ranges[index].char_end = len(bytes(data[:end]).decode("utf-8", "replace"))
		return min(int(count), int(limit))


class _DesktopBitHash:
	"""Streaming 64-bit hash ABI used by PackIt's optional hash mode."""

	def __init__(self):
		self._states = {}
		for name, function in {
			"bitHash_init": self._init,
			"bitHash_update": self._update,
			"bitHash_finish": self._finish,
		}.items():
			setattr(self, name, _DesktopNativeFunction(function))

	@staticmethod
	def _address(pointer):
		return ctypes.cast(pointer, ctypes.c_void_p).value

	def _init(self, state, seed):
		self._states[self._address(state)] = bytearray(
			int(getattr(seed, "value", seed)).to_bytes(8, "little", signed=False))

	def _update(self, state, data, length):
		key = self._address(state)
		self._states.setdefault(key, bytearray()).extend(
			ctypes.string_at(data, int(getattr(length, "value", length))))

	def _finish(self, state):
		import hashlib
		data = bytes(self._states.pop(self._address(state), b""))
		return int.from_bytes(hashlib.blake2b(data, digest_size=8).digest(), "little")


class _DesktopPackitSearch:
	"""Small JSON-backed implementation of PackIt's search C ABI."""

	def __init__(self):
		self._indexes = {}
		self._strings = {}
		self._next = 1
		for name, function in {
			"search_build_index": self._build,
			"search_score": self._score,
			"search_free_index": self._free_index,
			"search_free_str": self._free_string,
		}.items():
			setattr(self, name, _DesktopNativeFunction(function))

	@staticmethod
	def _text(value):
		if isinstance(value, bytes):
			return value.decode("utf-8", "replace")
		return str(value or "")

	def _build(self, raw):
		import json
		try:
			items = json.loads(self._text(raw))
			if not isinstance(items, list):
				return -1
		except (TypeError, ValueError):
			return -1
		handle = self._next
		self._next += 1
		self._indexes[handle] = items
		return handle

	def _score(self, handle, plugin_id, query, _is_russian, fuzzy):
		import json
		items = self._indexes.get(int(handle), ())
		pid = self._text(plugin_id).casefold()
		needle = self._text(query).casefold().strip()
		plugin = next((item for item in items
			if str(item.get("id", "")).casefold() == pid and isinstance(item, dict)), {})
		fields = [(1, str(plugin.get("name", ""))), (2, str(plugin.get("description", ""))),
			(3, str(plugin.get("id", ""))), (5, str(plugin.get("author", "")))]
		for rank, value in fields:
			value = value.casefold()
			if needle and value == needle:
				result = (rank, 0, 0.0)
				break
			if needle and value.startswith(needle):
				result = (rank, 1, 0.0)
				break
			if needle and needle in value:
				result = (rank, 2, 0.0)
				break
		else:
			result = (6, 0, 0.0)
		if bool(fuzzy) and result[0] == 6 and needle:
			for rank, value in fields:
				if any(abs(len(word) - len(needle)) <= 1 and word[:1] == needle[:1]
					for word in value.casefold().split()):
					result = (rank, 5, 0.0)
					break
				if result[0] != 6:
					break
		text = json.dumps(result, separators=(",", ":")).encode()
		buffer = ctypes.create_string_buffer(text)
		address = ctypes.addressof(buffer)
		self._strings[address] = buffer
		return ctypes.c_void_p(address)

	def _free_index(self, handle):
		self._indexes.pop(int(handle), None)

	def _free_string(self, pointer):
		address = ctypes.cast(pointer, ctypes.c_void_p).value
		self._strings.pop(address, None)


def _install_native_fallbacks():
	"""Temporarily route PackIt's ARM packdb loader to the Desktop ABI."""
	if os.name != "nt":
		return lambda: None
	original = ctypes.CDLL
	def load(name, *args, **kwargs):
		if str(name).casefold().endswith("libpackitdb.so"):
			return _DesktopPackitDb()
		if str(name).casefold().endswith("libpackitkey.so"):
			return _DesktopPackitKey()
		if str(name).casefold().endswith("libexport.so"):
			return _DesktopPackitExport()
		if str(name).casefold().endswith("libpacklight.so"):
			return _DesktopPackitLight()
		if str(name).casefold().endswith("libbithash.so"):
			return _DesktopBitHash()
		if str(name).casefold().endswith("libsearch.so"):
			return _DesktopPackitSearch()
		if str(name).casefold().endswith("libscl.so"):
			return _DesktopScl()
		return original(name, *args, **kwargs)
	ctypes.CDLL = load
	return lambda: setattr(ctypes, "CDLL", original)


def _install_persistent_native_fallbacks():
	"""Guard lazy Android ``.so`` imports made after plugin startup."""
	global _PERSISTENT_NATIVE_FALLBACK_ORIGINAL
	if os.name != "nt" or getattr(ctypes.CDLL, "_ayu_persistent_fallback", False):
		return lambda: None
	original = ctypes.CDLL
	def load(name, *args, **kwargs):
		lower = str(name).casefold()
		if lower.endswith("libscl.so"):
			return _DesktopScl()
		if lower.endswith(".so"):
			return _DesktopUnavailableNative()
		return original(name, *args, **kwargs)
	load._ayu_persistent_fallback = True
	_PERSISTENT_NATIVE_FALLBACK_ORIGINAL = original
	ctypes.CDLL = load
	def restore():
		global _PERSISTENT_NATIVE_FALLBACK_ORIGINAL
		if ctypes.CDLL is load:
			ctypes.CDLL = original
		_PERSISTENT_NATIVE_FALLBACK_ORIGINAL = None
	return restore


def _retain_packit_db_fallback(module_names):
	"""Keep PackIt's Desktop native fallbacks after initialization."""
	for name in module_names:
		module = sys.modules.get(name)
		if module is None:
			continue
		if name.endswith(".scl.Native"):
			# Lazy imports happen after the temporary CDLL hook is restored.
			# Replace the already-imported native handle so those calls remain safe.
			module._lib = _DesktopScl()
			continue
		if not name.endswith(".core.NativeLoader"):
			continue
		module.loadPackitDb = lambda: _DesktopPackitDb()
		module.loadPackitKey = lambda: _DesktopPackitKey()
		module.loadExport = lambda: _DesktopPackitExport()
		module.loadPackLight = lambda: _DesktopPackitLight()
		module.loadBitHash = lambda: _DesktopBitHash()
		module.loadSearch = lambda: _DesktopPackitSearch()


class _PillViewObserver:
    """Request a native pill refresh when its Android view tree changes."""

    def _view_changed(self, _view, _values):
        try:
            from desktop_effects import emit_effect
            emit_effect({"type": "pill_stack_changed"})
        except RuntimeError:
            # Views may be updated outside a host callback during initialization.
            pass


class _HookTlrpcObject(types.SimpleNamespace):
    """TL hook value with the Java class identity ExteraGram plugins inspect."""

    def getClass(self):
        from android_telegram import _JavaClassReflection
        tl_type = getattr(self, "__tl_type__", type(self).__name__)
        name = "org.telegram.tgnet.TLRPC$TL_" + str(tl_type)
        return _JavaClassReflection(type(self), name)


def _hook_object(value):
    if isinstance(value, dict):
        fields = {}
        for key, item in value.items():
            if key == "access_hash" and isinstance(item, str):
                try:
                    item = int(item)
                except ValueError:
                    pass
            fields[key] = _hook_object(item)
        if isinstance(fields.get("__tl_type__"), str):
            return _HookTlrpcObject(**fields)
        return types.SimpleNamespace(**fields)
    if isinstance(value, list):
        return [_hook_object(item) for item in value]
    return value


def _hook_json(value):
    if isinstance(value, types.SimpleNamespace):
        return _hook_json(vars(value))
    if isinstance(value, dict):
        return {
            key: (str(item) if key == "access_hash" and isinstance(item, int)
                and not isinstance(item, bool) else _hook_json(item))
            for key, item in value.items()
        }
    if isinstance(value, (tuple, list)):
        return [_hook_json(item) for item in value]
    return value


class _TlDumpParser:
    """Decode the named, human-readable TL dump emitted by Desktop's schema writer."""

    def __init__(self, source):
        self.source = source
        self.position = 0

    def _skip(self):
        while self.position < len(self.source) and (
            self.source[self.position].isspace()
            or self.source[self.position] == ","
        ):
            self.position += 1

    def _until(self, chars):
        start = self.position
        while self.position < len(self.source) and self.source[self.position] not in chars:
            self.position += 1
        return self.source[start:self.position]

    def _object(self):
        if self.source[self.position] != "{":
            raise ValueError("Expected a TL object")
        self.position += 1
        self._skip()
        name = self._until(" \t\r\n}").strip()
        if not name:
            raise ValueError("Missing TL constructor name")
        result = {"__tl_type__": name}
        while True:
            self._skip()
            if self.position >= len(self.source):
                raise ValueError("Unclosed TL object")
            if self.source[self.position] == "}":
                self.position += 1
                return result
            key = self._until(":\r\n}").strip()
            if not key or self.position >= len(self.source) or self.source[self.position] != ":":
                raise ValueError("Malformed TL field")
            self.position += 1
            self._skip()
            result[key] = self._value()

    def _vector(self):
        self.position += 1
        header = self._until("\r\n]").strip()
        if not header.lower().startswith("vector<"):
            raise ValueError("Unsupported TL bracket value")
        if self.position < len(self.source) and self.source[self.position] in "\r\n":
            while self.position < len(self.source) and self.source[self.position].isspace():
                self.position += 1
        values = []
        while True:
            self._skip()
            if self.position >= len(self.source):
                raise ValueError("Unclosed TL vector")
            if self.source[self.position] == "]":
                self.position += 1
                return values
            values.append(self._value())

    def _atom(self):
        start = self.position
        quoted = False
        escaped = False
        while self.position < len(self.source):
            char = self.source[self.position]
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char in ",\r\n}":
                break
            self.position += 1
        raw = self.source[start:self.position].strip()
        if not raw:
            raise ValueError("Empty TL value")
        match = re.fullmatch(r'(.*) \[([A-Z0-9 ]+)\]', raw, re.DOTALL)
        value = match.group(1).strip() if match else raw
        kind = match.group(2) if match else ""
        if value.startswith('"'):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value[1:-1]
        if kind in ("INT", "LONG", "FLAGS", "FLAGS64"):
            try:
                return int(value)
            except ValueError:
                return value
        if kind == "DOUBLE":
            try:
                return float(value)
            except ValueError:
                return value
        if value in ("true", "false"):
            return value == "true"
        return value

    def _value(self):
        if self.position >= len(self.source):
            raise ValueError("Missing TL value")
        char = self.source[self.position]
        if char == "{":
            value = self._object()
            if value.get("__tl_type__") == "boolTrue":
                return True
            if value.get("__tl_type__") == "boolFalse":
                return False
            return value
        if char == "[":
            return self._vector()
        return self._atom()

    def parse(self):
        self._skip()
        value = self._vector() if self.position < len(self.source) \
            and self.source[self.position] == "[" else self._object()
        self._skip()
        if self.position != len(self.source):
            raise ValueError("Trailing data after TL object")
        return value


def _decode_tl_dump(payload):
    dump = payload.get("__tl_dump__")
    if not isinstance(dump, str):
        return payload
    try:
        result = _TlDumpParser(dump).parse()
    except (ValueError, RecursionError):
        return payload
    if isinstance(result, list):
        return result
    result.update((key, value) for key, value in payload.items()
        if key != "__tl_dump__")
    result["__tl_dump__"] = dump
    return result


@dataclass
class MessageParams:
    message: str
    peer: int = 0


class _DesktopPeer:
    def __init__(self, value=0):
        self.user_id = self.chat_id = self.channel_id = 0
        field = getattr(type(self), "_field", "user_id")
        setattr(self, field, int(value))


TL_peerUser = type("TL_peerUser", (_DesktopPeer,), {"_field": "user_id"})
TL_peerChat = type("TL_peerChat", (_DesktopPeer,), {"_field": "chat_id"})
TL_peerChannel = type("TL_peerChannel", (_DesktopPeer,), {"_field": "channel_id"})


class _CallableInt(int):
    def __call__(self):
        return int(self)


class _JavaVector(list):
    @property
    def size(self):
        return _CallableInt(len(self))

    def get(self, index):
        return self[index]


class _TlrpcObject:
    def getClass(self):
        from android_telegram import _JavaClassReflection
        name = "org.telegram.tgnet.TLRPC$" + type(self).__name__
        return _JavaClassReflection(type(self), name)


def _media_file(data):
    result = types.SimpleNamespace(
        id=int(data.get("id", 0)),
        access_hash=int(data.get("access_hash", 0)),
        size=int(data.get("size", 0) or 0),
        file_reference=b"",
        file_name=data.get("file_name", ""),
        mime_type=data.get("mime_type", ""),
        is_sticker=bool(data.get("is_sticker", False)),
        is_animation=bool(data.get("is_animation", False)),
        is_voice=bool(data.get("is_voice", False)),
        is_round_video=bool(data.get("is_round_video", False)),
        is_music=bool(data.get("is_music", False)),
    )
    result.attributes = _JavaVector()
    try:
        from org.telegram.tgnet import TLRPC
        if result.is_sticker:
            result.attributes.append(TLRPC.TL_documentAttributeSticker())
        if result.is_round_video or data.get("is_video") or result.mime_type.startswith("video/"):
            attribute = TLRPC.TL_documentAttributeVideo()
            attribute.round_message = result.is_round_video
            result.attributes.append(attribute)
        elif result.is_animation:
            result.attributes.append(TLRPC.TL_documentAttributeAnimated())
        elif result.is_voice or result.is_music or result.mime_type.startswith("audio/"):
            attribute = TLRPC.TL_documentAttributeAudio()
            attribute.voice = result.is_voice
            attribute.title = str(data.get("title", "") or "")
            attribute.performer = str(data.get("performer", "") or "")
            result.attributes.append(attribute)
        if data.get("is_image"):
            result.attributes.append(TLRPC.TL_documentAttributeImageSize())
        if result.file_name:
            attribute = TLRPC.TL_documentAttributeFilename()
            attribute.file_name = result.file_name
            result.attributes.append(attribute)
    except (ImportError, AttributeError, TypeError):
        pass
    reference = data.get("file_reference", "")
    if isinstance(reference, str):
        try:
            result.file_reference = base64.b64decode(reference, validate=True)
        except (ValueError, base64.binascii.Error):
            pass
    return result


class TL_messageMediaPhoto(_TlrpcObject):
    def __init__(self, data=None):
        self.photo = _media_file((data or {}).get("photo", {}))
        self.ttl_seconds = 0
        self.spoiler = False


class TL_messageMediaDocument(_TlrpcObject):
    def __init__(self, data=None):
        self.document = _media_file((data or {}).get("document", {}))
        self.ttl_seconds = 0
        self.spoiler = False


class TL_messageMediaEmpty(_TlrpcObject):
    pass


class TL_messageMediaWebPage(_TlrpcObject):
    def __init__(self, data=None):
        self.webpage = types.SimpleNamespace(**(data or {}))


class TL_geoPoint(_TlrpcObject):
    def __init__(self, lat=0.0, longitude=0.0):
        self.lat = float(lat)
        self._long = float(longitude)
        self.access_hash = 0
        self.accuracy_radius = 0

    @property
    def longitude(self):
        return self._long

    @longitude.setter
    def longitude(self, value):
        self._long = float(value)


class TL_messageMediaGeo(_TlrpcObject):
    def __init__(self, geo=None):
        self.geo = geo if geo is not None else TL_geoPoint()


class TL_documentAttributeFilename(_TlrpcObject):
    def __init__(self):
        self.file_name = ""


class TL_documentAttributeVideo(_TlrpcObject):
    def __init__(self):
        self.round_message = False
        self.supports_streaming = False
        self.duration = 0
        self.w = 0
        self.h = 0


class TL_documentAttributeAnimated(_TlrpcObject):
	pass


class TL_documentAttributeAudio(_TlrpcObject):
    def __init__(self):
        self.voice = False
        self.duration = 0
        self.title = ""
        self.performer = ""


class TL_documentAttributeSticker(_TlrpcObject):
    def __init__(self):
        self.alt = ""
        self.stickerset = None


class TL_documentAttributeImageSize(_TlrpcObject):
    def __init__(self):
        self.w = 0
        self.h = 0


def _desktop_peer(data, field, legacy_field):
    kind = data.get(field)
    value = data.get(legacy_field, 0)
    try:
        from org.telegram.tgnet import TLRPC
        peer_type = {
            "user": TLRPC.TL_peerUser,
            "chat": TLRPC.TL_peerChat,
            "channel": TLRPC.TL_peerChannel,
        }.get(kind)
        if peer_type:
            return peer_type(abs(int(value)))
    except (ImportError, AttributeError, TypeError, ValueError):
        pass
    return value


def _desktop_entities(values):
    if not isinstance(values, (list, tuple)):
        values = []
    try:
        from org.telegram.tgnet import TLRPC
        from android_telegram import _MutableVector
        result = _MutableVector()
        constructors = {
            "bold": TLRPC.TL_messageEntityBold,
            "italic": TLRPC.TL_messageEntityItalic,
            "underline": TLRPC.TL_messageEntityUnderline,
            "strike": TLRPC.TL_messageEntityStrike,
            "code": TLRPC.TL_messageEntityCode,
            "pre": TLRPC.TL_messageEntityPre,
            "spoiler": TLRPC.TL_messageEntitySpoiler,
            "blockquote": TLRPC.TL_messageEntityBlockquote,
            "text_link": TLRPC.TL_messageEntityTextUrl,
            "custom_emoji": TLRPC.TL_messageEntityCustomEmoji,
        }
        for value in values:
            if not isinstance(value, dict):
                continue
            constructor = constructors.get(value.get("type"))
            if constructor is None:
                continue
            entity = constructor(
                int(value.get("offset", 0)), int(value.get("length", 0)))
            for name in ("language", "collapsed", "url", "document_id"):
                if name in value:
                    setattr(entity, name, value[name])
            result.add(entity)
    except (ImportError, AttributeError, TypeError, ValueError):
        return []
    return result


def _desktop_forward_header(data):
    if not isinstance(data, dict):
        return None
    result = dict(data)
    if "from_id" in result:
        result["from_id"] = _desktop_peer(
            data, "from_kind", "from_id")
    if "saved_from_peer" in result:
        result["saved_from_peer"] = _desktop_peer(
            data, "saved_from_kind", "saved_from_peer")
    return types.SimpleNamespace(**result)


class DesktopMessage:
    """Desktop message handle compatible with portable MessageObject helpers."""

    def __init__(self, data):
        if not isinstance(data, dict):
            raise TypeError("Menu message context must be an object")
        self._data = dict(data)
        self.messageText = self._data.get("text", "")
        media_data = self._data.get("media")
        self._media = None
        if isinstance(media_data, dict):
            kind = media_data.get("kind")
            if kind == "photo":
                self._media = TL_messageMediaPhoto(media_data)
            elif kind == "document":
                self._media = TL_messageMediaDocument(media_data)
            elif kind == "web_page":
                self._media = TL_messageMediaWebPage(media_data.get("webpage"))
            elif kind and kind != "empty":
                self._media = types.SimpleNamespace(**media_data)
        reply_data = self._data.get("reply_message")
        self.replyMessageObject = DesktopMessage(reply_data) if isinstance(
            reply_data, dict) else None
        self.entities = _desktop_entities(self._data.get("entities", []))
        self.messageOwner = types.SimpleNamespace(
            id=self.getId(),
            message=self.messageText,
            date=self._data.get("date", 0),
            out=self._data.get("out", False),
            from_id=_desktop_peer(self._data, "from_kind", "from_id"),
            dialog_id=self._data.get("dialog_id", 0),
            peer_id=_desktop_peer(self._data, "peer_kind", "peer_id"),
            grouped_id=self._data.get("grouped_id", 0),
            random_id=self._data.get("random_id", self.getId()),
            reply_to_msg_id=self._data.get("reply_to_msg_id", 0),
            reply_to_top_id=self._data.get("reply_to_top_id", 0),
            reply_to=(types.SimpleNamespace(
                reply_to_msg_id=self._data.get("reply_to_msg_id", 0),
                reply_to_top_id=self._data.get("reply_to_top_id", 0),
            ) if self._data.get("reply_to_msg_id", 0) else None),
            fwd_from=_desktop_forward_header(self._data.get("fwd_from")),
            entities=self.entities,
            media=self._media,
        )

    def getId(self):
        return self._data["id"]

    def getDialogId(self):
        return self._data.get("dialog_id", 0)

    def getFromId(self):
        return self._data.get("from_id", 0)

    def isOutOwner(self):
        return bool(self._data.get("out", False))

    def isOut(self):
        return self.isOutOwner()

    def getDate(self):
        return self._data.get("date", 0)

    def getMedia(self):
        return self._media

    def getGroupId(self):
        return self._data.get("grouped_id", 0)

    def getReplyToMsgId(self):
        return self._data.get("reply_to_msg_id", 0)

    def getReplyTopMsgId(self):
        return self._data.get("reply_to_top_id", 0)

    def isService(self):
        return bool(self._data.get("service", False))

    def isMediaEmpty(self):
        return not bool(self._data.get("has_media", False))

    def isPhoto(self):
        return isinstance(self._media, TL_messageMediaPhoto)

    def isDocument(self):
        return isinstance(self._media, TL_messageMediaDocument)

    def isVideo(self):
        return self.isDocument() and str(
            self._media.document.mime_type).startswith("video/")

    def isVoice(self):
        return self.isDocument() and self._media.document.is_voice

    def isSticker(self):
        return self.isDocument() and bool(
            getattr(self._media.document, "is_sticker", False))

    def isRoundVideo(self):
        return self.isDocument() and self._media.document.is_round_video

    def isGif(self):
        return self.isDocument() and self._media.document.is_animation

    def isMusic(self):
        return self.isDocument() and self._media.document.is_music


def _menu_condition_matches(expression, context):
    """Evaluate a deliberately small, non-executable MVEL boolean subset."""
    if expression is None or expression == "":
        return True
    if not isinstance(expression, str):
        return False
    tokens = re.findall(
        r"\s*(\&\&|\|\||==|!=|>=|<=|>|<|\(|\)|!|"
        r"(?:true|false)\b|-?\d+(?:\.\d+)?|"
        r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|"
        r"[A-Za-z_][A-Za-z0-9_.]*)",
        expression,
    )
    if not tokens or "".join(tokens).replace(" ", "") != re.sub(r"\s+", "", expression):
        return False
    position = 0

    def value(token):
        lowered = token.lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
        if token.startswith(("'", '"')):
            return token[1:-1]
        try:
            return float(token) if "." in token else int(token)
        except ValueError:
            pass
        current = context
        for part in token.split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current

    def parse_atom():
        nonlocal position
        if position >= len(tokens):
            raise ValueError("Missing condition operand")
        token = tokens[position]
        if token == "!":
            position += 1
            return not bool(parse_atom())
        if token == "(":
            position += 1
            result = parse_or()
            if position >= len(tokens) or tokens[position] != ")":
                raise ValueError("Unclosed condition group")
            position += 1
            return result
        if token in {"&&", "||", ")", "==", "!=", ">", "<", ">=", "<="}:
            raise ValueError("Expected condition value")
        left = value(token)
        position += 1
        if position < len(tokens) and tokens[position] in {"==", "!=", ">", "<", ">=", "<="}:
            operator = tokens[position]
            position += 1
            if position >= len(tokens):
                raise ValueError("Missing comparison value")
            right = value(tokens[position])
            position += 1
            if operator == "==":
                return type(left) is type(right) and left == right
            if operator == "!=":
                return type(left) is not type(right) or left != right
            if type(left) not in (int, float) or type(right) not in (int, float):
                raise ValueError("Ordered comparisons require numeric values")
            return {">": left > right, "<": left < right,
                    ">=": left >= right, "<=": left <= right}[operator]
        return bool(left)

    def parse_and():
        nonlocal position
        result = parse_atom()
        while position < len(tokens) and tokens[position] == "&&":
            position += 1
            right = parse_atom()
            result = bool(result) and bool(right)
        return bool(result)

    def parse_or():
        nonlocal position
        result = parse_and()
        while position < len(tokens) and tokens[position] == "||":
            position += 1
            right = parse_and()
            result = bool(result) or bool(right)
        return bool(result)

    try:
        matched = parse_or()
        return matched and position == len(tokens)
    except (TypeError, ValueError):
        return False


class PluginRuntime:
    def __init__(self, dependency_dir=None):
        self._operation_lock = threading.RLock()
        self._plugins = {}
        self._selected_account = None
        self._managed_import_paths = set()
        self._app_started = False
        self._extracts = {}
        self._plugin_packages = {}
        self._plugin_local_modules = {}
        self._plugin_wheel_dirs = {}
        self._plugin_aliases = {}
        self._plugin_string_arrays = {}
        self._plugin_int_arrays = {}
        self._pill_instances = {}
        # Install the lazy native guard as soon as the runtime exists. Elyx
        # modules can be imported by settings discovery before the first
        # plugin reaches ``load`` and must receive the same SCL/Desktop ABI.
        self._native_fallback_restore = _install_persistent_native_fallbacks()
        self._dependency_dir = Path(dependency_dir) if dependency_dir is not None else None
        from android_telegram import install_modules
        self._android_telegram_modules = install_modules()
        from android_telegram import _DesktopPluginsController
        _DesktopPluginsController.getInstance()._runtime = self

    def set_selected_account(self, account):
        from client_utils import set_default_account
        self._selected_account = set_default_account(account)
        return self._selected_account

    def get_plugin_string_array(self, plugin_id, resource_name):
        arrays = self._plugin_string_arrays.get(str(plugin_id), {})
        values = arrays.get(str(resource_name))
        if values is None:
            raise ValueError(
                f"No desktop string-array mapping for {plugin_id!r}.R.array.{resource_name}")
        return list(values)

    def get_plugin_int_array(self, plugin_id, resource_name):
        arrays = self._plugin_int_arrays.get(str(plugin_id), {})
        values = arrays.get(str(resource_name))
        if values is None:
            raise ValueError(
                f"No desktop integer-array mapping for {plugin_id!r}.R.array.{resource_name}")
        return list(values)

    def set_account_context(self, account, context):
        from client_utils import set_account_context
        result = set_account_context(account, context)
        from android_telegram import SharedConfig
        SharedConfig._load_context(context)
        return result

    def set_media_playback_context(self, account, context):
        from client_utils import set_media_playback_context
        return set_media_playback_context(account, context)

    def dispatch_notification(self, name, account=None, args=(), global_center=False):
        from android_telegram import NotificationCenter
        if name == "didReceiveNewMessages" and len(args) >= 2:
            args = list(args)
            messages = args[1]
            if isinstance(messages, (tuple, list)):
                from android_telegram import _MutableVector
                args[1] = _MutableVector(
                    DesktopMessage(item) if isinstance(item, dict) else item
                    for item in messages)
        elif name == "replaceMessagesObjects" and len(args) >= 2:
            args = list(args)
            messages = args[1]
            if isinstance(messages, (tuple, list)):
                from android_telegram import _MutableVector
                args[1] = _MutableVector(
                    DesktopMessage(item) if isinstance(item, dict) else item
                    for item in messages)
        elif name == "messagesRead" and len(args) >= 2:
            args = list(args)
            from android_telegram import _JavaMap
            for index in range(2):
                if isinstance(args[index], dict):
                    args[index] = _JavaMap({
                        int(key): value
                        for key, value in args[index].items()
                    })
        elif name in {"messageReceivedByServer", "messageReceivedByServer2"} \
                and len(args) >= 3:
            args = list(args)
            if isinstance(args[2], dict):
                args[2] = DesktopMessage(args[2])
        return NotificationCenter.dispatch(name, account, args, global_center)

    def dispatch_connection_state(self, account, state):
        from android_telegram import ConnectionsManager
        ConnectionsManager.updateConnectionState(account, state)
        return self.dispatch_notification(
            "didUpdateConnectionState", account, ())

    def ensure_dependencies(self, requirements):
        requirements = requirements or []
        if not requirements:
            return
        if self._dependency_dir is None:
            raise RuntimeError("Plugin dependencies need the managed plugin library directory")
        from dependencies import install_requirements
        install_requirements(requirements, self._dependency_dir)

    def load(self, path: Path, settings=None, expected_sha256=None, notify_start=True,
             dependency_requirements=None):
        with self._operation_lock:
            return self._load(path, settings, expected_sha256, notify_start,
                dependency_requirements)

    def _load(self, path: Path, settings=None, expected_sha256=None, notify_start=True,
             dependency_requirements=None):
        inspection = inspect_source(path)
        if expected_sha256 is not None and inspection.sha256 != expected_sha256:
            raise ValueError("Plugin file changed; review and register it again")
        validate_sdk_version(inspection.metadata)
        plugin_id = inspection.metadata.get("id")
        name = inspection.metadata.get("name")
        if not isinstance(plugin_id, str) or not plugin_id or not isinstance(name, str) or not name:
            raise ValueError("Plugin needs literal __id__ and __name__")
        if plugin_id in self._plugins:
            raise ValueError(f"Plugin {plugin_id!r} is already loaded")
        self.ensure_dependencies(
            inspection.metadata.get("requirements", [])
            if dependency_requirements is None else dependency_requirements)
        extraction = None
        project_root = None
        plugin_source = path
        wheel_dir = None
        if is_elyx_archive(path):
            extraction = self._extract_elyx(Path(path), inspection.sha256)
            project_root = extraction
        elif Path(path).is_dir():
            project_root = Path(path).resolve()
        if project_root is not None:
            project_root = project_root.resolve()
            plugin_source = project_root / (inspection.main_file or "main.py")
            refmap_file = next((project_root / name for name in
                ("refmap.yml", "refmap.yaml", "refmap.json")
                if (project_root / name).is_file()), None)
            if refmap_file is not None:
                from metadata import _parse_elyx_data, _safe_member
                refmap = _parse_elyx_data(refmap_file.read_bytes(), refmap_file.name)
                wheels = refmap.get("wheels") if isinstance(refmap, dict) else None
                if wheels is not None:
                    if not isinstance(wheels, str):
                        raise ValueError("Elyx wheels path must be a string")
                    relative = _safe_member(wheels)
                    wheels_path = project_root.joinpath(*relative.split("/"))
                    if not wheels_path.resolve().is_relative_to(project_root):
                        raise ValueError("Elyx wheels directory escapes the project")
                    if wheels_path.exists() and not wheels_path.is_dir():
                        raise ValueError("Elyx wheels path must be a directory")
                    if wheels_path.is_dir() and any(wheels_path.glob("*.whl")):
                        if self._dependency_dir is None:
                            raise RuntimeError("Bundled Elyx wheels need managed plugin storage")
                        from dependencies import install_bundled_wheels
                        wheel_dir = install_bundled_wheels(wheels_path,
                            self._dependency_dir.parent / "elyx-wheels" / plugin_id)
        package_name = "_ayugram_plugin_" + uuid.uuid4().hex
        module_name = package_name + ".main"
        package = types.ModuleType(package_name)
        plugin_root = plugin_source.resolve().parent
        package.__path__ = [str(plugin_root)]
        package.__package__ = package_name
        sys.modules[package_name] = package
        from plugin_imports import PluginLocalImporter
        search_roots = [plugin_root]
        if project_root is not None and project_root != plugin_root:
            search_roots.append(project_root)
        if wheel_dir is not None:
            search_roots.extend(sorted((child for child in wheel_dir.iterdir()
                if child.is_dir()), key=lambda child: child.name.casefold()))
        local_importer = PluginLocalImporter(plugin_source.resolve().parent,
            package_name, search_roots=search_roots)
        module = types.ModuleType(module_name)
        module.__file__ = str(plugin_source)
        module.__package__ = package_name
        module.__builtins__ = local_importer.builtins
        sys.modules[module_name] = module
        if plugin_id.isidentifier():
            self._plugin_aliases[plugin_id] = sys.modules.get(
                plugin_id, _MISSING_MODULE)
            sys.modules[plugin_id] = module
        modules_before_load = set(sys.modules)
        plugin_directory = str(
            project_root if Path(path).is_dir() else plugin_root)
        try:
            self._plugin_string_arrays[plugin_id] = _read_plugin_string_arrays(
                project_root)
            self._plugin_int_arrays[plugin_id] = _read_plugin_int_arrays(
                project_root)
            if project_root is not None:
                _materialize_plugin_runtime_assets(project_root, plugin_id)
            native_restore = _install_native_fallbacks()
            with open(plugin_source, "rb") as source_file:
                source = source_file.read()
            # Fail if the inspected source changed before execution.
            if project_root is not None and Path(path).is_dir():
                if inspect_source(Path(path)).sha256 != inspection.sha256:
                    raise ValueError("Elyx project changed during loading")
            elif not is_elyx_archive(path) \
                    and hashlib.sha256(source).hexdigest() != inspection.sha256:
                raise ValueError("Plugin changed during loading")
            try:
                if plugin_source.suffix.lower() == ".pyc":
                    from importlib.machinery import SourcelessFileLoader
                    code = SourcelessFileLoader(
                        module_name, str(plugin_source)).get_code(module_name)
                    if code is None:
                        raise ValueError("Elyx bytecode did not produce a code object")
                    exec(code, module.__dict__)
                else:
                    exec(compile(source, str(plugin_source), "exec"), module.__dict__)
            except ModuleNotFoundError as error:
                if error.name and any(error.name == root
                        or error.name.startswith(root + ".")
                    for root in {"java", "android", "androidx", "org", "com"}):
                    raise RuntimeError(
                        f"Plugin requires Android/JVM API '{error.name}', which AyuGram Desktop does not provide"
                    ) from error
                raise
            classes = [obj for obj in module.__dict__.values()
                       if isinstance(obj, type) and obj is not BasePlugin
                       and issubclass(obj, BasePlugin) and obj.__module__ == module.__name__]
            if len(classes) != 1:
                raise ValueError("Plugin must define exactly one BasePlugin subclass")
            plugin = classes[0]()
            plugin.id = plugin_id
            plugin._asset_root = Path(plugin_directory)
            plugin.name = name
            plugin.version = str(inspection.metadata.get("version", ""))
            plugin.description = str(inspection.metadata.get("description", ""))
            plugin.author = str(inspection.metadata.get("author", ""))
            plugin.icon = inspection.metadata.get("icon")
            from log_utils import Logger
            plugin.logger = Logger("plugin." + plugin_id)
            from extera_utils.lifecycle import begin
            plugin._lifecycle = begin(plugin_id, plugin)
            module.__dict__["__extera_plugin_scope__"] = plugin._lifecycle
            if settings is not None:
                plugin.import_settings(settings)
            with _plugin_scope(plugin):
                plugin.on_plugin_load()
            _retain_packit_db_fallback(
                self._local_modules_since(modules_before_load, plugin_directory))
            native_restore()
            persistent_restore = _install_persistent_native_fallbacks()
            if self._native_fallback_restore is None:
                self._native_fallback_restore = persistent_restore
            native_restore = None
            self._plugins[plugin_id] = (plugin, module_name)
            from android_telegram import _DesktopPlugin, _DesktopPluginsController
            _DesktopPluginsController.getInstance().plugins[plugin_id] = _DesktopPlugin(plugin)
            self._plugin_packages[plugin_id] = package_name
            self._plugin_local_modules[plugin_id] = self._local_modules_since(
                modules_before_load, plugin_directory)
            try:
                from packit_badge_bridge import install as install_packit_badge_bridge
                if install_packit_badge_bridge(plugin, package_name):
                    plugin.logger.info("PackIt profile badges use the AyuGram badge API")
            except Exception:
                plugin.logger.exception("Failed to connect PackIt profile badges")
            if wheel_dir is not None:
                self._plugin_wheel_dirs[plugin_id] = wheel_dir
            if extraction is not None:
                self._extracts[plugin_id] = extraction
            if self._app_started and notify_start:
                try:
                    self._notify_plugin(plugin, AppEvent.START)
                except Exception:
                    plugin.logger.exception("Plugin failed during app START event")
            return inspection
        except BaseException:
            self._plugin_string_arrays.pop(plugin_id, None)
            self._plugin_int_arrays.pop(plugin_id, None)
            if native_restore is not None:
                native_restore()
            from extera_utils.lifecycle import stop
            stop(plugin_id)
            try:
                from extera_utils.classes import release_plugin
                release_plugin(plugin_id)
            except Exception:
                if "plugin" in locals():
                    plugin.logger.exception(
                        "Failed to release managed class proxies after load failure")
            if "plugin" in locals():
                try:
                    plugin.unhook_all()
                except Exception:
                    plugin.logger.exception("Failed to remove method hooks after plugin load failure")
                from android_telegram import NotificationCenter
                NotificationCenter.removePluginObservers(plugin)
                from file_utils import remove_plugin_file_handlers
                remove_plugin_file_handlers(plugin)
                from log_utils import reset_plugin_logger
                reset_plugin_logger(plugin)
            sys.modules.pop(module_name, None)
            sys.modules.pop(package_name, None)
            previous_alias = self._plugin_aliases.pop(plugin_id,
                _MISSING_MODULE)
            if sys.modules.get(plugin_id) is module:
                if previous_alias is _MISSING_MODULE:
                    sys.modules.pop(plugin_id, None)
                else:
                    sys.modules[plugin_id] = previous_alias
            for name in self._local_modules_since(modules_before_load, plugin_directory):
                sys.modules.pop(name, None)
            self._prune_import_path(plugin_directory)
            if extraction is not None:
                shutil.rmtree(extraction, ignore_errors=True)
            raise

    def unload(self, plugin_id):
        with self._operation_lock:
            return self._unload(plugin_id)

    def dispatch_back_pressed(self, plugin_id):
        pair = self._plugins.get(plugin_id)
        if pair is None:
            return False
        plugin = pair[0]
        from android_telegram import _DesktopActivityContext
        with _plugin_scope(plugin):
            return bool(_DesktopActivityContext.dispatchPluginBackPressed(plugin_id))

    def _unload(self, plugin_id):
        plugin, module_name = self._plugins.pop(plugin_id)
        from android_telegram import _DesktopPluginsController
        _DesktopPluginsController.getInstance().plugins.pop(plugin_id, None)
        from android_telegram import _DesktopPillRegistry
        _DesktopPillRegistry.unregisterPlugin(plugin_id)
        for pill_id, entry in tuple(self._pill_instances.items()):
            if entry[0] == plugin_id:
                peer = entry[1][1]
                release = getattr(peer, "jrelease", None)
                if callable(release):
                    release()
                self._pill_instances.pop(pill_id, None)
        from client_utils import cancel_plugin_requests
        cancel_plugin_requests(plugin)
        from ui.alert import remove_plugin_dialogs
        from desktop_effects import emit_effect
        for dialog_id in remove_plugin_dialogs(plugin):
            try:
                emit_effect({"type": "dismiss_alert_dialog", "dialog_id": dialog_id})
            except RuntimeError:
                # Direct shutdown outside a worker request has no effect collector.
                pass
        module = sys.modules.get(module_name)
        plugin_directory = (str(Path(module.__file__).resolve().parent)
                            if module and getattr(module, "__file__", None) else None)
        try:
            with _plugin_scope(plugin):
                plugin.on_plugin_unload()
        finally:
            from extera_utils.lifecycle import stop
            stop(plugin_id)
            from android_telegram import _DesktopActivityContext
            _DesktopActivityContext.clearPluginBackCallbacks(plugin_id)
            try:
                from extera_utils.classes import release_plugin
                release_plugin(plugin_id)
            except Exception:
                plugin.logger.exception("Failed to release managed class proxies")
            try:
                plugin.unhook_all()
            except Exception:
                plugin.logger.exception("Failed to remove method hooks during plugin unload")
            from android_telegram import NotificationCenter
            NotificationCenter.removePluginObservers(plugin)
            from file_utils import remove_plugin_file_handlers
            remove_plugin_file_handlers(plugin)
            from log_utils import reset_plugin_logger
            reset_plugin_logger(plugin)
            sys.modules.pop(module_name, None)
            previous_alias = self._plugin_aliases.pop(plugin_id,
                _MISSING_MODULE)
            if sys.modules.get(plugin_id) is module:
                if previous_alias is _MISSING_MODULE:
                    sys.modules.pop(plugin_id, None)
                else:
                    sys.modules[plugin_id] = previous_alias
            package_name = self._plugin_packages.pop(plugin_id, None)
            if package_name:
                for name in tuple(sys.modules):
                    if name.startswith(package_name + "."):
                        sys.modules.pop(name, None)
                sys.modules.pop(package_name, None)
            local_modules = self._plugin_local_modules.pop(plugin_id, set())
            other_roots = {
                str(Path(sys.modules[name].__file__).resolve().parent)
                for _active, name in self._plugins.values()
                if name in sys.modules and getattr(sys.modules[name], "__file__", None)
            }
            if plugin_directory not in other_roots:
                for name in local_modules:
                    sys.modules.pop(name, None)
            if plugin_directory:
                self._prune_import_path(plugin_directory)
                try:
                    from elyx import clear_environment
                    clear_environment(plugin_directory)
                except Exception:
                    plugin.logger.exception("Failed to clear Elyx environment cache")
            extraction = self._extracts.pop(plugin_id, None)
            self._plugin_string_arrays.pop(plugin_id, None)
            self._plugin_int_arrays.pop(plugin_id, None)
            if extraction is not None:
                shutil.rmtree(extraction, ignore_errors=True)
            self._plugin_wheel_dirs.pop(plugin_id, None)

    def load_plugin_from_file(self, path, registry, plugin_metadata=None):
        with self._operation_lock:
            return self._load_plugin_from_file(path, registry, plugin_metadata)

    def _load_plugin_from_file(self, path, registry, plugin_metadata=None):
        """Install or update a plugin using exteraGram's engine contract."""
        source_path = Path(path).resolve(strict=True)
        archive_source = is_elyx_archive(source_path)
        max_source_bytes = 512 * 1024 * 1024 if archive_source else 64 * 1024 * 1024
        if source_path.stat().st_size > max_source_bytes:
            raise ValueError("Plugin source exceeds its supported size limit")

        inspection_path = source_path
        temporary_inspection = None
        source_suffix = plugin_file_suffix(source_path)
        if source_suffix is None:
            descriptor, name = tempfile.mkstemp(suffix=".plugin")
            temporary_inspection = Path(name)
            try:
                with os.fdopen(descriptor, "wb") as destination, source_path.open("rb") as source:
                    shutil.copyfileobj(source, destination, length=1024 * 1024)
                inspection_path = temporary_inspection
            except BaseException:
                temporary_inspection.unlink(missing_ok=True)
                raise
        try:
            inspection = inspect_source(inspection_path)
        finally:
            if temporary_inspection is not None:
                temporary_inspection.unlink(missing_ok=True)

        metadata = inspection.metadata
        validate_sdk_version(metadata)
        plugin_id = metadata.get("id")
        if not isinstance(plugin_id, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", plugin_id):
            raise ValueError("Plugin ID is missing or cannot be used as a file name")
        if not isinstance(metadata.get("name"), str) or not metadata["name"]:
            raise ValueError("Plugin needs a literal __name__")
        if plugin_metadata is not None:
            expected_id = getattr(plugin_metadata, "getId", None)
            expected_id = expected_id() if callable(expected_id) else getattr(
                plugin_metadata, "id", None)
            if expected_id is not None and expected_id != plugin_id:
                raise ValueError("Plugin metadata ID does not match the source file")
        if registry is None:
            raise RuntimeError("Plugin installation requires the managed plugin registry")

        from android_telegram import _DesktopPluginsController
        controller = _DesktopPluginsController.getInstance()
        previous_entry = copy.deepcopy(registry.entries.get(plugin_id))
        was_loaded = self.is_loaded(plugin_id)
        loaded_pair = self._plugins.get(plugin_id)
        loaded_plugin = loaded_pair[0] if loaded_pair else None
        loaded_module = (sys.modules.get(loaded_pair[1]) if loaded_pair else None)
        loaded_path = (Path(loaded_module.__file__).resolve()
            if loaded_module and getattr(loaded_module, "__file__", None)
            else None)
        settings = (copy.deepcopy(previous_entry.get("settings", {}))
            if previous_entry is not None else
            (loaded_plugin.export_settings() if loaded_plugin else {}))
        if previous_entry is not None:
            target = Path(previous_entry["path"]).resolve()
            if plugin_file_suffix(target) is None:
                raise ValueError("Unsupported installed plugin format")
        else:
            target_dir = Path(controller.pluginsDir.getAbsolutePath())
            target = (target_dir / (plugin_id + (source_suffix or ".plugin"))).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)

        staged = None
        original_bytes = target.read_bytes() if target.exists() else None
        if previous_entry is not None and original_bytes is None:
            raise FileNotFoundError("Installed plugin file is missing")
        if previous_entry is not None and hashlib.sha256(
                original_bytes).hexdigest() != previous_entry.get("sha256"):
            raise ValueError("Installed plugin changed since it was registered")
        target_suffix = plugin_file_suffix(target) or ".plugin"
        try:
            descriptor, staged_name = tempfile.mkstemp(
                prefix=".plugin-update-", suffix=target_suffix, dir=target.parent)
            staged = Path(staged_name)
            with os.fdopen(descriptor, "wb") as destination, source_path.open("rb") as source:
                shutil.copyfileobj(source, destination, length=1024 * 1024)
            staged_inspection = inspect_source(staged)
            if staged_inspection.sha256 != inspection.sha256:
                raise ValueError("Plugin file changed while it was being installed")

            if was_loaded:
                self.unload(plugin_id)
            os.replace(staged, target)
            staged = None

            registry.register(target)
            entry = registry.entries[plugin_id]
            entry["enabled"] = True
            entry["settings"] = settings
            registry.save()
            registry.enable(plugin_id, self)
            registry.sync_runtime_settings(self)
            return staged_inspection
        except BaseException as error:
            if self.is_loaded(plugin_id):
                try:
                    self.unload(plugin_id)
                except Exception:
                    pass
            try:
                if original_bytes is None:
                    target.unlink(missing_ok=True)
                else:
                    descriptor, restore_name = tempfile.mkstemp(
                        prefix=".plugin-restore-", suffix=target_suffix,
                        dir=target.parent)
                    with os.fdopen(descriptor, "wb") as destination:
                        destination.write(original_bytes)
                        destination.flush()
                        os.fsync(destination.fileno())
                    os.replace(restore_name, target)
                if previous_entry is None:
                    registry.entries.pop(plugin_id, None)
                else:
                    registry.entries[plugin_id] = previous_entry
                registry.save()
                if was_loaded:
                    if previous_entry is not None:
                        old_sha = hashlib.sha256(original_bytes).hexdigest()
                        if old_sha != previous_entry.get("sha256"):
                            raise ValueError("Original plugin changed before rollback")
                        registry._load_entry(plugin_id, previous_entry, self)
                    elif loaded_path is not None:
                        self.load(loaded_path, settings)
            except Exception as rollback_error:
                raise RuntimeError(
                    f"Plugin update failed ({error}); rollback failed ({rollback_error})") from error
            raise
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)

    @staticmethod
    def _local_modules_since(previous, directory):
        result = set()
        for name in set(sys.modules) - previous:
            module = sys.modules.get(name)
            filename = getattr(module, "__file__", None) if module else None
            if filename:
                try:
                    if Path(filename).resolve().is_relative_to(Path(directory).resolve()):
                        result.add(name)
                except (OSError, ValueError):
                    pass
        return result

    @staticmethod
    def _extract_elyx(path, expected_sha256):
        raw_archive = path.read_bytes()
        if hashlib.sha256(raw_archive).hexdigest() != expected_sha256:
            raise ValueError("Elyx file changed during loading")
        if len(raw_archive) > MAX_ARCHIVE_BYTES:
            raise ValueError("Elyx archive exceeds 512 MiB")
        with ZipFile(io.BytesIO(raw_archive)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > MAX_ARCHIVE_ENTRIES:
                raise ValueError("Elyx archive is empty or has too many entries")
            total_size = 0
            for entry in entries:
                _safe_member(entry.filename)
                total_size += entry.file_size
                if total_size > MAX_ARCHIVE_BYTES:
                    raise ValueError("Elyx archive expands beyond 512 MiB")
                mode = entry.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ValueError(f"Elyx archive contains a symbolic link: {entry.filename}")
            root = Path(tempfile.mkdtemp(prefix="ayugram-elyx-"))
            try:
                for entry in entries:
                    member = _safe_member(entry.filename)
                    if not member:
                        continue
                    destination = root.joinpath(*member.split("/"))
                    resolved = destination.resolve()
                    if not resolved.is_relative_to(root.resolve()):
                        raise ValueError(f"Elyx archive path escapes extraction directory: {entry.filename}")
                    if entry.is_dir():
                        destination.mkdir(parents=True, exist_ok=True)
                        continue
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as source, destination.open("xb") as target:
                        shutil.copyfileobj(source, target, length=1024 * 1024)
                return root
            except BaseException:
                shutil.rmtree(root, ignore_errors=True)
                raise

    def _prune_import_path(self, path):
        if path not in self._managed_import_paths:
            return
        if any(str(Path(sys.modules[name].__file__).resolve().parent) == path
               for _plugin, name in self._plugins.values()
               if name in sys.modules and getattr(sys.modules[name], "__file__", None)):
            return
        try:
            sys.path.remove(path)
        except ValueError:
            pass
        self._managed_import_paths.discard(path)

    def is_loaded(self, plugin_id):
        return plugin_id in self._plugins

    def app_event(self, event_type):
        """Deliver exteraGram application lifecycle events to loaded plugins."""
        event = event_type if isinstance(event_type, AppEvent) else AppEvent(event_type)
        if event is AppEvent.START:
            self._app_started = True
        elif event is AppEvent.STOP:
            self._app_started = False
        errors = {}
        for plugin_id, (plugin, _module_name) in list(self._plugins.items()):
            try:
                self._notify_plugin(plugin, event)
            except Exception as error:
                errors[plugin_id] = f"{type(error).__name__}: {error}"
        try:
            from android_telegram import _DesktopPluginsController
            listener = _DesktopPluginsController.getEngines()["python"].debuggerListener
            if listener is not None:
                self._notify_plugin(listener, event)
        except Exception as error:
            errors["debugger_event_listener"] = f"{type(error).__name__}: {error}"
        return errors

    @staticmethod
    def _notify_plugin(plugin, event):
        with _plugin_scope(plugin):
            plugin.on_app_event(event)

    def settings(self, plugin_id):
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            rows = self._settings_rows_for_path(plugin, [])
            decorations = self._desktop_settings_activity_rows(plugin)
            if decorations:
                before, after = decorations
                rows = before + rows + after
            return self._describe_settings(plugin, rows)

    @staticmethod
    def _desktop_settings_activity_rows(plugin):
        """Run reflected Telegram settings hooks on the desktop settings surface."""
        from android_telegram import (_DesktopPlugin,
            _DesktopPluginSettingsActivity, _DesktopUItem, _MutableVector)

        marker = _DesktopUItem("desktop_settings_anchor")
        items = _MutableVector([marker])
        activity = _DesktopPluginSettingsActivity(_DesktopPlugin(plugin))
        activity.fillItems(items, None)

        before, after = [], []
        passed_anchor = False
        for item in items:
            if item is marker:
                passed_anchor = True
                continue
            if getattr(item, "kind", None) == "custom":
                view = getattr(item, "view", None)
                if callable(getattr(view, "serialize", None)):
                    row = Custom(view=view)
                    (after if passed_anchor else before).append(row)
            elif getattr(item, "kind", None) == "shadow":
                (after if passed_anchor else before).append(Divider())
        return before, after

    def settings_sub_fragment(self, plugin_id, path):
        path = self._validate_settings_path(path, allow_empty=False)
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            rows = self._settings_rows_for_path(plugin, path)
            return self._describe_settings(plugin, rows)

    @staticmethod
    def _validate_settings_path(path, allow_empty=True):
        if (not isinstance(path, list) or len(path) > 32
                or (not allow_empty and not path)):
            raise ValueError("Plugin settings path must contain 1–32 rows"
                if not allow_empty else "Plugin settings path must be a list of at most 32 rows")
        if any(isinstance(index, bool) or not isinstance(index, int) or index < 0
                for index in path):
            raise ValueError("Plugin settings path must contain non-negative integers")
        return path

    @staticmethod
    def _settings_rows_for_path(plugin, path):
        rows = plugin.create_settings()
        for row_index in path:
            rows = _materialize_custom_rows(plugin, rows)
            if row_index >= len(rows):
                raise IndexError("Plugin settings sub-fragment row index is out of range")
            callback = getattr(rows[row_index], "create_sub_fragment", None)
            if not callable(callback):
                raise ValueError("Plugin settings row does not create a sub-fragment")
            rows = callback()
            if not isinstance(rows, (list, tuple)):
                raise TypeError("Plugin settings sub-fragment must return a list of rows")
        return _materialize_custom_rows(plugin, rows)

    @staticmethod
    def _describe_settings(plugin, rows):
        from ui.settings import describe
        result = []
        for row in rows:
            item = describe(row)
            key = getattr(row, "key", None)
            if key is not None:
                item["value"] = plugin.get_setting(key, getattr(row, "default", None))
            result.append(item)
        return result

    def set_setting(self, plugin_id, key, value, settings_path=None):
        settings_path = self._validate_settings_path(
            [] if settings_path is None else settings_path)
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            rows = self._settings_rows_for_path(plugin, settings_path)
        row = next((row for row in rows if getattr(row, "key", None) == key), None)
        if row is None:
            raise KeyError(f"Unknown plugin setting: {key}")
        default = getattr(row, "default", None)
        if default is None or type(value) is not type(default):
            raise TypeError(f"Invalid value type for plugin setting: {key}")
        if isinstance(row, (Input, EditText)) and len(value) > getattr(row, "max_length", 1_000_000):
            raise ValueError(f"Plugin setting is too long: {key}")
        if hasattr(row, "items") and (not isinstance(value, int) or not 0 <= value < len(row.items)):
            raise ValueError(f"Invalid selection for plugin setting: {key}")
        with _plugin_scope(plugin):
            plugin.set_setting(key, value)
            callback = getattr(row, "on_change", None)
            if callback:
                callback(value)
        return plugin.export_settings()

    def invoke_setting_action(self, plugin_id, row_index, long_press=False,
            settings_path=None):
        if isinstance(row_index, bool) or not isinstance(row_index, int) or row_index < 0:
            raise ValueError("Plugin settings row index must be a non-negative integer")
        if type(long_press) is not bool:
            raise TypeError("Plugin settings long_press must be a boolean")
        settings_path = self._validate_settings_path(
            [] if settings_path is None else settings_path)
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            rows = self._settings_rows_for_path(plugin, settings_path)
        if row_index >= len(rows):
            raise IndexError("Plugin settings row index is out of range")
        row = rows[row_index]
        callback = getattr(row, "on_long_click" if long_press else "on_click", None)
        if callback is None and not long_press and isinstance(row, Text):
            alias = getattr(row, "link_alias", None)
            if isinstance(alias, str) and alias:
                from extera_settings import SettingsRegistry
                with _plugin_scope(plugin):
                    SettingsRegistry.getInstance().handleLink(alias)
                return {"invoked": True}
        if callback is None or (not long_press and not isinstance(row, Text)):
            return {"invoked": False}
        if not callable(callback):
            raise TypeError("Plugin setting callback must be callable")
        # Android's View cannot cross the desktop bridge. None keeps the SDK's
        # callback arity while plugins that ignore the view remain usable.
        with _plugin_scope(plugin):
            result = callback(None)
        return {"invoked": True,
            **({"handled": bool(result)} if long_press else {})}

    def invoke_custom_setting_view_action(self, plugin_id, row_index,
            view_path, action, value=None, settings_path=None):
        if isinstance(row_index, bool) or not isinstance(row_index, int) or row_index < 0:
            raise ValueError("Plugin settings row index must be a non-negative integer")
        if not isinstance(view_path, list) or len(view_path) > 32:
            raise ValueError("Custom setting view path must be a short list")
        if any(isinstance(index, bool) or not isinstance(index, int) or index < 0
                for index in view_path):
            raise ValueError("Custom setting view path must contain non-negative integers")
        if action not in {"click", "text", "checked", "scroll", "layout",
                "editor_action",
                "progress", "tracking_start", "tracking_stop",
                "factory_click", "factory_long_click"}:
            raise ValueError(f"Unknown custom setting view action: {action}")
        settings_path = self._validate_settings_path(
            [] if settings_path is None else settings_path)
        plugin = self._plugins[plugin_id][0]
        with _plugin_scope(plugin):
            rows = self._settings_rows_for_path(plugin, settings_path)
        if row_index >= len(rows) or not isinstance(rows[row_index], Custom):
            raise IndexError("Plugin settings row is not a custom row")
        view = rows[row_index].view
        row = rows[row_index]
        if action in {"factory_click", "factory_long_click"}:
            callback_name = "on_click" if action == "factory_click" else "on_long_click"
            callback = getattr(row.factory, callback_name, None)
            if not callable(callback):
                java_callback_name = "onClick" if action == "factory_click" else "onLongClick"
                callback = getattr(row.factory, java_callback_name, None)
            if not callable(callback):
                return {"invoked": False}
            with _plugin_scope(plugin):
                result = callback(plugin, row.item, view)
            return {"invoked": bool(result) if action == "factory_long_click" else True}
        if view is None:
            raise ValueError("Custom setting does not contain an Android View")
        from android_views import ViewGroup
        for index in view_path:
            if not isinstance(view, ViewGroup):
                raise IndexError("Custom setting view path crosses a non-container")
            view = view.getChildAt(index)
            if view is None:
                raise IndexError("Custom setting view path is out of range")
        with _plugin_scope(plugin):
            if action == "editor_action":
                from android_views import EditText
                if not isinstance(view, EditText):
                    raise TypeError("Editor actions require an EditText")
                invoked = view.dispatchEditorAction()
            elif action == "click":
                invoked = bool(view.performClick())
            elif action == "checked":
                from android_views import CompoundButton
                if not isinstance(view, CompoundButton) or type(value) is not bool:
                    raise TypeError("Checked actions require a CompoundButton and boolean value")
                view.setChecked(value)
                if view.enabled and view.click_listener:
                    view.click_listener(view)
                invoked = True
            elif action == "scroll":
                from android_views import ScrollView
                if not isinstance(view, ScrollView):
                    raise TypeError("Scroll actions require a ScrollView")
                if (not isinstance(value, list) or len(value) != 6
                        or any(isinstance(item, bool) or not isinstance(item, int)
                            or item < 0 for item in value)):
                    raise TypeError(
                        "Scroll actions require [x, y, oldX, oldY, width, height]")
                x, y, old_x, old_y, width, height = value
                view.dispatchScrollChange(x, y, old_x, old_y, width, height)
                invoked = True
            elif action == "layout":
                if (not isinstance(value, list) or len(value) != 8
                        or any(isinstance(item, bool) or not isinstance(item, int)
                            for item in value)):
                    raise TypeError(
                        "Layout actions require [left, top, right, bottom, "
                        "oldLeft, oldTop, oldRight, oldBottom]")
                view.dispatchLayoutChange(*value)
                invoked = True
            elif action == "progress":
                from android_views import SeekBar
                if (not isinstance(view, SeekBar)
                        or isinstance(value, bool) or not isinstance(value, int)):
                    raise TypeError("Progress actions require a SeekBar and integer value")
                view.dispatchProgressChange(value)
                invoked = True
            elif action == "tracking_start":
                from android_views import SeekBar
                if not isinstance(view, SeekBar):
                    raise TypeError("Tracking actions require a SeekBar")
                view.dispatchTrackingStart()
                invoked = True
            elif action == "tracking_stop":
                from android_views import SeekBar
                if not isinstance(view, SeekBar):
                    raise TypeError("Tracking actions require a SeekBar")
                view.dispatchTrackingStop()
                invoked = True
            else:
                from android_views import EditText
                if not isinstance(view, EditText) or not isinstance(value, str):
                    raise TypeError("Text actions require an EditText and string value")
                view.setText(value)
                invoked = True
        return {"invoked": invoked}

    def pill_stack(self):
        from android_telegram import (
            _AndroidContext,
            _DesktopPillRegistry,
            _DesktopPillStackConfig,
        )
        _DesktopPillStackConfig.loadPillsLayout()
        active = list(_DesktopPillStackConfig.activePills)
        hidden = list(_DesktopPillStackConfig.hiddenPills)
        active_ids = set(active)
        for pill_id, entry in tuple(self._pill_instances.items()):
            if pill_id not in active_ids:
                peer = entry[1][1]
                release = getattr(peer, "jrelease", None)
                if callable(release):
                    release()
                self._pill_instances.pop(pill_id, None)
        registered = []
        for pill_id, info in tuple(_DesktopPillRegistry._pills.items()):
            plugin_entry = self._plugins.get(info.plugin_id)
            if plugin_entry is None:
                continue
            item = {
                "id": pill_id,
                "plugin_id": info.plugin_id,
                "label": info.label,
                "icon_res": info.icon_res,
                "color_top": info.color_top,
                "color_bottom": info.color_bottom,
                "active": pill_id in active,
                "hidden": pill_id in hidden,
            }
            if item["active"]:
                try:
                    cached = self._pill_instances.get(pill_id)
                    if cached is not None and cached[0] == info.plugin_id:
                        instance = cached[1]
                        peer = instance[1]
                        update = getattr(peer, "onUpdateData", None)
                        if callable(update):
                            with _plugin_scope(plugin_entry[0]):
                                update(False)
                    else:
                        instance = self._create_pill_instance(
                            pill_id, info, plugin_entry[0], _AndroidContext())
                        self._pill_instances[pill_id] = (
                            info.plugin_id, instance)
                    peer = instance[1]
                    label_view = getattr(peer, "label_view", None)
                    get_text = getattr(label_view, "getText", None)
                    if callable(get_text):
                        item["label"] = str(get_text())
                    serialize = getattr(instance[0], "serialize", None)
                    if callable(serialize):
                        view_spec = serialize(_PillViewObserver())
                        # Keep a malformed or unusually large plugin view from
                        # overwhelming the line-oriented worker protocol.
                        if len(json.dumps(view_spec, ensure_ascii=False,
                                separators=(",", ":")).encode("utf-8")) <= 512 * 1024:
                            item["view"] = view_spec
                        else:
                            item["view_error"] = "Pill view exceeds 512 KiB"
                except Exception as error:
                    item["error"] = f"{type(error).__name__}: {error}"
            registered.append(item)
        registered.sort(key=lambda item: (
            0 if item["id"] in active else 1,
            active.index(item["id"]) if item["id"] in active else item["id"]))
        return {"pills": registered, "active": active, "hidden": hidden}

    @staticmethod
    def _create_pill_instance(pill_id, info, plugin, context):
        if not callable(getattr(info.creator, "create", None)):
            raise TypeError("Pill creator must provide create(context, resources_provider)")
        with _plugin_scope(plugin):
            view = info.creator.create(context, None)
            from extera_utils.classes import get_peer
            peer = get_peer(view) or view
            update = getattr(peer, "onUpdateData", None)
            if callable(update):
                update(False)
        return view, peer

    def set_pill_layout(self, active, hidden):
        if (not isinstance(active, list) or not isinstance(hidden, list)
                or len(active) > 256 or len(hidden) > 256):
            raise ValueError("Pill layout must contain short active and hidden lists")
        values = active + hidden
        if any(isinstance(value, bool) or not isinstance(value, int)
                or not -2147483648 <= value <= 2147483647 for value in values):
            raise TypeError("Pill IDs must be signed 32-bit integers")
        if len(set(values)) != len(values):
            raise ValueError("A pill cannot appear more than once in the layout")
        from android_telegram import _DesktopPillStackConfig
        _DesktopPillStackConfig.loadPillsLayout()
        _DesktopPillStackConfig.activePills[:] = active
        _DesktopPillStackConfig.hiddenPills[:] = hidden
        _DesktopPillStackConfig.sanitizePills()
        _DesktopPillStackConfig.savePillsLayout()
        return self.pill_stack()

    def invoke_pill(self, pill_id, action="click"):
        if isinstance(pill_id, bool) or not isinstance(pill_id, int):
            raise TypeError("Pill ID must be an integer")
        if action not in {"click", "long_click"}:
            raise ValueError("Pill action must be click or long_click")
        from android_telegram import _AndroidContext, _DesktopPillRegistry
        info = _DesktopPillRegistry._pills.get(pill_id)
        if info is None or info.plugin_id not in self._plugins:
            return {"invoked": False}
        instance = self._pill_instances.get(pill_id)
        if instance is None or instance[0] != info.plugin_id:
            instance = (info.plugin_id, self._create_pill_instance(
                pill_id, info, self._plugins[info.plugin_id][0], _AndroidContext()))
            self._pill_instances[pill_id] = instance
        plugin = self._plugins[info.plugin_id][0]
        peer = instance[1][1]
        method = "onPillClicked" if action == "click" else "onPillLongClicked"
        callback = getattr(peer, method, None)
        if not callable(callback):
            return {"invoked": False}
        with _plugin_scope(plugin):
            result = callback()
        return {"invoked": True,
            "handled": bool(result) if action == "long_click" else True}

    def invoke_pill_view_action(self, pill_id, view_id, action, value=None):
        if (isinstance(pill_id, bool) or not isinstance(pill_id, int)
                or isinstance(view_id, bool) or not isinstance(view_id, int)):
            raise TypeError("Pill and view IDs must be integers")
        if action not in {"click", "checked", "text", "focus", "touch", "key"}:
            raise ValueError("Unknown pill view action")
        from android_telegram import _AndroidContext, _DesktopPillRegistry
        info = _DesktopPillRegistry._pills.get(pill_id)
        if info is None or info.plugin_id not in self._plugins:
            return {"invoked": False}
        instance = self._pill_instances.get(pill_id)
        if instance is None or instance[0] != info.plugin_id:
            instance = (info.plugin_id, self._create_pill_instance(
                pill_id, info, self._plugins[info.plugin_id][0], _AndroidContext()))
            self._pill_instances[pill_id] = instance
        root = instance[1][0]
        from android_views import CompoundButton, EditText, ViewGroup
        pending = [root]
        target = None
        while pending:
            view = pending.pop()
            if getattr(view, "view_id", None) == view_id:
                target = view
                break
            if isinstance(view, ViewGroup):
                pending.extend(reversed(view.children))
        if target is None:
            return {"invoked": False}
        plugin = self._plugins[info.plugin_id][0]
        handled = False
        with _plugin_scope(plugin):
            if action == "focus":
                if type(value) is not bool:
                    raise TypeError("Focus action requires a boolean")
                target.dispatchFocusChange(value)
            elif action == "touch":
                if not isinstance(value, dict):
                    raise TypeError("Touch action requires an event object")
                from android_telegram import _AndroidMotionEvent
                event = _AndroidMotionEvent(
                    action=value.get("action", _AndroidMotionEvent.ACTION_DOWN),
                    x=value.get("x", 0), y=value.get("y", 0),
                    raw_x=value.get("raw_x"), raw_y=value.get("raw_y"),
                    event_time=value.get("event_time", 0),
                    down_time=value.get("down_time", 0),
                    button_state=value.get("button_state", 0))
                target.dispatchTouchEvent(event)
            elif action == "key":
                if not isinstance(value, dict):
                    raise TypeError("Key action requires an event object")
                from android_telegram import _AndroidKeyEvent
                event = _AndroidKeyEvent(
                    action=value.get("action", _AndroidKeyEvent.ACTION_DOWN),
                    qt_key=value.get("key", 0), text=value.get("text", ""),
                    repeat=value.get("repeat", False),
                    modifiers=value.get("modifiers", 0),
                    repeat_count=value.get("repeat_count"))
                handled = target.dispatchKeyEvent(event)
            elif action == "editor_action":
                from android_views import EditText
                if not isinstance(target, EditText):
                    raise TypeError("Editor actions require an EditText")
                handled = target.dispatchEditorAction()
            elif action == "checked":
                if not isinstance(target, CompoundButton) or type(value) is not bool:
                    raise TypeError("Checked action requires a CompoundButton and boolean")
                target.setChecked(value)
                if target.enabled and target.click_listener:
                    target.click_listener(target)
            elif action == "text":
                if not isinstance(target, EditText) or not isinstance(value, str):
                    raise TypeError("Text action requires an EditText and string")
                target.setText(value)
            elif not target.performClick():
                return {"invoked": False}
        result = {"invoked": True}
        if action in {"key", "editor_action"}:
            result["handled"] = handled
        return result

    def menu_items(self, menu_type=None, context=None):
        if context is None:
            context = {}
        if not isinstance(context, dict):
            raise TypeError("Menu condition context must be a dictionary")
        if menu_type is not None:
            try:
                menu_type = menu_type if isinstance(menu_type, MenuItemType) else MenuItemType(menu_type)
            except ValueError as error:
                raise ValueError(f"Unknown plugin menu type: {menu_type}") from error
        items = []
        for plugin_id, (plugin, _module_name) in self._plugins.items():
            for item in plugin._registered_menu_items.values():
                if menu_type is not None and item.menu_type is not menu_type:
                    continue
                if not _menu_condition_matches(item.condition, context):
                    continue
                items.append({
                    "plugin_id": plugin_id,
                    "item_id": item.item_id,
                    "menu_type": item.menu_type.value,
                    "text": item.text,
                    "icon": item.icon,
                    "subtext": item.subtext,
                    "condition": item.condition,
                    "priority": item.priority,
                    "has_long_click": item.on_long_click is not None,
                })
        return sorted(items, key=lambda item: (-item["priority"], item["plugin_id"], item["item_id"]))

    def invoke_menu_item(self, plugin_id, item_id, context, long_press=False):
        if not isinstance(context, dict):
            raise TypeError("Menu callback context must be a dictionary")
        if type(long_press) is not bool:
            raise TypeError("long_press must be a bool")
        try:
            plugin = self._plugins[plugin_id][0]
        except KeyError as error:
            raise KeyError(f"Plugin is not loaded: {plugin_id}") from error
        try:
            item = plugin._registered_menu_items[item_id]
        except KeyError as error:
            raise KeyError(f"Menu item is not registered: {item_id}") from error
        if not _menu_condition_matches(item.condition, context):
            return {"invoked": False, "hidden": True}
        callback = item.on_long_click if long_press else item.on_click
        if callback is None:
            return {"invoked": False}
        context = dict(context)
        if "message" in context and isinstance(context["message"], dict):
            context["message"] = DesktopMessage(context["message"])
        from client_utils import peer_scope
        with _plugin_scope(plugin, context.get("account")), peer_scope(
                context, context.get("account")):
            result = callback(context)
        response = {"invoked": True, "result": result}
        try:
            json.dumps(result, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError, OverflowError, RecursionError):
            # Menu callback return values are not consumed by the native UI.
            # Android SDK callbacks can return Runnable/ManagedCallback objects
            # (for example run_on_ui_thread), which must not break IPC after
            # their UI effects have already been queued.
            response.pop("result")
        return response

    def open_file(self, path, place="unknown", context=None):
        # exteraGram plugins commonly hook AndroidUtilities.openForView rather
        # than registering an extension handler (Packit uses this for .afp).
        # Route through that hook before the normal AyuGram file handlers.
        from android_telegram import AndroidUtilities, _DesktopFile
        import mimetypes
        path = os.fspath(path)
        handled_by_hook = AndroidUtilities.openForView(
            _DesktopFile(path), Path(path).name,
            mimetypes.guess_type(path)[0] or "application/octet-stream",
            None, None, False)
        if handled_by_hook is False:
            return {"handled": True, "source": "openForView"}
        from file_utils import dispatch_file_open
        return dispatch_file_open(path, place, context,
            (plugin for plugin, _module in self._plugins.values()))

    def has_intent_handlers(self):
        from intents import IntentsManager
        return IntentsManager.has_handlers()

    def dispatch_intent(self, url):
        from android_telegram import _Browser, _DesktopIntent, _DesktopUri, LaunchActivity
        intent = _DesktopIntent(_DesktopIntent.ACTION_VIEW, _DesktopUri(url))
        activity = LaunchActivity()
        consumed = activity.handleIntent(intent, False, False, False,
            _Browser.Progress(), False, False)
        if consumed is None:
            return {"handled": True, "source": "launch_activity"}
        from intents import IntentsManager
        return IntentsManager.dispatch(
            url,
            action=_DesktopIntent.ACTION_VIEW,
            categories={_DesktopIntent.CATEGORY_BROWSABLE})

    def dispatch_chat_transition(self, account, context):
        if isinstance(account, bool) or not isinstance(account, int) or account < 0:
            raise ValueError("Chat transition account must be a non-negative integer")
        if not isinstance(context, dict):
            raise TypeError("Chat transition context must be an object")
        context = dict(context)
        context["account"] = account
        from android_telegram import DesktopFragment
        from client_utils import account_scope, peer_scope
        fragment = DesktopFragment.getInstance(account)
        with account_scope(account), peer_scope(context, account):
            fragment.onTransitionAnimationEnd(True, False)
        return {"dispatched": True}

    def send_message(self, account: int, text: str, peer_context=None):
        if not isinstance(text, str):
            raise TypeError("Outgoing message must be text")
        if peer_context is not None and not isinstance(peer_context, dict):
            raise TypeError("Outgoing peer context must be an object")
        peer = peer_context.get("dialog_id", 0) if isinstance(peer_context, dict) else 0
        def build_result(cancelled, message, peer_value):
            value = {"cancelled": cancelled, "message": message}
            if isinstance(peer_context, dict):
                value["peer"] = peer_value
            return value
        params = MessageParams(text, peer)
        hooks = sorted(
            (entry[0] for entry in self._plugins.values()
             if entry[0]._send_hook_priority is not None),
            key=lambda plugin: plugin._send_hook_priority,
            reverse=True,
        )
        for plugin in hooks:
            # exteraGram passes the current params object directly to each hook;
            # in-place mutations therefore remain visible for DEFAULT too.
            proposed = MessageParams(params.message, params.peer)
            from client_utils import peer_scope
            with _plugin_scope(plugin, account), peer_scope(peer_context, account):
                result = plugin.on_send_message_hook(account, proposed)
            if not isinstance(result, HookResult) or not isinstance(result.strategy, HookStrategy):
                raise TypeError(f"Plugin {plugin.id!r} returned an invalid hook result")
            if result.strategy is HookStrategy.CANCEL:
                return build_result(True, params.message, params.peer)
            if result.strategy in (HookStrategy.MODIFY, HookStrategy.MODIFY_FINAL):
                replacement = result.params
                if replacement is None:
                    replacement = proposed
                if not isinstance(getattr(replacement, "message", None), str):
                    raise TypeError(f"Plugin {plugin.id!r} returned invalid message parameters")
                params = MessageParams(replacement.message, replacement.peer)
                if result.strategy is HookStrategy.MODIFY_FINAL:
                    break
            else:
                params = proposed
        return build_result(False, params.message, params.peer)

    def prepare_media_paths(self, paths, method="prepareSendingMedia", account=None):
        if not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
            raise TypeError("Media paths must be a list of strings")
        methods = {
            "prepareSendingMedia",
            "prepareSendingDocuments",
            "prepareSendingDocument",
            "prepareSendingDocumentInternal",
            "prepareSendingPhoto",
            "prepareSendingVideo",
        }
        if method not in methods:
            raise ValueError(f"Unsupported media preparation method: {method}")
        from android_telegram import _MutableVector
        from client_utils import account_scope
        from hook_utils import find_class

        helper = find_class("org.telegram.messenger.SendMessagesHelper")
        if helper is None:
            raise RuntimeError("SendMessagesHelper compatibility shim is unavailable")
        with account_scope(account):
            if method in {"prepareSendingMedia", "prepareSendingDocuments"}:
                mutable_paths = _MutableVector(paths)
                getattr(helper, method)(mutable_paths)
                result = list(mutable_paths)
            else:
                result = []
                for path in paths:
                    rewritten = getattr(helper, method)(path)
                    result.append(rewritten if isinstance(rewritten, str) else path)
        if any(not isinstance(path, str) for path in result):
            raise TypeError("Media hooks must leave a list of string paths")
        return {"paths": result}

    def open_browser_url(self, url):
        if not isinstance(url, str):
            raise TypeError("Browser URL must be a string")
        from client_utils import account_scope
        from hook_utils import find_class

        browser = find_class("org.telegram.messenger.browser.Browser")
        if browser is None:
            raise RuntimeError("Browser compatibility shim is unavailable")
        with account_scope(None):
            result = browser.openUrl(url)
        return {"cancelled": result is None,
            "url": result if isinstance(result, str) else url}

    def dispatch_event_hook(self, kind, event_name, account, payload, error=None):
        """Deliver a named SDK hook from a desktop event bridge.

        JSON snapshots for the full-chat request bridge are exposed as
        attribute objects to match the Python SDK's object callbacks.
        """
        if kind == "ui_transform":
            if not isinstance(payload, dict):
                raise ValueError(f"Unsupported plugin UI transform: {event_name!r}")
            from client_utils import account_scope
            from hook_utils import find_class
            if event_name == "command_suggestions":
                text = payload.get("text")
                if not isinstance(text, str) or not text.startswith(".") \
                        or len(text) > 256:
                    raise TypeError(
                        "command_suggestions requires a dot-prefixed string")
                target = find_class(
                    "org.telegram.ui.Adapters.MentionsAdapter")
                if target is None:
                    raise RuntimeError(
                        "Desktop command-suggestion adapter is unavailable")
                from android_telegram import _JavaString, _MutableVector
                from android_utils import dispatch_ui_callback
                from desktop_effects import collect_effects
                adapter = target()
                # The adapter is a worker-owned data object. Its scheduled
                # callback only updates that object, so complete zero-delay
                # callbacks before returning the result to the Qt host.
                with collect_effects() as effects:
                    with account_scope(account):
                        adapter.searchUsernameOrHashtag(
                            _JavaString(text), 0, _MutableVector(), False, False)
                for effect in effects:
                    if effect.get("type") == "schedule_ui_callback" \
                            and effect.get("delay_ms") == 0:
                        dispatch_ui_callback(effect.get("callback_id"))

                def strings(values, limit):
                    if not isinstance(values, (list, tuple)):
                        return []
                    result = []
                    for value in values[:limit]:
                        value = value.toString() if hasattr(value, "toString") else str(value)
                        result.append(value[:512])
                    return result

                commands = strings(adapter.searchResultCommands, 100)
                help_text = strings(adapter.searchResultCommandsHelp, 100)
                results = []
                for index, command in enumerate(commands):
                    if not command.startswith(".") or len(command) > 128:
                        continue
                    results.append({"command": command,
                        "help": help_text[index] if index < len(help_text) else ""})
                owner = getattr(target, "_target", target)
                plugins = [plugin.id for plugin, _module_name in self._plugins.values()
                    if any(handle.owner is owner
                        and handle.name == "searchUsernameOrHashtag"
                        for handle in getattr(plugin, "_method_hook_handles", ()))]
                return {"commands": results, "plugins": plugins,
                    "visible": bool(adapter.delegate.panelVisible)}
            if event_name == "profile_action":
                key = payload.get("key")
                if isinstance(key, bool) or not isinstance(key, int) \
                        or not 0 <= key <= 2_147_483_647:
                    raise TypeError("profile_action requires a non-negative Java int key")
                target = find_class(
                    "org.telegram.ui.Components.ProfileActionsView")
                if target is None:
                    raise RuntimeError("Desktop profile-action adapter is unavailable")
                target_owner = getattr(target, "_target", target)
                with account_scope(account):
                    action = target.getOrCreate([], key)
                plugins = [plugin.id for plugin, _module_name in self._plugins.values()
                    if any(handle.owner is target_owner
                        and handle.name == "getOrCreate"
                        for handle in getattr(plugin, "_method_hook_handles", ()))]
                return {"visible": action is not None, "plugins": plugins}
            if event_name == "profile_tab":
                tab = payload.get("tab")
                if tab not in ("stories", "gifts"):
                    raise ValueError("profile_tab supports stories and gifts")
                from types import SimpleNamespace
                from android_telegram import _DesktopSharedMediaLayout
                from org.telegram.tgnet import TLRPC
                info = SimpleNamespace(
                    stargifts_count=1,
                    main_tab=(TLRPC.TL_profileTabPosts() if tab == "stories"
                        else TLRPC.TL_profileTabGifts()),
                    stories_pinned_available=True,
                    stories=[object()],
                )
                layout = object.__new__(_DesktopSharedMediaLayout)
                layout.info = None
                layout.userInfo = None
                with account_scope(account):
                    layout.setChatInfo(info)
                    layout.setUserInfo(info)
                    layout.updateTabs()
                visible = (info.stories_pinned_available and info.stories is not None
                    if tab == "stories" else info.stargifts_count > 0)
                target = find_class(
                    "org.telegram.ui.Components.SharedMediaLayout")
                target_owner = getattr(target, "_target", target)
                plugins = [plugin.id for plugin, _module_name in self._plugins.values()
                    if any(handle.owner is target_owner
                        and handle.name in {"setChatInfo", "setUserInfo", "updateTabs"}
                        for handle in getattr(plugin, "_method_hook_handles", ()))]
                return {"visible": bool(visible), "plugins": plugins}
            if event_name == "compose_gift":
                from android_telegram import _DesktopChatActivityChannelButtonsLayout
                from android_telegram import _DesktopChatActivityEnterView
                enter_view = object.__new__(_DesktopChatActivityEnterView)
                channel_layout = object.__new__(
                    _DesktopChatActivityChannelButtonsLayout)
                with account_scope(account):
                    gift_button = enter_view.createGiftButton()
                    channel_button = channel_layout.showButton(1)
                targets = (
                    find_class("org.telegram.ui.Components.ChatActivityEnterView"),
                    find_class(
                        "org.telegram.ui.Components.chat.layouts."
                        "ChatActivityChannelButtonsLayout"),
                )
                owners = {getattr(target, "_target", target)
                    for target in targets if target is not None}
                plugins = [plugin.id for plugin, _module_name in self._plugins.values()
                    if any(handle.owner in owners
                        and handle.name in {"createGiftButton", "showButton"}
                        for handle in getattr(plugin, "_method_hook_handles", ()))]
                return {"visible": gift_button is not None
                    and channel_button is not None, "plugins": plugins}
            if event_name == "peer_name":
                name = payload.get("name")
                if not isinstance(name, str) or len(name) > 4096:
                    raise TypeError("peer_name transform requires a string name")
                from xposed import has_call_site_hook
                target = find_class("org.telegram.ui.Cells.DialogCell")
                user_object = find_class("org.telegram.messenger.UserObject")
                if target is None:
                    raise RuntimeError("Desktop dialog-name hook target is unavailable")
                target_owner = getattr(target, "_target", target)
                user_owner = getattr(user_object, "_target", user_object)
                user = types.SimpleNamespace(first_name=name, last_name="",
                    deleted=False)
                with account_scope(account):
                    result = target.buildLayout(user)
                transformed = result if isinstance(result, str) else name
                plugins = [plugin.id for plugin, _module_name in self._plugins.values()
                    if has_call_site_hook(plugin, target_owner, "buildLayout",
                        user_owner, "getUserName")]
                return {"name": transformed, "plugins": plugins}
            if event_name == "message_views":
                views = payload.get("views")
                if isinstance(views, bool) or not isinstance(views, int):
                    raise TypeError("message_views transform requires an integer")
                if not 0 <= views <= 2_147_483_647:
                    raise ValueError("message_views value is outside Java int range")
                from android_telegram import _DesktopTLRPCMessage
                from xposed import has_field_read_hook
                target = find_class("org.telegram.ui.Cells.ChatMessageCell")
                message_object_class = find_class(
                    "org.telegram.messenger.MessageObject")
                if target is None or message_object_class is None:
                    raise RuntimeError("Desktop message-view hook target is unavailable")
                target_owner = getattr(target, "_target", target)
                with account_scope(account):
                    message_object = message_object_class({
                        "id": int(payload.get("message_id", 0)),
                    })
                    message_object.messageOwner = _DesktopTLRPCMessage(views)
                    result = target.measureTime(message_object)
                transformed = result if isinstance(result, int) \
                    and not isinstance(result, bool) \
                    and 0 <= result <= 2_147_483_647 else views
                plugins = [plugin.id for plugin, _module_name in self._plugins.values()
                    if has_field_read_hook(plugin, target_owner, "measureTime",
                        _DesktopTLRPCMessage, "views")]
                return {"views": transformed, "plugins": plugins}
            if event_name == "user_status":
                status = payload.get("status")
                if not isinstance(status, str) or len(status) > 4096:
                    raise TypeError("user_status transform requires a string status")
                from android_telegram import _DesktopLocaleController
                from xposed import has_return_value_hook
                target = find_class("org.telegram.messenger.LocaleController")
                if target is None:
                    raise RuntimeError("Desktop user-status hook target is unavailable")
                target_owner = getattr(target, "_target", target)
                with account_scope(account):
                    result = target.formatUserStatus(0, {"status": status},
                        False, False, False)
                transformed = result if isinstance(result, str) else status
                plugins = [plugin.id for plugin, _module_name in self._plugins.values()
                    if has_return_value_hook(plugin, _DesktopLocaleController,
                        "formatUserStatus")]
                return {"status": transformed, "plugins": plugins}
            if event_name == "number_short":
                number = payload.get("number")
                if isinstance(number, bool) or not isinstance(number, int) \
                        or not -(2 ** 31) <= number < 2 ** 31:
                    raise TypeError("number_short transform requires a 32-bit integer")
                from android_telegram import _DesktopLocaleController
                from xposed import has_string_constant_hook
                target = find_class("org.telegram.messenger.LocaleController")
                if target is None:
                    raise RuntimeError("Desktop short-number hook target is unavailable")
                with account_scope(account):
                    result = target.formatShortNumber(number)
                transformed = result if isinstance(result, str) \
                    and len(result) <= 256 else str(number)
                plugins = [plugin.id for plugin, _module_name in self._plugins.values()
                    if has_string_constant_hook(plugin, _DesktopLocaleController,
                        "formatShortNumber")]
                return {"text": transformed, "plugins": plugins}
            raise ValueError(f"Unsupported plugin UI transform: {event_name!r}")

        callbacks = {
            "pre_request": "pre_request_hook",
            "post_request": "post_request_hook",
            "update": "on_update_hook",
            "updates": "on_updates_hook",
        }
        callback_name = callbacks.get(kind)
        if callback_name is None:
            raise ValueError(f"Unknown plugin event hook: {kind}")
        result_field = {
            "pre_request": "request",
            "post_request": "response",
            "update": "update",
            "updates": "updates",
        }[kind]
        if not isinstance(event_name, str) or not event_name:
            raise ValueError("Plugin event name must be a non-empty string")
        matches = []
        for plugin, _module_name in self._plugins.values():
            for registered, (substring, priority) in plugin._event_hooks.items():
                if registered == event_name or (substring and registered in event_name):
                    matches.append((priority, plugin))
                    break
        matches.sort(key=lambda item: item[0], reverse=True)
        delivered = []
        cancelled = False
        stopped = False
        mtp_request = kind == "pre_request" and isinstance(payload, dict) \
            and isinstance(payload.get("params"), dict)
        mtp_response = kind == "post_request" and isinstance(payload, dict) \
            and isinstance(payload.get("__mtp_response__"), dict)
        tl_response = kind == "post_request" and isinstance(payload, dict) \
            and isinstance(payload.get("__tl_dump__"), str)
        if mtp_request:
            current = _hook_object(payload["params"])
        elif mtp_response:
            current = _hook_object(payload["__mtp_response__"])
        elif tl_response:
            current = _hook_object(_decode_tl_dump(payload))
        elif kind in ("update", "updates") and isinstance(payload, dict):
            current = _hook_object(_decode_tl_dump(payload))
        else:
            current = payload
        if kind == "post_request" and isinstance(error, str) and error:
            error = types.SimpleNamespace(text=error)
        for _priority, plugin in matches:
            if stopped:
                break
            with _plugin_scope(plugin, account):
                callback = getattr(plugin, callback_name)
                if kind == "pre_request":
                    result = callback(event_name, account, current)
                elif kind == "post_request":
                    result = callback(event_name, account, current, error)
                else:
                    result = callback(event_name, account, current)
            if not isinstance(result, HookResult) or not isinstance(result.strategy, HookStrategy):
                raise TypeError(f"Plugin {plugin.id!r} returned an invalid hook result")
            delivered.append(plugin.id)
            if result.strategy is HookStrategy.CANCEL:
                cancelled = True
                stopped = True
            elif result.strategy in (HookStrategy.MODIFY, HookStrategy.MODIFY_FINAL):
                replacement = getattr(result, result_field)
                if replacement is not None:
                    current = replacement
                if result.strategy is HookStrategy.MODIFY_FINAL:
                    stopped = True
        if mtp_request:
            current = {"method": payload["method"], "params": _hook_json(current)}
        elif mtp_response or tl_response:
            current = _hook_json(current)
        elif kind in ("update", "updates"):
            current = _hook_json(current)
        return {result_field: current, "cancelled": cancelled, "plugins": delivered}

    def close(self):
        with self._operation_lock:
            return self._close()

    def _close(self):
        errors = []
        if self._app_started:
            errors.extend(self.app_event(AppEvent.STOP).items())
        for plugin_id in list(self._plugins):
            try:
                self.unload(plugin_id)
            except Exception as error:
                errors.append((plugin_id, error))
        from client_utils import shutdown_queues
        shutdown_queues()
        from client_utils import _account_contexts, set_default_account
        _account_contexts.clear()
        set_default_account(None)
        from android_telegram import _DesktopPluginsController
        controller = _DesktopPluginsController.getInstance()
        if controller._runtime is self:
            controller._runtime = None
            controller._registry = None
        if self._native_fallback_restore is not None:
            self._native_fallback_restore()
            self._native_fallback_restore = None
        return errors
