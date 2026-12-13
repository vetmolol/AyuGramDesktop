# This compatibility layer is derived from the exteraGram plugin SDK.
# Copyright @exteraGram, 2022-2026. Licensed under GPL-3.0-or-later with the
# additional terms in exteraGram's ADDITIONAL_TERMS.md.
"""Filesystem-backed Elyx assets and raster adapters for Desktop plugins."""

from __future__ import annotations

import json
import string
from pathlib import Path


_MAX_BITMAP_EDGE = 4096
_MAX_BITMAP_PIXELS = 16_777_216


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
	def __init__(self, dir_path, filename, name):
		self.dir_path = Path(dir_path)
		self.filename = str(filename)
		self.name = normalize_name(str(name))
		self.ext = Path(self.filename).suffix.lstrip(".")
		if not self.dir_path.is_dir():
			raise AssetsDirNotFoundException(str(self.dir_path))
		if not self.path.is_file():
			raise AssetNotFoundException(
				f'Asset "{name}" not found in directory {self.dir_path}')

	@classmethod
	def from_path(cls, path):
		path = Path(path)
		if not path.is_file():
			raise FileNotFoundError(path)
		return cls(path.parent, path.name, path.stem)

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
	def __init__(self, dir_path):
		self.dir_path = Path(dir_path)
		if not self.dir_path.is_dir():
			raise AssetsDirNotFoundException(str(self.dir_path))
		self.files = {entry.name: entry for entry in self.dir_path.iterdir()}
		self.names = {normalize_name(Path(name).stem): name for name in self.files}

	@property
	def parent(self):
		return Assets(self.dir_path.parent)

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
		return Assets(path) if path.is_dir() else Asset(
			self.dir_path, actual, Path(actual).stem)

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
