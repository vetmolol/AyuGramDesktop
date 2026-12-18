# This compatibility layer is derived from the exteraGram plugin SDK.
# Copyright @exteraGram, 2022-2026. Licensed under GPL-3.0-or-later with the
# additional terms in exteraGram's ADDITIONAL_TERMS.md.
"""Portable subset of the exteraGram Elyx public API for AyuGram Desktop."""

from __future__ import annotations

from elyxcore.assets import (
	Asset,
	AssetNotFoundException,
	Assets,
	AssetsDirNotFoundException,
)
from elyxcore.localization import Strings
from elyxcore.settings import SettingsController
from elyxcore.utils import LazyDict, gen, gen2, mvel_execute


class ElyxEngine:
	"""Import-compatible facade for the SDK Elyx engine registration point."""

	ID = "elyx"
	instance = None

	def __init__(self):
		self.plugins_instances = {}
		self.java = self
		ElyxEngine.instance = self

	@classmethod
	def new_instance(cls):
		return cls()

	@classmethod
	def getClass(cls):
		from android_telegram import _JavaClassReflection
		return _JavaClassReflection(cls)

	def init(self, *_args):
		return self

	def checkDevServer(self):
		return None

	def shutdown(self, *_args):
		self.plugins_instances.clear()
		if ElyxEngine.instance is self:
			ElyxEngine.instance = None

	def getClassLoader(self):
		return None

class Callback:
	"""Callable adapter for Telegram's one-argument Utilities.Callback."""
	def __init__(self, callback):
		if not callable(callback):
			raise TypeError("callback must be callable")
		self.callback = callback
	def run(self, value):
		return self.callback(value)


class Runnable:
	"""Callable adapter for the desktop Runnable shim."""
	def __init__(self, callback):
		if not callable(callback):
			raise TypeError("callback must be callable")
		self.callback = callback
	def run(self):
		return self.callback()


class OnClickListener:
	"""Callable adapter for Android View.OnClickListener."""
	def __init__(self, callback):
		if not callable(callback):
			raise TypeError("callback must be callable")
		self.callback = callback
	def onClick(self, view):
		return self.callback(view)


def get_environment():
	from elyx import get_environment as get_plugin_environment
	return get_plugin_environment()


def import_module(name, package=None):
	from elyx import import_module as import_plugin_module
	return import_plugin_module(name, package)


__all__ = (
	"Asset", "AssetNotFoundException", "Assets", "AssetsDirNotFoundException",
	"LazyDict", "SettingsController", "Strings", "gen", "gen2",
	"Callback", "OnClickListener", "Runnable", "get_environment",
	"import_module", "mvel_execute",
)
