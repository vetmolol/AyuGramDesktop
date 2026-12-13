# This compatibility layer is derived from the exteraGram plugin SDK.
# Copyright @exteraGram, 2022-2026. Licensed under GPL-3.0-or-later with the
# additional terms in exteraGram's ADDITIONAL_TERMS.md.
"""Portable Elyx callback helpers and a deliberately safe MVEL subset."""

from __future__ import annotations

import functools
import io
import traceback


class LazyDict(dict):
	def __setattr__(self, key, value):
		self[key] = value

	def __getattr__(self, key):
		try:
			return self[key]
		except KeyError as error:
			raise AttributeError(key) from error


_generated = {}


def gen(java_class, method_name, return_value=False, default_value=None):
	if not isinstance(method_name, str) or not method_name:
		raise ValueError("method_name must be a non-empty string")
	if default_value is not None and not return_value:
		raise ValueError("provide default_value only if return_value is True")
	if not isinstance(java_class, type):
		raise TypeError("gen needs a Python-backed Desktop interface class")
	key = (java_class, method_name, bool(return_value), default_value)
	if key in _generated:
		return _generated[key]
	from hook_utils import dynamic_proxy
	base = dynamic_proxy(java_class)

	def invoke(self, *java_args):
		try:
			result = self._fn(*java_args, *self._args, **self._kwargs)
			return result if return_value else None
		except Exception:
			from android_utils import log
			log("[Elyx callback error] " + traceback.format_exc())
			return default_value if return_value else None

	def init(self, fn, *args, **kwargs):
		if not callable(fn):
			raise TypeError("callback must be callable")
		base.__init__(self)
		self._fn, self._args, self._kwargs = fn, args, kwargs

	generated = type("GeneratedProxyClass_" + java_class.__name__,
		(base,), {"__init__": init, method_name: invoke})
	_generated[key] = generated
	return generated


def gen2(java_class, return_value=False, **methods):
	if not isinstance(java_class, type):
		raise TypeError("gen2 needs a Python-backed Desktop interface class")
	if not methods or any(not callable(callback) for callback in methods.values()):
		raise TypeError("gen2 expects named callable methods")
	from hook_utils import dynamic_proxy
	base = dynamic_proxy(java_class)
	attributes = {"__init__": lambda self, *args, **kwargs: _init_proxy(
		self, base, args, kwargs)}
	for name, callback in methods.items():
		attributes[name] = _gen2_method(callback, return_value)
	return type("GeneratedProxyClass_" + java_class.__name__, (base,), attributes)


def _init_proxy(self, base, args, kwargs):
	base.__init__(self)
	self._args, self._kwargs = args, kwargs


def _gen2_method(callback, return_value):
	@functools.wraps(callback)
	def invoke(self, *java_args):
		try:
			result = callback(*java_args, *self._args, **self._kwargs)
			return result if return_value else None
		except Exception:
			from android_utils import log
			log("[Elyx callback error] " + traceback.format_exc())
			return None
	return invoke


def mvel_execute(script, data, to_type=None, java_instance=None):
	if not isinstance(script, str) or not script.strip():
		raise ValueError("script must be a non-empty expression")
	if data is None:
		context = {}
	elif isinstance(data, dict):
		context = dict(data)
	else:
		items = getattr(data, "items", None)
		if not callable(items):
			raise ValueError("data must be a dictionary or map-like object")
		context = dict(items())
	if java_instance is not None:
		context["__root__"] = java_instance
	from extera_utils.classes import _mvel_expression
	result = _mvel_expression(script, context)
	return to_type(result) if callable(to_type) else result


def safe_run_on_queue(fn):
	if not callable(fn):
		raise TypeError("fn must be callable")
	from client_utils import run_on_queue
	from android_utils import log
	return run_on_queue(lambda: _safe_call(fn, log))


def _safe_call(fn, log):
	try:
		return fn()
	except Exception:
		log("[Elyx:RunOnQueue] " + traceback.format_exc())
		return None


def safe_func(fn):
	if not callable(fn):
		raise TypeError("fn must be callable")
	@functools.wraps(fn)
	def wrapped(*args, **kwargs):
		try:
			return fn(*args, **kwargs)
		except Exception:
			from android_utils import log
			log(f"[Elyx:SafeFunc] {fn.__name__} failed\n" + traceback.format_exc())
			return None
	return wrapped


def hash_map(value):
	if not isinstance(value, dict):
		raise TypeError("hash_map expects a dictionary")
	from android_telegram import _JavaMap
	return _JavaMap(value)


def resize_image(image, width, height):
	try:
		from PIL import Image
	except ImportError as error:
		raise RuntimeError("resize_image requires Pillow") from error
	if not isinstance(image, (bytes, bytearray, memoryview)):
		raise TypeError("image must be bytes-like")
	if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0
			for value in (width, height)):
		raise ValueError("width and height must be positive integers")
	with Image.open(io.BytesIO(bytes(image))) as source:
		resized = source.resize((width, height), Image.Resampling.LANCZOS)
		output = io.BytesIO()
		resized.save(output, format="PNG")
		return output.getvalue()
