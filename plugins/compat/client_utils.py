"""Desktop equivalents for exteraGram's portable client utility surface."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from functools import partial
from itertools import count
import math
import sys
from base64 import b64decode, b64encode
from threading import Lock, Timer, local
from time import monotonic, time as wall_time
from types import SimpleNamespace

STAGE_QUEUE = "stageQueue"
GLOBAL_QUEUE = "globalQueue"
CACHE_CLEAR_QUEUE = "cacheClearQueue"
SEARCH_QUEUE = "searchQueue"
PHONE_BOOK_QUEUE = "phoneBookQueue"
THEME_QUEUE = "themeQueue"
EXTERNAL_NETWORK_QUEUE = "externalNetworkQueue"
PLUGINS_QUEUE = "pluginsQueue"

_account = ContextVar("ayugram_plugin_account", default=None)
_peer_context = ContextVar("ayugram_plugin_peer_context", default=None)
_selected_account = None
_account_contexts = {}
_queues: dict[str, "_DesktopDispatchQueue"] = {}
_request_ids = count(1)
_request_lock = Lock()
_request_callbacks = {}


class NotificationCenterDelegate:
	"""Python base matching Telegram's NotificationCenter callback interface."""

	def didReceivedNotification(self, id, account, args):
		pass

	def didReceiveNotification(self, id, account, args):
		return self.didReceivedNotification(id, account, args)


@contextmanager
def account_scope(account):
	token = _account.set(account)
	try:
		yield
	finally:
		_account.reset(token)


def get_hook_account():
	return _account.get()


def set_default_account(account):
	"""Update the active AyuGram account visible outside scoped callbacks."""
	global _selected_account
	if account is not None and (isinstance(account, bool)
			or not isinstance(account, int) or account < 0):
		raise ValueError("selected account must be a non-negative integer or None")
	_selected_account = account
	android_telegram = sys.modules.get("android_telegram")
	if android_telegram is not None:
		android_telegram.UserConfig.selectedAccount = (
			-1 if account is None else account)
	return account


def get_selected_account():
	account = get_hook_account()
	if account is None:
		account = _selected_account
	if account is None:
		raise RuntimeError("No Telegram account is available in this plugin callback")
	return account


def log(*values):
	"""Legacy logging alias used by older exteraGram plugins."""
	from android_utils import log as android_log
	return android_log(*values)


def _resolve_account(account):
	if account is not None:
		return account
	account = get_hook_account()
	return _selected_account if account is None else account


def _validate_account(account):
	if isinstance(account, bool) or not isinstance(account, int) or account < 0:
		raise ValueError("Telegram account must be a non-negative integer")
	return account


@contextmanager
def peer_scope(context, account=None):
	if isinstance(context, dict):
		context = dict(context)
		if account is not None:
			context["_ayu_account"] = _validate_account(account)
	token = _peer_context.set(context if isinstance(context, dict) else None)
	try:
		yield
	finally:
		_peer_context.reset(token)


def get_peer_context():
	return _peer_context.get() or {}


def set_account_context(account, context):
	_validate_account(account)
	if not isinstance(context, dict):
		raise TypeError("Telegram account context must be a dictionary")
	stored = dict(context)
	if isinstance(stored.get("server_time"), (int, float)) and not isinstance(
			stored.get("server_time"), bool):
		stored["server_time_monotonic"] = monotonic()
		stored["server_time_wall"] = wall_time()
	_account_contexts[account] = stored
	return True


def set_media_playback_context(account, playback):
	"""Refresh only the media snapshot without replacing account data."""
	account = _validate_account(account)
	if not isinstance(playback, dict):
		raise TypeError("media playback context must be a dictionary")
	stored = dict(_account_contexts.get(account, {}))
	if playback:
		stored["media_playback"] = dict(playback)
	else:
		stored.pop("media_playback", None)
	_account_contexts[account] = stored
	return True


def get_account_context(account):
	_validate_account(account)
	return _account_contexts.get(account, {})


class _DesktopDispatchQueue:
	"""Serial queue facade compatible with Telegram's DispatchQueue calls."""

	def __init__(self, queue_name):
		self._name = queue_name
		self._executor = ThreadPoolExecutor(
			max_workers=1, thread_name_prefix="AyuPlugin-" + queue_name)
		self._lock = Lock()
		self._pending = {}
		self._thread_state = local()

	def _run(self, callback, *args, **kwargs):
		previous = getattr(self._thread_state, "active", False)
		self._thread_state.active = True
		try:
			return callback(*args, **kwargs)
		finally:
			self._thread_state.active = previous

	def submit(self, callback, *args, **kwargs):
		return self._executor.submit(self._run, callback, *args, **kwargs)

	def postRunnable(self, runnable, delay=0):
		callback = getattr(runnable, "run", None)
		if not callable(callback):
			callback = runnable
		if not callable(callback):
			raise TypeError("DispatchQueue expects a Runnable or callable")
		from extera_utils.lifecycle import bind_task
		callback = bind_task(callback)
		context = copy_context()
		future = Future()
		key = id(runnable)
		entry = {"runnable": runnable, "future": future, "timer": None}
		with self._lock:
			self._pending.setdefault(key, []).append(entry)

		def forget(_done=None):
			with self._lock:
				entries = self._pending.get(key, [])
				if entry in entries:
					entries.remove(entry)
				if not entries:
					self._pending.pop(key, None)

		def enqueue():
			if not future.set_running_or_notify_cancel():
				forget()
				return
			try:
				inner = self.submit(context.run, callback)
			except BaseException as error:
				future.set_exception(error)
				forget()
				return

			def complete(done):
				try:
					future.set_result(done.result())
				except BaseException as error:
					future.set_exception(error)
				forget()
			inner.add_done_callback(complete)

		if isinstance(delay, bool) or not isinstance(delay, (int, float)):
			forget()
			raise TypeError("DispatchQueue delay must be milliseconds")
		if not math.isfinite(delay) or delay < 0:
			forget()
			raise ValueError("DispatchQueue delay must be finite and non-negative")
		if delay:
			timer = Timer(delay / 1000, enqueue)
			timer.daemon = True
			entry["timer"] = timer
			timer.start()
		else:
			enqueue()
		return future

	def postRunnableDelayed(self, runnable, delay):
		return self.postRunnable(runnable, delay)

	def cancelRunnable(self, runnable):
		with self._lock:
			entries = tuple(self._pending.get(id(runnable), ()))
		cancelled = False
		for entry in entries:
			if entry["runnable"] is not runnable:
				continue
			timer = entry["timer"]
			if timer is not None:
				timer.cancel()
			cancelled = entry["future"].cancel() or cancelled
		return cancelled

	def isDispatchThread(self):
		return bool(getattr(self._thread_state, "active", False))

	def shutdown(self, wait=False, cancel_futures=True):
		with self._lock:
			entries = [entry for group in self._pending.values() for entry in group]
		for entry in entries:
			timer = entry["timer"]
			if timer is not None:
				timer.cancel()
			if cancel_futures:
				entry["future"].cancel()
		self._executor.shutdown(wait=wait, cancel_futures=cancel_futures)


def get_queue_by_name(queue_name):
	if not isinstance(queue_name, str) or not queue_name:
		raise ValueError("Queue name must be a non-empty string")
	return _queues.setdefault(queue_name, _DesktopDispatchQueue(queue_name))


def run_on_queue(fn, queue_name=PLUGINS_QUEUE, delay=0):
	if not callable(fn):
		raise TypeError("Queue callback must be callable")
	if not isinstance(queue_name, str) or not queue_name:
		raise ValueError("Queue name must be a non-empty string")
	if isinstance(delay, bool) or not isinstance(delay, (int, float)):
		raise TypeError("Queue delay must be a number of milliseconds")
	if not math.isfinite(delay):
		raise ValueError("Queue delay must be finite")
	from extera_utils.lifecycle import bind_task
	fn = bind_task(fn)
	context = copy_context()
	if delay <= 0:
		return get_queue_by_name(queue_name).submit(context.run, fn)
	future = Future()

	def submit_after_delay():
		if not future.set_running_or_notify_cancel():
			return
		try:
			inner = get_queue_by_name(queue_name).submit(context.run, fn)
		except BaseException as error:
			future.set_exception(error)
			return

		def complete(done):
			try:
				future.set_result(done.result())
			except BaseException as error:
				future.set_exception(error)

		inner.add_done_callback(complete)

	timer = Timer(delay / 1000, submit_after_delay)
	timer.daemon = True
	timer.start()
	if hasattr(fn, "set_cancel"):
		fn.set_cancel(lambda: (timer.cancel(), future.cancel()))
	return future


def run_on_queue_async(fn, queue_name=PLUGINS_QUEUE, delay=0):
	return run_on_queue(fn, queue_name, delay)


def shutdown_queues():
	queues = list(_queues.values())
	_queues.clear()
	for queue in queues:
		queue.shutdown(wait=False, cancel_futures=True)


from tl_shims import RequestDelegate


class RequestCallback(RequestDelegate):
	def __init__(self, fn, account=None):
		if not callable(fn):
			raise TypeError("Request callback must be callable")
		self.fn = fn
		self.callback = fn
		self.account = account
		self._completed = False
		self._cancelled = False
		self._scheduled = False

	def run(self, response, error):
		if self._cancelled or self._completed:
			return None
		self._completed = True
		from log_utils import get_logger
		try:
			with account_scope(self.account):
				return self.fn(response, error)
		except Exception:
			get_logger(__name__).exception("Error in request callback")

	@property
	def cancelled(self):
		return self._cancelled

	def cancel(self):
		if self._cancelled or self._completed:
			return False
		self._cancelled = True
		return True


def _rpc_input_peer(peer, field, allow_dialog=False):
	kind = getattr(peer, "kind", None)
	peer_id = getattr(peer, "id", None)
	if kind == "user":
		peer_id = getattr(peer, "user_id", peer_id)
	elif kind == "chat":
		peer_id = getattr(peer, "chat_id", peer_id)
	elif kind == "channel":
		peer_id = getattr(peer, "channel_id", peer_id)
	if kind == "dialog" and allow_dialog:
		if (isinstance(peer_id, bool) or not isinstance(peer_id, int)
				or peer_id == 0 or not -9223372036854775807 <= peer_id <= 9223372036854775807):
			raise ValueError(f"{field} requires a non-zero signed dialog id")
		return {"kind": "dialog", "id": peer_id, "access_hash": "0"}
	if kind not in {"user", "chat", "channel"} or isinstance(peer_id, bool) \
			or not isinstance(peer_id, int) or peer_id <= 0:
		raise ValueError(f"{field} requires an InputPeer user, chat, or channel")
	access_hash = getattr(peer, "access_hash", 0)
	if isinstance(access_hash, bool) or not isinstance(access_hash, int) \
			or not -9223372036854775808 <= access_hash <= 9223372036854775807:
		raise ValueError(f"{field} access_hash must be a signed 64-bit integer")
	return {"kind": kind, "id": peer_id, "access_hash": str(access_hash)}


def _rpc_messages_filter(value, field):
	from android_telegram import _MessagesFilter
	if not isinstance(value, _MessagesFilter):
		raise ValueError(f"{field} requires a supported MessagesFilter")
	kind = getattr(value, "kind", None)
	allowed = {"empty", "photos", "video", "photo_video", "document",
		"url", "gif", "voice", "music", "chat_photos", "phone_calls",
		"round_voice", "round_video", "my_mentions", "geo", "contacts",
		"pinned"}
	if kind not in allowed:
		raise ValueError(f"{field} is unsupported")
	missed = getattr(value, "missed", False)
	if kind == "phone_calls":
		if not isinstance(missed, bool):
			raise ValueError(f"{field} missed must be a bool")
		return {"kind": kind, "missed": missed}
	return {"kind": kind}


def _rpc_boolean_request_flags(request, method, fields):
	result = {}
	for name in fields:
		value = getattr(request, name, False)
		if type(value) is not bool:
			raise ValueError(f"{method} {name} must be a boolean")
		if value:
			result[name] = True
	return result


def _rpc_send_aux_fields(request, method):
	result = {}
	send_as = getattr(request, "send_as", None)
	if send_as is not None:
		result["send_as"] = _rpc_input_peer(send_as, f"{method} send_as")
	shortcut = getattr(request, "quick_reply_shortcut", None)
	if shortcut is not None:
		kind = getattr(shortcut, "kind", None)
		if kind == "id":
			value = getattr(shortcut, "shortcut_id", None)
			if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 2147483647:
				raise ValueError(f"{method} quick_reply_shortcut_id must be a positive 32-bit integer")
			result["quick_reply_shortcut"] = {"kind": "id", "shortcut_id": value}
		elif kind == "name":
			value = getattr(shortcut, "shortcut", None)
			if not isinstance(value, str) or not value or len(value) > 64:
				raise ValueError(f"{method} quick_reply_shortcut name must be 1 to 64 characters")
			result["quick_reply_shortcut"] = {"kind": "name", "shortcut": value}
		else:
			raise ValueError(f"{method} quick_reply_shortcut constructor is unsupported")
	for name in ("effect", "allow_paid_stars"):
		value = getattr(request, name, 0)
		if (isinstance(value, bool) or not isinstance(value, int)
				or not -9223372036854775808 <= value <= 9223372036854775807):
			raise ValueError(f"{method} {name} must be a signed 64-bit integer")
		if value:
			if value < 0:
				raise ValueError(f"{method} {name} must not be negative")
			result[name] = str(value)
	return result


def _rpc_schedule_fields(request, method, repeat=False):
	result = {}
	date = getattr(request, "schedule_date", 0)
	if (isinstance(date, bool) or not isinstance(date, int)
			or not 0 <= date <= 2147483647):
		raise ValueError(f"{method} schedule_date must be a non-negative 32-bit integer")
	if date:
		result["schedule_date"] = date
	if repeat:
		period = getattr(request, "schedule_repeat_period", 0)
		if (isinstance(period, bool) or not isinstance(period, int)
				or not 0 <= period <= 2147483647):
			raise ValueError(f"{method} schedule_repeat_period must be a non-negative 32-bit integer")
		if period and not date:
			raise ValueError(f"{method} schedule_repeat_period requires schedule_date")
		if period:
			result["schedule_repeat_period"] = period
	return result


def _rpc_suggested_post(request, method):
	value = getattr(request, "suggested_post", None)
	if value is None:
		return {}
	from android_telegram import _SuggestedPost, _StarsAmount
	if not isinstance(value, _SuggestedPost):
		raise ValueError(f"{method} suggested_post must be a SuggestedPost")
	accepted = getattr(value, "accepted", False)
	rejected = getattr(value, "rejected", False)
	if type(accepted) is not bool or type(rejected) is not bool:
		raise ValueError(f"{method} suggested_post status fields must be booleans")
	if accepted and rejected:
		raise ValueError(f"{method} suggested_post cannot be both accepted and rejected")
	date = getattr(value, "schedule_date", 0)
	if (isinstance(date, bool) or not isinstance(date, int)
			or not 0 <= date <= 2147483647):
		raise ValueError(f"{method} suggested_post schedule_date is invalid")
	price = getattr(value, "price", None)
	serialized_price = None
	if price is not None:
		if not isinstance(price, _StarsAmount):
			raise ValueError(f"{method} suggested_post price must be a StarsAmount")
		amount = getattr(price, "amount", None)
		nanos = getattr(price, "nanos", None)
		if (isinstance(amount, bool) or not isinstance(amount, int)
				or not 0 <= amount <= 9223372036854775807
				or isinstance(nanos, bool) or not isinstance(nanos, int)
				or not 0 <= nanos < 1000000000):
			raise ValueError(f"{method} suggested_post price is invalid")
		serialized_price = {"amount": str(amount), "nanos": nanos}
	if not (accepted or rejected or date or serialized_price is not None):
		raise ValueError(f"{method} suggested_post must contain a status, date, or price")
	return {"suggested_post": {"accepted": accepted,
		"rejected": rejected, "schedule_date": date,
		"price": serialized_price}}


def _rpc_media(media):
	from android_telegram import (
		_InputMediaDocument, _InputMediaGeoPoint, _InputMediaPhoto,
		_InputMediaVenue, _InputMediaContact, _InputMediaWebPage,
		_InputMediaPoll, _MessageMediaPoll, _InputMediaDice, _InputMediaStory,
		_InputMediaStakeDice)
	from base64 import b64encode
	if isinstance(media, _InputMediaStakeDice):
		game_hash = getattr(media, "game_hash", b"")
		seed = getattr(media, "client_seed", b"")
		amount = getattr(media, "ton_amount", None)
		if not isinstance(game_hash, (bytes, bytearray, memoryview)) or not game_hash:
			raise ValueError("InputMediaStakeDice game_hash must be non-empty bytes")
		if not isinstance(seed, (bytes, bytearray, memoryview)):
			raise ValueError("InputMediaStakeDice client_seed must be bytes")
		if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
			raise ValueError("InputMediaStakeDice ton_amount must be a positive integer")
		return {"kind": "stake_dice", "game_hash": b64encode(bytes(game_hash)).decode("ascii"),
			"client_seed": b64encode(bytes(seed)).decode("ascii"), "ton_amount": str(amount)}
	if isinstance(media, _InputMediaStory):
		story_id = getattr(media, "id", None)
		if (isinstance(story_id, bool) or not isinstance(story_id, int)
				or not 1 <= story_id <= 2147483647):
			raise ValueError("InputMediaStory id must be a positive 32-bit integer")
		return {"kind": "story", "peer": _rpc_input_peer(
			getattr(media, "peer", None), "InputMediaStory peer"), "id": story_id}
	if isinstance(media, _InputMediaDice):
		emoticon = getattr(media, "emoticon", "🎲")
		if not isinstance(emoticon, str) or not emoticon:
			raise ValueError("InputMediaDice emoticon must be a non-empty string")
		return {"kind": "dice", "emoticon": emoticon}
	if isinstance(media, (_InputMediaPoll, _MessageMediaPoll)):
		return _rpc_input_media_poll(media)
	if isinstance(media, _InputMediaContact):
		result = {"kind": "contact"}
		for key in ("phone_number", "first_name", "last_name", "vcard"):
			value = getattr(media, key, "")
			if not isinstance(value, str):
				raise ValueError(f"InputMediaContact {key} must be a string")
			result[key] = value
		return result
	if isinstance(media, _InputMediaWebPage):
		url = getattr(media, "url", "")
		if not isinstance(url, str) or not url:
			raise ValueError("InputMediaWebPage url must be a non-empty string")
		flags = {}
		for key in ("force_large_media", "force_small_media", "optional"):
			value = getattr(media, key, False)
			if type(value) is not bool:
				raise ValueError(f"InputMediaWebPage {key} must be a boolean")
			flags[key] = value
		if flags["force_large_media"] and flags["force_small_media"]:
			raise ValueError("InputMediaWebPage cannot force both large and small media")
		return {"kind": "webpage", "url": url, **flags}
	if isinstance(media, (_InputMediaGeoPoint, _InputMediaVenue)):
		point = getattr(media, "geo_point", None)
		latitude = getattr(point, "lat", None)
		longitude = getattr(point, "_long", getattr(point, "longitude", None))
		if (isinstance(latitude, bool) or not isinstance(latitude, (int, float))
				or not -90 <= latitude <= 90):
			raise ValueError("InputMediaGeoPoint latitude must be between -90 and 90")
		if (isinstance(longitude, bool) or not isinstance(longitude, (int, float))
				or not -180 <= longitude <= 180):
			raise ValueError("InputMediaGeoPoint longitude must be between -180 and 180")
		result = {"kind": "geo" if isinstance(media, _InputMediaGeoPoint)
			else "venue", "latitude": float(latitude),
			"longitude": float(longitude)}
		if isinstance(media, _InputMediaVenue):
			for key in ("title", "address", "provider", "venue_id", "venue_type"):
				value = getattr(media, key, "")
				if not isinstance(value, str):
					raise ValueError(f"InputMediaVenue {key} must be a string")
				result[key] = value
		return result
	if not isinstance(media, (_InputMediaPhoto, _InputMediaDocument)):
		raise ValueError("sendMedia media type is not supported by the Desktop bridge")
	item = getattr(media, "id", None)
	item_id = getattr(item, "id", None)
	access_hash = getattr(item, "access_hash", None)
	file_reference = getattr(item, "file_reference", b"")
	if (isinstance(item_id, bool) or not isinstance(item_id, int) or item_id <= 0
			or isinstance(access_hash, bool) or not isinstance(access_hash, int)
			or not -9223372036854775808 <= access_hash <= 9223372036854775807):
		raise ValueError("InputMedia requires a valid positive media id and access_hash")
	if isinstance(file_reference, (bytes, bytearray, memoryview)):
		file_reference = bytes(file_reference)
	elif isinstance(file_reference, (list, tuple)) and all(
			isinstance(value, int) and not isinstance(value, bool)
			and 0 <= value <= 255 for value in file_reference):
		file_reference = bytes(file_reference)
	else:
		raise ValueError("InputMedia file_reference must be bytes")
	kind = "document" if isinstance(media, _InputMediaDocument) else "photo"
	spoiler = getattr(media, "spoiler", False)
	if type(spoiler) is not bool:
		raise ValueError("InputMedia spoiler must be a boolean")
	return {"kind": kind, "id": item_id, "access_hash": str(access_hash),
		"file_reference": b64encode(file_reference).decode("ascii"),
		"spoiler": spoiler}


def _rpc_poll_text(value, field):
	text = getattr(value, "text", None)
	if not isinstance(text, str):
		raise ValueError(f"Poll {field} text must be a string")
	entities = _rpc_entities(getattr(value, "entities", ()))
	return {"text": text, "entities": entities}


def _rpc_input_media_poll(media):
	from base64 import b64encode
	from android_telegram import (
		_InputMediaPoll, _MessageMediaPoll, _Poll, _PollAnswer)
	if isinstance(media, _MessageMediaPoll):
		converted = _InputMediaPoll()
		converted.poll = getattr(media, "poll", None)
		results = getattr(media, "results", None)
		correct_options = set()
		for result in list(getattr(results, "results", ())):
			if type(getattr(result, "correct", False)) is not bool:
				raise ValueError("Poll answer correct flag must be a boolean")
			if result.correct:
				option = getattr(result, "option", b"")
				if not isinstance(option, (bytes, bytearray, memoryview)):
					raise ValueError("Poll answer option must be bytes")
				correct_options.add(bytes(option))
		answers = list(getattr(converted.poll, "answers", ()))
		converted.correct_answers = [
			index for index, answer in enumerate(answers)
			if bytes(getattr(answer, "option", b"")) in correct_options]
		converted.solution = getattr(results, "solution", "")
		converted.solution_entities = getattr(results, "solution_entities", ())
		media = converted
	poll = getattr(media, "poll", None)
	if not isinstance(poll, _Poll):
		raise ValueError("InputMediaPoll poll must be a TLRPC.TL_poll")
	identifier = getattr(poll, "id", 0)
	hash_value = getattr(poll, "hash", 0)
	for name, value in (("id", identifier), ("hash", hash_value)):
		if (isinstance(value, bool) or not isinstance(value, int)
				or not -9223372036854775808 <= value <= 9223372036854775807):
			raise ValueError(f"Poll {name} must be a signed 64-bit integer")
	flags = {}
	for name in ("closed", "public_voters", "multiple_choice", "quiz",
			"open_answers", "revoting_disabled", "shuffle_answers",
			"hide_results_until_close", "subscribers_only"):
		value = getattr(poll, name, False)
		if type(value) is not bool:
			raise ValueError(f"Poll {name} must be a boolean")
		flags[name] = value
	answers = []
	seen_options = set()
	for answer in list(getattr(poll, "answers", ())):
		if not isinstance(answer, _PollAnswer):
			raise ValueError("Poll answers must be TLRPC.TL_pollAnswer objects")
		option = getattr(answer, "option", b"")
		if isinstance(option, (bytes, bytearray, memoryview)):
			option = bytes(option)
		elif isinstance(option, (list, tuple)) and all(
				isinstance(value, int) and not isinstance(value, bool)
				and 0 <= value <= 255 for value in option):
			option = bytes(option)
		else:
			raise ValueError("Poll answer option must be a byte string")
		if not option or option in seen_options:
			raise ValueError("Poll answer options must be non-empty and unique")
		seen_options.add(option)
		answers.append({"text": _rpc_poll_text(answer.text, "answer"),
			"option": b64encode(option).decode("ascii")})
	if not 2 <= len(answers) <= 10:
		raise ValueError("Poll requires 2 to 10 answers")
	def int32(name):
		value = getattr(poll, name, 0)
		if (isinstance(value, bool) or not isinstance(value, int)
				or not 0 <= value <= 2147483647):
			raise ValueError(f"Poll {name} must be a non-negative 32-bit integer")
		return value
	countries = list(getattr(poll, "countries_iso2", ()))
	if len(countries) > 250 or any(not isinstance(value, str) for value in countries):
		raise ValueError("Poll countries_iso2 must be a string list of at most 250 entries")
	question = _rpc_poll_text(poll.question, "question")
	if not question["text"]:
		raise ValueError("Poll question must not be empty")
	correct = list(getattr(media, "correct_answers", ()))
	if any(
			isinstance(value, bool) or not isinstance(value, int)
			or not 0 <= value < len(answers) for value in correct):
		raise ValueError("Poll correct_answers must be unique valid answer indices")
	if len(set(correct)) != len(correct):
		raise ValueError("Poll correct_answers must be unique valid answer indices")
	solution = getattr(media, "solution", "")
	if not isinstance(solution, str):
		raise ValueError("Poll solution must be a string")
	return {"kind": "poll", "poll": {"id": str(identifier),
		"hash": str(hash_value), "flags": flags, "question": question,
		"answers": answers, "close_period": int32("close_period"),
		"close_date": int32("close_date"), "countries_iso2": countries},
		"correct_answers": correct, "solution": solution,
		"solution_entities": _rpc_entities(
			getattr(media, "solution_entities", ()))}


def _rpc_rich_message(rich):
	from android_telegram import (
		InputUser, _InputDocument, _InputPhoto, _InputRichFile, _InputRichMessageText,
		_PageBlock, _PageButton, _PageListItem, _PageTableCell, _PageTableRow,
		_PageRelatedArticle, _ChatObject, _ChatUsername, _RecentStory,
		_PeerColor, _EmojiStatus, _TLChat, _TLChannel, _KeyboardButtonStyle,
		_ChatRights, _RestrictionReason, InputChannel,
		_KeyboardInlineButton, _KeyboardInlineButtonRow,
		_ReplyInlineMarkup, _RichButtonStyle, _RichText)
	if not isinstance(rich, _InputRichMessageText):
		raise ValueError("rich message must be InputRichMessage, HTML, or Markdown")
	if type(rich.rtl) is not bool or type(rich.noautolink) is not bool:
		raise ValueError("rich message options must be booleans")
	if rich.format == "blocks":
		if len(rich.files):
			raise ValueError("InputRichMessage rich-file references are unsupported")
		def serialize_media(values, expected, kind):
			if len(values) > 100:
				raise ValueError(f"rich message has too many {kind} entries")
			result = []
			for media in values:
				if not isinstance(media, expected):
					raise ValueError(f"rich message {kind} entries must be input media objects")
				media_id = getattr(media, "id", None)
				access_hash = getattr(media, "access_hash", None)
				reference = getattr(media, "file_reference", b"")
				if (isinstance(media_id, bool) or not isinstance(media_id, int)
						or media_id <= 0 or isinstance(access_hash, bool)
						or not isinstance(access_hash, int)
						or not -9223372036854775808 <= access_hash <= 9223372036854775807):
					raise ValueError(f"rich message {kind} entry has invalid identifiers")
				if isinstance(reference, (bytes, bytearray, memoryview)):
					reference = bytes(reference)
				elif isinstance(reference, (list, tuple)) and all(
						isinstance(byte, int) and not isinstance(byte, bool)
						and 0 <= byte <= 255 for byte in reference):
					reference = bytes(reference)
				else:
					raise ValueError("rich message file_reference must be bytes")
				result.append({"id": media_id, "access_hash": str(access_hash),
					"file_reference": b64encode(reference).decode("ascii")})
			return result
		def serialize_text(value, depth=0):
			if depth > 32 or not isinstance(value, _RichText):
				raise ValueError("rich text tree is invalid or too deep")
			if value.kind == "empty":
				return {"kind": "empty"}
			if value.kind == "plain":
				if not isinstance(value.text, str):
					raise ValueError("plain rich text must be a string")
				return {"kind": "plain", "text": value.text}
			if value.kind == "concat":
				if len(value.texts) > 1000:
					raise ValueError("rich text concat contains too many parts")
				return {"kind": "concat", "texts": [
					serialize_text(child, depth + 1) for child in value.texts]}
			if value.kind in {"bold", "italic", "underline", "strike", "fixed",
					"subscript", "superscript", "marked", "spoiler"}:
				return {"kind": value.kind,
					"text": serialize_text(value.text, depth + 1)}
			if value.kind in {"mention", "hashtag", "bot_command", "cashtag",
					"auto_url", "auto_email", "auto_phone", "bank_card",
					"ton_address"}:
				return {"kind": value.kind,
					"text": serialize_text(value.text, depth + 1)}
			if value.kind == "phone":
				if not isinstance(value.phone, str):
					raise ValueError("rich phone target must be a string")
				return {"kind": "phone", "phone": value.phone,
					"text": serialize_text(value.text, depth + 1)}
			if value.kind == "custom_emoji":
				document_id = value.document_id
				if (isinstance(document_id, bool) or not isinstance(document_id, int)
						or not 0 < document_id <= 9223372036854775807
						or not isinstance(value.alt, str)):
					raise ValueError("rich custom emoji fields are invalid")
				return {"kind": "custom_emoji", "document_id": str(document_id),
					"alt": value.alt}
			if value.kind == "mention_name":
				user_id = value.user_id
				if (isinstance(user_id, bool) or not isinstance(user_id, int)
						or user_id <= 0 or user_id not in user_ids):
					raise ValueError("textMentionName requires a matching InputUser")
				return {"kind": "mention_name", "user_id": str(user_id),
					"text": serialize_text(value.text, depth + 1)}
			if value.kind == "url":
				webpage_id = value.webpage_id
				if (not isinstance(value.url, str)
						or isinstance(webpage_id, bool)
						or not isinstance(webpage_id, int)
						or not -9223372036854775808 <= webpage_id <= 9223372036854775807):
					raise ValueError("rich URL target must be a string")
				return {"kind": "url", "url": value.url,
					"webpage_id": str(webpage_id),
					"text": serialize_text(value.text, depth + 1)}
			if value.kind == "email":
				if not isinstance(value.email, str):
					raise ValueError("rich email target must be a string")
				return {"kind": "email", "email": value.email,
					"text": serialize_text(value.text, depth + 1)}
			raise ValueError("unsupported RichText constructor")
		def serialize_caption(caption):
			if caption is None:
				return {"text": {"kind": "empty"}, "credit": {"kind": "empty"}}
			return {
				"text": serialize_text(caption.text) if caption.text is not None else {"kind": "empty"},
				"credit": serialize_text(caption.credit) if caption.credit is not None else {"kind": "empty"}}
		def serialize_chat_photo(photo):
			from android_telegram import _ChatPhoto
			if not isinstance(photo, _ChatPhoto):
				raise ValueError("unsupported ChatPhoto constructor")
			if photo.kind == "empty":
				return {"kind": "empty"}
			if photo.kind != "photo" or type(photo.has_video) is not bool:
				raise ValueError("ChatPhoto fields are invalid")
			if (isinstance(photo.photo_id, bool) or not isinstance(photo.photo_id, int)
					or photo.photo_id <= 0 or isinstance(photo.dc_id, bool)
					or not isinstance(photo.dc_id, int)
					or not 0 <= photo.dc_id <= 2147483647):
				raise ValueError("ChatPhoto ID or dc_id is invalid")
			thumb = photo.stripped_thumb
			if thumb is not None and not isinstance(thumb, bytes):
				raise ValueError("ChatPhoto stripped_thumb must be bytes or None")
			return {"kind": "photo", "has_video": photo.has_video,
				"photo_id": str(photo.photo_id), "stripped_thumb":
				b64encode(thumb).decode("ascii") if thumb is not None else None,
				"dc_id": photo.dc_id}
		def serialize_peer_color(color):
			if not isinstance(color, _PeerColor):
				raise ValueError("channel peer color constructor is invalid")
			if type(color.flags) is not int or color.flags & ~3:
				raise ValueError("channel peer color flags are invalid")
			if color.kind == "collectible":
				for attr in ("collectible_id", "gift_emoji_id", "background_emoji_id"):
					item = getattr(color, attr)
					if isinstance(item, bool) or not isinstance(item, int) or not 0 < item <= 9223372036854775807:
						raise ValueError(f"channel collectible peer color {attr} is invalid")
				if (isinstance(color.accent_color, bool)
						or not isinstance(color.accent_color, int)
						or not -2147483648 <= color.accent_color <= 2147483647):
					raise ValueError("channel collectible peer accent color is invalid")
				if (not isinstance(color.colors, (list, tuple)) or len(color.colors) > 256
						or any(isinstance(item, bool) or not isinstance(item, int)
							or not -2147483648 <= item <= 2147483647 for item in color.colors)):
					raise ValueError("channel collectible peer colors are invalid")
				dark_accent = color.dark_accent_color if color.flags & 1 else None
				dark_colors = color.dark_colors if color.flags & 2 else None
				if (color.flags & 1 and dark_accent is None) or (color.flags & 2 and dark_colors is None):
					raise ValueError("channel collectible dark peer color fields are missing")
				if dark_accent is not None and (isinstance(dark_accent, bool)
						or not isinstance(dark_accent, int)
						or not -2147483648 <= dark_accent <= 2147483647):
					raise ValueError("channel collectible dark accent color is invalid")
				if dark_colors is not None and (not isinstance(dark_colors, (list, tuple))
						or len(dark_colors) > 256
						or any(isinstance(item, bool) or not isinstance(item, int)
							or not -2147483648 <= item <= 2147483647 for item in dark_colors)):
					raise ValueError("channel collectible dark colors are invalid")
				if not color.flags & 1 and color.dark_accent_color is not None:
					raise ValueError("channel dark accent color requires its flag")
				if not color.flags & 2 and color.dark_colors is not None:
					raise ValueError("channel dark colors require their flag")
				return {"kind": "collectible", "flags": color.flags,
					"collectible_id": str(color.collectible_id),
					"gift_emoji_id": str(color.gift_emoji_id),
					"background_emoji_id": str(color.background_emoji_id),
					"accent_color": color.accent_color, "colors": list(color.colors),
					"dark_accent_color": dark_accent, "dark_colors": dark_colors}
			if color.kind != "regular":
				raise ValueError("channel peer color constructor is unsupported")
			value = None
			background = None
			if color.flags & 1:
				if (isinstance(color.color, bool) or not isinstance(color.color, int)
						or not -2147483648 <= color.color <= 2147483647):
					raise ValueError("channel peer color value is invalid")
				value = color.color
			elif color.color is not None:
				raise ValueError("channel peer color value requires its flag")
			if color.flags & 2:
				if (isinstance(color.background_emoji_id, bool)
						or not isinstance(color.background_emoji_id, int)
						or not -9223372036854775808 <= color.background_emoji_id <= 9223372036854775807):
					raise ValueError("channel peer background emoji ID is invalid")
				background = str(color.background_emoji_id)
			elif color.background_emoji_id is not None:
				raise ValueError("channel background emoji ID requires its flag")
			return {"kind": "regular", "flags": color.flags, "color": value,
				"background_emoji_id": background}
		def serialize_emoji_status(status):
			if not isinstance(status, _EmojiStatus):
				raise ValueError("channel emoji status constructor is invalid")
			if status.kind == "empty":
				return {"kind": "empty"}
			if status.kind == "collectible":
				for attr in ("collectible_id", "document_id", "pattern_document_id"):
					item = getattr(status, attr)
					if isinstance(item, bool) or not isinstance(item, int) or not 0 < item <= 9223372036854775807:
						raise ValueError(f"channel collectible emoji {attr} is invalid")
				if type(status.flags) is not int or status.flags & ~1:
					raise ValueError("channel collectible emoji flags are invalid")
				for attr in ("center_color", "edge_color", "pattern_color", "text_color"):
					item = getattr(status, attr)
					if isinstance(item, bool) or not isinstance(item, int) or not -2147483648 <= item <= 2147483647:
						raise ValueError(f"channel collectible emoji {attr} is invalid")
				if not isinstance(status.title, str) or not isinstance(status.slug, str):
					raise ValueError("channel collectible emoji title or slug is invalid")
				until = status.until if status.flags & 1 else None
				if until is not None and (isinstance(until, bool)
						or not isinstance(until, int)
						or not -2147483648 <= until <= 2147483647):
					raise ValueError("channel collectible emoji until is invalid")
				if status.flags & 1 and until is None:
					raise ValueError("channel collectible emoji until is missing")
				if not status.flags & 1 and status.until is not None:
					raise ValueError("channel collectible emoji until requires its flag")
				return {"kind": "collectible", "flags": status.flags,
					"collectible_id": str(status.collectible_id),
					"document_id": str(status.document_id), "title": status.title,
					"slug": status.slug,
					"pattern_document_id": str(status.pattern_document_id),
					"center_color": status.center_color, "edge_color": status.edge_color,
					"pattern_color": status.pattern_color, "text_color": status.text_color,
					"until": until}
			if status.kind != "emoji" or type(status.flags) is not int or status.flags & ~1:
				raise ValueError("channel emoji status fields are invalid")
			if (isinstance(status.document_id, bool)
					or not isinstance(status.document_id, int)
					or not 0 < status.document_id <= 9223372036854775807):
				raise ValueError("channel emoji status document ID is invalid")
			until = status.until if status.flags & 1 else None
			if until is not None and (isinstance(until, bool)
					or not isinstance(until, int)
					or not -2147483648 <= until <= 2147483647):
				raise ValueError("channel emoji status until is invalid")
			if status.flags & 1 and until is None:
				raise ValueError("channel emoji status until is missing")
			if not status.flags & 1 and status.until is not None:
				raise ValueError("channel emoji status until requires its flag")
			return {"kind": "emoji", "flags": status.flags,
				"document_id": str(status.document_id), "until": until}
		def serialize_admin_rights(rights):
			if not isinstance(rights, _ChatRights) or rights.kind != "admin":
				raise ValueError("chat admin rights constructor is invalid")
			allowed = sum(1 << bit for bit in (0, 1, 2, 3, 4, 5, 7, 9, 10,
				11, 12, 13, 14, 15, 16, 17, 18, 19, 20))
			if type(rights.flags) is not int or rights.flags & ~allowed:
				raise ValueError("chat admin rights flags are invalid")
			return {"flags": rights.flags}
		def serialize_banned_rights(rights):
			if not isinstance(rights, _ChatRights) or rights.kind != "banned":
				raise ValueError("chat banned rights constructor is invalid")
			allowed = sum(1 << bit for bit in (0, 1, 2, 3, 4, 5, 6, 7, 8,
				10, 15, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28))
			if (type(rights.flags) is not int or rights.flags & ~allowed
					or isinstance(rights.until_date, bool)
					or not isinstance(rights.until_date, int)
					or not -2147483648 <= rights.until_date <= 2147483647):
				raise ValueError("chat banned rights fields are invalid")
			return {"flags": rights.flags, "until_date": rights.until_date}
		def serialize_restrictions(reasons):
			if not isinstance(reasons, (list, tuple)) or len(reasons) > 100:
				raise ValueError("channel restriction reasons are invalid")
			result = []
			for reason in reasons:
				if (not isinstance(reason, _RestrictionReason)
						or not all(isinstance(getattr(reason, key), str)
							for key in ("platform", "reason", "text"))):
					raise ValueError("channel restriction reason fields are invalid")
				result.append({"platform": reason.platform,
					"reason": reason.reason, "text": reason.text})
			return result
		def serialize_chat(chat):
			if not isinstance(chat, (_ChatObject, _TLChat, _TLChannel)):
				raise ValueError("PageBlockChannel requires a supported Chat object")
			kind = chat.kind
			if kind == "chat_empty":
				if isinstance(chat.id, bool) or not isinstance(chat.id, int) or chat.id <= 0:
					raise ValueError("empty chat ID is invalid")
				return {"kind": kind, "id": str(chat.id)}
			if kind == "chat_forbidden":
				if isinstance(chat.id, bool) or not isinstance(chat.id, int) or chat.id <= 0 or not isinstance(chat.title, str):
					raise ValueError("forbidden chat fields are invalid")
				return {"kind": kind, "id": str(chat.id), "title": chat.title}
			if kind == "community_forbidden":
				if isinstance(chat.id, bool) or not isinstance(chat.id, int) or chat.id <= 0 or not isinstance(chat.title, str):
					raise ValueError("forbidden community fields are invalid")
				if type(chat.flags) is not int or chat.flags & ~8192:
					raise ValueError("forbidden community flags are unsupported")
				access_hash = None
				if chat.flags & 8192:
					if isinstance(chat.access_hash, bool) or not isinstance(chat.access_hash, int):
						raise ValueError("forbidden community access hash is invalid")
					access_hash = str(chat.access_hash)
				return {"kind": kind, "flags": chat.flags,
					"id": str(chat.id), "access_hash": access_hash, "title": chat.title}
			if kind == "channel_forbidden":
				if (type(chat.flags) is not int or chat.flags & ~67584
						or isinstance(chat.id, bool) or not isinstance(chat.id, int) or chat.id <= 0
						or isinstance(chat.access_hash, bool) or not isinstance(chat.access_hash, int)
						or not isinstance(chat.title, str)):
					raise ValueError("forbidden channel fields are invalid")
				until_date = chat.until_date if chat.flags & 65536 else None
				if until_date is not None and (isinstance(until_date, bool)
						or not isinstance(until_date, int)
						or not -2147483648 <= until_date <= 2147483647):
					raise ValueError("forbidden channel until_date is invalid")
				return {"kind": kind, "flags": chat.flags,
					"id": str(chat.id), "access_hash": str(chat.access_hash),
					"title": chat.title, "until_date": until_date}
			if kind == "chat":
				mask = sum(1 << bit for bit in (0, 2, 5, 6, 14, 18, 23, 24, 25))
				if (type(chat.flags) is not int or chat.flags & ~mask
						or isinstance(chat.id, bool) or not isinstance(chat.id, int) or chat.id <= 0
						or not isinstance(chat.title, str)):
					raise ValueError("chat fields or flags are unsupported")
				if (isinstance(chat.participants_count, bool)
						or not isinstance(chat.participants_count, int)
						or not 0 <= chat.participants_count <= 2147483647
						or isinstance(chat.date, bool) or not isinstance(chat.date, int)
						or not -2147483648 <= chat.date <= 2147483647
						or isinstance(chat.version, bool) or not isinstance(chat.version, int)
						or not -2147483648 <= chat.version <= 2147483647):
					raise ValueError("chat counts and dates are invalid")
				migrated_to = None
				if chat.flags & (1 << 6):
					if not isinstance(chat.migrated_to, InputChannel):
						raise ValueError("chat migrated_to channel is invalid")
					if (isinstance(chat.migrated_to.channel_id, bool)
							or not isinstance(chat.migrated_to.channel_id, int)
							or chat.migrated_to.channel_id <= 0
							or isinstance(chat.migrated_to.access_hash, bool)
							or not isinstance(chat.migrated_to.access_hash, int)):
						raise ValueError("chat migrated_to fields are invalid")
					migrated_to = {"channel_id": str(chat.migrated_to.channel_id),
						"access_hash": str(chat.migrated_to.access_hash)}
				elif chat.migrated_to is not None:
					raise ValueError("chat migrated_to requires its flag")
				admin_rights = serialize_admin_rights(chat.admin_rights) if chat.flags & (1 << 14) else None
				default_banned = serialize_banned_rights(chat.default_banned_rights) if chat.flags & (1 << 18) else None
				if not chat.flags & (1 << 14) and chat.admin_rights is not None:
					raise ValueError("chat admin rights require their flag")
				if not chat.flags & (1 << 18) and chat.default_banned_rights is not None:
					raise ValueError("chat default banned rights require their flag")
				return {"kind": kind, "flags": chat.flags, "id": str(chat.id),
					"title": chat.title, "photo": serialize_chat_photo(chat.photo),
					"participants_count": chat.participants_count,
					"date": chat.date, "version": chat.version,
					"migrated_to": migrated_to, "admin_rights": admin_rights,
					"default_banned_rights": default_banned}
			if kind == "channel":
				bool_bits = (0, 2, 5, 7, 8, 9, 11, 12, 19, 20, 21, 22, 23,
					24, 25, 26, 27, 28, 29, 30)
				allowed = sum(1 << bit for bit in (*bool_bits, 6, 13, 14, 15, 17, 18))
				flags2_bool_bits = (1, 2, 3, 12, 15, 16, 17, 19, 21, 23)
				flags2_allowed = sum(1 << bit for bit in flags2_bool_bits)
				flags2_allowed |= sum(1 << bit for bit in (0, 4, 7, 8, 9, 10, 11, 13, 14, 18, 20, 22))
				if (type(chat.flags) is not int or chat.flags & ~allowed
						or type(chat.flags2) is not int
						or chat.flags2 & ~flags2_allowed
					or isinstance(chat.id, bool)
						or not isinstance(chat.id, int) or chat.id <= 0
						or not isinstance(chat.title, str)):
					raise ValueError("channel fields or optional flags are unsupported")
				if chat.flags & (1 << 13):
					if isinstance(chat.access_hash, bool) or not isinstance(chat.access_hash, int):
						raise ValueError("channel access_hash is invalid")
				elif chat.access_hash:
					raise ValueError("channel access_hash requires its flag")
				if chat.flags & (1 << 6):
					if not isinstance(chat.username, str):
						raise ValueError("channel username is invalid")
				elif chat.username is not None:
					raise ValueError("channel username requires its flag")
				if chat.flags & (1 << 17):
					if (isinstance(chat.participants_count, bool)
							or not isinstance(chat.participants_count, int)
							or not 0 <= chat.participants_count <= 2147483647):
						raise ValueError("channel participant count is invalid")
				elif chat.participants_count is not None:
					raise ValueError("channel participant count requires its flag")
				usernames = None
				if chat.flags2 & 1:
					if not isinstance(chat.usernames, (list, tuple)) or len(chat.usernames) > 100:
						raise ValueError("channel usernames vector is invalid")
					usernames = []
					for item in chat.usernames:
						if not isinstance(item, _ChatUsername):
							raise ValueError("channel username constructor is invalid")
						if (type(item.flags) is not int or item.flags & ~15
								or not isinstance(item.username, str)
								or not item.username or len(item.username) > 256):
							raise ValueError("channel username fields are invalid")
						usernames.append({"flags": item.flags, "username": item.username})
				elif chat.usernames:
					raise ValueError("channel usernames require flags2.usernames")
				stories_max_id = None
				if chat.flags2 & (1 << 4):
					story = chat.stories_max_id
					if (not isinstance(story, _RecentStory)
							or type(story.flags) is not int or story.flags & ~3
							or type(story.live) is not bool
							or bool(story.flags & 1) != story.live):
						raise ValueError("channel recent story fields are invalid")
					max_id = story.max_id if story.flags & 2 else None
					if max_id is not None and (isinstance(max_id, bool)
							or not isinstance(max_id, int)
							or not -2147483648 <= max_id <= 2147483647):
						raise ValueError("channel recent story max_id is invalid")
					if not story.flags & 2 and story.max_id is not None:
						raise ValueError("channel recent story max_id requires its flag")
					stories_max_id = {"flags": story.flags, "max_id": max_id}
				elif chat.stories_max_id is not None:
					raise ValueError("channel recent story requires flags2.stories_max_id")
				peer_colors = {}
				for bit, attr in ((7, "color"), (8, "profile_color")):
					color = getattr(chat, attr)
					if chat.flags2 & (1 << bit):
						peer_colors[attr] = serialize_peer_color(color)
					elif color is not None:
						raise ValueError(f"channel {attr} requires its flags2 bit")
				emoji_status = None
				if chat.flags2 & (1 << 9):
					emoji_status = serialize_emoji_status(chat.emoji_status)
				elif chat.emoji_status is not None:
					raise ValueError("channel emoji status requires flags2.9")
				restrictions = serialize_restrictions(chat.restriction_reason) if chat.flags & (1 << 9) else None
				admin_rights = serialize_admin_rights(chat.admin_rights) if chat.flags & (1 << 14) else None
				banned_rights = serialize_banned_rights(chat.banned_rights) if chat.flags & (1 << 15) else None
				default_banned = serialize_banned_rights(chat.default_banned_rights) if chat.flags & (1 << 18) else None
				if not chat.flags & (1 << 9) and chat.restriction_reason is not None:
					raise ValueError("channel restriction reasons require the restricted flag")
				if not chat.flags & (1 << 14) and chat.admin_rights is not None:
					raise ValueError("channel admin rights require their flag")
				if not chat.flags & (1 << 15) and chat.banned_rights is not None:
					raise ValueError("channel banned rights require their flag")
				if not chat.flags & (1 << 18) and chat.default_banned_rights is not None:
					raise ValueError("channel default banned rights require their flag")
				optional_values = {}
				for bit, attr, width in (
						(10, "level", 32), (11, "subscription_until_date", 32),
						(13, "bot_verification_icon", 64),
						(14, "send_paid_messages_stars", 64),
						(18, "linked_monoforum_id", 64),
						(20, "linked_community_id", 64), (22, "pinned_msg_id", 32)):
					item = getattr(chat, attr)
					if chat.flags2 & (1 << bit):
						minimum = -(1 << (width - 1))
						maximum = (1 << (width - 1)) - 1
						if (isinstance(item, bool) or not isinstance(item, int)
								or not minimum <= item <= maximum):
							raise ValueError(f"channel {attr} is invalid")
						optional_values[attr] = str(item) if width == 64 else item
					elif item is not None:
						raise ValueError(f"channel {attr} requires its flags2 bit")
				if (isinstance(chat.date, bool) or not isinstance(chat.date, int)
						or not -2147483648 <= chat.date <= 2147483647):
					raise ValueError("channel date is invalid")
				return {"kind": kind, "flags": chat.flags, "flags2": chat.flags2,
					"id": str(chat.id), "access_hash": str(chat.access_hash),
					"title": chat.title, "username": chat.username,
					"photo": serialize_chat_photo(chat.photo), "date": chat.date,
					"participants_count": chat.participants_count,
					"usernames": usernames, "stories_max_id": stories_max_id,
					"color": peer_colors.get("color"),
					"profile_color": peer_colors.get("profile_color"),
					"emoji_status": emoji_status, **optional_values,
					"restriction_reason": restrictions,
					"admin_rights": admin_rights,
					"banned_rights": banned_rights,
					"default_banned_rights": default_banned}
			raise ValueError("unsupported Chat constructor")

		photos = serialize_media(rich.photos, _InputPhoto, "photos")
		documents = serialize_media(rich.documents, _InputDocument, "documents")
		if len(rich.users) > 100:
			raise ValueError("rich message has too many user references")
		users = []
		for user in rich.users:
			user_id = getattr(user, "user_id", getattr(user, "id", None))
			access_hash = getattr(user, "access_hash", None)
			if (not isinstance(user, InputUser) or getattr(user, "kind", None) != "user"
					or isinstance(user_id, bool) or not isinstance(user_id, int)
					or user_id <= 0 or isinstance(access_hash, bool)
					or not isinstance(access_hash, int)
					or not -9223372036854775808 <= access_hash <= 9223372036854775807):
				raise ValueError("rich message users must be valid InputUser values")
			users.append({"id": user_id, "access_hash": str(access_hash)})
		user_ids = {item["id"] for item in users}
		photo_ids = {item["id"] for item in photos}
		document_ids = {item["id"] for item in documents}
		blocks = []
		if len(rich.blocks) > 500:
			raise ValueError("rich message has too many blocks")
		allowed_blocks = {"paragraph", "title", "subtitle", "header",
			"subheader", "preformatted", "footer", "photo", "video",
			"blockquote", "pullquote", "author_date", "kicker", "heading1",
			"heading2", "heading3", "heading4", "heading5", "heading6",
			"thinking", "unsupported", "divider", "anchor", "math",
			"cover", "details", "blockquote_blocks", "collage", "slideshow",
			"list", "ordered_list", "table", "audio", "document", "map",
			"button_row", "embed", "embed_post", "channel"}
		allowed_blocks.add("related_articles")
		block_count = [0]
		def serialize_block(block, depth=0):
			if depth > 32:
				raise ValueError("rich page blocks are nested too deeply")
			block_count[0] += 1
			if block_count[0] > 500:
				raise ValueError("rich message has too many blocks")
			if not isinstance(block, _PageBlock) or block.kind not in allowed_blocks:
				raise ValueError("unsupported PageBlock constructor")
			if block.kind == "unsupported":
				return {"kind": "unsupported"}
			if block.kind == "divider":
				return {"kind": "divider"}
			if block.kind == "anchor":
				if not isinstance(block.name, str):
					raise ValueError("anchor name must be a string")
				return {"kind": "anchor", "name": block.name}
			if block.kind == "math":
				if not isinstance(block.source, str):
					raise ValueError("math source must be a string")
				return {"kind": "math", "source": block.source}
			if block.kind == "cover":
				return {"kind": "cover",
					"cover": serialize_block(block.cover, depth + 1)}
			if block.kind in {"details", "blockquote_blocks"}:
				if type(block.open if block.kind == "details" else block.collapsed) is not bool:
					raise ValueError("collapsible page block flag must be a boolean")
				if len(block.blocks) > 500:
					raise ValueError("rich message has too many nested blocks")
				nested = [serialize_block(item, depth + 1) for item in block.blocks]
				if block.kind == "details":
					return {"kind": "details", "open": block.open,
						"title": serialize_text(block.title), "blocks": nested}
				return {"kind": "blockquote_blocks", "collapsed": block.collapsed,
					"caption": serialize_text(block.caption), "blocks": nested}
			if block.kind in {"collage", "slideshow"}:
				if len(block.items) > 500:
					raise ValueError("rich message has too many grouped blocks")
				return {"kind": block.kind,
					"items": [serialize_block(item, depth + 1) for item in block.items],
					"caption": serialize_caption(block.caption)}
			if block.kind in {"list", "ordered_list"}:
				if len(block.items) > 500:
					raise ValueError("rich message has too many list items")
				items = []
				ordered = block.kind == "ordered_list"
				for item in block.items:
					if not isinstance(item, _PageListItem) or type(item.checkbox) is not bool or type(item.checked) is not bool:
						raise ValueError("invalid rich page list item")
					if item.kind not in {"text", "blocks", "ordered_text", "ordered_blocks"}:
						raise ValueError("unsupported rich page list item constructor")
					if ordered != item.kind.startswith("ordered_"):
						raise ValueError("list item constructor does not match list type")
					if item.kind.endswith("blocks"):
						if len(item.blocks) > 500:
							raise ValueError("rich list item has too many blocks")
						serialized = {"kind": item.kind, "checkbox": item.checkbox,
							"checked": item.checked,
							"blocks": [serialize_block(child, depth + 1) for child in item.blocks]}
					else:
						serialized = {"kind": item.kind, "checkbox": item.checkbox,
							"checked": item.checked, "text": serialize_text(item.text)}
					if ordered:
						if item.num is not None and not isinstance(item.num, str):
							raise ValueError("ordered list item num must be a string")
						if item.value is not None and (isinstance(item.value, bool)
								or not isinstance(item.value, int)
								or not -2147483648 <= item.value <= 2147483647):
							raise ValueError("ordered list item value must be signed 32-bit")
						if item.type is not None and not isinstance(item.type, str):
							raise ValueError("ordered list item type must be a string")
						serialized.update(num=item.num, value=item.value, type=item.type)
					items.append(serialized)
				if not ordered:
					return {"kind": "list", "items": items}
				if type(block.reversed) is not bool:
					raise ValueError("ordered list reversed must be a boolean")
				if block.start is not None and (isinstance(block.start, bool)
						or not isinstance(block.start, int)
						or not -2147483648 <= block.start <= 2147483647):
					raise ValueError("ordered list start must be signed 32-bit")
				if block.type is not None and not isinstance(block.type, str):
					raise ValueError("ordered list type must be a string")
				return {"kind": "ordered_list", "items": items,
					"reversed": block.reversed, "start": block.start,
					"type": block.type}
			if block.kind == "table":
				if len(block.rows) > 500:
					raise ValueError("rich table has too many rows")
				for flag in (block.bordered, block.striped, block.compact):
					if type(flag) is not bool:
						raise ValueError("table flags must be booleans")
				rows = []
				for row in block.rows:
					if not isinstance(row, _PageTableRow) or len(row.cells) > 500:
						raise ValueError("invalid rich page table row")
					cells = []
					for cell in row.cells:
						if not isinstance(cell, _PageTableCell):
							raise ValueError("invalid rich page table cell")
						flags = (cell.header, cell.align_center, cell.align_right,
							cell.valign_middle, cell.valign_bottom)
						if any(type(flag) is not bool for flag in flags):
							raise ValueError("table cell flags must be booleans")
						for span in (cell.colspan, cell.rowspan):
							if (isinstance(span, bool) or not isinstance(span, int)
									or not 1 <= span <= 2147483647):
								raise ValueError("table cell spans must be positive signed 32-bit values")
						cells.append({"header": cell.header,
							"align_center": cell.align_center,
							"align_right": cell.align_right,
							"valign_middle": cell.valign_middle,
							"valign_bottom": cell.valign_bottom,
							"text": serialize_text(cell.text) if cell.text is not None else {"kind": "empty"},
							"colspan": cell.colspan, "rowspan": cell.rowspan})
					rows.append(cells)
				return {"kind": "table", "title": serialize_text(block.title),
					"bordered": block.bordered, "striped": block.striped,
					"compact": block.compact, "rows": rows}
			if block.kind in {"audio", "document"}:
				media_id = block.audio_id if block.kind == "audio" else block.document_id
				if (isinstance(media_id, bool) or not isinstance(media_id, int)
						or media_id <= 0 or media_id not in document_ids):
					raise ValueError("audio/document page block requires a referenced document")
				return {"kind": block.kind, "media_id": str(media_id),
					"caption": serialize_caption(block.caption)}
			if block.kind == "map":
				if (isinstance(block.latitude, bool)
						or not isinstance(block.latitude, (int, float))
						or not math.isfinite(block.latitude)
						or not -90 <= block.latitude <= 90
						or isinstance(block.longitude, bool)
						or not isinstance(block.longitude, (int, float))
						or not math.isfinite(block.longitude)
						or not -180 <= block.longitude <= 180):
					raise ValueError("map coordinates are invalid")
				for size in (block.zoom, block.width, block.height):
					if (isinstance(size, bool) or not isinstance(size, int)
							or not 0 <= size <= 2147483647):
						raise ValueError("map dimensions and zoom must be non-negative signed 32-bit values")
				if block.zoom == 0:
					raise ValueError("map zoom must be positive")
				return {"kind": "map", "latitude": float(block.latitude),
					"longitude": float(block.longitude), "zoom": block.zoom,
					"width": block.width, "height": block.height,
					"caption": serialize_caption(block.caption)}
			if block.kind == "button_row":
				if (block.alignment not in {"left", "center", "right", "stretch"}
						or not block.buttons or len(block.buttons) > 100):
					raise ValueError("button row alignment or button count is invalid")
				buttons = []
				for button in block.buttons:
					if not isinstance(button, _PageButton):
						raise ValueError("button row contains an invalid PageButton")
					if not isinstance(button.text, _RichText):
						raise ValueError("page button text must be RichText")
					style = button.style
					if style is not None:
						if not isinstance(style, _RichButtonStyle):
							raise ValueError("page button style must be RichButtonStyle")
						for name in ("bg_primary", "bg_danger", "bg_success", "link"):
							if type(getattr(style, name)) is not bool:
								raise ValueError("rich button style flags must be booleans")
					proxy = _KeyboardInlineButton("button", button.type)
					if style is not None:
						proxy.style = _KeyboardButtonStyle()
						proxy.style.bg_primary = style.bg_primary
						proxy.style.bg_danger = style.bg_danger
						proxy.style.bg_success = style.bg_success
					markup = _ReplyInlineMarkup()
					row = _KeyboardInlineButtonRow()
					row.buttons.add(proxy)
					markup.rows.add(row)
					encoded = _rpc_reply_markup(markup)["rows"][0][0]
					encoded.pop("styled", None)
					encoded.pop("bg_primary", None)
					encoded.pop("bg_danger", None)
					encoded.pop("bg_success", None)
					encoded.pop("icon", None)
					encoded["text"] = serialize_text(button.text)
					if style is not None:
						encoded["style"] = {"bg_primary": style.bg_primary,
							"bg_danger": style.bg_danger,
							"bg_success": style.bg_success, "link": style.link}
					buttons.append(encoded)
				return {"kind": "button_row", "alignment": block.alignment,
					"buttons": buttons}
			if block.kind == "embed":
				if type(block.full_width) is not bool or type(block.allow_scrolling) is not bool:
					raise ValueError("embed flags must be booleans")
				for field in ("url", "html"):
					if getattr(block, field) is not None and not isinstance(getattr(block, field), str):
						raise ValueError("embed URL and HTML must be strings or None")
				poster = block.poster_photo_id
				if poster is not None and (isinstance(poster, bool)
						or not isinstance(poster, int) or poster <= 0
						or poster not in photo_ids):
					raise ValueError("embed poster must reference an uploaded photo")
				if (isinstance(block.width, bool) or not isinstance(block.width, int)
						or isinstance(block.height, bool) or not isinstance(block.height, int)
						or not 0 <= block.width <= 2147483647
						or not 0 <= block.height <= 2147483647):
					raise ValueError("embed dimensions must be non-negative signed 32-bit values")
				if block.width == 0 and block.height == 0:
					width = height = None
				elif block.width == 0 or block.height == 0:
					raise ValueError("embed width and height must be a positive signed 32-bit pair")
				else:
					width, height = block.width, block.height
				return {"kind": "embed", "full_width": block.full_width,
					"allow_scrolling": block.allow_scrolling, "url": block.url,
					"html": block.html,
					"poster_photo_id": str(poster) if poster is not None else None,
					"width": width, "height": height,
					"caption": serialize_caption(block.caption)}
			if block.kind == "embed_post":
				if not isinstance(block.url, str) or not isinstance(block.author, str):
					raise ValueError("embedded post URL and author must be strings")
				for identity in (block.webpage_id, block.author_photo_id):
					if (isinstance(identity, bool) or not isinstance(identity, int)
							or not -9223372036854775808 <= identity <= 9223372036854775807):
						raise ValueError("embedded post IDs must be signed 64-bit integers")
				if (isinstance(block.date, bool) or not isinstance(block.date, int)
						or not -2147483648 <= block.date <= 2147483647):
					raise ValueError("embedded post date must be signed 32-bit")
				if block.author_photo_id > 0 and block.author_photo_id not in photo_ids:
					raise ValueError("embedded post author photo must reference an uploaded photo")
				if len(block.blocks) > 500:
					raise ValueError("embedded post has too many blocks")
				return {"kind": "embed_post", "url": block.url,
					"webpage_id": str(block.webpage_id),
					"author_photo_id": str(block.author_photo_id),
					"author": block.author, "date": block.date,
					"blocks": [serialize_block(child, depth + 1) for child in block.blocks],
					"caption": serialize_caption(block.caption)}
			if block.kind == "related_articles":
				if len(block.articles) > 500:
					raise ValueError("related articles block has too many articles")
				articles = []
				for article in block.articles:
					if not isinstance(article, _PageRelatedArticle):
						raise ValueError("related articles contains an invalid article")
					if (not isinstance(article.url, str)
							or isinstance(article.webpage_id, bool)
							or not isinstance(article.webpage_id, int)
							or not -9223372036854775808 <= article.webpage_id <= 9223372036854775807):
						raise ValueError("related article URL or webpage ID is invalid")
					for field in ("title", "description", "author"):
						if getattr(article, field) is not None and not isinstance(getattr(article, field), str):
							raise ValueError("related article metadata must be strings or None")
					photo_id = article.photo_id
					if photo_id is not None and (isinstance(photo_id, bool)
							or not isinstance(photo_id, int) or photo_id <= 0
							or photo_id not in photo_ids):
						raise ValueError("related article photo must reference an uploaded photo")
					published_date = article.published_date
					if published_date is not None and (isinstance(published_date, bool)
							or not isinstance(published_date, int)
							or not -2147483648 <= published_date <= 2147483647):
						raise ValueError("related article date must be signed 32-bit")
					articles.append({"url": article.url,
						"webpage_id": str(article.webpage_id),
						"title": article.title, "description": article.description,
						"photo_id": str(photo_id) if photo_id is not None else None,
						"author": article.author, "published_date": published_date})
				return {"kind": "related_articles", "title": serialize_text(block.title),
					"articles": articles}
			if block.kind == "channel":
				return {"kind": "channel", "channel": serialize_chat(block.channel)}
			if block.kind == "photo":
				photo_id = block.photo_id
				if (isinstance(photo_id, bool) or not isinstance(photo_id, int)
						or photo_id <= 0 or photo_id not in photo_ids
						or type(block.spoiler) is not bool):
					raise ValueError("photo page block requires photo_id and spoiler flag")
				caption = block.caption
				part = {"kind": "photo", "photo_id": str(photo_id),
					"spoiler": block.spoiler,
					"caption": serialize_caption(caption)}
			elif block.kind == "video":
				video_id = block.video_id
				if (isinstance(video_id, bool) or not isinstance(video_id, int)
						or video_id <= 0 or video_id not in document_ids
						or type(block.spoiler) is not bool
						or type(block.autoplay) is not bool
						or type(block.loop) is not bool):
					raise ValueError("video page block requires a document ID and boolean flags")
				part = {"kind": "video", "video_id": str(video_id),
					"spoiler": block.spoiler, "autoplay": block.autoplay,
					"loop": block.loop, "caption": serialize_caption(block.caption)}
			elif block.kind in {"blockquote", "pullquote"}:
				part = {"kind": block.kind, "text": serialize_text(block.text),
					"caption": serialize_text(block.caption)}
				if block.kind == "blockquote":
					if type(block.collapsed) is not bool:
						raise ValueError("blockquote collapsed must be a boolean")
					part["collapsed"] = block.collapsed
			elif block.kind == "author_date":
				published_date = block.published_date
				if (isinstance(published_date, bool)
						or not isinstance(published_date, int)
						or not -2147483648 <= published_date <= 2147483647):
					raise ValueError("author/date block timestamp must be signed 32-bit")
				part = {"kind": "author_date",
					"author": serialize_text(block.author),
					"published_date": published_date}
			else:
				part = {"kind": block.kind, "text": serialize_text(block.text)}
			if block.kind == "preformatted":
				if not isinstance(block.language, str):
					raise ValueError("preformatted block language must be a string")
				part["language"] = block.language
			return part
		for block in rich.blocks:
			blocks.append(serialize_block(block))
		return {"format": "blocks", "blocks": blocks, "rtl": rich.rtl,
			"noautolink": rich.noautolink, "files": [],
			"photos": photos, "documents": documents, "users": users}
	if not isinstance(rich.text, str):
		raise ValueError("rich message source must be a string")
	files = []
	for item in rich.files:
		if not isinstance(item, _InputRichFile) or item.kind not in ("photo", "document"):
			raise ValueError("rich message files must be InputRichFilePhoto or Document")
		placeholder = item.id
		media = getattr(item, item.kind, None)
		media_id = getattr(media, "id", None)
		media_hash = getattr(media, "access_hash", None)
		file_reference = getattr(media, "file_reference", b"")
		if (not isinstance(placeholder, str) or not placeholder
				or isinstance(media_id, bool) or not isinstance(media_id, int)
				or media_id <= 0 or isinstance(media_hash, bool)
				or not isinstance(media_hash, int)
				or not -9223372036854775808 <= media_hash <= 9223372036854775807):
			raise ValueError("rich message file has an invalid placeholder or input media")
		if isinstance(file_reference, (bytes, bytearray, memoryview)):
			file_reference = bytes(file_reference)
		elif isinstance(file_reference, (list, tuple)) and all(
				isinstance(value, int) and not isinstance(value, bool)
				and 0 <= value <= 255 for value in file_reference):
			file_reference = bytes(file_reference)
		else:
			raise ValueError("rich message file_reference must be bytes")
		files.append({"kind": item.kind, "placeholder": placeholder,
			"id": media_id, "access_hash": str(media_hash),
			"file_reference": b64encode(file_reference).decode("ascii")})
	return {"format": rich.format, "text": rich.text, "rtl": rich.rtl,
		"noautolink": rich.noautolink, "files": files}


def _rpc_entities(values):
	entities = []
	for entity in values:
		kind = getattr(entity, "kind", None)
		if kind not in {"bold", "italic", "underline", "strike", "code", "pre",
				"spoiler", "blockquote", "text_link", "custom_emoji", "url",
				"email", "mention", "hashtag", "bot_command", "phone", "cashtag"}:
			raise ValueError("sendMedia contains an unsupported message entity")
		part = {"type": kind, "offset": getattr(entity, "offset", None),
			"length": getattr(entity, "length", None)}
		if kind == "pre":
			part["language"] = getattr(entity, "language", "")
		elif kind == "blockquote":
			part["collapsed"] = bool(getattr(entity, "collapsed", False))
		elif kind == "text_link":
			part["url"] = getattr(entity, "url", "")
		elif kind == "custom_emoji":
			part["document_id"] = getattr(entity, "document_id", 0)
		entities.append(part)
	return entities


def _rpc_reply_markup(markup):
	from base64 import b64encode
	from android_telegram import (
		_InlineButtonTypeBuy, _InlineButtonTypeCallback,
		_InlineButtonTypeCopy, _InlineButtonTypeDisabled,
		_InlineButtonTypeGame, _InlineButtonTypeSwitchInline,
		_InlineButtonTypeUrl, _InlineButtonTypeUrlAuth,
		_InlineButtonTypeUserProfile, _InlineButtonTypeWebView,
		_InlineQueryPeerType, _KeyboardButtonStyle,
		_KeyboardInlineButton, _KeyboardInlineButtonRow, _ReplyInlineMarkup)
	if not isinstance(markup, _ReplyInlineMarkup):
		raise TypeError("replyMarkup must be a supported TLRPC reply markup")
	rows = []
	button_count = 0
	for row in markup.rows:
		if not isinstance(row, _KeyboardInlineButtonRow):
			raise TypeError("replyMarkup rows must be KeyboardInlineButtonRow")
		buttons = []
		for button in row.buttons:
			button_count += 1
			if button_count > 100:
				raise ValueError("replyMarkup cannot contain more than 100 buttons")
			if not isinstance(button, _KeyboardInlineButton):
				raise TypeError("replyMarkup buttons must be KeyboardInlineButton")
			if not isinstance(button.text, str) or not button.text.strip() \
					or len(button.text) > 64:
				raise ValueError("inline keyboard button text must contain 1..64 characters")
			target = button.type
			if isinstance(target, _InlineButtonTypeUrl):
				if not isinstance(target.url, str) or not target.url:
					raise ValueError("inline URL button requires a non-empty URL")
				encoded = {"kind": "url", "url": target.url}
			elif isinstance(target, _InlineButtonTypeUrlAuth):
				if not isinstance(target.url, str) or not target.url:
					raise ValueError("URL-auth button requires a non-empty URL")
				fwd_text = target.fwd_text
				if fwd_text is not None and not isinstance(fwd_text, str):
					raise ValueError("URL-auth forward text must be a string or None")
				button_id = target.button_id
				if isinstance(button_id, bool) or not isinstance(button_id, int) \
						or not -2147483648 <= button_id <= 2147483647:
					raise ValueError("URL-auth button id must be a signed 32-bit integer")
				encoded = {"kind": "url_auth", "url": target.url,
					"fwd_text": fwd_text, "button_id": button_id}
			elif isinstance(target, _InlineButtonTypeWebView):
				if not isinstance(target.url, str) or not target.url:
					raise ValueError("webview button requires a non-empty URL")
				encoded = {"kind": "webview", "url": target.url}
			elif isinstance(target, _InlineButtonTypeCallback):
				data = target.data
				if isinstance(data, (bytearray, memoryview)):
					data = bytes(data)
				if not isinstance(data, bytes) or not 1 <= len(data) <= 64:
					raise ValueError("callback button data must contain 1..64 bytes")
				requires_password = target.requires_password
				if type(requires_password) is not bool:
					raise ValueError("callback requires_password must be a bool")
				encoded = {"kind": "callback",
					"data": b64encode(data).decode("ascii"),
					"requires_password": requires_password}
			elif isinstance(target, (_InlineButtonTypeGame, _InlineButtonTypeBuy,
					_InlineButtonTypeDisabled)):
				encoded = {"kind": target.kind}
			elif isinstance(target, _InlineButtonTypeCopy):
				if not isinstance(target.copy_text, str) or not target.copy_text:
					raise ValueError("copy button requires non-empty text")
				encoded = {"kind": "copy", "copy_text": target.copy_text}
			elif isinstance(target, _InlineButtonTypeUserProfile):
				user_id = target.user_id
				if isinstance(user_id, bool) or not isinstance(user_id, int) \
						or user_id <= 0 or user_id > 9223372036854775807:
					raise ValueError("user-profile button requires a positive 64-bit user id")
				encoded = {"kind": "user_profile", "user_id": str(user_id)}
			elif isinstance(target, _InlineButtonTypeSwitchInline):
				if not isinstance(target.query, str) or type(target.same_peer) is not bool:
					raise ValueError("switch-inline button query and same_peer are invalid")
				peer_types = []
				for peer_type in target.peer_types:
					if not isinstance(peer_type, _InlineQueryPeerType) or peer_type.kind not in {
							"same_bot_pm", "pm", "chat", "megagroup", "broadcast", "bot_pm"}:
						raise ValueError("switch-inline button contains an unsupported peer type")
					peer_types.append(peer_type.kind)
				encoded = {"kind": "switch_inline", "query": target.query,
					"same_peer": target.same_peer, "peer_types": peer_types}
			else:
				raise ValueError("replyMarkup button type is not supported")
			part = {"text": button.text, **encoded}
			style = button.style
			if style is not None:
				if not isinstance(style, _KeyboardButtonStyle):
					raise TypeError("button style must be KeyboardButtonStyle")
				for name in ("bg_primary", "bg_danger", "bg_success"):
					value = getattr(style, name)
					if type(value) is not bool:
						raise ValueError(f"button style {name} must be a bool")
					part[name] = value
				if style.icon is not None:
					icon = style.icon
					if isinstance(icon, bool) or not isinstance(icon, int) \
							or not -9223372036854775808 <= icon <= 9223372036854775807:
						raise ValueError("button style icon must be a signed 64-bit document id")
					part["icon"] = str(icon)
				part["styled"] = True
			buttons.append(part)
		if not buttons:
			raise ValueError("replyMarkup rows cannot be empty")
		rows.append(buttons)
	if not rows or len(rows) > 100:
		raise ValueError("replyMarkup must contain 1..100 button rows")
	return {"kind": "inline", "rows": rows}


def _rpc_reply_to(request):
	reply = getattr(request, "reply_to", None)
	if reply is None:
		return None
	message_id = getattr(reply, "reply_to_msg_id", 0)
	top_id = getattr(reply, "top_msg_id", 0)
	if (isinstance(message_id, bool) or not isinstance(message_id, int)
			or message_id <= 0 or isinstance(top_id, bool)
			or not isinstance(top_id, int) or top_id < 0
			or top_id > 2147483647):
		raise ValueError("sendMedia reply_to is invalid")
	return {"message_id": message_id, "top_id": top_id}


def send_request(request, fn, *, account=None):
	"""Send supported MTProto requests through the selected desktop account."""
	from android_telegram import TLRequest
	if not isinstance(request, TLRequest):
		raise TypeError("send_request expects a supported Telegram request object")
	if not isinstance(fn, RequestCallback) and not callable(fn):
		raise TypeError("fn must be callable or RequestCallback")
	account = _resolve_account(account)
	if isinstance(account, bool) or not isinstance(account, int) or account < 0:
		raise ValueError("send_request requires a non-negative Telegram account index")
	if request.method == "messages.sendMedia":
		message = getattr(request, "message", "")
		if not isinstance(message, str):
			raise ValueError("messages.sendMedia message must be a string")
		random_id = getattr(request, "random_id", 0)
		if isinstance(random_id, bool) or not isinstance(random_id, int):
			raise ValueError("messages.sendMedia random_id must be an integer")
		if not random_id:
			import secrets
			random_id = secrets.randbits(63) or 1
		params = {"peer": _rpc_input_peer(request.peer, "messages.sendMedia",
			allow_dialog=True),
			"media": _rpc_media(request.media), "message": message,
			"random_id": str(random_id)}
		params.update(_rpc_boolean_request_flags(request,
			"messages.sendMedia", ("silent", "background", "clear_draft",
				"noforwards", "update_stickersets_order", "invert_media",
				"allow_paid_floodskip")))
		params.update(_rpc_send_aux_fields(request, "messages.sendMedia"))
		params.update(_rpc_suggested_post(request, "messages.sendMedia"))
		notify = getattr(request, "notify", None)
		if notify is not None:
			if type(notify) is not bool:
				raise ValueError("messages.sendMedia notify must be a boolean")
			params["notify"] = notify
		for attribute, key in (("schedule_date", "schedule_date"),
				("schedule_repeat_period", "schedule_repeat_period")):
			value = getattr(request, attribute, 0)
			if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 2147483647:
				raise ValueError(f"messages.sendMedia {key} must be a non-negative 32-bit integer")
			if value:
				params[key] = value
		if params.get("schedule_repeat_period") and not params.get("schedule_date"):
			raise ValueError("schedule_repeat_period requires schedule_date")
		reply_markup = getattr(request, "reply_markup", None)
		if reply_markup is not None:
			params["reply_markup"] = _rpc_reply_markup(reply_markup)
		entities = _rpc_entities(getattr(request, "entities", ()))
		if entities:
			params["entities"] = entities
		reply_to = _rpc_reply_to(request)
		if reply_to:
			params["reply_to"] = reply_to
	elif request.method == "messages.sendMultiMedia":
		items = list(getattr(request, "multi_media", ()))
		if not 1 <= len(items) <= 10:
			raise ValueError("messages.sendMultiMedia requires 1 to 10 media items")
		serialized = []
		for item in items:
			message = getattr(item, "message", "")
			if not isinstance(message, str):
				raise ValueError("InputSingleMedia message must be a string")
			random_id = getattr(item, "random_id", 0)
			if isinstance(random_id, bool) or not isinstance(random_id, int):
				raise ValueError("InputSingleMedia random_id must be an integer")
			if not random_id:
				import secrets
				random_id = secrets.randbits(63) or 1
			entry = {"media": _rpc_media(getattr(item, "media", None)),
				"message": message, "random_id": str(random_id)}
			entities = _rpc_entities(getattr(item, "entities", ()))
			if entities:
				entry["entities"] = entities
			serialized.append(entry)
		params = {"peer": _rpc_input_peer(request.peer, "messages.sendMultiMedia"),
			"multi_media": serialized}
		params.update(_rpc_boolean_request_flags(request,
			"messages.sendMultiMedia", ("silent", "background", "clear_draft",
				"noforwards", "update_stickersets_order", "invert_media",
				"allow_paid_floodskip")))
		params.update(_rpc_send_aux_fields(request, "messages.sendMultiMedia"))
		params.update(_rpc_schedule_fields(request, "messages.sendMultiMedia"))
		reply_to = _rpc_reply_to(request)
		if reply_to:
			params["reply_to"] = reply_to
	elif request.method == "channels.getFullChannel":
		channel = getattr(request, "channel", None)
		if channel is None:
			raise ValueError("channels.getFullChannel requires channel")
		params = {"channel_id": int(channel.channel_id),
			"access_hash": str(int(channel.access_hash))}
	elif request.method == "channels.joinChannel":
		channel = getattr(request, "channel", None)
		channel_id = getattr(channel, "channel_id", None)
		access_hash = getattr(channel, "access_hash", None)
		if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
				or channel_id <= 0 or isinstance(access_hash, bool)
				or not isinstance(access_hash, int)
				or not -9223372036854775808 <= access_hash <= 9223372036854775807):
			raise ValueError("channels.joinChannel requires a valid InputChannel")
		params = {"channel_id": channel_id, "access_hash": str(access_hash)}
	elif request.method == "messages.getFullChat":
		chat_id = request.chat_id
		if isinstance(chat_id, bool) or not isinstance(chat_id, int) or chat_id <= 0:
			raise ValueError("messages.getFullChat requires a positive chat_id")
		params = {"chat_id": chat_id}
	elif request.method == "messages.getMessages":
		ids = list(getattr(request, "id", ()))
		if (not ids or len(ids) > 100 or any(
				isinstance(value, bool) or not isinstance(value, int)
				or not 0 < value <= 2147483647 for value in ids)):
			raise ValueError("messages.getMessages requires 1 to 100 positive message ids")
		params = {"id": ids}
	elif request.method == "messages.checkChatInvite":
		invite_hash = getattr(request, "hash", None)
		if isinstance(invite_hash, str) and invite_hash.startswith("+"):
			invite_hash = invite_hash[1:]
		if not isinstance(invite_hash, str) or not invite_hash or len(invite_hash) > 256:
			raise ValueError("messages.checkChatInvite requires a valid invite hash")
		params = {"hash": invite_hash}
	elif request.method == "contacts.getContacts":
		hash_value = getattr(request, "hash", 0)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("contacts.getContacts hash must be a signed 64-bit integer")
		params = {"hash": str(hash_value)}
	elif request.method == "contacts.search":
		query = getattr(request, "q", None)
		limit = getattr(request, "limit", None)
		if not isinstance(query, str):
			raise ValueError("contacts.search q must be a string")
		if (isinstance(limit, bool) or not isinstance(limit, int)
				or not 1 <= limit <= 100):
			raise ValueError("contacts.search limit must be between 1 and 100")
		params = {"q": query, "limit": limit}
	elif request.method == "contacts.resolveUsername":
		username = getattr(request, "username", None)
		if not isinstance(username, str) or not username.strip().lstrip("@"):
			raise ValueError("contacts.resolveUsername username must not be empty")
		username = username.strip().lstrip("@")
		params = {"username": username}
		referer = getattr(request, "referer", None)
		if referer is not None:
			if not isinstance(referer, str):
				raise ValueError("contacts.resolveUsername referer must be a string or None")
			params["referer"] = referer
	elif request.method == "contacts.resolvePhone":
		phone = getattr(request, "phone", None)
		if not isinstance(phone, str) or not phone.strip():
			raise ValueError("contacts.resolvePhone phone must not be empty")
		params = {"phone": phone.strip()}
	elif request.method == "contacts.getBlocked":
		offset = getattr(request, "offset", None)
		limit = getattr(request, "limit", None)
		my_stories_from = getattr(request, "my_stories_from", False)
		if (isinstance(offset, bool) or not isinstance(offset, int)
				or not 0 <= offset <= 2147483647):
			raise ValueError("contacts.getBlocked offset must be non-negative")
		if (isinstance(limit, bool) or not isinstance(limit, int)
				or not 1 <= limit <= 100):
			raise ValueError("contacts.getBlocked limit must be between 1 and 100")
		if type(my_stories_from) is not bool:
			raise ValueError("contacts.getBlocked my_stories_from must be a boolean")
		params = {"offset": offset, "limit": limit,
			"my_stories_from": my_stories_from}
	elif request.method == "messages.getDialogFilters":
		params = {}
	elif request.method == "contacts.getContactIDs":
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("contacts.getContactIDs hash must be a signed 64-bit integer")
		params = {"hash": str(hash_value)}
	elif request.method == "contacts.getStatuses":
		params = {}
	elif request.method == "users.getFullUser":
		user = getattr(request, "id", None)
		kind = getattr(user, "kind", None)
		if kind == "self":
			params = {"id": {"kind": "self", "id": 0, "access_hash": "0"}}
		else:
			user_id = getattr(user, "user_id", getattr(user, "id", None))
			access_hash = getattr(user, "access_hash", None)
			if (kind != "user" or isinstance(user_id, bool)
					or not isinstance(user_id, int) or user_id <= 0
					or isinstance(access_hash, bool) or not isinstance(access_hash, int)):
				raise ValueError("users.getFullUser requires a valid InputUser")
			params = {"id": {"kind": "user", "id": user_id,
				"access_hash": str(access_hash)}}
	elif request.method == "messages.readMessageContents":
		ids = list(request.id)
		if not ids or any(isinstance(item, bool) or not isinstance(item, int)
				or item <= 0 or item > 2147483647 for item in ids):
			raise ValueError("messages.readMessageContents requires positive message ids")
		params = {"id": ids}
	elif request.method == "channels.readMessageContents":
		channel = getattr(request, "channel", None)
		channel_id = getattr(channel, "channel_id", None)
		access_hash = getattr(channel, "access_hash", None)
		ids = list(request.id)
		if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
				or channel_id <= 0 or isinstance(access_hash, bool)
				or not isinstance(access_hash, int)
				or not -9223372036854775808 <= access_hash <= 9223372036854775807
				or not ids or any(isinstance(item, bool) or not isinstance(item, int)
					or item <= 0 or item > 2147483647 for item in ids)):
			raise ValueError("channels.readMessageContents requires a valid channel and positive message ids")
		params = {"channel": {"id": channel_id,
			"access_hash": str(access_hash)}, "id": ids}
	elif request.method == "messages.getMessages":
		ids = list(request.id)
		if not ids or any(isinstance(item, bool) or not isinstance(item, int)
				or item <= 0 or item > 2147483647 for item in ids):
			raise ValueError("messages.getMessages requires positive message ids")
		params = {"id": ids}
	elif request.method == "messages.getMessageEditData":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getMessageEditData")
		message_id = getattr(request, "id", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.getMessageEditData id must be positive")
		params = {"peer": peer, "id": message_id}
	elif request.method == "messages.editMessage":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.editMessage")
		message_id = getattr(request, "id", None)
		message = getattr(request, "message", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.editMessage id must be positive")
		if not isinstance(message, str):
			raise ValueError("messages.editMessage message must be a string")
		entities = _rpc_entities(getattr(request, "entities", ()))
		params = {"peer": peer, "id": message_id, "message": message,
			"entities": entities}
		reply_markup = getattr(request, "reply_markup", None)
		if reply_markup is not None:
			params["reply_markup"] = _rpc_reply_markup(reply_markup)
	elif request.method == "messages.setTyping":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.setTyping")
		action = getattr(request, "action", None)
		action_kind = getattr(action, "kind", None)
		progress_actions = {"upload_video", "upload_audio", "upload_photo",
			"upload_document", "upload_round", "history_import"}
		plain_actions = {"typing", "cancel", "record_video", "record_audio",
			"geo_location", "choose_contact", "game_play", "record_round",
			"choose_sticker", "speaking_in_group_call", "text_draft",
			"rich_draft", "stop_draft"}
		if action_kind not in progress_actions | plain_actions:
			raise ValueError("messages.setTyping action is unsupported")
		progress = getattr(action, "progress", 0)
		if (isinstance(progress, bool) or not isinstance(progress, int)
				or not 0 <= progress <= 100):
			raise ValueError("messages.setTyping progress must be between 0 and 100")
		top_msg_id = getattr(request, "top_msg_id", 0)
		if (isinstance(top_msg_id, bool) or not isinstance(top_msg_id, int)
				or not 0 <= top_msg_id <= 2147483647):
			raise ValueError("messages.setTyping top_msg_id is invalid")
		params = {"peer": peer, "action": action_kind}
		if action_kind in progress_actions:
			params["progress"] = progress
		elif action_kind == "text_draft":
			can_stop = getattr(action, "can_stop", False)
			keep_on_stop = getattr(action, "keep_on_stop", False)
			draft = getattr(action, "text", None)
			if type(can_stop) is not bool or type(keep_on_stop) is not bool:
				raise ValueError("text draft flags must be booleans")
			draft_text = getattr(draft, "text", None)
			if not isinstance(draft_text, str):
				raise ValueError("text draft requires TextWithEntities")
			random_id = getattr(action, "random_id", 0)
			if (isinstance(random_id, bool) or not isinstance(random_id, int)
					or not -9223372036854775808 <= random_id <= 9223372036854775807):
				raise ValueError("text draft random_id must be a signed 64-bit integer")
			params.update({"can_stop": can_stop, "keep_on_stop": keep_on_stop,
				"random_id": str(random_id), "text": draft_text,
				"entities": _rpc_entities(getattr(draft, "entities", ()))})
		elif action_kind == "stop_draft":
			random_id = getattr(action, "random_id", 0)
			if (isinstance(random_id, bool) or not isinstance(random_id, int)
					or not -9223372036854775808 <= random_id <= 9223372036854775807):
				raise ValueError("stop draft random_id must be a signed 64-bit integer")
			params["random_id"] = str(random_id)
		elif action_kind == "rich_draft":
			rich = getattr(action, "rich_message", None)
			payload = _rpc_rich_message(rich)
			if payload["format"] == "blocks" and (
					payload["photos"] or payload["documents"] or payload["users"]):
				raise ValueError("rich draft block media and user references are unsupported")
			can_stop = getattr(action, "can_stop", False)
			keep_on_stop = getattr(action, "keep_on_stop", False)
			random_id = getattr(action, "random_id", 0)
			if type(can_stop) is not bool or type(keep_on_stop) is not bool:
				raise ValueError("rich draft flags must be booleans")
			if (isinstance(random_id, bool) or not isinstance(random_id, int)
					or not -9223372036854775808 <= random_id <= 9223372036854775807):
				raise ValueError("rich draft random_id must be a signed 64-bit integer")
			params.update({"can_stop": can_stop, "keep_on_stop": keep_on_stop,
				"random_id": str(random_id), "rich_format": payload["format"],
				"rtl": payload["rtl"], "noautolink": payload["noautolink"],
				"files": payload["files"]})
			if "text" in payload:
				params["rich_text"] = payload["text"]
			if "blocks" in payload:
				params["rich_blocks"] = payload["blocks"]
		if top_msg_id:
			params["top_msg_id"] = top_msg_id
	elif request.method == "channels.getMessages":
		channel = getattr(request, "channel", None)
		channel_id = getattr(channel, "channel_id", None)
		access_hash = getattr(channel, "access_hash", None)
		if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
				or channel_id <= 0 or isinstance(access_hash, bool)
				or not isinstance(access_hash, int)):
			raise ValueError("channels.getMessages requires a valid InputChannel")
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0 or item > 2147483647
				for item in ids):
			raise ValueError("channels.getMessages requires 1 to 100 positive message ids")
		params = {"channel_id": channel_id,
			"access_hash": str(access_hash), "id": ids}
	elif request.method == "messages.sendVote":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.sendVote")
		msg_id = getattr(request, "msg_id", None)
		if (isinstance(msg_id, bool) or not isinstance(msg_id, int)
				or not 0 < msg_id <= 2147483647):
			raise ValueError("messages.sendVote msg_id must be positive")
		options = list(getattr(request, "options", ()))
		if not options or len(options) > 10:
			raise ValueError("messages.sendVote requires 1 to 10 poll options")
		encoded_options = []
		for option in options:
			if isinstance(option, (bytes, bytearray, memoryview)):
				value = bytes(option)
			elif isinstance(option, (list, tuple)) and all(
					isinstance(byte, int) and not isinstance(byte, bool)
					and 0 <= byte <= 255 for byte in option):
				value = bytes(option)
			else:
				raise ValueError("messages.sendVote options must be byte strings")
			if not value or len(value) > 64:
				raise ValueError("messages.sendVote option identifiers must contain 1 to 64 bytes")
			encoded_options.append(b64encode(value).decode("ascii"))
		params = {"peer": peer, "msg_id": msg_id, "options": encoded_options}
	elif request.method == "messages.getPollResults":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getPollResults")
		msg_id = getattr(request, "msg_id", None)
		poll_hash = getattr(request, "poll_hash", 0)
		if (isinstance(msg_id, bool) or not isinstance(msg_id, int)
				or not 0 < msg_id <= 2147483647):
			raise ValueError("messages.getPollResults msg_id must be positive")
		if (isinstance(poll_hash, bool) or not isinstance(poll_hash, int)
				or not -9223372036854775808 <= poll_hash <= 9223372036854775807):
			raise ValueError("messages.getPollResults poll_hash must be a signed 64-bit integer")
		params = {"peer": peer, "msg_id": msg_id, "poll_hash": str(poll_hash)}
	elif request.method == "messages.getDialogUnreadMarks":
		params = {}
		parent_peer = getattr(request, "parent_peer", None)
		if parent_peer is not None:
			params["parent_peer"] = _rpc_input_peer(parent_peer,
				"messages.getDialogUnreadMarks parent_peer")
	elif request.method == "messages.getForumTopics":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getForumTopics")
		params = {"peer": peer}
		q = getattr(request, "q", None)
		if q is not None:
			if not isinstance(q, str) or len(q) > 255:
				raise ValueError("messages.getForumTopics q is invalid")
			params["q"] = q
		icon_emoji_id = getattr(request, "icon_emoji_id", None)
		if icon_emoji_id is not None:
			if (isinstance(icon_emoji_id, bool) or not isinstance(icon_emoji_id, int)
					or not -9223372036854775808 <= icon_emoji_id <= 9223372036854775807):
				raise ValueError("messages.getForumTopics icon_emoji_id is invalid")
			params["icon_emoji_id"] = str(icon_emoji_id)
		closed = getattr(request, "closed", None)
		if closed is not None:
			if type(closed) is not bool:
				raise ValueError("messages.getForumTopics closed must be boolean")
			params["closed"] = closed
		for field in ("offset_date", "offset_id", "offset_topic", "limit"):
			value = getattr(request, field, None)
			if (isinstance(value, bool) or not isinstance(value, int)
					or not 0 <= value <= 2147483647):
				raise ValueError("messages.getForumTopics " + field + " is invalid")
			params[field] = value
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getForumTopics limit must be between 1 and 100")
	elif request.method == "messages.getForumTopicsByID":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getForumTopicsByID")
		topics = list(getattr(request, "topics", ()))
		if not topics or len(topics) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or not 0 < item <= 2147483647
				for item in topics):
			raise ValueError("messages.getForumTopicsByID requires 1 to 100 positive topic ids")
		params = {"peer": peer, "topics": topics}
	elif request.method == "messages.getOnlines":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getOnlines")
		params = {"peer": peer}
	elif request.method == "messages.getBotApp":
		app = getattr(request, "app", None)
		kind = getattr(app, "kind", None)
		if kind == "id":
			app_id = getattr(app, "id", None)
			access_hash = getattr(app, "access_hash", None)
			if (isinstance(app_id, bool) or not isinstance(app_id, int)
					or app_id <= 0 or isinstance(access_hash, bool)
					or not isinstance(access_hash, int)
					or not -9223372036854775808 <= access_hash <= 9223372036854775807):
				raise ValueError("messages.getBotApp requires a valid InputBotAppID")
			app_payload = {"kind": "id", "id": app_id,
				"access_hash": str(access_hash)}
		elif kind == "short_name":
			bot = getattr(app, "bot_id", None)
			bot_id = getattr(bot, "id", None)
			bot_hash = getattr(bot, "access_hash", None)
			short_name = getattr(app, "short_name", None)
			if (isinstance(bot_id, bool) or not isinstance(bot_id, int)
					or bot_id <= 0 or isinstance(bot_hash, bool)
					or not isinstance(bot_hash, int)
					or not -9223372036854775808 <= bot_hash <= 9223372036854775807
					or not isinstance(short_name, str) or not short_name
					or len(short_name) > 64):
				raise ValueError("messages.getBotApp requires a valid short-name app")
			app_payload = {"kind": "short_name", "bot_id": bot_id,
				"bot_access_hash": str(bot_hash), "short_name": short_name}
		else:
			raise ValueError("messages.getBotApp requires an InputBotApp")
		app_hash = getattr(request, "hash", None)
		if (isinstance(app_hash, bool) or not isinstance(app_hash, int)
				or not -9223372036854775808 <= app_hash <= 9223372036854775807):
			raise ValueError("messages.getBotApp hash must be a signed 64-bit integer")
		params = {"app": app_payload, "hash": str(app_hash)}
	elif request.method == "messages.getDiscussionMessage":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getDiscussionMessage")
		msg_id = getattr(request, "msg_id", None)
		if (isinstance(msg_id, bool) or not isinstance(msg_id, int)
				or not 0 < msg_id <= 2147483647):
			raise ValueError("messages.getDiscussionMessage msg_id must be positive")
		params = {"peer": peer, "msg_id": msg_id}
	elif request.method == "messages.getBotCallbackAnswer":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getBotCallbackAnswer")
		msg_id = getattr(request, "msg_id", None)
		game = getattr(request, "game", False)
		if type(game) is not bool:
			raise ValueError("messages.getBotCallbackAnswer game must be a boolean")
		if (isinstance(msg_id, bool) or not isinstance(msg_id, int)
				or not 0 < msg_id <= 2147483647):
			raise ValueError("messages.getBotCallbackAnswer msg_id must be positive")
		data = getattr(request, "data", None)
		if data is not None:
			if isinstance(data, (bytes, bytearray, memoryview)):
				data = bytes(data)
			elif isinstance(data, (list, tuple)) and all(
					isinstance(item, int) and not isinstance(item, bool)
					and 0 <= item <= 255 for item in data):
				data = bytes(data)
			else:
				raise ValueError("messages.getBotCallbackAnswer data must be bytes")
			if not data or len(data) > 4096:
				raise ValueError("messages.getBotCallbackAnswer data must contain 1 to 4096 bytes")
		if getattr(request, "password", None) is not None:
			raise ValueError("messages.getBotCallbackAnswer password is unsupported")
		params = {"peer": peer, "msg_id": msg_id, "game": game,
			"data": b64encode(data).decode("ascii") if data is not None else None}
	elif request.method == "messages.getWebPagePreview":
		message = getattr(request, "message", None)
		if not isinstance(message, str) or not message:
			raise ValueError("messages.getWebPagePreview message must be a non-empty string")
		entities = _rpc_entities(getattr(request, "entities", ()))
		params = {"message": message, "entities": entities}
	elif request.method == "messages.getChats":
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0
				or item > 9223372036854775807 for item in ids):
			raise ValueError("messages.getChats requires 1 to 100 positive chat ids")
		params = {"id": ids}
	elif request.method == "users.getUsers":
		users = list(request.id)
		if not users or len(users) > 100:
			raise ValueError("users.getUsers requires 1 to 100 InputUser values")
		params_users = []
		for user in users:
			kind = getattr(user, "kind", None)
			if kind == "self":
				params_users.append({"kind": "self"})
				continue
			user_id = getattr(user, "user_id", getattr(user, "id", None))
			access_hash = getattr(user, "access_hash", None)
			if (kind != "user" or isinstance(user_id, bool)
					or not isinstance(user_id, int) or user_id <= 0
					or isinstance(access_hash, bool)
					or not isinstance(access_hash, int)):
				raise ValueError("users.getUsers requires valid InputUser values")
			params_users.append({"kind": "user", "id": user_id,
				"access_hash": str(access_hash)})
		params = {"id": params_users}
	elif request.method == "messages.getRecentLocations":
		peer = request.peer
		peer_kind = getattr(peer, "kind", None)
		peer_id = getattr(peer, "id", None)
		if peer_kind == "self":
			peer_id = 0
		elif peer_kind == "user":
			peer_id = getattr(peer, "user_id", peer_id)
		elif peer_kind == "chat":
			peer_id = getattr(peer, "chat_id", peer_id)
		elif peer_kind == "channel":
			peer_id = getattr(peer, "channel_id", peer_id)
		if peer is None or peer_kind not in {"self", "user", "chat", "channel"}:
			raise ValueError("messages.getRecentLocations requires an InputPeer user, chat, or channel")
		if peer_kind != "self" and (isinstance(peer_id, bool)
				or not isinstance(peer_id, int) or peer_id <= 0):
			raise ValueError("messages.getRecentLocations requires a positive peer id")
		limit = getattr(request, "limit", 100)
		hash_value = getattr(request, "hash", 0)
		if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
			raise ValueError("messages.getRecentLocations limit must be between 1 and 100")
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("messages.getRecentLocations hash must be a signed 64-bit integer")
		params = {"peer": {"kind": peer_kind, "id": peer_id,
			"access_hash": str(getattr(peer, "access_hash", 0))},
			"limit": limit, "hash": str(hash_value)}
	elif request.method == "messages.getHistory":
		peer = request.peer
		peer_kind = getattr(peer, "kind", None)
		peer_id = getattr(peer, "id", None)
		if peer_kind == "user":
			peer_id = getattr(peer, "user_id", peer_id)
		elif peer_kind == "chat":
			peer_id = getattr(peer, "chat_id", peer_id)
		elif peer_kind == "channel":
			peer_id = getattr(peer, "channel_id", peer_id)
		if peer is None or peer_kind not in {"user", "chat", "channel"}:
			raise ValueError("messages.getHistory requires an InputPeer user, chat, or channel")
		if isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
			raise ValueError("messages.getHistory requires a positive peer id")
		params = {"peer": {"kind": peer.kind, "id": peer_id,
			"access_hash": str(getattr(peer, "access_hash", 0))}}
		for field in ("offset_id", "offset_date", "add_offset", "limit", "max_id", "min_id", "hash"):
			value = getattr(request, field, 0)
			if isinstance(value, bool) or not isinstance(value, int):
				raise ValueError(f"messages.getHistory {field} must be an integer")
			params[field] = value
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getHistory limit must be between 1 and 100")
	elif request.method == "messages.getScheduledHistory":
		params = {"peer": _rpc_input_peer(request.peer,
			"messages.getScheduledHistory")}
		hash_value = getattr(request, "hash", 0)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("messages.getScheduledHistory hash must be a signed 64-bit integer")
		params["hash"] = str(hash_value)
	elif request.method == "messages.getScheduledMessages":
		peer = _rpc_input_peer(request.peer,
			"messages.getScheduledMessages")
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0 or item > 2147483647
				for item in ids):
			raise ValueError("messages.getScheduledMessages requires 1 to 100 positive message ids")
		params = {"peer": peer, "id": ids}
	elif request.method == "upload.getFile":
		location = getattr(request, "location", None)
		location_kind = getattr(location, "kind", None)
		if location is None or location_kind != "document":
			raise ValueError("upload.getFile requires an InputDocumentFileLocation")
		file_id = getattr(location, "id", None)
		access_hash = getattr(location, "access_hash", None)
		file_reference = getattr(location, "file_reference", None)
		thumb_size = getattr(location, "thumb_size", "")
		if (isinstance(file_id, bool) or not isinstance(file_id, int) or file_id <= 0
				or isinstance(access_hash, bool) or not isinstance(access_hash, int)
				or not -9223372036854775808 <= access_hash <= 9223372036854775807):
			raise ValueError("upload.getFile document id and access_hash are invalid")
		if isinstance(file_reference, (bytes, bytearray, memoryview)):
			file_reference = bytes(file_reference)
		elif isinstance(file_reference, (list, tuple)) and all(
				isinstance(value, int) and not isinstance(value, bool)
				and 0 <= value <= 255 for value in file_reference):
			file_reference = bytes(file_reference)
		else:
			raise ValueError("upload.getFile file_reference must be bytes")
		if not isinstance(thumb_size, str):
			raise ValueError("upload.getFile thumb_size must be a string")
		offset = getattr(request, "offset", None)
		limit = getattr(request, "limit", None)
		if (isinstance(offset, bool) or not isinstance(offset, int)
				or offset < 0 or offset % 1024
				or isinstance(limit, bool) or not isinstance(limit, int)
				or not 4096 <= limit <= 1024 * 1024 or limit % 1024):
			raise ValueError("upload.getFile offset and limit must be aligned to 1024 bytes")
		params = {"location": {"kind": "document", "id": file_id,
			"access_hash": str(access_hash),
			"file_reference": b64encode(file_reference).decode("ascii"),
			"thumb_size": thumb_size}, "offset": offset, "limit": limit}
	elif request.method == "messages.search":
		peer = request.peer
		peer_kind = getattr(peer, "kind", None)
		peer_id = getattr(peer, "id", None)
		if peer_kind == "user":
			peer_id = getattr(peer, "user_id", peer_id)
		elif peer_kind == "chat":
			peer_id = getattr(peer, "chat_id", peer_id)
		elif peer_kind == "channel":
			peer_id = getattr(peer, "channel_id", peer_id)
		if peer is None or peer_kind not in {"user", "chat", "channel"}:
			raise ValueError("messages.search requires an InputPeer user, chat, or channel")
		if isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
			raise ValueError("messages.search requires a positive peer id")
		query = request.q
		if not isinstance(query, str):
			raise ValueError("messages.search q must be a string")
		params = {"peer": {"kind": peer_kind, "id": peer_id,
			"access_hash": str(getattr(peer, "access_hash", 0))}, "q": query,
			"filter": _rpc_messages_filter(getattr(request, "filter", None),
				"messages.search filter")}
		for field in ("min_date", "max_date", "offset_id", "add_offset", "limit", "max_id", "min_id", "hash"):
			value = getattr(request, field, 0)
			if isinstance(value, bool) or not isinstance(value, int):
				raise ValueError(f"messages.search {field} must be an integer")
			params[field] = value
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.search limit must be between 1 and 100")
	elif request.method == "messages.searchGlobal":
		query = getattr(request, "q", None)
		if not isinstance(query, str):
			raise ValueError("messages.searchGlobal q must be a string")
		params = {"q": query, "filter": _rpc_messages_filter(
			getattr(request, "filter", None), "messages.searchGlobal filter")}
		for field in ("broadcasts_only", "groups_only", "users_only"):
			value = getattr(request, field, False)
			if not isinstance(value, bool):
				raise ValueError(f"messages.searchGlobal {field} must be a bool")
			params[field] = value
		folder_id = getattr(request, "folder_id", None)
		if folder_id is not None:
			if (isinstance(folder_id, bool) or not isinstance(folder_id, int)
					or not 0 <= folder_id <= 2147483647):
				raise ValueError("messages.searchGlobal folder_id is invalid")
		params["folder_id"] = folder_id
		community = getattr(request, "community", None)
		if community is None:
			params["community"] = None
		else:
			channel_id = getattr(community, "channel_id", None)
			access_hash = getattr(community, "access_hash", None)
			if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
					or channel_id <= 0 or isinstance(access_hash, bool)
					or not isinstance(access_hash, int)):
				raise ValueError("messages.searchGlobal community is invalid")
			params["community"] = {"channel_id": channel_id,
				"access_hash": str(access_hash)}
		for field in ("min_date", "max_date", "offset_rate", "offset_id", "limit"):
			value = getattr(request, field, 0)
			if (isinstance(value, bool) or not isinstance(value, int)
					or not -2147483648 <= value <= 2147483647):
				raise ValueError(f"messages.searchGlobal {field} is invalid")
			params[field] = value
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.searchGlobal limit must be between 1 and 100")
		offset_peer = getattr(request, "offset_peer", None)
		if offset_peer is None or getattr(offset_peer, "kind", None) == "empty":
			params["offset_peer"] = {"kind": "empty", "id": 0,
				"access_hash": "0"}
		else:
			params["offset_peer"] = _rpc_input_peer(offset_peer,
				"messages.searchGlobal offset_peer")
	elif request.method == "messages.getSearchCounters":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getSearchCounters")
		saved_peer = getattr(request, "saved_peer_id", None)
		if saved_peer is not None:
			saved_peer = _rpc_input_peer(saved_peer,
				"messages.getSearchCounters saved_peer_id")
		top_msg_id = getattr(request, "top_msg_id", 0)
		if (isinstance(top_msg_id, bool) or not isinstance(top_msg_id, int)
				or not 0 <= top_msg_id <= 2147483647):
			raise ValueError("messages.getSearchCounters top_msg_id is invalid")
		filters = list(getattr(request, "filters", ()))
		if not 1 <= len(filters) <= 64:
			raise ValueError("messages.getSearchCounters requires 1 to 64 filters")
		params = {"peer": peer, "saved_peer_id": saved_peer,
			"top_msg_id": top_msg_id,
			"filters": [_rpc_messages_filter(item,
				"messages.getSearchCounters filter") for item in filters]}
	elif request.method == "messages.getReplies":
		peer = request.peer
		peer_kind = getattr(peer, "kind", None)
		peer_id = getattr(peer, "id", None)
		if peer_kind == "user":
			peer_id = getattr(peer, "user_id", peer_id)
		elif peer_kind == "chat":
			peer_id = getattr(peer, "chat_id", peer_id)
		elif peer_kind == "channel":
			peer_id = getattr(peer, "channel_id", peer_id)
		if peer is None or peer_kind not in {"user", "chat", "channel"}:
			raise ValueError("messages.getReplies requires an InputPeer user, chat, or channel")
		if isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
			raise ValueError("messages.getReplies requires a positive peer id")
		params = {"peer": {"kind": peer_kind, "id": peer_id,
			"access_hash": str(getattr(peer, "access_hash", 0))}}
		for field in ("msg_id", "offset_id", "offset_date", "add_offset", "limit", "max_id", "min_id", "hash"):
			value = getattr(request, field, 0)
			if isinstance(value, bool) or not isinstance(value, int):
				raise ValueError(f"messages.getReplies {field} must be an integer")
			params[field] = value
		if params["msg_id"] <= 0:
			raise ValueError("messages.getReplies msg_id must be positive")
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getReplies limit must be between 1 and 100")
	elif request.method == "messages.getDialogs":
		params = {}
		for field in ("folder_id", "offset_date", "offset_id", "limit", "hash"):
			value = getattr(request, field, 0)
			if isinstance(value, bool) or not isinstance(value, int):
				raise ValueError(f"messages.getDialogs {field} must be an integer")
			params[field] = value
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getDialogs limit must be between 1 and 100")
		offset_peer = getattr(request, "offset_peer", None)
		if offset_peer is None:
			params["offset_peer"] = {"kind": "empty", "id": 0, "access_hash": "0"}
		else:
			peer_kind = getattr(offset_peer, "kind", None)
			peer_id = getattr(offset_peer, "id", None)
			if peer_kind == "user":
				peer_id = getattr(offset_peer, "user_id", peer_id)
			elif peer_kind == "chat":
				peer_id = getattr(offset_peer, "chat_id", peer_id)
			elif peer_kind == "channel":
				peer_id = getattr(offset_peer, "channel_id", peer_id)
			if peer_kind not in {"user", "chat", "channel"} or isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
				raise ValueError("messages.getDialogs offset_peer must be a valid InputPeer")
			params["offset_peer"] = {"kind": peer_kind, "id": peer_id,
				"access_hash": str(getattr(offset_peer, "access_hash", 0))}
	elif request.method == "messages.getSavedDialogs":
		params = {}
		exclude_pinned = getattr(request, "exclude_pinned", False)
		if type(exclude_pinned) is not bool:
			raise ValueError("messages.getSavedDialogs exclude_pinned must be boolean")
		params["exclude_pinned"] = exclude_pinned
		parent_peer = getattr(request, "parent_peer", None)
		if parent_peer is not None:
			params["parent_peer"] = _rpc_input_peer(parent_peer,
				"messages.getSavedDialogs parent_peer")
		for field in ("offset_date", "offset_id", "limit", "hash"):
			value = getattr(request, field, 0)
			if isinstance(value, bool) or not isinstance(value, int):
				raise ValueError(f"messages.getSavedDialogs {field} must be an integer")
			params[field] = value
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getSavedDialogs limit must be between 1 and 100")
		if not -9223372036854775808 <= params["hash"] <= 9223372036854775807:
			raise ValueError("messages.getSavedDialogs hash must be a signed 64-bit integer")
		params["hash"] = str(params["hash"])
		offset_peer = getattr(request, "offset_peer", None)
		if offset_peer is None:
			params["offset_peer"] = {"kind": "empty", "id": 0, "access_hash": "0"}
		else:
			peer_kind = getattr(offset_peer, "kind", None)
			peer_id = getattr(offset_peer, "id", None)
			if peer_kind == "user":
				peer_id = getattr(offset_peer, "user_id", peer_id)
			elif peer_kind == "chat":
				peer_id = getattr(offset_peer, "chat_id", peer_id)
			elif peer_kind == "channel":
				peer_id = getattr(offset_peer, "channel_id", peer_id)
			if peer_kind not in {"user", "chat", "channel"} or isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
				raise ValueError("messages.getSavedDialogs offset_peer must be a valid InputPeer")
			params["offset_peer"] = {"kind": peer_kind, "id": peer_id,
				"access_hash": str(getattr(offset_peer, "access_hash", 0))}
	elif request.method == "messages.getPeerDialogs":
		peers = list(getattr(request, "peers", ()))
		if not 1 <= len(peers) <= 100:
			raise ValueError("messages.getPeerDialogs requires 1 to 100 input dialog peers")
		params_peers = []
		for dialog_peer in peers:
			kind = getattr(dialog_peer, "kind", None)
			if kind == "folder":
				folder_id = getattr(dialog_peer, "folder_id", None)
				if (isinstance(folder_id, bool) or not isinstance(folder_id, int)
						or not 0 <= folder_id <= 2147483647):
					raise ValueError("messages.getPeerDialogs folder_id is invalid")
				params_peers.append({"kind": "folder", "folder_id": folder_id})
			elif kind == "community":
				channel = getattr(dialog_peer, "community", None)
				channel_id = getattr(channel, "channel_id", None)
				access_hash = getattr(channel, "access_hash", None)
				if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
						or channel_id <= 0 or isinstance(access_hash, bool)
						or not isinstance(access_hash, int)):
					raise ValueError("messages.getPeerDialogs community is invalid")
				params_peers.append({"kind": "community", "channel_id": channel_id,
					"access_hash": str(access_hash)})
			elif kind == "peer":
				peer = getattr(dialog_peer, "peer", None)
				peer_kind = getattr(peer, "kind", None)
				peer_id = getattr(peer, "id", None)
				if peer_kind == "user":
					peer_id = getattr(peer, "user_id", peer_id)
				elif peer_kind == "chat":
					peer_id = getattr(peer, "chat_id", peer_id)
				elif peer_kind == "channel":
					peer_id = getattr(peer, "channel_id", peer_id)
				if peer_kind == "self":
					params_peers.append({"kind": "peer", "peer": {"kind": "self"}})
					continue
				access_hash = getattr(peer, "access_hash", 0)
				if (peer_kind not in {"user", "chat", "channel"}
						or isinstance(peer_id, bool) or not isinstance(peer_id, int)
						or peer_id <= 0 or isinstance(access_hash, bool)
						or not isinstance(access_hash, int)):
					raise ValueError("messages.getPeerDialogs peer is invalid")
				params_peers.append({"kind": "peer", "peer": {
					"kind": peer_kind, "id": peer_id,
					"access_hash": str(access_hash)}})
			else:
				raise ValueError("messages.getPeerDialogs requires InputDialogPeer values")
		params = {"peers": params_peers}
	elif request.method == "messages.getPinnedDialogs":
		folder_id = getattr(request, "folder_id", None)
		if (isinstance(folder_id, bool) or not isinstance(folder_id, int)
				or not 0 <= folder_id <= 2147483647):
			raise ValueError("messages.getPinnedDialogs folder_id must be a non-negative integer")
		params = {"folder_id": folder_id}
	elif request.method == "messages.getMessageReactionsList":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getMessageReactionsList")
		message_id = getattr(request, "id", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.getMessageReactionsList id must be positive")
		offset = getattr(request, "offset", "")
		if offset is None:
			offset = ""
		if not isinstance(offset, str):
			raise ValueError("messages.getMessageReactionsList offset must be a string")
		limit = getattr(request, "limit", 100)
		if (isinstance(limit, bool) or not isinstance(limit, int)
				or not 1 <= limit <= 100):
			raise ValueError("messages.getMessageReactionsList limit must be between 1 and 100")
		reaction_value = getattr(request, "reaction", None)
		reaction = None
		if reaction_value is not None:
			kind = getattr(reaction_value, "kind", None)
			if kind == "emoji":
				emoticon = getattr(reaction_value, "emoticon", None)
				if not isinstance(emoticon, str) or not emoticon:
					raise ValueError("messages.getMessageReactionsList reaction emoji is invalid")
				reaction = {"kind": kind, "emoticon": emoticon}
			elif kind == "custom_emoji":
				document_id = getattr(reaction_value, "document_id", None)
				if (isinstance(document_id, bool) or not isinstance(document_id, int)
						or not 0 < document_id <= 9223372036854775807):
					raise ValueError("messages.getMessageReactionsList custom emoji id is invalid")
				reaction = {"kind": kind, "document_id": str(document_id)}
			elif kind == "paid":
				reaction = {"kind": kind}
			else:
				raise ValueError("messages.getMessageReactionsList reaction is unsupported")
		params = {"peer": peer, "id": message_id, "reaction": reaction,
			"offset": offset, "limit": limit}
	elif request.method == "messages.getUnreadReactions":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getUnreadReactions")
		top_msg_id = getattr(request, "top_msg_id", 0)
		if (isinstance(top_msg_id, bool) or not isinstance(top_msg_id, int)
				or not 0 <= top_msg_id <= 2147483647):
			raise ValueError("messages.getUnreadReactions top_msg_id is invalid")
		saved_peer = getattr(request, "saved_peer_id", None)
		if saved_peer is not None:
			saved_peer = _rpc_input_peer(saved_peer,
				"messages.getUnreadReactions saved_peer_id")
		params = {"peer": peer, "top_msg_id": top_msg_id,
			"saved_peer_id": saved_peer}
		for field in ("offset_id", "add_offset", "limit", "max_id", "min_id"):
			value = getattr(request, field, 0)
			if (isinstance(value, bool) or not isinstance(value, int)
					or not -2147483648 <= value <= 2147483647):
				raise ValueError(f"messages.getUnreadReactions {field} is invalid")
			params[field] = value
		if params["offset_id"] < 0 or params["max_id"] < 0 or params["min_id"] < 0:
			raise ValueError("messages.getUnreadReactions message IDs must be non-negative")
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getUnreadReactions limit must be between 1 and 100")
	elif request.method == "messages.readReactions":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.readReactions")
		top_msg_id = getattr(request, "top_msg_id", 0)
		if (isinstance(top_msg_id, bool) or not isinstance(top_msg_id, int)
				or not 0 <= top_msg_id <= 2147483647):
			raise ValueError("messages.readReactions top_msg_id is invalid")
		saved_peer = getattr(request, "saved_peer_id", None)
		if saved_peer is not None:
			saved_peer = _rpc_input_peer(saved_peer,
				"messages.readReactions saved_peer_id")
		params = {"peer": peer, "top_msg_id": top_msg_id,
			"saved_peer_id": saved_peer}
	elif request.method == "messages.getUnreadMentions":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getUnreadMentions")
		top_msg_id = getattr(request, "top_msg_id", 0)
		if (isinstance(top_msg_id, bool) or not isinstance(top_msg_id, int)
				or not 0 <= top_msg_id <= 2147483647):
			raise ValueError("messages.getUnreadMentions top_msg_id is invalid")
		params = {"peer": peer, "top_msg_id": top_msg_id}
		for field in ("offset_id", "add_offset", "limit", "max_id", "min_id"):
			value = getattr(request, field, 0)
			if (isinstance(value, bool) or not isinstance(value, int)
					or not -2147483648 <= value <= 2147483647):
				raise ValueError(f"messages.getUnreadMentions {field} is invalid")
			params[field] = value
		if params["offset_id"] < 0 or params["max_id"] < 0 or params["min_id"] < 0:
			raise ValueError("messages.getUnreadMentions message IDs must be non-negative")
		if not 1 <= params["limit"] <= 100:
			raise ValueError("messages.getUnreadMentions limit must be between 1 and 100")
	elif request.method == "messages.readMentions":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.readMentions")
		top_msg_id = getattr(request, "top_msg_id", 0)
		if (isinstance(top_msg_id, bool) or not isinstance(top_msg_id, int)
				or not 0 <= top_msg_id <= 2147483647):
			raise ValueError("messages.readMentions top_msg_id is invalid")
		params = {"peer": peer, "top_msg_id": top_msg_id}
	elif request.method == "messages.readHistory":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.readHistory")
		if peer["kind"] not in ("user", "chat"):
			raise ValueError("messages.readHistory requires a user or basic-group peer")
		max_id = getattr(request, "max_id", None)
		if (isinstance(max_id, bool) or not isinstance(max_id, int)
				or not 0 <= max_id <= 2147483647):
			raise ValueError("messages.readHistory max_id is invalid")
		params = {"peer": peer, "max_id": max_id}
	elif request.method == "messages.deleteHistory":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.deleteHistory")
		max_id = getattr(request, "max_id", None)
		just_clear = getattr(request, "just_clear", False)
		revoke = getattr(request, "revoke", False)
		if (isinstance(max_id, bool) or not isinstance(max_id, int)
				or not 0 <= max_id <= 2147483647):
			raise ValueError("messages.deleteHistory max_id is invalid")
		if type(just_clear) is not bool or type(revoke) is not bool:
			raise ValueError("messages.deleteHistory flags must be booleans")
		params = {"peer": peer, "max_id": max_id,
			"just_clear": just_clear, "revoke": revoke}
		for field in ("min_date", "max_date"):
			value = getattr(request, field, None)
			if value is not None:
				if (isinstance(value, bool) or not isinstance(value, int)
						or not 0 <= value <= 2147483647):
					raise ValueError("messages.deleteHistory " + field + " is invalid")
				params[field] = value
	elif request.method == "channels.readHistory":
		channel = getattr(request, "channel", None)
		channel_id = getattr(channel, "channel_id", None)
		access_hash = getattr(channel, "access_hash", None)
		if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
				or channel_id <= 0 or isinstance(access_hash, bool)
				or not isinstance(access_hash, int)
				or not -9223372036854775808 <= access_hash <= 9223372036854775807):
			raise ValueError("channels.readHistory requires a valid InputChannel")
		max_id = getattr(request, "max_id", None)
		if (isinstance(max_id, bool) or not isinstance(max_id, int)
				or not 0 <= max_id <= 2147483647):
			raise ValueError("channels.readHistory max_id is invalid")
		params = {"channel_id": channel_id, "access_hash": str(access_hash),
			"max_id": max_id}
	elif request.method == "messages.readDiscussion":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.readDiscussion")
		msg_id = getattr(request, "msg_id", None)
		read_max_id = getattr(request, "read_max_id", None)
		if (isinstance(msg_id, bool) or not isinstance(msg_id, int)
				or not 0 < msg_id <= 2147483647):
			raise ValueError("messages.readDiscussion msg_id is invalid")
		if (isinstance(read_max_id, bool) or not isinstance(read_max_id, int)
				or not 0 <= read_max_id <= 2147483647):
			raise ValueError("messages.readDiscussion read_max_id is invalid")
		params = {"peer": peer, "msg_id": msg_id, "read_max_id": read_max_id}
	elif request.method == "messages.deleteTopicHistory":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.deleteTopicHistory")
		if peer["kind"] != "channel":
			raise ValueError("messages.deleteTopicHistory requires a channel peer")
		top_msg_id = getattr(request, "top_msg_id", None)
		if (isinstance(top_msg_id, bool) or not isinstance(top_msg_id, int)
				or not 0 < top_msg_id <= 2147483647):
			raise ValueError("messages.deleteTopicHistory top_msg_id is invalid")
		params = {"peer": peer, "top_msg_id": top_msg_id}
	elif request.method == "messages.readSavedHistory":
		parent_peer = _rpc_input_peer(getattr(request, "parent_peer", None),
			"messages.readSavedHistory parent_peer")
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.readSavedHistory peer")
		max_id = getattr(request, "max_id", None)
		if (isinstance(max_id, bool) or not isinstance(max_id, int)
				or not 0 <= max_id <= 2147483647):
			raise ValueError("messages.readSavedHistory max_id is invalid")
		params = {"parent_peer": parent_peer, "peer": peer, "max_id": max_id}
	elif request.method == "messages.getMessageReadParticipants":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getMessageReadParticipants")
		message_id = getattr(request, "msg_id", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.getMessageReadParticipants msg_id must be positive")
		params = {"peer": peer, "msg_id": message_id}
	elif request.method == "messages.getMessagesViews":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getMessagesViews")
		ids = list(getattr(request, "id", ()))
		if (not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or not 0 < item <= 2147483647
				for item in ids)):
			raise ValueError("messages.getMessagesViews requires 1..100 positive message ids")
		increment = getattr(request, "increment", False)
		if not isinstance(increment, bool):
			raise ValueError("messages.getMessagesViews increment must be a bool")
		params = {"peer": peer, "id": ids, "increment": increment}
	elif request.method == "messages.getAvailableReactions":
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -2147483648 <= hash_value <= 2147483647):
			raise ValueError("messages.getAvailableReactions hash must be a signed 32-bit integer")
		params = {"hash": hash_value}
	elif request.method == "messages.clearRecentStickers":
		attached = getattr(request, "attached", False)
		if type(attached) is not bool:
			raise ValueError("messages.clearRecentStickers attached must be boolean")
		params = {"attached": attached}
	elif request.method == "messages.clearRecentReactions":
		params = {}
	elif request.method == "messages.editQuickReplyShortcut":
		shortcut_id = getattr(request, "shortcut_id", None)
		shortcut = getattr(request, "shortcut", None)
		if (isinstance(shortcut_id, bool) or not isinstance(shortcut_id, int)
				or not 1 <= shortcut_id <= 2147483647
				or not isinstance(shortcut, str) or not shortcut or len(shortcut) > 64):
			raise ValueError("messages.editQuickReplyShortcut fields are invalid")
		params = {"shortcut_id": shortcut_id, "shortcut": shortcut}
	elif request.method == "messages.deleteQuickReplyShortcut":
		shortcut_id = getattr(request, "shortcut_id", None)
		if (isinstance(shortcut_id, bool) or not isinstance(shortcut_id, int)
				or not 1 <= shortcut_id <= 2147483647):
			raise ValueError("messages.deleteQuickReplyShortcut shortcut_id is invalid")
		params = {"shortcut_id": shortcut_id}
	elif request.method == "messages.deleteQuickReplyMessages":
		shortcut_id = getattr(request, "shortcut_id", None)
		ids = list(getattr(request, "id", ()) or ())
		if (isinstance(shortcut_id, bool) or not isinstance(shortcut_id, int)
				or not 1 <= shortcut_id <= 2147483647 or not ids or len(ids) > 100
				or any(isinstance(item, bool) or not isinstance(item, int)
					or not 0 < item <= 2147483647 for item in ids)):
			raise ValueError("messages.deleteQuickReplyMessages fields are invalid")
		params = {"shortcut_id": shortcut_id, "id": ids}
	elif request.method == "messages.getQuickReplies":
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("messages.getQuickReplies hash must be a signed 64-bit integer")
		params = {"hash": str(hash_value)}
	elif request.method == "messages.checkQuickReplyShortcut":
		shortcut = getattr(request, "shortcut", None)
		if not isinstance(shortcut, str) or not shortcut or len(shortcut) > 64:
			raise ValueError("messages.checkQuickReplyShortcut shortcut is invalid")
		params = {"shortcut": shortcut}
	elif request.method == "messages.getQuickReplyMessages":
		shortcut_id = getattr(request, "shortcut_id", None)
		hash_value = getattr(request, "hash", None)
		ids = list(getattr(request, "id", ()) or ())
		if (isinstance(shortcut_id, bool) or not isinstance(shortcut_id, int)
				or not 1 <= shortcut_id <= 2147483647):
			raise ValueError("messages.getQuickReplyMessages shortcut_id is invalid")
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or not 0 < item <= 2147483647
				for item in ids):
			raise ValueError("messages.getQuickReplyMessages requires 1 to 100 message ids")
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("messages.getQuickReplyMessages hash must be a signed 64-bit integer")
		params = {"shortcut_id": shortcut_id, "id": ids, "hash": str(hash_value)}
	elif request.method == "messages.getMyStickers":
		offset_id = getattr(request, "offset_id", None)
		limit = getattr(request, "limit", None)
		if (isinstance(offset_id, bool) or not isinstance(offset_id, int)
				or not 0 <= offset_id <= 9223372036854775807):
			raise ValueError("messages.getMyStickers offset_id is invalid")
		if (isinstance(limit, bool) or not isinstance(limit, int)
				or not 1 <= limit <= 100):
			raise ValueError("messages.getMyStickers limit must be between 1 and 100")
		params = {"offset_id": str(offset_id), "limit": limit}
	elif request.method in {"messages.getEmojiProfilePhotoGroups",
			"messages.getEmojiStickerGroups"}:
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -2147483648 <= hash_value <= 2147483647):
			raise ValueError(f"{request.method} hash must be a signed 32-bit integer")
		params = {"hash": hash_value}
	elif request.method in {"messages.getAllStickers",
			"messages.getFeaturedStickers", "messages.getMaskStickers",
			"messages.getFavedStickers"}:
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError(f"{request.method} hash must be a signed 64-bit integer")
		params = {"hash": str(hash_value)}
	elif request.method == "messages.getRecentReactions":
		limit = getattr(request, "limit", None)
		hash_value = getattr(request, "hash", None)
		if (isinstance(limit, bool) or not isinstance(limit, int)
				or not 1 <= limit <= 100):
			raise ValueError("messages.getRecentReactions limit must be between 1 and 100")
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("messages.getRecentReactions hash must be a signed 64-bit integer")
		params = {"limit": limit, "hash": str(hash_value)}
	elif request.method == "messages.getPeerSettings":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.getPeerSettings")
		params = {"peer": peer}
	elif request.method == "messages.getEmojiURL":
		lang_code = getattr(request, "lang_code", None)
		if (not isinstance(lang_code, str) or not lang_code
				or len(lang_code) > 64):
			raise ValueError("messages.getEmojiURL lang_code is invalid")
		params = {"lang_code": lang_code}
	elif request.method == "messages.getDefaultHistoryTTL":
		params = {}
	elif request.method == "messages.getRecentStickers":
		attached = getattr(request, "attached", False)
		hash_value = getattr(request, "hash", None)
		if type(attached) is not bool:
			raise ValueError("messages.getRecentStickers attached must be boolean")
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("messages.getRecentStickers hash must be a signed 64-bit integer")
		params = {"attached": attached, "hash": str(hash_value)}
	elif request.method == "messages.getEmojiGroups":
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -2147483648 <= hash_value <= 2147483647):
			raise ValueError("messages.getEmojiGroups hash must be a signed 32-bit integer")
		params = {"hash": hash_value}
	elif request.method == "messages.getSavedReactionTags":
		peer_value = getattr(request, "peer", None)
		peer = (_rpc_input_peer(peer_value, "messages.getSavedReactionTags")
			if peer_value is not None else None)
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError("messages.getSavedReactionTags hash must be a signed 64-bit integer")
		params = {"peer": peer, "hash": str(hash_value)}
	elif request.method in ("messages.getEmojiStickers",
			"messages.getFeaturedEmojiStickers"):
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -9223372036854775808 <= hash_value <= 9223372036854775807):
			raise ValueError(f"{request.method} hash must be a signed 64-bit integer")
		params = {"hash": str(hash_value)}
	elif request.method == "messages.getStickerSet":
		sticker_set = getattr(request, "stickerset", None)
		kind = getattr(sticker_set, "kind", None)
		if kind == "id":
			set_id = getattr(sticker_set, "id", None)
			access_hash = getattr(sticker_set, "access_hash", None)
			if (isinstance(set_id, bool) or not isinstance(set_id, int)
					or not 0 < set_id <= 9223372036854775807):
				raise ValueError("messages.getStickerSet id must be a positive long")
			if (isinstance(access_hash, bool) or not isinstance(access_hash, int)
					or not -9223372036854775808 <= access_hash <= 9223372036854775807):
				raise ValueError("messages.getStickerSet access_hash must be a long")
			input_set = {"kind": "id", "id": str(set_id),
				"access_hash": str(access_hash)}
		elif kind == "short_name":
			short_name = getattr(sticker_set, "short_name", None)
			if (not isinstance(short_name, str) or not short_name
					or short_name != short_name.strip()
					or len(short_name) > 64):
				raise ValueError("messages.getStickerSet short_name is invalid")
			input_set = {"kind": "short_name", "short_name": short_name}
		elif kind == "dice":
			emoticon = getattr(sticker_set, "emoticon", None)
			if not isinstance(emoticon, str) or not emoticon:
				raise ValueError("messages.getStickerSet dice emoticon is invalid")
			input_set = {"kind": "dice", "emoticon": emoticon}
		elif kind in {"empty", "animated_emoji", "animated_emoji_animations",
				"premium_gifts", "emoji_generic_animations",
				"emoji_default_statuses", "emoji_default_topic_icons",
				"emoji_channel_default_statuses", "ton_gifts"}:
			input_set = {"kind": kind}
		else:
			raise ValueError("messages.getStickerSet InputStickerSet is unsupported")
		hash_value = getattr(request, "hash", None)
		if (isinstance(hash_value, bool) or not isinstance(hash_value, int)
				or not -2147483648 <= hash_value <= 2147483647):
			raise ValueError("messages.getStickerSet hash must be a signed 32-bit integer")
		params = {"stickerset": input_set, "hash": hash_value}
	elif request.method == "messages.getCustomEmojiDocuments":
		document_ids = []
		for document_id in list(getattr(request, "document_id", ()) or ()):
			if (isinstance(document_id, bool) or not isinstance(document_id, int)
					or not 0 < document_id <= 9223372036854775807):
				raise ValueError(
					"messages.getCustomEmojiDocuments IDs must be positive longs")
			document_ids.append(str(document_id))
		if not document_ids or len(document_ids) > 200:
			raise ValueError(
				"messages.getCustomEmojiDocuments requires 1 to 200 IDs")
		params = {"document_id": document_ids}
	elif request.method == "messages.sendReaction":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.sendReaction")
		message_id = getattr(request, "msg_id", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.sendReaction msg_id must be positive")
		big = getattr(request, "big", False)
		add_to_recent = getattr(request, "add_to_recent", False)
		if type(big) is not bool or type(add_to_recent) is not bool:
			raise ValueError("messages.sendReaction flags must be booleans")
		reactions = []
		for value in list(getattr(request, "reaction", ()) or ()):
			kind = getattr(value, "kind", None)
			if kind == "emoji":
				emoticon = getattr(value, "emoticon", None)
				if not isinstance(emoticon, str) or not emoticon:
					raise ValueError("messages.sendReaction emoji is invalid")
				reactions.append({"kind": kind, "emoticon": emoticon})
			elif kind == "custom_emoji":
				document_id = getattr(value, "document_id", None)
				if (isinstance(document_id, bool) or not isinstance(document_id, int)
						or not 0 < document_id <= 9223372036854775807):
					raise ValueError("messages.sendReaction custom emoji id is invalid")
				reactions.append({"kind": kind, "document_id": str(document_id)})
			else:
				raise ValueError("messages.sendReaction contains an unsupported reaction")
		params = {"peer": peer, "msg_id": message_id, "reaction": reactions,
			"big": big, "add_to_recent": add_to_recent}
	elif request.method == "messages.sendPaidReaction":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.sendPaidReaction")
		message_id = getattr(request, "msg_id", None)
		count = getattr(request, "count", None)
		random_id = getattr(request, "random_id", None)
		if (isinstance(message_id, bool) or not isinstance(message_id, int)
				or not 0 < message_id <= 2147483647):
			raise ValueError("messages.sendPaidReaction msg_id must be positive")
		if (isinstance(count, bool) or not isinstance(count, int)
				or not 1 <= count <= 2147483647):
			raise ValueError("messages.sendPaidReaction count must be positive")
		if (isinstance(random_id, bool) or not isinstance(random_id, int)
				or not 0 < random_id <= 9223372036854775807):
			raise ValueError("messages.sendPaidReaction random_id must be a positive long")
		privacy_value = getattr(request, "private", None)
		privacy = None
		if privacy_value is not None:
			privacy_kind = getattr(privacy_value, "kind", None)
			if privacy_kind in {"default", "anonymous"}:
				privacy = {"kind": privacy_kind}
			elif privacy_kind == "peer":
				privacy = {"kind": "peer", "peer": _rpc_input_peer(
					getattr(privacy_value, "peer", None),
					"messages.sendPaidReaction privacy")}
			else:
				raise ValueError("messages.sendPaidReaction privacy is invalid")
		params = {"peer": peer, "msg_id": message_id, "count": count,
			"random_id": str(random_id), "private": privacy}
	elif request.method == "messages.sendMessage":
		peer = request.peer
		peer_kind = getattr(peer, "kind", None)
		peer_id = getattr(peer, "id", None)
		if peer_kind == "user":
			peer_id = getattr(peer, "user_id", peer_id)
		elif peer_kind == "chat":
			peer_id = getattr(peer, "chat_id", peer_id)
		elif peer_kind == "channel":
			peer_id = getattr(peer, "channel_id", peer_id)
		if peer is None or peer_kind not in {"user", "chat", "channel"}:
			raise ValueError("messages.sendMessage requires an InputPeer user, chat, or channel")
		if isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
			raise ValueError("messages.sendMessage requires a positive peer id")
		message = getattr(request, "message", None)
		rich_message = getattr(request, "rich_message", None)
		if not isinstance(message, str) or (not message and rich_message is None):
			raise ValueError("messages.sendMessage requires text or a rich message")
		random_id = getattr(request, "random_id", 0)
		if isinstance(random_id, bool) or not isinstance(random_id, int):
			raise ValueError("messages.sendMessage random_id must be an integer")
		if random_id == 0:
			import secrets
			random_id = secrets.randbits(63) or 1
		params = {"peer": {"kind": peer_kind, "id": peer_id,
			"access_hash": str(getattr(peer, "access_hash", 0))},
			"message": message, "random_id": str(random_id)}
		params.update(_rpc_boolean_request_flags(request,
			"messages.sendMessage", ("no_webpage", "silent", "background",
				"clear_draft", "noforwards", "update_stickersets_order",
				"invert_media", "allow_paid_floodskip")))
		params.update(_rpc_send_aux_fields(request, "messages.sendMessage"))
		params.update(_rpc_suggested_post(request, "messages.sendMessage"))
		params.update(_rpc_schedule_fields(request, "messages.sendMessage", repeat=True))
		if rich_message is not None:
			params["rich_message"] = _rpc_rich_message(rich_message)
		reply_markup = getattr(request, "reply_markup", None)
		if reply_markup is not None:
			params["reply_markup"] = _rpc_reply_markup(reply_markup)
		entities = []
		for entity in getattr(request, "entities", ()):
			kind = getattr(entity, "kind", None)
			if kind not in {"bold", "italic", "underline", "strike", "code",
					"pre", "spoiler", "blockquote", "text_link", "custom_emoji"}:
				raise ValueError("messages.sendMessage contains an unsupported entity")
			part = {"type": kind, "offset": getattr(entity, "offset", None),
				"length": getattr(entity, "length", None)}
			if kind == "pre":
				part["language"] = getattr(entity, "language", "")
			elif kind == "blockquote":
				part["collapsed"] = bool(getattr(entity, "collapsed", False))
			elif kind == "text_link":
				part["url"] = getattr(entity, "url", "")
			elif kind == "custom_emoji":
				part["document_id"] = getattr(entity, "document_id", 0)
			entities.append(part)
		if entities:
			params["entities"] = entities
		reply_to = getattr(request, "reply_to", None)
		if reply_to is not None:
			reply_id = getattr(reply_to, "reply_to_msg_id", 0)
			top_id = getattr(reply_to, "top_msg_id", 0)
			if (isinstance(reply_id, bool) or not isinstance(reply_id, int)
					or reply_id <= 0 or isinstance(top_id, bool)
				or not isinstance(top_id, int) or top_id < 0):
				raise ValueError("messages.sendMessage reply_to is invalid")
			params["reply_to_msg_id"] = reply_id
			params["top_msg_id"] = top_id
	elif request.method == "messages.sendInlineBotResult":
		peer = _rpc_input_peer(getattr(request, "peer", None),
			"messages.sendInlineBotResult")
		query_id = getattr(request, "query_id", None)
		random_id = getattr(request, "random_id", 0)
		result_id = getattr(request, "id", None)
		if (isinstance(query_id, bool) or not isinstance(query_id, int)
				or not -9223372036854775808 <= query_id <= 9223372036854775807
				or isinstance(random_id, bool) or not isinstance(random_id, int)
				or not random_id or abs(random_id) > 9223372036854775807
				or not isinstance(result_id, str)):
			raise ValueError("messages.sendInlineBotResult request fields are invalid")
		params = {"peer": peer, "query_id": str(query_id),
			"random_id": str(random_id), "id": result_id}
		params.update(_rpc_boolean_request_flags(request,
			"messages.sendInlineBotResult", ("silent", "background",
				"clear_draft", "hide_via")))
		params.update(_rpc_send_aux_fields(request, "messages.sendInlineBotResult"))
		params.update(_rpc_schedule_fields(request,
			"messages.sendInlineBotResult"))
		reply_to = _rpc_reply_to(request)
		if reply_to:
			params["reply_to"] = reply_to
	elif request.method == "messages.forwardMessages":
		def input_peer(value, field):
			kind = getattr(value, "kind", None)
			peer_id = getattr(value, "id", None)
			if kind == "user":
				peer_id = getattr(value, "user_id", peer_id)
			elif kind == "chat":
				peer_id = getattr(value, "chat_id", peer_id)
			elif kind == "channel":
				peer_id = getattr(value, "channel_id", peer_id)
			if kind not in {"user", "chat", "channel"} or isinstance(peer_id, bool) or not isinstance(peer_id, int) or peer_id <= 0:
				raise ValueError(f"messages.forwardMessages requires valid {field}")
			return {"kind": kind, "id": peer_id,
				"access_hash": str(getattr(value, "access_hash", 0))}
		from_peer = input_peer(getattr(request, "from_peer", None), "from_peer")
		to_peer = input_peer(getattr(request, "to_peer", None), "to_peer")
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0 or item > 2147483647
				for item in ids):
			raise ValueError("messages.forwardMessages requires 1 to 100 positive message ids")
		random_ids = list(getattr(request, "random_id", ()))
		if not random_ids:
			import secrets
			random_ids = [secrets.randbits(63) or 1 for _ in ids]
		if len(random_ids) != len(ids) or any(isinstance(item, bool)
				or not isinstance(item, int) or item == 0
				or abs(item) > 9223372036854775807 for item in random_ids):
			raise ValueError("messages.forwardMessages random_id must match id count")
		top_id = getattr(request, "top_msg_id", 0)
		if isinstance(top_id, bool) or not isinstance(top_id, int) or top_id < 0 or top_id > 2147483647:
			raise ValueError("messages.forwardMessages top_msg_id is invalid")
		for field in ("drop_author", "drop_media_captions"):
			if type(getattr(request, field, False)) is not bool:
				raise ValueError(f"messages.forwardMessages {field} must be a boolean")
		params = {"from_peer": from_peer, "to_peer": to_peer, "id": ids,
			"random_id": [str(value) for value in random_ids],
			"top_msg_id": top_id,
			"drop_author": request.drop_author,
			"drop_media_captions": request.drop_media_captions}
		params.update(_rpc_boolean_request_flags(request,
			"messages.forwardMessages", ("silent", "background",
				"with_my_score", "noforwards", "allow_paid_floodskip",
				"from_ephemeral")))
		params.update(_rpc_send_aux_fields(request, "messages.forwardMessages"))
		params.update(_rpc_schedule_fields(request,
			"messages.forwardMessages", repeat=True))
		params.update(_rpc_suggested_post(request, "messages.forwardMessages"))
		video_timestamp = getattr(request, "video_timestamp", 0)
		if (isinstance(video_timestamp, bool)
				or not isinstance(video_timestamp, int)
				or not 0 <= video_timestamp <= 2147483647):
			raise ValueError("messages.forwardMessages video_timestamp is invalid")
		if video_timestamp:
			params["video_timestamp"] = video_timestamp
		reply_to = _rpc_reply_to(request)
		if reply_to:
			params["reply_to"] = reply_to
	elif request.method == "messages.editChatAdmin":
		chat_id = getattr(request, "chat_id", None)
		if (isinstance(chat_id, bool) or not isinstance(chat_id, int)
				or not 0 < chat_id <= 9223372036854775807):
			raise ValueError("messages.editChatAdmin chat_id is invalid")
		is_admin = getattr(request, "is_admin", None)
		if type(is_admin) is not bool:
			raise ValueError("messages.editChatAdmin is_admin must be boolean")
		user = getattr(request, "user_id", None)
		user_kind = getattr(user, "kind", None)
		if user_kind == "self":
			user_params = {"kind": "self"}
		elif user_kind == "user":
			user_id = getattr(user, "user_id", getattr(user, "id", None))
			access_hash = getattr(user, "access_hash", None)
			if (isinstance(user_id, bool) or not isinstance(user_id, int)
					or user_id <= 0 or isinstance(access_hash, bool)
					or not isinstance(access_hash, int)
					or not -9223372036854775808 <= access_hash <= 9223372036854775807):
				raise ValueError("messages.editChatAdmin user_id is invalid")
			user_params = {"kind": "user", "id": user_id,
				"access_hash": str(access_hash)}
		else:
			raise ValueError("messages.editChatAdmin requires an InputUser")
		params = {"chat_id": chat_id, "user_id": user_params,
			"is_admin": is_admin}
	elif request.method == "messages.deleteChatUser":
		chat_id = getattr(request, "chat_id", None)
		if (isinstance(chat_id, bool) or not isinstance(chat_id, int)
				or not 0 < chat_id <= 9223372036854775807):
			raise ValueError("messages.deleteChatUser chat_id is invalid")
		revoke_history = getattr(request, "revoke_history", False)
		if type(revoke_history) is not bool:
			raise ValueError("messages.deleteChatUser revoke_history must be boolean")
		user = getattr(request, "user_id", None)
		user_kind = getattr(user, "kind", None)
		if user_kind == "self":
			user_params = {"kind": "self"}
		elif user_kind == "user":
			user_id = getattr(user, "user_id", getattr(user, "id", None))
			access_hash = getattr(user, "access_hash", None)
			if (isinstance(user_id, bool) or not isinstance(user_id, int)
					or user_id <= 0 or isinstance(access_hash, bool)
					or not isinstance(access_hash, int)
					or not -9223372036854775808 <= access_hash <= 9223372036854775807):
				raise ValueError("messages.deleteChatUser user_id is invalid")
			user_params = {"kind": "user", "id": user_id,
				"access_hash": str(access_hash)}
		else:
			raise ValueError("messages.deleteChatUser requires an InputUser")
		params = {"chat_id": chat_id, "user_id": user_params,
			"revoke_history": revoke_history}
	elif request.method == "messages.deleteScheduledMessages":
		peer = _rpc_input_peer(getattr(request, "peer", None), "peer")
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0 or item > 2147483647
				for item in ids):
			raise ValueError("messages.deleteScheduledMessages requires 1 to 100 positive message ids")
		params = {"peer": peer, "id": ids}
	elif request.method in {"messages.deleteMessages", "channels.deleteMessages"}:
		ids = list(request.id)
		if not ids or len(ids) > 100 or any(isinstance(item, bool)
				or not isinstance(item, int) or item <= 0 or item > 2147483647
				for item in ids):
			raise ValueError(f"{request.method} requires 1 to 100 positive message ids")
		params = {"id": ids}
		if request.method == "messages.deleteMessages":
			if type(request.revoke) is not bool:
				raise ValueError("messages.deleteMessages revoke must be a boolean")
			params["revoke"] = request.revoke
		else:
			channel = request.channel
			if channel is None:
				raise ValueError("channels.deleteMessages requires channel")
			channel_id = getattr(channel, "channel_id", None)
			access_hash = getattr(channel, "access_hash", None)
			if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
					or channel_id <= 0 or isinstance(access_hash, bool)
					or not isinstance(access_hash, int)):
				raise ValueError("channels.deleteMessages requires a valid InputChannel")
			params["channel_id"] = channel_id
			params["access_hash"] = str(access_hash)
	elif request.method == "channels.getParticipant":
		channel = request.channel
		channel_id = getattr(channel, "channel_id", None)
		access_hash = getattr(channel, "access_hash", None)
		if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
				or channel_id <= 0 or isinstance(access_hash, bool)
				or not isinstance(access_hash, int)):
			raise ValueError("channels.getParticipant requires a valid InputChannel")
		participant = request.participant
		kind = getattr(participant, "kind", None)
		if kind == "self":
			participant_params = {"kind": "self", "id": 0, "access_hash": "0"}
		elif kind == "user":
			user_id = getattr(participant, "user_id", getattr(participant, "id", None))
			user_hash = getattr(participant, "access_hash", None)
			if (isinstance(user_id, bool) or not isinstance(user_id, int)
					or user_id <= 0 or isinstance(user_hash, bool)
					or not isinstance(user_hash, int)):
				raise ValueError("channels.getParticipant requires a valid user peer")
			participant_params = {"kind": kind, "id": user_id,
				"access_hash": str(user_hash)}
		else:
			raise ValueError("channels.getParticipant supports user or self peer")
		params = {"channel_id": channel_id,
			"access_hash": str(access_hash), "participant": participant_params}
	elif request.method == "channels.getParticipants":
		channel = request.channel
		channel_id = getattr(channel, "channel_id", None)
		access_hash = getattr(channel, "access_hash", None)
		if (isinstance(channel_id, bool) or not isinstance(channel_id, int)
				or channel_id <= 0 or isinstance(access_hash, bool)
				or not isinstance(access_hash, int)):
			raise ValueError("channels.getParticipants requires a valid InputChannel")
		participant_filter = getattr(request, "filter", None)
		filter_kind = getattr(participant_filter, "kind", None)
		query_kinds = {"search", "banned", "kicked", "contacts"}
		if filter_kind not in {"recent", "admins", "bots", "mentions", *query_kinds}:
			raise ValueError("channels.getParticipants requires a supported participant filter")
		filter_params = {"kind": filter_kind}
		if filter_kind in query_kinds:
			query = getattr(participant_filter, "q", "")
			if not isinstance(query, str):
				raise ValueError("channels.getParticipants filter query must be a string")
			filter_params["q"] = query
		elif filter_kind == "mentions":
			query = getattr(participant_filter, "q", None)
			if query is not None:
				if not isinstance(query, str):
					raise ValueError("channels.getParticipants mentions query must be a string")
				filter_params["q"] = query
			top_msg_id = getattr(participant_filter, "top_msg_id", None)
			if top_msg_id is not None:
				if (isinstance(top_msg_id, bool) or not isinstance(top_msg_id, int)
						or not 0 <= top_msg_id <= 2147483647):
					raise ValueError("channels.getParticipants mentions top_msg_id is invalid")
				filter_params["top_msg_id"] = top_msg_id
		params = {"channel_id": channel_id, "access_hash": str(access_hash),
			"filter": filter_params}
		for field in ("offset", "limit", "hash"):
			value = getattr(request, field, 0)
			if (isinstance(value, bool) or not isinstance(value, int)
					or (field == "offset" and value < 0)
					or (field == "limit" and not 1 <= value <= 200)
					or (field == "hash" and not -9223372036854775808 <= value <= 9223372036854775807)):
				raise ValueError(f"channels.getParticipants {field} is invalid")
			params[field] = str(value) if field == "hash" else value
	else:
		raise NotImplementedError(f"MTProto request {request.method!r} is not supported yet")
	if isinstance(fn, RequestCallback):
		if fn.account is None:
			fn.account = account
		if fn._scheduled and not fn._cancelled and not fn._completed:
			raise ValueError("RequestCallback is already scheduled")
	else:
		fn = RequestCallback(fn, account)
	from plugin_settings import _plugin
	plugin = _plugin()
	with _request_lock:
		request_id = next(_request_ids)
		fn._scheduled = True
		_request_callbacks[request_id] = (plugin, fn, account,
			get_peer_context())
	try:
		from desktop_effects import emit_effect
		emit_effect({"type": "rpc_request", "request_id": request_id,
			"account": account, "method": request.method,
			"params": params})
	except BaseException:
		with _request_lock:
			_request_callbacks.pop(request_id, None)
		fn.cancel()
		raise
	return request_id


class _Vector:
	def __init__(self, size=0, values=()):
		self._size = max(0, int(size))
		self._values = list(values)

	def size(self):
		return self._size

	def __len__(self):
		return self._size

	def __iter__(self):
		return iter(self._values)

	def __getitem__(self, index):
		return self._values[index]


def _response_object(value):
	if isinstance(value, dict):
		if set(value) == {"__bytes__"} and isinstance(value["__bytes__"], str):
			try:
				return b64decode(value["__bytes__"], validate=True)
			except (ValueError, TypeError):
				return b""
		result = {key: _response_object(item) for key, item in value.items()
			if key != "participants_count"}
		if "participants_count" in value:
			count_value = value["participants_count"]
			result["participants_count"] = count_value
			if value.get("participants_available", True):
				result["participants"] = SimpleNamespace(participants=_Vector(count_value))
			result.pop("participants_available", None)
		return SimpleNamespace(**result)
	if isinstance(value, list):
		return _Vector(len(value), (_response_object(item) for item in value))
	return value


def dispatch_request_result(request_id, response=None, error=None):
	if isinstance(request_id, bool) or not isinstance(request_id, int):
		raise TypeError("request_id must be an integer")
	with _request_lock:
		entry = _request_callbacks.pop(request_id, None)
	if entry is None:
		return {"delivered": False}
	plugin, callback, account, peer_context = entry
	from runtime import _plugin_scope
	with _plugin_scope(plugin, account), peer_scope(peer_context):
		if isinstance(response, dict) and isinstance(response.get("__tl_dump__"), str):
			from runtime import _decode_tl_dump
			response = _decode_tl_dump(response)
		callback.run(_response_object(response) if response is not None else None,
			SimpleNamespace(text=str(error)) if error else None)
	return {"delivered": True}


def cancel_plugin_requests(plugin):
	with _request_lock:
		for request_id, entry in tuple(_request_callbacks.items()):
			if entry[0] is plugin:
				_request_callbacks.pop(request_id, None)
				entry[1].cancel()


def cancel_request_callback(request_id):
	if isinstance(request_id, bool) or not isinstance(request_id, int):
		raise TypeError("request_id must be an integer")
	with _request_lock:
		entry = _request_callbacks.pop(request_id, None)
	if entry is None:
		return False
	entry[1].cancel()
	return True


class AccountClient:
	"""Account-bound facade; Telegram operations need the desktop API bridge."""
	def __init__(self, account):
		self.account = account

	def __eq__(self, other):
		return isinstance(other, AccountClient) and self.account == other.account

	def __hash__(self):
		return hash(self.account)

	def __repr__(self):
		return f"AccountClient(account={self.account})"

	def get_account_instance(self):
		return get_account_instance(self.account)

	def get_messages_controller(self):
		return get_messages_controller(self.account)

	def get_location_controller(self):
		return get_location_controller(self.account)

	def get_messages_storage(self):
		return get_messages_storage(self.account)

	def get_contacts_controller(self):
		return get_contacts_controller(self.account)

	def get_media_data_controller(self):
		return get_media_data_controller(self.account)

	def get_file_loader(self):
		return get_file_loader(self.account)

	def get_download_controller(self):
		return get_download_controller(self.account)

	def get_send_messages_helper(self):
		return get_send_messages_helper(self.account)

	def get_secret_chat_helper(self):
		return get_secret_chat_helper(self.account)

	def get_connections_manager(self):
		return get_connections_manager(self.account)

	def get_user_config(self):
		return get_user_config(self.account)

	def get_notification_center(self):
		return get_notification_center(self.account)

	def get_notifications_settings(self):
		return get_notifications_settings(self.account)

	def get_notifications_controller(self):
		return get_notifications_controller(self.account)

	def send_request(self, request, fn):
		return send_request(request, fn, account=self.account)

	def send_text(self, peer, text, *, parse_mode=None, **kwargs):
		return send_text(peer, text, account=self.account,
			parse_mode=parse_mode, **kwargs)

	def send_message(self, params, parse_mode=None):
		return send_message(params, parse_mode, account=self.account)

	def send_document(self, peer, file_path, caption="", *, parse_mode=None, **kwargs):
		return send_document(peer, file_path, caption=caption,
			parse_mode=parse_mode,
			account=self.account, **kwargs)

	def send_photo(self, peer, file_path, caption="", high_quality=False,
			*, parse_mode=None, **kwargs):
		return send_photo(peer, file_path, caption=caption,
			high_quality=high_quality, parse_mode=parse_mode,
			account=self.account, **kwargs)

	def send_video(self, peer, file_path, caption="", *, parse_mode=None, **kwargs):
		return send_video(peer, file_path, caption=caption,
			parse_mode=parse_mode,
			account=self.account, **kwargs)

	def send_audio(self, peer, file_path, caption="", *, parse_mode=None, **kwargs):
		return send_audio(peer, file_path, caption=caption,
			parse_mode=parse_mode,
			account=self.account, **kwargs)

	def edit_message(self, message_obj, text=None, file_path=None,
			with_spoiler=False, *, parse_mode=None, **kwargs):
		return edit_message(message_obj, text, file_path, with_spoiler,
			account=self.account, parse_mode=parse_mode, **kwargs)

	def __getattr__(self, name):
		return _unsupported(name)


def get_client(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	return AccountClient(_validate_account(account))


def get_messages_controller(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import MessagesController
	return MessagesController.getInstance(account)


def get_location_controller(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import _DesktopLocationController
	return _DesktopLocationController.getInstance(account)


def get_messages_storage(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import _DesktopMessagesStorage
	return _DesktopMessagesStorage.getInstance(account)


def get_media_data_controller(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		try:
			account = get_selected_account()
		except RuntimeError:
			account = 0
	_validate_account(account)
	from android_telegram import MediaDataController
	return MediaDataController.getInstance(account)


def get_file_loader(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import FileLoader
	return FileLoader.getInstance(account)


def get_download_controller(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import _DesktopDownloadController
	return _DesktopDownloadController.getInstance(account)


def get_contacts_controller(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import ContactsController
	return ContactsController.getInstance(account)


def get_connections_manager(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	if isinstance(account, bool) or not isinstance(account, int) or account < 0:
		raise ValueError("ConnectionsManager account must be non-negative")
	from android_telegram import ConnectionsManager
	return ConnectionsManager.getInstance(account)


def get_last_fragment():
	from android_telegram import DesktopFragment
	account = get_hook_account()
	if account is None:
		account = get_selected_account()
	return DesktopFragment.getInstance(account)


def get_account_instance(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import AccountInstance
	return AccountInstance.getInstance(account)


def get_user_config(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import UserConfig
	return UserConfig.getInstance(account)


def get_send_messages_helper(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import _SendMessagesHelper
	return _SendMessagesHelper.getInstance(account)


def get_secret_chat_helper(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import _DesktopSecretChatHelper
	return _DesktopSecretChatHelper.getInstance(account)


def get_notification_center(account=None):
	if account is None:
		account = get_hook_account()
		if account is None:
			account = get_selected_account()
	from android_telegram import NotificationCenter
	return NotificationCenter.getInstance(account)


def get_notifications_settings(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import _DesktopNotificationsSettings
	return _DesktopNotificationsSettings.getInstance(account)


def get_notifications_controller(account=None):
	if account is None:
		account = get_hook_account()
	if account is None:
		account = get_selected_account()
	_validate_account(account)
	from android_telegram import _DesktopNotificationsController
	return _DesktopNotificationsController.getInstance(account)


def get_media_controller():
	"""Return the global desktop media player compatibility adapter."""
	from android_telegram import _DesktopMediaController
	return _DesktopMediaController.getInstance()


def send_text(peer, text, *, account=None, parse_mode=None, **kwargs):
	"""Send text using the same parameter contract as exteraGram's helper."""
	params = {"peer": peer, "message": text}
	params.update(kwargs)
	return send_message(params, parse_mode, account=account)


def send_message(params, parse_mode=None, *, account=None):
	"""Queue a supported text SendMessageParams dictionary in the Qt host."""
	account = _resolve_account(account)
	if not isinstance(params, dict):
		raise TypeError("params must be a dictionary")
	allowed = {"peer", "message", "caption", "entities", "replyToMsg",
		"replyToTopMsg", "notify", "scheduleDate", "scheduleRepeatPeriod",
		"effect_id", "searchLinks", "location", "photo", "document", "path",
		"sendingHighQuality", "hasMediaSpoilers", "ttl", "replyMarkup", "params", "poll"}
	allowed.update({"stars", "quick_reply_shortcut_id", "invert_media"})
	allowed.add("disable_web_page_preview")
	unsupported = set(params) - allowed
	if unsupported:
		option = sorted(unsupported)[0]
		raise NotImplementedError(f"client_utils.send_message option {option!r} is not supported yet")
	# Android's SendMessageParams carries a nested ``params`` map in a few
	# exteraGram call paths.  Accept the portable dictionary form and use it as
	# defaults, while keeping explicit top-level values authoritative.
	nested = params.get("params")
	if nested is not None:
		if not isinstance(nested, dict):
			raise TypeError("params must be a dictionary when provided")
		unknown_nested = set(nested) - (allowed - {"params"})
		if unknown_nested:
			option = sorted(unknown_nested)[0]
			raise NotImplementedError(
				f"client_utils.send_message nested option {option!r} is not supported yet")
		merged = dict(nested)
		merged.update({key: value for key, value in params.items() if key != "params"})
		params = merged
	peer = params.get("peer")
	if (isinstance(peer, bool) or not isinstance(peer, int) or peer == 0
		or abs(peer) > 9007199254740991):
		raise TypeError("peer must be a non-zero integer dialog id")
	if account is not None and (isinstance(account, bool) or not isinstance(account, int)
		or account < 0 or account > 9007199254740991):
		raise TypeError("account must be a non-negative integer")
	photo = params.get("photo") is not None
	document = params.get("document") is not None
	location = params.get("location")
	path = params.get("path")
	search_links = params.get("searchLinks", True)
	if type(search_links) is not bool:
		raise TypeError("searchLinks must be a boolean")
	disable_preview = params.get("disable_web_page_preview", False)
	if type(disable_preview) is not bool:
		raise TypeError("disable_web_page_preview must be a boolean")
	poll = params.get("poll")
	if poll is not None:
		if location is not None or photo or document or path is not None:
			raise ValueError("send_message cannot combine poll with other media")
		caption = params.get("message") or params.get("caption", "")
		if not isinstance(caption, str):
			raise TypeError("message or caption must be a string")
		if parse_mode not in (None, "") and not isinstance(parse_mode, str):
			raise TypeError("parse_mode must be a string or None")
		if parse_mode:
			from text_formatting import parse_text
			formatted = parse_text(caption, parse_mode)
		else:
			formatted = {"message": caption, "entities": []}
		entities = params.get("entities")
		if entities is not None:
			if not isinstance(entities, list) or any(not isinstance(item, dict) for item in entities):
				raise TypeError("entities must be a list of entity dictionaries")
			if not parse_mode:
				from text_formatting import normalize_entities
				formatted = {"message": caption, "entities": normalize_entities(entities)}
		from android_telegram import (
			install_modules, _InputReplyToMessage, _MessageEntity)
		install_modules()
		from org.telegram.tgnet import TLRPC
		request = TLRPC.TL_messages_sendMedia()
		request.peer = TLRPC.TL_inputPeerDialog(peer)
		request.media = poll
		request.message = formatted["message"]
		request.entities = [_MessageEntity(item["type"], item["offset"],
			item["length"], **{key: value for key, value in item.items()
			if key not in {"type", "offset", "length"}})
			for item in formatted["entities"]]
		request.random_id = 0
		if params.get("replyMarkup") is not None:
			request.reply_markup = params["replyMarkup"]
		reply_id = params.get("replyToMsg")
		top_id = params.get("replyToTopMsg", 0)
		for key, value in (("replyToMsg", reply_id), ("replyToTopMsg", top_id)):
			if value is not None and (isinstance(value, bool) or not isinstance(value, int)
					or not 1 <= value <= 2147483647):
				raise ValueError(f"{key} must be a positive 32-bit message id")
		if top_id and not reply_id:
			raise ValueError("replyToTopMsg requires replyToMsg")
		if reply_id is not None:
			request.reply_to = _InputReplyToMessage(reply_id, top_id or 0)
		request.notify = params.get("notify", True)
		if type(request.notify) is not bool:
			raise TypeError("notify must be a boolean")
		for key, attribute in (("scheduleDate", "schedule_date"),
				("scheduleRepeatPeriod", "schedule_repeat_period")):
			value = params.get(key, 0)
			if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 2147483647:
				raise ValueError(f"{key} must be a non-negative 32-bit integer")
			setattr(request, attribute, value)
		if request.schedule_repeat_period and not request.schedule_date:
			raise ValueError("scheduleRepeatPeriod requires a non-zero scheduleDate")
		return send_request(request, RequestCallback(lambda _response, _error: None),
			account=account)
	if location is not None:
		if photo or document or path is not None:
			raise ValueError("send_message cannot combine location and file media")
		if type(location).__name__ != "TL_messageMediaGeo":
			raise TypeError("location must be a TLRPC.TL_messageMediaGeo")
		geo = getattr(location, "geo", None)
		latitude = getattr(geo, "lat", None)
		longitude = getattr(geo, "_long", getattr(geo, "longitude", None))
		if (isinstance(latitude, bool) or not isinstance(latitude, (int, float))
				or not math.isfinite(latitude) or not -90 <= latitude <= 90):
			raise ValueError("location latitude must be between -90 and 90")
		if (isinstance(longitude, bool) or not isinstance(longitude, (int, float))
				or not math.isfinite(longitude) or not -180 <= longitude <= 180):
			raise ValueError("location longitude must be between -180 and 180")
		caption = params.get("message") or params.get("caption", "")
		if not isinstance(caption, str):
			raise TypeError("message or caption must be a string")
		if parse_mode not in (None, "") and not isinstance(parse_mode, str):
			raise TypeError("parse_mode must be a string or None")
		if parse_mode:
			from text_formatting import parse_text
			formatted = parse_text(caption, parse_mode)
		else:
			formatted = {"message": caption, "entities": []}
		entities = params.get("entities")
		if entities is not None:
			if not isinstance(entities, list) or any(
					not isinstance(item, dict) for item in entities):
				raise TypeError("entities must be a list of entity dictionaries")
			if not parse_mode:
				from text_formatting import normalize_entities
				formatted = {"message": caption,
					"entities": normalize_entities(entities)}
		effect = {"type": "send_location", "account": account,
			"peer": peer, "latitude": float(latitude),
			"longitude": float(longitude), "text": formatted["message"],
			"entities": formatted["entities"]}
		if params.get("replyMarkup") is not None:
			effect["reply_markup"] = _rpc_reply_markup(params["replyMarkup"])
		for key in ("replyToMsg", "replyToTopMsg", "scheduleDate",
				"scheduleRepeatPeriod"):
			value = params.get(key)
			if value is not None:
				if (isinstance(value, bool) or not isinstance(value, int)
						or not 0 <= value <= 9007199254740991):
					raise TypeError(f"{key} must be a non-negative integer")
				if key in {"replyToMsg", "replyToTopMsg"} and value == 0:
					raise ValueError(f"{key} must be a positive message id")
				effect[key] = value
		if "replyToTopMsg" in effect and "replyToMsg" not in effect:
			raise ValueError("replyToTopMsg requires replyToMsg")
		if "scheduleRepeatPeriod" in effect and not effect.get("scheduleDate"):
			raise ValueError("scheduleRepeatPeriod requires a non-zero scheduleDate")
		if type(params.get("notify", True)) is not bool:
			raise TypeError("notify must be a boolean")
		effect["notify"] = params.get("notify", True)
		from desktop_effects import emit_effect
		emit_effect(effect)
		return None
	if photo or document or path is not None:
		if photo and document:
			raise ValueError("send_message cannot send photo and document together")
		caption = params.get("message") or params.get("caption", "")
		if not isinstance(caption, str):
			raise TypeError("message or caption must be a string")
		if not isinstance(path, str) or not path:
			raise TypeError("media send_message requires a local file path")
		mediaType = "photo" if photo else "document"
		if "entities" in params and not parse_mode:
			entities = params["entities"]
			if not isinstance(entities, list) or any(not isinstance(item, dict) for item in entities):
				raise TypeError("entities must be a list of entity dictionaries")
			from text_formatting import normalize_entities
			entities = normalize_entities(entities)
		else:
			entities = None
		return _send_file(mediaType, peer, path, caption=caption,
			account=account, parse_mode=parse_mode, entities=entities,
			replyMarkup=params.get("replyMarkup"),
			high_quality=params.get("sendingHighQuality", False),
			stars=params.get("stars", 0),
			quick_reply_shortcut_id=params.get("quick_reply_shortcut_id", 0),
			invert_media=params.get("invert_media", False),
			replyToMsg=params.get("replyToMsg"),
			replyToTopMsg=params.get("replyToTopMsg"),
			notify=params.get("notify", True),
			scheduleDate=params.get("scheduleDate"),
			scheduleRepeatPeriod=params.get("scheduleRepeatPeriod"),
			effect_id=params.get("effect_id"),
			hasMediaSpoilers=params.get("hasMediaSpoilers", False),
			ttl=params.get("ttl"))
	if params.get("ttl") is not None or params.get("hasMediaSpoilers", False) \
		or params.get("sendingHighQuality", False):
		raise ValueError("media-only send_message options require a media path")
	text = params.get("message")
	if not text:
		text = params.get("caption", text)
	if not isinstance(text, str):
		raise TypeError("message or caption must be a string")
	if not text:
		raise ValueError("Message text must not be empty")
	if parse_mode not in (None, "") and not isinstance(parse_mode, str):
		raise TypeError("parse_mode must be a string or None")
	if parse_mode:
		from text_formatting import parse_text
		formatted = parse_text(text, parse_mode)
	else:
		formatted = {"message": text, "entities": []}
	entities = params.get("entities")
	if entities is not None:
		if not isinstance(entities, list) or any(not isinstance(item, dict) for item in entities):
			raise TypeError("entities must be a list of entity dictionaries")
		if not parse_mode:
			from text_formatting import normalize_entities
			formatted = {"message": text, "entities": normalize_entities(entities)}
	effect = {"type": "send_message", "account": account,
		"peer": peer, "text": formatted["message"], "entities": formatted["entities"]}
	if params.get("replyMarkup") is not None:
		effect["reply_markup"] = _rpc_reply_markup(params["replyMarkup"])
	if not search_links:
		effect["searchLinks"] = False
	if disable_preview:
		effect["searchLinks"] = False
	for key in ("replyToMsg", "replyToTopMsg", "scheduleDate", "scheduleRepeatPeriod", "effect_id"):
		value = params.get(key)
		if value is not None:
			if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 9007199254740991:
				raise TypeError(f"{key} must be a non-negative integer")
			if key in {"replyToMsg", "replyToTopMsg"} and value == 0:
				raise ValueError(f"{key} must be a positive message id")
			effect[key] = value
	if type(params.get("notify", True)) is not bool:
		raise TypeError("notify must be a boolean")
	effect["notify"] = params.get("notify", True)
	for key in ("stars", "quick_reply_shortcut_id"):
		value = params.get(key, 0)
		if (isinstance(value, bool) or not isinstance(value, int)
				or not 0 <= value <= 2147483647):
			raise TypeError(f"{key} must be a non-negative 32-bit integer")
		if value:
			effect[key] = value
	invert_media = params.get("invert_media", False)
	if type(invert_media) is not bool:
		raise TypeError("invert_media must be a boolean")
	if invert_media:
		effect["invert_media"] = True
	if "replyToTopMsg" in effect and "replyToMsg" not in effect:
		raise ValueError("replyToTopMsg requires replyToMsg")
	if "scheduleRepeatPeriod" in effect and not effect.get("scheduleDate"):
		raise ValueError("scheduleRepeatPeriod requires a non-zero scheduleDate")
	from desktop_effects import emit_effect
	emit_effect(effect)
	return None


def _send_file(media_type, peer, path, *, caption="", account=None,
		parse_mode=None, high_quality=False, entities=None, **kwargs):
	account = _resolve_account(account)
	if (isinstance(peer, bool) or not isinstance(peer, int) or peer == 0
		or abs(peer) > 9007199254740991):
		raise TypeError("peer must be a non-zero integer dialog id")
	if not isinstance(path, str) or not path:
		raise TypeError("path must be a non-empty local file path")
	if not isinstance(caption, str):
		raise TypeError("caption must be a string")
	if account is not None and (isinstance(account, bool) or not isinstance(account, int)
		or account < 0 or account > 9007199254740991):
		raise TypeError("account must be a non-negative integer")
	if parse_mode not in (None, "") and not isinstance(parse_mode, str):
		raise TypeError("parse_mode must be a string or None")
	if type(high_quality) is not bool:
		raise TypeError("high_quality must be a boolean")
	if media_type != "photo" and high_quality:
		raise TypeError("high_quality is only supported for photos")
	if "parse_mode" in kwargs:
		parse_mode = kwargs.pop("parse_mode")
	allowed = {"replyToMsg", "replyToTopMsg", "notify", "scheduleDate",
		"scheduleRepeatPeriod", "effect_id", "hasMediaSpoilers", "ttl",
		"stars", "quick_reply_shortcut_id", "invert_media", "replyMarkup"}
	unsupported = set(kwargs) - allowed
	if unsupported:
		option = sorted(unsupported)[0]
		raise NotImplementedError(f"client_utils.send_{media_type} option {option!r} is not supported yet")
	effect = {"type": "send_media", "media_type": media_type,
		"account": account, "peer": peer, "path": path,
		"caption": caption, "entities": []}
	if parse_mode:
		from text_formatting import parse_text
		formatted = parse_text(caption, parse_mode)
		effect["caption"] = formatted["message"]
		effect["entities"] = formatted["entities"]
	elif entities is not None:
		effect["entities"] = entities
	if media_type == "photo":
		effect["high_quality"] = high_quality
	if kwargs.get("replyMarkup") is not None:
		effect["reply_markup"] = _rpc_reply_markup(kwargs["replyMarkup"])
	if type(kwargs.get("hasMediaSpoilers", False)) is not bool:
		raise TypeError("hasMediaSpoilers must be a boolean")
	effect["hasMediaSpoilers"] = kwargs.get("hasMediaSpoilers", False)
	for key in ("stars", "quick_reply_shortcut_id"):
		value = kwargs.get(key, 0)
		if (isinstance(value, bool) or not isinstance(value, int)
				or not 0 <= value <= 2147483647):
			raise TypeError(f"{key} must be a non-negative 32-bit integer")
		if value:
			effect[key] = value
	invert_media = kwargs.get("invert_media", False)
	if type(invert_media) is not bool:
		raise TypeError("invert_media must be a boolean")
	if invert_media:
		effect["invert_media"] = True
	for key in ("replyToMsg", "replyToTopMsg", "scheduleDate", "scheduleRepeatPeriod"):
		value = kwargs.get(key)
		if value is not None:
			if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 9007199254740991:
				raise TypeError(f"{key} must be a non-negative integer")
			if key == "replyToMsg" and value == 0:
				raise ValueError("replyToMsg must be a positive message id")
			effect[key] = value
	if "replyToTopMsg" in effect and (effect["replyToTopMsg"] == 0
		or "replyToMsg" not in effect):
		raise ValueError("replyToTopMsg requires a positive replyToMsg")
	if "scheduleRepeatPeriod" in effect and not effect.get("scheduleDate"):
		raise ValueError("scheduleRepeatPeriod requires a non-zero scheduleDate")
	if "ttl" in kwargs and kwargs["ttl"] is not None:
		ttl = kwargs["ttl"]
		if isinstance(ttl, bool) or not isinstance(ttl, int) or ttl < 0 or ttl > 9007199254740991:
			raise TypeError("ttl must be a non-negative integer")
		if ttl and effect.get("scheduleDate"):
			raise ValueError("ttl cannot be used with scheduled media")
		if ttl:
			effect["ttl"] = ttl
	if "effect_id" in kwargs and kwargs["effect_id"] is not None:
		value = kwargs["effect_id"]
		if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 9007199254740991:
			raise TypeError("effect_id must be a non-negative integer")
		effect["effect_id"] = value
	if type(kwargs.get("notify", True)) is not bool:
		raise TypeError("notify must be a boolean")
	effect["notify"] = kwargs.get("notify", True)
	from desktop_effects import emit_effect
	emit_effect(effect)
	return None


def send_document(peer, file_path, caption="", *, account=None, parse_mode=None, **kwargs):
	"""Send a local file as a document using Desktop's native upload pipeline."""
	return _send_file("document", peer, file_path, caption=caption,
		account=account, parse_mode=parse_mode, **kwargs)


def send_photo(peer, file_path, caption="", high_quality=False,
		*, account=None, parse_mode=None, **kwargs):
	"""Send a local image as a Telegram photo."""
	return _send_file("photo", peer, file_path, caption=caption,
		high_quality=high_quality, account=account, parse_mode=parse_mode, **kwargs)


def send_video(peer, file_path, caption="", *, account=None, parse_mode=None, **kwargs):
	"""Send a local video using Desktop's media preparation pipeline."""
	return _send_file("video", peer, file_path, caption=caption,
		account=account, parse_mode=parse_mode, **kwargs)


def send_audio(peer, file_path, caption="", *, account=None, parse_mode=None, **kwargs):
	"""Send a local audio file using Desktop's media preparation pipeline."""
	return _send_file("audio", peer, file_path, caption=caption,
		account=account, parse_mode=parse_mode, **kwargs)


def edit_message(message_obj, text=None, file_path=None, with_spoiler=False,
		*, account=None, parse_mode=None, **kwargs):
	"""Edit a message represented by the desktop's read-only menu proxy."""
	if account is None:
		account = get_hook_account()
	data = getattr(message_obj, "_data", None)
	if not isinstance(data, dict):
		raise TypeError("message must be a DesktopMessage context object")
	try:
		message_id = message_obj.getId()
		peer = message_obj.getDialogId()
	except (AttributeError, KeyError, TypeError) as error:
		raise TypeError("message must expose getId() and getDialogId()") from error
	if isinstance(message_id, bool) or not isinstance(message_id, int) or message_id <= 0:
		raise TypeError("message id must be a positive integer")
	if isinstance(peer, bool) or not isinstance(peer, int) or peer == 0:
		raise TypeError("message dialog id must be a non-zero integer")
	if text is not None and not isinstance(text, str):
		raise TypeError("text must be a string or None")
	if file_path is not None and (not isinstance(file_path, str) or not file_path):
		raise TypeError("file_path must be a non-empty local path or None")
	if text is None and file_path is None:
		raise ValueError("edit_message requires text or file_path")
	if kwargs:
		options = ", ".join(sorted(kwargs))
		raise NotImplementedError(
			"edit_message Android helper options are unavailable on Desktop: "
			+ options)
	if type(with_spoiler) is not bool:
		raise TypeError("with_spoiler must be a boolean")
	if parse_mode not in (None, "") and not isinstance(parse_mode, str):
		raise TypeError("parse_mode must be a string or None")
	if account is None:
		account = data.get("account")
	if account is not None and (isinstance(account, bool) or not isinstance(account, int)
		or account < 0 or account > 9007199254740991):
		raise TypeError("account must be a non-negative integer")
	formatted = {"message": text, "entities": []}
	if text is not None and parse_mode:
		from text_formatting import parse_text
		formatted = parse_text(text, parse_mode)
	from desktop_effects import emit_effect
	emit_effect({"type": "edit_message", "account": account,
		"peer": peer, "message_id": message_id,
		"text": formatted["message"], "entities": formatted["entities"],
		"file_path": file_path, "with_spoiler": with_spoiler})
	return None


def _unsupported(name):
	def operation(*args, **kwargs):
		raise NotImplementedError(
			f"client_utils.{name} needs a Telegram object/API bridge that AyuGram Desktop has not implemented"
		)
	return operation


def __getattr__(name):
	if name.startswith("__"):
		raise AttributeError(name)
	if name in {"send_request",
		"get_messages_controller", "get_media_data_controller"}:
		return _unsupported(name)
	raise AttributeError(f"module 'client_utils' has no attribute {name!r}")
