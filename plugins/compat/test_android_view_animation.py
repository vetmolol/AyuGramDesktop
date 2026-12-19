import threading
import unittest

from android_views import AlphaAnimation, Animation, AnimationSet, TranslateAnimation, View


class AndroidViewAnimationTests(unittest.TestCase):
	def test_legacy_animation_set_updates_desktop_view_and_notifies_listener(self):
		view = View()
		completed = threading.Event()
		started = threading.Event()
		animation = AnimationSet(True)
		animation.setDuration(35)
		animation.setInterpolator(lambda value: value)
		animation.setFillAfter(True)
		animation.addAnimation(TranslateAnimation(0, 0, 24, 0))
		animation.addAnimation(AlphaAnimation(0.0, 1.0))

		class Listener(Animation.AnimationListener):
			def onAnimationStart(self, _animation):
				started.set()
			def onAnimationEnd(self, _animation):
				completed.set()
			def onAnimationRepeat(self, _animation):
				pass

		animation.setAnimationListener(Listener())
		view.startAnimation(animation)
		self.assertTrue(started.wait(1))
		self.assertTrue(completed.wait(2))
		self.assertAlmostEqual(view.alpha, 1.0)
		self.assertAlmostEqual(view.translation_y, 0.0)
		self.assertIsNone(animation._running)

	def test_legacy_animation_restores_view_when_fill_after_is_false(self):
		view = View()
		view.alpha = 0.4
		animation = AlphaAnimation(0.0, 1.0)
		animation.setDuration(20)
		completed = threading.Event()

		class Listener(Animation.AnimationListener):
			def onAnimationEnd(self, _animation): completed.set()

		animation.setAnimationListener(Listener())
		view.startAnimation(animation)
		self.assertTrue(completed.wait(2))
		self.assertAlmostEqual(view.alpha, 0.4)

	def test_legacy_animation_rejects_bad_offsets(self):
		with self.assertRaises(TypeError):
			TranslateAnimation(0, 0, 0)
		with self.assertRaises(ValueError):
			TranslateAnimation(1, 0, 0, 0, 0, 0, 0, 0)


if __name__ == "__main__":
	unittest.main()
