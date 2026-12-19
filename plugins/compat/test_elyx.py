import json
import base64
import gzip
import os
import py_compile
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from metadata import _parse_elyx_data, inspect_source
from dependencies import normalize_requirements
from runtime import PluginRuntime


class ElyxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.archive = self.root / "portable.elyx"

    def tearDown(self):
        self.temp.cleanup()

    def write_archive(self, extra=None):
        files = {
            "refmap.yaml": json.dumps({"metainfo": "metainfo.yaml", "main": "src/main.py"}),
            "metainfo.yaml": json.dumps({
                "__id__": "elyx_probe", "__name__": "Elyx Probe",
                "__version__": "1.2", "__requirements__": ["requests"],
            }),
            "src/main.py": '''
from base_plugin import BasePlugin, HookResult, HookStrategy
from .helper import SUFFIX
__id__ = "elyx_probe"
__name__ = "Elyx Probe"
class Probe(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        params.message += SUFFIX
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''',
            "src/helper.py": "SUFFIX = ' from elyx'\n",
        }
        if extra:
            files.update(extra)
        with zipfile.ZipFile(self.archive, "w", zipfile.ZIP_DEFLATED) as output:
            for name, value in files.items():
                output.writestr(name, value)

    def test_elyx_plugin_public_archive_metadata_api(self):
        path = self.write_archive({
            "refmap.yaml": json.dumps({
                "metainfo": "metainfo.yaml", "main": "src/main.py",
                "strings": "strings"}),
            "strings/strings_en.json": json.dumps({"welcome": "Hello"}),
            "strings/strings_ru.json": json.dumps({"welcome": "Привет"}),
        })
        from android_telegram import install_modules
        install_modules()
        from elyxcore._plugin import ElyxPlugin
        with zipfile.ZipFile(self.archive) as archive:
            plugin = ElyxPlugin.from_archive(archive)
            self.assertEqual(plugin.structure.main_file_path, "src/main.py")
            self.assertEqual(plugin.get_refmap()["strings"], "strings")
            self.assertEqual(plugin.get_metainfo()["id"], "elyx_probe")
            self.assertEqual(plugin.get_file_content(path="src/main.py").count("BasePlugin"), 2)
            self.assertEqual(plugin.get_strings(), {
                "en": {"welcome": "Hello"},
                "ru": {"welcome": "Привет"},
            })
            metadata, strings = ElyxPlugin.read_metainfo(archive)
            self.assertEqual(metadata["name"], "Elyx Probe")
            self.assertEqual(strings["ru"]["welcome"], "Привет")

    def test_metadata_is_read_without_executing_main(self):
        marker = self.root / "executed"
        self.write_archive({
            "src/main.py": f"open({str(marker)!r}, 'w').close()\n",
        })
        result = inspect_source(self.archive)
        self.assertEqual(result.metadata["id"], "elyx_probe")
        self.assertEqual(result.metadata["requirements"], ["requests"])
        self.assertEqual(result.main_file, "src/main.py")
        self.assertFalse(marker.exists())

    def test_android_binary_payloads_are_reported_for_archives_and_projects(self):
        payloads = {
            "packit/dex/packit.dex": b"dex\n035\0payload",
            "packit/native/arm64-v8a/libpackitdb.so": b"ELF\0payload",
        }
        self.write_archive(payloads)
        archive_warnings = inspect_source(self.archive).compatibility_warnings
        self.assertTrue(any("DEX bytecode" in warning for warning in archive_warnings),
            archive_warnings)
        self.assertTrue(any("native .so libraries" in warning
            for warning in archive_warnings), archive_warnings)

        project = self.root / "project"
        for name, content in {
            "refmap.yaml": json.dumps({"metainfo": "metainfo.yaml", "main": "src/main.py"}),
            "metainfo.yaml": json.dumps({"__id__": "elyx_probe", "__name__": "Elyx Probe"}),
            "src/main.py": "__id__ = 'elyx_probe'\n__name__ = 'Elyx Probe'\n",
            **payloads,
        }.items():
            target = project / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content.encode() if isinstance(content, str) else content)
        project_warnings = inspect_source(project).compatibility_warnings
        self.assertTrue(any("DEX bytecode" in warning for warning in project_warnings),
            project_warnings)
        self.assertTrue(any("native .so libraries" in warning
            for warning in project_warnings), project_warnings)

    def test_elyx_project_directory_loads_and_validates(self):
        from elyxcore._plugin import ElyxPlugin

        project = self.root / "elyx_project"
        (project / "src").mkdir(parents=True)
        (project / "assets").mkdir()
        (project / "strings").mkdir()
        (project / "wheels").mkdir()
        (project / "refmap.yaml").write_text(json.dumps({
            "metainfo": "metainfo.yaml", "main": "src/main.py",
            "assets": "assets", "strings": "strings", "wheels": "wheels",
        }), encoding="utf-8")
        (project / "metainfo.yaml").write_text(json.dumps({
            "__id__": "elyx_directory", "__name__": "Elyx Directory",
            "__version__": "1.0",
        }), encoding="utf-8")
        (project / "src" / "main.py").write_text(
            "from base_plugin import BasePlugin\nclass Plugin(BasePlugin): pass\n",
            encoding="utf-8")
        (project / "strings" / "strings_en.yml").write_text(
            '{"welcome": "Hello"}', encoding="utf-8")
        (project / "assets" / "badge.txt").write_text(
            "elyx asset", encoding="utf-8")

        plugin = ElyxPlugin(dir_path=project)
        self.assertEqual(plugin.structure.main_file_path, "src/main.py")
        self.assertEqual(plugin.get_metainfo()["id"], "elyx_directory")
        self.assertIs(ElyxPlugin.instances_by_id["elyx_directory"], plugin)
        self.assertTrue(plugin.validate())
        self.assertEqual(plugin.load_structure().main_file_path, "src/main.py")
        env = plugin.get_environment_vars()
        self.assertEqual(env["assets"].get("badge").path.read_text(
            encoding="utf-8"), "elyx asset")

    def test_runtime_loads_elyx_project_directory(self):
        project = self.root / "loadable_project"
        (project / "src").mkdir(parents=True)
        (project / "refmap.yml").write_text(json.dumps({
            "metainfo": "metainfo.yml", "main": "src/main.py",
        }), encoding="utf-8")
        (project / "metainfo.yml").write_text(json.dumps({
            "id": "elyx_dir_runtime", "name": "Directory Runtime",
        }), encoding="utf-8")
        (project / "src" / "helper.py").write_text(
            'VALUE = "directory import works"\n', encoding="utf-8")
        (project / "src" / "main.py").write_text('''
from base_plugin import BasePlugin
from .helper import VALUE
__id__ = "elyx_dir_runtime"
__name__ = "Directory Runtime"
class Plugin(BasePlugin):
    def on_plugin_load(self): self.set_setting("probe", VALUE)
''', encoding="utf-8")
        runtime = PluginRuntime()
        try:
            runtime.load(project, dependency_requirements=[])
            plugin = runtime._plugins["elyx_dir_runtime"][0]
            self.assertEqual(plugin.get_setting("probe"),
                "directory import works")
        finally:
            runtime.close()

    def test_elyx_project_directory_rejects_missing_declared_assets(self):
        from elyxcore._plugin import ElyxPlugin, ValidationError

        project = self.root / "elyx_invalid_directory"
        project.mkdir()
        (project / "refmap.yml").write_text(json.dumps({
            "metainfo": "metainfo.yml", "main": "main.py",
            "assets": "missing_assets",
        }), encoding="utf-8")
        (project / "metainfo.yml").write_text(json.dumps({
            "__id__": "elyx_invalid", "__name__": "Invalid Elyx",
        }), encoding="utf-8")
        (project / "main.py").write_text("class Plugin: pass\n", encoding="utf-8")
        with self.assertRaisesRegex(ValidationError, "assets directory not found"):
            ElyxPlugin(dir_path=project)

    def test_elyx_project_directory_reads_default_and_file_strings(self):
        from elyxcore._plugin import ElyxPlugin

        project = self.root / "elyx_default_strings"
        (project / "strings").mkdir(parents=True)
        (project / "metainfo.yml").write_text(json.dumps({
            "__id__": "elyx_default_strings", "__name__": "Default Strings",
        }), encoding="utf-8")
        (project / "main.py").write_text("class Plugin: pass\n", encoding="utf-8")
        (project / "refmap.yml").write_text(json.dumps({"main": "main.py"}),
            encoding="utf-8")
        (project / "strings" / "strings_ru.yml").write_text(
            '{"welcome": "Привет"}', encoding="utf-8")

        plugin = ElyxPlugin(dir_path=project)
        self.assertEqual(plugin.get_strings()["ru"]["welcome"], "Привет")
        self.assertEqual(plugin.get_environment_vars()["strings"].get_with_locale(
            "welcome", locale="ru"), "Привет")

        file_project = self.root / "elyx_file_strings"
        file_project.mkdir()
        (file_project / "refmap.yml").write_text(json.dumps({
            "main": "main.py", "strings": "translations.yaml",
        }), encoding="utf-8")
        (file_project / "metainfo.yml").write_text(json.dumps({
            "__id__": "elyx_file_strings", "__name__": "File Strings",
        }), encoding="utf-8")
        (file_project / "main.py").write_text("class Plugin: pass\n", encoding="utf-8")
        (file_project / "translations.yaml").write_text(
            '{"welcome": "Hello"}', encoding="utf-8")
        plugin = ElyxPlugin(dir_path=file_project)
        self.assertEqual(plugin.get_strings()["en"]["welcome"], "Hello")

    def test_elyx_zip_suffixes_are_inspected_and_loaded(self):
        self.write_archive()
        for suffix in (".elyx.zip", ".eaf.zip"):
            with self.subTest(suffix=suffix):
                archive = self.root / ("portable" + suffix)
                archive.write_bytes(self.archive.read_bytes())
                inspection = inspect_source(archive)
                self.assertEqual(inspection.metadata["id"], "elyx_probe")
                runtime = PluginRuntime()
                try:
                    runtime.load(archive, dependency_requirements=[])
                    self.assertEqual(runtime.send_message(0, "hello")["message"],
                        "hello from elyx")
                finally:
                    runtime.close()

    def test_bundled_wheel_imports_through_elyx_runtime(self):
        wheel = self.root / "wheelhouse"
        wheel.mkdir()
        wheel_path = wheel / "wheel_demo-1.0-py3-none-any.whl"
        def write_wheel(value):
            with zipfile.ZipFile(wheel_path, "w") as output:
                output.writestr("wheel_demo/__init__.py", f"VALUE = {value!r}\n")
                output.writestr("wheel_demo-1.0.dist-info/METADATA",
                    "Metadata-Version: 2.1\nName: wheel-demo\nVersion: 1.0\n")
                output.writestr("wheel_demo-1.0.dist-info/WHEEL",
                    "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\n"
                    "Tag: py3-none-any\n")

        write_wheel("from bundled wheel")
        archive = self.root / "wheel_plugin.elyx"
        def write_plugin_archive():
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
                output.writestr("refmap.yml", json.dumps({
                    "metainfo": "metainfo.yml", "main": "main.py", "wheels": "wheels",
                }))
                output.writestr("metainfo.yml", json.dumps({
                    "__id__": "elyx_wheel_probe", "__name__": "Elyx Wheel Probe",
                    "__version__": "1.0",
                }))
                output.writestr("main.py", """
from base_plugin import BasePlugin
from wheel_demo import VALUE
__id__ = "elyx_wheel_probe"
__name__ = "Elyx Wheel Probe"
class Probe(BasePlugin):
    pass
""")
                output.write(wheel_path, "wheels/wheel_demo-1.0-py3-none-any.whl")

        write_plugin_archive()

        runtime = PluginRuntime(dependency_dir=self.root / "plugins" / "libs")
        try:
            runtime.load(archive, dependency_requirements=[])
            module = __import__(runtime._plugins["elyx_wheel_probe"][1],
                fromlist=["*"])
            self.assertEqual(module.VALUE, "from bundled wheel")
            self.assertIn("elyx_wheel_probe", runtime._plugin_wheel_dirs)
            runtime.unload("elyx_wheel_probe")

            write_wheel("updated bundled wheel")
            write_plugin_archive()
            runtime.load(archive, dependency_requirements=[])
            module = __import__(runtime._plugins["elyx_wheel_probe"][1],
                fromlist=["*"])
            self.assertEqual(module.VALUE, "updated bundled wheel")
            wheel_dirs = list((self.root / "plugins" / "elyx-wheels"
                / "elyx_wheel_probe").iterdir())
            self.assertEqual(len(wheel_dirs), 1)
        finally:
            runtime.close()

    def test_two_elyx_plugins_isolate_same_named_local_modules(self):
        import sys
        archives = []
        for plugin_id, value, nested in (
                ("elyx_first", "first", "nested-first"),
                ("elyx_second", "second", "nested-second")):
            archive = self.root / f"{plugin_id}.elyx"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
                files = {
                    "refmap.yml": json.dumps({"metainfo": "metainfo.yml", "main": "main.py"}),
                    "metainfo.yml": json.dumps({
                        "__id__": plugin_id, "__name__": plugin_id,
                        "__version__": "1.0",
                    }),
                    "main.py": '''
from base_plugin import BasePlugin
from helper import VALUE
from elyx import import_module
DYNAMIC = import_module("dynamic_helper").VALUE
RELATIVE = import_module(".relative_helper", __package__).VALUE
import features.part
FEATURE = features.part.VALUE
import config
from . import notice
SETTINGS = import_module("settings")
DATA = (config.api_url, config.limits.page_size,
    config["limits"]["page_size"], config.get("missing", "fallback"),
    notice.content, SETTINGS.title)
__id__ = %r
__name__ = %r
class Probe(BasePlugin):
    pass
''' % (plugin_id, plugin_id),
                    "helper.py": "from nested import VALUE as NESTED\nVALUE = %r + ':' + NESTED\n" % value,
                    "nested.py": "VALUE = %r\n" % nested,
                    "dynamic_helper.py": "VALUE = %r\n" % ("dynamic-" + value),
                    "relative_helper.py": "VALUE = %r\n" % ("relative-" + value),
                    "features/part.py": "VALUE = %r\n" % ("feature-" + value),
                    "config.json": json.dumps({
                        "api_url": "https://%s.example" % value,
                        "limits": {"page_size": len(value) * 10},
                    }),
                    "notice.txt": "notice-%s" % value,
                    "settings.yaml": "title: title-%s\n" % value,
                }
                for name, content in files.items():
                    output.writestr(name, content)
            archives.append(archive)

        runtime = PluginRuntime()
        try:
            for archive in archives:
                runtime.load(archive, dependency_requirements=[])
            first = __import__(runtime._plugins["elyx_first"][1], fromlist=["*"])
            second = __import__(runtime._plugins["elyx_second"][1], fromlist=["*"])
            self.assertEqual((first.VALUE, first.DYNAMIC, first.RELATIVE, first.FEATURE),
                ("first:nested-first", "dynamic-first", "relative-first", "feature-first"))
            self.assertEqual((second.VALUE, second.DYNAMIC, second.RELATIVE, second.FEATURE),
                ("second:nested-second", "dynamic-second", "relative-second", "feature-second"))
            self.assertEqual(first.DATA, (
                "https://first.example", 50, 50, "fallback", "notice-first",
                "title-first"))
            self.assertEqual(second.DATA, (
                "https://second.example", 60, 60, "fallback", "notice-second",
                "title-second"))
            self.assertIsNot(sys.modules[first.__package__ + ".helper"],
                sys.modules[second.__package__ + ".helper"])
            self.assertIsNot(sys.modules[first.__package__ + ".nested"],
                sys.modules[second.__package__ + ".nested"])
        finally:
            runtime.close()

    def test_elyx_compatibility_inventory_scans_helper_modules_without_execution(self):
        marker = self.root / "helper_executed"
        self.write_archive({
            "src/helper.py": (
                "import android.app\n"
                "from hook_utils import get_method\n"
                "TARGET = 'org.telegram.ui.Cells.ChatMessageCell'\n"
                "get_method(TARGET, 'buildLayout')\n"
                f"open({str(marker)!r}, 'w').close()\n"
            ),
        })

        inspection = inspect_source(self.archive)

        self.assertIn("android.app", inspection.imports)
        self.assertTrue(any("android.app" in warning
            for warning in inspection.compatibility_warnings))
        self.assertTrue(any("ChatMessageCell" in warning
            for warning in inspection.compatibility_warnings))
        self.assertFalse(marker.exists())

    def test_elyx_compatibility_inventory_scans_compiled_helper_modules(self):
        source = self.root / "compiled_helper.py"
        bytecode = self.root / "compiled_helper.pyc"
        source.write_text("import android.app\n", encoding="utf-8")
        py_compile.compile(str(source), cfile=str(bytecode), doraise=True)
        self.write_archive({"src/helper.pyc": bytecode.read_bytes()})

        inspection = inspect_source(self.archive)

        self.assertIn("android.app", inspection.imports)
        self.assertTrue(any("android.app" in warning
            for warning in inspection.compatibility_warnings))

    def test_requirements_string_keeps_pep508_version_ranges(self):
        self.write_archive({
            "metainfo.yaml": json.dumps({
                "__id__": "elyx_probe", "__name__": "Elyx Probe",
                "__requirements__": "tinydb>=4.8,<5, mpmath",
            })
        })
        inspection = inspect_source(self.archive)
        self.assertEqual(inspection.metadata["requirements"],
            "tinydb>=4.8,<5, mpmath")
        self.assertEqual(normalize_requirements(inspection.metadata["requirements"]),
            ["tinydb<5,>=4.8", "mpmath"])

    def test_archive_plugin_runs_and_unloads_with_relative_imports(self):
        self.write_archive()
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive, dependency_requirements=[])
            self.assertEqual(runtime.send_message(0, "hello")["message"], "hello from elyx")
            extracted = runtime._extracts["elyx_probe"]
            self.assertTrue(extracted.joinpath("src", "main.py").is_file())
            runtime.unload("elyx_probe")
            self.assertFalse(extracted.exists())
        finally:
            runtime.close()

    def test_elyx_strings_respect_forced_language_setting(self):
        from elyxcore.localization import Strings
        strings = Strings({"en": {"hello": "Hello"},
            "ru": {"hello": "Привет", "only_ru": "Да"}})
        with patch("elyxcore.localization._get_plugin_setting",
                return_value="ru-RU"):
            self.assertEqual(strings("hello"), "Привет")
            self.assertEqual(strings("only_ru"), "Да")
            self.assertEqual(strings("missing"), "missing")

    def test_elyx_pluralize_uses_locale_rule_and_validates_forms(self):
        from elyxcore.localization import Strings
        slavic = Strings({"ru": {"files": ["файл", "файла", "файлов"]}})
        english = Strings({"en": {"files": ["file", "files", "files"]}})
        with patch("elyxcore.localization._get_plugin_setting", return_value="ru"):
            self.assertEqual(slavic.pluralize(21, "files"), "21 файл")
            self.assertEqual(slavic.pluralize(24, "files"), "24 файла")
            self.assertEqual(slavic.pluralize(11, "files"), "11 файлов")
        with patch("elyxcore.localization._get_plugin_setting", return_value="en"):
            self.assertEqual(english.pluralize(1, "files"), "1 file")
            self.assertEqual(english.pluralize(21, "files"), "21 files")
        with self.assertRaises(TypeError):
            Strings.pluralization_string(True, ["one", "many"])

    def test_elyx_environment_is_cached_for_repeated_module_attribute_access(self):
        import elyx

        environment = {"_plugin_id": "elyx_probe"}
        with patch.object(elyx, "_caller_root", return_value=self.root), \
                patch.object(elyx, "_environment", return_value=environment) as build:
            elyx._ENVIRONMENT_CACHE.pop(str(self.root.resolve()), None)
            self.assertIs(elyx.get_environment(), environment)
            self.assertIs(elyx.get_environment(), environment)
            build.assert_called_once_with(self.root)
            elyx.clear_environment(self.root / "src")
            self.assertNotIn(str(self.root.resolve()), elyx._ENVIRONMENT_CACHE)

    def test_public_elyx_environment_exposes_assets_strings_metadata_and_settings(self):
        from android_telegram import install_modules
        install_modules()
        self.write_archive({
            "refmap.yaml": json.dumps({
                "metainfo": "metainfo.yaml", "main": "src/main.py",
                "assets": "assets", "strings": "strings",
            }),
            "metainfo.yaml": json.dumps({
                "__id__": "elyx_probe", "__name__": "Elyx Probe",
                "__version__": "1.2", "__description__": "{plugin_description}",
            }),
            "assets/greeting.txt": "asset text",
            "strings/strings_en.json": json.dumps({
                "greeting": "Hello", "plugin_description": "Localized description"}),
            "src/main.py": '''
from base_plugin import BasePlugin, HookResult, HookStrategy
from elyx import assets, metainfo, refmap, settings, strings
__id__ = "elyx_probe"
__name__ = "Elyx Probe"
class Probe(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()
        settings.set_setting("counter", 3)
    def on_send_message_hook(self, account, params):
        params.message += "|" + assets.greeting.content_string()
        params.message += "|" + strings("greeting")
        params.message += "|" + strings.greeting
        params.message += "|" + metainfo["__name__"]
        params.message += "|" + metainfo["__description__"]
        params.message += "|" + str(settings.get_setting("counter"))
        params.message += "|" + refmap["main"]
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''',
        })
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive, dependency_requirements=[])
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello|asset text|Hello|Hello|Elyx Probe|Localized description|3|src/main.py")
        finally:
            runtime.close()

    def test_public_elyx_loads_python_localization_files(self):
        from android_telegram import install_modules
        install_modules()
        self.write_archive({
            "refmap.yaml": json.dumps({
                "metainfo": "metainfo.yaml", "main": "src/main.py",
                "strings": "strings",
            }),
            "metainfo.yaml": json.dumps({
                "__id__": "elyx_probe", "__name__": "Elyx Probe",
                "__version__": "1.2",
            }),
            "strings/strings_en.py": '''
hello = "Hello, {name}!"
forms = ["item", "items", "items"]
count = 7
_private = "hidden"
def ignored():
    return "callable"
''',
            "strings/strings_ru.py": '''
hello = "Привет, {name}!"
forms = ["предмет", "предмета", "предметов"]
''',
            "src/main.py": '''
from base_plugin import BasePlugin, HookResult, HookStrategy
from elyx import strings
__id__ = "elyx_probe"
__name__ = "Elyx Probe"
class Probe(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        params.message = "|".join((
            strings("hello", name="Ada", locale="en"),
            strings("hello", name="Ada", locale="ru"),
            str(strings("count", locale="en")),
            str(strings("ignored", locale="en")),
            str(strings("_private", locale="en")),
        ))
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''',
        })
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive, dependency_requirements=[])
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "Hello, Ada!|Привет, Ada!|7|ignored|_private")
        finally:
            runtime.close()

    def test_public_elyx_raster_asset_helpers_on_desktop(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is required for Elyx raster asset adapters")
        import io

        from android_telegram import install_modules
        install_modules()
        image_bytes = io.BytesIO()
        Image.new("RGBA", (2, 3), (10, 20, 30, 255)).save(
            image_bytes, format="PNG")
        self.write_archive({
            "refmap.yaml": json.dumps({
                "metainfo": "metainfo.yaml", "main": "src/main.py",
                "assets": "assets",
            }),
            "metainfo.yaml": json.dumps({
                "__id__": "elyx_probe", "__name__": "Elyx Probe",
                "__version__": "1.2",
            }),
            "assets/logo.png": image_bytes.getvalue(),
            "src/main.py": '''
from base_plugin import BasePlugin, HookResult, HookStrategy
from elyx import assets
__id__ = "elyx_probe"
__name__ = "Elyx Probe"
class Probe(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        drawable = assets.logo.to_bitmap_drawable(width=4)
        bitmap = drawable.getBitmap()
        location = assets.logo.to_image_location()
        params.message += f"|{drawable.getIntrinsicWidth()}x{drawable.getIntrinsicHeight()}"
        params.message += f"|{bitmap.getWidth()}x{bitmap.getHeight()}|{location.path}"
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''',
        })
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive, dependency_requirements=[])
            result = runtime.send_message(0, "hello")
            expected_path = runtime._extracts["elyx_probe"] / "assets" / "logo.png"
            self.assertEqual(result["message"].casefold(),
                f"hello|4x6|4x6|{expected_path}".casefold())
            from elyxcore.assets import Asset
            drawable = Asset(runtime._extracts["elyx_probe"] / "assets",
                "logo.png", "logo").to_drawable()
            drawable.setBounds((1, 2, 5, 8))
            drawable.setAlpha(128)
            self.assertEqual(drawable.getBounds(), (1, 2, 5, 8))
            self.assertEqual(drawable.getAlpha(), 128)
            with self.assertRaisesRegex(TypeError,
                    "desktop Canvas facade"):
                drawable.draw(None)
        finally:
            runtime.close()

    def test_public_elyx_svg_asset_helpers_use_qtsvg_renderer(self):
        from android_telegram import install_modules
        install_modules()
        from elyxcore import Asset
        from org.telegram.ui.ActionBar import Theme

        helper = os.environ.get("AYUGRAM_PLUGIN_ASSET_RENDERER")
        if not helper or not Path(helper).is_file():
            self.skipTest("QtSvg helper must be built with AyuGram Desktop")
        source = self.root / "logo.svg"
        source.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="12" '
            'viewBox="0 0 24 12"><rect width="12" height="12" '
            'fill="#ff0000"/><rect x="12" width="12" height="12" '
            'fill="#0000ff"/></svg>', encoding="utf-8")
        asset = Asset.from_path(source)
        with patch.dict(os.environ, {"AYUGRAM_PLUGIN_ASSET_RENDERER": helper}):
            bitmap = asset.to_svg_bitmap(64, 32)
            image = bitmap._require_image()
            self.assertEqual((bitmap.getWidth(), bitmap.getHeight()), (64, 32))
            self.assertEqual(image.getpixel((8, 16)), (255, 0, 0, 255))
            self.assertEqual(image.getpixel((56, 16)), (0, 0, 255, 255))

            white = asset.to_svg_bitmap(64, 32, white=True)._require_image()
            self.assertEqual(white.getpixel((8, 16)), (255, 255, 255, 255))
            drawable = asset.to_svg_drawable()
            self.assertEqual((drawable.getIntrinsicWidth(),
                drawable.getIntrinsicHeight()), (24, 12))
            drawable.setupGradient(
                Theme.key_windowBackgroundWhiteBlueIcon, 0.5, False)
            faded_svg = drawable.getBitmap()._require_image().getpixel((6, 6))
            self.assertEqual(faded_svg[3], 128)
            for actual, expected in zip(faded_svg[:3], (51, 144, 236)):
                self.assertAlmostEqual(actual, expected, delta=1)
            sized = asset.to_svg_drawable(32, 16, True)
            self.assertEqual((sized.getIntrinsicWidth(),
                sized.getIntrinsicHeight()), (32, 16))
            self.assertEqual(sized.getBitmap()._require_image().getpixel((4, 8)),
                (255, 255, 255, 255))

            thumb = asset.to_svg_thumb(
                Theme.key_windowBackgroundWhiteBlueIcon, 2.0)
            self.assertEqual((thumb.getWidth(), thumb.getHeight()), (48, 24))
            self.assertEqual(thumb._require_image().getpixel((8, 12)),
                (51, 144, 236, 255))
            faded = asset.to_svg_thumb(
                Theme.key_windowBackgroundWhiteBlueIcon, alpha=0.5)
            faded_pixel = faded._require_image().getpixel((8, 6))
            self.assertEqual(faded_pixel[3], 128)
            for actual, expected in zip(faded_pixel[:3], (51, 144, 236)):
                self.assertAlmostEqual(actual, expected, delta=1)

            external = self.root / "external.svg"
            external.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1">'
                '<image href="file:///Windows/win.ini" width="1" height="1"/>'
                '</svg>', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "External SVG resources"):
                Asset.from_path(external).to_svg_bitmap(16, 16)

    def test_public_elyx_asset_content_yaml(self):
        from elyxcore import Asset
        source = self.root / "labels.yaml"
        source.write_text("name: Example\nitems:\n  - one\n  - two\n",
            encoding="utf-8")
        self.assertEqual(Asset.from_path(source).content_yaml(),
            {"name": "Example", "items": ["one", "two"]})

    def test_asset_and_assets_string_representations_match_sdk(self):
        from elyxcore import Asset, Assets
        directory = self.root / "assets"
        directory.mkdir()
        source = directory / "icon.txt"
        source.write_text("icon", encoding="utf-8")
        asset = Asset.from_path(source)
        collection = Assets(directory)
        self.assertEqual(str(asset), repr(asset))
        self.assertEqual(str(collection), repr(collection))
        self.assertEqual(repr(collection),
            f"<Elyx.Assets dir_path={directory}>")

    def test_public_elyx_tgs_asset_uses_native_renderer(self):
        from android_telegram import install_modules
        install_modules()
        from elyxcore import Asset
        helper = os.environ.get("AYUGRAM_PLUGIN_LOTTIE_RENDERER")
        if not helper or not Path(helper).is_file():
            self.skipTest("tlottie helper must be built with AyuGram Desktop")
        payload = {
            "v": "5.7.4", "fr": 30, "ip": 0, "op": 5,
            "w": 16, "h": 16, "nm": "TGS smoke", "ddd": 0,
            "assets": [], "layers": [{
                "ddd": 0, "ind": 1, "ty": 1, "nm": "red", "sr": 1,
                "ks": {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0},
                    "p": {"a": 0, "k": [8, 8, 0]},
                    "a": {"a": 0, "k": [8, 8, 0]},
                    "s": {"a": 0, "k": [100, 100, 100]}},
                "ao": 0, "sw": 16, "sh": 16, "sc": "#ff0000",
                "ip": 0, "op": 5, "st": 0, "bm": 0,
            }],
        }
        source = self.root / "animation.tgs"
        source.write_bytes(gzip.compress(json.dumps(payload).encode("utf-8")))
        with patch.dict(os.environ,
                {"AYUGRAM_PLUGIN_LOTTIE_RENDERER": helper}):
            drawable = Asset.from_path(source).to_lottie_drawable(4, 4)
        self.assertEqual(drawable.getFramesCount(), 1)
        self.assertEqual(drawable.getFrameRate(), 30)
        self.assertEqual(drawable.getBitmap()._require_image().getpixel((0, 0)),
            (255, 0, 0, 255))

    def test_public_elyx_lottie_drawable_uses_native_renderer_frames(self):
        from android_telegram import install_modules
        install_modules()
        from elyxcore import Asset

        source = self.root / "animation.json"
        source.write_text('{"v":"5.7.4","fr":30,"ip":0,"op":5}',
            encoding="utf-8")
        pixel_data = bytes((255, 0, 0, 255)) * 6
        response = (b"AYLTT1" + (2).to_bytes(4, "big")
            + (3).to_bytes(4, "big") + (5).to_bytes(4, "big")
            + (30).to_bytes(4, "big") + pixel_data)
        with patch("elyxcore.assets._lottie_renderer_executable",
                return_value="renderer"), patch("elyxcore.assets.subprocess.run",
                return_value=SimpleNamespace(returncode=0, stdout=response,
                    stderr=b"")) as run:
            drawable = Asset.from_path(source).to_lottie_drawable(2, 3)
            self.assertEqual((drawable.getIntrinsicWidth(),
                drawable.getIntrinsicHeight()), (2, 3))
            self.assertEqual((drawable.getFramesCount(),
                drawable.getFrameRate()), (5, 30))
            self.assertEqual(drawable.getBitmap()._require_image().getpixel((0, 0)),
                (255, 0, 0, 255))
            drawable.setFrame(3)
            self.assertEqual(drawable.frame_index, 3)
            self.assertEqual(run.call_args.args[0],
                ["renderer", str(source), "2", "3", "3"])
            from android_views import ImageView
            view = ImageView()
            updates = []
            view._dialog_builder = SimpleNamespace(_view_changed=lambda _view,
                fields: updates.append(fields))
            view.setImageDrawable(drawable)
            descriptor = view._serialize_fields()["image_drawable"]
            self.assertEqual(descriptor["lottie"],
                base64.b64encode(source.read_bytes()).decode("ascii"))
            self.assertFalse(descriptor["playing"])
            self.assertFalse(descriptor["repeat"])
            drawable.playAnimation()
            self.assertTrue(updates[-1]["image_drawable"]["playing"])
            drawable.stopAnimation()
            self.assertFalse(updates[-1]["image_drawable"]["playing"])
            import importlib
            rlottie_view = importlib.import_module(
                "org.telegram.ui.Components").RLottieImageView()
            rlottie_view.setAnimation(drawable)
            rlottie_view.playAnimation()
            self.assertTrue(rlottie_view.isPlaying())
            rlottie_view.stopAnimation()
            self.assertFalse(rlottie_view.isPlaying())
        with self.assertRaisesRegex(ValueError, "integer in 1.."):
            Asset.from_path(source).to_lottie_drawable(True, 3)
        (self.root / "animation.svg").write_text("<svg/>", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Expected a Lottie JSON"):
            Asset.from_path(self.root / "animation.svg").to_lottie_drawable()

    def test_public_elyx_temporary_url_asset_download_is_plugin_scoped(self):
        from email.message import Message
        from io import BytesIO
        from urllib.error import HTTPError
        from urllib.parse import urlsplit

        payload = b"downloaded Elyx asset"

        class Response(BytesIO):
            def __init__(self, url, data, length):
                super().__init__(data)
                self.url = url
                self.headers = Message()
                self.headers["Content-Length"] = str(length)

            def geturl(self):
                return self.url

        class Opener:
            def open(self, request, timeout):
                path = urlsplit(request.full_url).path
                if path == "/redirect-file":
                    raise HTTPError(request.full_url, 302, "Found", {}, None)
                if path == "/large":
                    return Response(request.full_url, b"",
                        20 * 1024 * 1024 + 1)
                if path == "/asset.bin":
                    return Response(request.full_url, payload, len(payload))
                raise AssertionError("unexpected asset URL: " + request.full_url)

        server = SimpleNamespace(server_port=12345)
        runtime = PluginRuntime()
        cache = self.root / "plugin-cache"
        self.write_archive({
            "metainfo.yaml": json.dumps({
                "__id__": "elyx_probe", "__name__": "Elyx Probe",
                "__version__": "1.2",
            }),
            "src/main.py": f'''
from base_plugin import BasePlugin, HookResult, HookStrategy
from elyx import Asset
__id__ = "elyx_probe"
__name__ = "Elyx Probe"
class Probe(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        asset = Asset.temp_asset_from_url(
            "http://127.0.0.1:{server.server_port}/asset.bin", "download.bin")
        invalid = (
            ("file:///windows/win.ini", "file.bin"),
            ("http://user:pass@127.0.0.1:{server.server_port}/asset.bin", "auth.bin"),
            ("http://127.0.0.1:{server.server_port}/asset.bin", "../escape.bin"),
            ("http://127.0.0.1:{server.server_port}/large", "large.bin"),
            ("http://127.0.0.1:{server.server_port}/redirect-file", "redirect.bin"),
        )
        for url, filename in invalid:
            try:
                Asset.temp_asset_from_url(url, filename)
            except ValueError:
                pass
            else:
                raise AssertionError("unsafe temporary asset accepted: " + url)
        params.message += "|" + asset.content_string() + "|" + asset.plugin_id
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''',
        })
        try:
            from android_telegram import install_modules
            install_modules()
            runtime.load(self.archive, dependency_requirements=[])
            with patch("file_utils.get_cache_dir", return_value=str(cache)), \
                    patch("elyxcore.assets.build_opener", return_value=Opener()):
                result = runtime.send_message(0, "hello")
            self.assertEqual(result["message"],
                "hello|downloaded Elyx asset|elyx_probe")
            path = cache / "elyx_assets" / "elyx_probe" / "download.bin"
            self.assertEqual(path.read_bytes(), payload)
        finally:
            runtime.close()

    def test_public_elyx_callback_helpers_and_safe_mvel_subset(self):
        from android_telegram import install_modules
        install_modules()
        from elyx import LazyDict, gen, gen2, mvel_execute

        class CallbackInterface:
            def invoke(self, value):
                raise NotImplementedError

            def complete(self, value):
                raise NotImplementedError

        callback_type = gen(CallbackInterface, "invoke", return_value=True)
        callback = callback_type(lambda value, suffix: value + suffix, "!")
        self.assertEqual(callback.invoke("elyx"), "elyx!")

        callback_type2 = gen2(CallbackInterface, return_value=True,
            complete=lambda value, suffix: value + suffix)
        callback2 = callback_type2("!")
        self.assertEqual(callback2.complete("done"), "done!")

        values = LazyDict(answer=42)
        values.extra = "value"
        self.assertEqual((values.answer, values["extra"]), (42, "value"))
        self.assertEqual(mvel_execute("count + 2 * 3", {"count": 4}), 10)
        self.assertTrue(mvel_execute("enabled && count >= 4",
            {"enabled": True, "count": 4}))
        with self.assertRaisesRegex(NameError, "Unknown MVEL name"):
            mvel_execute("__import__('os').system('x')", {})

    def test_elyx_localization_debug_log_matches_sdk_gate(self):
        from unittest.mock import patch
        from elyxcore import localization

        original = localization._debug_logs
        try:
            localization._debug_logs = False
            with patch("elyxcore.localization.logcat") as logcat:
                localization.dlog("hidden")
                logcat.assert_not_called()
                localization._debug_logs = True
                localization.dlog("visible")
                logcat.assert_called_once_with("visible")
        finally:
            localization._debug_logs = original

    def test_eaf_archive_is_inspected_loaded_and_unloaded(self):
        self.archive = self.root / "portable.eaf"
        self.write_archive()
        result = inspect_source(self.archive)
        self.assertEqual(result.metadata["id"], "elyx_probe")
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive, dependency_requirements=[])
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello from elyx")
            extracted = runtime._extracts["elyx_probe"]
            runtime.unload("elyx_probe")
            self.assertFalse(extracted.exists())
        finally:
            runtime.close()

    def test_exteragram_elyx_engine_installs_and_updates_archive(self):
        from android_telegram import _DesktopFile, _DesktopPluginsController
        from registry import PluginRegistry
        from runtime import PluginRuntime

        plugins_dir = self.root / "managed-plugins"
        plugins_dir.mkdir()
        registry = PluginRegistry(self.root / "registry.json")
        runtime = PluginRuntime()
        from com.exteragram.messenger.plugins import PluginsController
        from elyxcore import ElyxEngine, ElyxPlugin
        controller = PluginsController.getInstance()
        original_plugins_dir = controller.pluginsDir
        controller._registry = registry
        controller.pluginsDir = _DesktopFile(str(plugins_dir))
        try:
            self.archive = self.root / "portable.elyx.zip"
            self.write_archive({
                "metainfo.yaml": json.dumps({
                    "__id__": "elyx_probe", "__name__": "Elyx Probe",
                    "__version__": "1",
                }),
            })
            completed = []
            errors = []
            plugin = ElyxPlugin(plzip=zipfile.ZipFile(self.archive, "r"),
                raise_errors=False)
            ElyxEngine.instance.load_from_archive(
                plugin, True, lambda: completed.append(True), errors.append)
            self.assertIsNone(plugin.plzip.fp)
            self.assertEqual(completed, [True], errors)
            self.assertEqual(errors, [])
            self.assertTrue(runtime.is_loaded("elyx_probe"))
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello from elyx")
            self.assertEqual(Path(registry.entries["elyx_probe"]["path"]).name,
                "elyx_probe.elyx.zip")

            self.write_archive({
                "metainfo.yaml": json.dumps({
                    "__id__": "elyx_probe", "__name__": "Elyx Probe",
                    "__version__": "2",
                }),
                "src/helper.py": "SUFFIX = ' version two'\n",
            })
            plugin = ElyxPlugin(plzip=zipfile.ZipFile(self.archive, "r"),
                raise_errors=False)
            ElyxEngine.instance.load_from_archive(
                plugin, True, lambda: completed.append(True), errors.append)
            self.assertIsNone(plugin.plzip.fp)
            self.assertEqual(errors, [])
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello version two")
            self.assertEqual(registry.entries["elyx_probe"]["metadata"]["version"],
                "2")
        finally:
            runtime.close()
            controller.pluginsDir = original_plugins_dir

    def test_exteragram_elyx_engine_restores_archive_on_load_failure(self):
        from android_telegram import _DesktopFile, _DesktopPluginsController
        from registry import PluginRegistry
        from runtime import PluginRuntime

        plugins_dir = self.root / "managed-plugins"
        plugins_dir.mkdir()
        registry = PluginRegistry(self.root / "registry.json")
        runtime = PluginRuntime()
        from com.exteragram.messenger.plugins import PluginsController
        from elyxcore import ElyxEngine, ElyxPlugin
        controller = PluginsController.getInstance()
        original_plugins_dir = controller.pluginsDir
        controller._registry = registry
        controller.pluginsDir = _DesktopFile(str(plugins_dir))
        try:
            self.write_archive({
                "metainfo.yaml": json.dumps({
                    "__id__": "elyx_probe", "__name__": "Elyx Probe",
                }),
            })
            plugin = ElyxPlugin(plzip=zipfile.ZipFile(self.archive, "r"),
                raise_errors=False)
            ElyxEngine.instance.load_from_archive(plugin, True)
            self.assertIsNone(plugin.plzip.fp)
            installed = Path(registry.entries["elyx_probe"]["path"])
            old_archive = installed.read_bytes()
            old_sha = registry.entries["elyx_probe"]["sha256"]

            self.write_archive({
                "metainfo.yaml": json.dumps({
                    "__id__": "elyx_probe", "__name__": "Elyx Probe",
                }),
                "src/main.py": (
                    'from base_plugin import BasePlugin\n'
                    '__id__ = "elyx_probe"\n__name__ = "Elyx Probe"\n'
                    'class Probe(BasePlugin):\n'
                    '    def on_plugin_load(self): raise RuntimeError("rejected archive")\n'
                ),
            })
            failures = []
            plugin = ElyxPlugin(plzip=zipfile.ZipFile(self.archive, "r"),
                raise_errors=False)
            ElyxEngine.instance.load_from_archive(plugin, True, None, failures.append)
            self.assertIsNone(plugin.plzip.fp)
            self.assertTrue(failures)
            self.assertIn("rejected archive", failures[0])
            self.assertEqual(installed.read_bytes(), old_archive)
            self.assertEqual(registry.entries["elyx_probe"]["sha256"], old_sha)
            self.assertTrue(runtime.is_loaded("elyx_probe"))
        finally:
            runtime.close()
            controller.pluginsDir = original_plugins_dir

    def test_compiled_pyc_archive_runs_with_metadata_from_metainfo(self):
        source = self.root / "compiled_source.py"
        source.write_text('''
from base_plugin import BasePlugin, HookResult, HookStrategy
from .helper import SUFFIX
__id__ = "elyx_probe"
__name__ = "Elyx Probe"
class Probe(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        params.message += SUFFIX
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
''', encoding="utf-8")
        helper = self.root / "helper.py"
        helper.write_text('SUFFIX = " compiled"\n', encoding="utf-8")
        bytecode = self.root / "main.pyc"
        helper_bytecode = self.root / "helper.pyc"
        py_compile.compile(str(source), cfile=str(bytecode), doraise=True)
        py_compile.compile(str(helper), cfile=str(helper_bytecode), doraise=True)
        self.archive = self.root / "compiled.eaf.zip"
        with zipfile.ZipFile(self.archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("refmap.yml", json.dumps({
                "metainfo": "metainfo.yml", "main": "src/main.pyc"}))
            output.writestr("metainfo.yml", json.dumps({
                "id": "elyx_probe", "name": "Compiled Probe"}))
            output.write(bytecode, "src/main.pyc")
            output.write(helper_bytecode, "src/helper.pyc")
        inspection = inspect_source(self.archive)
        self.assertEqual(inspection.main_file, "src/main.pyc")
        self.assertIn("base_plugin", inspection.imports)
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive)
            self.assertEqual(runtime.send_message(0, "hello")["message"],
                "hello compiled")
        finally:
            runtime.close()

    def test_compiled_archive_isolates_bytecode_local_modules(self):
        source = self.root / "compiled_source.py"
        source.write_text('''
from base_plugin import BasePlugin
from helper import VALUE
__id__ = "elyx_probe"
__name__ = "Elyx Probe"
class Probe(BasePlugin):
    pass
''', encoding="utf-8")
        helper = self.root / "helper.py"
        helper.write_text('VALUE = "compiled local import"\n', encoding="utf-8")
        bytecode = self.root / "main.pyc"
        helper_bytecode = self.root / "helper.pyc"
        py_compile.compile(str(source), cfile=str(bytecode), doraise=True)
        py_compile.compile(str(helper), cfile=str(helper_bytecode), doraise=True)
        self.archive = self.root / "compiled_local.eaf"
        with zipfile.ZipFile(self.archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("refmap.yml", json.dumps({
                "metainfo": "metainfo.yml", "main": "src/main.pyc"}))
            output.writestr("metainfo.yml", json.dumps({
                "id": "elyx_probe", "name": "Compiled Probe"}))
            output.write(bytecode, "src/main.pyc")
            output.write(helper_bytecode, "src/helper.pyc")
        runtime = PluginRuntime()
        try:
            runtime.load(self.archive, dependency_requirements=[])
            module_name = runtime._plugins["elyx_probe"][1]
            module = __import__(module_name, fromlist=["*"])
            self.assertEqual(module.VALUE, "compiled local import")
            self.assertIn(module_name.rpartition(".")[0] + ".helper",
                __import__("sys").modules)
        finally:
            runtime.close()

    def test_archive_rejects_path_traversal(self):
        self.write_archive({"../escape.py": "x = 1\n"})
        with self.assertRaisesRegex(ValueError, "Unsafe Elyx archive path"):
            inspect_source(self.archive)

    def test_basic_yaml_metadata_without_pyyaml(self):
        with patch.dict("sys.modules", {"yaml": None}):
            parsed = _parse_elyx_data(
                b"__id__: yaml_probe\n__name__: YAML Probe\n__requirements__:\n  - requests\n",
                "metainfo.yaml",
            )
        self.assertEqual(parsed["__id__"], "yaml_probe")
        self.assertEqual(parsed["__requirements__"], ["requests"])


    def test_public_callback_helpers_use_desktop_adapters(self):
        import android_telegram
        android_telegram.install_modules()
        import elyx as public_elyx
        from elyxcore import Callback3Return
        from elyx import (Callback, Callback2, Callback3, CallbackReturn,
            OnClickListener, Runnable)

        seen = []
        listener = OnClickListener(lambda view, key: seen.append((view, key)), "click")
        Callback(lambda value: seen.append(value)).run("payload")
        Runnable(lambda: seen.append("run")).run()
        self.assertIsNone(listener.onClick("view"))
        self.assertEqual(seen, ["payload", "run", ("view", "click")])
        self.assertIsNone(Callback2(lambda *args: seen.append(args), "tail")
            .run("a", "b"))
        self.assertIsNone(Callback3(lambda *args: seen.append(args))
            .run("a", "b", "c"))
        self.assertEqual(CallbackReturn(lambda value, suffix: value + suffix, "!")
            .run("answer"), "answer!")
        self.assertIsNone(CallbackReturn(
            lambda: (_ for _ in ()).throw(ValueError("callback error"))).run())
        self.assertEqual(seen[-2:], [("a", "b", "tail"), ("a", "b", "c")])
        self.assertTrue({"Callback", "Callback2", "Callback3", "CallbackReturn",
            "OnClickListener", "Runnable"}.issubset(public_elyx.__all__))
        callback = Callback3Return(lambda instance, name, *args: (name, args))
        self.assertEqual(callback.run(object(), "work", [1, 2]), ("work", (1, 2)))
        class Instance:
            def SUPER_work(self, first, second):
                return first + second
        broken = Callback3Return(lambda *_args: (_ for _ in ()).throw(
            ValueError("hook error")))
        self.assertEqual(broken.run(Instance(), "work", [4, 5]), 9)


if __name__ == "__main__":
    unittest.main()
