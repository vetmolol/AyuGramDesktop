"""Serializable Android view subset used by plugin dialogs on Desktop."""

from __future__ import annotations

import base64
import zlib
from io import BytesIO
from itertools import count


_ids = count(1)
_MAX_VIEW_IMAGE_EDGE = 4096
_MAX_VIEW_IMAGE_PIXELS = 16_777_216
_MAX_VIEW_IMAGE_BYTES = 4 * 1024 * 1024


def _bitmap_png_data(drawable):
	get_bitmap = getattr(drawable, "getBitmap", None)
	if not callable(get_bitmap):
		return None
	bitmap = get_bitmap()
	image = getattr(bitmap, "_image", None)
	if image is None:
		return None
	width, height = getattr(image, "size", (0, 0))
	if (not 1 <= width <= _MAX_VIEW_IMAGE_EDGE
			or not 1 <= height <= _MAX_VIEW_IMAGE_EDGE
			or width * height > _MAX_VIEW_IMAGE_PIXELS):
		raise ValueError("Android image drawable exceeds the Desktop pixel limit")
	output = BytesIO()
	image.save(output, format="PNG", optimize=False)
	data = output.getvalue()
	if len(data) > _MAX_VIEW_IMAGE_BYTES:
		raise ValueError("Android image drawable exceeds the 4 MiB dialog limit")
	return base64.b64encode(data).decode("ascii")


def _image_resource_descriptor(drawable):
	lottie = getattr(drawable, "_desktop_lottie_descriptor", None)
	if callable(lottie):
		return lottie()
	resource_id = getattr(drawable, "resource_id", None)
	resource_name = getattr(drawable, "resource_name", None)
	if isinstance(drawable, tuple) and len(drawable) >= 2 \
			and drawable[0] == "resource":
		resource_id = drawable[1]
		resource_name = drawable[2] if len(drawable) >= 3 else None
	if resource_id is not None:
		result = {"resource": int(resource_id)}
		if isinstance(resource_name, str) and resource_name:
			result["name"] = resource_name
			try:
				from android_telegram import _desktop_icon_pack_payload
				payload = _desktop_icon_pack_payload(resource_name)
				if payload:
					result["icon_pack_data"] = payload
			except (ImportError, RuntimeError, ValueError):
				pass
		return result
	return drawable.__class__.__name__ if drawable is not None else None


class JavaText(str):
	"""Text value with the java.lang.CharSequence.toString() method."""
	def toString(self):
		return str(self)


class Gravity:
	NO_GRAVITY = 0
	LEFT = 3
	RIGHT = 5
	CENTER_HORIZONTAL = 1
	FILL_HORIZONTAL = 7
	TOP = 0x30
	BOTTOM = 0x50
	CENTER_VERTICAL = 0x10
	FILL_VERTICAL = 0x70
	CENTER = CENTER_HORIZONTAL | CENTER_VERTICAL
	FILL = FILL_HORIZONTAL | FILL_VERTICAL
	START = 0x00800003
	END = 0x00800005
	HORIZONTAL_GRAVITY_MASK = 0x7
	VERTICAL_GRAVITY_MASK = 0x70


class _WindowInsetsValues:
	"""Android inset value object; Desktop has no Android system bars."""

	def __init__(self, left=0, top=0, right=0, bottom=0):
		self.left, self.top = int(left), int(top)
		self.right, self.bottom = int(right), int(bottom)


class WindowInsets:
	"""Safe system-bar inset facade for Android plugin layout code."""

	class Type:
		@staticmethod
		def statusBars(): return 1
		@staticmethod
		def navigationBars(): return 2
		@staticmethod
		def captionBar(): return 4
		@staticmethod
		def ime(): return 8
		@staticmethod
		def systemBars(): return 7

	def __init__(self, *_args, **_kwargs):
		pass

	def getInsets(self, _type_mask):
		return _WindowInsetsValues()

	def getInsetsIgnoringVisibility(self, _type_mask):
		return _WindowInsetsValues()

	def isVisible(self, _type_mask):
		return False

	def getSystemWindowInsetLeft(self): return 0
	def getSystemWindowInsetTop(self): return 0
	def getSystemWindowInsetRight(self): return 0
	def getSystemWindowInsetBottom(self): return 0
	def hasSystemWindowInsets(self): return False


class Animation:
	"""Base facade for legacy Android view animations."""

	class AnimationListener:
		def onAnimationStart(self, animation): raise NotImplementedError
		def onAnimationEnd(self, animation): raise NotImplementedError
		def onAnimationRepeat(self, animation): raise NotImplementedError

	ABSOLUTE = 0
	RELATIVE_TO_SELF = 1
	RELATIVE_TO_PARENT = 2
	RESTART = 1
	REVERSE = 2

	def __init__(self):
		self.duration = 300
		self.start_offset = 0
		self.interpolator = None
		self.listener = None
		self.fill_after = False
		self._running = None

	def setDuration(self, duration):
		if isinstance(duration, bool) or not isinstance(duration, (int, float)) \
				or duration < 0:
			raise ValueError("animation duration must be non-negative")
		self.duration = int(duration)
		return self

	def getDuration(self): return self.duration

	def setStartOffset(self, offset):
		if isinstance(offset, bool) or not isinstance(offset, (int, float)) \
				or offset < 0:
			raise ValueError("animation start offset must be non-negative")
		self.start_offset = int(offset)
		return self

	def getStartOffset(self): return self.start_offset
	def setInterpolator(self, interpolator): self.interpolator = interpolator; return self
	def getInterpolator(self): return self.interpolator
	def setAnimationListener(self, listener): self.listener = listener
	def setFillAfter(self, fill_after): self.fill_after = bool(fill_after)
	def getFillAfter(self): return self.fill_after
	def cancel(self):
		if self._running is not None:
			self._running.cancel()
			self._running = None

	def _properties(self, view):
		return []

	def _create_animators(self, view):
		from android_telegram import _DesktopObjectAnimator
		animations = []
		for property_name, start, end in self._properties(view):
			setter = getattr(view, "set" + property_name[:1].upper()
				+ property_name[1:])
			setter(start)
			animation = _DesktopObjectAnimator(view, property_name, (start, end))
			animation.setDuration(self.duration).setStartDelay(self.start_offset)
			if self.interpolator is not None:
				animation.setInterpolator(self.interpolator)
			animations.append(animation)
		return animations

	def _start(self, view):
		from android_telegram import _DesktopAnimatorSet
		originals = _animation_originals(view, self._properties(view))
		animations = self._create_animators(view)
		group = _DesktopAnimatorSet().playTogether(*animations)
		group.setDuration(self.duration).setStartDelay(self.start_offset)
		group.addListener(_LegacyAnimationListener(self, self.listener,
			view, originals))
		self._running = group
		group.start()
		return self


def _view_property_attribute(property_name):
	return property_name[0].lower() + "".join(
		"_" + char.lower() if char.isupper() else char
		for char in property_name[1:])


def _animation_originals(view, properties):
	return {name: getattr(view, _view_property_attribute(name))
		for name, _start, _end in properties}


class _LegacyAnimationListener:
	def __init__(self, animation, listener, view, originals):
		self.animation = animation
		self.listener = listener
		self.view = view
		self.originals = originals

	def onAnimationStart(self, _animator):
		if self.listener is not None:
			callback = getattr(self.listener, "onAnimationStart", None)
			self._call(callback)

	def onAnimationEnd(self, _animator):
		if not self.animation.fill_after:
			for name, value in self.originals.items():
				setter = getattr(self.view, "set" + name[:1].upper()
					+ name[1:])
				setter(value)
		if self.listener is not None:
			callback = getattr(self.listener, "onAnimationEnd", None)
			self._call(callback)
		self.animation._running = None

	def onAnimationCancel(self, _animator):
		if self.listener is not None:
			callback = getattr(self.listener, "onAnimationCancel", None)
			self._call(callback)
	def onAnimationRepeat(self, _animator):
		if self.listener is not None:
			callback = getattr(self.listener, "onAnimationRepeat", None)
			self._call(callback)

	def _call(self, callback):
		if callable(callback):
			try:
				callback(self.animation)
			except NotImplementedError:
				pass


class AlphaAnimation(Animation):
	def __init__(self, from_alpha, to_alpha):
		super().__init__()
		self.from_alpha = _float_value(from_alpha, "from alpha")
		self.to_alpha = _float_value(to_alpha, "to alpha")

	def _properties(self, view):
		return [("alpha", self.from_alpha, self.to_alpha)]


class TranslateAnimation(Animation):
	def __init__(self, *values):
		super().__init__()
		if len(values) == 4:
			self.from_x, self.to_x, self.from_y, self.to_y = (
				_float_value(value, "translation") for value in values)
		elif len(values) == 8:
			from_x_type, self.from_x, to_x_type, self.to_x, \
				from_y_type, self.from_y, to_y_type, self.to_y = values
			if any(value != self.ABSOLUTE for value in
					(from_x_type, to_x_type, from_y_type, to_y_type)):
				raise ValueError("relative legacy view animation offsets are unsupported")
			self.from_x = _float_value(self.from_x, "from x")
			self.to_x = _float_value(self.to_x, "to x")
			self.from_y = _float_value(self.from_y, "from y")
			self.to_y = _float_value(self.to_y, "to y")
		else:
			raise TypeError("TranslateAnimation expects 4 or 8 arguments")

	def _properties(self, view):
		properties = []
		if self.from_x or self.to_x:
			properties.append(("translationX", view.translation_x + self.from_x,
				view.translation_x + self.to_x))
		if self.from_y or self.to_y:
			properties.append(("translationY", view.translation_y + self.from_y,
				view.translation_y + self.to_y))
		return properties


class AnimationSet(Animation):
	def __init__(self, share_interpolator):
		super().__init__()
		self.share_interpolator = bool(share_interpolator)
		self.animations = []

	def addAnimation(self, animation):
		if not isinstance(animation, Animation):
			raise TypeError("addAnimation expects an Android Animation")
		if self.share_interpolator and self.interpolator is not None:
			animation.setInterpolator(self.interpolator)
		self.animations.append(animation)

	def getAnimations(self): return tuple(self.animations)

	def setInterpolator(self, interpolator):
		super().setInterpolator(interpolator)
		if self.share_interpolator:
			for animation in self.animations:
				animation.setInterpolator(interpolator)
		return self

	def setDuration(self, duration):
		super().setDuration(duration)
		for animation in self.animations:
			animation.setDuration(duration)
		return self

	def _start(self, view):
		from android_telegram import _DesktopAnimatorSet
		groups = []
		properties = [item for animation in self.animations
			for item in animation._properties(view)]
		originals = _animation_originals(view, properties)
		for animation in self.animations:
			groups.extend(animation._create_animators(view))
		group = _DesktopAnimatorSet().playTogether(*groups)
		group.setDuration(self.duration).setStartDelay(self.start_offset)
		if self.interpolator is not None:
			group.setInterpolator(self.interpolator)
		group.addListener(_LegacyAnimationListener(self, self.listener,
			view, originals))
		self._running = group
		group.start()
		return self


class _LayoutParams:
	MATCH_PARENT = -1
	WRAP_CONTENT = -2

	def __init__(self, width=WRAP_CONTENT, height=WRAP_CONTENT):
		self.width = _dimension(width)
		self.height = _dimension(height)
		self.margins = [0, 0, 0, 0]
		self.gravity = Gravity.NO_GRAVITY

	def setMargins(self, left, top, right, bottom):
		self.margins = [_dimension(value) for value in (left, top, right, bottom)]

	def _get_margin(self, index):
		return self.margins[index]

	def _set_margin(self, index, value):
		self.margins[index] = _dimension(value)

	leftMargin = property(lambda self: self._get_margin(0),
		lambda self, value: self._set_margin(0, value))
	topMargin = property(lambda self: self._get_margin(1),
		lambda self, value: self._set_margin(1, value))
	rightMargin = property(lambda self: self._get_margin(2),
		lambda self, value: self._set_margin(2, value))
	bottomMargin = property(lambda self: self._get_margin(3),
		lambda self, value: self._set_margin(3, value))


def _dimension(value):
	if isinstance(value, bool) or not isinstance(value, int):
		raise TypeError("Android layout dimensions must be integers")
	return value


def _listener(listener, method):
	if listener is None:
		return None
	callback = getattr(listener, method, None)
	if not callable(callback):
		raise TypeError(f"listener must implement {method}")
	return callback


class View:
	@classmethod
	def getClass(cls):
		from android_telegram import _JavaClassReflection
		return _JavaClassReflection(cls)

	_view_type = "view"
	VISIBLE = 0
	INVISIBLE = 4
	GONE = 8
	NO_ID = -1
	OVER_SCROLL_ALWAYS = 0
	OVER_SCROLL_IF_CONTENT_SCROLLS = 1
	OVER_SCROLL_NEVER = 2
	FADING_EDGE_NONE = 0
	FADING_EDGE_HORIZONTAL = 1
	FADING_EDGE_VERTICAL = 2

	def performHapticFeedback(self, _feedback_constant, _flags=0):
		"""Accept Android haptic calls without pretending Desktop has a vibrator."""
		return False

	class MeasureSpec:
		UNSPECIFIED = 0
		EXACTLY = 1 << 30
		AT_MOST = 2 << 30

		@staticmethod
		def makeMeasureSpec(size, mode):
			return (int(size) & 0x3FFFFFFF) | (int(mode) & 0xC0000000)

		@staticmethod
		def getSize(measure_spec):
			return int(measure_spec) & 0x3FFFFFFF

		@staticmethod
		def getMode(measure_spec):
			return int(measure_spec) & 0xC0000000

	class OnClickListener:
		def onClick(self, view):
			raise NotImplementedError

	class OnLongClickListener:
		def onLongClick(self, view):
			raise NotImplementedError

	class OnTouchListener:
		def onTouch(self, view, event):
			raise NotImplementedError

	class OnKeyListener:
		def onKey(self, view, key_code, event):
			raise NotImplementedError

	class OnFocusChangeListener:
		def onFocusChange(self, view, has_focus):
			raise NotImplementedError

	class OnScrollChangeListener:
		def onScrollChange(self, view, scroll_x, scroll_y, old_scroll_x, old_scroll_y):
			raise NotImplementedError

	class OnLayoutChangeListener:
		def onLayoutChange(self, view, left, top, right, bottom,
				old_left, old_top, old_right, old_bottom):
			raise NotImplementedError

	class OnApplyWindowInsetsListener:
		def onApplyWindowInsets(self, view, insets):
			raise NotImplementedError

	def __init__(self, context=None):
		self.context = context
		self.view_id = next(_ids)
		self.android_id = self.NO_ID
		self._parent = None
		self._tag = None
		self._keyed_tags = {}
		self.content_description = None
		self.visibility = self.VISIBLE
		self.enabled = True
		self.padding = [0, 0, 0, 0]
		self.layout_params = None
		self.click_listener = None
		self.long_click_listener = None
		self.touch_listener = None
		self.key_listener = None
		self.focus_change_listener = None
		self.focusable = False
		self.focusable_in_touch_mode = False
		self.has_focus = False
		self._focus_command = None
		self.scroll_change_listener = None
		self.layout_change_listeners = []
		self.background_color = None
		self.background_set = False
		self.background_drawable = None
		self.minimum_width = 0
		self.minimum_height = 0
		self.pressed = False
		self._horizontal_fading_edge = False
		self._vertical_fading_edge = False
		self._fading_edge_length = 0
		self.alpha = 1.0
		self.scale_x = 1.0
		self.scale_y = 1.0
		self.translation_x = 0.0
		self.translation_y = 0.0
		self._dialog_builder = None
		self._ui_handler = None
		self._window_insets_listener = None
		self._legacy_animation = None

	def setVisibility(self, visibility):
		# A few exteraGram plugins use the legacy truthy value 1 for visible.
		# Normalize it while retaining Android's canonical 0/4/8 values.
		if visibility == 1:
			visibility = self.VISIBLE
		if visibility not in (self.VISIBLE, self.INVISIBLE, self.GONE):
			raise ValueError("Unknown Android view visibility")
		self.visibility = visibility
		self._changed(visibility=visibility)

	def getVisibility(self):
		return self.visibility

	def setHorizontalFadingEdgeEnabled(self, enabled):
		self._horizontal_fading_edge = bool(enabled)

	def isHorizontalFadingEdgeEnabled(self):
		return self._horizontal_fading_edge

	def setVerticalFadingEdgeEnabled(self, enabled):
		self._vertical_fading_edge = bool(enabled)

	def isVerticalFadingEdgeEnabled(self):
		return self._vertical_fading_edge

	def setFadingEdgeLength(self, length):
		self._fading_edge_length = _dimension(length)

	def getFadingEdgeLength(self):
		return self._fading_edge_length

	def getContext(self):
		return self.context

	def _get_ui_handler(self):
		if self._ui_handler is None:
			from android_telegram import _DesktopHandler
			self._ui_handler = _DesktopHandler()
		return self._ui_handler

	def post(self, runnable):
		return self._get_ui_handler().post(runnable)

	def postDelayed(self, runnable, delay_millis):
		return self._get_ui_handler().postDelayed(runnable, delay_millis)

	def removeCallbacks(self, runnable):
		if self._ui_handler is not None:
			return self._ui_handler.removeCallbacks(runnable)
		return False

	def setId(self, view_id):
		if isinstance(view_id, bool) or not isinstance(view_id, int):
			raise TypeError("Android view ID must be an integer")
		self.android_id = view_id

	def getId(self):
		return self.android_id

	def getParent(self):
		return self._parent

	def getRootView(self):
		root = self
		while root._parent is not None:
			root = root._parent
		return root

	def getRootWindowInsets(self):
		return WindowInsets()

	def setOnApplyWindowInsetsListener(self, listener):
		if listener is not None and not callable(
				getattr(listener, "onApplyWindowInsets", None)):
			raise TypeError("listener must implement onApplyWindowInsets")
		self._window_insets_listener = listener
		if listener is not None:
			listener.onApplyWindowInsets(self, self.getRootWindowInsets())

	def requestApplyInsets(self):
		if self._window_insets_listener is not None:
			return self._window_insets_listener.onApplyWindowInsets(
				self, self.getRootWindowInsets())
		return self.getRootWindowInsets()

	def startAnimation(self, animation):
		if not isinstance(animation, Animation):
			raise TypeError("startAnimation expects an Android Animation")
		self.clearAnimation()
		self._legacy_animation = animation
		animation._start(self)

	def clearAnimation(self):
		if self._legacy_animation is not None:
			self._legacy_animation.cancel()
			self._legacy_animation = None

	def findViewById(self, view_id):
		if isinstance(view_id, bool) or not isinstance(view_id, int):
			raise TypeError("Android view ID must be an integer")
		if self.android_id == view_id:
			return self
		if isinstance(self, ViewGroup):
			for child in self.children:
				found = child.findViewById(view_id)
				if found is not None:
					return found
		return None

	def setTag(self, *args):
		if len(args) == 1:
			self._tag = args[0]
		elif len(args) == 2:
			key, value = args
			if isinstance(key, bool) or not isinstance(key, int):
				raise TypeError("Android keyed tag ID must be an integer")
			if key == 0:
				raise ValueError("Android keyed tag ID must not be zero")
			self._keyed_tags[key] = value
		else:
			raise TypeError("setTag expects a value or a key and value")

	def getTag(self, *args):
		if not args:
			return self._tag
		if len(args) == 1:
			key = args[0]
			if isinstance(key, bool) or not isinstance(key, int):
				raise TypeError("Android keyed tag ID must be an integer")
			if key == 0:
				raise ValueError("Android keyed tag ID must not be zero")
			return self._keyed_tags.get(key)
		raise TypeError("getTag accepts at most one key")

	def findViewWithTag(self, tag):
		if self._tag is tag or self._tag == tag:
			return self
		if any(value is tag or value == tag
				for value in self._keyed_tags.values()):
			return self
		if isinstance(self, ViewGroup):
			for child in self.children:
				found = child.findViewWithTag(tag)
				if found is not None:
					return found
		return None

	def setContentDescription(self, description):
		if description is not None and not isinstance(description, str):
			raise TypeError("content description must be text or None")
		self.content_description = description
		self._changed(content_description=description)

	def getContentDescription(self):
		return self.content_description

	def setMinimumWidth(self, width):
		self.minimum_width = _dimension(width)
		self._changed(minimum_width=self.minimum_width)

	def setMinimumHeight(self, height):
		self.minimum_height = _dimension(height)
		self._changed(minimum_height=self.minimum_height)

	def setPressed(self, pressed):
		if type(pressed) is not bool:
			raise TypeError("pressed must be a boolean")
		self.pressed = pressed
		self._changed(pressed=pressed)

	def setStateListAnimator(self, animator):
		self.state_list_animator = animator

	def requestLayout(self):
		return None

	def setAlpha(self, alpha):
		self.alpha = _float_value(alpha, "alpha")
		self._changed(alpha=self.alpha)

	def setScaleX(self, scale):
		self.scale_x = _float_value(scale, "scaleX")
		self._changed(scale_x=self.scale_x)

	def setScaleY(self, scale):
		self.scale_y = _float_value(scale, "scaleY")
		self._changed(scale_y=self.scale_y)

	def setTranslationX(self, translation):
		self.translation_x = _float_value(translation, "translationX")
		self._changed(translation_x=self.translation_x)

	def setTranslationY(self, translation):
		self.translation_y = _float_value(translation, "translationY")
		self._changed(translation_y=self.translation_y)

	def setBackground(self, drawable):
		self.background_drawable = drawable
		self.background_color = None
		self.background_set = drawable is not None
		self._changed(background=self._drawable_descriptor(drawable),
			background_color=None, background_set=self.background_set)

	def animate(self):
		return _ViewPropertyAnimator(self)

	def setNestedScrollingEnabled(self, _enabled):
		return None

	@staticmethod
	def _drawable_descriptor(drawable):
		if drawable is None:
			return None
		result = {"type": drawable.__class__.__name__}
		if hasattr(drawable, "_tint") and drawable._tint is not None:
			result["tint"] = _color(drawable._tint)
		for key in ("shape", "color", "colors", "orientation", "stroke",
				"corner_radius", "corner_radii", "intrinsic_width",
				"intrinsic_height"):
			value = getattr(drawable, key, None)
			if value is not None:
				result[key] = list(value) if isinstance(value, tuple) else value
		if hasattr(drawable, "_color"):
			result["color"] = _color(drawable._color)
		if drawable.__class__.__name__ == "RippleDrawable":
			color = drawable.color
			colors = getattr(color, "colors", None)
			if colors:
				color = colors[-1]
			result["color"] = _color(color)
			result["content"] = View._drawable_descriptor(drawable.content)
			result["mask"] = View._drawable_descriptor(drawable.mask)
		elif drawable.__class__.__name__ == "LayerDrawable":
			result["layers"] = [View._drawable_descriptor(item)
				for item in drawable.layers]
			for key, values in (("insets", drawable.insets),
					("heights", drawable.heights), ("widths", drawable.widths),
					("gravities", drawable.gravities)):
				if values:
					result[key] = {str(index): value for index, value in values.items()}
		elif drawable.__class__.__name__ == "InsetDrawable":
			result["insets"] = list(drawable.insets)
			result["content"] = View._drawable_descriptor(drawable.drawable)
		elif drawable.__class__.__name__ == "StateListDrawable":
			result["states"] = [
				{"state_set": list(state_set),
				 "drawable": View._drawable_descriptor(content)}
				for state_set, content in drawable.states]
		return result

	def onMeasure(self, width_measure_spec, height_measure_spec):
		self.setMeasuredDimension(
			self.MeasureSpec.getSize(width_measure_spec),
			self.MeasureSpec.getSize(height_measure_spec))

	def setMeasuredDimension(self, width, height):
		self.measured_width = int(width)
		self.measured_height = int(height)

	def getMeasuredWidth(self):
		return getattr(self, "measured_width", 0)

	def getMeasuredHeight(self):
		return getattr(self, "measured_height", 0)

	def getWidth(self):
		return self.getMeasuredWidth()

	def getHeight(self):
		return self.getMeasuredHeight()

	def setEnabled(self, enabled):
		if type(enabled) is not bool:
			raise TypeError("enabled must be a boolean")
		self.enabled = enabled
		self._changed(enabled=enabled)

	def isEnabled(self):
		return self.enabled

	def setPadding(self, left, top, right, bottom):
		self.padding = [_dimension(value) for value in (left, top, right, bottom)]
		self._changed(padding=self.padding)

	def setBackgroundColor(self, color):
		self.background_color = _color(color)
		self.background_drawable = None
		self.background_set = True
		self._changed(background=None, background_color=self.background_color,
			background_set=True)

	def setLayoutParams(self, params):
		if not isinstance(params, _LayoutParams):
			raise TypeError("layout params must be ViewGroup.LayoutParams")
		self.layout_params = params
		self._changed(layout=self._layout())

	def getLayoutParams(self):
		return self.layout_params

	def setOnClickListener(self, listener):
		self.click_listener = _listener(listener, "onClick") if listener else None
		self.clickable = self.click_listener is not None
		self._changed(clickable=self.clickable)

	def setOnTouchListener(self, listener):
		self.touch_listener = (_listener(listener, "onTouch")
			if listener else None)
		self._changed(touch_listener=self.touch_listener is not None)

	def dispatchTouchEvent(self, event):
		if self.enabled and self.touch_listener:
			return bool(self.touch_listener(self, event))
		return False

	def setOnKeyListener(self, listener):
		self.key_listener = _listener(listener, "onKey") if listener else None
		self._changed(key_listener=self.key_listener is not None)

	def dispatchKeyEvent(self, event):
		if self.enabled and self.key_listener:
			return bool(self.key_listener(self, event.getKeyCode(), event))
		return False

	def setOnFocusChangeListener(self, listener):
		self.focus_change_listener = (_listener(listener, "onFocusChange")
			if listener else None)
		self._changed(focus_listener=self.focus_change_listener is not None)

	def setFocusable(self, focusable):
		if type(focusable) is not bool:
			raise TypeError("focusable must be a boolean")
		self.focusable = focusable
		self._changed(focusable=focusable)

	def isFocusable(self):
		return self.focusable

	def setFocusableInTouchMode(self, focusable):
		if type(focusable) is not bool:
			raise TypeError("focusable must be a boolean")
		self.focusable_in_touch_mode = focusable
		self.setFocusable(focusable or self.focusable)

	def isFocusableInTouchMode(self):
		return self.focusable_in_touch_mode

	def requestFocus(self, *_args):
		if not self.enabled or not self.focusable:
			return False
		self._focus_command = "focus"
		self._changed(focus_command=self._focus_command)
		return True

	def requestFocusFromTouch(self):
		return self.requestFocus()

	def clearFocus(self):
		self._focus_command = "clear"
		self._changed(focus_command=self._focus_command)

	def hasFocus(self):
		return self.has_focus

	def dispatchFocusChange(self, has_focus):
		if type(has_focus) is not bool:
			raise TypeError("focus state must be a boolean")
		self.has_focus = has_focus
		self._focus_command = None
		if self.enabled and self.focus_change_listener:
			self.focus_change_listener(self, has_focus)

	def setOnScrollChangeListener(self, listener):
		self.scroll_change_listener = _listener(listener, "onScrollChange")

	def addOnLayoutChangeListener(self, listener):
		callback = _listener(listener, "onLayoutChange")
		if callback is not None:
			self.layout_change_listeners.append((listener, callback))

	def removeOnLayoutChangeListener(self, listener):
		self.layout_change_listeners = [entry for entry in self.layout_change_listeners
			if entry[0] is not listener]

	def dispatchLayoutChange(self, left, top, right, bottom,
			old_left, old_top, old_right, old_bottom):
		self.measured_width = max(0, right - left)
		self.measured_height = max(0, bottom - top)
		for _listener_object, callback in tuple(self.layout_change_listeners):
			callback(self, left, top, right, bottom,
				old_left, old_top, old_right, old_bottom)

	def setOnLongClickListener(self, listener):
		self.long_click_listener = (_listener(listener, "onLongClick")
			if listener else None)

	def setClickable(self, clickable):
		if type(clickable) is not bool:
			raise TypeError("clickable must be a boolean")
		self.clickable = clickable

	def performClick(self):
		if self.enabled and self.click_listener:
			self.click_listener(self)
			return True
		return False

	def performLongClick(self):
		if self.enabled and self.long_click_listener:
			return bool(self.long_click_listener(self))
		return False

	def _layout(self):
		params = self.layout_params
		if params is None:
			return None
		return {"width": params.width, "height": params.height,
			"margins": list(params.margins),
			"weight": getattr(params, "weight", 0.0),
			"gravity": params.gravity}

	def _serialize_fields(self):
		return {"alpha": self.alpha, "scale_x": self.scale_x,
			"scale_y": self.scale_y, "translation_x": self.translation_x,
			"translation_y": self.translation_y,
			"content_description": self.content_description,
			"background": self._drawable_descriptor(self.background_drawable),
			"layout_listener": bool(self.layout_change_listeners),
			"touch_listener": self.touch_listener is not None,
			"key_listener": self.key_listener is not None,
			"focus_listener": self.focus_change_listener is not None,
			"focusable": self.focusable,
			"focusable_in_touch_mode": self.focusable_in_touch_mode,
			"has_focus": self.has_focus,
			"focus_command": self._focus_command}

	def serialize(self, builder=None, depth=0):
		if depth > 32:
			raise ValueError("Android dialog view nesting exceeds 32 levels")
		self._dialog_builder = builder
		result = {"id": self.view_id, "type": self._view_type,
			"visibility": self.visibility, "enabled": self.enabled,
			"padding": list(self.padding), "layout": self._layout(),
			"background_color": self.background_color,
			"background_set": self.background_set}
		result.update(self._serialize_fields())
		result["minimum_width"] = self.minimum_width
		result["minimum_height"] = self.minimum_height
		result["pressed"] = self.pressed
		return result

	def _changed(self, **values):
		if self._dialog_builder is not None:
			self._dialog_builder._view_changed(self, values)


class ViewGroup(View):
	_view_type = "frame_layout"
	LayoutParams = _LayoutParams

	def __init__(self, context=None):
		super().__init__(context)
		self.children = []

	def addView(self, child, params=None):
		if not isinstance(child, View):
			raise TypeError("addView expects an Android View")
		if len(self.children) >= 512:
			raise ValueError("Android dialog view has too many children")
		if child._parent is not None:
			raise ValueError("Android view already has a parent")
		ancestor = self
		while ancestor is not None:
			if ancestor is child:
				raise ValueError("Android view hierarchy cannot contain a cycle")
			ancestor = ancestor._parent
		index = None
		if isinstance(params, int) and not isinstance(params, bool):
			index = params
			params = None
		if params is not None:
			child.setLayoutParams(params)
		if index is None:
			self.children.append(child)
		else:
			if not 0 <= index <= len(self.children):
				raise IndexError("Android child index is out of range")
			self.children.insert(index, child)
		child._parent = self
		if self._dialog_builder is not None:
			child.serialize(self._dialog_builder, 1)
			self._changed(children=self._serialize_children())

	def getChildCount(self):
		return len(self.children)

	def getChildAt(self, index):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("Android child index must be an integer")
		return self.children[index] if 0 <= index < len(self.children) else None

	def indexOfChild(self, child):
		try:
			return self.children.index(child)
		except ValueError:
			return -1


	def removeView(self, child):
		if child not in self.children:
			return
		self.children.remove(child)
		child._parent = None
		self._changed(children=self._serialize_children())

	def removeViewAt(self, index):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("Android child index must be an integer")
		child = self.children.pop(index)
		child._parent = None
		self._changed(children=self._serialize_children())

	def bringChildToFront(self, child):
		index = self.indexOfChild(child)
		if index < 0:
			return
		self.children.append(self.children.pop(index))
		self._changed(children=self._serialize_children())

	def removeAllViews(self):
		for child in self.children:
			child._parent = None
		self.children.clear()
		self._changed(children=[])

	def _serialize_children(self):
		return [child.serialize(self._dialog_builder, 1)
			for child in self.children]

	def serialize(self, builder=None, depth=0):
		result = super().serialize(builder, depth)
		result["children"] = [child.serialize(builder, depth + 1)
			for child in self.children]
		return result


class _ViewPropertyAnimator:
	def __init__(self, view):
		self._view = view
		self._properties = {}
		self._duration = 300
		self._start_delay = 0
		self._interpolator = None
		self._listener = None
		self._update_listener = None
		self._start_action = None
		self._end_action = None
		self._running = None

	def alpha(self, value):
		self._properties["alpha"] = value
		return self

	def scaleX(self, value):
		self._properties["scale_x"] = value
		return self

	def scaleY(self, value):
		self._properties["scale_y"] = value
		return self

	def translationX(self, value):
		self._properties["translation_x"] = value
		return self

	def translationY(self, value):
		self._properties["translation_y"] = value
		return self

	def setDuration(self, duration):
		if isinstance(duration, bool) or not isinstance(duration, int) or duration < 0:
			raise ValueError("animation duration must be a non-negative integer")
		self._duration = duration
		return self

	def setInterpolator(self, interpolator):
		self._interpolator = interpolator
		return self

	def setStartDelay(self, delay):
		if isinstance(delay, bool) or not isinstance(delay, int) or delay < 0:
			raise ValueError("animation start delay must be a non-negative integer")
		self._start_delay = delay
		return self

	def setListener(self, listener):
		self._listener = listener
		return self

	def setUpdateListener(self, listener):
		self._update_listener = listener
		return self

	def withStartAction(self, action):
		self._start_action = action
		return self

	def withEndAction(self, action):
		self._end_action = action
		return self

	def start(self):
		from android_telegram import _DesktopAnimatorSet, _DesktopObjectAnimator
		properties = self._properties
		self._properties = {}
		animations = []
		for name, value in properties.items():
			property_name = {
				"alpha": "alpha", "scale_x": "scaleX", "scale_y": "scaleY",
				"translation_x": "translationX", "translation_y": "translationY",
			}[name]
			animations.append(_DesktopObjectAnimator(self._view, property_name,
				(getattr(self._view, name), _float_value(value, name))))
		group = _DesktopAnimatorSet().playTogether(*animations)
		group.setDuration(self._duration).setStartDelay(self._start_delay)
		if self._interpolator is not None:
			for animation in animations:
				animation.setInterpolator(self._interpolator)
		if self._update_listener is not None:
			for animation in animations:
				animation.addUpdateListener(self._update_listener)
		if self._listener is not None:
			group.addListener(self._listener)
		if self._start_action is not None:
			group.addListener(_ViewAnimatorActionListener(
				"onAnimationStart", self._start_action))
		if self._end_action is not None:
			group.addListener(_ViewAnimatorActionListener(
				"onAnimationEnd", self._end_action))
		self._running = group
		group.start()
		return self

	def cancel(self):
		if self._running is not None:
			self._running.cancel()
			self._running = None
		return self


class _ViewAnimatorActionListener:
	def __init__(self, event_name, action):
		self._event_name = event_name
		self._action = action

	def onAnimationStart(self, _animator):
		if self._event_name == "onAnimationStart":
			self._run()

	def onAnimationEnd(self, _animator):
		if self._event_name == "onAnimationEnd":
			self._run()

	def _run(self):
		action = self._action
		self._action = None
		if callable(action):
			action()
		else:
			run = getattr(action, "run", None)
			if callable(run):
				run()


def _float_value(value, name):
	if isinstance(value, bool) or not isinstance(value, (int, float)):
		raise TypeError(f"{name} must be numeric")
	return float(value)


class LinearLayout(ViewGroup):
	_view_type = "linear_layout"
	HORIZONTAL = 0
	VERTICAL = 1

	class LayoutParams(_LayoutParams):
		def __init__(self, width=_LayoutParams.WRAP_CONTENT,
				height=_LayoutParams.WRAP_CONTENT, weight=0):
			super().__init__(width, height)
			self.weight = float(weight)

	def __init__(self, context=None):
		super().__init__(context)
		self.orientation = self.VERTICAL
		self.gravity = Gravity.TOP | Gravity.START

	def setGravity(self, gravity):
		if isinstance(gravity, bool) or not isinstance(gravity, int):
			raise TypeError("gravity must be an Android gravity integer")
		self.gravity = gravity
		self._changed(gravity=gravity)

	def getGravity(self):
		return self.gravity

	def setOrientation(self, orientation):
		if orientation not in (self.HORIZONTAL, self.VERTICAL):
			raise ValueError("Unknown LinearLayout orientation")
		self.orientation = orientation
		self._changed(orientation=orientation)

	def getOrientation(self):
		return self.orientation

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "orientation": self.orientation,
			"gravity": self.gravity}


class FrameLayout(ViewGroup):
	class LayoutParams(_LayoutParams):
		pass


class ScrollView(FrameLayout):
	_view_type = "scroll_view"

	def __init__(self, context=None):
		super().__init__(context)
		self.fill_viewport = False
		self.scroll_x = 0
		self.scroll_y = 0

	def getScrollX(self):
		return self.scroll_x

	def getScrollY(self):
		return self.scroll_y

	def scrollTo(self, x, y):
		for name, value in (("scrollX", x), ("scrollY", y)):
			if isinstance(value, bool) or not isinstance(value, int):
				raise TypeError(f"{name} must be an integer")
		x, y = max(0, x), max(0, y)
		old_x, old_y = self.scroll_x, self.scroll_y
		self.dispatchScrollChange(x, y, old_x, old_y)

	def scrollBy(self, x, y):
		self.scrollTo(self.scroll_x + x, self.scroll_y + y)

	def smoothScrollTo(self, x, y):
		self.scrollTo(x, y)

	def smoothScrollBy(self, x, y):
		self.scrollBy(x, y)

	def dispatchScrollChange(self, x, y, old_x, old_y, width=None, height=None):
		self.scroll_x, self.scroll_y = x, y
		if width is not None:
			self.measured_width = width
		if height is not None:
			self.measured_height = height
		if (self.scroll_change_listener and
				(x != old_x or y != old_y)):
			self.scroll_change_listener(self, x, y, old_x, old_y)
		self._changed(scroll_x=x, scroll_y=y)

	def _serialize_fields(self):
		return {**super()._serialize_fields(),
			"scroll_x": self.scroll_x,
			"scroll_y": self.scroll_y,
			"scroll_listener": self.scroll_change_listener is not None}

	def setFillViewport(self, fill):
		self.fill_viewport = bool(fill)

	def setVerticalScrollBarEnabled(self, enabled):
		self.vertical_scrollbar_enabled = bool(enabled)

	def addView(self, child, params=None):
		if self.children:
			raise ValueError("ScrollView can contain only one direct child")
		super().addView(child, params)


class HorizontalScrollView(ScrollView):
	_view_type = "horizontal_scroll_view"

	def setHorizontalScrollBarEnabled(self, enabled):
		self.horizontal_scrollbar_enabled = bool(enabled)

	def setOverScrollMode(self, mode):
		self.over_scroll_mode = int(mode)

	def _serialize_fields(self):
		return {**super()._serialize_fields(),
			"fill_viewport": self.fill_viewport,
			"horizontal_scrollbar_enabled": getattr(
				self, "horizontal_scrollbar_enabled", True),
			"over_scroll_mode": getattr(self, "over_scroll_mode", 0)}


class ProgressBar(View):
	_view_type = "progress_bar"
	HORIZONTAL = 0
	VERTICAL = 1

	def __init__(self, context=None, *_args, **_kwargs):
		super().__init__(context)
		self.indeterminate = True
		self.maximum = 100
		self.progress = 0
		self.progress_tint = None
		self.indeterminate_tint = None

	def setIndeterminate(self, value):
		if type(value) is not bool:
			raise TypeError("indeterminate must be a boolean")
		self.indeterminate = value
		self._changed(indeterminate=value)

	def isIndeterminate(self):
		return self.indeterminate

	def setMax(self, maximum):
		if isinstance(maximum, bool) or not isinstance(maximum, int):
			raise TypeError("progress maximum must be an integer")
		if maximum < 0:
			raise ValueError("progress maximum must not be negative")
		self.maximum = maximum
		self.progress = min(self.progress, maximum)
		self._changed(maximum=maximum, progress=self.progress)

	def getMax(self):
		return self.maximum

	def setProgress(self, progress):
		if isinstance(progress, bool) or not isinstance(progress, int):
			raise TypeError("progress must be an integer")
		self.progress = min(self.maximum, max(0, progress))
		self._changed(progress=self.progress)

	def getProgress(self):
		return self.progress

	def incrementProgressBy(self, delta):
		if isinstance(delta, bool) or not isinstance(delta, int):
			raise TypeError("progress increment must be an integer")
		self.setProgress(self.progress + delta)

	def setProgressTintList(self, tint):
		self.progress_tint = _color(tint.colors[-1]) if getattr(tint, "colors", ()) else None
		self._changed(progress_tint=self.progress_tint)

	def setIndeterminateTintList(self, tint):
		self.indeterminate_tint = _color(tint.colors[-1]) if getattr(tint, "colors", ()) else None
		self._changed(indeterminate_tint=self.indeterminate_tint)

	def _serialize_fields(self):
		return {**super()._serialize_fields(),
			"indeterminate": self.indeterminate,
			"maximum": self.maximum,
			"progress": self.progress,
			"progress_tint": self.progress_tint,
			"indeterminate_tint": self.indeterminate_tint}


class SeekBar(ProgressBar):
	_view_type = "seek_bar"

	class OnSeekBarChangeListener:
		def onProgressChanged(self, seek_bar, progress, from_user):
			raise NotImplementedError

		def onStartTrackingTouch(self, seek_bar):
			raise NotImplementedError

		def onStopTrackingTouch(self, seek_bar):
			raise NotImplementedError

	def __init__(self, context=None, *_args, **_kwargs):
		super().__init__(context)
		self.indeterminate = False
		self.progress_listener = None
		self.progress_listener_object = None

	def setOnSeekBarChangeListener(self, listener):
		self.progress_listener = (_listener(listener, "onProgressChanged")
			if listener else None)
		self.progress_listener_object = listener

	def setProgress(self, progress):
		previous = self.progress
		super().setProgress(progress)
		if self.progress != previous and self.progress_listener:
			self.progress_listener(self, self.progress, False)

	def dispatchProgressChange(self, progress):
		previous = self.progress
		super().setProgress(progress)
		if self.progress != previous and self.progress_listener:
			self.progress_listener(self, self.progress, True)

	def dispatchTrackingStart(self):
		callback = getattr(self.progress_listener_object,
			"onStartTrackingTouch", None)
		if callable(callback):
			callback(self)

	def dispatchTrackingStop(self):
		callback = getattr(self.progress_listener_object,
			"onStopTrackingTouch", None)
		if callable(callback):
			callback(self)

	def _serialize_fields(self):
		return {**super()._serialize_fields(),
			"progress_listener": self.progress_listener is not None}


class VideoView(View):
	"""Stateful VideoView facade for plugin preview and lifecycle code."""
	_view_type = "video_view"

	def __init__(self, context=None):
		super().__init__(context)
		self.video_source = None
		self._playing = False
		self._position = 0
		self._duration = 0
		self._prepared_listener = None
		self._completion_listener = None

	def setVideoPath(self, path):
		self.video_source = str(path); self._position = 0; self._playing = False
		if self._prepared_listener is not None: self._prepared_listener.onPrepared(self)

	def setVideoURI(self, uri): self.setVideoPath(uri)
	def setOnPreparedListener(self, listener): self._prepared_listener = listener
	def setOnCompletionListener(self, listener): self._completion_listener = listener
	def setOnErrorListener(self, listener): self._error_listener = listener
	def start(self): self._playing = True
	def pause(self): self._playing = False
	def stopPlayback(self): self._playing = False; self._position = 0
	def suspend(self): self.pause()
	def resume(self): self.start()
	def isPlaying(self): return self._playing
	def seekTo(self, position): self._position = max(0, int(position))
	def getCurrentPosition(self): return self._position
	def getDuration(self): return self._duration
	def setMediaController(self, _controller): return None
	def setAudioFocusRequest(self, _request): return None

class BackupImageView(View):
	_view_type = "image_view"

	def __init__(self, context=None):
		super().__init__(context)
		self.round_radius = 0
		self.image_token = None
		self.avatar_label = None
		self.avatar_color = None

	def setRoundRadius(self, radius):
		if isinstance(radius, bool) or not isinstance(radius, int):
			raise TypeError("image round radius must be an integer")
		self.round_radius = max(0, radius)
		self._changed(round_radius=self.round_radius)

	def setImageToken(self, *token):
		self.image_token = tuple(token)
		self._changed(image_token=list(token))

	def setImage(self, location, *args):
		document = getattr(location, "document", None)
		self.setImageToken("document", getattr(document, "id", None))

	def setForUserOrChat(self, user_or_chat, avatar_drawable=None):
		"""Render the common Telegram avatar fallback as initials on Desktop."""
		name = " ".join(str(getattr(user_or_chat, field, "") or "")
			for field in ("first_name", "last_name")).strip()
		if not name:
			name = str(getattr(user_or_chat, "title", "") or "")
		if not name:
			name = str(getattr(user_or_chat, "username", "") or "?")
		self.avatar_label = "".join(part[0] for part in name.split()[:2]).upper()
		identity = getattr(user_or_chat, "id", None) or name
		palette = ("#5689c7", "#e17076", "#46a27b", "#b078c3",
			"#d18b45", "#489da5", "#777fc1", "#c25d93")
		self.avatar_color = palette[zlib.crc32(str(identity).encode("utf-8")) % len(palette)]
		self.setImageToken("user", identity)
		self._changed(avatar_label=self.avatar_label,
			avatar_color=self.avatar_color)

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "round_radius": self.round_radius,
			"image_token": list(self.image_token) if self.image_token else None,
			"avatar_label": self.avatar_label, "avatar_color": self.avatar_color}


class ImageView(View):
	"""Serializable Android image view used by plugin dialogs."""
	_view_type = "image_view"

	class ScaleType:
		MATRIX = 0
		FIT_XY = 1
		FIT_START = 2
		FIT_CENTER = 3
		FIT_END = 4
		CENTER = 5
		CENTER_CROP = 6
		CENTER_INSIDE = 7

	def __init__(self, context=None):
		super().__init__(context)
		self.drawable = None
		self.image_data = None
		self.scale_type = self.ScaleType.FIT_CENTER
		self.color_filter = None
		self.color_filter_mode = None

	def setImageDrawable(self, drawable):
		self.drawable = drawable
		lottie = callable(getattr(drawable,
			"_desktop_lottie_descriptor", None)) if drawable else False
		self.image_data = _bitmap_png_data(drawable) if drawable and not lottie else None
		set_callback = getattr(drawable, "setCallback", None)
		if callable(set_callback):
			set_callback(self)
		color_filter = getattr(drawable, "color_filter", None)
		if color_filter is not None:
			self.color_filter = color_filter
			self.color_filter_mode = getattr(drawable,
				"color_filter_mode", None)
		self._changed(image_drawable=_image_resource_descriptor(drawable),
			image_data=self.image_data, color_filter=self.color_filter,
			color_filter_mode=self.color_filter_mode)

	def invalidateDrawable(self, drawable):
		if drawable is not self.drawable:
			return
		self._changed(image_drawable=_image_resource_descriptor(drawable),
			image_data=self.image_data)

	def scheduleDrawable(self, *_args):
		return None

	def unscheduleDrawable(self, *_args):
		return None

	def setImageResource(self, resource):
		resource_id = int(resource)
		resource_name = getattr(resource, "resource_name", None)
		if not isinstance(resource_name, str):
			try:
				from android_telegram import _desktop_resource_name
				resource_name = _desktop_resource_name(resource_id)
			except ImportError:
				resource_name = None
		self.drawable = (("resource", resource_id, resource_name)
			if isinstance(resource_name, str) else ("resource", resource_id))
		self.image_data = None
		self._changed(image_drawable=_image_resource_descriptor(self.drawable),
			image_data=None)

	def setScaleType(self, scale_type):
		if scale_type not in vars(self.ScaleType).values():
			raise ValueError("Unknown ImageView scale type")
		self.scale_type = int(scale_type)
		self._changed(scale_type=self.scale_type)

	def setColorFilter(self, color, mode=None):
		if mode is not None and (isinstance(mode, bool) or not isinstance(mode, int)):
			raise TypeError("color filter mode must be an Android PorterDuff integer")
		if mode is not None and not 0 <= mode <= 17:
			raise ValueError("unsupported Android PorterDuff color filter mode")
		self.color_filter = _color(color)
		self.color_filter_mode = mode
		self._changed(color_filter=self.color_filter,
			color_filter_mode=self.color_filter_mode)

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "scale_type": self.scale_type,
			"image_data": self.image_data,
			"color_filter": self.color_filter,
			"color_filter_mode": self.color_filter_mode,
			"image_drawable": _image_resource_descriptor(self.drawable)}


class TextView(View):
	_view_type = "text_view"
	COMPLEX_UNIT_PX = 0
	COMPLEX_UNIT_DIP = 1
	COMPLEX_UNIT_SP = 2
	COMPLEX_UNIT_PT = 3
	COMPLEX_UNIT_IN = 4
	COMPLEX_UNIT_MM = 5

	class OnEditorActionListener:
		def onEditorAction(self, view, action_id, event):
			raise NotImplementedError

	def __init__(self, context=None):
		super().__init__(context)
		self.text = ""
		self.hint = ""
		self.text_color = None
		self.hint_color = None
		self.link_text_color = None
		self.text_size = 14.0
		self.text_size_unit = self.COMPLEX_UNIT_SP
		self.gravity = 0
		self.movement_method = None
		self.ellipsize = None
		self.line_spacing_extra = 0.0
		self.line_spacing_multiplier = 1.0
		self.clickable = False
		self.single_line = False
		self.include_font_padding = True
		self.typeface = None
		self._text_watchers = []
		self._editor_action_listener = None
		self.ime_options = 0

	def setText(self, text):
		previous = self.text
		updated = str(text)
		for watcher in tuple(self._text_watchers):
			callback = getattr(watcher, "beforeTextChanged", None)
			if callable(callback):
				callback(JavaText(previous), 0, len(previous), len(updated))
		self.text = updated
		for watcher in tuple(self._text_watchers):
			callback = getattr(watcher, "onTextChanged", None)
			if callable(callback):
				callback(JavaText(updated), 0, len(previous), len(updated))
		self._changed(text=self.text)
		for watcher in tuple(self._text_watchers):
			callback = getattr(watcher, "afterTextChanged", None)
			if callable(callback):
				callback(JavaText(updated))

	def addTextChangedListener(self, watcher):
		if not callable(getattr(watcher, "afterTextChanged", None)):
			raise TypeError("text watcher must implement afterTextChanged")
		self._text_watchers.append(watcher)

	def removeTextChangedListener(self, watcher):
		try:
			self._text_watchers.remove(watcher)
		except ValueError:
			pass

	def getText(self):
		return JavaText(self.text)

	def setOnEditorActionListener(self, listener):
		self._editor_action_listener = (_listener(listener, "onEditorAction")
			if listener else None)
		self._changed(editor_action_listener=listener is not None)

	def setImeOptions(self, options):
		if isinstance(options, bool) or not isinstance(options, int):
			raise TypeError("IME options must be an integer")
		self.ime_options = options
		self._changed(ime_options=options)

	def getImeOptions(self):
		return self.ime_options

	def dispatchEditorAction(self, action_id=None, event=None):
		if not self.enabled or self._editor_action_listener is None:
			return False
		if action_id is None:
			# QLineEdit submits with Return; Android single-line inputs normally
			# map that key to IME_ACTION_DONE unless an explicit action is set.
			action_id = self.ime_options & 0xFF
			if action_id == 0:
				action_id = 6
		return bool(self._editor_action_listener(self, action_id, event))

	def append(self, text):
		self.setText(self.text + str(text))

	def setHint(self, hint):
		self.hint = str(hint)
		self._changed(hint=self.hint)

	def getHint(self):
		return self.hint

	def setTextColor(self, color):
		self.text_color = _color(color)
		self._changed(text_color=self.text_color)

	def setHintTextColor(self, color):
		self.hint_color = _color(color)
		self._changed(hint_color=self.hint_color)

	def setLinkTextColor(self, color):
		self.link_text_color = _color(color)
		self._changed(link_text_color=self.link_text_color)

	def setTextSize(self, *args):
		if len(args) == 1:
			unit, value = self.COMPLEX_UNIT_SP, args[0]
		elif len(args) == 2:
			unit, value = args
		else:
			raise TypeError("setTextSize expects size or unit and size")
		if isinstance(unit, bool) or not isinstance(unit, int):
			raise TypeError("text size unit must be an Android TypedValue integer")
		if unit not in range(6):
			raise ValueError("unknown Android text size unit")
		if isinstance(value, bool) or not isinstance(value, (int, float)):
			raise TypeError("text size must be numeric")
		self.text_size = float(value)
		self.text_size_unit = unit
		self._changed(text_size=self.text_size,
			text_size_unit=self.text_size_unit)

	def setGravity(self, gravity):
		self.gravity = int(gravity)
		self._changed(gravity=self.gravity)

	def setSingleLine(self, single_line=True):
		if type(single_line) is not bool:
			raise TypeError("singleLine must be a boolean")
		self.single_line = single_line
		self._changed(single_line=single_line)

	def setIncludeFontPadding(self, include):
		if type(include) is not bool:
			raise TypeError("includeFontPadding must be a boolean")
		self.include_font_padding = include
		self._changed(include_font_padding=include)

	def setTypeface(self, typeface, style=None):
		self.typeface = (typeface, style) if style is not None else typeface
		self._changed(typeface=self.typeface)

	def setMovementMethod(self, method):
		self.movement_method = method
		self._changed(links_enabled=method is not None)

	def setEllipsize(self, where):
		self.ellipsize = where
		self._changed(ellipsize=where)

	def setLineSpacing(self, add, multiplier):
		if (isinstance(add, bool) or not isinstance(add, (int, float))
				or isinstance(multiplier, bool)
				or not isinstance(multiplier, (int, float))):
			raise TypeError("line spacing values must be numeric")
		self.line_spacing_extra = float(add)
		self.line_spacing_multiplier = float(multiplier)
		self._changed(line_spacing_extra=self.line_spacing_extra,
			line_spacing_multiplier=self.line_spacing_multiplier)

	def setTextIsSelectable(self, selectable):
		self.setClickable(bool(selectable))

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "text": self.text, "hint": self.hint,
			"text_color": self.text_color, "hint_color": self.hint_color,
			"link_text_color": self.link_text_color,
			"links_enabled": self.movement_method is not None,
			"line_spacing_extra": self.line_spacing_extra,
			"line_spacing_multiplier": self.line_spacing_multiplier,
			"text_size": self.text_size,
			"text_size_unit": self.text_size_unit, "gravity": self.gravity,
			"typeface": self.typeface,
			"clickable": self.clickable, "single_line": self.single_line,
			"include_font_padding": self.include_font_padding,
			"editor_action_listener": self._editor_action_listener is not None,
			"ime_options": self.ime_options}


class EditText(TextView):
	_view_type = "edit_text"

	def __init__(self, context=None):
		super().__init__(context)
		self.input_type = 0
		self.single_line = False
		self.setFocusable(True)

	def setInputType(self, input_type):
		self.input_type = int(input_type)
		self._changed(input_type=self.input_type)

	def getInputType(self):
		return self.input_type

	def setSingleLine(self, single_line=True):
		self.single_line = bool(single_line)
		self._changed(single_line=self.single_line)

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "input_type": self.input_type,
			"single_line": self.single_line}


class CompoundButton(TextView):
	_view_type = "check_box"

	class OnCheckedChangeListener:
		def onCheckedChanged(self, button, checked):
			raise NotImplementedError

	def __init__(self, context=None):
		super().__init__(context)
		self.checked = False
		self.checked_listener = None
		self.button_tint = None
		self.setFocusable(True)

	def setChecked(self, checked):
		if type(checked) is not bool:
			raise TypeError("checked must be a boolean")
		changed = checked != self.checked
		self.checked = checked
		self._changed(checked=checked)
		if changed and self.checked_listener:
			self.checked_listener(self, checked)

	def isChecked(self):
		return self.checked

	def toggle(self):
		self.setChecked(not self.checked)

	def setOnCheckedChangeListener(self, listener):
		self.checked_listener = (_listener(listener, "onCheckedChanged")
			if listener else None)

	def setButtonTintList(self, tint):
		self.button_tint = tint

	def _serialize_fields(self):
		button_tint = None
		if isinstance(self.button_tint, ColorStateList):
			button_tint = {"states": [list(state) for state in self.button_tint.states],
				"colors": list(self.button_tint.colors)}
		return {**super()._serialize_fields(), "checked": self.checked,
			"button_tint": button_tint}


class CheckBox(CompoundButton):
	pass


class CheckBox2(CheckBox):
	"""Telegram's themed checkbox surface used by exteraGram settings."""
	_view_type = "check_box"

	def __init__(self, context=None, size=21, resource_provider=None):
		super().__init__(context)
		self.size = int(size) if isinstance(size, (int, float)) else 21
		self.resource_provider = resource_provider
		self.colors = ()
		self.draw_unchecked = False
		self.background_arc = None

	def setChecked(self, checked, animated=None):
		return super().setChecked(checked)

	def setColor(self, *colors):
		self.colors = tuple(colors)
		self._changed(colors=list(self.colors))

	def setDrawUnchecked(self, value):
		self.draw_unchecked = bool(value)
		self._changed(draw_unchecked=self.draw_unchecked)

	def setDrawBackgroundAsArc(self, radius):
		self.background_arc = radius
		self._changed(background_arc=radius)

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "size": self.size,
			"colors": list(self.colors), "draw_unchecked": self.draw_unchecked,
			"background_arc": self.background_arc}


class RadioButton(CompoundButton):
	_view_type = "radio_button"


class Switch(CompoundButton):
	_view_type = "switch"
	def setTextOn(self, text): self.text_on = None if text is None else str(text)
	def setTextOff(self, text): self.text_off = None if text is None else str(text)
	def getTextOn(self): return getattr(self, "text_on", None)
	def getTextOff(self): return getattr(self, "text_off", None)


class ImageButton(ImageView):
	_view_type = "image_button"


class Space(View):
	_view_type = "space"


class TextCheckCell(LinearLayout):
	"""Serializable checkbox row matching Telegram's common TextCheckCell API."""
	_view_type = "linear_layout"

	def __init__(self, context=None, *_args, **_kwargs):
		super().__init__(context)
		self.setOrientation(LinearLayout.HORIZONTAL)
		self.setGravity(Gravity.CENTER_VERTICAL)
		self.textView = TextView(context)
		self.textView.setSingleLine(True)
		self.textView.setGravity(Gravity.CENTER_VERTICAL)
		self.valueTextView = TextView(context)
		self.valueTextView.setSingleLine(True)
		self.valueTextView.setVisibility(View.GONE)
		self.checkBox = CheckBox(context)
		self.addView(self.textView, LinearLayout.LayoutParams(
			_LayoutParams.MATCH_PARENT, _LayoutParams.MATCH_PARENT, 1))
		self.addView(self.valueTextView, LinearLayout.LayoutParams(
			_LayoutParams.WRAP_CONTENT, _LayoutParams.MATCH_PARENT))
		self.addView(self.checkBox, LinearLayout.LayoutParams(
			_LayoutParams.WRAP_CONTENT, _LayoutParams.MATCH_PARENT))
		self.needDivider = False
		self.isMultiline = False

	def setTextAndCheck(self, text, checked, divider):
		if type(checked) is not bool or type(divider) is not bool:
			raise TypeError("checked and divider must be booleans")
		self.textView.setText(text)
		self.textView.setSingleLine(True)
		self.valueTextView.setVisibility(View.GONE)
		self.checkBox.setVisibility(View.VISIBLE)
		self.checkBox.setChecked(checked)
		self.needDivider = divider
		self.isMultiline = False
		self._changed(divider=divider)

	def setTextAndValueAndCheck(self, text, value, checked, multiline, divider):
		if type(multiline) is not bool:
			raise TypeError("multiline must be a boolean")
		self.setTextAndCheck(text, checked, divider)
		self.valueTextView.setText("" if value is None else value)
		self.valueTextView.setVisibility(
			View.VISIBLE if value is not None else View.GONE)
		self.textView.setSingleLine(not multiline)
		self.isMultiline = multiline

	def setTextAndValue(self, text, value, *args):
		if len(args) == 1:
			multiline, divider = False, args[0]
		elif len(args) == 2:
			multiline, divider = args
		else:
			raise TypeError("setTextAndValue expects text, value, divider or multiline, divider")
		if type(multiline) is not bool:
			raise TypeError("multiline must be a boolean")
		self.textView.setText(text)
		self.valueTextView.setText("" if value is None else value)
		self.valueTextView.setVisibility(
			View.VISIBLE if value is not None else View.GONE)
		self.checkBox.setVisibility(View.GONE)
		self.textView.setSingleLine(not multiline)
		self.valueTextView.setSingleLine(not multiline)
		self.isMultiline = multiline
		self.setDivider(divider)

	def setDivider(self, divider):
		if type(divider) is not bool:
			raise TypeError("divider must be a boolean")
		self.needDivider = divider
		self._changed(divider=divider)

	def setChecked(self, checked):
		self.checkBox.setChecked(checked)

	def isChecked(self):
		return self.checkBox.isChecked()

	def getText(self):
		return self.textView.getText()

	def getTextView(self):
		return self.textView

	def getValueTextView(self):
		return self.valueTextView

	def getCheckBox(self):
		return self.checkBox

	def setEnabled(self, enabled, animators=None):
		super().setEnabled(enabled)
		for child in (self.textView, self.valueTextView, self.checkBox):
			child.setEnabled(enabled)
			child.setAlpha(1.0 if enabled else 0.5)

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "divider": self.needDivider}


class TextSettingsCell(LinearLayout):
	"""Serializable text/value row matching Telegram's common settings cell API."""
	_view_type = "linear_layout"

	def __init__(self, context=None, *_args, **_kwargs):
		super().__init__(context)
		self.setOrientation(LinearLayout.HORIZONTAL)
		self.setGravity(Gravity.CENTER_VERTICAL)
		self.textView = TextView(context)
		self.textView.setSingleLine(True)
		self.textView.setGravity(Gravity.CENTER_VERTICAL)
		self.valueTextView = TextView(context)
		self.valueTextView.setSingleLine(True)
		self.valueTextView.setVisibility(View.GONE)
		self.imageView = ImageView(context)
		self.imageView.setVisibility(View.GONE)
		self.valueImageView = ImageView(context)
		self.valueImageView.setVisibility(View.GONE)
		self.canDisable = False
		self.addView(self.imageView, LinearLayout.LayoutParams(
			_LayoutParams.WRAP_CONTENT, _LayoutParams.MATCH_PARENT))
		self.addView(self.textView, LinearLayout.LayoutParams(
			_LayoutParams.MATCH_PARENT, _LayoutParams.MATCH_PARENT, 1))
		self.addView(self.valueTextView, LinearLayout.LayoutParams(
			_LayoutParams.WRAP_CONTENT, _LayoutParams.MATCH_PARENT))
		self.addView(self.valueImageView, LinearLayout.LayoutParams(
			_LayoutParams.WRAP_CONTENT, _LayoutParams.MATCH_PARENT))
		self.needDivider = False

	def setText(self, text, divider=False):
		if type(divider) is not bool:
			raise TypeError("divider must be a boolean")
		self.textView.setText(text)
		self.valueTextView.setVisibility(View.GONE)
		self.imageView.setVisibility(View.GONE)
		self.valueImageView.setVisibility(View.GONE)
		self.needDivider = divider
		self._changed(divider=divider)

	def setTextAndValue(self, text, value, *args):
		if len(args) == 1:
			animated, divider = False, args[0]
		elif len(args) == 2:
			animated, divider = args
		else:
			raise TypeError("setTextAndValue expects text, value, divider or animated, divider")
		if type(animated) is not bool or type(divider) is not bool:
			raise TypeError("animated and divider must be booleans")
		self.textView.setText(text)
		self.valueTextView.setText("" if value is None else value)
		self.valueTextView.setVisibility(
			View.VISIBLE if value is not None else View.GONE)
		self.imageView.setVisibility(View.GONE)
		self.valueImageView.setVisibility(View.GONE)
		self.needDivider = divider
		self._changed(divider=divider)

	def setTextAndIcon(self, text, resource_id, divider):
		if type(divider) is not bool:
			raise TypeError("divider must be a boolean")
		self.textView.setText(text)
		self.valueTextView.setVisibility(View.GONE)
		if resource_id:
			self.valueImageView.setImageResource(resource_id)
			self.valueImageView.setVisibility(View.VISIBLE)
		else:
			self.valueImageView.setVisibility(View.GONE)
		self.needDivider = divider
		self._changed(divider=divider)

	def setDivider(self, divider):
		if type(divider) is not bool:
			raise TypeError("divider must be a boolean")
		self.needDivider = divider
		self._changed(divider=divider)

	def setTextColor(self, color):
		self.textView.setTextColor(color)

	def setTextValueColor(self, color):
		self.valueTextView.setTextColor(color)

	def setIcon(self, resource_id):
		if resource_id:
			self.imageView.setImageResource(resource_id)
			self.imageView.setVisibility(View.VISIBLE)
		else:
			self.imageView.setVisibility(View.GONE)

	def setColorfulIcon(self, resource_id, color):
		self.setIcon(resource_id)
		if resource_id:
			self.imageView.setBackgroundColor(color)

	def setCanDisable(self, value):
		if type(value) is not bool:
			raise TypeError("canDisable must be a boolean")
		self.canDisable = value

	def setValue(self, value, animated=False):
		if type(animated) is not bool:
			raise TypeError("animated must be a boolean")
		self.valueTextView.setText("" if value is None else value)
		self.valueTextView.setVisibility(
			View.VISIBLE if value is not None else View.GONE)

	def getTextView(self):
		return self.textView

	def getValueTextView(self):
		return self.valueTextView

	def setEnabled(self, enabled, animators=None):
		super().setEnabled(enabled)
		for child in (self.textView, self.valueTextView, self.imageView,
				self.valueImageView):
			child.setEnabled(enabled)
			child.setAlpha(1.0 if enabled or not self.canDisable else 0.5)

	def _serialize_fields(self):
		return {**super()._serialize_fields(), "divider": self.needDivider}


class Button(TextView):
	_view_type = "button"

	def __init__(self, context=None):
		super().__init__(context)
		self.clickable = True
		self.setFocusable(True)


class _DataSetObservable:
	def _data_set_observers(self):
		observers = getattr(self, "_observers", None)
		if observers is None:
			observers = []
			self._observers = observers
		return observers

	def registerDataSetObserver(self, observer):
		observers = self._data_set_observers()
		if observer not in observers: observers.append(observer)

	def unregisterDataSetObserver(self, observer):
		observers = self._data_set_observers()
		if observer in observers: observers.remove(observer)

	def notifyDataSetChanged(self):
		for observer in tuple(self._data_set_observers()):
			callback = getattr(observer, "onChanged", None)
			if callable(callback): callback()

	def notifyDataSetInvalidated(self):
		for observer in tuple(self._data_set_observers()):
			callback = getattr(observer, "onInvalidated", None)
			if callable(callback): callback()


class AdapterView(ViewGroup):
	class OnItemClickListener:
		def onItemClick(self, parent, view, position, item_id):
			raise NotImplementedError

	def __init__(self, context=None):
		super().__init__(context)
		self.adapter = None
		self.item_click_listener = None
		self.selected_position = -1
		self._adapter_observer = self._DataSetObserver(self)

	class _DataSetObserver:
		def __init__(self, owner): self.owner = owner
		def onChanged(self): self.owner._refresh_items()
		def onInvalidated(self): self.owner._clear_items()

	def setAdapter(self, adapter):
		if self.adapter is adapter: return None
		if self.adapter is not None:
			unregister = getattr(self.adapter, "unregisterDataSetObserver", None)
			if callable(unregister): unregister(self._adapter_observer)
			self._clear_items()
		self.adapter = adapter
		if adapter is not None:
			register = getattr(adapter, "registerDataSetObserver", None)
			if callable(register): register(self._adapter_observer)
			self._refresh_items()
		return None

	def _clear_items(self):
		self.removeAllViews()
		self.selected_position = -1

	def _refresh_items(self):
		if self.adapter is None:
			self._clear_items()
			return
		count = int(self.adapter.getCount())
		if count < 0 or count > 512:
			raise ValueError("AdapterView item count must be between 0 and 512")
		old_children = list(self.children)
		self.removeAllViews()
		for position in range(count):
			convert_view = old_children[position] if position < len(old_children) else None
			view = self.adapter.getView(position, convert_view, self)
			if not isinstance(view, View):
				raise TypeError("AdapterView adapter getView must return an Android View")
			self.addView(view)
		if self.selected_position >= count:
			self.selected_position = -1

	def getAdapter(self): return self.adapter

	def setOnItemClickListener(self, listener):
		self.item_click_listener = listener

	def getSelectedItemPosition(self): return self.selected_position

	def performItemClick(self, view=None, position=0, item_id=None):
		if self.adapter is None or position < 0 or position >= self.adapter.getCount():
			return False
		self.selected_position = int(position)
		if view is None and position < len(self.children):
			view = self.children[position]
		if item_id is None:
			get_item_id = getattr(self.adapter, "getItemId", None)
			item_id = get_item_id(position) if callable(get_item_id) else position
		callback = getattr(self.item_click_listener, "onItemClick", None)
		if callable(callback): callback(self, view, position, item_id)
		return True


class ArrayAdapter(_DataSetObservable):
	def __init__(self, context, resource=0, objects=None):
		self.context = context
		self.resource = resource
		self.items = list(objects or [])

	@classmethod
	def createFromResource(cls, context, resource, text_view_resource_id):
		if context is None or not callable(getattr(context, "getResources", None)):
			raise TypeError("ArrayAdapter.createFromResource requires a Context")
		items = context.getResources().getStringArray(resource)
		adapter = cls(context, text_view_resource_id, items)
		adapter.array_resource = resource
		return adapter

	def getCount(self): return len(self.items)
	def getItem(self, position): return self.items[position]
	def getItemId(self, position): return int(position)
	def getView(self, position, convert_view=None, parent=None):
		view = convert_view if isinstance(convert_view, TextView) else TextView(
			getattr(parent, "context", self.context))
		view.setText(self.getItem(position))
		return view
	def getDropDownView(self, position, convert_view=None, parent=None):
		return self.getView(position, convert_view, parent)
	def getPosition(self, item):
		try: return self.items.index(item)
		except ValueError: return -1
	def add(self, item):
		self.items.append(item)
		self.notifyDataSetChanged()
	def insert(self, item, position):
		self.items.insert(int(position), item)
		self.notifyDataSetChanged()
	def remove(self, item):
		try: self.items.remove(item)
		except ValueError: return
		self.notifyDataSetChanged()
	def addAll(self, values):
		self.items.extend(values)
		self.notifyDataSetChanged()
	def clear(self):
		self.items.clear()
		self.notifyDataSetChanged()



class BaseAdapter(_DataSetObservable):
	def getCount(self): return 0
	def getItem(self, position): raise IndexError(position)
	def getItemId(self, position): return int(position)
	def getView(self, position, convert_view=None, parent=None): raise NotImplementedError
	def getDropDownView(self, position, convert_view=None, parent=None):
		return self.getView(position, convert_view, parent)


class PopupWindow:
	INPUT_METHOD_NOT_NEEDED = 1
	MATCH_PARENT = -1
	WRAP_CONTENT = -2
	def __init__(self, content_view=None, width=WRAP_CONTENT, height=WRAP_CONTENT, focusable=False):
		self.content_view = content_view; self.width = int(width); self.height = int(height)
		self.focusable = bool(focusable); self._showing = False; self._outside_touchable = False
	def setContentView(self, view): self.content_view = view
	def getContentView(self): return self.content_view
	def setWidth(self, width): self.width = int(width)
	def setHeight(self, height): self.height = int(height)
	def setFocusable(self, focusable): self.focusable = bool(focusable)
	def setOutsideTouchable(self, value): self._outside_touchable = bool(value)
	def showAtLocation(self, *_args): self._showing = True
	def showAsDropDown(self, *_args): self._showing = True
	def dismiss(self): self._showing = False
	def isShowing(self): return self._showing


class RecyclerView(ViewGroup):
	class Adapter:
		@classmethod
		def getClass(cls):
			from android_telegram import _JavaClassReflection
			return _JavaClassReflection(cls)
		def __init__(self): self._observers = []
		def _get_observers(self):
			# Java adapter subclasses generally inherit an empty constructor.
			# Keep that pattern working even when a Python plugin omits super().
			observers = getattr(self, "_observers", None)
			if observers is None:
				observers = []
				self._observers = observers
			return observers
		def getItemCount(self): return 0
		def getItemViewType(self, _position): return 0
		def onCreateViewHolder(self, _parent, _view_type): raise NotImplementedError
		def onBindViewHolder(self, _holder, _position): raise NotImplementedError
		def registerAdapterDataObserver(self, observer):
			observers = self._get_observers()
			if observer not in observers: observers.append(observer)
		def unregisterAdapterDataObserver(self, observer):
			observers = self._get_observers()
			if observer in observers: observers.remove(observer)
		def _notify(self, method, *args):
			for observer in tuple(self._get_observers()):
				callback = getattr(observer, method, None)
				if callable(callback): callback(*args)
		def notifyDataSetChanged(self): self._notify('onChanged')
		def notifyItemChanged(self, position, payload=None): self.notifyItemRangeChanged(position, 1, payload)
		def notifyItemInserted(self, position): self._notify('onItemRangeInserted', int(position), 1)
		def notifyItemRemoved(self, position): self._notify('onItemRangeRemoved', int(position), 1)
		def notifyItemMoved(self, source, target): self._notify('onItemRangeMoved', int(source), int(target), 1)
		def notifyItemRangeChanged(self, position, count, payload=None):
			self._notify('onItemRangeChanged', int(position), int(count), payload)
		def notifyItemRangeInserted(self, position, count):
			self._notify('onItemRangeInserted', int(position), int(count))
		def notifyItemRangeRemoved(self, position, count):
			self._notify('onItemRangeRemoved', int(position), int(count))
		def notifyItemRangeMoved(self, source, target, count):
			self._notify('onItemRangeMoved', int(source), int(target), int(count))
	class AdapterDataObserver:
		def onChanged(self): pass
		def onItemRangeChanged(self, _position, _count, _payload=None): pass
		def onItemRangeInserted(self, _position, _count): pass
		def onItemRangeRemoved(self, _position, _count): pass
		def onItemRangeMoved(self, _source, _target, _count): pass
	class ViewHolder:
		def __init__(self, item_view): self.itemView = item_view
	class LayoutManager:
		def __init__(self, context=None): self.context = context
	class LinearLayoutManager(LayoutManager):
		HORIZONTAL = 0
		VERTICAL = 1
		def __init__(self, context=None, orientation=VERTICAL, reverse_layout=False):
			super().__init__(context); self.orientation = int(orientation); self.reverse_layout = bool(reverse_layout)
	def __init__(self, context=None):
		super().__init__(context); self.adapter = None; self.layout_manager = None
		self._adapter_observer = self._AdapterObserver(self)
	class _AdapterObserver(AdapterDataObserver):
		def __init__(self, owner): self.owner = owner
		def onChanged(self): self.owner._refresh_children()
		def onItemRangeChanged(self, position, count, _payload=None): self.owner._refresh_range(position, count)
		def onItemRangeInserted(self, _position, _count): self.owner._refresh_children()
		def onItemRangeRemoved(self, _position, _count): self.owner._refresh_children()
		def onItemRangeMoved(self, _source, _target, _count): self.owner._refresh_children()
	def setAdapter(self, adapter):
		if self.adapter is adapter: return
		if self.adapter is not None:
			self.adapter.unregisterAdapterDataObserver(self._adapter_observer)
			self.removeAllViews()
		self.adapter = adapter
		if adapter is not None:
			adapter.registerAdapterDataObserver(self._adapter_observer)
			self._refresh_children()
	def _item_count(self):
		count = int(self.adapter.getItemCount()) if self.adapter else 0
		if count < 0 or count > 512: raise ValueError('RecyclerView item count must be between 0 and 512')
		return count
	def _refresh_children(self):
		self.removeAllViews()
		if self.adapter is None: return
		for position in range(self._item_count()):
			holder = self.adapter.onCreateViewHolder(self, self.adapter.getItemViewType(position))
			if not isinstance(holder, self.ViewHolder): raise TypeError('onCreateViewHolder must return RecyclerView.ViewHolder')
			self.adapter.onBindViewHolder(holder, position)
			holder.itemView._recycler_view_holder = holder
			self.addView(holder.itemView)
	def _refresh_range(self, position, count):
		if position < 0 or count < 0 or position + count > len(self.children):
			self._refresh_children(); return
		for index in range(position, position + count):
			holder = self.children[index]._recycler_view_holder
			self.adapter.onBindViewHolder(holder, index)
	def getAdapter(self): return self.adapter
	def setLayoutManager(self, manager): self.layout_manager = manager
	def getLayoutManager(self): return self.layout_manager
	def scrollToPosition(self, position): self._scroll_position = int(position)
	def smoothScrollToPosition(self, _state, position): self.scrollToPosition(position)
	def getChildAdapterPosition(self, child):
		return self.children.index(child) if child in self.children else -1
class ListView(AdapterView):
	_view_type = "list_view"
	CHOICE_MODE_NONE = 0
	CHOICE_MODE_SINGLE = 1
	CHOICE_MODE_MULTIPLE = 2
	def setChoiceMode(self, mode): self.choice_mode = int(mode)
	def setSelection(self, position): self.selected_position = int(position)


class Spinner(AdapterView):
	_view_type = "spinner"
	MODE_DIALOG = 0
	MODE_DROPDOWN = 1
	def setSelection(self, position, animate=False):
		self.selected_position = int(position)
		return None


class ColorStateList:
	def __init__(self, states, colors):
		if len(states) != len(colors):
			raise ValueError("states and colors must have the same length")
		self.states = tuple(tuple(state) for state in states)
		self.colors = tuple(_color(color) for color in colors)

	@classmethod
	def valueOf(cls, color):
		return cls([()], [color])


class Toast:
	LENGTH_SHORT = 0
	LENGTH_LONG = 1

	def __init__(self, text, duration=LENGTH_SHORT):
		self.text = str(text)
		self.duration = duration

	@classmethod
	def makeText(cls, context, text, duration):
		if duration not in (cls.LENGTH_SHORT, cls.LENGTH_LONG):
			raise ValueError("Unknown Toast duration")
		return cls(text, duration)

	def show(self):
		from desktop_effects import emit_effect
		duration = 3500 if self.duration == self.LENGTH_LONG else 2000
		emit_effect({"type": "bulletin", "text": self.text,
			"duration": duration})


def _color(value):
	if isinstance(value, bool) or not isinstance(value, int):
		raise TypeError("Android color must be an integer")
	return value & 0xFFFFFFFF
