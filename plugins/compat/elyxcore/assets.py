# This compatibility layer is derived from the exteraGram plugin SDK.
# Copyright @exteraGram, 2022-2026. Licensed under GPL-3.0-or-later with the
# additional terms in exteraGram's ADDITIONAL_TERMS.md.
"""Filesystem-backed Elyx assets and raster adapters for Desktop plugins."""

from __future__ import annotations

import json
import os
import string
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


_MAX_BITMAP_EDGE = 4096
_MAX_BITMAP_PIXELS = 16_777_216
_MAX_REMOTE_ASSET_BYTES = 20 * 1024 * 1024
_REMOTE_ASSET_TIMEOUT_SECONDS = 15


class DesktopBitmapDrawable:
	"""Raster bitmap facade for Elyx code that reads drawable dimensions."""

	def __init__(self, bitmap):
		self._bitmap = bitmap
		self._bounds = (0, 0, bitmap.getWidth(), bitmap.getHeight())
		self._alpha = 255

	def getBitmap(self):
		return self._bitmap

	def getIntrinsicWidth(self):
		return self._bitmap.getWidth()

	def getIntrinsicHeight(self):
		return self._bitmap.getHeight()

	def getBounds(self):
		return self._bounds

	def setBounds(self, left, top=None, right=None, bottom=None):
		if top is None and right is None and bottom is None:
			try:
				left, top, right, bottom = left
			except (TypeError, ValueError):
				raise TypeError("bounds must be a four-item sequence") from None
		values = (left, top, right, bottom)
		if any(isinstance(value, bool) or not isinstance(value, int)
				for value in values):
			raise TypeError("bounds must contain integers")
		if right < left or bottom < top:
			raise ValueError("bounds right and bottom must not precede left and top")
		self._bounds = values

	def setAlpha(self, alpha):
		if isinstance(alpha, bool) or not isinstance(alpha, int):
			raise TypeError("alpha must be an integer")
		if not 0 <= alpha <= 255:
			raise ValueError("alpha must be in range 0..255")
		self._alpha = alpha

	def getAlpha(self):
		return self._alpha

	def draw(self, *_args, **_kwargs):
		raise NotImplementedError(
			"Android Canvas drawing is unavailable on AyuGram Desktop")


def normalize_name(name):
	return "".join(char if char in string.ascii_letters + string.digits else "_"
		for char in name)


class AssetNotFoundException(FileNotFoundError):
	pass


class AssetsDirNotFoundException(FileNotFoundError):
	pass


def load_data_file(path):
	path = Path(path)
	text = path.read_text(encoding="utf-8-sig")
	if path.suffix.lower() == ".json":
		return json.loads(text)
	if path.suffix.lower() in {".yaml", ".yml"}:
		try:
			import yaml
			return yaml.safe_load(text)
		except ImportError:
			from metadata import _parse_elyx_data
			return _parse_elyx_data(text.encode("utf-8"), path.name)
	return {}


class Asset:
	def __init__(self, dir_path, filename, name, plugin_id=None):
		self.dir_path = Path(dir_path)
		self.filename = str(filename)
		self.name = normalize_name(str(name))
		self.plugin_id = plugin_id
		self.ext = Path(self.filename).suffix.lstrip(".")
		if not self.dir_path.is_dir():
			raise AssetsDirNotFoundException(str(self.dir_path))
		if not self.path.is_file():
			raise AssetNotFoundException(
				f'Asset "{name}" not found in directory {self.dir_path}')

	@classmethod
	def from_path(cls, path, plugin_id=None):
		path = Path(path)
		if not path.is_file():
			raise FileNotFoundError(path)
		return cls(path.parent, path.name, path.stem, plugin_id)

	@classmethod
	def temp_asset_from_url(cls, url, filename):
		if not isinstance(url, str) or not url or len(url) > 2048:
			raise ValueError("url must be a non-empty URL of at most 2048 characters")
		if not isinstance(filename, str) or not filename or len(filename) > 255 \
				or filename in {".", ".."} \
				or Path(filename).name != filename \
				or "/" in filename or "\\" in filename or ":" in filename \
				or any(ord(char) < 32 for char in filename) \
				or filename.endswith((".", " ")):
			raise ValueError("filename must be a simple file name")
		plugin_id = _active_plugin_id()
		parts = urlsplit(url)
		if parts.scheme.lower() not in {"http", "https"} \
				or not parts.hostname or parts.username is not None \
				or parts.password is not None:
			raise ValueError("url must use HTTP or HTTPS without embedded credentials")
		request = Request(url, headers={"User-Agent": "AyuGram Elyx asset"})
		try:
			response = _SafeRedirectHandler().open(
				request, timeout=_REMOTE_ASSET_TIMEOUT_SECONDS)
		except HTTPError as error:
			if error.code in {301, 302, 303, 307, 308}:
				error.close()
				raise ValueError("unsafe Elyx asset redirect") from error
			raise
		with response:
			final = urlsplit(response.geturl())
			if final.scheme.lower() not in {"http", "https"} \
					or not final.hostname or final.username is not None \
					or final.password is not None:
				raise ValueError("redirect target must use HTTP or HTTPS without credentials")
			length = response.headers.get("Content-Length")
			if length is not None:
				try:
					declared_length = int(length)
				except ValueError:
					# Invalid content lengths are ignored; streaming remains bounded.
					pass
				else:
					if declared_length < 0:
						raise ValueError("invalid remote Elyx asset Content-Length")
					if declared_length > _MAX_REMOTE_ASSET_BYTES:
						raise ValueError("remote Elyx asset exceeds the 20 MiB limit")
			from file_utils import get_cache_dir
			directory = Path(get_cache_dir()) / "elyx_assets" / plugin_id
			directory.mkdir(parents=True, exist_ok=True)
			target = directory / filename
			descriptor, temporary = tempfile.mkstemp(
				prefix=".elyx-", suffix=".tmp", dir=directory)
			try:
				total = 0
				with os.fdopen(descriptor, "wb") as output:
					while True:
						chunk = response.read(64 * 1024)
						if not chunk:
							break
						total += len(chunk)
						if total > _MAX_REMOTE_ASSET_BYTES:
							raise ValueError("remote Elyx asset exceeds the 20 MiB limit")
						output.write(chunk)
					output.flush()
					os.fsync(output.fileno())
				os.replace(temporary, target)
			finally:
				if os.path.exists(temporary):
					os.unlink(temporary)
		return cls.from_path(target, plugin_id)

	@property
	def path(self):
		return self.dir_path / self.filename

	@property
	def path_str(self):
		return str(self.path)

	@property
	def java_file(self):
		from android_telegram import _DesktopFile
		return _DesktopFile(self.path_str)

	def content_bytes(self):
		return self.path.read_bytes()

	def content_string(self):
		return self.path.read_text(encoding="utf-8")

	def content_json(self):
		return load_data_file(self.path)

	content_yaml = content_json

	def content(self):
		if self.ext.lower() in {"json", "yaml", "yml"}:
			return load_data_file(self.path)
		try:
			return self.content_string()
		except UnicodeDecodeError:
			return self.content_bytes()

	def to_image_location(self):
		from android_telegram import _DesktopImageLocation
		return _DesktopImageLocation.getForPath(self.path_str)

	def to_bitmap_drawable(self, width=None, height=None):
		from PIL import Image
		from android_telegram import _DesktopBitmap

		if width is not None and (isinstance(width, bool)
				or not isinstance(width, int) or not 1 <= width <= _MAX_BITMAP_EDGE):
			raise ValueError(f"width must be an integer in 1..{_MAX_BITMAP_EDGE}")
		if height is not None and (isinstance(height, bool)
				or not isinstance(height, int) or not 1 <= height <= _MAX_BITMAP_EDGE):
			raise ValueError(f"height must be an integer in 1..{_MAX_BITMAP_EDGE}")
		with Image.open(self.path) as source:
			if source.width * source.height > _MAX_BITMAP_PIXELS:
				raise ValueError("Asset image exceeds the Desktop pixel limit")
			source.load()
			image = source.convert("RGBA")
		if width is not None or height is not None:
			old_width, old_height = image.size
			if width is None:
				width = max(1, round(old_width * height / old_height))
			elif height is None:
				height = max(1, round(old_height * width / old_width))
			if width * height > _MAX_BITMAP_PIXELS:
				image.close()
				raise ValueError("Requested bitmap exceeds the Desktop pixel limit")
			resized = image.resize((width, height), Image.Resampling.LANCZOS)
			image.close()
			image = resized
		return DesktopBitmapDrawable(_DesktopBitmap(image))

	def to_drawable(self):
		return self.to_bitmap_drawable()

	def _no_desktop_vector(self, *_args, **_kwargs):
		raise NotImplementedError(
			"Elyx SVG and Lottie rendering is unavailable on AyuGram Desktop")

	to_lottie_drawable = _no_desktop_vector
	to_svg_drawable = _no_desktop_vector
	to_svg_thumb = _no_desktop_vector
	to_svg_bitmap = _no_desktop_vector

	def __repr__(self):
		return f"<Elyx.Asset name={self.name} path={self.path_str}>"


class Assets:
	def __init__(self, dir_path, plugin_id=None):
		self.dir_path = Path(dir_path)
		self.plugin_id = plugin_id
		if not self.dir_path.is_dir():
			raise AssetsDirNotFoundException(str(self.dir_path))
		self.files = {entry.name: entry for entry in self.dir_path.iterdir()}
		self.names = {normalize_name(Path(name).stem): name for name in self.files}

	@property
	def parent(self):
		return Assets(self.dir_path.parent, self.plugin_id)

	def get(self, name):
		if not isinstance(name, str) or not name:
			raise ValueError("Asset name must be a non-empty string")
		if "/" in name or "\\" in name:
			first, remainder = name.replace("\\", "/").split("/", 1)
			return self.get(first).get(remainder)
		actual = name if name in self.files else self.names.get(name)
		if actual is None:
			raise AssetNotFoundException(
				f'Asset "{name}" not found in directory {self.dir_path}')
		path = self.dir_path / actual
		return Assets(path, self.plugin_id) if path.is_dir() else Asset(
			self.dir_path, actual, Path(actual).stem, self.plugin_id)

	def __getitem__(self, name):
		return self.get(name)

	def __getattr__(self, name):
		if name.startswith("_"):
			raise AttributeError(name)
		return self.get(name)

	def __contains__(self, name):
		return name in self.files or name in self.names

	def __iter__(self):
		return iter(self.files)

	def __len__(self):
		return len(self.files)


def _active_plugin_id():
	from elyx import get_environment
	environment = get_environment()
	plugin_id = environment.get("_plugin_id")
	if not isinstance(plugin_id, str) or not plugin_id:
		raise RuntimeError("temporary Elyx assets require an active Elyx plugin")
	return plugin_id


class _SafeRedirectHandler(HTTPRedirectHandler):
	max_redirections = 5
	max_repeats = 3

	def redirect_request(self, request, response, code, message, headers, new_url):
		parts = urlsplit(new_url)
		if parts.scheme.lower() not in {"http", "https"} \
				or not parts.hostname or parts.username is not None \
				or parts.password is not None:
			raise ValueError("redirect target must use HTTP or HTTPS without credentials")
		if urlsplit(request.full_url).scheme.lower() == "https" \
				and parts.scheme.lower() != "https":
			raise ValueError("HTTPS Elyx asset redirects may not downgrade to HTTP")
		return super().redirect_request(
			request, response, code, message, headers, new_url)

	def open(self, request, timeout):
		return build_opener(self).open(request, timeout=timeout)
