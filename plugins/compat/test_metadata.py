import hashlib
import tempfile
import unittest
from pathlib import Path

from metadata import inspect_source


class MetadataTests(unittest.TestCase):
    def test_sdk_metadata_parser_limits_are_exported(self):
        from extera_utils.metadata_parser import MAX_SOURCE_BYTES, MAX_STATEMENT_CHARS

        self.assertEqual(MAX_SOURCE_BYTES, 64 * 1024 * 1024)
        self.assertEqual(MAX_STATEMENT_CHARS, 64 * 1024)

    def test_android_os_import_warnings_are_symbol_specific(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "android_os.plugin"
            path.write_text(
                'from android.os import Bundle, SystemClock, Parcel\n'
                '__id__ = "android_os"\n__name__ = "Android OS"\n',
                encoding="utf-8")
            self.assertEqual(inspect_source(path).compatibility_warnings, [])

            path.write_text(
                'from android.os import Bundle, UnknownSystemApi\n'
                '__id__ = "android_unknown"\n__name__ = "Unknown Android API"\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertEqual(len(warnings), 1)
            self.assertIn("android.os.UnknownSystemApi", warnings[0])
            self.assertIn("unavailable", warnings[0])

            path.write_text(
                'import android.os\n'
                '__id__ = "android_os_module"\n__name__ = "Android OS module"\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertEqual(len(warnings), 1)
            self.assertIn("android.os", warnings[0])

    def test_android_util_import_warnings_are_symbol_specific(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "android_util.plugin"
            path.write_text(
                'from android.util import Log, Base64, Base64InputStream, '
                'Base64OutputStream, SparseArray, DisplayMetrics\n'
                '__id__ = "android_util"\n__name__ = "Android util"\n',
                encoding="utf-8")
            self.assertEqual(inspect_source(path).compatibility_warnings, [])

            path.write_text(
                'from android.util import SparseArray, UnknownUtility\n'
                '__id__ = "android_base64"\n__name__ = "Android Base64"\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertEqual(len(warnings), 1)
            self.assertIn("android.util.UnknownUtility", warnings[0])

    def test_android_window_insets_bridge_is_not_reported_unsupported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "window_insets.plugin"
            path.write_text(
                'from android.view import View, WindowInsets, VelocityTracker\n'
                '__id__ = "window_insets"\n__name__ = "Window insets"\n'
                'def apply(v, insets):\n'
                '    return insets.getInsets(WindowInsets.Type.navigationBars()).bottom\n'
                'Listener = find_class("android.view.View$OnApplyWindowInsetsListener")\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertFalse(any("WindowInsets" in warning
                or "OnApplyWindowInsetsListener" in warning
                for warning in warnings), warnings)

    def test_partial_android_view_family_warning_is_deduplicated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "android_views.plugin"
            path.write_text(
                'from android.view import View, WindowInsets\n'
                'from android.view.animation import (AnimationSet, AlphaAnimation, '
                'TranslateAnimation, AccelerateInterpolator)\n'
                '__id__ = "android_views"\n__name__ = "Android views"\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            view_warnings = [warning for warning in warnings
                if warning.startswith("android.view:")]
            self.assertEqual(len(view_warnings), 1, warnings)
            self.assertNotIn("AlphaAnimation:", "\n".join(warnings))
            self.assertNotIn("VelocityTracker:", "\n".join(warnings))

    def test_android_media_codec_imports_are_recognized_as_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "android_media.plugin"
            path.write_text(
                'from android.media import MediaMetadataRetriever, MediaCodecList\n'
                '__id__ = "android_media"\n__name__ = "Android media"\n',
                encoding="utf-8")
            self.assertEqual(inspect_source(path).compatibility_warnings, [])

            path.write_text(
                'from android.media import MediaMetadataRetriever\n'
                '__id__ = "media_metadata"\n__name__ = "Media metadata"\n',
                encoding="utf-8")
            self.assertEqual(inspect_source(path).compatibility_warnings, [])

    def test_dynamic_java_class_lookup_reports_declared_package_families(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dynamic_classes.plugin"
            path.write_text(
                'from java.lang import Class\n'
                'EXOPLAYER_PACKAGES = ("com.google.android.exoplayer2", '
                '"androidx.media3.exoplayer")\n'
                'def load_class(name):\n'
                '    return Class.forName(name, False, None)\n'
                '__id__ = "dynamic_classes"\n'
                '__name__ = "Dynamic classes"\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertFalse(any("com.google.android.exoplayer2" in warning
                for warning in warnings), warnings)
            self.assertFalse(any("androidx.media3.exoplayer" in warning
                for warning in warnings), warnings)

    def test_metadata_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.plugin"
            marker = Path(directory) / "executed"
            source = (
                'from base_plugin import BasePlugin\n'
                'import android.widget\n'
                '__id__ = "example"\n'
                '__name__ = "Example"\n'
                '__version__ = "1.0"\n'
                '__description__ = ("first " "second")\n'
                '__requirements__ = ["requests", "pillow"]\n'
                '__min_version__ = "12.0"\n'
                f'open({str(marker)!r}, "w").close()\n'
            ).encode()
            path.write_bytes(source)
            result = inspect_source(path)
            self.assertFalse(marker.exists())
            self.assertEqual(result.sha256, hashlib.sha256(source).hexdigest())
            self.assertEqual(result.metadata["description"], "first second")
            self.assertEqual(result.metadata["requirements"], ["requests", "pillow"])
            self.assertEqual(result.metadata["app_version"], ">=12.0")
            self.assertEqual(result.imports, ["android.widget", "base_plugin"])
            self.assertEqual(result.warnings, [])
            self.assertEqual(len(result.compatibility_warnings), 1)
            self.assertTrue(any("android.widget" in warning
                for warning in result.compatibility_warnings))

    def test_incompatible_app_version_is_reported_against_bridge_level(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "future_app_version.plugin"
            path.write_text(
                '__id__ = "future_app_version"\n__name__ = "Future version"\n'
                '__app_version__ = ">=99.0.0"\n', encoding="utf-8")
            result = inspect_source(path)
            self.assertTrue(any("compatibility level 12.9.0" in warning
                for warning in result.compatibility_warnings))

    def test_invalid_app_version_requirement_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad_app_version.plugin"
            path.write_text(
                '__id__ = "bad_app_version"\n__name__ = "Bad version"\n'
                '__app_version__ = "banana"\n', encoding="utf-8")
            result = inspect_source(path)
            self.assertTrue(any("Invalid __app_version__" in warning
                for warning in result.compatibility_warnings))

    def test_desktop_mentions_adapter_lookup_is_not_reported_unsupported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "android_api.plugin"
            path.write_text(
                'from hook_utils import find_class\n'
                'MentionsAdapter = find_class("org.telegram.ui.Adapters.MentionsAdapter")\n',
                encoding="utf-8")
            result = inspect_source(path)
            self.assertEqual(result.compatibility_warnings, [])

    def test_legacy_animation_listener_lookup_is_recognized(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "animation_listener.plugin"
            path.write_text(
                'from hook_utils import find_class\n'
                'Listener = find_class("android.view.animation.Animation$AnimationListener")\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertFalse(any("Animation$AnimationListener" in warning
                for warning in warnings), warnings)

    def test_editor_action_listener_lookup_is_recognized(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "editor_listener.plugin"
            path.write_text(
                'from hook_utils import find_class\n'
                'Listener = find_class("android.widget.TextView$OnEditorActionListener")\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertFalse(any("OnEditorActionListener" in warning
                for warning in warnings), warnings)

    def test_android_view_listener_lookups_are_recognized(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "view_listeners.plugin"
            path.write_text(
                'from hook_utils import find_class\n'
                'Click = find_class("android.view.View$OnClickListener")\n'
                'Layout = find_class("android.view.ViewTreeObserver$OnGlobalLayoutListener")\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertFalse(any("OnClickListener" in warning
                or "OnGlobalLayoutListener" in warning
                for warning in warnings), warnings)

    def test_supported_import_from_adapter_module_does_not_warn(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "adapter_import.plugin"
            path.write_text(
                'from org.telegram.ui.Adapters import MentionsAdapter\n',
                encoding="utf-8")
            result = inspect_source(path)
            self.assertEqual(result.compatibility_warnings, [])

    def test_unbridged_android_adapter_is_still_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unbridged_adapter.plugin"
            path.write_text(
                'from hook_utils import find_class\n'
                'Cell = find_class("org.telegram.ui.Adapters.ChatMessageCell")\n',
                encoding="utf-8")
            result = inspect_source(path)
            self.assertTrue(any("ChatMessageCell" in warning
                for warning in result.compatibility_warnings))

    def test_java_class_for_name_lookups_are_reported_as_unsupported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "proxy_ui.plugin"
            path.write_text(
                'from java import jclass\n'
                'Activity = jclass("java.lang.Class").forName(\n'
                '    "org.telegram.ui.ProxyListActivity")\n'
                'CheckCell = jclass("org.telegram.ui.Cells.TextCheckCell")\n'
                'ActionCell = jclass("org.telegram.ui.Cells.TextSettingsCell")\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertEqual(len(warnings), 1)
            self.assertTrue(any("ProxyListActivity" in warning
                for warning in warnings))
            self.assertFalse(any("TextCheckCell" in warning
                for warning in warnings))
            self.assertFalse(any("TextSettingsCell" in warning
                for warning in warnings))

    def test_android_partial_hook_targets_are_reported_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "partial_hooks.plugin"
            path.write_text(
                'from hook_utils import get_field, get_method\n'
                'def install(plugin):\n'
                '    plugin.hook_call_site(\n'
                '        get_method("org.telegram.ui.Cells.DialogCell", "buildLayout"),\n'
                '        get_method("org.telegram.messenger.UserObject", "getUserName"),\n'
                '        lambda chain: chain.proceed())\n'
                '    get_method("org.telegram.ui.Cells.ChatMessageCell", "measureTime")\n'
                '    get_field("org.telegram.tgnet.TLRPC$Message", "views")\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertFalse(any("DialogCell.buildLayout" in warning
                for warning in warnings))
            self.assertFalse(any("ChatMessageCell.measureTime" in warning
                for warning in warnings))
            self.assertFalse(any("TLRPC.Message" in warning
                for warning in warnings))
            self.assertFalse(any("UserObject" in warning for warning in warnings))

    def test_constant_android_hook_targets_are_reported_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "constant_partial_hooks.plugin"
            path.write_text(
                'from hook_utils import get_method\n'
                'TARGET_PACKAGE = "org.telegram.ui."\n'
                'TARGET_CLASS = TARGET_PACKAGE + "Cells.DialogCell"\n'
                'RUNTIME_TARGET = load_target()\n'
                'def install(plugin):\n'
                '    plugin.hook_call_site(\n'
                '        get_method(TARGET_CLASS, "buildLayout"),\n'
                '        get_method(RUNTIME_TARGET, "method"),\n'
                '        lambda chain: chain.proceed())\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertFalse(any("org.telegram.ui.Cells.DialogCell" in warning
                for warning in warnings))
            self.assertFalse(any("load_target" in warning for warning in warnings))

    def test_bridged_exteragram_plugin_package_is_not_reported_unsupported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plugin_controller.plugin"
            path.write_text(
                'from com.exteragram.messenger.plugins import PluginsController, Plugin\n'
                '__id__ = "plugin_controller"\n__name__ = "Plugin Controller"\n',
                encoding="utf-8")
            self.assertEqual(inspect_source(path).compatibility_warnings, [])

    def test_existing_exteragram_desktop_facades_are_not_reported_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "desktop_facades.plugin"
            path.write_text(
                'from com.exteragram.messenger.utils.text import LocaleUtils\n'
                'from com.exteragram.messenger.pillstack.core import '
                'PillRegistry, PillStackConfig\n'
                'from com.exteragram.messenger.pillstack.ui import '
                'PillStackPreferencesActivity\n'
                'from com.exteragram.messenger.pillstack.ui.pills import BasePill\n'
                'from com.exteragram.messenger.plugins.ui.components.templates '
                'import UniversalFragment\n'
                '__id__ = "desktop_facades"\n__name__ = "Desktop facades"\n',
                encoding="utf-8")
            self.assertEqual(inspect_source(path).compatibility_warnings, [])

    def test_androidx_warning_identifies_the_bridged_subset(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "androidx_plugin.plugin"
            path.write_text(
                'from androidx.core.content import ContextCompat\n'
                '__id__ = "androidx_plugin"\n__name__ = "AndroidX Plugin"\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertEqual(len(warnings), 1)
            self.assertIn("ContextCompat.getDrawable", warnings[0])
            self.assertIn("NestedScrollView", warnings[0])
            self.assertIn("named Android and Telegram color resources", warnings[0])
            self.assertIn("getColorStateList", warnings[0])
            self.assertIn("checkSelfPermission", warnings[0])
            self.assertNotIn("ContextCompat.getColor", warnings[0])

    def test_dalvik_loader_warning_distinguishes_facade_from_bytecode_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dalvik_plugin.plugin"
            path.write_text(
                'from dalvik.system import InMemoryDexClassLoader\n'
                '__id__ = "dalvik_plugin"\n__name__ = "Dalvik Plugin"\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertEqual(len(warnings), 1)
            self.assertIn("safe Desktop facade", warnings[0])
            self.assertIn("execution remains unavailable", warnings[0])

    def test_plugin_settings_activity_import_reports_desktop_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plugin_activity.plugin"
            path.write_text(
                'from com.exteragram.messenger.plugins.ui import PluginSettingsActivity\n'
                '__id__ = "plugin_activity"\n__name__ = "Plugin Activity"\n',
                encoding="utf-8")
            warnings = inspect_source(path).compatibility_warnings
            self.assertEqual(warnings, [])

    def test_sdk_requirement_is_reported_when_host_sdk_is_too_old(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "new_sdk.plugin"
            path.write_text(
                '__id__ = "new_sdk"\n__name__ = "New SDK"\n'
                '__sdk_version__ = ">=1.4.7.0"\n', encoding="utf-8")
            result = inspect_source(path)
            self.assertTrue(any("requires exteraGram SDK" in warning
                for warning in result.compatibility_warnings))

    def test_satisfied_sdk_requirement_has_no_compatibility_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "compatible_sdk.plugin"
            path.write_text(
                '__id__ = "compatible_sdk"\n__name__ = "Compatible SDK"\n'
                '__sdk_version__ = ">=1.4.6.5,<1.5"\n', encoding="utf-8")
            result = inspect_source(path)
            self.assertEqual(result.compatibility_warnings, [])

    def test_dynamic_metadata_is_not_executed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dynamic.py"
            path.write_text('__id__ = str("hello")\n__version__ = "1"\n', encoding="utf-8")
            result = inspect_source(path)
            self.assertNotIn("id", result.metadata)
            self.assertIn("Metadata __id__ is not a literal", result.warnings)
            self.assertIn("Plugin ID is missing", result.warnings)

    def test_version_is_optional(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "minimal.plugin"
            path.write_text('__id__ = "minimal"\n__name__ = "Minimal"\n', encoding="utf-8")
            self.assertEqual(inspect_source(path).warnings, [])

    def test_android_binary_payloads_are_reported_for_elyx_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plugin"
            path.mkdir()
            (path / "refmap.json").write_text(
                '{"main":"main.py","metainfo":"metainfo.json"}',
                encoding="utf-8")
            (path / "metainfo.json").write_text(
                '{"id":"android_payload","name":"Android payload"}',
                encoding="utf-8")
            (path / "main.py").write_text("", encoding="utf-8")
            (path / "classes.dex").write_bytes(b"dex")
            (path / "libplugin.so").write_bytes(b"elf")

            warnings = inspect_source(path).compatibility_warnings
            self.assertTrue(any("DEX bytecode" in warning for warning in warnings))
            self.assertTrue(any("Android native .so" in warning for warning in warnings))

    def test_elyx_directory_resolves_main_file_case_insensitively(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plugin"
            path.mkdir()
            (path / "refmap.json").write_text(
                '{"main":"main.py","metainfo":"MetaInfo.JSON"}',
                encoding="utf-8")
            (path / "MetaInfo.JSON").write_text(
                '{"id":"case_plugin","name":"Case plugin"}',
                encoding="utf-8")
            (path / "Main.py").write_text("", encoding="utf-8")
            result = inspect_source(path)
            self.assertEqual(result.main_file, "Main.py")
            self.assertEqual(result.metadata["id"], "case_plugin")

    def test_android_binary_payloads_are_reported_for_elyx_archive(self):
        from zipfile import ZipFile

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plugin.elyx"
            with ZipFile(path, "w") as archive:
                archive.writestr("refmap.json",
                    '{"main":"main.py","metainfo":"metainfo.json"}')
                archive.writestr("metainfo.json",
                    '{"id":"android_payload","name":"Android payload"}')
                archive.writestr("main.py", "")
                archive.writestr("packit/dex/packit.dex", b"dex")
                archive.writestr("packit/native/arm64-v8a/libplugin.so", b"elf")

            warnings = inspect_source(path).compatibility_warnings
            self.assertTrue(any("DEX bytecode" in warning for warning in warnings))
            self.assertTrue(any("Android native .so" in warning for warning in warnings))

    def test_elyx_archive_resolves_main_file_case_insensitively(self):
        from zipfile import ZipFile

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plugin.elyx"
            with ZipFile(path, "w") as archive:
                archive.writestr("refmap.json",
                    '{"main":"main.py","metainfo":"MetaInfo.JSON"}')
                archive.writestr("MetaInfo.JSON",
                    '{"id":"case_plugin","name":"Case plugin"}')
                archive.writestr("Main.py", "")
            result = inspect_source(path)
            self.assertEqual(result.main_file, "Main.py")
            self.assertEqual(result.metadata["id"], "case_plugin")

    def test_syntax_error_and_unsupported_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.plugin"
            path.write_text("class Broken(:\n", encoding="utf-8")
            with self.assertRaises(SyntaxError):
                inspect_source(path)
            with self.assertRaises(ValueError):
                inspect_source(path.with_suffix(".zip"))


if __name__ == "__main__":
    unittest.main()
