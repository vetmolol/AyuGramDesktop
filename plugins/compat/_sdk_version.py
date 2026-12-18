# This compatibility shim follows the public exteraGram SDK version surface.
# Copyright @exteraGram, 2022-2026. Licensed under GPL-3.0-or-later with the
# additional terms in exteraGram's ADDITIONAL_TERMS.md.
"""Version markers expected by modules in the exteraGram Python SDK.

Desktop manages plugin activation and crash isolation itself, so this module
does not install the Android SDK's process-wide safe-mode import hook.
"""

__version__ = "1.4.6.5"
version = (1, 4, 6, 5)
version_str = __version__
__beta__ = False
beta = __beta__


class SafeModeImporter:
	IS_OLD_VERSION = False
	I = True
	E = False

	@classmethod
	def c(cls):
		"""Keep the SDK initialization guard satisfied in the desktop host."""
		return None


Z = SafeModeImporter.INSTANCE = SafeModeImporter()


class X:
	# SDK 1.4.6.5's intents and modern file APIs start at this build level.
	BUILD_VERSION = 66999


def __start__():
	return True


def __stop__():
	return None
