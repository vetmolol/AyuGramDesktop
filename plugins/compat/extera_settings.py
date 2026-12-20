"""Desktop adapter for exteraGram's settings link registry."""

from urllib.parse import quote


class SettingsRegistry:
	"""Route common exteraGram settings links to AyuGram Desktop surfaces."""

	_instance = None
	_ROOT_ALIASES = frozenset({
		"myProfileItem",
		"mainMenuSettings",
		"drawerSettings",
	})

	@classmethod
	def getInstance(cls):
		if cls._instance is None:
			cls._instance = cls()
		return cls._instance

	def handleLink(self, alias, plugin_id=None):
		if not isinstance(alias, str) or not alias or len(alias) > 256:
			raise ValueError("settings alias must be a non-empty string of at most 256 characters")
		if plugin_id is not None and (
				not isinstance(plugin_id, str) or not plugin_id or len(plugin_id) > 128):
			raise ValueError("plugin_id must be None or a non-empty string of at most 128 characters")

		from desktop_effects import emit_effect
		if plugin_id is not None:
			emit_effect({"type": "open_plugin_settings", "plugin_id": plugin_id})
			return True

		# AyuGram Desktop exposes its own settings route. Legacy mobile aliases
		# for drawer settings have no corresponding control, so open the Ayu
		# settings root. Ayu control aliases retain native highlight behavior.
		if alias in self._ROOT_ALIASES:
			url = "tg://ayusettings"
		else:
			setting = alias.removeprefix("ayu/")
			url = "tg://ayusettings?s=" + quote(setting, safe="")
		emit_effect({"type": "open_url", "url": url})
		return True
