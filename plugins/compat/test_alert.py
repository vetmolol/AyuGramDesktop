import tempfile
import unittest
import base64
from threading import Event
from io import BytesIO
from pathlib import Path

from android_views import (CheckBox, EditText, ImageView, LinearLayout,
	ProgressBar, ScrollView, TextView, View)
from desktop_effects import collect_effects
from runtime import PluginRuntime
from worker import dispatch


class AlertDialogTests(unittest.TestCase):
	def test_alert_dialog_builder_returns_original_context(self):
		from ui.alert import AlertDialogBuilder
		context = object()
		self.assertIs(AlertDialogBuilder(context).get_context(), context)
		self.assertIsNone(AlertDialogBuilder().get_context())

	def test_progress_bar_serializes_spinner_values_and_live_changes(self):
		bar = ProgressBar()
		self.assertEqual(bar.serialize()["type"], "progress_bar")
		self.assertTrue(bar.serialize()["indeterminate"])
		changes = []
		class Builder:
			def _view_changed(self, view, values):
				changes.append((view.view_id, values))
		bar.serialize(Builder())
		bar.setIndeterminate(False)
		bar.setMax(250)
		bar.setProgress(180)
		self.assertEqual(bar.serialize()["maximum"], 250)
		self.assertEqual(bar.serialize()["progress"], 180)
		self.assertEqual([item[1] for item in changes], [
			{"indeterminate": False},
			{"maximum": 250, "progress": 0},
			{"progress": 180}])
		with self.assertRaises(TypeError):
			bar.setProgress(True)
		with self.assertRaises(ValueError):
			bar.setMax(-1)

	def test_bitmap_drawable_serializes_as_bounded_png_for_qt_dialog(self):
		from PIL import Image
		from android_telegram import _DesktopBitmap
		from elyxcore.assets import DesktopBitmapDrawable
		view = ImageView()
		view.setImageDrawable(DesktopBitmapDrawable(_DesktopBitmap(
			Image.new("RGBA", (12, 8), (12, 34, 56, 255)))))
		serialized = view.serialize()
		self.assertEqual(serialized["type"], "image_view")
		png = base64.b64decode(serialized["image_data"], validate=True)
		with Image.open(BytesIO(png)) as image:
			self.assertEqual(image.size, (12, 8))
			self.assertEqual(image.getpixel((0, 0)), (12, 34, 56, 255))

	def test_image_view_serializes_scale_type_and_porter_duff_filter(self):
		view = ImageView()
		view.setScaleType(ImageView.ScaleType.CENTER_CROP)
		view.setColorFilter(0xFF336699, 14)
		serialized = view.serialize()
		self.assertEqual(serialized["scale_type"], ImageView.ScaleType.CENTER_CROP)
		self.assertEqual(serialized["color_filter"], 0xFF336699)
		self.assertEqual(serialized["color_filter_mode"], 14)
		with self.assertRaises(ValueError):
			view.setColorFilter(0xFFFFFFFF, 18)

	def test_text_view_serializes_android_text_size_units(self):
		view = TextView()
		self.assertEqual(view.serialize()["text_size_unit"], TextView.COMPLEX_UNIT_SP)
		view.setTextSize(TextView.COMPLEX_UNIT_PT, 9.5)
		serialized = view.serialize()
		self.assertEqual(serialized["text_size"], 9.5)
		self.assertEqual(serialized["text_size_unit"], TextView.COMPLEX_UNIT_PT)
		with self.assertRaises(ValueError):
			view.setTextSize(6, 12)

	def test_dialog_image_payload_has_an_aggregate_size_limit(self):
		from ui.alert import _validate_view_image_payload
		with self.assertRaisesRegex(ValueError, "5 MiB"):
			_validate_view_image_payload({"children": [
				{"image_data": "a" * (3 * 1024 * 1024)},
				{"image_data": "b" * (3 * 1024 * 1024)}]})

	def test_android_view_group_child_access_and_order(self):
		from android_views import ViewGroup
		parent = ViewGroup()
		first, second = TextView(), TextView()
		parent.addView(first)
		parent.addView(second, 0)
		self.assertEqual(parent.getChildCount(), 2)
		self.assertIs(parent.getChildAt(0), second)
		self.assertIs(parent.getChildAt(1), first)
		self.assertIsNone(parent.getChildAt(2))
		self.assertEqual(parent.indexOfChild(first), 1)
		parent.bringChildToFront(second)
		self.assertEqual(parent.indexOfChild(second), 1)
		parent.removeViewAt(0)
		self.assertIs(parent.getChildAt(0), second)
		self.assertIsNone(first.getParent())
		self.assertIs(second.getParent(), parent)

	def test_android_view_parent_root_and_id_lookup(self):
		from android_views import ViewGroup
		root = ViewGroup()
		row = LinearLayout()
		label = TextView()
		root.setId(100)
		row.setId(200)
		label.setId(300)
		tag_value = object()
		root.setTag("root")
		row.setTag(12345, tag_value)
		label.setTag("target")
		label.setContentDescription("Accessible label")
		root.addView(row)
		row.addView(label)
		self.assertIs(row.getParent(), root)
		self.assertIs(label.getParent(), row)
		self.assertIs(label.getRootView(), root)
		self.assertIs(root.findViewById(100), root)
		self.assertIs(root.findViewById(200), row)
		self.assertIs(root.findViewById(300), label)
		self.assertIsNone(root.findViewById(999))
		self.assertIs(root.findViewWithTag("target"), label)
		self.assertIs(root.findViewWithTag(tag_value), row)
		self.assertEqual(root.getTag(), "root")
		self.assertIs(row.getTag(12345), tag_value)
		self.assertEqual(label.getContentDescription(), "Accessible label")
		self.assertEqual(label.serialize()["content_description"],
			"Accessible label")
		with self.assertRaises(ValueError):
			label.setTag(0, "invalid")
		with self.assertRaises(TypeError):
			label.setContentDescription(object())
		with self.assertRaisesRegex(ValueError, "already has a parent"):
			ViewGroup().addView(row)
		with self.assertRaisesRegex(ValueError, "cannot contain a cycle"):
			row.addView(root)
		root.removeView(row)
		self.assertIsNone(row.getParent())
		self.assertIs(row.getRootView(), row)
		self.assertIsNone(root.findViewById(300))

	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		self.path = Path(self.temp.name) / "dialog.plugin"
		self.path.write_text('''
from base_plugin import BasePlugin
from ui.alert import AlertDialogBuilder
from ui.settings import Text
from java.chaquopy import dynamic_proxy
from java.util import ArrayList, HashSet, Scanner
from java.lang import Runnable, String as JavaString, Integer
from java.net import URL, HttpURLConnection
from java.io import File, FileOutputStream
from android.text import InputType, Html
from android.text.method import LinkMovementMethod
from android.content import ClipData, ClipboardManager, Context, Intent
from android.net import Uri
from android.graphics import Typeface
from android.content.res import ColorStateList
from android.util import TypedValue
from android.view import Gravity, View, ViewGroup
from android.widget import (CheckBox, CompoundButton, EditText, LinearLayout,
    ScrollView, TextView)
from org.telegram.ui.ActionBar import Theme
from org.telegram.messenger import MessageObject, R, Utilities
from com.exteragram.messenger.plugins.ui import PluginSettingsActivity
from com.exteragram.messenger.plugins import PluginsController
from client_utils import get_last_fragment
__id__ = "dialog"
__name__ = "Dialog"
class Dialog(BasePlugin):
    def create_settings(self):
        return [Text(text="Show", on_click=self.show_dialog),
            Text(text="Progress", on_click=self.show_progress),
            Text(text="Update", on_click=self.update_progress),
            Text(text="Button", on_click=self.update_button),
            Text(text="Custom View", on_click=self.show_custom_view)]
    def show_dialog(self, view):
        self.builder = AlertDialogBuilder(None)
        self.builder.set_title("Title").set_message("Message")
        self.builder.set_message_text_view_clickable(True)
        self.builder.set_positive_button("OK", self.accepted)
        self.builder.set_negative_button("Cancel", self.cancelled)
        self.builder.make_button_red(AlertDialogBuilder.BUTTON_NEGATIVE)
        self.builder.set_on_cancel_listener(lambda builder: self.set_setting("cancel", True))
        self.builder.set_on_back_button_listener(lambda builder, which: self.set_setting("back", which))
        self.builder.set_on_dismiss_listener(lambda builder: self.set_setting("dismissed", True))
        self.builder.show()
    def show_progress(self, view):
        self.builder = AlertDialogBuilder(None, AlertDialogBuilder.ALERT_TYPE_LOADING)
        self.builder.set_title("Progress").set_message("Working")
        self.builder.set_progress(15)
        self.builder.set_positive_button("Stop", self.progress_action)
        self.builder.set_items(["Pause"], self.progress_action)
        self.builder.set_on_cancel_listener(lambda builder: self.set_setting("progress_cancel", True))
        self.builder.show()
    def progress_action(self, builder, which): self.set_setting("progress_action", which)
    def update_progress(self, view): self.builder.set_progress(64)
    def update_button(self, view):
        button = self.builder.get_button(AlertDialogBuilder.BUTTON_POSITIVE)
        self.set_setting("button_text", button.getText())
        button.setText("Continue")
        button.setEnabled(False)
        button.setTextColor(-65536)
    def show_custom_view(self, view):
        activity = get_last_fragment().getParentActivity()
        margin = int(TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP, 8, activity.getResources().getDisplayMetrics()))
        self.form = ScrollView(activity)
        self.form_layout = LinearLayout(activity)
        self.form_layout.setOrientation(LinearLayout.VERTICAL)
        self.form_layout.setPadding(margin, margin, margin, margin)
        self.divider = View(activity)
        self.divider.setBackgroundColor(Theme.getColor(Theme.key_divider))
        self.form_layout.addView(self.divider)
        self.link = TextView(activity)
        self.link.setText("Set by replying")
        self.link.setTextColor(Theme.getColor(Theme.key_dialogTextLink))
        self.link.setLinkTextColor(Theme.getColor(Theme.key_dialogTextLink))
        self.link.setMovementMethod(LinkMovementMethod.getInstance())
        self.link.setLineSpacing(2, 1.2)
        self.link.setGravity(Gravity.CENTER)
        class Click(dynamic_proxy(View.OnClickListener)):
            def onClick(inner, clicked): self.set_setting("link_clicked", True)
        self.link.setOnClickListener(Click())
        self.form_layout.addView(self.link)
        self.input = EditText(activity)
        self.input.setHint("Destination")
        self.input.setHintTextColor(Theme.getColor(Theme.key_dialogTextGray3))
        self.input.setPadding(4, 2, 4, 2)
        params = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        params.setMargins(margin, 2, margin, 4)
        self.input.setLayoutParams(params)
        self.form_layout.addView(self.input)
        self.checkbox = CheckBox(activity)
        self.checkbox.setText("Enable topic")
        self.checkbox.setButtonTintList(ColorStateList(
            [[-16842912], [16842912]], [0xFF123456, 0xFFABCDEF]))
        self.topic = EditText(activity)
        self.topic.setVisibility(View.GONE)
        class Toggle(dynamic_proxy(CompoundButton.OnCheckedChangeListener)):
            def onCheckedChanged(inner, button, checked):
                self.topic.setVisibility(View.VISIBLE if checked else View.GONE)
        self.checkbox.setOnCheckedChangeListener(Toggle())
        self.form_layout.addView(self.checkbox)
        self.form_layout.addView(self.topic)
        self.form.addView(self.form_layout)
        self.builder = AlertDialogBuilder(activity)
        self.builder.set_title("Custom form").set_view(self.form)
        self.builder.set_positive_button("Save", self.accepted).show()
    def accepted(self, builder, which): self.set_setting("choice", which)
    def cancelled(self, builder, which): self.set_setting("choice", which)
''', encoding="utf-8")
		self.runtime = PluginRuntime()
		self.runtime.load(self.path)

	def tearDown(self):
		self.runtime.close()
		self.temp.cleanup()

	def _show(self, row=0):
		with collect_effects() as effects:
			self.runtime.invoke_setting_action("dialog", row)
		self.assertEqual(len(effects), 1)
		return effects[0]

	def test_message_buttons_route_callback_and_dismiss_callbacks(self):
		effect = self._show()
		self.assertEqual(effect["type"], "alert_dialog")
		self.assertEqual(effect["title"], "Title")
		self.assertEqual(effect["message"], "Message")
		self.assertTrue(effect["message_text_clickable"])
		self.assertEqual([button["text"] for button in effect["buttons"]], ["OK", "Cancel"])
		self.assertEqual(effect["buttons"][1]["text_color"], 0xFFE53935)
		with collect_effects() as effects:
			dispatch(self.runtime, {"op": "alert_dialog_action",
				"dialog_id": effect["dialog_id"], "which": -1})
		self.assertEqual(self.runtime._plugins["dialog"][0].get_setting("choice"), -1)
		self.assertEqual(effects, [])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effect["dialog_id"], "cancelled": False})
		plugin = self.runtime._plugins["dialog"][0]
		self.assertTrue(plugin.get_setting("dismissed"))
		self.assertIsNone(plugin.get_setting("cancel"))

	def test_view_property_animation_emits_live_qt_view_updates(self):
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		view = View()
		builder = AlertDialogBuilder(None).set_view(view)
		finished = Event()
		class Listener:
			def onAnimationEnd(self, animator):
				finished.set()
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
			view.animate().alpha(0.25).setDuration(150).setListener(
				Listener()).start()
			self.assertTrue(finished.wait(2))
		updates = [effect["alpha"] for effect in effects
			if effect.get("type") == "update_alert_view"]
		self.assertGreaterEqual(len(updates), 2)
		self.assertAlmostEqual(updates[-1], 0.25)
		self.assertTrue(any(0.25 < value < 1.0 for value in updates))
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": builder._dialog_id, "cancelled": False})

	def test_cancel_routes_cancel_and_dismiss_listeners(self):
		effect = self._show()
		dispatch(self.runtime, {"op": "alert_dialog_action",
			"dialog_id": effect["dialog_id"], "which": -2})
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effect["dialog_id"], "cancelled": True, "back": True})
		plugin = self.runtime._plugins["dialog"][0]
		self.assertEqual(plugin.get_setting("choice"), -2)
		self.assertTrue(plugin.get_setting("cancel"))
		self.assertEqual(plugin.get_setting("back"), -2)
		self.assertTrue(plugin.get_setting("dismissed"))

	def test_top_animation_new_style_is_validated_and_serialized(self):
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		builder = AlertDialogBuilder(None).set_top_animation(1, 32, True, 0)
		self.assertIs(builder.set_top_animation_is_new(True), builder)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertTrue(effects[0]["top_animation_is_new"])
		self.assertEqual(effects[0]["top_animation"]["size"], 32)
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": builder._dialog_id, "cancelled": False})
		for invalid in (1, 0, None):
			with self.subTest(invalid=invalid), self.assertRaises(TypeError):
				AlertDialogBuilder(None).set_top_animation_is_new(invalid)

	def test_unloading_plugin_emits_dialog_dismiss_effect(self):
		self._show()
		with collect_effects() as effects:
			self.runtime.unload("dialog")
		self.assertEqual(effects[0]["type"], "dismiss_alert_dialog")

	def test_progress_dialog_updates_and_cancel_callbacks(self):
		effect = self._show(row=1)
		self.assertEqual(effect["progress_style"], 1)
		self.assertEqual(effect["progress"], 15)
		self.assertEqual([(button["which"], button["text"], button["role"])
			for button in effect["buttons"]], [(-1, "Stop", "action"),
				(0, "Pause", "item")])
		with collect_effects() as effects:
			self.runtime.invoke_setting_action("dialog", 2)
		self.assertEqual(effects, [{"type": "update_alert_progress",
			"dialog_id": effect["dialog_id"], "progress": 64}])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effect["dialog_id"], "cancelled": True})
		self.assertTrue(self.runtime._plugins["dialog"][0]
			.get_setting("progress_cancel"))

	def test_progress_dialog_buttons_and_items_route_callbacks(self):
		effect = self._show(row=1)
		dispatch(self.runtime, {"op": "alert_dialog_action",
			"dialog_id": effect["dialog_id"], "which": -1})
		plugin = self.runtime._plugins["dialog"][0]
		self.assertEqual(plugin.get_setting("progress_action"), -1)
		dispatch(self.runtime, {"op": "alert_dialog_action",
			"dialog_id": effect["dialog_id"], "which": 0})
		self.assertEqual(plugin.get_setting("progress_action"), 0)
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effect["dialog_id"], "cancelled": False})

	def test_message_dialog_rejects_progress_updates(self):
		from ui.alert import AlertDialogBuilder
		with self.assertRaises(RuntimeError):
			AlertDialogBuilder(None).set_progress(50)

	def test_message_button_handle_updates_qt_button_properties(self):
		dialog = self._show()
		with collect_effects() as effects:
			self.runtime.invoke_setting_action("dialog", 3)
		self.assertEqual(self.runtime._plugins["dialog"][0]
			.get_setting("button_text"), "OK")
		self.assertEqual(effects, [
			{"type": "update_alert_button", "dialog_id": dialog["dialog_id"],
				"which": -1, "text": "Continue"},
			{"type": "update_alert_button", "dialog_id": dialog["dialog_id"],
				"which": -1, "enabled": False},
			{"type": "update_alert_button", "dialog_id": dialog["dialog_id"],
				"which": -1, "text_color": 4294901760},
		])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": dialog["dialog_id"], "cancelled": False})
		plugin = self.runtime._plugins["dialog"][0]
		self.assertIsNone(plugin.builder.get_button(-1))

	def test_theme_color_key_styles_buttons_in_native_dialog(self):
		from ui.alert import AlertDialogBuilder
		from runtime import _plugin_scope
		plugin = self.runtime._plugins["dialog"][0]
		builder = AlertDialogBuilder(None)
		builder.set_dialog_button_color_key("key_text_RedBold")
		builder.set_positive_button("Continue")
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertEqual(effects[0]["buttons"][0]["text_color"], 0xFFE53935)
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_bitmap_top_drawable_is_sent_to_desktop_dialog(self):
		from PIL import Image
		from android_telegram import _DesktopBitmap
		from elyxcore.assets import DesktopBitmapDrawable
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		builder = AlertDialogBuilder(None)
		builder.set_top_drawable(DesktopBitmapDrawable(_DesktopBitmap(
			Image.new("RGBA", (16, 8), (12, 34, 56, 255)))), 0xFF102030)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertEqual(effects[0]["top_background_color"], 0xFF102030)
		png = base64.b64decode(effects[0]["top_image_data"], validate=True)
		with Image.open(BytesIO(png)) as image:
			self.assertEqual(image.size, (16, 8))
			self.assertEqual(image.getpixel((0, 0)), (12, 34, 56, 255))
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_top_image_resource_is_mapped_to_desktop_icon(self):
		from android_telegram import _DesktopResourceId
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		resource = _DesktopResourceId(
			"org.telegram.messenger", "drawable", "ic_plugin")
		builder = AlertDialogBuilder(None).set_top_image(resource, 0xFF102030)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertEqual(effects[0]["top_image_data"], {
			"resource": int(resource), "name": "ic_plugin"})
		self.assertEqual(effects[0]["top_background_color"], 0xFF102030)
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_alert_item_icons_are_attached_to_the_matching_action(self):
		from android_telegram import _DesktopResourceId
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		first = _DesktopResourceId(
			"org.telegram.messenger", "drawable", "msg_retry")
		second = _DesktopResourceId(
			"org.telegram.messenger", "drawable", "msg_plugins")
		builder = AlertDialogBuilder(None).set_items(
			["Retry", "Plugins"], icons=[first, second])
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertEqual([button["icon"] for button in effects[0]["buttons"]], [
			{"resource": int(first), "name": "msg_retry"},
			{"resource": int(second), "name": "msg_plugins"}])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_lottie_top_drawable_keeps_animation_descriptor(self):
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		class Drawable:
			def _desktop_lottie_descriptor(self):
				return {"lottie": base64.b64encode(b'{"v":"5.7.4"}').decode("ascii"),
					"width": 32, "height": 32, "frame": 0,
					"frame_revision": 1, "playing": True, "repeat": True}
		builder = AlertDialogBuilder(None).set_top_drawable(Drawable(), 0)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertEqual(effects[0]["top_image_data"]["width"], 32)
		self.assertTrue(effects[0]["top_image_data"]["playing"])
		self.assertTrue(effects[0]["top_image_data"]["repeat"])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_android_focus_listener_is_dispatched_from_native_view_event(self):
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		seen = []
		edit = EditText()
		class FocusListener:
			def onFocusChange(self, view, has_focus):
				seen.append((view, has_focus))
		edit.setOnFocusChangeListener(FocusListener())
		builder = AlertDialogBuilder(None).set_view(edit)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertTrue(effects[0]["view"]["focus_listener"])
		self.assertEqual(dispatch(self.runtime, {
			"op": "alert_dialog_view_action",
			"dialog_id": effects[0]["dialog_id"],
			"view_id": edit.view_id,
			"action": "focus", "value": True}), {"delivered": True})
		self.assertEqual(seen, [(edit, True)])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_editor_action_listener_is_dispatched_from_native_view_event(self):
		from android.view.inputmethod import EditorInfo
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		seen = []
		edit = EditText()
		class EditorActionListener(TextView.OnEditorActionListener):
			def onEditorAction(self, view, action_id, event):
				seen.append((view, action_id, event))
				return action_id == EditorInfo.IME_ACTION_SEARCH
		edit.setImeOptions(EditorInfo.IME_ACTION_SEARCH)
		edit.setOnEditorActionListener(EditorActionListener())
		builder = AlertDialogBuilder(None).set_view(edit)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertTrue(effects[0]["view"]["editor_action_listener"])
		self.assertEqual(effects[0]["view"]["ime_options"],
			EditorInfo.IME_ACTION_SEARCH)
		self.assertEqual(dispatch(self.runtime, {
			"op": "alert_dialog_view_action",
			"dialog_id": effects[0]["dialog_id"],
			"view_id": edit.view_id,
			"action": "editor_action"}),
			{"delivered": True, "handled": True})
		self.assertEqual(seen, [(edit, EditorInfo.IME_ACTION_SEARCH, None)])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_android_touch_listener_receives_motion_event_from_native_view(self):
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		seen = []
		view = View()
		class TouchListener:
			def onTouch(self, target, event):
				seen.append((target, event.getAction(), event.getX(),
					event.getY(), event.getRawX(), event.getRawY(),
					event.getEventTime(), event.getDownTime()))
				return False
		view.setOnTouchListener(TouchListener())
		builder = AlertDialogBuilder(None).set_view(view)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertTrue(effects[0]["view"]["touch_listener"])
		payload = {"action": 0, "x": 4.5, "y": 7.25, "raw_x": 40,
			"raw_y": 70, "event_time": 1234, "down_time": 1200}
		self.assertEqual(dispatch(self.runtime, {
			"op": "alert_dialog_view_action",
			"dialog_id": effects[0]["dialog_id"], "view_id": view.view_id,
			"action": "touch", "value": payload}), {"delivered": True})
		self.assertEqual(len(seen), 1)
		self.assertIs(seen[0][0], view)
		self.assertEqual(seen[0][1:], (0, 4.5, 7.25, 40.0, 70.0, 1234, 1200))
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_android_key_listener_receives_android_key_event_from_native_view(self):
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		from android.view import KeyEvent
		plugin = self.runtime._plugins["dialog"][0]
		seen = []
		consume = [True]
		view = View()
		class KeyListener:
			def onKey(self, target, key_code, event):
				seen.append((target, key_code, event.getAction(),
					event.getUnicodeChar(), event.getCharacters(),
					event.isCtrlPressed(), event.isRepeat(),
					event.getRepeatCount()))
				return consume[0]
		view.setOnKeyListener(KeyListener())
		builder = AlertDialogBuilder(None).set_view(view)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertTrue(effects[0]["view"]["key_listener"])
		self.assertEqual(dispatch(self.runtime, {
			"op": "alert_dialog_view_action",
			"dialog_id": effects[0]["dialog_id"], "view_id": view.view_id,
			"action": "key", "value": {"action": 0, "key": ord('A'),
				"text": "A", "repeat": True, "repeat_count": 3,
				"modifiers": 0x04000000}}),
			{"delivered": True, "handled": True})
		self.assertEqual(seen, [(view, 29, KeyEvent.ACTION_DOWN, ord('A'),
			"A", True, True, 3)])
		event = KeyEvent(qt_key=0x01000000, modifiers=0x02000000)
		self.assertEqual(event.getKeyCode(), KeyEvent.KEYCODE_ESCAPE)
		self.assertEqual(KeyEvent(qt_key=0x01000012).getKeyCode(),
			KeyEvent.KEYCODE_DPAD_LEFT)
		self.assertEqual(KeyEvent(qt_key=0x01000010).getKeyCode(),
			KeyEvent.KEYCODE_MOVE_HOME)
		self.assertEqual(event.getMetaState(), KeyEvent.META_SHIFT_ON)
		self.assertEqual(event.getRepeatCount(), 0)
		self.assertEqual(KeyEvent(qt_key=ord('A'), repeat=True,
			repeat_count=3).getRepeatCount(), 3)
		self.assertEqual(KeyEvent.keyCodeToString(KeyEvent.KEYCODE_A),
			"KEYCODE_A")
		self.assertTrue(KeyEvent.isModifierKey(KeyEvent.KEYCODE_CTRL_LEFT))
		self.assertFalse(KeyEvent.isModifierKey(KeyEvent.KEYCODE_A))
		consume[0] = False
		self.assertEqual(dispatch(self.runtime, {
			"op": "alert_dialog_view_action",
			"dialog_id": effects[0]["dialog_id"], "view_id": view.view_id,
			"action": "key", "value": {"action": 1, "key": ord('A'),
				"text": "A"}}), {"delivered": True, "handled": False})
		self.assertEqual(seen[-1][2], KeyEvent.ACTION_UP)
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_android_scroll_listener_receives_native_scroll_position(self):
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		from android_views import ScrollView
		plugin = self.runtime._plugins["dialog"][0]
		seen = []
		view = ScrollView()
		class ScrollListener:
			def onScrollChange(self, target, x, y, old_x, old_y):
				seen.append((target, x, y, old_x, old_y))
		view.setOnScrollChangeListener(ScrollListener())
		builder = AlertDialogBuilder(None).set_view(view)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertTrue(effects[0]["view"]["scroll_listener"])
		with collect_effects():
			self.assertEqual(dispatch(self.runtime, {
				"op": "alert_dialog_view_action",
				"dialog_id": effects[0]["dialog_id"], "view_id": view.view_id,
				"action": "scroll", "value": {"x": 3, "y": 8,
					"width": 120, "height": 90}}), {"delivered": True})
		self.assertEqual(seen, [(view, 3, 8, 0, 0)])
		self.assertEqual((view.getScrollX(), view.getScrollY()), (3, 8))
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_android_focusable_request_and_clear_focus_are_bridged(self):
		from runtime import _plugin_scope
		from ui.alert import AlertDialogBuilder
		plugin = self.runtime._plugins["dialog"][0]
		view = View()
		self.assertFalse(view.isFocusable())
		self.assertFalse(view.requestFocus())
		view.setFocusableInTouchMode(True)
		self.assertTrue(view.isFocusable())
		self.assertTrue(view.isFocusableInTouchMode())
		self.assertTrue(view.requestFocus())
		builder = AlertDialogBuilder(None).set_view(view)
		with collect_effects() as effects, _plugin_scope(plugin):
			builder.show()
		self.assertEqual(effects[0]["view"]["focus_command"], "focus")
		self.assertEqual(dispatch(self.runtime, {
			"op": "alert_dialog_view_action", "dialog_id": effects[0]["dialog_id"],
			"view_id": view.view_id, "action": "focus", "value": True}),
			{"delivered": True})
		self.assertTrue(view.hasFocus())
		with collect_effects() as effects:
			view.clearFocus()
		self.assertEqual(effects, [{"type": "update_alert_view",
			"dialog_id": effects[0]["dialog_id"], "view_id": view.view_id,
			"focus_command": "clear"}])
		dispatch(self.runtime, {"op": "alert_dialog_closed",
			"dialog_id": effects[0]["dialog_id"], "cancelled": False})

	def test_android_custom_view_serializes_and_routes_native_actions(self):
		self.runtime.set_selected_account(0)
		effect = self._show(row=4)
		self.assertEqual(effect["view"]["type"], "scroll_view")
		layout = effect["view"]["children"][0]
		self.assertEqual(layout["type"], "linear_layout")
		divider, link, edit, checkbox, topic = layout["children"]
		self.assertIsInstance(divider["background_color"], int)
		self.assertEqual((link["type"], link["text"]),
			("text_view", "Set by replying"))
		self.assertEqual(link["gravity"], 17)
		self.assertTrue(link["links_enabled"])
		self.assertEqual(link["line_spacing_extra"], 2.0)
		self.assertEqual(link["line_spacing_multiplier"], 1.2)
		self.assertEqual(link["link_text_color"], link["text_color"])
		self.assertEqual(edit["hint"], "Destination")
		self.assertIsInstance(edit["hint_color"], int)
		self.assertEqual(edit["padding"], [4, 2, 4, 2])
		self.assertEqual(topic["visibility"], 8)
		self.assertEqual(checkbox["button_tint"]["colors"],
			[0xFF123456, 0xFFABCDEF])
		plugin = self.runtime._plugins["dialog"][0]
		self.assertEqual(plugin.input.getText().toString(), "")
		with collect_effects() as effects:
			dispatch(self.runtime, {"op": "alert_dialog_view_action",
				"dialog_id": effect["dialog_id"], "view_id": edit["id"],
				"value": "@destination"})
		self.assertEqual(plugin.input.getText(), "@destination")
		self.assertEqual(effects, [])
		with collect_effects() as effects:
			dispatch(self.runtime, {"op": "alert_dialog_view_action",
				"dialog_id": effect["dialog_id"], "view_id": checkbox["id"],
				"value": True})
		self.assertTrue(plugin.checkbox.isChecked())
		self.assertEqual(plugin.topic.getVisibility(), 0)
		self.assertTrue(any(item["type"] == "update_alert_view"
			and item["view_id"] == topic["id"]
			and item["visibility"] == 0 for item in effects))
		dispatch(self.runtime, {"op": "alert_dialog_view_action",
			"dialog_id": effect["dialog_id"], "view_id": link["id"]})
		self.assertTrue(plugin.get_setting("link_clicked"))

	def test_android_custom_view_background_changes_are_sent_after_show(self):
		from android_telegram import _AndroidDrawable
		self.runtime.set_selected_account(0)
		effect = self._show(row=4)
		plugin = self.runtime._plugins["dialog"][0]
		with collect_effects() as effects:
			plugin.form.setBackground(_AndroidDrawable.GradientDrawable())
		self.assertEqual(effects[0]["type"], "update_alert_view")
		self.assertEqual(effects[0]["view_id"], plugin.form.view_id)
		self.assertEqual(effects[0]["background"]["type"], "GradientDrawable")
		with collect_effects() as effects:
			plugin.form.setBackgroundColor(0xFF123456)
		self.assertEqual(effects, [{"type": "update_alert_view",
			"dialog_id": effect["dialog_id"], "view_id": plugin.form.view_id,
			"background": None, "background_color": 0xFF123456,
			"background_set": True}])

	def test_android_view_features_fail_with_explicit_compatibility_errors(self):
		from ui.alert import AlertDialogBuilder
		builder = AlertDialogBuilder(None)
		self.assertIs(builder.set_view(TextView(None)), builder)
		with self.assertRaises(TypeError):
			builder.set_view(object())
		with self.assertRaises(TypeError):
			builder.set_top_image(True, 0)
		for operation in (
			lambda: builder.set_top_drawable(object(), 0),
		):
			with self.subTest(operation=operation), self.assertRaises(NotImplementedError):
				operation()
		self.assertIs(builder.set_dim_enabled(False), builder)
		self.assertIs(builder.set_blurred_background(True), builder)
		with self.assertRaises(NotImplementedError):
			builder.set_dialog_button_color_key(1)


if __name__ == "__main__":
	unittest.main()
