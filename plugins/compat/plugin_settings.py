"""Per-plugin settings facade matching exteraGram's portable Python API.

Desktop settings are persisted by AyuGram's registry. Calls are scoped to the
plugin callback currently running in the worker process.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy

_current_plugin = ContextVar("ayugram_plugin_settings_current", default=None)


@contextmanager
def bind_plugin(plugin):
	token = _current_plugin.set(plugin)
	try:
		yield
	finally:
		_current_plugin.reset(token)


def _plugin(plugin_id=None):
	plugin = _current_plugin.get()
	if plugin is None or (plugin_id is not None and plugin.id != plugin_id):
		plugin = None
	if plugin is not None:
		return plugin

	# Native exteraGram's plugin settings controller is process-wide. Some real
	# plugins call it from their own worker threads, which do not inherit
	# ContextVars. Recover only the matching, still-live plugin scope from the
	# Elyx refmap; this keeps settings isolated by plugin ID and honors unload.
	try:
		from elyx import get_environment
		resolved_id = get_environment().get("_plugin_id")
		if plugin_id is not None and resolved_id != plugin_id:
			resolved_id = None
		if resolved_id:
			from extera_utils.lifecycle import _lock, _scopes
			with _lock:
				scope = _scopes.get(resolved_id)
			plugin = scope.plugin if scope is not None else None
			if (plugin is not None and plugin.id == resolved_id
					and not scope.stop_event.is_set()):
				return plugin
	except Exception:
		pass
	raise RuntimeError("Plugin settings are only available inside that plugin's callback")


def init(*args, **kwargs):
	"""No-op compatibility entry point; AyuGram owns persistence."""
	return []


def get_setting(plugin_id, key, default=None):
	return deepcopy(_plugin(plugin_id).get_setting(key, default))


def set_setting(plugin_id, key, value):
	_plugin(plugin_id).set_setting(key, deepcopy(value))


def clear_settings(plugin_id):
	_plugin(plugin_id)._settings.clear()


def get_all_settings(plugin_id):
	return deepcopy(_plugin(plugin_id).export_settings())


def set_all_settings(plugin_id, settings):
	plugin = _plugin(plugin_id)
	if not isinstance(settings, dict):
		raise TypeError("Plugin settings must be a dictionary")
	plugin._settings = deepcopy(settings)
