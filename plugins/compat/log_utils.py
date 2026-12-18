"""Plugin-scoped logger compatible with exteraGram's portable logging API."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from enum import IntEnum
import logging
import sys
import time
import traceback as traceback_module


class LogLevel(IntEnum):
	VERBOSE = 2
	DEBUG = 3
	INFO = 4
	WARNING = 5
	ERROR = 6
	OFF = 100


_dev_mode = False


def _read_dev_mode():
	return _dev_mode


def _set_dev_mode(enabled: bool):
	global _dev_mode
	_dev_mode = bool(enabled)


def _default_level():
	return LogLevel.DEBUG if _dev_mode else LogLevel.INFO


_PYTHON_LOG_LEVEL = {
	LogLevel.VERBOSE: 5,
	LogLevel.DEBUG: logging.DEBUG,
	LogLevel.INFO: logging.INFO,
	LogLevel.WARNING: logging.WARNING,
	LogLevel.ERROR: logging.ERROR,
}
_PYTHON_LOG_LEVEL_INPUTS = {
	logging.DEBUG: LogLevel.DEBUG,
	logging.INFO: LogLevel.INFO,
	logging.WARNING: LogLevel.WARNING,
	logging.ERROR: LogLevel.ERROR,
	logging.CRITICAL: LogLevel.ERROR,
}


@dataclass(frozen=True)
class LogRecord:
	level: LogLevel
	tag: str
	message: str
	location: str | None
	traceback: str | None
	created: float
	text: str


def _level(value):
	if isinstance(value, LogLevel):
		return value
	if isinstance(value, str):
		try:
			value = LogLevel[value.strip().upper()]
		except KeyError as error:
			try:
				value = int(value)
			except ValueError:
				raise ValueError(f"Unknown plugin log level: {value!r}") from error
	if isinstance(value, bool) or not isinstance(value, int):
		raise TypeError("Log level must be a LogLevel, integer, string, or None")
	if value in _PYTHON_LOG_LEVEL_INPUTS:
		return _PYTHON_LOG_LEVEL_INPUTS[value]
	try:
		return LogLevel(value)
	except ValueError:
		return value


def _safe_dump(value, depth, max_items, seen):
	if value is None or isinstance(value, (bool, int, float, str, bytes)):
		if isinstance(value, bytes):
			return f"byte[{len(value)}]"
		return repr(value)
	identity = id(value)
	if identity in seen:
		return "<cycle>"
	if depth <= 0:
		return "{…}"
	seen.add(identity)
	try:
		if isinstance(value, dict):
			items = list(value.items())[:max_items]
			body = ", ".join(
				f"{_safe_dump(k, depth - 1, max_items, seen)}: "
				f"{_safe_dump(v, depth - 1, max_items, seen)}"
				for k, v in items)
			return "{" + body + (", …" if len(value) > len(items) else "") + "}"
		if isinstance(value, (list, tuple, set, frozenset)):
			items = list(value)[:max_items]
			body = ", ".join(_safe_dump(item, depth - 1, max_items, seen)
				for item in items)
			return "[" + body + (", …" if len(value) > len(items) else "") + "]"
		fields = {}
		try:
			fields.update(vars(value))
		except TypeError:
			pass
		for cls in type(value).__mro__:
			slots = getattr(cls, "__slots__", ())
			if isinstance(slots, str):
				slots = (slots,)
			for name in slots:
				if name.startswith("_") or name in fields:
					continue
				try:
					fields[name] = object.__getattribute__(value, name)
				except (AttributeError, TypeError):
					pass
		if not fields:
			return f"{type(value).__name__} @0x{identity:x}"
		items = list(fields.items())[:max_items]
		body = ",\n".join("  " + name + " = "
			+ _safe_dump(item, depth - 1, max_items, seen)
			for name, item in items)
		return (f"{type(value).__name__} @0x{identity:x}"
			+ "{\n" + body + ("\n  …" if len(fields) > len(items) else "") + "\n}")
	finally:
		seen.discard(identity)


def dump(obj, depth=2, max_items=20):
	if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
		raise ValueError("depth must be a non-negative integer")
	if isinstance(max_items, bool) or not isinstance(max_items, int) or max_items < 0:
		raise ValueError("max_items must be a non-negative integer")
	return _safe_dump(obj, depth, max_items, set())


class Logger:
	def __init__(self, tag, *, show_location=True, parent=None):
		if not isinstance(tag, str) or not tag:
			raise ValueError("Logger tag must be a non-empty string")
		self.tag = tag
		self._show_location = bool(show_location)
		self._parent = parent
		self._level = None
		self._handlers = []
		self._children = set()
		self._sink = logging.getLogger("ayugram.plugin." + tag.removeprefix("plugin."))
		self._sink.setLevel(1)
		if not self._sink.handlers and not logging.getLogger().handlers:
			output = logging.StreamHandler(sys.stderr)
			output.setFormatter(logging.Formatter("%(message)s"))
			self._sink.addHandler(output)
			self._sink.propagate = False
		if parent is not None:
			parent._children.add(self)

	@property
	def level(self):
		return self._level

	@level.setter
	def level(self, value):
		self._level = None if value is None else _level(value)

	@property
	def effective_level(self):
		if self._level is not None:
			return self._level
		if self._parent is not None:
			return self._parent.effective_level
		return LogLevel.DEBUG

	def is_enabled_for(self, level):
		return _level(level) >= self.effective_level and self.effective_level < LogLevel.OFF

	def log(self, level, msg, *args, exc_info=None, stacklevel=1):
		level = _level(level)
		if not self.is_enabled_for(level):
			return
		if not isinstance(msg, str):
			msg = dump(msg)
		try:
			message = msg % args if args else msg
		except (TypeError, ValueError):
			message = " ".join((msg, *(str(arg) for arg in args)))
		trace = None
		if exc_info:
			if isinstance(exc_info, BaseException):
				trace = "".join(traceback_module.format_exception(
					type(exc_info), exc_info, exc_info.__traceback__))
			elif isinstance(exc_info, tuple):
				trace = "".join(traceback_module.format_exception(*exc_info))
			else:
				trace = traceback_module.format_exc()
		if self._show_location:
			frame = sys._getframe(max(1, stacklevel) + 1)
			location = f"{frame.f_code.co_filename}:{frame.f_code.co_name}:{frame.f_lineno}"
		else:
			location = None
		label = getattr(level, "name", logging.getLevelName(level))
		text = f"{label} {self.tag}: " + (f"[{location}] " if location else "") + message
		if trace:
			text += "\n" + trace.rstrip()
		record = LogRecord(level, self.tag, message, location, trace, time.time(), text)
		self._sink.log(_PYTHON_LOG_LEVEL[level], "%s", text)
		if _inside_handler.get():
			return
		token = _inside_handler.set(True)
		try:
			for handler in self._all_handlers():
				try:
					handler(record)
				except Exception:
					logging.getLogger("ayugram.plugin.pysdk").exception(
						"Plugin logger handler failed")
		finally:
			_inside_handler.reset(token)

	def _all_handlers(self):
		result = []
		if self._parent is not None:
			result.extend(self._parent._all_handlers())
		result.extend(self._handlers)
		return tuple(dict.fromkeys(result))

	def verbose(self, msg, *args, exc_info=None, stacklevel=1):
		return self.log(LogLevel.VERBOSE, msg, *args,
			exc_info=exc_info, stacklevel=stacklevel)

	def debug(self, msg, *args, exc_info=None, stacklevel=1):
		return self.log(LogLevel.DEBUG, msg, *args,
			exc_info=exc_info, stacklevel=stacklevel)

	def info(self, msg, *args, exc_info=None, stacklevel=1):
		return self.log(LogLevel.INFO, msg, *args,
			exc_info=exc_info, stacklevel=stacklevel)

	def warning(self, msg, *args, exc_info=None, stacklevel=1):
		return self.log(LogLevel.WARNING, msg, *args,
			exc_info=exc_info, stacklevel=stacklevel)

	warn = warning

	def error(self, msg, *args, exc_info=None, stacklevel=1):
		return self.log(LogLevel.ERROR, msg, *args,
			exc_info=exc_info, stacklevel=stacklevel)

	def exception(self, msg, *args, stacklevel=1):
		return self.log(LogLevel.ERROR, msg, *args, exc_info=True,
			stacklevel=stacklevel)

	def dump(self, obj, label=None, *, level=LogLevel.DEBUG, depth=2,
			max_items=20, stacklevel=1):
		text = dump(obj, depth, max_items)
		return self.log(level, "%s%s", f"{label}: " if label else "", text,
			stacklevel=stacklevel + 1)

	def child(self, name):
		if not isinstance(name, str) or not name:
			raise ValueError("Child logger name must be a non-empty string")
		return Logger(self.tag + "." + name.strip("."),
			show_location=self._show_location, parent=self)

	def add_handler(self, handler):
		if not callable(handler):
			raise TypeError("Logger handler must be callable")
		if handler not in self._handlers:
			self._handlers.append(handler)

	def remove_handler(self, handler):
		try:
			self._handlers.remove(handler)
			return True
		except ValueError:
			return False

	@contextmanager
	def timed(self, label, level=LogLevel.DEBUG):
		start = time.perf_counter()
		failed = False
		try:
			yield
		except BaseException:
			failed = True
			raise
		finally:
			elapsed = (time.perf_counter() - start) * 1000
			suffix = " (failed)" if failed else ""
			self.log(level, "%s took %.1f ms%s", label, elapsed, suffix,
				stacklevel=2)


_loggers = {}
_inside_handler = ContextVar("ayugram_plugin_logger_handler", default=False)


def get_logger(name=None):
	try:
		from plugin_settings import _plugin
		plugin = _plugin()
	except RuntimeError:
		plugin = None
	if plugin is None:
		tag = name or "plugin.external"
		return _loggers.setdefault(tag, Logger(tag))
	root = getattr(plugin, "logger", None)
	if not isinstance(root, Logger):
		if root is not None:
			return root
		root = Logger("plugin." + (plugin.id or "unknown"))
		plugin.logger = root
	if not name or name == plugin.__class__.__module__ or name.endswith(".main"):
		return root
	return root.child(name.rsplit(".", 1)[-1])


def reset_plugin_logger(plugin):
	root = getattr(plugin, "logger", None)
	if not isinstance(root, Logger):
		return
	stack = [root]
	while stack:
		current = stack.pop()
		stack.extend(current._children)
		current._handlers.clear()
		current._children.clear()
		current._level = None
