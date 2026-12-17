# This compatibility layer is derived from the exteraGram plugin SDK.
# Copyright @exteraGram, 2022-2026. Licensed under GPL-3.0-or-later with the
# additional terms in exteraGram's ADDITIONAL_TERMS.md.
"""Filesystem-backed Elyx assets and raster adapters for Desktop plugins."""

from __future__ import annotations

import json
import base64
import math
import os
import string
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


_MAX_BITMAP_EDGE = 4096
_MAX_BITMAP_PIXELS = 16_777_216
_MAX_REMOTE_ASSET_BYTES = 20 * 1024 * 1024
_REMOTE_ASSET_TIMEOUT_SECONDS = 15
_MAX_SVG_SCALE = 16.0
_SVG_RENDER_TIMEOUT_SECONDS = 15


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

	def draw(self, canvas, *args, **kwargs):
		"""Record a bitmap draw on the desktop Canvas facade when available."""
		draw_bitmap = getattr(canvas, "drawBitmap", None)
		if not callable(draw_bitmap):
			raise TypeError("draw() expects a desktop Canvas facade")
		return draw_bitmap(self._bitmap, *args, **kwargs)


class DesktopLottieDrawable(DesktopBitmapDrawable):
	"""Lottie drawable facade backed by AyuGram's native frame renderer."""

	def __init__(self, path, width, height):
		self._path = Path(path)
		self._width = width
		self._height = height
		self.frames_count = 0
		self.frame_rate = 0
		self.frame_index = 0
		self._playing = False
		self._auto_repeat = False
		self._callback = None
		self._content = None
		self._frame_revision = 0
		super().__init__(self._render_frame(0))

	def _desktop_lottie_descriptor(self):
		if self._content is None:
			content = self._path.read_bytes()
			if not content or len(content) > 2 * 1024 * 1024:
				raise ValueError("Lottie asset exceeds the 2 MiB input limit")
			self._content = base64.b64encode(content).decode("ascii")
		return {
			"lottie": self._content,
			"width": self._width,
			"height": self._height,
			"frame": self.frame_index,
			"frame_revision": self._frame_revision,
			"playing": self._playing,
			"repeat": self._auto_repeat,
		}

	def setCallback(self, callback):
		self._callback = callback
		return self

	def _notify_callback(self):
		invalidate = getattr(self._callback, "invalidateDrawable", None)
		if callable(invalidate):
			invalidate(self)

	def start(self):
		if self.frame_index == self.frames_count - 1:
			self.setFrame(0)
		self._playing = True
		self._notify_callback()
		return self

	def playAnimation(self):
		return self.start()

	def stop(self):
		self._playing = False
		self._notify_callback()
		return self

	def stopAnimation(self):
		return self.stop()

	def isRunning(self):
		return self._playing

	def setAutoRepeat(self, repeat):
		if isinstance(repeat, bool):
			self._auto_repeat = repeat
		elif isinstance(repeat, int):
			self._auto_repeat = repeat != 0
		else:
			raise TypeError("auto repeat must be a boolean or integer")
		self._notify_callback()
		return self

	def _render_frame(self, index):
		from android_telegram import _DesktopBitmap
		renderer = _lottie_renderer_executable()
		arguments = [renderer, str(self._path), str(self._width),
			str(self._height), str(index)]
		kwargs = {
			"stdout": subprocess.PIPE,
			"stderr": subprocess.PIPE,
			"timeout": _SVG_RENDER_TIMEOUT_SECONDS,
			"check": False,
		}
		if os.name == "nt":
			kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
		try:
			result = subprocess.run(arguments, **kwargs)
		except subprocess.TimeoutExpired as error:
			raise TimeoutError("Lottie rendering exceeded the 15 second time limit") from error
		if result.returncode:
			reason = result.stderr.decode("utf-8", errors="replace").strip()
			raise ValueError(reason or "AyuGram could not render this Lottie asset")
		if len(result.stdout) < 22 or result.stdout[:6] != b"AYLTT1":
			raise ValueError("AyuGram returned an invalid Lottie frame response")
		width = int.from_bytes(result.stdout[6:10], "big")
		height = int.from_bytes(result.stdout[10:14], "big")
		frames = int.from_bytes(result.stdout[14:18], "big")
		frame_rate = int.from_bytes(result.stdout[18:22], "big")
		if (width != self._width or height != self._height or frames < 1
				or frames > 18_000 or frame_rate > 240
				or len(result.stdout) != 22 + width * height * 4):
			raise ValueError("AyuGram returned invalid Lottie frame metadata")
		from PIL import Image
		image = Image.frombytes("RGBA", (width, height), result.stdout[22:])
		self.frames_count = frames
		self.frame_rate = frame_rate
		self.frame_index = index % frames
		return _DesktopBitmap(image)

	def setFrame(self, index):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("frame index must be an integer")
		if not 0 <= index < self.frames_count:
			raise ValueError("frame index is out of range")
		self._bitmap = self._render_frame(index)
		self._bounds = (0, 0, self._width, self._height)
		self._frame_revision += 1
		self._notify_callback()
		return self

	def setCurrentFrame(self, index):
		return self.setFrame(index)

	def getCurrentFrame(self):
		return self.frame_index

	def setProgress(self, progress):
		if isinstance(progress, bool) or not isinstance(progress, (int, float)) \
				or not math.isfinite(progress) or not 0 <= progress <= 1:
			raise ValueError("progress must be a finite number in 0..1")
		return self.setFrame(min(
			self.frames_count - 1,
			int(progress * self.frames_count)))

	def getProgress(self):
		return self.frame_index / max(1, self.frames_count - 1)

	def getFramesCount(self):
		return self.frames_count

	def getFrameRate(self):
		return self.frame_rate


class DesktopSvgDrawable(DesktopBitmapDrawable):
	"""SVG drawable facade with the exteraGram gradient-color method."""

	def __init__(self, asset):
		self._asset = asset
		super().__init__(asset._render_svg())

	def setupGradient(self, theme_key, alpha=1.0, _animated=False):
		if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) \
				or not math.isfinite(alpha) or not 0 <= alpha <= 1:
			raise ValueError("alpha must be a finite number in 0..1")
		from org.telegram.ui.ActionBar import Theme
		color = Theme.getColor(theme_key)
		color = ((round(((color >> 24) & 0xFF) * alpha) << 24)
			| (color & 0x00FFFFFF))
		self._bitmap = self._asset._render_svg(tint=color)
		self._bounds = (0, 0, self._bitmap.getWidth(), self._bitmap.getHeight())
		return self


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
				# HTTPError may be constructed without a response body by a
				# custom opener. Its inherited close() then raises while
				# cleaning up an absent file pointer, masking the redirect
				# rejection that callers are expected to handle.
				try:
					error.close()
				except (AttributeError, KeyError, OSError):
					pass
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

	def content_yaml(self):
		return load_data_file(self.path)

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

	def _render_svg(self, width=None, height=None, tint=None, scale=1.0):
		from android_telegram import _DesktopBitmap

		for label, value in (("width", width), ("height", height)):
			if value is not None and (isinstance(value, bool)
					or not isinstance(value, int)
					or not 1 <= value <= _MAX_BITMAP_EDGE):
				raise ValueError(
					f"{label} must be an integer in 1..{_MAX_BITMAP_EDGE}")
		if isinstance(scale, bool) or not isinstance(scale, (int, float)) \
				or not math.isfinite(scale) or not 0 < scale <= _MAX_SVG_SCALE:
			raise ValueError(f"scale must be a finite number in 0..{_MAX_SVG_SCALE}")
		if tint is not None and (isinstance(tint, bool)
				or not isinstance(tint, int) or not 0 <= tint <= 0xFFFFFFFF):
			raise ValueError("tint must be an ARGB integer")
		if self.ext.lower() != "svg":
			raise ValueError(f"Expected an SVG asset, got .{self.ext or 'unknown'}")
		renderer = _svg_renderer_executable()
		arguments = [renderer, self.path_str, str(width or 0), str(height or 0),
			"none" if tint is None else f"{tint:08x}", str(float(scale))]
		kwargs = {
			"stdout": subprocess.PIPE,
			"stderr": subprocess.PIPE,
			"timeout": _SVG_RENDER_TIMEOUT_SECONDS,
			"check": False,
		}
		if os.name == "nt":
			kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
		try:
			result = subprocess.run(arguments, **kwargs)
		except subprocess.TimeoutExpired as error:
			raise TimeoutError("SVG rendering exceeded the 15 second time limit") from error
		if result.returncode:
			reason = result.stderr.decode("utf-8", errors="replace").strip()
			raise ValueError(reason or "QtSvg could not render this asset")
		if len(result.stdout) < 14 or result.stdout[:6] != b"AYSVG1":
			raise ValueError("QtSvg returned an invalid bitmap response")
		bitmap_width = int.from_bytes(result.stdout[6:10], "big")
		bitmap_height = int.from_bytes(result.stdout[10:14], "big")
		if not 1 <= bitmap_width <= _MAX_BITMAP_EDGE \
				or not 1 <= bitmap_height <= _MAX_BITMAP_EDGE \
				or bitmap_width * bitmap_height > _MAX_BITMAP_PIXELS \
				or len(result.stdout) != 14 + bitmap_width * bitmap_height * 4:
			raise ValueError("QtSvg returned an invalid or oversized bitmap")
		from PIL import Image
		image = Image.frombytes("RGBA", (bitmap_width, bitmap_height),
			result.stdout[14:])
		return _DesktopBitmap(image)

	def to_svg_bitmap(self, width=None, height=None, white=False):
		if not isinstance(white, bool):
			raise TypeError("white must be a boolean")
		return self._render_svg(width, height,
			tint=0xFFFFFFFF if white else None)

	def to_svg_drawable(self, width=None, height=None, *args):
		if len(args) > 1:
			raise TypeError("to_svg_drawable accepts at most one bitmap option")
		white = args[0] if args else False
		if not isinstance(white, bool):
			raise TypeError("white must be a boolean")
		if width and height:
			return DesktopBitmapDrawable(self.to_svg_bitmap(width, height, white))
		return DesktopSvgDrawable(self)

	def to_svg_thumb(self, theme_key, alpha=1.0, scale=None):
		if scale is None and isinstance(alpha, (int, float)) \
				and not isinstance(alpha, bool) and alpha > 1:
			# Preserve the original Desktop bridge's second positional scale.
			scale, alpha = alpha, 1.0
		if scale is None:
			scale = 1.0
		if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) \
				or not math.isfinite(alpha) or not 0 <= alpha <= 1:
			raise ValueError("alpha must be a finite number in 0..1")
		from org.telegram.ui.ActionBar import Theme
		color = Theme.getColor(theme_key)
		color = ((round(((color >> 24) & 0xFF) * alpha) << 24)
			| (color & 0x00FFFFFF))
		return self._render_svg(tint=color, scale=scale)

	def to_lottie_drawable(self, width=32, height=32):
		for label, value in (("width", width), ("height", height)):
			if isinstance(value, bool) or not isinstance(value, int) \
					or not 1 <= value <= _MAX_BITMAP_EDGE:
				raise ValueError(
					f"{label} must be an integer in 1..{_MAX_BITMAP_EDGE}")
		if width * height > _MAX_BITMAP_PIXELS:
			raise ValueError("Requested Lottie drawable exceeds the Desktop pixel limit")
		if self.ext.lower() not in {"json", "tgs"}:
			raise ValueError(
				f"Expected a Lottie JSON or TGS asset, got .{self.ext or 'unknown'}")
		return DesktopLottieDrawable(self.path, width, height)

	def __repr__(self):
		return f"<Elyx.Asset name={self.name} path={self.path_str}>"

	def __str__(self):
		return self.__repr__()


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

	def __repr__(self):
		return f"<Elyx.Assets dir_path={self.dir_path}>"

	def __str__(self):
		return self.__repr__()


def _active_plugin_id():
	from elyx import get_environment
	environment = get_environment()
	plugin_id = environment.get("_plugin_id")
	if not isinstance(plugin_id, str) or not plugin_id:
		raise RuntimeError("temporary Elyx assets require an active Elyx plugin")
	return plugin_id


def _svg_renderer_executable():
	name = "ayu_plugin_asset_renderer.exe" if os.name == "nt" \
		else "ayu_plugin_asset_renderer"
	configured = os.environ.get("AYUGRAM_PLUGIN_ASSET_RENDERER")
	if configured:
		candidate = Path(configured).expanduser()
		if candidate.is_file():
			return str(candidate.resolve())
	for parent in Path(__file__).resolve().parents:
		candidate = parent / name
		if candidate.is_file():
			return str(candidate)
	raise FileNotFoundError(
		"The AyuGram QtSvg helper is missing; rebuild or reinstall AyuGram Desktop")


def _lottie_renderer_executable():
	name = "ayu_plugin_lottie_renderer.exe" if os.name == "nt" \
		else "ayu_plugin_lottie_renderer"
	configured = os.environ.get("AYUGRAM_PLUGIN_LOTTIE_RENDERER")
	if configured:
		candidate = Path(configured).expanduser()
		if candidate.is_file():
			return str(candidate.resolve())
	for parent in Path(__file__).resolve().parents:
		candidate = parent / name
		if candidate.is_file():
			return str(candidate)
	raise FileNotFoundError(
		"The AyuGram Lottie helper is missing; rebuild or reinstall AyuGram Desktop")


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
