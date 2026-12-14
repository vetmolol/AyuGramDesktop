import logging
import threading
import unittest
from unittest.mock import patch

from base_plugin import BasePlugin
from log_utils import Logger
from runtime import _plugin_scope
from extera_utils.lifecycle import begin, stop


class PackutilCompatibilityTests(unittest.TestCase):
	def setUp(self):
		self.plugin = BasePlugin()
		self.plugin.id = "packutil_test"
		self.plugin.logger = Logger("plugin.packutil_test")

	def test_debug_logging_obeys_plugin_setting_and_info_is_always_logged(self):
		from packutil import logx
		with patch.object(self.plugin.logger, "log") as write:
			with _plugin_scope(self.plugin):
				self.assertIsNone(logx("hidden until enabled", True))
				write.assert_not_called()
				self.plugin.set_setting("debug_logs", True)
				self.assertIsNone(logx("debug details", True))
				self.assertIsNone(logx("visible status", False))
		self.assertEqual([call.args[:2] for call in write.call_args_list], [
			(logging.DEBUG, "%s"), (logging.INFO, "%s")])
		self.assertEqual([call.args[2] for call in write.call_args_list], [
			"debug details", "visible status"])
		self.assertTrue(all(call.kwargs["stacklevel"] == 2
			for call in write.call_args_list))

	def test_logx_rejects_non_boolean_debug_switch(self):
		from packutil import logx
		with self.assertRaises(TypeError):
			logx("message", 1)

	def test_debug_logging_recovers_plugin_scope_on_background_thread(self):
		from packutil import logx
		self.plugin.set_setting("debug_logs", True)
		scope = begin(self.plugin.id, self.plugin)
		try:
			with patch("elyx.get_environment",
				return_value={"_plugin_id": self.plugin.id}), \
				patch.object(self.plugin.logger, "log") as write:
				thread = threading.Thread(target=logx,
					args=("background debug", True))
				thread.start()
				thread.join(timeout=2)
				self.assertFalse(thread.is_alive())
				write.assert_called_once()
				self.assertEqual(write.call_args.args[2], "background debug")
		finally:
			stop(self.plugin.id)


if __name__ == "__main__":
	unittest.main()
