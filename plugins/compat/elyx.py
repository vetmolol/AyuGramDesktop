# This compatibility layer is derived from the exteraGram plugin SDK.
# Copyright @exteraGram, 2022-2026. Licensed under GPL-3.0-or-later with the
# additional terms in exteraGram's ADDITIONAL_TERMS.md.
"""Public Elyx facade for filesystem assets, metadata, strings and settings.

Android drawables and Java UI objects are intentionally exposed as explicit
unsupported operations by the backing asset adapters.
"""

from __future__ import annotations

import inspect
import importlib
import runpy
import sys
import traceback
from pathlib import Path

from elyxcore import (
	Asset,
	AssetNotFoundException,
	Assets,
	AssetsDirNotFoundException,
	SettingsController,
	Strings,
	LazyDict,
	gen,
	gen2,
	mvel_execute,
)


class _CallbackAdapter:
	_returns_value = False

	def __init__(self, callback, *args, **kwargs):
		if not callable(callback):
			raise TypeError("callback must be callable")
		self.callback = callback
		self.args = args
		self.kwargs = kwargs

	def _invoke(self, *java_args):
		try:
			result = self.callback(*java_args, *self.args, **self.kwargs)
			return result if self._returns_value else None
		except Exception:
			from android_utils import log
			log("[Elyx callback error] " + traceback.format_exc())
			return None


class Callback(_CallbackAdapter):
	def run(self, value): return self._invoke(value)


class Callback2(_CallbackAdapter):
	def run(self, first, second): return self._invoke(first, second)


class Callback3(_CallbackAdapter):
	def run(self, first, second, third): return self._invoke(first, second, third)


class CallbackReturn(_CallbackAdapter):
	_returns_value = True

	def run(self, *args): return self._invoke(*args)


class OnClickListener(_CallbackAdapter):
	def onClick(self, view): return self._invoke(view)


class Runnable(_CallbackAdapter):
	def run(self): return self._invoke()

_PUBLIC = {
	"Asset", "AssetNotFoundException", "Assets", "AssetsDirNotFoundException",
	"Callback", "Callback2", "Callback3", "CallbackReturn", "LazyDict",
	"OnClickListener", "Runnable", "SettingsController", "Strings", "gen", "gen2",
	"get_environment", "import_module", "mvel_execute",
}

# Elyx exposes ``settings`` and ``strings`` through module attributes.  Desktop
# resolves those attributes through ``__getattr__`` because the plugin package
# is isolated, so every access used to rebuild all locale YAML files.  PackIt
# touches the attributes during several nested imports and could repeatedly
# parse its four large locale maps until startup appeared hung.  Keep one
# environment per plugin root for the lifetime of the loaded module.
_ENVIRONMENT_CACHE = {}


def _read_mapping(path):
	from metadata import _parse_elyx_data
	return _parse_elyx_data(path.read_bytes(), path.name)


def _caller_root():
	frame = inspect.currentframe()
	try:
		frame = frame.f_back
		while frame is not None:
			filename = frame.f_code.co_filename
			if filename and not filename.startswith("<"):
				path = Path(filename).resolve()
				for root in (path.parent, *path.parents):
					if any((root / name).is_file() for name in
						("refmap.yml", "refmap.yaml", "refmap.json")):
						return root
			frame = frame.f_back
	finally:
		del frame
	return None


def _environment(root):
	refmap_path = next((root / name for name in
		("refmap.yml", "refmap.yaml", "refmap.json") if (root / name).is_file()), None)
	refmap = _read_mapping(refmap_path) if refmap_path else {}
	meta_path = refmap.get("metainfo")
	metadata = _read_mapping(root / meta_path) if isinstance(meta_path, str) \
		and (root / meta_path).is_file() else {}
	if not metadata:
		metadata = dict(refmap.get("metadata", {})) if isinstance(refmap.get("metadata"), dict) else {}
	plugin_id = str(metadata.get("__id__", metadata.get("id", root.name)))
	strings_path = refmap.get("strings")
	strings = None
	if isinstance(strings_path, str):
		candidate = (root / strings_path).resolve()
		if candidate.is_relative_to(root.resolve()):
			strings = Strings(_read_strings(candidate))
	if strings is not None:
		for key, value in tuple(metadata.items()):
			if isinstance(value, str):
				try:
					metadata[key] = value.format_map(_MetadataStringValues(strings))
				except (KeyError, ValueError, IndexError):
					pass
	environment = {
		"refmap": refmap,
		"metainfo": metadata,
		"_plugin_id": plugin_id,
		"settings": SettingsController(plugin_id),
	}
	assets_path = refmap.get("assets") or ("assets" if (root / "assets").is_dir() else None)
	if isinstance(assets_path, str):
		candidate = (root / assets_path).resolve()
		if candidate.is_relative_to(root.resolve()) and candidate.is_dir():
			environment["assets"] = Assets(candidate, plugin_id)
	if strings is not None:
		environment["strings"] = strings
	return environment


class _MetadataStringValues(dict):
	def __init__(self, strings):
		super().__init__()
		self.strings = strings

	def __missing__(self, key):
		value = self.strings.get_with_locale(key, None, locale="en")
		if value == key:
			raise KeyError(key)
		return value


def _read_strings(path):
	def simple_value(value):
		if value is None or isinstance(value, (str, int, float, bool)):
			return True
		if isinstance(value, (list, tuple)):
			return all(simple_value(item) for item in value)
		if isinstance(value, dict):
			return all(isinstance(key, (str, int, float, bool))
				and simple_value(item) for key, item in value.items())
		return False

	if path.is_file():
		if path.suffix.lower() == ".py":
			namespace = runpy.run_path(str(path))
			data = {key: value for key, value in namespace.items()
				if not key.startswith("_") and not callable(value)
				and simple_value(value)}
		else:
			data = _read_mapping(path)
		return {"en": {str(key).strip("_"): value for key, value in data.items()}}
	if not path.is_dir():
		return {}
	result = {}
	for child in path.iterdir():
		if not child.is_file() or child.suffix.lower() not in {".json", ".yaml", ".yml", ".py"}:
			continue
		parts = child.stem.split("_")
		language = parts[-1].lower() if len(parts) > 1 else "en"
		result.setdefault(language, {}).update(_read_strings(child)["en"])
	return result


def get_environment():
	root = _caller_root()
	if root is None:
		raise RuntimeError("Elyx environment is only available from an Elyx plugin")
	key = str(root.resolve())
	if key not in _ENVIRONMENT_CACHE:
		_ENVIRONMENT_CACHE[key] = _environment(root)
	return _ENVIRONMENT_CACHE[key]


def clear_environment(plugin_path=None):
	"""Drop cached Elyx environments owned by a plugin path."""
	if plugin_path is None:
		_ENVIRONMENT_CACHE.clear()
		return
	path = Path(plugin_path).resolve()
	for key in tuple(_ENVIRONMENT_CACHE):
		root = Path(key)
		if path == root or path.is_relative_to(root):
			_ENVIRONMENT_CACHE.pop(key, None)


def import_module(name, package=None):
	if not isinstance(name, str) or not name:
		raise ValueError("module name must be a non-empty string")
	frame = inspect.currentframe().f_back
	builtins_map = frame.f_globals.get("__builtins__", {})
	if not isinstance(builtins_map, dict):
		builtins_map = vars(builtins_map)
	plugin_import = builtins_map.get("__import__")
	if name.startswith("."):
		if not package:
			package = frame.f_globals.get("__package__")
		if callable(plugin_import) and package:
			level = len(name) - len(name.lstrip("."))
			return plugin_import(name[level:], frame.f_globals, frame.f_locals,
				("*",), level)
		return importlib.import_module(name, package)
	plugin_package = frame.f_globals.get("__package__")
	if callable(plugin_import) and plugin_package in sys.modules:
		return plugin_import(name, frame.f_globals, frame.f_locals, ("*",), 0)
	return importlib.import_module(name, package)


def __getattr__(name):
	if name in {"assets", "metainfo", "refmap", "settings", "strings"}:
		return get_environment()[name]
	if name.startswith("_"):
		raise AttributeError(name)
	raise AttributeError(f"module 'elyx' has no attribute {name!r}")


__all__ = tuple(sorted(_PUBLIC | {"assets", "metainfo", "refmap", "settings", "strings"}))
