# This compatibility layer is derived from the exteraGram plugin SDK.
# Copyright @exteraGram, 2022-2026. Licensed under GPL-3.0-or-later with the
# additional terms in exteraGram's ADDITIONAL_TERMS.md.
"""Elyx settings use the same persistent per-plugin registry as BasePlugin."""


class SettingsController:
	def __init__(self, plugin_id):
		if not isinstance(plugin_id, str) or not plugin_id:
			raise ValueError("plugin_id must be a non-empty string")
		self.plugin_id = plugin_id

	def get_settings(self):
		from plugin_settings import get_all_settings
		return get_all_settings(self.plugin_id)

	def get_setting(self, key, default=None):
		from plugin_settings import get_setting
		return get_setting(self.plugin_id, key, default)

	get = get_setting

	def set_setting(self, key, value, reload_settings=False):
		from plugin_settings import set_setting
		set_setting(self.plugin_id, key, value)
		if reload_settings:
			plugin = _current_plugin(self.plugin_id)
			plugin._reload_settings_requested = True

	def set(self, key, value, reload_settings=False):
		self.set_setting(key, value, reload_settings)

	def clear_settings(self):
		from plugin_settings import clear_settings
		clear_settings(self.plugin_id)

	def __getitem__(self, key):
		return self.get_setting(key)

	def __setitem__(self, key, value):
		self.set_setting(key, value)

	def __call__(self, key, default=None):
		return self.get_setting(key, default)


def _current_plugin(plugin_id):
	from plugin_settings import _plugin
	return _plugin(plugin_id)
