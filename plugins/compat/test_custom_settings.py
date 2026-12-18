import json
import tempfile
import unittest
from pathlib import Path

from android_views import Gravity
from runtime import PluginRuntime
from worker import dispatch


class CustomSettingsTests(unittest.TestCase):
	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		self.path = Path(self.temp.name) / "custom_view.plugin"
		self.path.write_text('''
from android.view import Gravity, View
from android.widget import CheckBox, CompoundButton, LinearLayout, TextView
from base_plugin import BasePlugin
from client_utils import get_media_data_controller
from org.telegram.ui.Components import BackupImageView, LayoutHelper, UItem
from com.exteragram.messenger.plugins.models import CustomSetting
from extera_utils.classes import Base as ProxyBase, java_subclass, joverride
from ui.settings import Custom, SimpleSettingFactory

@java_subclass(LinearLayout)
class AdvancedCell(ProxyBase):
    def on_post_init(self, context):
        self.addView(TextView(context))
    def set_data(self, text, divider):
        self.getChildAt(0).setText(text)
    @joverride()
    def onMeasure(self, width_measure_spec, height_measure_spec):
        fixed_height = View.MeasureSpec.makeMeasureSpec(68, View.MeasureSpec.EXACTLY)
        super().onMeasure(width_measure_spec, fixed_height)

def create_factory_view(context, list_view, current_account, class_guid, resources_provider):
    layout = LinearLayout(context)
    layout.addView(TextView(context))
    image = BackupImageView(context)
    image.setRoundRadius(45)
    layout.addView(image, LayoutHelper.createLinear(90, 90, Gravity.CENTER))
    return layout

def bind_factory_view(view, item, divider, adapter, list_view):
    view.getChildAt(0).setText(item.text)
    get_media_data_controller().setPlaceholderImageByIndex(
        view.getChildAt(1), "StickerPack", 2, "100_100")

def factory_clicked(plugin, item, view):
    plugin.set_setting("factory_clicked", item.text)

factory = SimpleSettingFactory(create_factory_view, bind_factory_view,
    is_clickable=True, create_item=lambda plugin, setting, args: UItem("custom", args[0]),
    on_click=factory_clicked)

@java_subclass(CustomSetting.Factory)
class AdvancedFactory(ProxyBase):
    @joverride()
    def create(self, plugin, setting, args):
        return UItem("advanced", args[0])
    @joverride()
    def createView(self, context, list_view, current_account, class_guid, resources_provider):
        cell = AdvancedCell.new_instance(context)
        cell.requestLayout()
        cell.onMeasure(View.MeasureSpec.makeMeasureSpec(200, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(100, View.MeasureSpec.AT_MOST))
        return cell.java
    @joverride()
    def bindView(self, view, item, divider, adapter, list_view):
        AdvancedCell.from_java(view).set_data(item.text, divider)
        return True
    @joverride()
    def onClick(self, plugin, item, view):
        plugin.set_setting("advanced_clicked", item.text)

advanced_factory = AdvancedFactory.new_java_instance()
__id__ = "custom_view"
__name__ = "Custom View"
class CustomViewPlugin(BasePlugin):
    def create_settings(self):
        layout = LinearLayout()
        text = TextView()
        text.setText("Tap custom row")
        plugin = self
        class Click(View.OnClickListener):
            def onClick(inner, view): plugin.set_setting("clicked", True)
        text.setOnClickListener(Click())
        layout.addView(text, LayoutHelper.createLinear(
            LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
            Gravity.CENTER, 1, 2, 3, 4))
        toggle = CheckBox()
        class Toggle(CompoundButton.OnCheckedChangeListener):
            def onCheckedChanged(inner, button, checked):
                plugin.set_setting("enabled", checked)
        toggle.setOnCheckedChangeListener(Toggle())
        layout.addView(toggle)
        return [Custom(view=layout), Custom(item=UItem.asShadow("Example shadow")),
            factory("Factory argument"),
            Custom(factory=advanced_factory, factory_args=("Advanced argument",))]
''', encoding="utf-8")
		self.runtime = PluginRuntime()
		self.runtime.load(self.path)

	def tearDown(self):
		self.runtime.close()
		self.temp.cleanup()

	def test_custom_android_view_serializes_and_routes_click(self):
		rows = self.runtime.settings("custom_view")
		self.assertEqual(rows[0]["custom_kind"], "view")
		self.assertEqual(rows[0]["view"]["type"], "linear_layout")
		self.assertEqual(rows[0]["view"]["children"][0]["text"], "Tap custom row")
		self.assertEqual(rows[0]["view"]["children"][0]["layout"], {
			"width": -1, "height": -2, "margins": [1, 2, 3, 4],
			"weight": 0.0, "gravity": Gravity.CENTER})
		self.assertEqual(rows[0]["view"]["children"][1]["type"], "check_box")
		self.assertEqual(rows[1]["custom_kind"], "item")
		self.assertEqual(rows[1]["item"], {"kind": "shadow", "text": "Example shadow"})
		self.assertEqual(rows[2]["custom_kind"], "factory")
		self.assertTrue(rows[2]["factory_clickable"])
		self.assertEqual(rows[2]["view"]["children"][0]["text"], "Factory argument")
		self.assertEqual(rows[2]["view"]["children"][1]["type"], "image_view")
		self.assertEqual(rows[2]["view"]["children"][1]["image_token"],
			["StickerPack", 2, "100_100"])
		self.assertEqual(rows[3]["custom_kind"], "factory")
		self.assertEqual(rows[3]["view"]["type"], "linear_layout")
		self.assertEqual(rows[3]["view"]["children"][0]["text"], "Advanced argument")
		json.dumps(rows)
		result = dispatch(self.runtime, {"op": "custom_setting_view_action",
			"id": "custom_view", "row_index": 0, "view_path": [0],
			"action": "click"})
		self.assertEqual(result, {"invoked": True})
		self.assertTrue(self.runtime._plugins["custom_view"][0].get_setting("clicked"))
		result = dispatch(self.runtime, {"op": "custom_setting_view_action",
			"id": "custom_view", "row_index": 0, "view_path": [1],
			"action": "checked", "value": True})
		self.assertEqual(result, {"invoked": True})
		self.assertTrue(self.runtime._plugins["custom_view"][0].get_setting("enabled"))
		result = dispatch(self.runtime, {"op": "custom_setting_view_action",
			"id": "custom_view", "row_index": 2, "view_path": [],
			"action": "factory_click"})
		self.assertEqual(result, {"invoked": True})
		self.assertEqual(self.runtime._plugins["custom_view"][0].get_setting(
			"factory_clicked"), "Factory argument")
		result = dispatch(self.runtime, {"op": "custom_setting_view_action",
			"id": "custom_view", "row_index": 3, "view_path": [],
			"action": "factory_click"})
		self.assertEqual(result, {"invoked": True})
		self.assertEqual(self.runtime._plugins["custom_view"][0].get_setting(
			"advanced_clicked"), "Advanced argument")

	def test_telegram_avatar_fallback_and_host_abi_are_available(self):
		from android_telegram import _AndroidBuild
		from org.telegram.ui.Components import AvatarDrawable
		class User:
			id = 42
			first_name = "Ada"
			last_name = "Lovelace"
		user = User()
		image = __import__("android_views").BackupImageView()
		image.setForUserOrChat(user, AvatarDrawable(user))
		spec = image.serialize()
		self.assertEqual(spec["avatar_label"], "AL")
		self.assertRegex(spec["avatar_color"], r"^#[0-9a-f]{6}$")
		self.assertEqual(spec["image_token"], ["user", 42])
		self.assertTrue(_AndroidBuild.SUPPORTED_ABIS)
		self.assertEqual(_AndroidBuild.CPU_ABI, _AndroidBuild.SUPPORTED_ABIS[0])
		from android_telegram import _DesktopUItem
		self.assertEqual(_DesktopUItem.asShadow().kind, "shadow")

	def test_custom_view_action_rejects_bad_path_and_target(self):
		with self.assertRaisesRegex(IndexError, "out of range"):
			self.runtime.invoke_custom_setting_view_action(
				"custom_view", 0, [2], "click")
		with self.assertRaisesRegex(ValueError, "Unknown custom setting"):
			self.runtime.invoke_custom_setting_view_action(
				"custom_view", 0, [], "long_click")

	def test_seek_bar_serializes_and_routes_user_progress_to_plugin(self):
		path = self.path.with_name("seek_bar.plugin")
		path.write_text('''
from android.widget import LinearLayout, SeekBar
from base_plugin import BasePlugin
from ui.settings import Custom
__id__ = "seek_bar"
__name__ = "Seek Bar"
class SeekPlugin(BasePlugin):
    def create_settings(self):
        layout = LinearLayout()
        seek = SeekBar()
        seek.setMax(20)
        seek.setProgress(4)
        plugin = self
        class Listener(SeekBar.OnSeekBarChangeListener):
            def onProgressChanged(self, view, progress, from_user):
                plugin.set_setting("progress", [progress, from_user])
            def onStartTrackingTouch(self, view):
                plugin.set_setting("tracking", "start")
            def onStopTrackingTouch(self, view):
                plugin.set_setting("tracking", "stop")
        seek.setOnSeekBarChangeListener(Listener())
        layout.addView(seek)
        return [Custom(view=layout)]
''', encoding="utf-8")
		self.runtime.load(path)
		view = self.runtime.settings("seek_bar")[0]["view"]
		self.assertEqual(view["children"][0]["type"], "seek_bar")
		self.assertEqual(view["children"][0]["maximum"], 20)
		self.assertEqual(view["children"][0]["progress"], 4)
		self.assertTrue(view["children"][0]["progress_listener"])
		self.assertEqual(self.runtime.invoke_custom_setting_view_action(
			"seek_bar", 0, [0], "tracking_start"), {"invoked": True})
		self.assertEqual(self.runtime.invoke_custom_setting_view_action(
			"seek_bar", 0, [0], "progress", 11), {"invoked": True})
		self.assertEqual(self.runtime._plugins["seek_bar"][0].get_setting(
			"progress"), [11, True])
		self.assertEqual(self.runtime.invoke_custom_setting_view_action(
			"seek_bar", 0, [0], "tracking_stop"), {"invoked": True})
		self.assertEqual(self.runtime._plugins["seek_bar"][0].get_setting(
			"tracking"), "stop")
		with self.assertRaisesRegex(TypeError, "integer value"):
			self.runtime.invoke_custom_setting_view_action(
				"seek_bar", 0, [0], "progress", True)

	def test_scroll_view_callback_receives_native_scroll_geometry(self):
		path = self.path.with_name("scroll_view.plugin")
		path.write_text('''
from android.view import View
from android.widget import ScrollView
from base_plugin import BasePlugin
from ui.settings import Custom
__id__ = "scroll_view"
__name__ = "Scroll View"
class ScrollPlugin(BasePlugin):
    def create_settings(self):
        scroll = ScrollView()
        plugin = self
        class Listener(View.OnScrollChangeListener):
            def onScrollChange(self, view, x, y, old_x, old_y):
                plugin.set_setting("scroll", {
                    "position": [view.getScrollX(), view.getScrollY()],
                    "old": [old_x, old_y],
                    "size": [view.getWidth(), view.getHeight()]})
        scroll.setOnScrollChangeListener(Listener())
        return [Custom(view=scroll)]
''', encoding="utf-8")
		self.runtime.load(path)
		view = self.runtime.settings("scroll_view")[0]["view"]
		self.assertTrue(view["scroll_listener"])
		self.assertEqual(self.runtime.invoke_custom_setting_view_action(
			"scroll_view", 0, [], "scroll", [12, 340, 5, 300, 240, 180]),
			{"invoked": True})
		self.assertEqual(self.runtime._plugins["scroll_view"][0].get_setting(
			"scroll"), {"position": [12, 340], "old": [5, 300],
			"size": [240, 180]})
		with self.assertRaisesRegex(TypeError, "Scroll actions require"):
			self.runtime.invoke_custom_setting_view_action(
				"scroll_view", 0, [], "scroll", [12, 340, 5, 300])

	def test_layout_change_callback_receives_android_bounds(self):
		path = self.path.with_name("layout_change.plugin")
		path.write_text('''
from android.view import View
from android.widget import TextView
from base_plugin import BasePlugin
from ui.settings import Custom
__id__ = "layout_change"
__name__ = "Layout Change"
class LayoutPlugin(BasePlugin):
    def create_settings(self):
        view = TextView()
        plugin = self
        class Listener(View.OnLayoutChangeListener):
            def onLayoutChange(self, current, left, top, right, bottom,
                    old_left, old_top, old_right, old_bottom):
                plugin.set_setting("layout", {
                    "bounds": [left, top, right, bottom],
                    "old_bounds": [old_left, old_top, old_right, old_bottom],
                    "size": [current.getWidth(), current.getHeight()]})
        plugin.layout_view = view
        plugin.layout_listener = Listener()
        view.addOnLayoutChangeListener(plugin.layout_listener)
        return [Custom(view=view)]
''', encoding="utf-8")
		self.runtime.load(path)
		view = self.runtime.settings("layout_change")[0]["view"]
		self.assertTrue(view["layout_listener"])
		self.assertEqual(self.runtime.invoke_custom_setting_view_action(
			"layout_change", 0, [], "layout",
			[3, 5, 203, 105, 1, 2, 101, 82]), {"invoked": True})
		plugin = self.runtime._plugins["layout_change"][0]
		self.assertEqual(plugin.get_setting("layout"), {"bounds": [3, 5, 203, 105],
			"old_bounds": [1, 2, 101, 82], "size": [200, 100]})
		plugin.layout_view.removeOnLayoutChangeListener(plugin.layout_listener)
		self.assertFalse(plugin.layout_view.layout_change_listeners)


if __name__ == "__main__":
	unittest.main()
