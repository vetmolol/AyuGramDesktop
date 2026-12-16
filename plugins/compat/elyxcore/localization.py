# This compatibility layer is derived from the exteraGram plugin SDK.
# Copyright @exteraGram, 2022-2026. Licensed under GPL-3.0-or-later with the
# additional terms in exteraGram's ADDITIONAL_TERMS.md.
"""Locale-aware read-only Elyx string resources."""

from __future__ import annotations

import locale
from plugin_settings import get_setting as _get_plugin_setting

from android_utils import log as logcat


_debug_logs = False


def dlog(msg: str) -> None:
	"""Emit Elyx diagnostic output only when its debug flag is enabled."""
	if _debug_logs:
		logcat(msg)


class Strings:
	def __init__(self, all_strings):
		self.all_strings = dict(all_strings or {})

	@staticmethod
	def get_current_language():
		try:
			language = _get_plugin_setting("elyxcore", "language", "")
		except (ImportError, RuntimeError):
			language = ""
		if isinstance(language, str) and language.strip():
			return language.strip().replace("-", "_").split("_", 1)[0].lower()
		return (locale.getlocale()[0] or "en").split("_")[0].replace("-", "_").lower()

	def __getitem__(self, key):
		if key == "all_strings":
			return self.all_strings
		return self.get(key)

	def __getattr__(self, key):
		if key.startswith("_"):
			raise AttributeError(key)
		return self.get(key)

	def __setitem__(self, key, value):
		if key == "all_strings":
			self.all_strings = dict(value)
			return
		raise RuntimeError("Strings are read-only")

	def get(self, key, default=None):
		return self.get_with_locale(key, default)

	def get_with_locale(self, key, default=None, locale=None):
		language = locale or self.get_current_language()
		localized = self.all_strings.get(language, self.all_strings.get("en", {}))
		value = localized.get(key)
		if value is None:
			value = self.all_strings.get("en", {}).get(key, default)
		return key if value is None else value

	def __call__(self, key, *args, default=None, locale=None, **kwargs):
		value = self.get_with_locale(key, default, locale)
		return value.format(*args, **kwargs) if isinstance(value, str) and (args or kwargs) else value

	@staticmethod
	def pluralization_string(number, words):
		if number % 10 == 1 and number % 100 != 11:
			return f"{number} {words[0]}"
		if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
			return f"{number} {words[1]}"
		return f"{number} {words[2]}"

	def pluralize(self, number, key):
		return self.pluralization_string(number, self(key))
