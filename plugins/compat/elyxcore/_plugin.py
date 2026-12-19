"""Portable metadata and archive API compatible with exteraGram ElyxPlugin."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile


class ArchiveEncryptionError(Exception):
	"""Raised when an Elyx archive cannot be read with the supplied password."""


class SecurityError(Exception):
	"""Raised for unsafe paths inside bundled Elyx assets or wheels."""


class ValidationError(Exception):
	"""Raised when an Elyx archive or project has an invalid structure."""


class InvalidPluginError(Exception):
	"""Raised when an Elyx plugin cannot be loaded."""

	@classmethod
	def plugin_class_not_found(cls, main_file_path):
		return cls(f"Could not find a class inheriting from BasePlugin in {main_file_path}.")


class RequiredPlugin(Exception):
	def __init__(self, plugin_id, required_version=None, link_to_download=None,
			current_version=None):
		self.plugin_id = plugin_id
		self.required_version = required_version
		self.link_to_download = link_to_download
		self.current_version = current_version
		super().__init__(f"Plugin {plugin_id} is required.")


class ElyxPlugin:
	"""Read and validate the portable, non Android portion of an Elyx plugin."""

	instances = {}
	instances_by_id = {}

	class Structure(SimpleNamespace):
		pass

	def __new__(cls, dir_path=None, plzip=None, pwd=None, raise_errors=True):
		if not dir_path and not plzip:
			raise ValueError("Either dir_path or plzip must be provided")
		key = str(Path(dir_path).absolute()) if dir_path else str(
			getattr(plzip, "filename", ""))
		if not key:
			return super().__new__(cls)
		return cls.instances.setdefault(key, super().__new__(cls))

	@classmethod
	def from_archive(cls, plzip):
		return cls(plzip=plzip)

	@classmethod
	def is_plugin_dir(cls, dir_path):
		path = Path(dir_path)
		return any((path / name).is_file() for name in (
			"refmap.yaml", "refmap.yml", "refmap.json",
			"metainfo.yaml", "metainfo.yml", "metainfo.json"))

	@classmethod
	def read_metainfo(cls, plzip):
		plugin = cls(plzip=plzip, raise_errors=True)
		return plugin.get_metainfo(with_defaults=False), plugin.get_strings()

	def __init__(self, dir_path=None, plzip=None, pwd=None, raise_errors=True):
		self.dir_path = str(dir_path) if dir_path else None
		self.plzip = plzip
		self.is_archive = plzip is not None
		self.file_path = (str(Path(dir_path).resolve()) if dir_path else
			getattr(plzip, "filename", None))
		self.id = (Path(dir_path).name if dir_path else
			Path(getattr(plzip, "filename", "elyx-plugin")).name)
		self.raise_errors = bool(raise_errors)
		self.instance = None
		self.plugin_class = None
		self.errors = []
		self.__inspection = None
		self.__refmap = None
		self.__metainfo = None
		self.__strings = None
		self.__structure = None
		if self.is_archive and pwd:
			plzip.setpassword(pwd.encode() if isinstance(pwd, str) else pwd)
		self.init()

	def init(self):
		from metadata import inspect_source
		path = self.file_path
		if not path:
			raise ValueError("Elyx archive must have a filesystem path")
		self.errors = []
		self.__inspection = inspect_source(Path(path))
		self.__metainfo = dict(self.__inspection.metadata)
		self.__refmap = self._read_refmap()
		self.__strings = self._read_strings()
		assets = self.__refmap.get("assets", "")
		if not assets:
			if self.is_archive:
				assets = "assets" if any(
					name.startswith("assets/")
					for name in self.plzip.namelist()) else ""
			elif (Path(self.dir_path) / "assets").is_dir():
				assets = "assets"
		self.__structure = self.Structure(
			refmap=dict(self.__refmap), metainfo=dict(self.__metainfo),
			assets=assets, strings=self.__strings,
			main_file_path=self.__inspection.main_file or "",
			wheels_path=self.__refmap.get("wheels", ""),
			validation_result=self.__inspection)
		self.validate()
		if not self.is_archive and self.__metainfo.get("id"):
			self.instances_by_id[self.__metainfo["id"]] = self
		return self.__structure

	def load_structure(self):
		"""Reload project metadata and validate its declared file layout."""
		return self.init()

	def validate(self, files=None):
		"""Validate the main module and declared Elyx asset directories."""
		from metadata import _safe_member
		structure = self.__structure
		if structure is None:
			self.init()
			structure = self.__structure
		if files is None:
			if self.is_archive:
				available = set(self.plzip.namelist())
			else:
				root = Path(self.dir_path)
				available = {item.relative_to(root).as_posix()
					for item in root.rglob("*") if item.is_file()}
		else:
			available = set(files)

		def exists(path, directory=False):
			try:
				path = _safe_member(path)
			except (TypeError, ValueError):
				return False
			if self.is_archive:
				return (path in available if not directory else
					any(name.startswith(path.rstrip("/") + "/")
						for name in available))
			base = Path(self.dir_path).resolve()
			target = (base / Path(path)).resolve()
			if not target.is_relative_to(base):
				return False
			return target.is_dir() if directory else target.is_file()

		problems = []
		if not structure.metainfo:
			problems.append("Elyx metainfo not found or empty")
		if not structure.main_file_path or not exists(structure.main_file_path):
			problems.append(
				f'Elyx main file not found: "{structure.main_file_path}"')
		for key, declared in (("assets", structure.assets),
				("strings", self.__refmap.get("strings")),
				("wheels", structure.wheels_path)):
			if key not in self.__refmap:
				continue
			if not isinstance(declared, str) or not declared:
				problems.append(f'Elyx {key} path must be a non-empty string')
			elif not (exists(declared, directory=True)
					or key == "strings" and exists(declared)):
				problems.append(f'Elyx {key} directory not found: "{declared}"')
		for message in problems:
			error = ValidationError(message)
			if self.raise_errors:
				raise error
			self.errors.append((error, message))
		return not problems

	@property
	def structure(self):
		return self.__structure

	@property
	def validation_result(self):
		return self.__inspection

	def get_refmap(self, files=None):
		if self.__refmap is None:
			self.__refmap = self._read_refmap()
		return dict(self.__refmap)

	def _read_refmap(self):
		from metadata import _parse_elyx_data
		candidates = ("refmap.yaml", "refmap.yml", "refmap.json")
		if self.is_archive:
			names = set(self.plzip.namelist())
			for name in candidates:
				if name in names:
					return _parse_elyx_data(self.plzip.read(name), name)
		else:
			for name in candidates:
				path = Path(self.dir_path) / name
				if path.is_file():
					return _parse_elyx_data(path.read_bytes(), name)
		return {}

	def get_metainfo(self, files=None, with_defaults=True):
		if self.__metainfo is None:
			self.init()
		result = dict(self.__metainfo)
		if with_defaults:
			defaults = {"description": "Description not provided", "version": "1.0.0",
				"icon": "", "author": "Unknown author", "min_version": "",
				"app_version": "", "sdk_version": "", "requires": {},
				"requirements": []}
			defaults.update(result)
			result = defaults
		return result

	def _read_strings(self, files=None):
		from metadata import _parse_elyx_data, _safe_member
		path = self.__refmap.get("strings") if self.__refmap else None
		result = {}
		if self.is_archive:
			if not isinstance(path, str) or not path:
				return result
			base = _safe_member(path).rstrip("/")
			for name in self.plzip.namelist():
				if not name.startswith(base + "/") or name.endswith("/"):
					continue
				filename = name.rsplit("/", 1)[-1]
				if "." not in filename or filename.rsplit(".", 1)[1].lower() not in {"json", "yaml", "yml"}:
					continue
				locale = filename.rsplit(".", 1)[0].rsplit("_", 1)[-1]
				if locale == filename.rsplit(".", 1)[0]:
					locale = "en"
				result.setdefault(locale, {}).update(_parse_elyx_data(
					self.plzip.read(name), name))
			return result

		root = Path(self.dir_path).resolve()
		def read_file(item, language="en"):
			if item.suffix.lower() not in {".json", ".yaml", ".yml"}:
				return
			if item.stat().st_size > 1024 * 1024:
				raise ValueError(f"Elyx strings file is too large: {item.name}")
			result.setdefault(language, {}).update(
				_parse_elyx_data(item.read_bytes(), item.name))

		def read_folder(folder):
			for item in sorted(folder.iterdir()):
				if item.is_symlink():
					raise ValueError(f"Elyx strings contain a symbolic link: {item}")
				if item.is_file():
					language = item.stem.rsplit("_", 1)[-1].lower() \
						if "_" in item.stem else "en"
					read_file(item, language)

		if isinstance(path, str) and path:
			base = _safe_member(path)
			candidate = (root / Path(base)).resolve()
			if not candidate.is_relative_to(root):
				raise ValueError(f"Unsafe Elyx strings path: {path!r}")
			if candidate.is_file():
				read_file(candidate)
			elif candidate.is_dir():
				read_folder(candidate)
		else:
			for name in ("strings.yaml", "strings.yml", "strings.json"):
				candidate = root / name
				if candidate.is_file():
					read_file(candidate)
					return result
			folder = root / "strings"
			if folder.is_dir():
				read_folder(folder)
		return result

	def get_strings(self, files=None):
		if self.__strings is None:
			self.__strings = self._read_strings(files)
		return {locale: dict(values) for locale, values in self.__strings.items()}

	def get_file_content(self, f=None, path=None):
		name = path if path is not None else getattr(f, "filename", None)
		if name is None and isinstance(f, (str, Path)):
			name = str(f)
		if not isinstance(name, str):
			raise ValueError("A file path or archive entry is required")
		from metadata import _safe_member
		name = _safe_member(name)
		try:
			if self.is_archive:
				return self.plzip.read(name).decode("utf-8")
				return ""
			return (Path(self.dir_path) / name).read_text(encoding="utf-8")
		except KeyError as error:
			raise ValueError(f"File {name} not found") from error

	def get_environment_vars(self):
		from elyxcore.settings import SettingsController
		from elyxcore.localization import Strings
		result = {"settings": SettingsController(self.id)}
		if self.__structure and self.__structure.assets and self.dir_path:
			from elyxcore.assets import Assets
			result["assets"] = Assets(
				Path(self.dir_path) / self.__structure.assets, self.id)
		if self.__refmap:
			result["refmap"] = self.get_refmap()
		if self.__metainfo:
			result["metainfo"] = self.get_metainfo()
		if self.__strings:
			result["strings"] = Strings(self.__strings)
		return result

	def get_validation_result(self):
		return self.validation_result

	def is_custom_icon(self):
		return bool(self.get_metainfo().get("icon"))

	def get_icon_path(self):
		icon = self.get_metainfo().get("icon")
		if not icon or self.is_archive:
			return None
		from metadata import _safe_member
		path = Path(self.dir_path) / _safe_member(icon)
		return str(path) if path.is_file() else None


def dlog(message):
	from elyxcore.localization import dlog as log
	return log(message)


__all__ = ("ArchiveEncryptionError", "SecurityError", "ValidationError",
	"InvalidPluginError", "RequiredPlugin", "ElyxPlugin", "dlog")
