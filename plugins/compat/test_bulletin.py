import unittest

from desktop_effects import collect_effects
from ui.bulletin import BulletinHelper
from android_utils import dispatch_ui_callback
from extera_utils import lifecycle


class BulletinCompatibilityTests(unittest.TestCase):
	def _effect(self, call):
		with collect_effects() as effects:
			self.assertTrue(call())
		self.assertEqual(len(effects), 1)
		return effects[0]

	def test_two_line_bulletin_keeps_both_messages(self):
		effect = self._effect(lambda: BulletinHelper.show_two_line(
			"Download complete", "File saved", 123))
		self.assertEqual(effect["text"], "Download complete\nFile saved")

	def test_clipboard_and_link_bulletins(self):
		effect = self._effect(BulletinHelper.show_copied_to_clipboard)
		self.assertEqual(effect["text"], "Text copied to clipboard")
		effect = self._effect(lambda: BulletinHelper.show_link_copied(True))
		self.assertEqual(effect["text"], "Private link copied")

	def test_saved_file_bulletins_validate_amount(self):
		effect = self._effect(lambda: BulletinHelper.show_file_saved_to_gallery(True))
		self.assertEqual(effect["text"], "Video saved to gallery")
		with self.assertRaises(ValueError):
			BulletinHelper.show_file_saved_to_downloads(amount=0)

	def test_sdk_duration_constants(self):
		self.assertEqual(BulletinHelper.DURATION_SHORT, 1500)
		self.assertEqual(BulletinHelper.DURATION_LONG, 2750)
		self.assertEqual(BulletinHelper.DURATION_PROLONG, 5000)

	def test_action_bulletin_dispatches_its_callback_once(self):
		called = []
		with collect_effects() as effects:
			self.assertTrue(BulletinHelper.show_with_button(
				"Restart required", 42, "Restart", lambda: called.append(True)))
		self.assertEqual(len(effects), 1)
		effect = effects[0]
		self.assertEqual(effect["button_text"], "Restart")
		self.assertEqual(effect["text"], "Restart required")
		self.assertEqual(called, [])
		dispatch_ui_callback(effect["callback_id"])
		dispatch_ui_callback(effect["callback_id"])
		self.assertEqual(called, [True])

	def test_action_bulletin_validates_callback_and_duration(self):
		with self.assertRaises(TypeError):
			BulletinHelper.show_with_button("Notice", 0, "Open", None)
		with self.assertRaises(ValueError):
			BulletinHelper.show_with_button("Notice", 0, "Open", lambda: None,
				duration=60001)

	def test_undo_bulletin_button_cancels_fallback(self):
		called = []
		with collect_effects() as effects:
			self.assertTrue(BulletinHelper.show_undo("Removed", 
				lambda: called.append("undo"), lambda: called.append("action"),
				subtitle="Tap to restore"))
		self.assertEqual(effects[0]["text"], "Removed\nTap to restore")
		self.assertEqual(effects[0]["button_text"], "Undo")
		self.assertEqual(effects[1]["delay_ms"], 5000)
		dispatch_ui_callback(effects[0]["callback_id"])
		dispatch_ui_callback(effects[1]["callback_id"])
		self.assertEqual(called, ["undo"])

	def test_undo_bulletin_fallback_cancels_button(self):
		called = []
		with collect_effects() as effects:
			BulletinHelper.show_undo("Removed", lambda: called.append("undo"),
				lambda: called.append("action"))
		dispatch_ui_callback(effects[1]["callback_id"])
		dispatch_ui_callback(effects[0]["callback_id"])
		self.assertEqual(called, ["action"])

	def test_undo_bulletin_validates_callbacks(self):
		with self.assertRaises(TypeError):
			BulletinHelper.show_undo("Removed", None)
		with self.assertRaises(TypeError):
			BulletinHelper.show_undo("Removed", lambda: None, on_action=3)

	def test_action_callback_is_removed_when_plugin_unloads(self):
		class Plugin:
			id = "bulletin_action_lifecycle"

		plugin = Plugin()
		lifecycle.begin(plugin.id, plugin)
		called = []
		with lifecycle.plugin_context(plugin.id):
			with collect_effects() as effects:
				BulletinHelper.show_with_button(
					"Restart required", 0, "Restart",
					lambda: called.append(True))
		lifecycle.stop(plugin.id)
		dispatch_ui_callback(effects[0]["callback_id"])
		self.assertEqual(called, [])


if __name__ == "__main__":
	unittest.main()
