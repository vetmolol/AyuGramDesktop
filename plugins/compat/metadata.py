"""Read exteraGram plugin metadata without importing plugin code."""

from __future__ import annotations

import ast
import dis
import hashlib
import io
import json
import importlib.util
import marshal
import tokenize
import types
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_STATIC_SCAN_BYTES = 16 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 10000
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
FIELDS = frozenset({
    "id", "name", "description", "author", "version", "icon",
    "min_version", "requirements", "app_version", "sdk_version", "category",
})
# exteraGram's public plugin format uses dunder metadata names. Keep aliases for
# early desktop plugins that used undelimited names.
ALIASES = {f"__{name}__": name for name in FIELDS}
SUPPORTED_IMPORTS = ("com.exteragram.messenger.plugins",)
SUPPORTED_ANDROID_SYMBOLS = {
	"android.app": {"Activity", "Application", "Dialog", "Service", "Notification", "NotificationChannel", "NotificationManager", "PendingIntent", "Fragment", "FragmentManager", "FragmentTransaction"},
	"android.animation": {"Animator", "AnimatorSet", "ObjectAnimator", "ValueAnimator"},
	"android.media": {"AudioManager", "ExifInterface", "MediaCodecList", "MediaCodec", "MediaFormat", "MediaCodecInfo", "MediaPlayer", "MediaMetadataRetriever"},
	"android.content": {"BroadcastReceiver", "ClipboardManager", "ClipData", "ClipDescription", "ComponentName", "Context", "DialogInterface", "Intent", "IntentFilter", "ServiceConnection", "SharedPreferences"},
	"android.net": {"ConnectivityManager", "Network", "NetworkCapabilities", "NetworkInfo", "NetworkRequest", "Uri"},
	"android.net.nsd": {"NsdManager", "NsdServiceInfo"},
	"android.location": {"Criteria", "Location", "LocationListener", "LocationManager"},
	"android.provider": {"DocumentsContract", "Settings"},
	"android.content.res": {"AssetManager", "ColorStateList", "Configuration", "Resources"},
	"android.content.pm": {"ActivityInfo", "ApplicationInfo", "PackageInfo", "PackageManager", "ResolveInfo"},
	"android.os": {"Binder", "Build", "Bundle", "Environment", "Handler", "IBinder", "Looper", "Message", "MessageQueue", "Parcel", "ParcelFileDescriptor", "Parcelable", "Process", "SystemClock"},
	"android.util": {"Base64", "Base64InputStream", "Base64OutputStream", "DisplayMetrics", "Log", "LongSparseArray", "SparseArray", "TypedValue"},
	"android.graphics": {"Bitmap", "BitmapFactory", "Canvas", "Color", "Matrix", "Paint", "Path", "Point", "Rect", "RectF", "PorterDuff", "Typeface"},
	"android.graphics.drawable": {"BitmapDrawable", "ColorDrawable", "Drawable", "GradientDrawable", "InsetDrawable", "LayerDrawable", "PaintDrawable", "RippleDrawable", "StateListDrawable"},
	"android.text": {"Editable", "Html", "InputFilter", "InputType", "Layout", "SpannableString", "SpannableStringBuilder", "Spanned", "TextUtils", "TextWatcher"},
	"android.text.method": {"ArrowKeyMovementMethod", "LinkMovementMethod"},
	"android.text.style": {"ForegroundColorSpan", "RelativeSizeSpan", "StrikethroughSpan", "StyleSpan", "UnderlineSpan", "URLSpan"},
	"android.transition": {"ChangeBounds", "Fade", "TransitionManager", "TransitionSet"},
	"dalvik.system": {"DexClassLoader", "InMemoryDexClassLoader"},
	"androidx.core.content": {"FileProvider"},
	"android.view": {"View", "Gravity", "HapticFeedbackConstants", "KeyEvent", "LayoutInflater", "MotionEvent", "Surface", "SurfaceHolder", "SurfaceView", "TextureView", "VelocityTracker", "ViewGroup", "ViewTreeObserver", "Window", "WindowManager"},
	"android.view.animation": {"Animation", "AnimationSet", "AlphaAnimation",
		"TranslateAnimation", "AccelerateInterpolator", "DecelerateInterpolator",
		"AccelerateDecelerateInterpolator", "CycleInterpolator", "OvershootInterpolator"},
	"android.view.inputmethod": {"EditorInfo", "InputMethodManager"},
	"android.webkit": {"MimeTypeMap", "WebChromeClient", "WebSettings", "WebView", "WebViewClient"},
	"android.widget": {"AdapterView", "ArrayAdapter", "BaseAdapter", "Button", "CheckBox", "CompoundButton", "EditText", "FrameLayout", "HorizontalScrollView", "ImageButton", "ImageView", "LinearLayout", "ListView", "PopupWindow", "ProgressBar", "RadioButton", "ScrollView", "SeekBar", "Space", "Spinner", "Switch", "TextView", "TextView.OnEditorActionListener", "Toast", "VideoView"},
	"androidx.activity": {"OnBackPressedCallback"},
	"androidx.core.widget": {"NestedScrollView"},
	"com.exteragram.messenger.api.dto": {"BadgeDTO"},
	"com.exteragram.messenger.api.model": {"ProfileStatus"},
	"com.exteragram.messenger.badges": {"BadgesController"},
	"com.exteragram.messenger.badges.source": {"ApiBadgeSource", "BadgeInfo"},
}
SUPPORTED_PACKAGE_FAMILIES = {
	"androidx.media3.exoplayer",
	"com.google.android.exoplayer2",
	"androidx.appcompat.widget",
	"androidx.recyclerview.widget",
	"de.robv.android.xposed",
}
SUPPORTED_ANDROID_CLASSES = {
	"com.exteragram.messenger.pillstack.core.PillRegistry",
	"com.exteragram.messenger.pillstack.core.PillStackConfig",
	"com.exteragram.messenger.pillstack.ui.PillStackPreferencesActivity",
	"com.exteragram.messenger.pillstack.ui.pills.BasePill",
	"com.exteragram.messenger.ExteraConfig",
	"com.exteragram.messenger.icons.IconManager",
	"com.exteragram.messenger.icons.ui.IconPacksActivity",
	"com.exteragram.messenger.preferences.appearance.AppNavigationPreferencesActivity",
	"com.exteragram.messenger.plugins.ui.PluginSettingsActivity",
	"com.exteragram.messenger.plugins.ui.PluginsActivity",
	"com.exteragram.messenger.plugins.ui.components.InstallPluginBottomSheet",
	"com.exteragram.messenger.plugins.ui.components.InstallPluginBottomSheet$PluginInstallParams",
	"com.exteragram.messenger.plugins.ui.components.PluginFileViewer",
	"com.exteragram.messenger.plugins.ui.components.templates.UniversalView",
	"com.exteragram.messenger.plugins.ui.components.templates.UniversalFragment",
	"com.exteragram.messenger.utils.text.LocaleUtils",
	"org.telegram.ui.Adapters.MentionsAdapter",
	"android.os.Bundle",
	"android.os.Binder",
	"android.os.Handler",
	"android.os.Parcelable",
	"android.os.ParcelFileDescriptor",
	"android.os.Process",
	"android.os.Message",
	"android.os.Looper",
	"android.os.SystemClock",
	"android.view.WindowInsets",
	"android.view.View$OnClickListener",
	"android.view.View$OnApplyWindowInsetsListener",
	"android.view.ViewTreeObserver$OnGlobalLayoutListener",
	"android.view.animation.Animation$AnimationListener",
	"android.widget.TextView$OnEditorActionListener",
	"android.os.Build",
	"android.os.Environment",
	"android.media.MediaMetadataRetriever",
	"android.util.Log",
	"android.util.Base64",
	"android.util.Base64InputStream",
	"android.util.Base64OutputStream",
	"android.util.TypedValue",
	"android.util.DisplayMetrics",
	"android.util.SparseArray",
	"android.util.LongSparseArray",
	"android.provider.DocumentsContract",
}
SUPPORTED_HOOK_TARGETS = {
	"org.telegram.messenger.LocaleController",
	"org.telegram.messenger.UserObject",
}
SUPPORTED_METHOD_HOOK_TARGETS = {
	"org.telegram.ui.Cells.DialogCell.buildLayout",
	"org.telegram.ui.Cells.ChatMessageCell.measureTime",
	"org.telegram.tgnet.TLRPC.Message.views",
}

UNSUPPORTED_IMPORTS = {
	"android.app": "Activity, Application, Dialog, Service, Notification, NotificationChannel, NotificationManager, PendingIntent, and Fragment lifecycle facades are available; Android window and service managers remain unavailable.",
	"android.content": "Context, Intent, IntentFilter, BroadcastReceiver, preferences, clipboard, audio, notification, vibrator, power and connectivity system services have Desktop shims; connectivity follows active OS interfaces. Resources, Configuration and AssetManager expose the desktop environment; other content services are unavailable.",
	"android.provider": "Settings.Secure, Settings.System, and Settings.Global use a desktop key-value facade.",
	"android.webkit": "WebView, WebSettings, WebViewClient, WebChromeClient, and MimeTypeMap use a desktop navigation facade.",
	"android.location": "Location and provider APIs expose a safe desktop facade with no fake GPS coordinates.",
	"android.content.pm": "Package permission checks and basic package info are bridged; permissions default to denied on Desktop.",
	"android.media": "MediaMetadataRetriever, MediaPlayer, MediaCodecList, MediaCodec lifecycle, and AudioManager volume/focus APIs use desktop shims; native Android codec buffers and hardware device APIs are unavailable; VideoView uses the same desktop lifecycle facade.",
"android.os": "Bundle, Handler, Message, Looper, Parcel, Binder, SystemClock, and Build metadata have Desktop shims; Android device services are unavailable.",
	"android.util": "Log, Base64 and its streams, TypedValue, DisplayMetrics, SparseArray, and LongSparseArray have Desktop shims; other Android utility APIs are unavailable.",
	"android.view": "Android View support is partial; some widgets and listeners are bridged to Qt.",
	"android.widget": "Android widget support is partial; some widgets and listeners are bridged to Qt.",
	"androidx": "AndroidX support is partial: ContextCompat.getDrawable, getColorStateList, checkSelfPermission, named Android and Telegram color resources, and NestedScrollView are bridged; other AndroidX APIs are unavailable.",
	"com.exteragram.messenger.plugins.ui": "PluginSettingsActivity opens the native Desktop plugin settings panel; Android activity lifecycle and navigation APIs are unavailable.",
	"com.exteragram": "ExteraGram APIs outside the bridged plugins package are unavailable.",
	"dalvik.system": "Dalvik support is partial: InMemoryDexClassLoader has a safe Desktop facade, but bytecode execution remains unavailable.",
	"org.telegram.ui.Adapters": "MentionsAdapter is bridged; other Android Telegram UI adapters remain unavailable.",
	"org.telegram.ui.ProxyListActivity": "The Android proxy Activity is not hosted on Desktop; use the plugin menu or settings UI instead.",
}


@dataclass(frozen=True)
class Inspection:
    path: str
    sha256: str
    metadata: dict[str, Any]
    imports: list[str]
    warnings: list[str]
    main_file: str | None = None
    compatibility_warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def plugin_file_suffix(path: str | Path) -> str | None:
	"""Return the supported full suffix, including Elyx ZIP suffixes."""
	name = Path(path).name.casefold()
	for suffix in (".elyx.zip", ".eaf.zip", ".plugin", ".elyx", ".eaf", ".py"):
		if name.endswith(suffix):
			return suffix
	return None


def is_elyx_archive(path: str | Path) -> bool:
	return plugin_file_suffix(path) in {".elyx", ".eaf", ".elyx.zip", ".eaf.zip"}


def _android_payload_warnings(members) -> list[str]:
	"""Flag Android-only binaries that the Desktop runtime cannot load."""
	suffixes = {Path(str(member)).suffix.casefold() for member in members}
	warnings = []
	if ".dex" in suffixes:
		warnings.append(
			"Plugin contains Android DEX bytecode; the Desktop runtime cannot "
			"execute Dalvik/ART code.")
	if ".so" in suffixes:
		warnings.append(
			"Plugin contains Android native .so libraries; the Desktop runtime "
			"cannot load Android ABI libraries.")
	return warnings


def inspect_source(path: Path) -> Inspection:
    """Inspect a Python or Elyx plugin; never execute or import its code."""
    path = Path(path)
    if path.is_dir():
        return inspect_elyx_directory(path)
    if is_elyx_archive(path):
        return inspect_elyx(path)
    if plugin_file_suffix(path) not in {".plugin", ".py"}:
        raise ValueError(f"Unsupported plugin format: {path.suffix}")
    with path.open("rb") as source_file:
        raw = source_file.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("Plugin source exceeds 64 MiB")
    encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
    tree = ast.parse(raw.decode(encoding), filename=str(path))
    metadata: dict[str, Any] = {}
    imports: set[str] = set()
    imported_symbols: set[str] = set()
    hook_targets: set[str] = set()
    warnings: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if not isinstance(target, ast.Name) or not target.id.startswith("__") or not target.id.endswith("__"):
                    continue
                name = ALIASES.get(target.id, target.id[2:-2])
                if name not in FIELDS or node.value is None:
                    continue
                try:
                    value = ast.literal_eval(node.value)
                except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                    warnings.append(f"Metadata {target.id} is not a literal")
                    continue
                if isinstance(value, (str, int, float, bool, list, tuple)) or value is None:
                    metadata[name] = value
                else:
                    warnings.append(f"Metadata {target.id} has an unsupported value")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
            imported_symbols.update(
                f"{node.module}.{alias.name}"
                for alias in node.names
            )
    references = set(imports) | imported_symbols
    _scan_python_tree(tree, imports, references, hook_targets)
    if "min_version" in metadata and "app_version" not in metadata:
        metadata["app_version"] = ">=" + str(metadata["min_version"])
    if not metadata.get("id"):
        warnings.append("Plugin ID is missing")
    if not metadata.get("name"):
        warnings.append("Plugin name is missing")
    return Inspection(
        path=str(path), sha256=hashlib.sha256(raw).hexdigest(),
        metadata=metadata, imports=sorted(imports), warnings=warnings,
        compatibility_warnings=_plugin_compatibility_warnings(
			references, metadata, hook_targets),
    )


def _static_string(node: ast.AST | None, constants: dict[str, str]) -> str | None:
    """Return a safely known string expression using literals/module constants."""
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _static_string(node.left, constants)
        right = _static_string(node.right, constants)
        return left + right if left is not None and right is not None else None
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                part = _static_string(value.value, constants)
                if part is None:
                    return None
                parts.append(part)
            else:
                return None
        return "".join(parts)
    return None


def _scan_python_tree(tree: ast.AST, imports: set[str], references: set[str],
		hook_targets: set[str]) -> None:
	"""Collect imports and statically named Android/Xposed references."""
	for node in ast.walk(tree):
		if isinstance(node, ast.Import):
			imports.update(alias.name for alias in node.names)
		elif isinstance(node, ast.ImportFrom) and node.module:
			imports.add(node.module)
			references.update(
				f"{node.module}.{alias.name}"
				for alias in node.names
			)
	references.update(imports)
	constants: dict[str, str] = {}
	package_prefixes = set()
	dynamic_class_lookup = False
	for statement in tree.body:
		if isinstance(statement, ast.Assign):
			value = _static_string(statement.value, constants)
			sequence = (tuple(_static_string(item, constants)
				for item in statement.value.elts)
				if isinstance(statement.value, (ast.Tuple, ast.List)) else ())
			for target in statement.targets:
				if isinstance(target, ast.Name):
					if value is None:
						constants.pop(target.id, None)
					else:
						constants[target.id] = value
				if (isinstance(target, ast.Name)
						and target.id.upper().endswith("_PACKAGES")
						and sequence and all(isinstance(item, str)
							for item in sequence)):
					package_prefixes.update(item for item in sequence
						if item.startswith(("android.", "androidx.", "com.",
							"java.", "org.")))
		elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
			value = _static_string(statement.value, constants) if statement.value is not None else None
			if value is None:
				constants.pop(statement.target.id, None)
			else:
				constants[statement.target.id] = value
			sequence = (tuple(_static_string(item, constants)
				for item in statement.value.elts)
				if isinstance(statement.value, (ast.Tuple, ast.List)) else ())
			if (statement.target.id.upper().endswith("_PACKAGES")
					and sequence and all(isinstance(item, str)
						for item in sequence)):
				package_prefixes.update(item for item in sequence
					if item.startswith(("android.", "androidx.", "com.",
						"java.", "org.")))
	for node in ast.walk(tree):
		if not isinstance(node, ast.Call) or not node.args:
			continue
		function = node.func
		function_name = function.id if isinstance(function, ast.Name) else getattr(function, "attr", None)
		if function_name in {"get_method", "get_field", "get_constructor"}:
			value = _static_string(node.args[0], constants)
			if value is not None:
				target = value.replace("$", ".")
				if function_name == "get_method" and len(node.args) > 1:
					method = _static_string(node.args[1], constants)
					if method:
						target += "." + method
				elif function_name == "get_field" and len(node.args) > 1:
					field = _static_string(node.args[1], constants)
					if field:
						target += "." + field
				hook_targets.add(target)
		if function_name in {"find_class", "java_class", "jclass", "forName"}:
			value = _static_string(node.args[0], constants)
			if value is not None and value.startswith((
					"android.", "androidx.", "com.", "java.", "org.")):
				references.add(value)
			elif value is None and function_name in {"jclass", "forName"}:
				dynamic_class_lookup = True
	if dynamic_class_lookup:
		references.update(package_prefixes)


def _compatibility_warnings(references: set[str]) -> list[str]:
	warnings = set()
	for reference in references:
		if any(reference == package or reference.startswith(package + ".")
				for package in SUPPORTED_PACKAGE_FAMILIES):
			continue
		supported = reference in SUPPORTED_ANDROID_CLASSES or any(
			reference == package + "." + symbol
			for package, symbols in SUPPORTED_ANDROID_SYMBOLS.items()
			for symbol in symbols)
		if supported:
			partial_family = next((
				(prefix, reason) for prefix, reason in UNSUPPORTED_IMPORTS.items()
				if reference.startswith(prefix + ".")
				and "partial" in reason.casefold()), None)
			if partial_family:
				prefix, reason = partial_family
				warnings.add(f"{prefix}: {reason}")
			continue
		# `from package import Symbol` produces both references. Prefer warnings
		# for the concrete imported symbols to a duplicate package-level warning.
		if any(candidate.startswith(reference + ".")
				for candidate in references):
			continue
		if reference == "org.telegram.ui.Adapters" and any(
				symbol in references for symbol in SUPPORTED_ANDROID_CLASSES):
			continue
		for prefix, reason in UNSUPPORTED_IMPORTS.items():
			if reference != prefix and not reference.startswith(prefix + "."):
				continue
			if prefix == "com.exteragram" and any(
					reference == supported or reference.startswith(supported + ".")
					for supported in SUPPORTED_IMPORTS):
				break
			warnings.add(f"{reference}: {reason}")
			break
	return sorted(warnings)

def _plugin_compatibility_warnings(references: set[str], metadata: dict[str, Any],
		hook_targets: set[str] | None = None) -> list[str]:
	warnings = _compatibility_warnings(references)
	for target in sorted(hook_targets or ()):
		if (target in SUPPORTED_HOOK_TARGETS
				or target in SUPPORTED_METHOD_HOOK_TARGETS
				or any(target.startswith(supported + ".")
					for supported in SUPPORTED_HOOK_TARGETS)):
			continue
		if target.startswith("org.telegram.ui.Cells."):
			reason = "Android cell UI targets are not backed by AyuGram Desktop equivalents."
		elif target == "org.telegram.tgnet.TLRPC.Message":
			reason = "Android TL message fields are not exposed as Desktop reflection targets."
		else:
			reason = "This Android hook class has no Desktop reflection target."
		warnings.append(f"{target}: {reason} Hooks targeting this symbol will not run.")
	version_warning = sdk_version_warning(metadata)
	if version_warning:
		warnings.append(version_warning)
	app_warning = app_version_warning(metadata)
	if app_warning:
		warnings.append(app_warning)
	return sorted(warnings)


def sdk_version_warning(metadata: dict[str, Any]) -> str | None:
	requirement = metadata.get("sdk_version")
	if requirement in (None, ""):
		return None
	try:
		from pip._vendor.packaging.specifiers import SpecifierSet
		from pip._vendor.packaging.version import Version
		from base_plugin import __compat_sdk_version__
		constraint = SpecifierSet(requirement)
		version = Version(__compat_sdk_version__)
	except (ImportError, TypeError, ValueError) as error:
		return f"Invalid __sdk_version__ requirement {requirement!r}: {error}"
	if not constraint.contains(version, prereleases=True):
		return (f"Plugin requires exteraGram SDK {constraint}; AyuGram plugin bridge "
			f"supports SDK {version}")
	return None


def validate_sdk_version(metadata: dict[str, Any]) -> None:
	warning = sdk_version_warning(metadata)
	if warning:
		raise ValueError(warning)


def app_version_warning(metadata: dict[str, Any]) -> str | None:
	requirement = metadata.get("app_version")
	if requirement in (None, ""):
		return None
	try:
		from pip._vendor.packaging.specifiers import SpecifierSet
		from base_plugin import __compat_app_version__
		from pip._vendor.packaging.version import Version
		constraint = SpecifierSet(requirement)
		version = Version(__compat_app_version__)
	except (ImportError, TypeError, ValueError) as error:
		return f"Invalid __app_version__ requirement {requirement!r}: {error}"
	if not constraint.contains(version, prereleases=True):
		return (f"Plugin requires exteraGram app version {constraint}; AyuGram "
			f"Desktop bridge provides compatibility level {version}")
	return None


def _safe_member(name: str) -> str:
	if not name or "\\" in name or "\0" in name:
		raise ValueError(f"Unsafe Elyx archive path: {name!r}")
	clean = name.rstrip("/")
	path = Path(clean)
	if (not clean or path.is_absolute() or path.drive
		or any(part in {"..", ""} or ":" in part for part in clean.split("/"))):
		raise ValueError(f"Unsafe Elyx archive path: {name!r}")
	return clean


def _parse_elyx_data(raw: bytes, name: str) -> dict:
	if len(raw) > 1024 * 1024:
		raise ValueError(f"Elyx metadata file is too large: {name}")
	text = raw.decode("utf-8-sig")
	try:
		value = json.loads(text)
		if isinstance(value, dict):
			return value
	except json.JSONDecodeError:
		pass
	try:
		import yaml
		value = yaml.safe_load(text)
		if isinstance(value, dict):
			return value
	except ImportError:
		pass
	except Exception as error:
		raise ValueError(f"Invalid Elyx metadata {name}: {error}") from error

	# Keep basic mapping/list metadata usable on the standard-library runtime
	# when PyYAML is absent. Nested YAML structures are intentionally rejected.
	result = {}
	current_list = None
	for line_number, line in enumerate(text.splitlines(), 1):
		stripped = line.strip()
		if not stripped or stripped.startswith("#") or stripped in {"---", "..."}:
			continue
		if stripped.startswith("- ") and current_list is not None:
			current_list.append(_yaml_scalar(stripped[2:].strip()))
			continue
		if line[:1].isspace():
			raise ValueError(f"Nested Elyx metadata needs PyYAML ({name}:{line_number})")
		if ":" not in stripped:
			raise ValueError(f"Invalid Elyx metadata mapping ({name}:{line_number})")
		key, raw_value = stripped.split(":", 1)
		key = key.strip().strip("'\"")
		if not key:
			raise ValueError(f"Empty Elyx metadata key ({name}:{line_number})")
		if not raw_value.strip():
			result[key] = []
			current_list = result[key]
		else:
			result[key] = _yaml_scalar(raw_value.strip())
			current_list = None
	return result


def _yaml_scalar(value: str):
	if value in {"null", "Null", "NULL", "~"}:
		return None
	if value.lower() in {"true", "false"}:
		return value.lower() == "true"
	try:
		return json.loads(value)
	except json.JSONDecodeError:
		if value.startswith("'") and value.endswith("'"):
			return value[1:-1].replace("''", "'")
		return value.split(" #", 1)[0].strip()


def _pyc_code(raw: bytes, filename: str):
	if len(raw) < 16 or raw[:4] != importlib.util.MAGIC_NUMBER:
		actual = raw[:4].hex() if len(raw) >= 4 else "truncated"
		expected = importlib.util.MAGIC_NUMBER.hex()
		raise ValueError(
			f"Elyx bytecode is incompatible with this Python runtime "
			f"({actual}; expected {expected}): {filename}")
	flags = int.from_bytes(raw[4:8], "little")
	if flags & ~0b11:
		raise ValueError(f"Invalid Elyx bytecode header flags: {filename}")
	try:
		code = marshal.loads(raw[16:])
	except (EOFError, ValueError, TypeError, RecursionError) as error:
		raise ValueError(f"Invalid Elyx bytecode: {filename}: {error}") from error
	if not isinstance(code, types.CodeType):
		raise ValueError(f"Elyx bytecode does not contain a module: {filename}")
	return code


def inspect_elyx_directory(path: Path) -> Inspection:
	"""Inspect a source Elyx project directory without executing its code."""
	path = Path(path).resolve()
	if not path.is_dir():
		raise ValueError(f"Elyx project directory not found: {path}")
	files = {}
	total_size = 0
	hasher = hashlib.sha256()
	for candidate in sorted(path.rglob("*")):
		if candidate.is_symlink():
			raise ValueError(f"Elyx project contains a symbolic link: {candidate}")
		if not candidate.is_file():
			continue
		member = _safe_member(candidate.relative_to(path).as_posix())
		if len(files) >= MAX_ARCHIVE_ENTRIES:
			raise ValueError("Elyx project has too many files")
		size = candidate.stat().st_size
		total_size += size
		if total_size > MAX_ARCHIVE_BYTES:
			raise ValueError("Elyx project exceeds 512 MiB")
		files[member] = candidate
		hasher.update(member.encode("utf-8"))
		hasher.update(size.to_bytes(8, "big"))
		with candidate.open("rb") as stream:
			for chunk in iter(lambda: stream.read(1024 * 1024), b""):
				hasher.update(chunk)
	if not files:
		raise ValueError("Elyx project directory is empty")

	def resolve_member(name):
		if name in files:
			return name
		matches = [candidate for candidate in files
			if candidate.casefold() == str(name).casefold()]
		return matches[0] if len(matches) == 1 else None

	def read_data(name):
		name = resolve_member(name)
		candidate = files.get(name) if name is not None else None
		if candidate is None:
			return None
		if candidate.stat().st_size > 1024 * 1024:
			raise ValueError(f"Elyx metadata file is too large: {name}")
		return _parse_elyx_data(candidate.read_bytes(), name)

	refmap = {}
	for candidate in ("refmap.yaml", "refmap.yml", "refmap.json"):
		if candidate in files:
			refmap = read_data(candidate)
			break
	if not isinstance(refmap, dict):
		raise ValueError("Elyx refmap must contain a mapping")
	metadata = None
	metadata_path = refmap.get("metainfo")
	if metadata_path is not None:
		if not isinstance(metadata_path, str):
			raise ValueError("Elyx metainfo path must be a string")
		metadata_path = _safe_member(metadata_path)
		metadata = read_data(metadata_path)
	else:
		for candidate in ("metainfo.yaml", "metainfo.yml", "metainfo.json"):
			if candidate in files:
				metadata = read_data(candidate)
				break
	metadata = metadata or {}
	if not isinstance(metadata, dict):
		raise ValueError("Elyx metainfo must contain a mapping")
	main_file = refmap.get("main", "main.py")
	main_file = _safe_member(main_file) if isinstance(main_file, str) else "main.py"
	requested_main = main_file
	main_file = resolve_member(requested_main)
	if main_file is None:
		compiled = requested_main[:-3] + ".pyc" if requested_main.endswith(".py") else ""
		compiled = resolve_member(compiled) if compiled else None
		if compiled is not None:
			main_file = compiled
		else:
			raise ValueError(f"Elyx main file not found: {main_file}")
	if files[main_file].stat().st_size > MAX_SOURCE_BYTES:
		raise ValueError("Elyx main module exceeds 64 MiB")

	canonical = {}
	for key, value in metadata.items():
		name = key.strip("_") if isinstance(key, str) else ""
		if name in FIELDS:
			canonical[name] = value
	if "min_version" in canonical and "app_version" not in canonical:
		canonical["app_version"] = ">=" + str(canonical["min_version"])
	warnings = []
	imports: set[str] = set()
	references: set[str] = set()
	hook_targets: set[str] = set()
	scanned_bytes = 0
	for member, candidate in files.items():
		if candidate.suffix.lower() not in {".py", ".pyc"}:
			continue
		size = candidate.stat().st_size
		if size > MAX_SOURCE_BYTES:
			warnings.append(f"Static scan skipped oversized Python file: {member}")
			continue
		if scanned_bytes + size > MAX_STATIC_SCAN_BYTES:
			warnings.append("Static compatibility scan stopped after 16 MiB of Python files")
			break
		scanned_bytes += size
		raw = candidate.read_bytes()
		if candidate.suffix.lower() == ".pyc":
			try:
				code = _pyc_code(raw, str(candidate))
			except ValueError as error:
				if member == main_file:
					raise ValueError(f"Invalid Elyx main module: {error}") from error
				warnings.append(f"Static scan skipped invalid bytecode {member}: {error}")
				continue
			pending = [code]
			while pending:
				current = pending.pop()
				for instruction in dis.get_instructions(current):
					if instruction.opname == "IMPORT_NAME":
						imports.add(str(instruction.argval))
				pending.extend(value for value in current.co_consts
					if isinstance(value, types.CodeType))
			references.update(imports)
			continue
		try:
			encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
			tree = ast.parse(raw.decode(encoding), filename=str(candidate))
		except (UnicodeError, SyntaxError, LookupError, MemoryError,
			RecursionError) as error:
			if member == main_file:
				raise ValueError(f"Invalid Elyx main module: {error}") from error
			warnings.append(f"Static scan skipped invalid Python file {member}: {error}")
			continue
		_scan_python_tree(tree, imports, references, hook_targets)
	compatibility_warnings = _plugin_compatibility_warnings(
		references, canonical, hook_targets)
	compatibility_warnings.extend(_android_payload_warnings(files))
	if not canonical.get("id"):
		warnings.append("Plugin ID is missing")
	if not canonical.get("name"):
		warnings.append("Plugin name is missing")
	return Inspection(
		path=str(path), sha256=hasher.hexdigest(), metadata=canonical,
		imports=sorted(imports), warnings=warnings, main_file=main_file,
		compatibility_warnings=sorted(compatibility_warnings))


def inspect_elyx(path: Path) -> Inspection:
	"""Read Elyx metadata and main-module imports without running plugin code."""
	path = Path(path)
	with path.open("rb") as archive_file:
		raw_archive = archive_file.read(MAX_ARCHIVE_BYTES + 1)
	if len(raw_archive) > MAX_ARCHIVE_BYTES:
		raise ValueError("Elyx archive exceeds 512 MiB")
	sha256 = hashlib.sha256(raw_archive).hexdigest()
	try:
		with ZipFile(io.BytesIO(raw_archive)) as archive:
			entries = archive.infolist()
			if not entries or len(entries) > MAX_ARCHIVE_ENTRIES:
				raise ValueError("Elyx archive is empty or has too many entries")
			members = {}
			total_size = 0
			for entry in entries:
				member = _safe_member(entry.filename)
				if member in members:
					raise ValueError(f"Duplicate Elyx archive path: {member}")
				members[member] = entry
				total_size += entry.file_size
				if total_size > MAX_ARCHIVE_BYTES:
					raise ValueError("Elyx archive expands beyond 512 MiB")
			if not members:
				raise ValueError("Elyx archive is empty")

			def read_data(name):
				if name not in members:
					matches = [candidate for candidate in members
						if candidate.casefold() == str(name).casefold()]
					name = matches[0] if len(matches) == 1 else None
				member = members.get(name) if name is not None else None
				if member is None:
					return None
				return _parse_elyx_data(archive.read(member), name)

			refmap = {}
			for candidate in ("refmap.yaml", "refmap.yml", "refmap.json"):
				if candidate in members:
					refmap = read_data(candidate)
					break
			metadata_file = refmap.get("metainfo")
			metadata = read_data(_safe_member(metadata_file)) if isinstance(metadata_file, str) else None
			if metadata is None:
				for candidate in ("metainfo.yaml", "metainfo.yml", "metainfo.json"):
					if candidate in members:
						metadata = read_data(candidate)
						break
			metadata = metadata or {}
			main_file = refmap.get("main", "main.py")
			main_file = _safe_member(main_file) if isinstance(main_file, str) else "main.py"
			requested_main = main_file
			matches = [candidate for candidate in members
				if candidate.casefold() == requested_main.casefold()]
			main_file = matches[0] if len(matches) == 1 else None
			if main_file is None or members[main_file].is_dir():
				compiled = requested_main[:-3] + ".pyc" if requested_main.endswith(".py") else ""
				cmatches = [candidate for candidate in members
					if candidate.casefold() == compiled.casefold()]
				if len(cmatches) == 1 and not members[cmatches[0]].is_dir():
					main_file = cmatches[0]
				else:
					raise ValueError(f"Elyx main file not found: {main_file}")
			if members[main_file].file_size > MAX_SOURCE_BYTES:
				raise ValueError("Elyx main module exceeds 64 MiB")
	except BadZipFile as error:
		raise ValueError("Invalid Elyx ZIP archive") from error

	canonical = {}
	for key, value in metadata.items():
		name = key.strip("_")
		if name in FIELDS:
			canonical[name] = value
	if "min_version" in canonical and "app_version" not in canonical:
		canonical["app_version"] = ">=" + str(canonical["min_version"])
	warnings = []
	imports: set[str] = set()
	references: set[str] = set()
	hook_targets: set[str] = set()
	scanned_bytes = 0
	with ZipFile(io.BytesIO(raw_archive)) as scan_archive:
		for member, entry in members.items():
			if entry.is_dir():
				continue
			suffix = Path(member).suffix.lower()
			if suffix not in {".py", ".pyc"}:
				continue
			if entry.file_size > MAX_SOURCE_BYTES:
				warnings.append(f"Static scan skipped oversized Python file: {member}")
				continue
			if scanned_bytes + entry.file_size > MAX_STATIC_SCAN_BYTES:
				warnings.append(
					"Static compatibility scan stopped after 16 MiB of Python files")
				break
			scanned_bytes += entry.file_size
			module_source = scan_archive.read(entry)
			if suffix == ".pyc":
				try:
					code = _pyc_code(module_source, f"{path}!/{member}")
				except ValueError as error:
					if member == main_file:
						raise ValueError(f"Invalid Elyx main module: {error}") from error
					warnings.append(f"Static scan skipped invalid bytecode {member}: {error}")
					continue
				pending = [code]
				while pending:
					current = pending.pop()
					for instruction in dis.get_instructions(current):
						if instruction.opname == "IMPORT_NAME":
							imports.add(str(instruction.argval))
					pending.extend(value for value in current.co_consts
						if isinstance(value, types.CodeType))
				references.update(imports)
				continue
			try:
				encoding, _ = tokenize.detect_encoding(io.BytesIO(module_source).readline)
				tree = ast.parse(module_source.decode(encoding),
					filename=f"{path}!/{member}")
			except (UnicodeError, SyntaxError, LookupError, MemoryError,
				RecursionError) as error:
				if member == main_file:
					raise ValueError(f"Invalid Elyx main module: {error}") from error
				warnings.append(f"Static scan skipped invalid Python file {member}: {error}")
				continue
			_scan_python_tree(tree, imports, references, hook_targets)
	compatibility_warnings = _plugin_compatibility_warnings(
		references, canonical, hook_targets)
	compatibility_warnings.extend(_android_payload_warnings(members))
	if not canonical.get("id"):
		warnings.append("Plugin ID is missing")
	if not canonical.get("name"):
		warnings.append("Plugin name is missing")
	return Inspection(
		path=str(path), sha256=sha256, metadata=canonical,
		imports=sorted(imports), warnings=warnings, main_file=main_file,
		compatibility_warnings=sorted(compatibility_warnings),
	)
