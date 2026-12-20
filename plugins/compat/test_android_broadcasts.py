import unittest

from android_telegram import _AndroidContext, _DesktopIntent, _DesktopIntentFilter


class AndroidBroadcastCompatibilityTests(unittest.TestCase):
	def setUp(self):
		_AndroidContext._receivers.clear()
		_AndroidContext._sticky_broadcasts.clear()

	def test_late_receiver_gets_matching_sticky_intent_snapshot(self):
		context = _AndroidContext()
		original = _DesktopIntent("plugin.state").putExtra("count", 3)
		context.sendStickyBroadcast(original)
		original.putExtra("count", 9)

		result = context.registerReceiver(
			lambda *_args: None, _DesktopIntentFilter("plugin.state"))

		self.assertEqual(result.getIntExtra("count", 0), 3)
		self.assertIsNot(result, original)

	def test_receiver_filter_skips_unmatched_sticky_intents(self):
		context = _AndroidContext()
		context.sendStickyBroadcast(_DesktopIntent("plugin.one"))
		context.sendStickyBroadcast(_DesktopIntent("plugin.two"))

		result = context.registerReceiver(
			lambda *_args: None, _DesktopIntentFilter("plugin.one"))

		self.assertEqual(result.getAction(), "plugin.one")

	def test_remove_sticky_broadcast_leaves_no_late_result(self):
		context = _AndroidContext()
		intent = _DesktopIntent("plugin.state")
		context.sendStickyBroadcast(intent)
		context.removeStickyBroadcast(intent)

		result = context.registerReceiver(
			lambda *_args: None, _DesktopIntentFilter("plugin.state"))

		self.assertIsNone(result)


if __name__ == "__main__":
	unittest.main()
