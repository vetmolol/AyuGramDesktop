"""Map PackIt's cached Android profile badges to AyuGram's native badges."""

import sys


def _emit_clear(plugin_id):
	from desktop_effects import emit_effect
	try:
		emit_effect({"type": "profile_badge_clear_plugin", "plugin_id": plugin_id})
	except RuntimeError as error:
		if "outside a host callback" not in str(error):
			raise


def _emit_cache(plugin_id, cache):
	from desktop_effects import emit_effect
	try:
		effects = [{"type": "profile_badge_clear_plugin", "plugin_id": plugin_id}]
		for peer_id, badge in dict(cache or {}).items():
			try:
				if isinstance(peer_id, bool) or not isinstance(peer_id, (int, str)):
					continue
				peer_id = abs(int(peer_id))
				raw_document_id = badge.get("emoji_id", 0)
				if isinstance(raw_document_id, bool) or not isinstance(
						raw_document_id, (int, str)):
					continue
				document_id = int(raw_document_id)
				text = badge.get("text", "")
			except (AttributeError, TypeError, ValueError, OverflowError):
				continue
			if not peer_id or peer_id > 0x7FFFFFFFFFFFFFFF \
					or not 0 < document_id <= 0x7FFFFFFFFFFFFFFF \
					or not isinstance(text, str) or len(text) > 4096:
				continue
			effects.append({
				"type": "profile_badge_set",
				"plugin_id": plugin_id,
				"peer_id": peer_id,
				"document_id": str(document_id),
				"text": text,
				"status": "SUPPORTER",
			})
		for effect in effects:
			emit_effect(effect)
	except RuntimeError as error:
		if "outside a host callback" not in str(error):
			raise


def install(plugin, package_name):
	"""Bridge the real PackIt cache to the host's supported profile-badge API."""
	if getattr(plugin, "id", None) != "shareui_packit":
		return False
	module = sys.modules.get(
		package_name + ".integrations.decorations.Badges")
	manager = getattr(plugin, "badgeManager", None)
	if module is None or manager is None:
		return False
	set_cache = getattr(module, "_set_cache", None)
	cache = getattr(module, "_cache", None)
	cleanup = getattr(manager, "cleanup", None)
	if not callable(set_cache) or not isinstance(cache, dict) \
			or not callable(cleanup):
		return False
	if getattr(set_cache, "_ayugram_profile_badge_bridge", False):
		return True

	active = [True]

	def set_cache_with_desktop_badges(new_cache):
		result = set_cache(new_cache)
		if active[0]:
			_emit_cache(plugin.id, new_cache)
		return result

	set_cache_with_desktop_badges._ayugram_profile_badge_bridge = True
	module._set_cache = set_cache_with_desktop_badges

	def cleanup_with_desktop_badges(*args, **kwargs):
		active[0] = False
		try:
			return cleanup(*args, **kwargs)
		finally:
			_emit_clear(plugin.id)

	manager.cleanup = cleanup_with_desktop_badges
	_emit_cache(plugin.id, dict(cache))
	return True
