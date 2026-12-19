import unittest

from android_views import View, WindowInsets


class AndroidWindowInsetsTests(unittest.TestCase):
	def test_desktop_window_insets_report_no_android_system_bars(self):
		insets = View().getRootWindowInsets()
		self.assertEqual(insets.getInsets(WindowInsets.Type.navigationBars()).bottom, 0)
		self.assertEqual(insets.getInsets(WindowInsets.Type.statusBars()).top, 0)
		self.assertFalse(insets.hasSystemWindowInsets())
		self.assertFalse(insets.isVisible(WindowInsets.Type.systemBars()))

	def test_apply_insets_listener_receives_root_insets_and_can_be_redispatched(self):
		view = View()
		calls = []

		class Listener(View.OnApplyWindowInsetsListener):
			def onApplyWindowInsets(self, target, insets):
				calls.append((target, insets))
				return insets

		listener = Listener()
		view.setOnApplyWindowInsetsListener(listener)
		first = calls[-1][1]
		self.assertIs(calls[-1][0], view)
		self.assertIsInstance(first, WindowInsets)
		self.assertIs(view.requestApplyInsets(), calls[-1][1])
		self.assertEqual(len(calls), 2)
		view.setOnApplyWindowInsetsListener(None)
		view.requestApplyInsets()
		self.assertEqual(len(calls), 2)


if __name__ == "__main__":
	unittest.main()
