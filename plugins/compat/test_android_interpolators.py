import math
import unittest

from android_telegram import install_modules


class AndroidInterpolatorTests(unittest.TestCase):
	def setUp(self):
		install_modules()
		from android.view.animation import (AccelerateDecelerateInterpolator,
			CycleInterpolator, OvershootInterpolator)
		self.AccelerateDecelerateInterpolator = AccelerateDecelerateInterpolator
		self.CycleInterpolator = CycleInterpolator
		self.OvershootInterpolator = OvershootInterpolator

	def test_accelerate_decelerate_has_symmetric_endpoints(self):
		interpolator = self.AccelerateDecelerateInterpolator()
		self.assertAlmostEqual(interpolator.getInterpolation(0.0), 0.0)
		self.assertAlmostEqual(interpolator.getInterpolation(0.5), 0.5)
		self.assertAlmostEqual(interpolator.getInterpolation(1.0), 1.0)

	def test_cycle_interpolator_uses_configured_cycle_count(self):
		interpolator = self.CycleInterpolator(2.0)
		self.assertAlmostEqual(interpolator.getInterpolation(0.125), 1.0)
		self.assertAlmostEqual(interpolator.getInterpolation(0.375), -1.0)
		self.assertAlmostEqual(interpolator.getInterpolation(1.0), 0.0, places=7)

	def test_overshoot_interpolator_crosses_target_then_ends_at_one(self):
		interpolator = self.OvershootInterpolator()
		self.assertAlmostEqual(interpolator.getInterpolation(0.0), 0.0)
		self.assertGreater(interpolator.getInterpolation(0.75), 1.0)
		self.assertAlmostEqual(interpolator.getInterpolation(1.0), 1.0)
		self.assertTrue(math.isfinite(interpolator.getInterpolation(0.5)))
