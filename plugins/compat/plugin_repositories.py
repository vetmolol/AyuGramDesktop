"""Verified exteraGram Git repository catalog support for Desktop plugins."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.error import URLError
from urllib.request import Request, urlopen

from metadata import inspect_source

MAX_INDEX_BYTES = 1 * 1024 * 1024
MAX_PLUGIN_BYTES = 10 * 1024 * 1024
SUPPORTED_SCHEMA = 1
_HEX = re.compile(r"^[0-9a-f]{64}$")
_VERSION = re.compile(r"^\s*\d+(?:\.\d+)*")


def _plugin_suffix(url: str) -> str:
	path = urlparse(url).path.casefold()
	for suffix in (".elyx.zip", ".eaf.zip", ".elyx", ".eaf", ".plugin", ".py"):
		if path.endswith(suffix):
			return suffix
	return ".plugin"


def _https_url(value: str) -> str:
	if not isinstance(value, str) or not value:
		raise TypeError("repository URL must be a non-empty string")
	parsed = urlparse(value)
	if parsed.scheme != "https" or not parsed.netloc:
		raise ValueError("plugin repositories require an HTTPS URL")
	return value


def resolve_index_url(repository_url: str) -> str:
	"""Resolve a repository or direct index URL to ``extera-plugins.json``."""
	url = _https_url(repository_url).rstrip("/")
	parsed = urlparse(url)
	parts = [part for part in parsed.path.split("/") if part]
	if parsed.netloc.casefold() == "github.com" and len(parts) >= 2:
		owner, repo = parts[:2]
		if len(parts) == 2:
			return f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/extera-plugins.json"
		if len(parts) >= 4 and parts[2] == "tree":
			ref = parts[3]
			if "/" in ref:
				raise ValueError("GitHub repository refs containing '/' need a direct raw URL")
			directory = "/".join(parts[4:])
			name = f"{directory}/extera-plugins.json" if directory else "extera-plugins.json"
			return f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{name}"
	if parsed.path.casefold().endswith(".json"):
		return url
	return urljoin(url + "/", "extera-plugins.json")


def _github_mirror_index_url(repository_url: str) -> str | None:
	parsed = urlparse(_https_url(repository_url))
	if parsed.netloc.casefold() != "github.com":
		return None
	parts = [part for part in parsed.path.split("/") if part]
	if len(parts) < 4 or parts[2] != "tree":
		return None
	owner, repo, _, ref, *directory = parts
	if not ref:
		return None
	path = "/".join((*directory, "extera-plugins.json"))
	return f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{ref}/{path}"


def _read_https(url: str, limit: int) -> bytes:
	request = Request(_https_url(url), headers={"User-Agent": "AyuGramDesktop-plugin-catalog/1"})
	with urlopen(request, timeout=20) as response:
		length = response.headers.get("Content-Length")
		if length is not None and int(length) > limit:
			raise ValueError("remote plugin resource exceeds its size limit")
		data = response.read(limit + 1)
	if len(data) > limit:
		raise ValueError("remote plugin resource exceeds its size limit")
	return data


def version_key(version: str) -> tuple[int, ...]:
	if not isinstance(version, str) or not version:
		raise ValueError("plugin version must be a non-empty string")
	match = _VERSION.match(version)
	if match is None:
		raise ValueError("plugin version must start with a numeric component")
	parts = [int(item) for item in match.group(0).strip().split(".")]
	while len(parts) > 1 and parts[-1] == 0:
		parts.pop()
	return tuple(parts)


@dataclass(frozen=True)
class RepositoryPlugin:
	data: dict

	@property
	def plugin_id(self): return self.data["id"]
	@property
	def version(self): return self.data["version"]


class RepositoryIndex:
	_cache = {}
	CACHE_SECONDS = 600
	def __init__(self, source_url: str, data: dict):
		self.source_url = resolve_index_url(source_url)
		if not isinstance(data, dict) or data.get("schema") != SUPPORTED_SCHEMA:
			raise ValueError("unsupported exteraGram repository schema")
		if not isinstance(data.get("name"), str) or not data["name"]:
			raise ValueError("repository name is required")
		plugins = data.get("plugins")
		if not isinstance(plugins, list):
			raise ValueError("repository plugins must be a list")
		seen = set()
		validated = []
		for item in plugins:
			if not isinstance(item, dict):
				raise ValueError("repository plugin entry must be an object")
			for key in ("id", "name", "version", "file", "sha256", "size"):
				if key not in item:
					raise ValueError(f"repository plugin entry lacks {key}")
			plugin_id = item["id"]
			if not isinstance(plugin_id, str) or not re.fullmatch(
				 r"[A-Za-z0-9][A-Za-z0-9._-]{1,127}", plugin_id):
				raise ValueError("repository plugin ID is invalid")
			if plugin_id in seen:
				raise ValueError(f"duplicate repository plugin ID: {plugin_id}")
			seen.add(plugin_id)
			if not isinstance(item["file"], str) or not item["file"]:
				raise ValueError("repository plugin file is invalid")
			if not isinstance(item["size"], int) or isinstance(item["size"], bool) \
				or not 0 < item["size"] <= MAX_PLUGIN_BYTES:
				raise ValueError("repository plugin size is invalid")
			if not isinstance(item["sha256"], str) or not _HEX.fullmatch(item["sha256"]):
				raise ValueError("repository plugin SHA-256 is invalid")
			version_key(item["version"])
			validated.append(RepositoryPlugin(dict(item)))
		self.data = dict(data)
		self.plugins = tuple(validated)

	@classmethod
	def load(cls, repository_url: str, *, force=False) -> "RepositoryIndex":
		index_url = resolve_index_url(repository_url)
		cache_key = index_url
		cached = cls._cache.get(cache_key)
		if not force and cached is not None and time.monotonic() - cached[0] < cls.CACHE_SECONDS:
			return cached[1]
		try:
			contents = _read_https(index_url, MAX_INDEX_BYTES)
		except (URLError, TimeoutError, OSError):
			mirror_url = _github_mirror_index_url(repository_url)
			if mirror_url is None:
				raise
			contents = _read_https(mirror_url, MAX_INDEX_BYTES)
			index_url = mirror_url
		data = json.loads(contents.decode("utf-8"))
		result = cls(index_url, data)
		cls._cache[cache_key] = (time.monotonic(), result)
		return result

	@classmethod
	def refresh(cls, repository_url: str) -> "RepositoryIndex":
		return cls.load(repository_url, force=True)

	def plugin(self, plugin_id: str) -> RepositoryPlugin | None:
		return next((item for item in self.plugins if item.plugin_id == plugin_id), None)

	def updates_for(self, registry) -> tuple[RepositoryPlugin, ...]:
		"""Return catalog entries newer than the registered plugin versions."""
		entries = getattr(registry, "entries", {}) if registry is not None else {}
		result = []
		for plugin in self.plugins:
			current = entries.get(plugin.plugin_id, {})
			current_version = (current.get("metadata") or {}).get("version")
			if current_version is None:
				result.append(plugin)
				continue
			try:
				is_newer = version_key(plugin.version) > version_key(current_version)
			except (TypeError, ValueError):
				# A malformed installed version should be recoverable through the
				# verified catalog entry instead of breaking the update list.
				is_newer = True
			if is_newer:
				result.append(plugin)
		return tuple(result)

	def plugin_url(self, plugin: RepositoryPlugin) -> str:
		return _https_url(urljoin(self.source_url, plugin.data["file"]))

	def download_verified(self, plugin: RepositoryPlugin) -> bytes:
		data = _read_https(self.plugin_url(plugin), plugin.data["size"])
		if len(data) != plugin.data["size"]:
			raise ValueError("downloaded plugin size does not match repository index")
		if hashlib.sha256(data).hexdigest() != plugin.data["sha256"]:
			raise ValueError("downloaded plugin SHA-256 does not match repository index")
		with tempfile.NamedTemporaryFile(suffix=_plugin_suffix(self.plugin_url(plugin)),
				delete=False) as temporary:
			temporary_path = Path(temporary.name)
		try:
			temporary_path.write_bytes(data)
			inspection = inspect_source(temporary_path)
		finally:
			temporary_path.unlink(missing_ok=True)
		if inspection.metadata.get("id") != plugin.plugin_id \
			or inspection.metadata.get("version") != plugin.version:
			raise ValueError("downloaded plugin metadata does not match repository index")
		return data

	def install(self, plugin: RepositoryPlugin, registry, runtime, *, enable=True):
		"""Download, register, and optionally enable one verified plugin."""
		if registry is None or runtime is None:
			raise ValueError("plugin registry and runtime are required")
		data = self.download_verified(plugin)
		from file_utils import get_plugins_dir
		plugin_dir = Path(get_plugins_dir()).resolve()
		plugin_dir.mkdir(parents=True, exist_ok=True)
		previous = registry.entries.get(plugin.plugin_id)
		was_loaded = runtime.is_loaded(plugin.plugin_id)
		if previous and previous.get("sha256") == hashlib.sha256(data).hexdigest():
			if enable and not was_loaded:
				registry.enable(plugin.plugin_id, runtime)
			return Path(previous["path"])
		suffix = _plugin_suffix(self.plugin_url(plugin))
		name = plugin.plugin_id + suffix
		if previous or (plugin_dir / name).exists():
			name = f"{plugin.plugin_id}-{uuid.uuid4().hex}{suffix}"
		target = plugin_dir / name
		descriptor, temporary_name = tempfile.mkstemp(
			prefix="." + plugin.plugin_id + ".", suffix=".download",
			dir=plugin_dir)
		os.close(descriptor)
		temporary = Path(temporary_name)
		registered = False
		try:
			temporary.write_bytes(data)
			os.replace(temporary, target)
			if was_loaded:
				registry.disable(plugin.plugin_id, runtime)
			if previous:
				registry.update(target)
			else:
				registry.register(target)
			registered = True
			if enable:
				try:
					registry.enable(plugin.plugin_id, runtime)
				except BaseException:
					updated_entry = registry.entries[plugin.plugin_id]
					if previous:
						registry.entries[plugin.plugin_id] = previous
					else:
						registry.entries.pop(plugin.plugin_id, None)
					try:
						registry.save()
					except BaseException:
						registry.entries[plugin.plugin_id] = updated_entry
						raise
					registered = False
					target.unlink(missing_ok=True)
					if was_loaded and previous and not runtime.is_loaded(plugin.plugin_id):
						registry.enable(plugin.plugin_id, runtime)
					raise
			old_path = Path(previous["path"]).resolve() if previous else None
			if old_path and old_path.parent == plugin_dir and old_path != target:
				old_path.unlink(missing_ok=True)
			return target
		except BaseException:
			if not registered:
				target.unlink(missing_ok=True)
				if was_loaded and previous and not runtime.is_loaded(plugin.plugin_id):
					try:
						registry.enable(plugin.plugin_id, runtime)
					except Exception:
						pass
			raise
		finally:
			temporary.unlink(missing_ok=True)
