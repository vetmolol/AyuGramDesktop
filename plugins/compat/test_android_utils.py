import io
import json
import os
import unittest
import tempfile
import contextvars
import shutil
import subprocess
import zipfile
from threading import Event
from types import SimpleNamespace
import urllib.error
from email.message import Message
from unittest.mock import patch
from pathlib import Path

from android_utils import (
    OnClickListener, OnLongClickListener, R, copy_to_clipboard,
    dispatch_ui_callback, run_on_ui_thread, run_on_ui_thread_async,
)
from desktop_effects import collect_effects
from extera_utils import lifecycle


class AndroidUtilsTests(unittest.TestCase):
    def test_media_data_controller_bridges_sticker_set_requests(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.messenger import MediaDataController
        from org.telegram.tgnet import TLRPC

        class Callback:
            def __init__(self):
                self.values = []

            def run(self, value):
                self.values.append(value)

        callback = Callback()
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                MediaDataController.getInstance(0).getStickerSet(
                    TLRPC.TL_inputStickerSetShortName("demo"), 0, False, callback)
        self.assertEqual(effects[0]["method"], "messages.getStickerSet")
        self.assertEqual(effects[0]["params"]["stickerset"], {
            "kind": "short_name", "short_name": "demo"})
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                MediaDataController.getInstance(0).loadStickersByEmojiOrName(
                    "dice", False, True)
        self.assertEqual(effects[0]["method"], "messages.getStickerSet")
        self.assertEqual(effects[0]["params"]["stickerset"], {
            "kind": "short_name", "short_name": "dice"})

    def test_exteragram_config_facade_exposes_desktop_safe_values(self):
        from android_telegram import install_modules
        install_modules()
        from com.exteragram.messenger import ExteraConfig
        self.assertFalse(ExteraConfig.squareFab)
        self.assertFalse(ExteraConfig.pluginsDevMode)
        self.assertFalse(ExteraConfig.pluginsSafeMode)
        self.assertEqual(ExteraConfig.getAvatarCorners(23), 23)

    def test_exteragram_main_menu_preferences_activity_is_resolvable(self):
        from android_telegram import install_modules
        from hook_utils import find_class
        install_modules()
        activity = find_class(
            "com.exteragram.messenger.preferences.appearance.AppNavigationPreferencesActivity")
        self.assertIsNotNone(activity)
        self.assertIsNotNone(activity.getClass())

    def test_plugin_activity_facades_expose_view_and_insets_hooks(self):
        from android_telegram import (_DesktopPluginSettingsActivity,
            install_modules)
        from hook_utils import find_class
        install_modules()
        self.assertIsNotNone(_DesktopPluginSettingsActivity.getClass()
            .getDeclaredMethod("createView"))
        universal = find_class(
            "com.exteragram.messenger.plugins.ui.components.templates.UniversalFragment")
        self.assertIsNotNone(universal.getClass().getDeclaredMethod("onInsets"))

    def test_icon_manager_installs_and_lists_icons_archive_metadata(self):
        from android_telegram import install_modules
        install_modules()
        from com.exteragram.messenger.icons import IconManager
        IconManager.INSTANCE._packs.clear()
        IconManager.INSTANCE._active = None
        archive = Path(tempfile.mkdtemp()) / "PuffyPack.icons"
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("metadata.json", json.dumps({
                "schemaVersion": 1, "packName": "Puffy Pack",
                "packId": "puffy", "version": "1.0", "icons": {}}))
        installed = IconManager.INSTANCE.handleIconPack(None, archive)
        self.assertEqual(installed["id"], "puffy")
        self.assertEqual(IconManager.INSTANCE.getActivePack()["metadata"]["packName"],
            "Puffy Pack")
        self.assertEqual(len(IconManager.INSTANCE.getInstalledPacks()), 1)
        IconManager.INSTANCE._packs.clear()
        IconManager.INSTANCE._active = None

    def test_active_icon_pack_resolves_resource_payload_for_desktop_views(self):
        from android_telegram import _DesktopResourceId, install_modules
        from android_views import ImageView
        from PIL import Image
        install_modules()
        from com.exteragram.messenger.icons import IconManager
        IconManager.INSTANCE._packs.clear()
        IconManager.INSTANCE._active = None
        archive = Path(tempfile.mkdtemp()) / "Icons.icons"
        image_data = io.BytesIO()
        Image.new("RGBA", (4, 4), (255, 0, 0, 255)).save(image_data, format="PNG")
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("metadata.json", json.dumps({
                "schemaVersion": 1, "packName": "Icons", "packId": "icons",
                "icons": {"msg_plugins": "icons/msg_plugins.png"}}))
            output.writestr("icons/msg_plugins.png", image_data.getvalue())
        IconManager.INSTANCE.handleIconPack(None, archive)
        view = ImageView()
        view.setImageResource(_DesktopResourceId("org.telegram.messenger", "drawable", "msg_plugins"))
        self.assertIn("icon_pack_data", view.serialize()["image_drawable"])
        IconManager.INSTANCE._packs.clear()
        IconManager.INSTANCE._active = None

    def test_android_view_post_and_remove_callbacks_use_desktop_ui_queue(self):
        from android_views import View

        callbacks = []
        class Handle:
            cancelled = False
            def cancel(self):
                self.cancelled = True

        handles = []
        def schedule(callback, delay=0):
            callbacks.append((callback, delay))
            handle = Handle()
            handles.append(handle)
            return handle

        class Runnable:
            calls = 0
            def run(self):
                self.calls += 1

        view = View()
        runnable = Runnable()
        with patch("android_utils.run_on_ui_thread", side_effect=schedule):
            self.assertTrue(view.post(runnable))
            callbacks[0][0]()
            self.assertEqual(runnable.calls, 1)
            self.assertTrue(view.postDelayed(runnable, 250))
            self.assertEqual(callbacks[1][1], 250)
            self.assertTrue(view.removeCallbacks(runnable))
            self.assertFalse(view.removeCallbacks(runnable))
            self.assertTrue(handles[1].cancelled)

    def test_android_resources_get_identifier_resolves_registered_names(self):
        from android_telegram import _DesktopActivityContext, install_modules
        install_modules()
        from org.telegram.messenger import R

        context = _DesktopActivityContext.instance()
        resources = context.getResources()
        self.assertEqual(context.getPackageName(), "org.telegram.messenger")
        self.assertEqual(resources.getIdentifier(
            "unknown_resource", "drawable", context.getPackageName()), 0)
        resource_id = R.drawable.msg_plugins
        self.assertEqual(resources.getIdentifier(
            "msg_plugins", "drawable", context.getPackageName()), resource_id)
        self.assertEqual(resources.getIdentifier(
            "msg_plugins", "color", context.getPackageName()), 0)

    def test_android_framework_resource_values_cover_common_dialog_constants(self):
        from android_telegram import _ANDROID_RESOURCE_STRINGS, install_modules
        install_modules()
        from android.content.res import Resources
        from android import R as AndroidR
        resources = Resources()
        self.assertEqual(resources.getString(AndroidR.string.ok), "OK")
        _ANDROID_RESOURCE_STRINGS["format_test"] = "Hello %s"
        try:
            self.assertEqual(resources.getString(
                AndroidR.string.format_test, "plugin"), "Hello plugin")
        finally:
            _ANDROID_RESOURCE_STRINGS.pop("format_test", None)
        self.assertFalse(resources.getBoolean(
            AndroidR.bool.config_enableTranslucentDecor))
        self.assertEqual(resources.getInteger(
            AndroidR.integer.config_shortAnimTime), 200)
        self.assertEqual(resources.getDimension(
            AndroidR.dimen.action_bar_default_height), 56.0)

    def test_android_utilities_common_ui_helpers(self):
        from android_telegram import AndroidUtilities, install_modules
        install_modules()
        self.assertEqual(AndroidUtilities.bold(), 1)
        self.assertEqual(AndroidUtilities.getPhotoSize(False), 800)
        self.assertEqual(AndroidUtilities.getPhotoSize(True), 1280)
        self.assertTrue(hasattr(AndroidUtilities.decelerateInterpolator,
            "getInterpolation"))

    def test_android_text_filters_layout_and_relative_spans_are_available(self):
        from android_telegram import install_modules
        install_modules()
        from android.text import InputFilter, Layout
        from android.text.style import RelativeSizeSpan

        self.assertEqual(Layout.BREAK_STRATEGY_BALANCED, 2)
        length_filter = InputFilter.LengthFilter(4)
        self.assertIsNone(length_filter.filter("xy", 0, 2, "ab", 0, 0))
        self.assertEqual(length_filter.filter("abcdef", 0, 6, "", 0, 0), "abcd")
        span = RelativeSizeSpan(0.6)
        self.assertAlmostEqual(span.getSizeChange(), 0.6)

    def test_packit_telegram_component_facades_are_resolvable(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.messenger import DocumentObject
        from org.telegram.ui.ActionBar import ActionBarMenuSubItem
        from org.telegram.ui.Cells import SlideIntChooseView
        from org.telegram.ui.Components import (
            AnimatedEmojiSpan, CircularProgressDrawable,
            CubicBezierInterpolator, ScaleStateListAnimator,
            StickerImageView, SvgHelper, Switch,
        )
        from org.telegram.ui.Stories.recorder import HintView2

        self.assertIsNone(DocumentObject.getSvgThumb(object()))
        svg_doc = type("Document", (), {"svg": "<svg></svg>"})()
        svg_thumb = DocumentObject.getSvgThumb(svg_doc)
        svg_thumb.overrideWidthAndHeight(512, 512)
        self.assertEqual((svg_thumb.width, svg_thumb.height), (512, 512))
        self.assertEqual(ActionBarMenuSubItem().item_height, None)
        options = SlideIntChooseView.Options.make(0, 1, 5, None)
        self.assertEqual((options.minimum, options.maximum), (1, 5))
        drawable = CircularProgressDrawable(0xFF00FF00)
        drawable.start()
        self.assertTrue(drawable.isRunning())
        self.assertGreaterEqual(
            CubicBezierInterpolator.EASE_OUT_QUINT.getInterpolation(0.5), 0.5)
        self.assertIs(Switch, Switch)
        self.assertEqual(AnimatedEmojiSpan(42).document_id, 42)
        self.assertIsNotNone(StickerImageView())
        self.assertTrue(hasattr(SvgHelper, "getBitmap"))
        hint = HintView2()
        hint.setText("hello")
        self.assertEqual(hint.getText(), "hello")
        ScaleStateListAnimator.apply(hint)

    def test_dalvik_loader_has_a_safe_desktop_fallback(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        from dalvik.system import DexClassLoader, InMemoryDexClassLoader

        host_loader = Context().getClassLoader()
        self.assertIsNone(host_loader.getParent())
        with self.assertRaises(LookupError):
            host_loader.loadClass("demo.HostClass")
        loader = InMemoryDexClassLoader(b"dex", host_loader)
        self.assertIs(loader.getParent(), host_loader)
        resolved = loader.loadClass("android.os.Bundle")
        self.assertEqual(resolved.getName(), "android.os.Bundle")
        with self.assertRaises(LookupError):
            loader.loadClass("kawaii.packetik.badges.BadgesNative")
        with tempfile.TemporaryDirectory() as directory:
            dex_path = Path(directory) / "payload.dex"
            dex_path.write_bytes(b"dex")
            file_loader = DexClassLoader(str(dex_path), None, None, loader)
            self.assertIs(file_loader.getParent(), loader)
            self.assertEqual(file_loader.path, str(dex_path))
            with self.assertRaises(LookupError):
                file_loader.loadClass("kawaii.packetik.badges.BadgesNative")
        with self.assertRaises(FileNotFoundError):
            DexClassLoader("missing.dex", None, None, None)

    def test_desktop_fragment_exposes_theme_resource_provider(self):
        from android_telegram import DesktopFragment, _DesktopTheme, install_modules
        install_modules()
        fragment = DesktopFragment.getInstance(0)
        self.assertIsInstance(fragment.getResourceProvider(),
            _DesktopTheme.ResourcesProvider)

    def test_view_exposes_android_over_scroll_constants(self):
        from android_telegram import install_modules
        install_modules()
        from android.view import View
        self.assertEqual(View.OVER_SCROLL_NEVER, 2)

    def test_android_window_insets_listener_is_exposed_to_plugin_imports(self):
        from android_telegram import install_modules
        install_modules()
        from android.view import View, WindowInsets

        view = View()
        received = []

        class InsetsListener(View.OnApplyWindowInsetsListener):
            def onApplyWindowInsets(self, target, insets):
                received.append((target, insets))
                return insets

        listener = InsetsListener()
        view.setOnApplyWindowInsetsListener(listener)
        self.assertIs(received[-1][0], view)
        self.assertIsInstance(received[-1][1], WindowInsets)
        self.assertEqual(received[-1][1].getInsets(
            WindowInsets.Type.navigationBars()).bottom, 0)
        view.requestApplyInsets()
        self.assertEqual(len(received), 2)

    def test_legacy_android_view_animations_are_exposed_to_plugin_imports(self):
        from android_telegram import install_modules
        install_modules()
        from android.view import View
        from android.view.animation import (AccelerateInterpolator,
            AlphaAnimation, Animation, AnimationSet, TranslateAnimation)

        self.assertTrue(issubclass(AnimationSet, Animation))
        self.assertIsInstance(AccelerateInterpolator().getInterpolation(0.5), float)
        animation = AnimationSet(True)
        interpolator = AccelerateInterpolator()
        animation.setInterpolator(interpolator)
        animation.addAnimation(TranslateAnimation(0, 0, 8, 0))
        animation.addAnimation(AlphaAnimation(0.0, 1.0))
        self.assertEqual(len(animation.getAnimations()), 2)
        self.assertTrue(all(child.getInterpolator() is interpolator
            for child in animation.getAnimations()))
        self.assertTrue(hasattr(View(), "startAnimation"))

    def test_view_fading_edge_controls_match_android_shape(self):
        from android_telegram import install_modules
        install_modules()
        from android.view import View
        view = View()
        view.setHorizontalFadingEdgeEnabled(True)
        view.setVerticalFadingEdgeEnabled(True)
        view.setFadingEdgeLength(12)
        self.assertTrue(view.isHorizontalFadingEdgeEnabled())
        self.assertTrue(view.isVerticalFadingEdgeEnabled())
        self.assertEqual(view.getFadingEdgeLength(), 12)

    def test_view_visibility_accepts_legacy_plugin_visible_value(self):
        from android_telegram import install_modules
        install_modules()
        from android.view import View
        view = View()
        view.setVisibility(1)
        self.assertEqual(view.getVisibility(), View.VISIBLE)

    def test_settings_activity_fill_items_reflection_signature(self):
        from android_telegram import install_modules
        install_modules()
        from hook_utils import find_class, get_method
        from java import jclass
        method = get_method(find_class("org.telegram.ui.SettingsActivity"),
            "fillItems", jclass("java.util.ArrayList"),
            jclass("org.telegram.ui.Components.UniversalAdapter"))
        self.assertIsNotNone(method)

    def test_universal_fragment_opens_as_desktop_dialog(self):
        from android_telegram import DesktopFragment, _DesktopUniversalFragment, install_modules
        from android_views import TextView
        from desktop_effects import collect_effects
        from plugin_settings import bind_plugin
        install_modules()

        class Delegate:
            def __init__(self):
                self.events = []
            def onFragmentCreate(self): self.events.append("create")
            def beforeCreateView(self):
                self.events.append("before")
                return TextView()
            def afterCreateView(self, view): self.events.append(("after", view))
            def onBackPressed(self):
                self.events.append("back")
                return False
            def onFragmentDestroy(self): self.events.append("destroy")

        delegate = Delegate()
        delegate.getTitle = lambda: "Delegate title"
        fragment = _DesktopUniversalFragment(delegate)
        self.assertEqual(fragment.getTitle(), "Delegate title")
        fragment.setTitle("Panel buttons")
        self.assertEqual(fragment.getTitle(), "Panel buttons")
        bar = fragment.getActionBar()
        bar.setBackgroundColor(0xFF123456)
        bar.setBackButtonContentDescription("Back to chats")
        bar.setBackButtonImage(12345)
        self.assertEqual(bar.getBackButton().drawable[1], 12345)
        with bind_plugin(SimpleNamespace(id="universal-test")):
            with collect_effects() as effects:
                self.assertTrue(DesktopFragment.getInstance(0).presentFragment(fragment))
        dialog = next(effect for effect in effects if effect.get("type") == "alert_dialog")
        self.assertEqual([event if isinstance(event, str) else event[0]
            for event in delegate.events], ["create", "before", "after"])
        fragment.createView(None)
        self.assertEqual([event if isinstance(event, str) else event[0]
            for event in delegate.events],
            ["create", "before", "after", "before", "after"])
        self.assertEqual(dialog.get("view", {}).get("children", [{}])[0]
            .get("children", [{}])[1].get("text"), "Panel buttons")
        self.assertEqual(bar.getBackButton().getContentDescription(), "Back to chats")
        with bind_plugin(SimpleNamespace(id="universal-test")):
            with collect_effects() as updates:
                fragment.setTitle("Repositories", False, 0)
        self.assertTrue(any(effect.get("type") == "update_alert_view"
            and effect.get("text") == "Repositories" for effect in updates))

        with bind_plugin(SimpleNamespace(id="universal-test")):
            with collect_effects() as effects:
                bar.getBackButton().performClick()
        self.assertTrue(any(effect.get("type") == "dismiss_alert_dialog"
            for effect in effects))
        self.assertIn("back", delegate.events)
        self.assertEqual(delegate.events[-1], "destroy")

        # Native Qt sends this callback for Esc, the window close button, and
        # other dismissals. Cleanup must remain idempotent after finishFragment.
        from ui.alert import dispatch_closed
        self.assertTrue(dispatch_closed(dialog["dialog_id"], cancelled=True, back=True)
            ["delivered"])
        self.assertEqual(delegate.events.count("destroy"), 1)

        class ConsumingDelegate(Delegate):
            def onBackPressed(self):
                self.events.append("back")
                return True
        consuming = _DesktopUniversalFragment(ConsumingDelegate())
        with bind_plugin(SimpleNamespace(id="universal-test")):
            with collect_effects():
                DesktopFragment.getInstance(0).presentFragment(consuming)
            with collect_effects() as effects:
                consuming.getActionBar().getBackButton().performClick()
        self.assertEqual(effects, [])
        self.assertNotIn("destroy", consuming.delegate.events)

    def test_asset_manager_reads_plugin_assets_and_rejects_traversal(self):
        from android_telegram import (_DesktopActivityContext,
            _DesktopAssetManager, install_modules)
        from plugin_settings import bind_plugin
        install_modules()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "assets" / "nested").mkdir(parents=True)
            (root / "assets" / "hello.txt").write_bytes(b"hello")
            (root / "assets" / "nested" / "data.bin").write_bytes(b"data")
            plugin = SimpleNamespace(id="asset-test", _asset_root=str(root))
            manager = _DesktopAssetManager()
            with bind_plugin(plugin):
                self.assertIsInstance(
                    _DesktopActivityContext.instance().getAssets(),
                    _DesktopAssetManager)
                self.assertEqual(manager.list(""), ["hello.txt", "nested"])
                self.assertEqual(manager.list("nested"), ["data.bin"])
                with manager.open("hello.txt") as stream:
                    self.assertEqual(stream.read(), b"hello")
                with manager.openFd("hello.txt") as descriptor:
                    self.assertGreaterEqual(descriptor.getFileDescriptor(), 0)
                    self.assertEqual(descriptor.getStartOffset(), 0)
                    self.assertEqual(descriptor.getLength(), 5)
                with manager.openNonAsset(0, "hello.txt") as stream:
                    self.assertEqual(stream.read(), b"hello")
                with manager.openNonAssetFd(0, "hello.txt") as descriptor:
                    self.assertEqual(descriptor.getLength(), 5)
                with self.assertRaises(ValueError):
                    manager.open("../outside.txt")

    def test_android_layout_helper_create_frame_preserves_android_params(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.ui.Components import LayoutHelper
        from android.view import Gravity
        from android.widget import FrameLayout

        params = LayoutHelper.createFrame(-1, 180, Gravity.CENTER,
            1, 2, 3, 4)
        self.assertIsInstance(params, FrameLayout.LayoutParams)
        self.assertEqual((params.width, params.height), (-1, 180))
        self.assertEqual(params.gravity, Gravity.CENTER)
        self.assertEqual(params.margins, [1, 2, 3, 4])

    def test_android_system_clock_and_log_compatibility(self):
        from android_telegram import install_modules
        install_modules()
        from android.os import Build, SystemClock
        VERSION_CODES = Build.VERSION_CODES
        from android.util import Log

        before = SystemClock.elapsedRealtime()
        SystemClock.sleep(2)
        after = SystemClock.elapsedRealtime()
        self.assertGreaterEqual(after, before)
        self.assertGreater(SystemClock.elapsedRealtimeNanos(), 0)
        self.assertGreaterEqual(SystemClock.currentThreadTimeMillis(), 0)
        self.assertEqual(VERSION_CODES.M, 23)
        self.assertEqual(VERSION_CODES.CINNAMON_BUN, 37)
        self.assertEqual(Build.VERSION.SDK_INT, 0)
        with self.assertLogs("ayugram.plugin.android.test", level="INFO") as logs:
            self.assertEqual(Log.i("test", "plugin started"), len("plugin started"))
        self.assertIn("plugin started", logs.output[0])
        self.assertEqual(Log.println(99, "test", "ignored"), -1)

    def test_android_input_type_exposes_standard_classes_and_variations(self):
        from android_telegram import install_modules
        install_modules()
        from android.text import InputType

        self.assertEqual(InputType.TYPE_MASK_CLASS, 0x0F)
        self.assertEqual(InputType.TYPE_CLASS_TEXT, 1)
        self.assertEqual(InputType.TYPE_CLASS_NUMBER, 2)
        self.assertEqual(InputType.TYPE_CLASS_PHONE, 3)
        self.assertEqual(InputType.TYPE_CLASS_DATETIME, 4)
        self.assertEqual(InputType.TYPE_TEXT_VARIATION_PASSWORD, 0x80)
        self.assertEqual(InputType.TYPE_TEXT_FLAG_MULTI_LINE, 0x20000)
        self.assertEqual(InputType.TYPE_NUMBER_FLAG_SIGNED, 0x1000)
        self.assertEqual(InputType.TYPE_NUMBER_FLAG_DECIMAL, 0x2000)
        from android_views import EditText
        edit = EditText()
        edit.setInputType(InputType.TYPE_CLASS_NUMBER
            | InputType.TYPE_NUMBER_FLAG_SIGNED
            | InputType.TYPE_NUMBER_FLAG_DECIMAL)
        self.assertEqual(edit.serialize()["input_type"], 0x3002)

    def test_android_looper_lifecycle_methods_are_desktop_safe(self):
        from android_telegram import _DesktopLooper, install_modules
        install_modules()
        from android.os import Looper

        main = Looper.getMainLooper()
        self.assertIs(Looper.myLooper(), main)
        self.assertTrue(main.isCurrentThread())
        self.assertIsNotNone(main.getThread())
        queue = main.getQueue()
        self.assertIs(Looper.myQueue(), queue)
        calls = []
        class IdleHandler:
            def queueIdle(self):
                calls.append(True)
                return False
        handler = IdleHandler()
        self.assertTrue(queue.addIdleHandler(handler))
        self.assertFalse(queue.isIdle())
        self.assertIsNone(Looper.loop())
        self.assertEqual(calls, [True])
        self.assertTrue(queue.isIdle())
        self.assertFalse(queue.removeIdleHandler(handler))
        self.assertTrue(main.quitSafely())
        self.assertTrue(main._quit_requested)
        prepared = _DesktopLooper.prepare()
        self.assertIs(Looper.myLooper(), prepared)
        with self.assertRaisesRegex(RuntimeError, "Only one Looper"):
            _DesktopLooper.prepare()
        _DesktopLooper._local.looper = None

    def test_android_bundle_typed_values_nested_bundles_and_arrays(self):
        from android_telegram import install_modules
        install_modules()
        from android.os import Bundle

        bundle = Bundle()
        bundle.putBoolean("enabled", True)
        bundle.putInt("count", 7)
        bundle.putLong("timestamp", 2**40)
        bundle.putFloat("ratio", 1.25)
        bundle.putString("label", "hello")
        bundle.putString("nullable", None)
        bundle.putStringArrayList("names", ["A", "B"])
        child = Bundle({"child": "value"})
        bundle.putBundle("nested", child)

        self.assertIs(bundle.getBoolean("enabled"), True)
        self.assertEqual(bundle.getInt("count"), 7)
        self.assertEqual(bundle.getLong("timestamp"), 2**40)
        self.assertAlmostEqual(bundle.getFloat("ratio"), 1.25)
        self.assertEqual(bundle.getString("label"), "hello")
        self.assertIsNone(bundle.getString("nullable", "fallback"))
        self.assertEqual(list(bundle.getStringArrayList("names")), ["A", "B"])
        self.assertEqual(bundle.getStringArrayList("names").size(), 2)
        self.assertEqual(bundle.getBundle("nested").getString("child"), "value")
        self.assertEqual(bundle.getInt("label", 42), 42)
        self.assertTrue(bundle.containsKey("nested"))
        self.assertEqual(bundle.size(), 8)
        self.assertEqual(bundle.clone().getString("label"), "hello")

    def test_android_parcel_and_binder_facades_round_trip(self):
        from android_telegram import install_modules
        install_modules()
        from android.os import Binder, Bundle, Parcel

        parcel = Parcel.obtain()
        parcel.writeInt(7); parcel.writeString("hello"); parcel.writeBoolean(True)
        parcel.writeByteArray(b"abc"); parcel.setDataPosition(0)
        self.assertEqual(parcel.readInt(), 7)
        self.assertEqual(parcel.readString(), "hello")
        self.assertTrue(parcel.readBoolean())
        self.assertEqual(parcel.createByteArray(), b"abc")

        parcel = Parcel.obtain(); parcel.writeBundle(Bundle({"name": "value"})); parcel.setDataPosition(0)
        self.assertEqual(parcel.readBundle().getString("name"), "value")

        binder = Binder(); owner = object(); binder.attachInterface(owner, "sample")
        self.assertIs(binder.queryLocalInterface("sample"), owner)
        self.assertIsNone(binder.queryLocalInterface("other"))
        self.assertIs(binder.asBinder(), binder)

    def test_android_media_player_lifecycle_is_stateful(self):
        from android_telegram import install_modules
        install_modules()
        from android.media import MediaPlayer

        player = MediaPlayer()
        player.setDataSource("file:///missing-preview.mp3")
        player.prepare()
        self.assertFalse(player.isPlaying())
        player.start()
        self.assertTrue(player.isPlaying())
        player.seekTo(1200)
        self.assertEqual(player.getCurrentPosition(), 1200)
        player.pause()
        self.assertFalse(player.isPlaying())
        player.release()
        with self.assertRaisesRegex(RuntimeError, "released"):
            player.start()

    def test_android_media_codec_discovery_and_lifecycle(self):
        from android_telegram import install_modules
        install_modules()
        from android.media import MediaCodec, MediaCodecList

        codecs = MediaCodecList(MediaCodecList.REGULAR_CODECS)
        self.assertGreaterEqual(codecs.getCodecCount(), 1)
        self.assertIsNotNone(MediaCodecList.findDecoderForFormat({"mime": "video/av01"}))
        av1_info = next(info for info in codecs.getCodecInfos()
            if "video/av01" in info.getSupportedTypes())
        self.assertTrue(av1_info.isSoftwareOnly())
        self.assertFalse(av1_info.isHardwareAccelerated())
        capabilities = av1_info.getCapabilitiesForType("video/av01")
        video = capabilities.getVideoCapabilities()
        self.assertEqual(video.getSupportedWidths().getUpper(), 8192)
        self.assertEqual(video.getSupportedHeights().getUpper(), 8192)
        self.assertTrue(video.isSizeSupported(3840, 2160))
        codec = MediaCodec.createDecoderByType("video/av01")
        codec.configure({"mime": "video/av01"}, None, None, 0)
        codec.start()
        self.assertEqual(codec.dequeueInputBuffer(0), 0)
        self.assertEqual(codec.dequeueOutputBuffer({}, 0), MediaCodec.INFO_TRY_AGAIN_LATER)
        codec.stop(); codec.release()

    def test_exoplayer_decoder_classes_are_available_to_java_reflection(self):
        from android_telegram import install_modules
        install_modules()
        from java.lang import Class
        from androidx.media3.exoplayer.video import MediaCodecVideoRenderer
        from androidx.media3.exoplayer.mediacodec import MediaCodecUtil, MediaCodecInfo
        from androidx.media3.exoplayer import DefaultRenderersFactory
        from com.google.android.exoplayer2.video import MediaCodecVideoRenderer as LegacyRenderer
        from com.google.android.exoplayer2.mediacodec import MediaCodecUtil as LegacyCodecUtil
        from com.google.android.exoplayer2 import DefaultRenderersFactory as LegacyFactory

        for class_name, expected_type, methods in (
            ("androidx.media3.exoplayer.video.MediaCodecVideoRenderer",
                MediaCodecVideoRenderer, ("supportsFormat", "onCodecInitialized", "onCodecError")),
            ("androidx.media3.exoplayer.mediacodec.MediaCodecUtil",
                MediaCodecUtil, ("getDecoderInfos",)),
            ("androidx.media3.exoplayer.DefaultRenderersFactory",
                DefaultRenderersFactory, ()),
            ("com.google.android.exoplayer2.video.MediaCodecVideoRenderer",
                LegacyRenderer, ("supportsFormat", "onCodecInitialized", "onCodecError")),
            ("com.google.android.exoplayer2.mediacodec.MediaCodecUtil",
                LegacyCodecUtil, ("getDecoderInfos",)),
            ("com.google.android.exoplayer2.DefaultRenderersFactory",
                LegacyFactory, ()),
        ):
            reflected = Class.forName(class_name)
            self.assertIs(reflected.target, expected_type)
            for method in methods:
                self.assertIsNotNone(reflected.getDeclaredMethod(method))
        codec_util = Class.forName("androidx.media3.exoplayer.mediacodec.MediaCodecUtil")
        self.assertIsNotNone(codec_util.getDeclaredMethod(
            "getDecoderInfos", str, bool, bool))
        factory = DefaultRenderersFactory()
        self.assertFalse(factory.enableDecoderFallback)
        factory_class = Class.forName("androidx.media3.exoplayer.DefaultRenderersFactory")
        fallback_field = factory_class.getDeclaredField("enableDecoderFallback")
        fallback_field.setAccessible(True)
        fallback_field.set(factory, True)
        self.assertTrue(factory.enableDecoderFallback)
        from base_plugin import BasePlugin, MethodHook
        from xposed import hook_method, unhook_all
        import logging
        plugin = BasePlugin()
        plugin.logger = logging.getLogger("test.renderer_factory")
        class EnableDecoderFallback(MethodHook):
            def after_hooked_method(self, param):
                field = param.thisObject.getClass().getDeclaredField(
                    "enableDecoderFallback")
                field.setAccessible(True)
                field.set(param.thisObject, True)
        try:
            hook_method(plugin, factory_class.getDeclaredConstructor(),
                EnableDecoderFallback())
            hooked_factory = DefaultRenderersFactory()
            self.assertTrue(hooked_factory.enableDecoderFallback)
        finally:
            unhook_all(plugin)
        infos = MediaCodecUtil.getDecoderInfos("video/av01", False, False)
        self.assertTrue(infos)
        self.assertIsInstance(infos[0], MediaCodecInfo)
        self.assertEqual(infos[0].name, "c2.ffmpeg.av1.decoder")
        self.assertTrue(infos[0].softwareOnly)
        self.assertFalse(infos[0].hardwareAccelerated)
        self.assertEqual(MediaCodecUtil.getDecoderInfos("video/av01", True, False), [])

    def test_android_audio_manager_volume_and_focus_facade(self):
        from android_telegram import install_modules
        install_modules()
        from android.media import AudioManager

        audio = AudioManager()
        self.assertGreater(audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC), 0)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 4, 0)
        self.assertEqual(audio.getStreamVolume(AudioManager.STREAM_MUSIC), 4)
        audio.setStreamMute(AudioManager.STREAM_MUSIC, True)
        self.assertTrue(audio.isStreamMute(AudioManager.STREAM_MUSIC))
        audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, 1, 0)
        self.assertFalse(audio.isStreamMute(AudioManager.STREAM_MUSIC))
        self.assertEqual(audio.requestAudioFocus(None, AudioManager.STREAM_MUSIC, 1), 1)

    def test_android_video_view_lifecycle_is_stateful(self):
        from android_telegram import install_modules
        install_modules()
        from android.widget import VideoView

        view = VideoView()
        prepared = []
        class Listener:
            def onPrepared(self, player): prepared.append(player)
        view.setOnPreparedListener(Listener())
        view.setVideoPath("preview.mp4")
        self.assertIs(prepared[0], view)
        view.start(); self.assertTrue(view.isPlaying())
        view.seekTo(500); self.assertEqual(view.getCurrentPosition(), 500)
        view.pause(); self.assertFalse(view.isPlaying())
        view.stopPlayback(); self.assertEqual(view.getCurrentPosition(), 0)

    def test_android_canvas_records_common_draw_operations(self):
        from android_telegram import install_modules
        install_modules()
        from android.graphics import Canvas, Paint, Path, RectF

        canvas = Canvas(320, 240); paint = Paint(Paint.ANTI_ALIAS_FLAG)
        path = Path(); path.moveTo(1, 2); path.lineTo(3, 4); path.close()
        canvas.drawColor(0xff112233); canvas.drawRect(0, 0, 10, 10, paint)
        canvas.drawPath(path, paint); canvas.translate(2, 3)
        self.assertEqual((canvas.getWidth(), canvas.getHeight()), (320, 240))
        self.assertEqual([entry[0] for entry in canvas.operations],
            ["color", "rect", "path", "translate"])
        rect = RectF(1, 2, 4, 6)
        self.assertEqual((rect.width(), rect.height()), (3.0, 4.0))

    def test_android_drawable_color_and_bounds(self):
        from android_telegram import install_modules
        install_modules()
        from android.graphics import Canvas
        from android.graphics.drawable import ColorDrawable

        drawable = ColorDrawable(0xff123456); drawable.setBounds(0, 0, 10, 10)
        drawable.setAlpha(128); canvas = Canvas(20, 20); drawable.draw(canvas)
        self.assertEqual(drawable.getColor(), 0xff123456)
        self.assertEqual(drawable.getAlpha(), 128)
        self.assertEqual(canvas.operations[0][0], "color")

    def test_android_surface_view_and_texture_facades(self):
        from android_telegram import install_modules
        install_modules()
        from android.view import Surface, SurfaceView, TextureView

        surface_view = SurfaceView(); surface = surface_view.getHolder().getSurface()
        self.assertTrue(surface.isValid()); self.assertIsInstance(surface, Surface)
        texture_view = TextureView(); self.assertIsNotNone(texture_view.getSurfaceTexture())

    def test_android_activity_window_facade(self):
        from android_telegram import install_modules
        install_modules()
        from android.app import Activity
        from android.view import Window

        activity = Activity(); window = activity.getWindow()
        self.assertIsInstance(window, Window)
        window.addFlags(Window.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS)
        window.setStatusBarColor(0xff000001); window.setNavigationBarColor(0xff000002)
        self.assertEqual(window.getStatusBarColor(), 0xff000001)
        self.assertEqual(window.getNavigationBarColor(), 0xff000002)

    def test_android_webview_navigation_facade(self):
        from android_telegram import install_modules
        install_modules()
        from android.webkit import WebView
        view = WebView(); view.getSettings().setJavaScriptEnabled(True)
        view.loadUrl("https://example.test/one"); view.loadUrl("https://example.test/two")
        self.assertTrue(view.canGoBack()); view.goBack(); self.assertEqual(view.getUrl(), "https://example.test/one")
        view.evaluateJavascript("1 + 1"); view.destroy()

    def test_android_location_manager_safe_provider_facade(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        manager = Context().getSystemService(Context.LOCATION_SERVICE)
        self.assertEqual(manager.getProviders(True), [])
        self.assertFalse(manager.isProviderEnabled("gps"))
        self.assertIsNone(manager.getLastKnownLocation("gps"))

    def test_android_vibrator_and_power_services(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        context = Context(); vibrator = context.getSystemService(Context.VIBRATOR_SERVICE)
        power = context.getSystemService(Context.POWER_SERVICE)
        self.assertFalse(vibrator.hasVibrator())
        lock = power.newWakeLock(1, "plugin"); lock.acquire(); self.assertTrue(lock.isHeld()); lock.release(); self.assertFalse(lock.isHeld())

    def test_context_class_based_system_service_lookups(self):
        from android_telegram import install_modules
        install_modules()
        from android.app import NotificationManager
        from android.content import ClipboardManager, Context
        from android.location import LocationManager
        from android.media import AudioManager
        from android.net import ConnectivityManager
        from android.net.nsd import NsdManager
        from android.os import PowerManager, Vibrator
        from android.view import LayoutInflater, WindowManager
        from android.view.inputmethod import InputMethodManager

        context = Context()
        service_classes = (
            (LayoutInflater, Context.LAYOUT_INFLATER_SERVICE),
            (ClipboardManager, Context.CLIPBOARD_SERVICE),
            (NsdManager, Context.NSD_SERVICE),
            (WindowManager, Context.WINDOW_SERVICE),
            (InputMethodManager, Context.INPUT_METHOD_SERVICE),
            (NotificationManager, Context.NOTIFICATION_SERVICE),
            (AudioManager, Context.AUDIO_SERVICE),
            (LocationManager, Context.LOCATION_SERVICE),
            (Vibrator, Context.VIBRATOR_SERVICE),
            (PowerManager, Context.POWER_SERVICE),
            (ConnectivityManager, Context.CONNECTIVITY_SERVICE),
        )
        for service_class, service_name in service_classes:
            with self.subTest(service=service_name):
                self.assertEqual(context.getSystemServiceName(service_class), service_name)
                self.assertIsInstance(context.getSystemService(service_class), service_class)
        self.assertIsNone(context.getSystemService(type("UnknownService", (), {})))
        self.assertIsNone(context.getSystemServiceName(type("UnknownService", (), {})))
        with self.assertRaisesRegex(TypeError, "service_class cannot be None"):
            context.getSystemService(None)
        with self.assertRaisesRegex(TypeError, "service_class cannot be None"):
            context.getSystemServiceName(None)

    def test_android_connectivity_service_facade(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        from android.net import ConnectivityManager, NetworkCapabilities
        manager = Context().getSystemService(Context.CONNECTIVITY_SERVICE)
        info = manager.getActiveNetworkInfo()
        self.assertIsNotNone(info)
        self.assertTrue(info.isAvailable())
        network = manager.getActiveNetwork()
        if network is not None:
            capabilities = manager.getNetworkCapabilities(network)
            self.assertTrue(capabilities.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))

    def test_android_connectivity_uses_active_interfaces_not_proxy_settings(self):
        from android_telegram import _DesktopConnectivityManager
        manager = _DesktopConnectivityManager()
        with patch("psutil.net_if_stats", return_value={
                "Loopback Pseudo-Interface": SimpleNamespace(isup=True),
                "Ethernet": SimpleNamespace(isup=False)}):
            self.assertFalse(manager.getActiveNetworkInfo().isConnected())
            self.assertIsNone(manager.getActiveNetwork())
        with patch("psutil.net_if_stats", return_value={
                "Loopback Pseudo-Interface": SimpleNamespace(isup=True),
                "Ethernet": SimpleNamespace(isup=True)}):
            self.assertTrue(manager.getActiveNetworkInfo().isConnected())

    def test_android_permission_checks_default_to_denied(self):
        from android_telegram import install_modules
        install_modules()
        from android import Manifest
        from android.app import Activity
        from android.content import Context
        from android.content.pm import PackageManager
        permission = Manifest.permission.ACCESS_FINE_LOCATION
        context = Context(); activity = Activity()
        self.assertEqual(context.checkSelfPermission(permission), PackageManager.PERMISSION_DENIED)
        self.assertEqual(activity.checkSelfPermission(permission), PackageManager.PERMISSION_DENIED)
        activity.requestPermissions([permission], 42)
        self.assertEqual(activity._last_permission_request, ([permission], 42))

    def test_package_manager_reports_bridge_app_version(self):
        from android_telegram import install_modules
        import base_plugin
        install_modules()
        from android.content import Context
        context = Context()
        original_compat_version = base_plugin.__compat_app_version__
        with patch.dict(os.environ, {"AYUGRAM_EXTERAGRAM_APP_VERSION": "13.1.1"}):
            install_modules()
            info = context.getPackageManager().getPackageInfo(
                context.getPackageName(), 0)
            self.assertEqual(info.versionName, "13.1.1")
            self.assertEqual(info.versionCode, 130101)
            self.assertEqual(base_plugin.__compat_app_version__, "13.1.1")
        with patch.dict(os.environ, {"AYUGRAM_EXTERAGRAM_APP_VERSION": "invalid"}):
            install_modules()
            info = context.getPackageManager().getPackageInfo(
                context.getPackageName(), 0)
            self.assertEqual(info.versionName, "12.9.0")
            self.assertEqual(info.versionCode, 120900)
        base_plugin.__compat_app_version__ = original_compat_version

    def test_package_manager_resolves_application_label(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        context = Context()
        manager = context.getPackageManager()
        info = manager.getApplicationInfo(context.getPackageName(), 0)
        self.assertEqual(info.loadLabel(manager), "AyuGram")
        self.assertEqual(manager.getApplicationLabel(info), "AyuGram")
        with self.assertRaisesRegex(TypeError, "application_info cannot be None"):
            manager.getApplicationLabel(None)

    def test_application_info_exposes_safe_metadata_and_version_fields(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        context = Context()
        info = context.getPackageManager().getApplicationInfo(
            context.getPackageName(), 0)
        self.assertEqual(info.packageName, context.getPackageName())
        self.assertEqual(info.metaData.size(), 0)
        self.assertEqual(info.publicSourceDir, info.sourceDir)
        self.assertEqual(info.targetSdkVersion, 35)
        package_info = context.getPackageManager().getPackageInfo(
            context.getPackageName(), 0)
        self.assertEqual(package_info.applicationInfo.longVersionCode,
            package_info.versionCode)

    def test_package_manager_returns_tintable_application_icon_facade(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        context = Context()
        manager = context.getPackageManager()
        info = manager.getApplicationInfo(context.getPackageName(), 0)
        icon = manager.getApplicationIcon(info)
        self.assertEqual(icon.getColor(), 0xFF6B7280)
        icon.setTint(0xFF123456)
        self.assertEqual(icon.getTint(), 0xFF123456)
        with self.assertRaisesRegex(TypeError, "application_info cannot be None"):
            manager.getApplicationIcon(None)

    def test_application_metadata_and_package_resources_are_safe(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        from android.content.res import Resources
        context = Context()
        manager = context.getPackageManager()
        info = manager.getApplicationInfo(context.getPackageName(), 0)
        self.assertIsNone(info.loadXmlMetaData(manager, "android.test"))
        self.assertIsInstance(manager.getResourcesForApplication(info), Resources)
        with self.assertRaisesRegex(TypeError, "application_info cannot be None"):
            manager.getResourcesForApplication(None)

    def test_package_manager_rejects_unknown_package_ids(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        from android.content.pm import PackageManager
        manager = Context().getPackageManager()
        for lookup in (manager.getPackageInfo, manager.getApplicationInfo):
            with self.subTest(lookup=lookup.__name__):
                with self.assertRaises(PackageManager.NameNotFoundException):
                    lookup("org.example.not_installed", 0)
        self.assertEqual([item.packageName for item in manager.getInstalledPackages(0)],
            ["org.telegram.messenger"])

    def test_android_resources_configuration_and_asset_manager(self):
        from android_telegram import install_modules
        install_modules()
        from android.content.res import Configuration, Resources
        resources = Resources(); configuration = resources.getConfiguration()
        self.assertIsInstance(configuration, Configuration)
        self.assertIn(configuration.orientation, (Configuration.ORIENTATION_UNDEFINED,
            Configuration.ORIENTATION_PORTRAIT, Configuration.ORIENTATION_LANDSCAPE))
        self.assertEqual(resources.getAssets().list(""), [])

    def test_android_resources_resolve_symbolic_names_and_report_unmapped_values(self):
        from android_telegram import install_modules
        install_modules()
        from android import R
        from android.content.res import Resources
        resource_id = R.string.plugin_title
        resources = Resources()
        self.assertEqual(resources.getResourceName(resource_id), "android:string/plugin_title")
        self.assertEqual(resources.getResourcePackageName(resource_id), "android")
        self.assertEqual(resources.getResourceTypeName(resource_id), "string")
        self.assertEqual(resources.getResourceEntryName(resource_id), "plugin_title")
        self.assertEqual(resources.getIdentifier("plugin_title", "string", "android"), resource_id)
        with self.assertRaisesRegex(ValueError, "No desktop string mapping"):
            resources.getString(resource_id)
        with self.assertRaisesRegex(TypeError, "Expected Android bool resource"):
            resources.getBoolean(resource_id)

    def test_android_resources_color_state_list_and_drawable_type(self):
        from android_telegram import install_modules
        install_modules()
        from android import R
        from android.content.res import Resources, ColorStateList
        resources = Resources()
        color_list = resources.getColorStateList(R.color.black)
        self.assertIsInstance(color_list, ColorStateList)
        self.assertEqual(color_list.states, ((),))
        self.assertEqual(color_list.colors, (0xFF000000,))
        self.assertEqual(ColorStateList.valueOf(0xFF123456).colors, (0xFF123456,))
        with self.assertRaisesRegex(TypeError, "Expected Android drawable resource"):
            resources.getDrawable(R.color.black)

    def test_android_media_format_and_codec_buffers(self):
        from android_telegram import install_modules
        install_modules()
        from android.media import MediaCodec, MediaFormat

        fmt = MediaFormat.createVideoFormat("video/av01", 320, 240)
        fmt.setInteger("frame-rate", 30)
        self.assertTrue(fmt.containsKey("mime"))
        self.assertEqual(fmt.getInteger("width"), 320)
        codec = MediaCodec.createDecoderByType("video/av01")
        codec.configure(fmt, None, None, 0); codec.start()
        buf = codec.getInputBuffer(codec.dequeueInputBuffer(0))
        buf.put(b"abc"); self.assertEqual(buf.array(), b"abc")
        info = MediaCodec.BufferInfo(); self.assertEqual(codec.dequeueOutputBuffer(info, 0), -1)
        codec.release()

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is required for codec decode smoke")
    def test_android_media_codec_decodes_ivf_frame_through_ffmpeg(self):
        from android_telegram import install_modules
        install_modules()
        from android.media import MediaCodec, MediaFormat

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "frame.ivf"
            subprocess.run([shutil.which("ffmpeg"), "-y", "-v", "error", "-f", "lavfi",
                "-i", "color=c=red:s=16x16:d=0.1", "-c:v", "libaom-av1",
                "-frames:v", "1", "-f", "ivf", str(path)], check=True)
            payload = path.read_bytes()
        codec = MediaCodec.createDecoderByType("video/av01")
        codec.configure(MediaFormat.createVideoFormat("video/av01", 16, 16), None, None, 0)
        codec.start(); codec.getInputBuffer(0).put(payload)
        codec.queueInputBuffer(0, 0, len(payload), 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
        info = MediaCodec.BufferInfo()
        self.assertEqual(codec.dequeueOutputBuffer(info, 0), 0)
        self.assertGreater(info.size, 0)
        self.assertEqual(len(codec.getOutputBuffer(0).array()), info.size)
        codec.release()

    def test_java_nio_byte_buffer_round_trip(self):
        from android_telegram import install_modules
        install_modules()
        from java.nio import ByteBuffer

        wrapped = ByteBuffer.wrap(b"abc")
        self.assertEqual(wrapped.remaining(), 3)
        self.assertEqual(wrapped.get(bytearray(3)), bytearray(b"abc"))
        allocated = ByteBuffer.allocate(4)
        allocated.put(b"xy").flip()
        self.assertEqual(allocated.array(), b"xy\0\0")

    def test_androidx_media3_exoplayer_lifecycle_facade(self):
        from android_telegram import install_modules
        install_modules()
        from androidx.media3.common import MediaItem, MimeTypes
        from androidx.media3.exoplayer import ExoPlayer

        item = MediaItem.Builder().setUri("file:///preview.av1").setMimeType(MimeTypes.VIDEO_AV1).build()
        self.assertEqual(MimeTypes.VIDEO_AV1, "video/av01")
        player = ExoPlayer.Builder(None).build()
        player.setMediaItem(item); player.prepare()
        self.assertEqual(player.getPlaybackState(), player.STATE_READY)
        surface = object(); player.setVideoSurface(surface); player.clearVideoSurface(surface)
        player.setVideoSurfaceView(surface); player.clearVideoSurfaceView(surface)
        player.play(); self.assertTrue(player.isPlaying())
        player.pause(); self.assertFalse(player.isPlaying())
        player.release()

    def test_android_app_lifecycle_facades(self):
        from android_telegram import install_modules
        install_modules()
        from android.app import Activity, Dialog, Notification, PendingIntent

        activity = Activity(); activity.onCreate(None)
        self.assertIs(activity.getApplicationContext(), activity)
        activity.finish(); self.assertTrue(activity.isFinishing())
        dialog = Dialog(); dialog.show(); self.assertTrue(dialog.isShowing()); dialog.dismiss()
        notification = Notification.Builder(activity).setContentTitle("title").build()
        self.assertEqual(notification.values["title"], "title")
        self.assertIsNotNone(PendingIntent.getActivity(activity, 0, None, 0))

    def test_android_context_system_services_notification_and_audio(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        from android.app import Notification

        context = Context()
        manager = context.getSystemService(Context.NOTIFICATION_SERVICE)
        audio = context.getSystemService(Context.AUDIO_SERVICE)
        with collect_effects() as effects:
            manager.notify(7, Notification.Builder(context).setContentText("hello").build())
        self.assertEqual(effects, [{"type": "bulletin", "text": "hello",
            "kind": "info", "duration": 3500}])
        self.assertEqual(len(manager.getActiveNotifications()), 1)
        self.assertIsNotNone(audio)
        manager.cancel(7); self.assertEqual(manager.getActiveNotifications(), [])

    def test_android_context_start_activity_opens_view_urls_through_host(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context, Intent
        from android.net import Uri

        context = Context()
        for url in ("https://example.test/path", "tg://resolve?domain=example"):
            with self.subTest(url=url), collect_effects() as effects:
                self.assertIsNone(context.startActivity(
                    Intent(Intent.ACTION_VIEW, Uri.parse(url))))
            self.assertEqual(effects, [{"type": "open_url", "url": url}])
        with collect_effects() as effects:
            with self.assertRaises(NotImplementedError):
                context.startActivity(Intent(Intent.ACTION_SEND, Uri.parse(
                    "https://example.test/path")))
        self.assertEqual(effects, [])
        with self.assertRaisesRegex(ValueError, "must use http, https, or tg"):
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(
                "file:///private.txt")))

    def test_android_fragment_transaction_lifecycle(self):
        from android_telegram import install_modules
        install_modules()
        from android.app import Activity, Fragment
        activity = Activity(); fragment = Fragment()
        transaction = activity.getFragmentManager().beginTransaction()
        transaction.add(1, fragment).commit()
        self.assertTrue(fragment.isAdded())
        self.assertIs(fragment.getActivity(), activity)
        self.assertIs(activity.getFragmentManager().findFragmentById(1), fragment)

    def test_androidx_fragment_activity_and_dialog_facades(self):
        from android_telegram import install_modules
        install_modules()
        from androidx.appcompat.app import AppCompatActivity
        from androidx.fragment.app import DialogFragment

        activity = AppCompatActivity(); self.assertIs(activity.getSupportFragmentManager(), activity.getFragmentManager())
        dialog = DialogFragment(); dialog.show(activity.getSupportFragmentManager(), "sample")
        self.assertTrue(dialog.getDialog().isShowing()); dialog.dismiss(); self.assertFalse(dialog.getDialog().isShowing())

    def test_androidx_back_dispatcher_supports_java_subclass_callbacks(self):
        from android_telegram import _DesktopActivityContext, install_modules
        install_modules()
        from androidx.activity import OnBackPressedCallback
        from androidx.appcompat.app import AppCompatActivity
        from extera_utils.classes import Base, java_subclass, joverride

        handled = []

        @java_subclass(OnBackPressedCallback)
        class Callback(Base):
            @joverride()
            def handleOnBackPressed(self):
                handled.append("back")

        activity = AppCompatActivity()
        callback = Callback.new_instance(True)
        dispatcher = activity.getOnBackPressedDispatcher()
        dispatcher.addCallback(activity, callback.java)
        self.assertTrue(dispatcher.hasEnabledCallbacks())
        self.assertIsNone(dispatcher.addCallback(callback.java))
        activity.onBackPressed()
        self.assertEqual(handled, ["back"])

        callback.java.setEnabled(False)
        self.assertFalse(dispatcher.hasEnabledCallbacks())
        activity.onBackPressed()
        self.assertTrue(activity.isFinishing())
        callback.java.setEnabled(True)
        self.assertFalse(dispatcher.hasEnabledCallbacks())
        callback.remove()
        self.assertFalse(dispatcher.hasEnabledCallbacks())

        context = _DesktopActivityContext.instance()
        context_callback = Callback.new_instance(True)
        context_dispatcher = context.getOnBackPressedDispatcher()
        context_dispatcher.addCallback(context, context_callback.java)
        context.onBackPressed()
        self.assertEqual(handled, ["back", "back"])
        context_callback.remove()

    def test_native_back_dispatch_is_plugin_scoped_and_unload_cleans_callbacks(self):
        from android_telegram import _DesktopActivityContext, install_modules
        from runtime import PluginRuntime
        from worker import dispatch
        install_modules()

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = PluginRuntime()
            try:
                for plugin_id in ("back_one", "back_two"):
                    (root / f"{plugin_id}.plugin").write_text(f'''
from base_plugin import BasePlugin
from androidx.activity import OnBackPressedCallback
from extera_utils.classes import Base, java_subclass, joverride
from android_telegram import _DesktopActivityContext
__id__ = {plugin_id!r}
__name__ = {plugin_id!r}
class Plugin(BasePlugin):
    def on_plugin_load(self):
        plugin = self
        @java_subclass(OnBackPressedCallback)
        class BackCallback(Base):
            @joverride()
            def handleOnBackPressed(self):
                plugin.set_setting("handled", True)
        self._back_callback = BackCallback.new_instance(True)
        context = _DesktopActivityContext.instance()
        context.getOnBackPressedDispatcher().addCallback(
            context, self._back_callback.java)
''', encoding="utf-8")
                    runtime.load(root / f"{plugin_id}.plugin",
                        dependency_requirements=[])

                self.assertTrue(dispatch(runtime, {"op": "dispatch_back_pressed",
                    "id": "back_one"}))
                self.assertTrue(runtime._plugins["back_one"][0]
                    .get_setting("handled"))
                self.assertIsNone(runtime._plugins["back_two"][0]
                    .get_setting("handled"))

                runtime.unload("back_one")
                self.assertFalse(dispatch(runtime, {"op": "dispatch_back_pressed",
                    "id": "back_one"}))
                self.assertTrue(dispatch(runtime, {"op": "dispatch_back_pressed",
                    "id": "back_two"}))
                self.assertTrue(runtime._plugins["back_two"][0]
                    .get_setting("handled"))
            finally:
                runtime.close()

    def test_android_provider_settings_round_trip(self):
        from android_telegram import install_modules
        install_modules()
        from android.provider import Settings
        self.assertTrue(Settings.Secure.putString(None, "demo", "value"))
        self.assertEqual(Settings.Secure.getString(None, "demo"), "value")
        Settings.System.putInt(None, "count", 7)
        self.assertEqual(Settings.System.getInt(None, "count", 0), 7)
        self.assertEqual(Settings.Global.getFloat(None, "missing", 1.5), 1.5)

    def test_android_intent_extras_use_bundle_semantics(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Intent
        from android.os import Bundle

        intent = Intent("example.action")
        self.assertIsNone(intent.getExtras())
        intent.putExtra("count", 12).putExtra("enabled", True)
        nested = Bundle({"name": "nested"})
        intent.putExtra("nested", nested)
        self.assertEqual(intent.getIntExtra("count", -1), 12)
        self.assertIs(intent.getBooleanExtra("enabled"), True)
        self.assertEqual(intent.getBundleExtra("nested").getString("name"), "nested")
        self.assertTrue(intent.hasExtra("count"))
        self.assertEqual(intent.getExtras().size(), 3)
        intent.removeExtra("count")
        self.assertFalse(intent.hasExtra("count"))
        intent.replaceExtras(Bundle({"replacement": "yes"}))
        self.assertEqual(intent.getStringExtra("replacement"), "yes")

    def test_android_handler_dispatches_and_cancels_message_callbacks(self):
        from android_telegram import install_modules
        install_modules()
        from android.os import Handler, Message

        dispatched = []
        queued = []

        class RecordingHandler(Handler):
            def handleMessage(self, message):
                dispatched.append((message.what, message.arg1,
                    message.arg2, message.obj, message.getData().getString("k")))

        def schedule(callback, *_args):
            queued.append(callback)

        def cancel(callback):
            if callback in queued:
                queued.remove(callback)

        handler = RecordingHandler()
        token = object()
        with patch("android_telegram.AndroidUtilities.runOnUIThread",
                side_effect=schedule), patch(
                "android_telegram.AndroidUtilities.cancelRunOnUIThread",
                side_effect=cancel):
            removed = handler.obtainMessage(4, 1, 2, token)
            removed.getData().putString("k", "removed")
            self.assertTrue(handler.sendMessage(removed))
            self.assertTrue(handler.hasMessages(4, token))
            handler.removeMessages(4, token)
            self.assertFalse(handler.hasMessages(4))
            self.assertEqual(queued, [])

            sent = Message.obtain(handler, 5, "keep")
            sent.getData().putString("k", "value")
            self.assertIs(sent.sendToTarget(), True)
            self.assertEqual(len(queued), 1)
            queued.pop(0)()
            self.assertEqual(dispatched, [(5, 0, 0, "keep", "value")])
            self.assertFalse(handler.hasMessages(5))

            cancelled_token = object()
            retained_token = object()
            self.assertTrue(handler.sendMessage(
                handler.obtainMessage(6, cancelled_token)))
            self.assertTrue(handler.sendMessage(
                handler.obtainMessage(6, retained_token)))
            handler.removeCallbacksAndMessages(cancelled_token)
            self.assertFalse(handler.hasMessages(6, cancelled_token))
            self.assertTrue(handler.hasMessages(6, retained_token))
            self.assertEqual(len(queued), 1)
            queued.pop(0)()
            self.assertEqual(dispatched[-1], (6, 0, 0, retained_token, None))

    def test_android_sparse_arrays_sort_keys_and_support_mutation(self):
        from android_telegram import install_modules
        install_modules()
        from android.util import LongSparseArray, SparseArray

        values = SparseArray(3)
        values.put(10, "ten")
        values.append(30, "thirty")
        values.put(-4, "minus")
        values.append(20, "twenty")
        self.assertEqual(values.size(), 4)
        self.assertEqual([values.keyAt(i) for i in range(values.size())],
            [-4, 10, 20, 30])
        self.assertEqual(values.indexOfKey(20), 2)
        self.assertEqual(values.indexOfValue("thirty"), 3)
        self.assertEqual(values.get(99, "fallback"), "fallback")
        values.setValueAt(0, "negative")
        self.assertEqual(values.get(-4), "negative")
        clone = values.clone()
        values.removeAtRange(1, 2)
        self.assertEqual([values.keyAt(i) for i in range(values.size())],
            [-4, 30])
        self.assertEqual(clone.size(), 4)
        values.delete(30)
        values.remove(-4)
        self.assertTrue(values.isEmpty())
        with self.assertRaises(IndexError):
            clone.keyAt(-1)
        with self.assertRaises(TypeError):
            values.put(True, "bad")

        longs = LongSparseArray()
        longs.put(1 << 40, "large")
        self.assertEqual(longs.get(1 << 40), "large")
        with self.assertRaises(OverflowError):
            SparseArray().put(1 << 40, "too large")

    def test_android_base64_flags_padding_wrapping_and_ranges(self):
        from android_telegram import install_modules
        install_modules()
        from android.util import Base64

        self.assertEqual(Base64.encodeToString(b"foo", Base64.DEFAULT),
            "Zm9v\n")
        flags = Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING
        encoded = Base64.encodeToString(b"\xfb\xff", flags)
        self.assertEqual(encoded, "-_8")
        self.assertEqual(Base64.decode(encoded, flags), b"\xfb\xff")
        self.assertEqual(Base64.decode(" YWJj\r\n", Base64.DEFAULT), b"abc")
        self.assertEqual(Base64.encodeToString(b"abcd", 1, 3,
            Base64.NO_WRAP), "YmNk")
        self.assertEqual(Base64.decode(b"xYWJjz", 1, 4, Base64.NO_WRAP), b"abc")
        wrapped = Base64.encodeToString(b"x" * 57, Base64.DEFAULT)
        self.assertEqual(len(wrapped), 77)
        self.assertTrue(wrapped.endswith("\n"))
        crlf = Base64.encodeToString(b"foo", Base64.CRLF)
        self.assertEqual(crlf, "Zm9v\r\n")
        with self.assertRaises(ValueError):
            Base64.decode("YQ=", Base64.DEFAULT)
        with self.assertRaises(ValueError):
            Base64.decode("A", Base64.DEFAULT)

    def test_android_base64_streams_round_trip_and_respect_no_close(self):
        from android_telegram import install_modules
        install_modules()
        from android.util import Base64, Base64InputStream, Base64OutputStream

        target = io.BytesIO()
        output = Base64OutputStream(target,
            Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_CLOSE)
        output.write(b"binary ")
        output.write(0xff)
        output.write(b"payload", 0, 7)
        output.close()
        self.assertFalse(target.closed)
        encoded = target.getvalue()
        self.assertEqual(encoded, b"YmluYXJ5IP9wYXlsb2Fk")

        source = io.BytesIO(encoded)
        decoded = Base64InputStream(source,
            Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_CLOSE)
        self.assertEqual(decoded.available(), len(encoded))
        buffer = bytearray(32)
        self.assertTrue(decoded.markSupported())
        decoded.mark()
        count = decoded.read(buffer, 3, 6)
        self.assertEqual(buffer[3:3 + count], b"binary")
        decoded.reset()
        self.assertEqual(decoded.skip(6), 6)
        self.assertEqual(decoded.read(), b" \xffpayload")
        self.assertEqual(decoded.read(buffer), -1)
        decoded.close()
        self.assertFalse(source.closed)

        class OutputTarget:
            def __init__(self):
                self.data = bytearray()
                self.closed = False

            def write(self, data):
                self.data.extend(data)

            def flush(self):
                pass

            def close(self):
                self.closed = True

        wrapped_target = OutputTarget()
        wrapped = Base64OutputStream(wrapped_target, Base64.DEFAULT)
        payload = b"z" * 57
        for byte in payload:
            wrapped.write(byte)
            self.assertLessEqual(len(wrapped._pending), 2)
        wrapped.close()
        self.assertEqual(bytes(wrapped_target.data),
            Base64.encode(payload, Base64.DEFAULT))
        self.assertTrue(wrapped_target.closed)

    def test_media_metadata_retriever_reads_metadata_and_preview(self):
        from android_telegram import install_modules, jclass
        install_modules()
        MediaMetadataRetriever = jclass("android.media.MediaMetadataRetriever")
        self.assertEqual(MediaMetadataRetriever.getName(),
            "android.media.MediaMetadataRetriever")
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir, "sample.mp4")
            path.write_bytes(b"video")
            png = io.BytesIO()
            Image.new("RGB", (3, 2), "red").save(png, format="PNG")
            probe = {
                "format": {"duration": "2.5", "format_name": "mov,mp4",
                    "tags": {"title": "sample", "artist": "artist"}},
                "streams": [{"codec_type": "video", "width": 640,
                    "height": 360, "bit_rate": "1200",
                    "side_data_list": [{"rotation": 90}]},
                    {"codec_type": "audio", "codec_name": "aac"}],
            }
            with patch("android_telegram.shutil.which",
                    side_effect=["ffprobe", "ffmpeg", "ffmpeg"]), patch(
                    "android_telegram.subprocess.run", side_effect=[
                        SimpleNamespace(stdout=json.dumps(probe)),
                        SimpleNamespace(stdout=png.getvalue()),
                        SimpleNamespace(stdout=png.getvalue())]) as run:
                retriever = MediaMetadataRetriever()
                retriever.setDataSource(str(path))
                self.assertEqual(retriever.extractMetadata(
                    MediaMetadataRetriever.METADATA_KEY_DURATION), "2500")
                self.assertEqual(retriever.extractMetadata(
                    MediaMetadataRetriever.METADATA_KEY_TITLE), "sample")
                self.assertEqual(retriever.extractMetadata(
                    MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH), "640")
                self.assertEqual(retriever.extractMetadata(
                    MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT), "360")
                self.assertEqual(retriever.extractMetadata(
                    MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION), "90")
                self.assertEqual(retriever.extractMetadata(
                    MediaMetadataRetriever.METADATA_KEY_MIMETYPE), "video/mp4")
                self.assertEqual(retriever.extractMetadata(
                    MediaMetadataRetriever.METADATA_KEY_NUM_TRACKS), "2")
                frame = retriever.getFrameAtTime()
                self.assertEqual((frame.getWidth(), frame.getHeight()), (3, 2))
                frame.recycle()
                frame = retriever.getScaledFrameAtTime(0,
                    MediaMetadataRetriever.OPTION_CLOSEST, 3, 2)
                self.assertEqual((frame.getWidth(), frame.getHeight()), (3, 2))
                self.assertEqual(frame._require_image().getpixel((0, 0)),
                    (255, 0, 0))
                frame.recycle()
                self.assertEqual(run.call_count, 3)
                with self.assertRaises(ValueError):
                    retriever.getFrameAtTime(0, 9)
                retriever.release()
                with self.assertRaises(RuntimeError):
                    retriever.extractMetadata(
                        MediaMetadataRetriever.METADATA_KEY_DURATION)

    def test_media_metadata_retriever_remote_source_preserves_headers(self):
        from android_telegram import install_modules, jclass
        install_modules()
        MediaMetadataRetriever = jclass("android.media.MediaMetadataRetriever")
        from PIL import Image
        png = io.BytesIO()
        Image.new("RGB", (2, 2), "blue").save(png, format="PNG")
        probe = {
            "format": {"duration": "1.25", "format_name": "mov,mp4"},
            "streams": [{"codec_type": "video", "width": 640,
                "height": 360}],
        }
        url = "https://cdn.example.test/video/clip.mp4?token=abc"
        headers = {"Authorization": "Bearer token", "X-Source": "plugin"}
        with patch("android_telegram.shutil.which",
                side_effect=["ffprobe", "ffmpeg"]), patch(
                "android_telegram.subprocess.run", side_effect=[
                    SimpleNamespace(stdout=json.dumps(probe)),
                    SimpleNamespace(stdout=png.getvalue())]) as run:
            retriever = MediaMetadataRetriever()
            retriever.setDataSource(url, headers)
            self.assertEqual(retriever.extractMetadata(
                MediaMetadataRetriever.METADATA_KEY_MIMETYPE), "video/mp4")
            frame = retriever.getFrameAtTime(2_000_000)
            self.assertEqual((frame.getWidth(), frame.getHeight()), (2, 2))
            frame.recycle()

            probe_args = run.call_args_list[0].args[0]
            self.assertEqual(probe_args[-1], url)
            self.assertEqual(probe_args[probe_args.index("-headers") + 1],
                "Authorization: Bearer token\r\nX-Source: plugin\r\n")
            frame_args = run.call_args_list[1].args[0]
            self.assertEqual(frame_args[frame_args.index("-i") + 1], url)
            self.assertEqual(frame_args[frame_args.index("-headers") + 1],
                "Authorization: Bearer token\r\nX-Source: plugin\r\n")
            retriever.release()
            self.assertEqual(retriever._headers, {})

    def test_media_metadata_retriever_rejects_header_injection(self):
        from android_telegram import install_modules, jclass
        install_modules()
        MediaMetadataRetriever = jclass("android.media.MediaMetadataRetriever")
        retriever = MediaMetadataRetriever()
        with self.assertRaises(ValueError):
            retriever.setDataSource("https://cdn.example.test/video.mp4",
                {"X-Test\r\nInjected": "value"})

    def test_media_metadata_retriever_context_file_uri_overload(self):
        from android_telegram import (
            _DesktopActivityContext, install_modules, jclass,
        )
        install_modules()
        MediaMetadataRetriever = jclass("android.media.MediaMetadataRetriever")
        Uri = jclass("android.net.Uri")
        context = _DesktopActivityContext.instance()
        probe = {"format": {"duration": "1.25"}, "streams": []}
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir, "local.mp4")
            path.write_bytes(b"video")
            with patch("android_telegram.shutil.which",
                    return_value="ffprobe"), patch(
                    "android_telegram.subprocess.run",
                    return_value=SimpleNamespace(stdout=json.dumps(probe))) as run:
                retriever = MediaMetadataRetriever()
                retriever.setDataSource(context, Uri.parse(path.as_uri()))
                self.assertEqual(retriever.extractMetadata(
                    MediaMetadataRetriever.METADATA_KEY_DURATION), "1250")
                self.assertEqual(run.call_args.args[0][-1], str(path))

        retriever = MediaMetadataRetriever()
        with self.assertRaisesRegex(NotImplementedError, "file and HTTP\(S\)"):
            retriever.setDataSource(context,
                Uri.parse("content://media/external/video/1"))

    def test_packit_drawable_fallback_context_chain(self):
        from android_telegram import (
            _DesktopActivityContext, ApplicationLoader, install_modules,
        )
        install_modules()
        from org.telegram.messenger import R as TelegramR
        from android.graphics import PorterDuff

        context = _DesktopActivityContext.instance()
        resource_id = TelegramR.drawable.msg_plugins
        drawable = context.getResources().getDrawable(
            resource_id, context.getTheme())
        drawable.mutate().setColorFilter(0xFF123456, PorterDuff.Mode.SRC_IN)

        self.assertIs(context.getApplicationContext(),
            ApplicationLoader.applicationContext)
        self.assertEqual(drawable.resource_name, "msg_plugins")
        self.assertEqual(drawable.color_filter, 0xFF123456)
        self.assertEqual(drawable.color_filter_mode, PorterDuff.Mode.SRC_IN)

    def test_packit_text_watcher_and_horizontal_scroller(self):
        from android_telegram import install_modules
        install_modules()
        from android.text import TextWatcher
        from android.widget import HorizontalScrollView, TextView
        from java import dynamic_proxy
        seen = []
        class Watcher(dynamic_proxy(TextWatcher)):
            def beforeTextChanged(self, text, start, count, after):
                seen.append(("before", str(text), start, count, after))
            def onTextChanged(self, text, start, before, count):
                seen.append(("change", str(text), start, before, count))
            def afterTextChanged(self, text):
                seen.append(("after", str(text)))
        view = TextView()
        watcher = Watcher()
        view.addTextChangedListener(watcher)
        view.setText("query")
        self.assertEqual(seen, [
            ("before", "", 0, 0, 5), ("change", "query", 0, 0, 5),
            ("after", "query")])
        view.removeTextChangedListener(watcher)
        view.setText("ignored")
        self.assertEqual(len(seen), 3)
        scroll = HorizontalScrollView()
        scroll.setFillViewport(True)
        scroll.setHorizontalScrollBarEnabled(False)
        self.assertEqual(scroll.serialize()["type"], "horizontal_scroll_view")
        self.assertFalse(scroll.serialize()["horizontal_scrollbar_enabled"])

    def test_android_animator_callbacks_and_object_property_endpoint(self):
        from android_telegram import install_modules
        install_modules()
        from android.animation import Animator, ObjectAnimator, ValueAnimator
        from android.widget import TextView
        from java import dynamic_proxy
        seen = []
        scopes = []
        plugin_scope = contextvars.ContextVar("animator_plugin_scope", default=None)
        plugin_scope.set("active-plugin")
        class Update(dynamic_proxy(ValueAnimator.AnimatorUpdateListener)):
            def onAnimationUpdate(self, animator):
                seen.append(animator.getAnimatedValue())
                scopes.append(plugin_scope.get())
        class End(dynamic_proxy(Animator.AnimatorListener)):
            def onAnimationStart(self, animator, *args):
                seen.append("start")
            def onAnimationEnd(self, animator, *args):
                seen.append("end")
            def onAnimationCancel(self, animator, *args):
                pass
            def onAnimationRepeat(self, animator, *args):
                pass
        view = TextView()
        ObjectAnimator.ofFloat(view, "alpha", 0.2, 0.75).setDuration(0).start()
        self.assertEqual(view.alpha, 0.75)
        finished = Event()
        class Finishes(End):
            def onAnimationEnd(self, animator, *args):
                super().onAnimationEnd(animator, *args)
                finished.set()
        animator = (ValueAnimator.ofInt(0, 4).setDuration(300)
            .addUpdateListener(Update()).addListener(Finishes()))
        animator.start()
        self.assertTrue(finished.wait(2))
        self.assertEqual(seen[0], "start")
        self.assertEqual(seen[-2:], [4, "end"])
        self.assertTrue(any(isinstance(value, int) and 0 < value < 4
            for value in seen))
        self.assertIn("active-plugin", scopes)
        self.assertFalse(animator.isRunning())
        self.assertFalse(animator.isStarted())

    def test_android_animator_repeat_reverse_and_sequential_set(self):
        from android_telegram import install_modules
        install_modules()
        from android.animation import AnimatorSet, ValueAnimator
        from java import dynamic_proxy
        events = []

        class Update(dynamic_proxy(ValueAnimator.AnimatorUpdateListener)):
            def __init__(self, name):
                self.name = name
            def onAnimationUpdate(self, animator):
                events.append((self.name, animator.getAnimatedValue()))

        class End(dynamic_proxy(ValueAnimator.AnimatorListener)):
            def __init__(self, name):
                self.name = name
            def onAnimationStart(self, animator, *args):
                events.append((self.name, "start"))
            def onAnimationEnd(self, animator, *args):
                events.append((self.name, "end"))
            def onAnimationCancel(self, animator, *args):
                events.append((self.name, "cancel"))
            def onAnimationRepeat(self, animator, *args):
                events.append((self.name, "repeat"))

        first_done = Event()
        second_done = Event()
        first = (ValueAnimator.ofInt(0, 10).setDuration(50)
            .setRepeatCount(1).setRepeatMode(ValueAnimator.REVERSE)
            .addUpdateListener(Update("first")).addListener(End("first")))
        second = (ValueAnimator.ofInt(20, 30).setDuration(40)
            .addUpdateListener(Update("second")))
        class SecondEnd(End):
            def onAnimationEnd(self, animator, *args):
                super().onAnimationEnd(animator, *args)
                second_done.set()
        second.addListener(SecondEnd("second"))
        first.addListener(type("FirstEnd", (End,), {
            "onAnimationEnd": lambda self, animator, *args: (
                End.onAnimationEnd(self, animator, *args), first_done.set())
        })("first"))
        sequence = AnimatorSet().playSequentially(first, second)
        sequence.start()
        self.assertTrue(first_done.wait(2))
        self.assertTrue(second_done.wait(2))
        self.assertLess(events.index(("first", "end")),
            events.index(("second", "start")))
        self.assertIn(("first", "repeat"), events)
        values = [value for name, value in events if name == "first"
            and isinstance(value, int)]
        self.assertIn(10, values)
        self.assertEqual(values[-1], 0)

    def test_android_animator_set_together_waits_for_all_children(self):
        from android_telegram import install_modules
        install_modules()
        from android.animation import AnimatorSet, ValueAnimator
        from java import dynamic_proxy
        finished = Event()
        events = []

        class End(dynamic_proxy(ValueAnimator.AnimatorListener)):
            def __init__(self, name):
                self.name = name
            def onAnimationStart(self, animator, *args):
                events.append((self.name, "start"))
            def onAnimationEnd(self, animator, *args):
                events.append((self.name, "end"))
            def onAnimationCancel(self, animator, *args):
                pass
            def onAnimationRepeat(self, animator, *args):
                pass

        first = ValueAnimator.ofInt(0, 1).setDuration(35).addListener(End("short"))
        second = ValueAnimator.ofInt(0, 1).setDuration(110).addListener(End("long"))
        class SetEnd(End):
            def onAnimationEnd(self, animator, *args):
                events.append((self.name, "end"))
                finished.set()
        sequence = AnimatorSet().playTogether(first, second).setStartDelay(150)
        sequence.addListener(SetEnd("set")).start()
        self.assertTrue(sequence.isStarted())
        self.assertFalse(sequence.isRunning())
        self.assertTrue(finished.wait(2))
        self.assertLess(events.index(("short", "end")),
            events.index(("long", "end")))
        self.assertGreater(events.index(("set", "end")),
            events.index(("long", "end")))

    def test_packit_button_with_counter_view_subset(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.ui.Stories.recorder import ButtonWithCounterView
        from android.widget import Button
        view = ButtonWithCounterView(None, True, None)
        view.setRound()
        view.setNeutral()
        view.setText("Close", False)
        self.assertIsInstance(view, Button)
        self.assertEqual(view.getText(), "Close")
        self.assertTrue(view.rounded)
        self.assertTrue(view.neutral)

    def test_exteragram_plugins_controller_settings_api(self):
        from types import SimpleNamespace
        from android_telegram import _DesktopPluginsController
        plugin = SimpleNamespace(id="settings_api_plugin", values={"enabled": True})
        plugin.export_settings = lambda: dict(plugin.values)
        plugin.set_setting = lambda key, value: plugin.values.__setitem__(key, value)
        plugin.import_settings = lambda values: setattr(plugin, "values", dict(values))
        runtime = SimpleNamespace(
            _plugins={plugin.id: (plugin, None, None)},
            settings=lambda plugin_id: [{"id": plugin_id}])
        controller = _DesktopPluginsController()
        controller._runtime = runtime
        self.assertEqual(controller.loadPluginSettings(plugin.id),
            [{"id": plugin.id}])
        self.assertEqual(controller.getAllPluginSettings(plugin.id),
            {"enabled": True})
        controller.setPluginSetting(plugin.id, "enabled", False)
        self.assertFalse(plugin.values["enabled"])
        controller.clearPluginSettings(plugin.id)
        self.assertEqual(plugin.values, {})
        self.assertIsNone(controller.loadPluginSettings("missing_plugin"))

    def test_pill_stack_layout_persists_active_order_and_hidden_ids(self):
        from android_telegram import _DesktopPillStackConfig
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pill-stack.json"
            old_file = _DesktopPillStackConfig._state_file
            old_loaded = _DesktopPillStackConfig._state_loaded
            old_active = list(_DesktopPillStackConfig.activePills)
            old_hidden = list(_DesktopPillStackConfig.hiddenPills)
            try:
                _DesktopPillStackConfig._state_file = path
                _DesktopPillStackConfig._state_loaded = True
                _DesktopPillStackConfig.activePills[:] = [12, 34]
                _DesktopPillStackConfig.hiddenPills[:] = [56]
                self.assertTrue(_DesktopPillStackConfig.savePillsLayout())
                _DesktopPillStackConfig.activePills.clear()
                _DesktopPillStackConfig.hiddenPills.clear()
                _DesktopPillStackConfig._state_loaded = False
                _DesktopPillStackConfig.loadPillsLayout(path)
                self.assertEqual(list(_DesktopPillStackConfig.activePills), [12, 34])
                self.assertEqual(list(_DesktopPillStackConfig.hiddenPills), [56])
                self.assertFalse(list(path.parent.glob(".pill-stack-*.tmp")))
            finally:
                _DesktopPillStackConfig.activePills[:] = old_active
                _DesktopPillStackConfig.hiddenPills[:] = old_hidden
                _DesktopPillStackConfig._state_file = old_file
                _DesktopPillStackConfig._state_loaded = old_loaded

    def test_pill_stack_notifies_desktop_after_config_changes(self):
        from android_telegram import _DesktopPillStackConfig
        from desktop_effects import collect_effects
        with collect_effects() as effects:
            _DesktopPillStackConfig.notifySettingsChanged()
        self.assertEqual(effects, [{"type": "pill_stack_changed"}])

    def test_pill_android_linear_layout_geometry_and_theme_shims(self):
        from android_telegram import install_modules
        install_modules()
        from android.view import Gravity
        from android.widget import ImageView, LinearLayout, TextView
        from android.graphics.drawable import GradientDrawable
        from org.telegram.ui.ActionBar import Theme
        layout = LinearLayout()
        layout.setOrientation(LinearLayout.HORIZONTAL)
        layout.setGravity(Gravity.CENTER)
        layout.setMinimumWidth(48)
        icon = ImageView()
        params = LinearLayout.LayoutParams(16, 16)
        params.rightMargin = 6
        layout.addView(icon, params)
        label = TextView()
        label.setSingleLine(True)
        label.setIncludeFontPadding(False)
        layout.addView(label, LinearLayout.LayoutParams())
        background = GradientDrawable(
            GradientDrawable.Orientation.TOP_BOTTOM,
            [-12345273, -13730510])
        background.setCornerRadius(14)
        layout.setBackground(background)
        spec = layout.serialize()
        self.assertEqual(spec["gravity"], Gravity.CENTER)
        self.assertEqual(spec["minimum_width"], 48)
        self.assertEqual(spec["children"][0]["layout"]["margins"], [0, 0, 6, 0])
        self.assertTrue(label.serialize()["single_line"])
        self.assertFalse(label.serialize()["include_font_padding"])
        self.assertEqual(spec["background"]["orientation"],
            GradientDrawable.Orientation.TOP_BOTTOM)
        self.assertEqual(spec["background"]["colors"],
            [0xFF43A047, 0xFF2E7D32])
        drawable = Theme.createSimpleSelectorRoundRectDrawable(
            14, 0xFF112233, 0x22112233)
        self.assertEqual(drawable.corner_radius, 14)
        self.assertEqual(Theme.multAlpha(0xFF112233, 0.5), 0x7F112233)

    def test_android_drawable_resource_ids_survive_image_view_serialization(self):
        from android_telegram import install_modules
        install_modules()
        from android.widget import ImageView
        from androidx.core.content import ContextCompat
        from org.telegram.messenger import R

        view = ImageView()
        resource = R.drawable.msg_plugins
        self.assertIsInstance(resource, int)
        view.setImageResource(int(resource))
        self.assertEqual(view.serialize()["image_drawable"], {
            "resource": int(resource), "name": "msg_plugins"})

        drawable = ContextCompat.getDrawable(None, int(R.drawable.msg_retry))
        drawable.mutate().setTint(0xFF112233)
        view.setImageDrawable(drawable)
        spec = view.serialize()
        self.assertEqual(spec["image_drawable"], {
            "resource": int(R.drawable.msg_retry), "name": "msg_retry"})
        self.assertEqual(spec["color_filter"], 0xFF112233)
        self.assertEqual(spec["color_filter_mode"], 5)

    def test_androidx_context_compat_resolves_android_and_telegram_colors(self):
        from android_telegram import install_modules
        install_modules()
        from android import R as AndroidR
        from androidx.core.content import ContextCompat
        from org.telegram.messenger import R as TelegramR

        self.assertEqual(ContextCompat.getColor(None, AndroidR.color.white),
            0xFFFFFFFF)
        self.assertEqual(ContextCompat.getColor(None, AndroidR.color.holo_blue_dark),
            0xFF0099CC)
        self.assertEqual(ContextCompat.getColor(None,
            TelegramR.color.key_windowBackgroundWhiteBlueText), 0xFF3390EC)
        with self.assertRaisesRegex(ValueError, "No desktop color mapping"):
            ContextCompat.getColor(None, TelegramR.color.plugin_custom_color)
        state_list = ContextCompat.getColorStateList(None, AndroidR.color.white)
        self.assertEqual(state_list.getDefaultColor(), 0xFFFFFFFF)
        self.assertEqual(ContextCompat.checkSelfPermission(None, "demo"), 0)

    def test_pill_stack_lists_active_pills_and_dispatches_click(self):
        from types import SimpleNamespace
        from android_telegram import _DesktopPillRegistry, _DesktopPillStackConfig
        from extera_utils import lifecycle
        from plugin_settings import bind_plugin
        from runtime import PluginRuntime

        plugin = SimpleNamespace(id="pill_bridge_test")
        invoked = []
        from android_views import Button, CheckBox, EditText, LinearLayout

        class Label:
            def getText(self):
                return "Pill bridge"

        class Creator:
            def create(self, _context, _resources_provider):
                root = LinearLayout()
                root.label_view = Label()
                root.update_calls = []
                root.onUpdateData = lambda force: root.update_calls.append(force)
                button = Button()
                button.setOnClickListener(OnClickListener(
                    lambda _view: invoked.append("view_click")))
                checkbox = CheckBox()
                class CheckedListener:
                    def onCheckedChanged(self, _view, value):
                        invoked.append(("checked", value))
                checkbox.setOnCheckedChangeListener(CheckedListener())
                edit = EditText()
                class FocusListener:
                    def onFocusChange(self, _view, has_focus):
                        invoked.append(("focus", has_focus))
                edit.setOnFocusChangeListener(FocusListener())
                class KeyListener:
                    def onKey(self, _view, key_code, event):
                        invoked.append(("key", key_code, event.getAction()))
                        return event.getAction() == 0
                edit.setOnKeyListener(KeyListener())
                root.addView(button)
                root.addView(checkbox)
                root.addView(edit)
                root.onPillClicked = lambda: invoked.append("click")
                root.onPillLongClicked = lambda: True
                root.test_views = (button, checkbox, edit)
                return root

        runtime = PluginRuntime()
        runtime._plugins[plugin.id] = (plugin, "test_module")
        pill_id = 17001
        config = _DesktopPillStackConfig
        old_active = list(config.activePills)
        old_hidden = list(config.hiddenPills)
        try:
            lifecycle.begin(plugin.id, plugin)
            with bind_plugin(plugin):
                info = _DesktopPillRegistry.PillInfo(
                    pill_id, "fallback", 7, 0xFF123456, 0xFF654321, Creator())
                _DesktopPillRegistry.register(info)
            config.activePills[:] = [pill_id]
            config.hiddenPills[:] = []
            result = runtime.pill_stack()
            self.assertEqual(result["active"], [pill_id])
            self.assertEqual(result["pills"][0]["label"], "Pill bridge")
            self.assertEqual(result["pills"][0]["plugin_id"], plugin.id)
            cached_update_calls = runtime._pill_instances[
                pill_id][1][1].update_calls
            self.assertEqual(cached_update_calls, [False])
            runtime.pill_stack()
            self.assertEqual(cached_update_calls, [False, False])
            spec = result["pills"][0]["view"]
            self.assertEqual(spec["type"], "linear_layout")
            self.assertEqual(len(spec["children"]), 3)
            cached_root = runtime._pill_instances[pill_id][1][0]
            button, checkbox, edit = cached_root.test_views
            self.assertTrue(runtime.invoke_pill_view_action(
                pill_id, button.view_id, "click")["invoked"])
            self.assertTrue(runtime.invoke_pill_view_action(
                pill_id, checkbox.view_id, "checked", True)["invoked"])
            with collect_effects() as effects:
                self.assertTrue(runtime.invoke_pill_view_action(
                    pill_id, edit.view_id, "text", "hello")["invoked"])
            self.assertEqual(effects, [{"type": "pill_stack_changed"}])
            self.assertEqual(edit.getText(), "hello")
            self.assertTrue(runtime.invoke_pill_view_action(
                pill_id, edit.view_id, "focus", True)["invoked"])
            key_event = {"action": 0, "key": ord("A"), "text": "A"}
            self.assertEqual(runtime.invoke_pill_view_action(
                pill_id, edit.view_id, "key", key_event),
                {"invoked": True, "handled": True})
            key_event["action"] = 1
            self.assertEqual(runtime.invoke_pill_view_action(
                pill_id, edit.view_id, "key", key_event),
                {"invoked": True, "handled": False})
            self.assertEqual(invoked[:2], ["view_click", ("checked", True)])
            self.assertEqual(runtime.invoke_pill_view_action(
                pill_id, 999999, "click"), {"invoked": False})
            self.assertEqual(runtime.invoke_pill(pill_id),
                {"invoked": True, "handled": True})
            self.assertEqual(invoked, ["view_click", ("checked", True),
                ("focus", True), ("key", 29, 0), ("key", 29, 1), "click"])
            self.assertEqual(runtime.invoke_pill(pill_id, "long_click"),
                {"invoked": True, "handled": True})
        finally:
            _DesktopPillRegistry.unregisterPlugin(plugin.id)
            runtime._plugins.clear()
            runtime.close()
            lifecycle.stop(plugin.id)
            config.activePills[:] = old_active
            config.hiddenPills[:] = old_hidden

    def test_plugin_settings_can_recover_scope_in_worker_thread(self):
        from threading import Thread
        from types import SimpleNamespace
        from unittest.mock import patch
        from extera_utils import lifecycle
        from plugin_settings import get_setting
        plugin = SimpleNamespace(id="background_settings_plugin")
        plugin.get_setting = lambda key, default=None: {"token": "kept"}.get(key, default)
        lifecycle.begin(plugin.id, plugin)
        seen = []
        try:
            with patch("elyx.get_environment", return_value={"_plugin_id": plugin.id}):
                worker = Thread(target=lambda: seen.append(
                    get_setting(plugin.id, "token")))
                worker.start()
                worker.join()
            self.assertEqual(seen, ["kept"])
        finally:
            lifecycle.stop(plugin.id)
        with patch("elyx.get_environment", return_value={"_plugin_id": plugin.id}):
            with self.assertRaisesRegex(RuntimeError, "only available"):
                get_setting(plugin.id, "token")

    def test_exteragram_pill_stack_preferences_screen_toggles_and_orders_pills(self):
        from android_telegram import (
            DesktopFragment, _DesktopPillRegistry, _DesktopPillStackConfig,
            install_modules)
        install_modules()
        from android.widget import LinearLayout, ScrollView
        from com.exteragram.messenger.pillstack.ui import PillStackPreferencesActivity

        class Creator:
            def create(self, _context, _resources_provider):
                return LinearLayout()

        config = _DesktopPillStackConfig
        old_file, old_loaded = config._state_file, config._state_loaded
        old_active, old_hidden = list(config.activePills), list(config.hiddenPills)
        pill_ids = (17701, 17702)
        try:
            with tempfile.TemporaryDirectory() as directory:
                config._state_file = Path(directory) / "pill-stack.json"
                config._state_loaded = True
                config.activePills.clear()
                config.hiddenPills.clear()
                _DesktopPillRegistry.register(_DesktopPillRegistry.PillInfo(
                    pill_ids[0], "First", 1, 0, 0, Creator()))
                _DesktopPillRegistry.register(_DesktopPillRegistry.PillInfo(
                    pill_ids[1], "Second", 1, 0, 0, Creator()))

                activity = PillStackPreferencesActivity()
                root = activity.createView(None)
                self.assertIsInstance(root, ScrollView)
                rows = root.children[0].children
                self.assertEqual(len(rows), 2)
                rows[0].children[1].setChecked(True)
                rows[1].children[1].setChecked(True)
                self.assertEqual(config.activePills, list(pill_ids))
                self.assertTrue(rows[1].children[2].performClick())
                self.assertEqual(config.activePills, [pill_ids[1], pill_ids[0]])
                from plugin_settings import bind_plugin
                from types import SimpleNamespace
                with bind_plugin(SimpleNamespace(id="pill_preferences_test")):
                    with collect_effects() as effects:
                        self.assertTrue(DesktopFragment.getInstance(0)
                            .presentFragment(activity))
                dialog = next(effect for effect in effects
                    if effect.get("type") == "alert_dialog")
                self.assertEqual(dialog.get("view", {}).get("children", [{}])[0]
                    .get("children", [{}])[1].get("text"), "Plugin pills")
        finally:
            for pill_id in pill_ids:
                _DesktopPillRegistry.unregister(pill_id)
            config.activePills[:] = old_active
            config.hiddenPills[:] = old_hidden
            config._state_file, config._state_loaded = old_file, old_loaded

    def test_exteragram_locale_utils_plain_text_bridge(self):
        from android_telegram import install_modules
        install_modules()
        from com.exteragram.messenger.utils.text import LocaleUtils
        self.assertEqual(LocaleUtils.fullyFormatText("PackIt • v1.0"),
            "PackIt • v1.0")

    def test_android_process_identity_is_safe_and_termination_is_explicitly_unsupported(self):
        from android_telegram import install_modules
        install_modules()
        from android.os import Process
        self.assertEqual(Process.myPid(), os.getpid())
        with patch.dict(os.environ, {"AYUGRAM_DESKTOP_HOST_PID": "4242"}):
            self.assertEqual(Process.myPid(), 4242)
        for invalid_pid in ("", "not-a-pid", "0", "-1"):
            with self.subTest(host_pid=invalid_pid), patch.dict(
                    os.environ, {"AYUGRAM_DESKTOP_HOST_PID": invalid_pid}):
                self.assertEqual(Process.myPid(), os.getpid())
        with self.assertRaisesRegex(NotImplementedError, "process termination"):
            Process.killProcess(Process.myPid())

    def test_androidx_context_compat_resolves_resource_drawables(self):
        from android_telegram import install_modules
        install_modules()
        from androidx.core.content import ContextCompat
        drawable = ContextCompat.getDrawable(None, 1)
        self.assertEqual(drawable.resource_id, 1)
        self.assertIsNone(drawable.resource_name)

    def test_telegram_bulletin_factory_uses_desktop_toast_bridge(self):
        from android_telegram import install_modules
        install_modules()
        from desktop_effects import collect_effects
        from org.telegram.ui.Components import BulletinFactory, EffectsTextView
        from android.widget import TextView
        self.assertIs(EffectsTextView, TextView)
        with collect_effects() as effects:
            bulletin = BulletinFactory.of(None).createErrorBulletin("failed")
            self.assertTrue(bulletin.show())
        self.assertEqual(effects, [{"type": "bulletin", "text": "failed",
            "kind": "error", "duration": 3500}])

    def test_exteragram_universal_fragment_delegate_contract(self):
        from android_telegram import install_modules
        install_modules()
        from android.view import View
        from com.exteragram.messenger.plugins.ui.components.templates import UniversalFragment
        from java import dynamic_proxy
        class Delegate(dynamic_proxy(UniversalFragment.UniversalFragmentDelegate)):
            def beforeCreateView(self):
                return View(None)
        fragment = UniversalFragment(Delegate())
        root = fragment.createView(None)
        self.assertIsInstance(root, View)
        self.assertIs(fragment.fragmentView, root)
        fragment.setTitle("PackIt")
        self.assertEqual(fragment.getTitle(), "PackIt")

    def test_android_view_tree_observer_callback_interfaces_are_resolvable(self):
        from android_telegram import install_modules
        install_modules()
        from android.view import ViewTreeObserver
        from java import dynamic_proxy, jclass
        listener_type = jclass(
            "android.view.ViewTreeObserver$OnGlobalLayoutListener")
        self.assertIs(listener_type._target, ViewTreeObserver.OnGlobalLayoutListener)
        class Listener(dynamic_proxy(listener_type)):
            def onGlobalLayout(self):
                return "layout"
        self.assertEqual(Listener().onGlobalLayout(), "layout")

    def test_common_android_visual_api_shims(self):
        from android_telegram import install_modules
        install_modules()
        from android.graphics import Color, PorterDuff, Rect
        from android.graphics.drawable import (
            GradientDrawable, LayerDrawable, PaintDrawable, RippleDrawable)
        from android.os import Build
        from android.text import SpannableString, SpannableStringBuilder, TextUtils
        from android.text.style import StrikethroughSpan
        from android.view import MotionEvent
        from android.widget import ImageView
        from androidx.core.widget import NestedScrollView
        from android_views import ScrollView, View

        self.assertEqual(Color.parseColor("#e0e0e0"), 0xFFE0E0E0)
        self.assertEqual(Color.BLUE, 0xFF0000FF)
        self.assertEqual(PorterDuff.Mode.SRC_IN, 5)
        rect = Rect(2, 3, 10, 15)
        self.assertEqual((rect.width(), rect.height()), (8, 12))
        shape = GradientDrawable()
        shape.setShape(GradientDrawable.RECTANGLE)
        shape.setColor(Color.WHITE)
        shape.setCornerRadius(8)
        self.assertEqual(shape.corner_radius, 8)
        view = View()
        view.setBackground(shape)
        self.assertEqual(view.serialize()["background"], {
            "type": "GradientDrawable", "shape": GradientDrawable.RECTANGLE,
            "color": Color.WHITE, "corner_radius": 8})
        ripple = RippleDrawable(Color.BLUE, shape)
        self.assertIsInstance(ripple, RippleDrawable)
        view.setBackground(ripple)
        self.assertEqual(view.serialize()["background"]["content"]["type"],
            "GradientDrawable")
        layer = LayerDrawable([shape, GradientDrawable()])
        layer.setLayerInset(1, 1, 2, 3, 4)
        layer.setLayerHeight(1, 2)
        layer.setLayerGravity(1, 0x50)
        view.setBackground(layer)
        self.assertEqual(view.serialize()["background"]["layers"][0]["type"],
            "GradientDrawable")
        self.assertEqual(view.serialize()["background"]["insets"],
            {"1": [1, 2, 3, 4]})
        self.assertEqual(view.serialize()["background"]["heights"], {"1": 2})
        self.assertEqual(view.serialize()["background"]["gravities"],
            {"1": 0x50})
        paint = PaintDrawable(Color.RED)
        paint.setIntrinsicWidth(2)
        self.assertEqual(View._drawable_descriptor(paint), {
            "type": "PaintDrawable", "color": Color.RED,
            "intrinsic_width": 2, "intrinsic_height": -1})
        view.setBackgroundColor(Color.BLUE)
        self.assertIsNone(view.serialize()["background"])
        text = SpannableString("old new")
        span = StrikethroughSpan()
        text.setSpan(span, 0, 3, SpannableString.SPAN_EXCLUSIVE_EXCLUSIVE)
        self.assertEqual(text.getSpans(0, 3, StrikethroughSpan), [span])
        builder = SpannableStringBuilder("old")
        self.assertIs(builder.append(" new"), builder)
        self.assertEqual(builder.toString(), "old new")
        self.assertEqual(TextUtils.TruncateAt.END, "end")
        self.assertEqual(MotionEvent.ACTION_CANCEL, 3)
        self.assertEqual(Build.MANUFACTURER, "AyuGram")
        image = ImageView()
        image.setScaleType(ImageView.ScaleType.CENTER)
        self.assertEqual(image.scale_type, ImageView.ScaleType.CENTER)
        self.assertIsInstance(NestedScrollView(), ScrollView)
        finished = Event()
        class AnimatorListener:
            def onAnimationStart(self, animator):
                pass
            def onAnimationEnd(self, animator):
                finished.set()
        view_animator = (image.animate().alpha(0.5).scaleX(1.25)
            .translationY(10).setDuration(150)
            .setListener(AnimatorListener()))
        view_animator.start()
        self.assertTrue(view_animator._running.isRunning())
        self.assertTrue(finished.wait(2))
        self.assertEqual(image.alpha, 0.5)
        self.assertEqual(image.scale_x, 1.25)
        self.assertEqual(image.translation_y, 10.0)
        image.setBackground(shape)
        self.assertEqual(image.serialize()["background"]["color"], Color.WHITE)

    def test_exteragram_item_options_shows_action_dialog(self):
        from android_telegram import install_modules
        from client_utils import set_default_account
        from desktop_effects import collect_effects
        from plugin_settings import bind_plugin

        install_modules()
        from org.telegram.ui.Components import ItemOptions

        class Plugin:
            id = "item_options_smoke"

        plugin = Plugin()
        set_default_account(0)
        with bind_plugin(plugin), collect_effects() as effects:
            options = ItemOptions.makeOptions()
            options.setOnTopOfScrim().add(0, "Copy", lambda: None).show()
        self.assertEqual(effects[0]["type"], "alert_dialog")
        self.assertEqual(effects[0]["buttons"], [
            {"which": 0, "text": "Copy", "role": "item"}])

    def test_android_bottom_sheet_facade_renders_custom_view(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.ui.ActionBar import BottomSheet
        from android.widget import LinearLayout, TextView
        from plugin_settings import bind_plugin
        from types import SimpleNamespace

        content = LinearLayout()
        label = TextView()
        label.setText("ADB Lite")
        label.setAlpha(0.75)
        content.addView(label)
        sheet = BottomSheet(None, False)
        sheet.setCustomView(content)
        with bind_plugin(SimpleNamespace(id="adb-lite")):
            with collect_effects() as effects:
                sheet.show()
                sheet.dismiss()

        alert = next(effect for effect in effects
                     if effect["type"] == "alert_dialog")
        dismiss = next(effect for effect in effects
                       if effect["type"] == "dismiss_alert_dialog")
        self.assertEqual(alert["view"]["children"][0]["text"], "ADB Lite")
        self.assertEqual(alert["view"]["children"][0]["alpha"], 0.75)
        self.assertEqual(dismiss["dialog_id"], alert["dialog_id"])

    def test_telegram_check_and_settings_cells_render_in_custom_views(self):
        from android_telegram import install_modules
        install_modules()
        from android.widget import LinearLayout
        from org.telegram.ui.Cells import TextCheckCell, TextSettingsCell
        from android_views import View

        root = LinearLayout()
        check = TextCheckCell()
        check.setTextAndCheck("KupuProxy", True, True)
        settings = TextSettingsCell()
        settings.setText("Do everything", False)
        root.addView(check)
        root.addView(settings)

        clicks = []
        class ClickListener:
            def onClick(self, view):
                clicks.append(view)
        check.setOnClickListener(ClickListener())
        self.assertTrue(check.performClick())
        self.assertEqual(clicks, [check])
        check.setChecked(False)
        check.setTextAndValue("KupuProxy", "On hold", True, True)
        settings.setTextAndValue("Proxy", "Connected", True)

        rendered = root.serialize()["children"]
        self.assertEqual(rendered[0]["children"][0]["text"], "KupuProxy")
        self.assertEqual(rendered[0]["children"][1]["text"], "On hold")
        self.assertFalse(rendered[0]["children"][2]["checked"])
        self.assertTrue(rendered[0]["divider"])
        self.assertEqual(rendered[1]["children"][1]["text"], "Proxy")
        self.assertEqual(rendered[1]["children"][2]["text"], "Connected")
        self.assertEqual(rendered[1]["children"][2]["visibility"], View.VISIBLE)

    def test_exteragram_settings_and_premium_import_shims(self):
        from android_telegram import install_modules
        install_modules()
        from com.exteragram.messenger.plugins import PluginsConstants
        from com.exteragram.messenger.plugins.models import HeaderSetting
        from org.telegram.ui.Components.Premium import StarParticlesView

        setting = HeaderSetting("adb_lite_header")
        self.assertEqual(str(setting), "adb_lite_header")
        self.assertEqual(setting.type, PluginsConstants.Settings.TYPE_HEADER)
        particles = StarParticlesView()
        self.assertFalse(particles.particles_enabled)
        self.assertIs(particles.start(), particles)
        self.assertTrue(particles.particles_enabled)
        self.assertIs(particles.stop(), particles)
        self.assertFalse(particles.particles_enabled)

    def test_android_network_service_discovery_metadata_shims(self):
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        from android.net.nsd import NsdManager, NsdServiceInfo

        info = NsdServiceInfo()
        info.setServiceName("ADB-Lite-test")
        info.setServiceType("_adblite._tcp")
        info.setPort(5037)
        info.setAttribute("device", "desktop")

        self.assertEqual(NsdManager.PROTOCOL_DNS_SD, 1)
        self.assertIsNotNone(NsdManager.RegistrationListener)
        self.assertEqual(info.getServiceName(), "ADB-Lite-test")
        self.assertEqual(info.getServiceType(), "_adblite._tcp")
        self.assertEqual(info.getPort(), 5037)
        self.assertEqual(info.getAttributes(), {"device": b"desktop"})
        self.assertIsInstance(Context().getSystemService(Context.NSD_SERVICE), NsdManager)

    def test_android_window_service_exposes_desktop_display_metrics(self):
        from android_telegram import install_modules, _DesktopDisplayMetrics
        install_modules()
        from android.content import Context
        from android.graphics import Point
        from android.util import DisplayMetrics
        from android.view import WindowManager

        with patch.object(_DesktopDisplayMetrics, "_read_system_metrics",
                return_value=(1920, 1080, 144.0, 144.0)):
            manager = Context().getSystemService(Context.WINDOW_SERVICE)
            self.assertIsInstance(manager, WindowManager)
            display = manager.getDefaultDisplay()
            self.assertEqual((display.getWidth(), display.getHeight()),
                (1920, 1080))
            metrics = DisplayMetrics()
            display.getMetrics(metrics)
            self.assertEqual((metrics.widthPixels, metrics.heightPixels),
                (1920, 1080))
            self.assertEqual(metrics.densityDpi, 144)
            self.assertEqual(metrics.density, 0.9)
            point = Point()
            display.getSize(point)
            self.assertEqual((point.x, point.y), (1920, 1080))
            display.getRealSize(point)
            self.assertEqual(point, Point(1920, 1080))

    def test_android_nsd_manager_registers_and_unregisters_dns_sd_service(self):
        from android_telegram import NsdManager, NsdServiceInfo

        class Backend:
            def register(self, info, callback):
                self.info = info
                self.register_callback = callback
                return {"service": info}

            def unregister(self, registration, callback):
                self.registration = registration
                self.unregister_callback = callback

        class Listener:
            def __init__(self):
                self.events = []

            def onServiceRegistered(self, info):
                self.events.append(("registered", info))

            def onRegistrationFailed(self, info, error):
                self.events.append(("register-failed", info, error))

            def onServiceUnregistered(self, info):
                self.events.append(("unregistered", info))

            def onUnregistrationFailed(self, info, error):
                self.events.append(("unregister-failed", info, error))

        backend = Backend()
        manager = NsdManager(lambda: backend)
        info = NsdServiceInfo()
        info.setServiceName("ADB-Lite")
        info.setServiceType("_adblite._tcp.")
        info.setPort(5037)
        info.setAttribute("device", b"desktop")
        listener = Listener()

        manager.registerService(info, NsdManager.PROTOCOL_DNS_SD, listener)
        backend.register_callback(0)
        self.assertEqual(listener.events, [("registered", info)])
        manager.unregisterService(listener)
        self.assertIs(backend.registration["info"], info)
        backend.unregister_callback(0)
        self.assertEqual(listener.events, [("registered", info), ("unregistered", info)])

    def test_android_nsd_manager_reports_invalid_service_info(self):
        from android_telegram import NsdManager, NsdServiceInfo

        class Listener:
            def __init__(self):
                self.failure = None

            def onRegistrationFailed(self, info, error):
                self.failure = (info, error)

        manager = NsdManager(lambda: self.fail("invalid service must not initialize backend"))
        info = NsdServiceInfo()
        listener = Listener()
        manager.registerService(info, NsdManager.PROTOCOL_DNS_SD, listener)
        self.assertEqual(listener.failure, (info, NsdManager._FAILURE_BAD_PARAMETERS))

    def test_android_nsd_registration_is_removed_when_plugin_unloads(self):
        from android_telegram import NsdManager, NsdServiceInfo
        from extera_utils.lifecycle import begin, plugin_context, stop

        class Backend:
            def register(self, info, callback):
                self.register_callback = callback
                return {"service": info}

            def unregister(self, registration, callback):
                self.unregister_callback = callback

        class Listener:
            def __init__(self):
                self.events = []

            def onServiceRegistered(self, info):
                self.events.append("registered")

            def onServiceUnregistered(self, info):
                self.events.append("unregistered")

        backend = Backend()
        manager = NsdManager(lambda: backend)
        info = NsdServiceInfo()
        info.setServiceName("ADB-Lite")
        info.setServiceType("_adblite._tcp")
        info.setPort(5037)
        listener = Listener()
        begin("nsd_lifecycle_test")
        with plugin_context("nsd_lifecycle_test"):
            manager.registerService(info, NsdManager.PROTOCOL_DNS_SD, listener)
        backend.register_callback(0)
        self.assertEqual(listener.events, ["registered"])

        stop("nsd_lifecycle_test")
        backend.unregister_callback(0)
        self.assertEqual(listener.events, ["registered"])

    def test_exteragram_badge_reflection_and_plugin_lifecycle_effects(self):
        from android_telegram import install_modules, _JavaLong
        from desktop_effects import collect_effects
        from extera_utils.lifecycle import begin, plugin_context, stop
        from hook_utils import find_class, java_class

        install_modules()
        controller_class = java_class(find_class(
            "com.exteragram.messenger.badges.BadgesController"))
        api_source_class = java_class(find_class(
            "com.exteragram.messenger.badges.source.ApiBadgeSource"))
        badge_info_class = java_class(find_class(
            "com.exteragram.messenger.badges.source.ApiBadgeSource$BadgeInfo"))
        badge_dto_class = java_class(find_class(
            "com.exteragram.messenger.api.dto.BadgeDTO"))
        profile_status_class = java_class(find_class(
            "com.exteragram.messenger.api.model.ProfileStatus"))
        self.assertIsNotNone(controller_class)
        controller = controller_class.getDeclaredField("INSTANCE").get(None)
        source = controller_class.getDeclaredField("apiBadgeSource").get(controller)
        cache = api_source_class.getDeclaredField("cache").get(source)
        string_class = java_class("java.lang.String")
        long_class = java_class("long")
        boolean_class = java_class("boolean")
        int_class = java_class("int")
        badge = badge_dto_class.getDeclaredConstructor(
            long_class, string_class).newInstance(8675309, "Plugin developer")
        info = badge_info_class.getDeclaredConstructor(
            badge_dto_class, profile_status_class, boolean_class,
            int_class).newInstance(badge,
                profile_status_class.target.DEVELOPER, True, 12)

        begin("badge_reflection_test")
        with plugin_context("badge_reflection_test"), collect_effects() as effects:
            cache.put(_JavaLong(424242), info)
            self.assertEqual(controller.getBadge(424242).documentId, 8675309)
            self.assertTrue(controller.isDeveloper(424242))
        self.assertEqual(effects, [{"type": "profile_badge_set",
            "plugin_id": "badge_reflection_test", "peer_id": 424242,
            "document_id": "8675309", "text": "Plugin developer",
            "status": "DEVELOPER"}])

        with collect_effects() as cleanup_effects:
            stop("badge_reflection_test")
        self.assertEqual(cleanup_effects, [{"type": "profile_badge_clear_plugin",
            "plugin_id": "badge_reflection_test"}])
        self.assertIsNone(cache.get(424242))

    def test_android_matrix_applies_fractional_scale_and_mirroring(self):
        from android_telegram import _DesktopMatrix
        from PIL import Image

        image = Image.new("RGB", (2, 1))
        image.putpixel((0, 0), (255, 0, 0))
        image.putpixel((1, 0), (0, 0, 255))
        matrix = _DesktopMatrix()
        matrix.setScale(-1.5, 2.0)
        result = matrix._apply(image, filtering=False)
        self.assertEqual(result.size, (3, 2))
        self.assertEqual(result.getpixel((0, 0)), (0, 0, 255))
        self.assertEqual(result.getpixel((2, 0)), (255, 0, 0))

    def test_http_connection_posts_body_and_reads_success_response(self):
        from android_telegram import _DesktopHttpConnection
        response = io.BytesIO(b"accepted")
        response.status = 201
        response.reason = "Created"
        response.headers = Message()
        response.headers["Content-Type"] = "application/json"
        response.headers["Content-Length"] = "8"
        response.headers["X-Count"] = "19"
        response.headers["Last-Modified"] = "Thu, 01 Jan 1970 00:00:00 GMT"
        seen = []
        def open_request(request, timeout=None):
            seen.append((request.get_method(), request.data, request.headers, timeout))
            return response
        connection = _DesktopHttpConnection("https://example.test/submit")
        connection.setRequestMethod("POST")
        connection.setDoOutput(True)
        connection.setRequestProperty("Content-Type", "application/json")
        connection.setRequestProperty("Accept", "application/json")
        connection.addRequestProperty("accept", "text/plain")
        self.assertEqual(connection.getRequestProperty("ACCEPT"),
            "application/json, text/plain")
        self.assertEqual(connection.getRequestProperties()["Accept"],
            ["application/json, text/plain"])
        connection.getOutputStream().write(b'{"ok":true}')
        with patch("android_telegram.urllib.request.urlopen", open_request):
            self.assertEqual(connection.getResponseCode(), 201)
            self.assertIsNone(connection.getErrorStream())
            self.assertEqual(connection.getInputStream().read(), b"accepted")
            self.assertEqual(connection.getContentType(), "application/json")
            self.assertEqual(connection.getContentLength(), 8)
            self.assertEqual(connection.getHeaderField("content-type"), "application/json")
            self.assertEqual(connection.getHeaderFieldKey(0), "Content-Type")
            self.assertEqual(connection.getHeaderField(0), "application/json")
            self.assertEqual(connection.getHeaderFields()["Content-Length"], ["8"])
            self.assertEqual(connection.getHeaderFieldInt("X-Count", 0), 19)
            self.assertEqual(connection.getHeaderFieldLong("missing", -1), -1)
            self.assertEqual(connection.getHeaderFieldDate("Last-Modified", -1), 0)
        self.assertEqual(seen[0][0:2], ("POST", b'{"ok":true}'))
        self.assertIn(("Content-type", "application/json"), seen[0][2].items())
        connection.disconnect()

    def test_http_connection_input_and_cache_options(self):
        from android_telegram import _DesktopHttpConnection
        connection = _DesktopHttpConnection("https://example.test")
        self.assertTrue(connection.getDoInput())
        self.assertTrue(connection.getUseCaches())
        connection.setDoInput(False)
        connection.setUseCaches(False)
        self.assertFalse(connection.getDoInput())
        self.assertFalse(connection.getUseCaches())
        with self.assertRaisesRegex(RuntimeError, "Input is disabled"):
            connection.getInputStream()

    def test_http_connection_can_disable_redirect_following_per_instance(self):
        from android_telegram import _DesktopHttpConnection
        from unittest.mock import Mock
        response = io.BytesIO(b"redirect")
        response.status = 302
        response.reason = "Found"
        response.headers = Message()
        opener = Mock()
        opener.open.return_value = response
        connection = _DesktopHttpConnection("https://example.test/start")
        self.assertTrue(connection.getInstanceFollowRedirects())
        connection.setInstanceFollowRedirects(False)
        self.assertFalse(connection.getInstanceFollowRedirects())
        with patch("android_telegram.urllib.request.build_opener",
                return_value=opener) as build_opener:
            self.assertEqual(connection.getResponseCode(), 302)
        build_opener.assert_called_once()
        opener.open.assert_called_once()
        connection.disconnect()

    def test_http_connection_default_redirect_setting_is_restored(self):
        from android_telegram import _DesktopHttpConnection
        original = _DesktopHttpConnection.getFollowRedirects()
        try:
            _DesktopHttpConnection.setFollowRedirects(False)
            self.assertFalse(_DesktopHttpConnection.getFollowRedirects())
            self.assertFalse(_DesktopHttpConnection(
                "https://example.test").getInstanceFollowRedirects())
        finally:
            _DesktopHttpConnection.setFollowRedirects(original)

    def test_http_connection_exposes_error_body_on_error_stream(self):
        from android_telegram import _DesktopHttpConnection
        error = urllib.error.HTTPError("https://example.test", 400,
            "Bad Request", {}, io.BytesIO(b"invalid"))
        connection = _DesktopHttpConnection("https://example.test")
        with patch("android_telegram.urllib.request.urlopen", side_effect=error):
            self.assertEqual(connection.getResponseCode(), 400)
            self.assertEqual(connection.getErrorStream().read(), b"invalid")
        connection.disconnect()

    def test_ui_thread_zero_delay_runs_asynchronously_on_host_dispatch(self):
        seen = []
        with collect_effects() as effects:
            handle = run_on_ui_thread(func=lambda: seen.append("done"))
        self.assertEqual(seen, [])
        self.assertEqual(effects[0]["type"], "schedule_ui_callback")
        self.assertEqual(effects[0]["delay_ms"], 0)
        self.assertIsNone(dispatch_ui_callback(effects[0]["callback_id"]))
        self.assertEqual(seen, ["done"])
        self.assertFalse(handle.cancelled)

    def test_android_utils_log_accepts_sdk_data_keyword(self):
        from android_utils import log
        with patch("log_utils.get_logger") as get_logger:
            log(data="sdk keyword")
        get_logger.return_value.debug.assert_called_once_with("%s", "sdk keyword")

    def test_android_utils_callback_forwards_java_run_argument(self):
        from android_utils import Callback
        seen = []
        callback = Callback(seen.append)
        callback.run("value")
        self.assertEqual(seen, ["value"])

    def test_listener_callbacks_accept_sdk_view_keyword(self):
        seen = []
        OnClickListener(seen.append).onClick(_view="view")
        self.assertEqual(seen, ["view"])
        self.assertTrue(OnLongClickListener(lambda _view: True).onLongClick(
            _view="view"))

    def test_ui_thread_dispatch_discards_callback_return_value(self):
        with collect_effects() as effects:
            run_on_ui_thread(lambda: object())
        self.assertIsNone(dispatch_ui_callback(effects[0]["callback_id"]))

    def test_ui_thread_delay_uses_milliseconds_and_is_cancellable(self):
        called = []
        with collect_effects() as effects:
            handle = run_on_ui_thread(lambda: called.append(True), delay=20)
            self.assertTrue(handle.cancel())
        self.assertEqual(effects[0]["delay_ms"], 20)
        self.assertEqual(effects[1], {"type": "cancel_ui_callback",
            "callback_id": effects[0]["callback_id"]})
        self.assertIsNone(dispatch_ui_callback(effects[0]["callback_id"]))
        self.assertEqual(called, [])

    def test_ui_thread_async_future_completes_after_host_dispatch(self):
        with collect_effects() as effects:
            future = run_on_ui_thread_async(lambda left, right: left + right, 2, 3)
        self.assertFalse(future.done())
        dispatch_ui_callback(effects[0]["callback_id"])
        self.assertEqual(future.result(), 5)

    def test_ui_thread_rejects_bad_callback_and_delay(self):
        with self.assertRaises(TypeError):
            run_on_ui_thread(None)
        with self.assertRaises(TypeError):
            run_on_ui_thread(lambda: None, delay=True)

    def test_android_utilities_run_on_ui_thread_accepts_java_runnable(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.messenger import AndroidUtilities
        from org.telegram.ui.ActionBar import Theme
        from android_utils import R
        self.assertEqual(AndroidUtilities.dp(12), 12)
        self.assertIsInstance(Theme.key_dialogBackground, str)
        self.assertEqual(Theme.getColor(Theme.key_dialogBackground), 0xFFFFFFFF)
        seen = []
        runnable = R(lambda: seen.append("ran"))
        with collect_effects() as effects:
            self.assertIsNone(AndroidUtilities.runOnUIThread(runnable, 15))
        self.assertEqual(effects[0]["type"], "schedule_ui_callback")
        self.assertEqual(effects[0]["delay_ms"], 15)
        self.assertIsNone(dispatch_ui_callback(effects[0]["callback_id"]))
        self.assertEqual(seen, ["ran"])

    def test_android_utilities_cancel_run_on_ui_thread_cancels_pending_runnable(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.messenger import AndroidUtilities
        from android_utils import R
        seen = []
        runnable = R(lambda: seen.append("ran"))
        with collect_effects() as effects:
            AndroidUtilities.runOnUIThread(runnable)
            self.assertIsNone(AndroidUtilities.cancelRunOnUIThread(runnable))
        self.assertEqual(effects[1]["type"], "cancel_ui_callback")
        self.assertIsNone(dispatch_ui_callback(effects[0]["callback_id"]))
        self.assertEqual(seen, [])
        with self.assertRaises(ValueError):
            run_on_ui_thread(lambda: None, delay=float("inf"))

    def test_android_handler_posts_and_cancels_runnable_callbacks(self):
        from android_telegram import install_modules
        install_modules()
        from android.os import Handler, Looper
        from java.lang import Runnable
        seen = []

        class Callback(Runnable):
            def run(self): seen.append("posted")

        handler = Handler(Looper.getMainLooper())
        callback = Callback()
        with collect_effects() as effects:
            self.assertTrue(handler.postDelayed(callback, 25))
        self.assertEqual(effects[0]["delay_ms"], 25)
        dispatch_ui_callback(effects[0]["callback_id"])
        self.assertEqual(seen, ["posted"])

    def test_android_handler_removes_all_pending_callbacks_on_teardown(self):
        from android_telegram import install_modules
        install_modules()
        from android.os import Handler, Looper
        from java.lang import Runnable
        seen = []

        class Callback(Runnable):
            def __init__(self, value): self.value = value
            def run(self): seen.append(self.value)

        handler = Handler(Looper.getMainLooper())
        with collect_effects() as effects:
            handler.postDelayed(Callback("one"), 10)
            handler.postDelayed(Callback("two"), 20)
            handler.removeCallbacksAndMessages(None)
        self.assertEqual(len(effects), 4)
        for effect in effects[:2]:
            dispatch_ui_callback(effect["callback_id"])
        self.assertEqual(seen, [])

    def test_java_scanner_reads_stream_and_regex_delimited_text(self):
        from android_telegram import install_modules
        install_modules()
        from java.util import Scanner
        from io import BytesIO
        scanner = Scanner(BytesIO(b'{"tag_name":"v1.9.0"}'), "UTF-8")
        self.assertIs(scanner.useDelimiter("\\A"), scanner)
        self.assertTrue(scanner.hasNext())
        self.assertEqual(scanner.next(), '{"tag_name":"v1.9.0"}')
        self.assertFalse(scanner.hasNext())
        scanner.close()

    def test_java_string_reports_utf16_length_and_character_access(self):
        from android_telegram import install_modules
        install_modules()
        from java.lang import String

        value = String("A😀")
        self.assertEqual(value.length(), 3)
        self.assertEqual(value.charAt(0), "A")
        self.assertEqual(ord(value.charAt(1)), 0xD83D)
        self.assertEqual(ord(value.charAt(2)), 0xDE00)

    def test_java_thread_runs_targets_with_copied_plugin_context(self):
        import contextvars
        from android_telegram import install_modules
        install_modules()
        from java.lang import Thread

        token = contextvars.ContextVar("plugin-thread-test")
        token.set("account-bound")
        result = []
        thread = Thread(lambda: result.append(token.get()), "plugin-worker")
        self.assertEqual(thread.getName(), "plugin-worker")
        thread.start()
        thread.join(1000)
        self.assertFalse(thread.isAlive())
        self.assertEqual(thread.getName(), "plugin-worker")
        self.assertEqual(result, ["account-bound"])

        class Worker(Thread):
            def run(self):
                result.append("subclass")

        worker = Worker()
        worker.start()
        worker.join()
        self.assertEqual(result, ["account-bound", "subclass"])
        self.assertIsNotNone(Thread.currentThread().getName())

    def test_java_system_time_identity_and_arraycopy(self):
        from android_telegram import install_modules
        install_modules()
        from java.lang import System

        before = System.currentTimeMillis()
        self.assertGreaterEqual(System.currentTimeMillis(), before)
        self.assertLessEqual(System.nanoTime(), System.nanoTime())
        value = object()
        self.assertEqual(System.identityHashCode(value),
            System.identityHashCode(value))
        self.assertEqual(System.identityHashCode(None), 0)
        values = [1, 2, 3, 4]
        System.arraycopy(values, 0, values, 1, 3)
        self.assertEqual(values, [1, 1, 2, 3])
        self.assertEqual(System.lineSeparator(), os.linesep)
        with self.assertRaises(IndexError):
            System.arraycopy(values, 0, values, 2, 3)

    def test_java_math_rounding_integer_division_and_overflow(self):
        from android_telegram import install_modules
        install_modules()
        from java.lang import Math, StrictMath

        self.assertEqual(Math.round(2.5), 3)
        self.assertEqual(Math.round(-1.5), -1)
        self.assertEqual(Math.floorDiv(-7, 3), -3)
        self.assertEqual(Math.floorMod(-7, 3), 2)
        self.assertEqual(Math.toDegrees(Math.PI), 180.0)
        self.assertEqual(Math.hypot(3, 4), 5.0)
        self.assertEqual(StrictMath.sqrt(81), 9.0)
        with self.assertRaises(ArithmeticError):
            Math.addExact((1 << 63) - 1, 1)
        with self.assertRaises(ArithmeticError):
            Math.toIntExact(1 << 31)

    def test_java_time_unit_conversions_and_long_saturation(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import TimeUnit

        self.assertEqual(TimeUnit.SECONDS.toMillis(3), 3000)
        self.assertEqual(TimeUnit.MILLISECONDS.toSeconds(-1500), -1)
        self.assertEqual(TimeUnit.SECONDS.convert(2, TimeUnit.MINUTES), 120)
        self.assertEqual(TimeUnit.NANOSECONDS.toMillis(999999), 0)
        self.assertEqual(TimeUnit.DAYS.toNanos(1 << 63), (1 << 63) - 1)
        self.assertEqual(TimeUnit.valueOf("HOURS"), TimeUnit.HOURS)
        self.assertEqual(len(TimeUnit.values()), 7)

    def test_java_executor_service_submits_with_context_and_terminates(self):
        import contextvars
        from android_telegram import _JavaExecutionException, install_modules
        install_modules()
        from java.util.concurrent import Executors, TimeUnit

        token = contextvars.ContextVar("executor-context")
        token.set("plugin-state")
        executor = Executors.newSingleThreadExecutor()
        try:
            future = executor.submit(lambda: token.get())
            self.assertEqual(future.get(1, TimeUnit.SECONDS), "plugin-state")
            self.assertTrue(future.isDone())
            failed = executor.submit(lambda: 1 / 0)
            with self.assertRaises(_JavaExecutionException) as raised:
                failed.get()
            self.assertIsInstance(raised.exception.getCause(), ZeroDivisionError)
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(1, TimeUnit.SECONDS))
        self.assertTrue(executor.isShutdown())
        self.assertTrue(executor.isTerminated())

    def test_java_atomic_values_are_thread_safe_and_compare_by_identity(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import Executors, TimeUnit
        from java.util.concurrent.atomic import AtomicBoolean, AtomicInteger, AtomicLong, AtomicReference

        counter = AtomicInteger()
        executor = Executors.newFixedThreadPool(8)
        try:
            futures = [executor.submit(lambda: [counter.incrementAndGet()
                for _ in range(500)]) for _ in range(8)]
            for future in futures:
                future.get(2, TimeUnit.SECONDS)
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(2, TimeUnit.SECONDS))
        self.assertEqual(counter.get(), 4000)
        self.assertTrue(counter.compareAndSet(4000, 4001))
        self.assertFalse(counter.compareAndSet(4000, 0))
        self.assertEqual(AtomicInteger((1 << 31) - 1).incrementAndGet(), -(1 << 31))
        self.assertEqual(AtomicLong((1 << 63) - 1).incrementAndGet(), -(1 << 63))

        flag = AtomicBoolean()
        self.assertTrue(flag.compareAndSet(False, True))
        self.assertTrue(flag.getAndSet(False))
        first, equal_but_distinct = [], []
        reference = AtomicReference(first)
        self.assertFalse(reference.compareAndSet(equal_but_distinct, None))
        self.assertTrue(reference.compareAndSet(first, equal_but_distinct))

    def test_java_countdown_latch_supports_waiters_and_timeouts(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import CountDownLatch, Executors, TimeUnit

        latch = CountDownLatch(1)
        executor = Executors.newSingleThreadExecutor()
        try:
            waiting = executor.submit(lambda: latch.await_(1, TimeUnit.SECONDS))
            latch.countDown()
            self.assertTrue(waiting.get(2, TimeUnit.SECONDS))
            self.assertEqual(latch.getCount(), 0)
            self.assertTrue(latch.await_(0, TimeUnit.MILLISECONDS))
            self.assertFalse(CountDownLatch(1).await_(1, TimeUnit.MILLISECONDS))
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(2, TimeUnit.SECONDS))

    def test_java_semaphore_acquire_release_and_timed_try(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import Semaphore, TimeUnit

        semaphore = Semaphore(2, True)
        self.assertEqual(semaphore.availablePermits(), 2)
        self.assertTrue(semaphore.tryAcquire(2))
        self.assertEqual(semaphore.availablePermits(), 0)
        self.assertFalse(semaphore.tryAcquire())
        self.assertFalse(semaphore.tryAcquire(1, TimeUnit.MILLISECONDS))
        semaphore.release()
        self.assertTrue(semaphore.tryAcquire(1, 1, TimeUnit.SECONDS))
        self.assertEqual(semaphore.drainPermits(), 0)

    def test_java_reentrant_lock_and_concurrent_hash_map_under_contention(self):
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import ConcurrentHashMap, Executors, TimeUnit
        from java.util.concurrent.locks import ReentrantLock

        lock = ReentrantLock()
        lock.lock()
        lock.lock()
        self.assertTrue(lock.isLocked())
        self.assertTrue(lock.isHeldByCurrentThread())
        self.assertEqual(lock.getHoldCount(), 2)
        lock.unlock()
        self.assertEqual(lock.getHoldCount(), 1)
        lock.unlock()
        self.assertFalse(lock.isLocked())
        self.assertTrue(lock.tryLock())
        lock.unlock()

        shared = ConcurrentHashMap()
        self.assertEqual(shared.putIfAbsent("count", 0), None)
        executor = Executors.newFixedThreadPool(8)
        try:
            futures = [executor.submit(lambda: [shared.merge(
                "count", 1, lambda old, new: old + new) for _ in range(500)])
                for _ in range(8)]
            for future in futures:
                future.get(2, TimeUnit.SECONDS)
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(2, TimeUnit.SECONDS))
        self.assertEqual(shared.get("count"), 4000)
        self.assertEqual(shared.computeIfAbsent("other", lambda key: len(key)), 5)
        self.assertEqual(shared.compute("other", lambda key, old: old + 1), 6)
        self.assertEqual(shared.size(), 2)

    def test_java_condition_wait_releases_and_restores_reentrant_lock(self):
        import threading
        from android_telegram import install_modules
        install_modules()
        from java.util.concurrent import Executors, TimeUnit
        from java.util.concurrent.locks import ReentrantLock

        lock = ReentrantLock()
        condition = lock.newCondition()
        ready = threading.Event()
        executor = Executors.newSingleThreadExecutor()

        def waiter():
            lock.lock()
            lock.lock()
            ready.set()
            signaled = condition.await_(2, TimeUnit.SECONDS)
            hold_count = lock.getHoldCount()
            lock.unlock()
            lock.unlock()
            return signaled, hold_count

        try:
            future = executor.submit(waiter)
            self.assertTrue(ready.wait(1))
            lock.lock()
            try:
                condition.signalAll()
            finally:
                lock.unlock()
            self.assertEqual(future.get(3, TimeUnit.SECONDS), (True, 2))
        finally:
            executor.shutdown()
        self.assertTrue(executor.awaitTermination(2, TimeUnit.SECONDS))
        self.assertFalse(lock.isLocked())
        with self.assertRaises(RuntimeError):
            condition.signal()

    def test_android_shared_preferences_persist_typed_values_and_notify(self):
        import tempfile
        from android_telegram import install_modules
        install_modules()
        from android.content import Context
        from android_telegram import ApplicationLoader, _DesktopSharedPreferences
        import file_utils

        class Listener:
            def __init__(self):
                self.changed = []

            def onSharedPreferenceChanged(self, preferences, key):
                self.changed.append(key)

        with tempfile.TemporaryDirectory() as root:
            with patch.object(file_utils, "get_plugins_dir", return_value=root):
                context = ApplicationLoader.applicationContext
                self.assertIsInstance(context, Context)
                preferences = context.getSharedPreferences("plugin-state",
                    Context.MODE_PRIVATE)
                listener = Listener()
                preferences.registerOnSharedPreferenceChangeListener(listener)
                self.assertTrue(preferences.edit()
                    .putString("name", "Ayu")
                    .putInt("count", 7)
                    .putLong("large", 2**40)
                    .putFloat("ratio", 1.25)
                    .putBoolean("enabled", True)
                    .putStringSet("tags", {"a", "b"})
                    .commit())
                self.assertEqual(preferences.getString("name", ""), "Ayu")
                self.assertEqual(preferences.getInt("count", 0), 7)
                self.assertEqual(preferences.getLong("large", 0), 2**40)
                self.assertEqual(preferences.getFloat("ratio", 0), 1.25)
                self.assertTrue(preferences.getBoolean("enabled", False))
                self.assertEqual(preferences.getStringSet("tags", set()), {"a", "b"})
                self.assertEqual(set(listener.changed), {
                    "name", "count", "large", "ratio", "enabled", "tags"})
                path = preferences._path
                reloaded = _DesktopSharedPreferences(path)
                self.assertEqual(reloaded.getAll()["tags"], {"a", "b"})
                with self.assertRaises(TypeError):
                    preferences.getBoolean("count", False)
                self.assertTrue(preferences.edit().remove("name").clear()
                    .putString("after-clear", "ok").commit())
                self.assertEqual(preferences.getAll(), {"after-clear": "ok"})

    def test_java_http_stream_read_fills_mutable_buffer(self):
        from android_telegram import _DesktopHttpInputStream
        from io import BytesIO
        stream = _DesktopHttpInputStream(BytesIO(b"abcdef"))
        buffer = bytearray(5)
        self.assertEqual(stream.read(buffer, 1, 3), 3)
        self.assertEqual(buffer, b"\x00abc\x00")
        self.assertEqual(stream.read(buffer), 3)
        self.assertEqual(buffer, b"defc\x00")
        self.assertEqual(stream.read(buffer), -1)
        stream.close()

    def test_java_file_child_and_file_output_stream_buffer_write(self):
        from android_telegram import install_modules
        install_modules()
        from java.io import File, FileInputStream, FileOutputStream
        with tempfile.TemporaryDirectory() as temp_dir:
            folder = File(temp_dir, "cache")
            self.assertTrue(folder.mkdirs())
            self.assertTrue(folder.isDirectory())
            self.assertFalse(folder.mkdirs())
            self.assertEqual(folder.getParentFile(), File(temp_dir))
            target = File(folder, "plugin.py")
            self.assertTrue(target.createNewFile())
            self.assertFalse(target.createNewFile())
            self.assertTrue(target.isFile())
            input_stream = FileInputStream(target)
            try:
                self.assertEqual(input_stream.available(), 0)
            finally:
                input_stream.close()
            stream = FileOutputStream(target)
            try:
                self.assertEqual(stream.write(bytearray(b"_ABCD_"), 1, 4), 4)
            finally:
                stream.close()
            self.assertEqual(Path(target.getAbsolutePath()).read_bytes(), b"ABCD")
            self.assertTrue(target.exists())
            self.assertEqual(target.length(), 4)
            input_stream = FileInputStream(target)
            try:
                self.assertEqual(input_stream.available(), 4)
                input_stream.mark(4)
                self.assertEqual(input_stream.skip(2), 2)
                buffer = bytearray(2)
                self.assertEqual(input_stream.read(buffer), 2)
                self.assertEqual(buffer, b"CD")
                input_stream.reset()
                self.assertEqual(input_stream.read(), b"ABCD")
            finally:
                input_stream.close()
            with FileOutputStream(target, True) as stream:
                stream.write(b"!")
            self.assertEqual(Path(target.getAbsolutePath()).read_bytes(), b"ABCD!")
            self.assertEqual(folder.list(), ["plugin.py"])
            self.assertEqual(folder.listFiles(), [target])
            self.assertEqual(target.toURI().getScheme(), "file")
            self.assertTrue(target.toURI().toString().endswith("/cache/plugin.py"))
            self.assertTrue(target.delete())
            self.assertFalse(target.exists())
            self.assertTrue(folder.delete())
            self.assertFalse(folder.isDirectory())

    def test_listener_adapters_dispatch_expected_arguments_and_results(self):
        clicks = []
        click = OnClickListener(clicks.append)
        click.onClick("view")
        self.assertEqual(clicks, ["view"])

        self.assertTrue(OnLongClickListener(lambda _view: True).onLongClick("view"))
        self.assertFalse(OnLongClickListener(lambda _view: False).onLongClick("view"))
        self.assertTrue(OnLongClickListener(lambda _view: None).onLongClick("view"))
        self.assertTrue(OnLongClickListener(lambda _view: 1).onLongClick("view"))
        with self.assertRaises(TypeError):
            OnClickListener(None)
        with self.assertLogs("ayugram.plugin.external", level="DEBUG"):
            self.assertFalse(OnLongClickListener(
                lambda _view: (_ for _ in ()).throw(ValueError("bad")))
                .onLongClick("view"))

    def test_runnable_and_listeners_stop_with_plugin_scope(self):
        plugin_id = "listener_lifecycle_test"
        lifecycle.begin(plugin_id)
        seen = []
        with lifecycle.plugin_context(plugin_id):
            runnable = R(lambda: seen.append("run"))
            click = OnClickListener(lambda view: seen.append(view))
            long_click = OnLongClickListener(lambda _view: True)
        runnable.run()
        click.onClick("first")
        self.assertTrue(long_click.onLongClick("view"))
        lifecycle.stop(plugin_id)
        runnable.run()
        click.onClick("after-unload")
        self.assertFalse(long_click.onLongClick("view"))
        self.assertEqual(seen, ["run", "first"])

    def test_clipboard_helper_emits_copy_and_success_bulletin(self):
        with self.assertRaises(TypeError):
            copy_to_clipboard(123)
        with collect_effects() as effects:
            copy_to_clipboard("text")
        self.assertEqual(effects, [
            {"type": "clipboard", "text": "text"},
            {"type": "bulletin", "text": "Text copied to clipboard",
                "kind": "success", "duration": 2500},
        ])
        with self.assertRaisesRegex(RuntimeError, "outside a host callback"):
            copy_to_clipboard("text")


if __name__ == "__main__":
    unittest.main()
