"""Per-request effects that the native desktop host can execute."""

from contextlib import contextmanager
from contextvars import ContextVar
from threading import RLock

_effects = ContextVar("ayugram_plugin_desktop_effects", default=None)
_async_sink = None
_async_sink_lock = RLock()


@contextmanager
def collect_effects():
	collected = []
	token = _effects.set(collected)
	try:
		yield collected
	finally:
		_effects.reset(token)


def emit_effect(effect):
	collected = _effects.get()
	if collected is not None:
		collected.append(effect)
		return
	with _async_sink_lock:
		sink = _async_sink
	if sink is not None:
		sink(effect)
		return
	raise RuntimeError("Desktop UI effect requested outside a host callback")


def set_async_effect_sink(sink):
	"""Install the worker's thread-safe sink for effects from plugin threads."""
	if sink is not None and not callable(sink):
		raise TypeError("async effect sink must be callable")
	global _async_sink
	with _async_sink_lock:
		previous, _async_sink = _async_sink, sink
	return previous


def clear_effect_collection():
	"""Make a copied plugin thread context use the asynchronous effect sink."""
	_effects.set(None)
