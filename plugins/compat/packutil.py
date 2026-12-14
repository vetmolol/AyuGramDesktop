"""PackIt-specific logging adapter for the exteraGram plugin runtime."""

from __future__ import annotations

import logging
import sys


def _plugin_for_call():
	try:
		from plugin_settings import _plugin
		return _plugin()
	except RuntimeError:
		pass

	# PackIt's background helpers call logx from worker threads, where Python
	# context variables are not inherited. The plugin entry module carries the
	# lifecycle scope injected by PluginRuntime, so recover its logger when the
	# call originates there.
	from extera_utils.lifecycle import PluginScope
	frame = sys._getframe(1)
	while frame is not None:
		module = sys.modules.get(frame.f_globals.get("__name__"))
		scope = vars(module).get("__extera_plugin_scope__") if module else None
		if isinstance(scope, PluginScope):
			return scope.plugin
		frame = frame.f_back
	try:
		from elyx import get_environment
		plugin_id = get_environment().get("_plugin_id")
		from extera_utils.lifecycle import _lock, _scopes
		with _lock:
			scope = _scopes.get(plugin_id)
		return scope.plugin if scope is not None else None
	except Exception:
		pass
	return None


def logx(msg: str, isDebug: bool = False):
	"""Write PackIt's user-visible or debug-only log message."""
	if not isinstance(msg, str):
		msg = str(msg)
	if type(isDebug) is not bool:
		raise TypeError("isDebug must be a boolean")

	plugin = _plugin_for_call()
	if isDebug and (plugin is None
			or plugin.get_setting("debug_logs", False) is not True):
		return None

	logger = getattr(plugin, "logger", None) if plugin is not None else None
	if logger is None:
		from log_utils import get_logger
		logger = get_logger("packit")
	level = logging.DEBUG if isDebug else logging.INFO
	logger.log(level, "%s", msg, stacklevel=2)
	return None
