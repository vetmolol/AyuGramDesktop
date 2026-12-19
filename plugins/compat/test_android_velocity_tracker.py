import unittest

from android_telegram import install_modules


class AndroidVelocityTrackerTests(unittest.TestCase):
	def setUp(self):
		install_modules()
		from android.view import MotionEvent, VelocityTracker
		self.MotionEvent = MotionEvent
		self.VelocityTracker = VelocityTracker

	def event(self, x, y, time_ms, action=2):
		return self.MotionEvent(action=action, x=x, y=y, event_time=time_ms)

	def test_obtain_tracks_xy_velocity_in_requested_units(self):
		tracker = self.VelocityTracker.obtain()
		tracker.addMovement(self.event(0, 0, 0, self.MotionEvent.ACTION_DOWN))
		tracker.addMovement(self.event(20, -10, 10))
		tracker.addMovement(self.event(60, -30, 30))
		tracker.computeCurrentVelocity(1000)
		self.assertAlmostEqual(tracker.getXVelocity(), 2000.0)
		self.assertAlmostEqual(tracker.getYVelocity(), -1000.0)
		self.assertAlmostEqual(tracker.getXVelocity(0), 2000.0)
		self.assertEqual(tracker.getXVelocity(1), 0.0)

	def test_velocity_is_zero_with_one_sample_and_can_be_cleared(self):
		tracker = self.VelocityTracker.obtain()
		tracker.addMovement(self.event(10, 15, 5))
		tracker.computeCurrentVelocity(1000)
		self.assertEqual(tracker.getXVelocity(), 0.0)
		tracker.clear()
		tracker.addMovement(self.event(0, 0, 10))
		tracker.addMovement(self.event(10, 20, 20))
		tracker.computeCurrentVelocity(100)
		self.assertAlmostEqual(tracker.getXVelocity(), 100.0)
		self.assertAlmostEqual(tracker.getYVelocity(), 200.0)

	def test_max_velocity_clamps_both_axes(self):
		tracker = self.VelocityTracker.obtain()
		tracker.addMovement(self.event(0, 0, 0))
		tracker.addMovement(self.event(100, -100, 10))
		tracker.computeCurrentVelocity(1000, 2500)
		self.assertEqual(tracker.getXVelocity(), 2500.0)
		self.assertEqual(tracker.getYVelocity(), -2500.0)

	def test_velocity_tracker_rejects_bad_samples_and_recycled_use(self):
		tracker = self.VelocityTracker.obtain()
		with self.assertRaisesRegex(TypeError, "MotionEvent"):
			tracker.addMovement(object())
		tracker.recycle()
		with self.assertRaisesRegex(RuntimeError, "recycled"):
			tracker.addMovement(self.event(0, 0, 0))
		with self.assertRaisesRegex(RuntimeError, "recycled"):
			tracker.computeCurrentVelocity(1000)


if __name__ == "__main__":
	unittest.main()
