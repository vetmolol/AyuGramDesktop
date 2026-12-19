"""Per-plugin local module importer for Elyx and single-file plugins."""

from __future__ import annotations

import builtins
import importlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from importlib.machinery import SourcelessFileLoader


def _attribute_data(value):
	if isinstance(value, dict):
		from elyxcore import LazyDict
		return LazyDict({key: _attribute_data(item)
			for key, item in value.items()})
	if isinstance(value, list):
		return [_attribute_data(item) for item in value]
	if isinstance(value, tuple):
		return tuple(_attribute_data(item) for item in value)
	return value


class _PluginDataModule(ModuleType):
	def __getitem__(self, key):
		return self.__data__[key]

	def get(self, key, default=None):
		return self.__data__.get(key, default)

	def __getattr__(self, name):
		if name.startswith("_"):
			raise AttributeError(name)
		try:
			return self.__data__[name]
		except KeyError as error:
			raise AttributeError(name) from error


class PluginLocalImporter:
	"""Resolve unqualified local imports below a plugin's private package."""

	def __init__(self, root, package_name, search_roots=None):
		self.root = Path(root).resolve()
		self.search_roots = tuple(dict.fromkeys(
			Path(item).resolve() for item in (search_roots or (root,))))
		self.package_name = str(package_name)
		self._original_import = builtins.__import__
		self.builtins = dict(vars(builtins))
		self.builtins["__import__"] = self.import_module

	def _local_path(self, name):
		if not isinstance(name, str) or not name:
			return None
		parts = name.split(".")
		if any(not part.isidentifier() for part in parts):
			return None
		for root in self.search_roots:
			base = root.joinpath(*parts)
			for filename in ("__init__.py", "__init__.pyc"):
				candidate = base / filename
				if candidate.is_file():
					return candidate, True
			for suffix in (".py", ".pyc", ".json", ".yaml", ".yml", ".txt"):
				candidate = base.with_suffix(suffix)
				if candidate.is_file():
					return candidate, False
			if base.is_dir():
				return base, True
		return None

	def _module_name(self, local_name):
		return self.package_name + ("." + local_name if local_name else "")

	def _load(self, local_name):
		fullname = self._module_name(local_name)
		loaded = sys.modules.get(fullname)
		if loaded is not None:
			return loaded
		found = self._local_path(local_name)
		if found is None:
			return None
		parent_local, separator, _child_name = local_name.rpartition(".")
		if separator:
			parent = self._load(parent_local)
			if parent is None or not hasattr(parent, "__path__"):
				return None
		path, is_package = found
		resolved_path = path.resolve()
		if not any(resolved_path.is_relative_to(root)
				for root in self.search_roots):
			return None
		if path.is_dir():
			module = ModuleType(fullname)
			module.__package__ = fullname
			module.__path__ = [str(path)]
			module.__file__ = None
			module.__builtins__ = self.builtins
			sys.modules[fullname] = module
			self._attach(fullname, module)
			return module
		if path.suffix.lower() in {".json", ".yaml", ".yml", ".txt"}:
			module = _PluginDataModule(fullname)
			module.__file__ = str(path)
			module.__package__ = fullname.rpartition(".")[0]
			module.__builtins__ = self.builtins
			if path.suffix.lower() == ".txt":
				data = {"content": path.read_text(encoding="utf-8-sig")}
			else:
				content = path.read_bytes()
				if path.suffix.lower() == ".json":
					data = json.loads(content.decode("utf-8-sig"))
				else:
					from metadata import _parse_elyx_data
					data = _parse_elyx_data(content, path.name)
			if not isinstance(data, dict):
				data = {"content": data}
			from elyxcore import LazyDict
			module.__data__ = LazyDict({key: _attribute_data(value)
				for key, value in data.items()})
			module.__all__ = [key for key in module.__data__
				if isinstance(key, str) and key.isidentifier()
				and not key.startswith("_")]
			for key in module.__all__:
				setattr(module, key, module.__data__[key])
			sys.modules[fullname] = module
			self._attach(fullname, module)
			return module
		search_locations = [str(path.parent)] if is_package else None
		if path.suffix.lower() == ".pyc":
			from metadata import _pyc_code
			_pyc_code(path.read_bytes(), str(path))
			loader = SourcelessFileLoader(fullname, str(path))
			spec = importlib.util.spec_from_file_location(fullname, path,
				loader=loader, submodule_search_locations=search_locations)
		else:
			spec = importlib.util.spec_from_file_location(
				fullname, path, submodule_search_locations=search_locations)
		if spec is None or spec.loader is None:
			return None
		module = importlib.util.module_from_spec(spec)
		module.__builtins__ = self.builtins
		sys.modules[fullname] = module
		self._attach(fullname, module)
		try:
			spec.loader.exec_module(module)
		except BaseException:
			self._detach(fullname)
			sys.modules.pop(fullname, None)
			raise
		# Some Elyx plugins bundle their own package directory but intentionally
		# leave its __init__.py empty while importing SDK types from that package
		# (for example Packit: ``from ui.settings import Header``). Keep the
		# plugin's package/submodules private, and fill only missing public names
		# from the desktop SDK facade with the same import path.
		if is_package and local_name == "ui.settings":
			try:
				host_module = self._original_import("ui.settings", {}, {},
					("*",), 0)
			except ImportError:
				host_module = None
			if host_module is not None:
				for name, value in vars(host_module).items():
					if not name.startswith("_") and not hasattr(module, name):
						setattr(module, name, value)
		return module

	def _attach(self, fullname, module):
		parent_name, separator, child_name = fullname.rpartition(".")
		if separator and parent_name in sys.modules:
			setattr(sys.modules[parent_name], child_name, module)

	def _detach(self, fullname):
		parent_name, separator, child_name = fullname.rpartition(".")
		if separator and parent_name in sys.modules:
			parent = sys.modules[parent_name]
			if getattr(parent, child_name, None) is sys.modules.get(fullname):
				delattr(parent, child_name)

	def _local_import(self, name, globals_dict, fromlist, level):
		package = (globals_dict or {}).get("__package__") or ""
		if level:
			if package != self.package_name and not package.startswith(
					self.package_name + "."):
				return None
			try:
				fullname = importlib.util.resolve_name("." * level + name, package)
			except (ImportError, ValueError):
				return None
			if fullname == self.package_name:
				local_name = ""
			elif fullname.startswith(self.package_name + "."):
				local_name = fullname[len(self.package_name) + 1:]
			else:
				return None
		elif name == self.package_name or name.startswith(self.package_name + "."):
			local_name = name[len(self.package_name):].lstrip(".")
		else:
			local_name = name
			# An absolute import can name a plugin-local package. Prefer that
			# package only when it exists in the plugin search roots, otherwise
			# allow the host SDK import to resolve normally.
			if local_name and self._local_path(local_name) is None:
				return None
		if not local_name and not fromlist:
			return None
		module = self._load(local_name)
		if module is None:
			return None
		for item in fromlist or ():
			if item == "*" or hasattr(module, item):
				continue
			child = item if not local_name else local_name + "." + item
			self._load(child)
		if fromlist:
			return module
		first = local_name.split(".", 1)[0]
		return self._load(first)

	def import_module(self, name, globals=None, locals=None, fromlist=(), level=0):
		module = self._local_import(name, globals, fromlist, level)
		if module is not None:
			return module
		module = self._original_import(name, globals, locals, fromlist, level)
		if name == "dev_server":
			from dev_server_transport import install
			install(sys.modules.get(name, module))
		return module
