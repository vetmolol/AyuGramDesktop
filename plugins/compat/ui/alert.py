"""Desktop-backed implementation of exteraGram's AlertDialogBuilder."""

from __future__ import annotations

from itertools import count

from desktop_effects import emit_effect

ALERT_TYPE_MESSAGE = 0
ALERT_TYPE_LOADING = 1
ALERT_TYPE_SPINNER = 2
BUTTON_POSITIVE = -1
BUTTON_NEGATIVE = -2
BUTTON_NEUTRAL = -3

_ids = count(1)
_dialogs = {}
_MAX_DIALOG_IMAGE_DATA_BYTES = 5 * 1024 * 1024


def _validate_view_image_payload(view):
	if view is None:
		return
	total = 0
	pending = [view]
	while pending:
		current = pending.pop()
		if not isinstance(current, dict):
			continue
		image_data = current.get("image_data")
		if isinstance(image_data, str):
			total += len(image_data)
			if total > _MAX_DIALOG_IMAGE_DATA_BYTES:
				raise ValueError("Android dialog images exceed the 5 MiB payload limit")
		children = current.get("children")
		if isinstance(children, list):
			pending.extend(children)


class _DesktopButton:
	def __init__(self, builder, button_type):
		self._builder = builder
		self._button_type = button_type

	def _update(self, **values):
		data = self._builder.buttons[self._button_type]
		data.update(values)
		if self._builder._dialog_id in _dialogs:
			emit_effect({"type": "update_alert_button",
				"dialog_id": self._builder._dialog_id,
				"which": self._button_type,
				**values})

	def set_text(self, text):
		self._update(text=str(text))

	def setText(self, text):
		self.set_text(text)

	def get_text(self):
		return self._builder.buttons[self._button_type]["text"]

	def getText(self):
		return self.get_text()

	def text(self):
		return self.get_text()

	def set_enabled(self, enabled):
		if type(enabled) is not bool:
			raise TypeError("enabled must be a boolean")
		self._update(enabled=enabled)

	def setEnabled(self, enabled):
		self.set_enabled(enabled)

	def is_enabled(self):
		return self._builder.buttons[self._button_type].get("enabled", True)

	def isEnabled(self):
		return self.is_enabled()

	def set_text_color(self, color):
		if isinstance(color, bool) or not isinstance(color, int):
			raise TypeError("text color must be a 32-bit ARGB integer")
		if not -(1 << 31) <= color <= 0xFFFFFFFF:
			raise ValueError("text color must be a 32-bit ARGB integer")
		self._update(text_color=color & 0xFFFFFFFF)

	def setTextColor(self, color):
		self.set_text_color(color)


class AlertDialogBuilder:
	ALERT_TYPE_MESSAGE = ALERT_TYPE_MESSAGE
	ALERT_TYPE_LOADING = ALERT_TYPE_LOADING
	ALERT_TYPE_SPINNER = ALERT_TYPE_SPINNER
	BUTTON_POSITIVE = BUTTON_POSITIVE
	BUTTON_NEGATIVE = BUTTON_NEGATIVE
	BUTTON_NEUTRAL = BUTTON_NEUTRAL

	def __init__(self, context=None, progress_style=ALERT_TYPE_MESSAGE,
			resources_provider=None):
		if progress_style not in (ALERT_TYPE_MESSAGE, ALERT_TYPE_LOADING,
				ALERT_TYPE_SPINNER):
			raise ValueError("Unknown AlertDialogBuilder progress style")
		self._context = context
		self.progress_style = progress_style
		self.title = ""
		self.message = ""
		self.message_text_clickable = False
		self.items = []
		self.item_icons = []
		self.item_listener = None
		self.buttons = {}
		self.on_dismiss_listener = None
		self.on_cancel_listener = None
		self.on_back_listener = None
		self.cancelable = True
		self._dialog_id = None
		self._progress = 0
		self._button_views = {}
		self._view = None
		self._view_height = -2
		self._button_color_key = None
		self._top_image_data = None
		self._top_background_color = None
		self._top_animation_is_new = False

	def get_context(self):
		"""Return the context supplied when this dialog builder was created."""
		return self._context

	def set_title(self, title):
		self.title = str(title)
		return self

	def set_message(self, message):
		self.message = str(message)
		return self

	def set_message_text_view_clickable(self, clickable):
		if type(clickable) is not bool:
			raise TypeError("clickable must be a boolean")
		self.message_text_clickable = clickable
		return self

	def set_view(self, view, height=-2):
		from android_views import View
		if not isinstance(view, View):
			raise TypeError("set_view expects an Android View")
		if isinstance(height, bool) or not isinstance(height, int):
			raise TypeError("view height must be an Android layout dimension")
		self._view = view
		self._view_height = height
		return self

	def _view_changed(self, view, values):
		if self._dialog_id in _dialogs:
			emit_effect({"type": "update_alert_view",
				"dialog_id": self._dialog_id,
				"view_id": view.view_id, **values})

	def _find_view(self, view_id):
		if self._view is None:
			return None
		pending = [self._view]
		while pending:
			view = pending.pop()
			if view.view_id == view_id:
				return view
			pending.extend(getattr(view, "children", ()))
		return None

	def set_top_image(self, res_id, background_color):
		from android_telegram import _DesktopResources
		from android_views import _image_resource_descriptor
		if isinstance(res_id, bool) or not isinstance(res_id, int):
			raise TypeError("res_id must be an Android drawable resource ID")
		if isinstance(background_color, bool) or not isinstance(background_color, int):
			raise TypeError("background_color must be a 32-bit ARGB integer")
		if not -(1 << 31) <= background_color <= 0xFFFFFFFF:
			raise ValueError("background_color must be a 32-bit ARGB integer")
		drawable = _DesktopResources.getDrawable(res_id)
		if drawable is None:
			raise ValueError("res_id must identify an Android drawable")
		self._top_image_data = _image_resource_descriptor(drawable)
		self._top_background_color = background_color & 0xFFFFFFFF
		return self

	def set_top_drawable(self, drawable, background_color):
		from android_views import _bitmap_png_data
		if drawable is None:
			raise TypeError("drawable must be a bitmap-backed Android Drawable")
		if isinstance(background_color, bool) or not isinstance(background_color, int):
			raise TypeError("background_color must be a 32-bit ARGB integer")
		if not -(1 << 31) <= background_color <= 0xFFFFFFFF:
			raise ValueError("background_color must be a 32-bit ARGB integer")
		lottie = callable(getattr(drawable, "_desktop_lottie_descriptor", None))
		if lottie:
			from android_views import _image_resource_descriptor
			self._top_image_data = _image_resource_descriptor(drawable)
			self._top_background_color = background_color & 0xFFFFFFFF
			return self
		image_data = _bitmap_png_data(drawable)
		if image_data is None:
			raise NotImplementedError(
				"Only bitmap-backed Android Drawable objects are supported")
		self._top_image_data = image_data
		self._top_background_color = background_color & 0xFFFFFFFF
		return self

	def set_top_animation(self, res_id, size, auto_repeat, background_color,
			layer_colors=None):
		from android_telegram import _DesktopResources
		if isinstance(size, bool) or not isinstance(size, int) or size <= 0 or size > 4096:
			raise ValueError("animation size must be a positive integer up to 4096")
		if type(auto_repeat) is not bool:
			raise TypeError("auto_repeat must be a boolean")
		if isinstance(background_color, bool) or not isinstance(background_color, int):
			raise TypeError("background_color must be a 32-bit ARGB integer")
		if not -(1 << 31) <= background_color <= 0xFFFFFFFF:
			raise ValueError("background_color must be a 32-bit ARGB integer")
		drawable = _DesktopResources.getDrawable(res_id)
		if drawable is None:
			raise ValueError("res_id must identify an Android drawable")
		from android_views import _image_resource_descriptor
		self._top_image_data = _image_resource_descriptor(drawable)
		self._top_background_color = background_color & 0xFFFFFFFF
		self._top_animation = {"size": size, "auto_repeat": auto_repeat,
			"layer_colors": layer_colors}
		return self

	def set_top_animation_is_new(self, is_new):
		if type(is_new) is not bool:
			raise TypeError("is_new must be a boolean")
		self._top_animation_is_new = is_new
		return self

	def set_dim_enabled(self, enabled):
		if type(enabled) is not bool:
			raise TypeError("enabled must be a boolean")
		self._dim_enabled = enabled
		return self

	def set_dialog_button_color_key(self, theme_key):
		from android_telegram import _DesktopTheme
		if isinstance(theme_key, bool) or not isinstance(theme_key, (int, str)):
			raise TypeError("theme_key must be an Android theme key")
		if isinstance(theme_key, str):
			if theme_key not in _DesktopTheme._colors:
				raise ValueError(f"Unknown Android theme color key: {theme_key}")
			color = _DesktopTheme.getColor(theme_key)
		else:
			# Numeric Android theme keys have no stable meaning in a Desktop build.
			# The compatibility shim exposes symbolic names; reject unknown ints
			# instead of silently assigning an unrelated color.
			raise NotImplementedError(
				"Numeric Android theme keys cannot be resolved on Desktop")
		self._button_color_key = color
		for data in self.buttons.values():
			data["text_color"] = color
		if self._dialog_id in _dialogs:
			for which in self.buttons:
				emit_effect({"type": "update_alert_button",
					"dialog_id": self._dialog_id,
					"which": which, "text_color": color})
		return self

	def set_blurred_background(self, blur, blur_behind_if_possible=True):
		if type(blur) is not bool:
			raise TypeError("blur must be a boolean")
		if type(blur_behind_if_possible) is not bool:
			raise TypeError("blur_behind_if_possible must be a boolean")
		self._blurred_background = {
			"enabled": blur,
			"behind_if_possible": blur_behind_if_possible,
		}
		return self

	def set_items(self, items, listener=None, icons=None):
		from android_telegram import _DesktopResources
		from android_views import _image_resource_descriptor
		if not isinstance(items, (list, tuple)) or any(not isinstance(item, str) for item in items):
			raise TypeError("items must be a list of strings")
		if listener is not None and not callable(listener):
			raise TypeError("items listener must be callable or None")
		item_icons = [None] * len(items)
		if icons is not None:
			if not isinstance(icons, (list, tuple)) or len(icons) != len(items):
				raise ValueError("icons must match the number of items")
			if any(isinstance(icon, bool) or not isinstance(icon, int)
					for icon in icons):
				raise TypeError("icons must contain Android resource IDs")
			for index, resource_id in enumerate(icons):
				if resource_id:
					drawable = _DesktopResources.getDrawable(resource_id)
					item_icons[index] = _image_resource_descriptor(drawable)
		self.items = list(items)
		self.item_icons = item_icons
		self.item_listener = listener
		return self

	def _set_button(self, which, text, listener):
		if listener is not None and not callable(listener):
			raise TypeError("button listener must be callable or None")
		self.buttons[which] = {"text": str(text), "listener": listener}
		if self._button_color_key is not None:
			self.buttons[which]["text_color"] = self._button_color_key
		return self

	def set_positive_button(self, text, listener=None):
		return self._set_button(BUTTON_POSITIVE, text, listener)

	def set_negative_button(self, text, listener=None):
		return self._set_button(BUTTON_NEGATIVE, text, listener)

	def set_neutral_button(self, text, listener=None):
		return self._set_button(BUTTON_NEUTRAL, text, listener)

	def make_button_red(self, button_type):
		if button_type not in self.buttons:
			return self
		self.buttons[button_type]["text_color"] = 0xFFE53935
		if self._dialog_id in _dialogs:
			emit_effect({"type": "update_alert_button",
				"dialog_id": self._dialog_id,
				"which": button_type,
				"text_color": 0xFFE53935})
		return self

	def set_on_dismiss_listener(self, listener=None):
		if listener is not None and not callable(listener):
			raise TypeError("dismiss listener must be callable or None")
		self.on_dismiss_listener = listener
		return self

	def set_on_cancel_listener(self, listener=None):
		if listener is not None and not callable(listener):
			raise TypeError("cancel listener must be callable or None")
		self.on_cancel_listener = listener
		return self

	def set_on_back_button_listener(self, listener=None):
		if listener is not None and not callable(listener):
			raise TypeError("back listener must be callable or None")
		self.on_back_listener = listener
		return self

	def set_cancelable(self, cancelable):
		if type(cancelable) is not bool:
			raise TypeError("cancelable must be a boolean")
		self.cancelable = cancelable
		return self

	def set_canceled_on_touch_outside(self, cancel):
		return self.set_cancelable(cancel)

	def set_progress(self, progress):
		if self.progress_style == ALERT_TYPE_MESSAGE:
			raise RuntimeError("set_progress requires a progress dialog style")
		if isinstance(progress, bool) or not isinstance(progress, int) or not 0 <= progress <= 100:
			raise ValueError("progress must be an integer from 0 to 100")
		self._progress = progress
		if self._dialog_id in _dialogs:
			emit_effect({"type": "update_alert_progress",
				"dialog_id": self._dialog_id, "progress": progress})
		return self

	def create(self):
		return self

	def show(self):
		from plugin_settings import _plugin
		plugin = _plugin()
		if plugin is None:
			raise RuntimeError("AlertDialogBuilder must be shown from a plugin callback")
		if self._dialog_id is not None:
			raise RuntimeError("A dismissed dialog builder cannot be shown again")
		view = self._view.serialize(self) if self._view is not None else None
		_validate_view_image_payload(view)
		if (isinstance(self._top_image_data, str)
				and len(self._top_image_data) > 7 * 1024 * 1024):
			raise ValueError("Android dialog top image exceeds the payload limit")
		self._dialog_id = next(_ids)
		_dialogs[self._dialog_id] = (plugin, self)
		buttons = []
		for which, data in self.buttons.items():
			button = {"which": which, "text": data["text"],
				"role": "negative" if which == BUTTON_NEGATIVE else "action"}
			if "text_color" in data:
				button["text_color"] = data["text_color"]
			buttons.append(button)
		for index, text in enumerate(self.items):
			button = {"which": index, "text": text, "role": "item"}
			if self.item_icons[index] is not None:
				button["icon"] = self.item_icons[index]
			buttons.append(button)
		emit_effect({"type": "alert_dialog", "dialog_id": self._dialog_id,
			"title": self.title, "message": self.message, "buttons": buttons,
			"cancelable": self.cancelable, "progress_style": self.progress_style,
			"progress": self._progress,
			"message_text_clickable": self.message_text_clickable,
			"view": view, "view_height": self._view_height,
			"top_image_data": self._top_image_data,
			"top_animation": getattr(self, "_top_animation", None),
			"top_animation_is_new": self._top_animation_is_new,
			"top_background_color": self._top_background_color,
			"dim_enabled": getattr(self, "_dim_enabled", True),
			"blurred_background": getattr(self, "_blurred_background", None)})
		return self

	def dismiss(self):
		if self._dialog_id is not None:
			emit_effect({"type": "dismiss_alert_dialog", "dialog_id": self._dialog_id})
		return self

	def get_dialog(self):
		return self if self._dialog_id in _dialogs else None

	def get_button(self, button_type):
		if (self.progress_style != ALERT_TYPE_MESSAGE
				or button_type not in self.buttons
				or self._dialog_id not in _dialogs):
			return None
		return self._button_views.setdefault(button_type,
			_DesktopButton(self, button_type))


def dispatch_action(dialog_id, which):
	entry = _dialogs.get(dialog_id)
	if entry is None:
		return {"delivered": False}
	plugin, builder = entry
	from runtime import _plugin_scope
	with _plugin_scope(plugin):
		if which in (BUTTON_POSITIVE, BUTTON_NEGATIVE, BUTTON_NEUTRAL):
			listener = builder.buttons.get(which, {}).get("listener")
		else:
			listener = builder.item_listener
		if listener:
			listener(builder, which)
	return {"delivered": True}


def dispatch_view_action(dialog_id, view_id, value=None, action=None):
	entry = _dialogs.get(dialog_id)
	if entry is None:
		return {"delivered": False}
	plugin, builder = entry
	view = builder._find_view(view_id)
	if view is None:
		return {"delivered": False}
	from runtime import _plugin_scope
	handled = False
	with _plugin_scope(plugin):
		from android_views import CompoundButton, EditText
		if action == "editor_action":
			if not isinstance(view, EditText):
				return {"delivered": False}
			handled = view.dispatchEditorAction()
		elif action == "scroll":
			if not isinstance(value, dict):
				raise TypeError("scroll view action requires an event object")
			from android_views import ScrollView
			if not isinstance(view, ScrollView):
				return {"delivered": False}
			x = value.get("x", view.scroll_x)
			y = value.get("y", view.scroll_y)
			view.dispatchScrollChange(x, y, view.scroll_x, view.scroll_y,
				value.get("width"), value.get("height"))
		elif action == "touch":
			if not isinstance(value, dict):
				raise TypeError("touch view action requires an event object")
			from android_telegram import _AndroidMotionEvent
			event = _AndroidMotionEvent(
				action=value.get("action", _AndroidMotionEvent.ACTION_DOWN),
				x=value.get("x", 0), y=value.get("y", 0),
				raw_x=value.get("raw_x"), raw_y=value.get("raw_y"),
				event_time=value.get("event_time", 0),
				down_time=value.get("down_time", 0),
				button_state=value.get("button_state", 0))
			view.dispatchTouchEvent(event)
		elif action == "key":
			if not isinstance(value, dict):
				raise TypeError("key view action requires an event object")
			from android_telegram import _AndroidKeyEvent
			event = _AndroidKeyEvent(
				action=value.get("action", _AndroidKeyEvent.ACTION_DOWN),
				qt_key=value.get("key", 0), text=value.get("text", ""),
				repeat=value.get("repeat", False),
				modifiers=value.get("modifiers", 0),
				repeat_count=value.get("repeat_count"))
			handled = view.dispatchKeyEvent(event)
		elif action == "focus":
			view.dispatchFocusChange(value)
		elif isinstance(view, CompoundButton):
			if type(value) is not bool:
				raise TypeError("checkbox view action requires a boolean")
			view.setChecked(value)
		elif isinstance(view, EditText):
			if not isinstance(value, str):
				raise TypeError("edit-text view action requires text")
			view.text = value
		elif callable(view.click_listener):
			view.click_listener(view)
	result = {"delivered": True}
	if action in {"key", "editor_action"}:
		result["handled"] = handled
	return result


def dispatch_closed(dialog_id, cancelled=False, back=False):
	entry = _dialogs.pop(dialog_id, None)
	if entry is None:
		return {"delivered": False}
	plugin, builder = entry
	builder._dialog_id = None
	from runtime import _plugin_scope
	with _plugin_scope(plugin):
		if back and builder.on_back_listener:
			builder.on_back_listener(builder, BUTTON_NEGATIVE)
		if cancelled and builder.on_cancel_listener:
			builder.on_cancel_listener(builder)
		if builder.on_dismiss_listener:
			builder.on_dismiss_listener(builder)
	return {"delivered": True}


def remove_plugin_dialogs(plugin):
	removed = []
	for dialog_id, (owner, builder) in tuple(_dialogs.items()):
		if owner is plugin:
			_dialogs.pop(dialog_id, None)
			builder._dialog_id = None
			removed.append(dialog_id)
	return removed
