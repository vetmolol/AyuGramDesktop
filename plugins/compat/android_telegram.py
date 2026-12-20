"""Android Telegram compatibility adapters backed by Python and hook context."""

from __future__ import annotations

import os
import json
import base64
import shutil
import socket
import subprocess
import tempfile
import inspect
import io
import ipaddress
import mimetypes
import threading
import contextvars
import gc
import concurrent.futures
import math
import random
import time
import email.utils
import urllib.request
import urllib.parse
import urllib.error
import weakref
import re
import zlib
import struct
import uuid
import platform
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

from windows_dns_sd import WindowsDnsSd
from xposed import MethodReference, XC_MethodHook, XposedBridge

from client_utils import (get_account_context, get_hook_account,
	get_peer_context, get_selected_account)
from android_views import (BackupImageView, Button, CheckBox, CheckBox2, ColorStateList,
	CompoundButton, EditText, FrameLayout, Gravity, HorizontalScrollView,
	AdapterView, ArrayAdapter, BaseAdapter, ImageButton, LinearLayout, ListView, PopupWindow, RadioButton, RecyclerView,
	ScrollView, Space, Spinner, Switch,
	ImageView, ProgressBar, TextCheckCell, TextSettingsCell, TextView, Toast,
	SeekBar, VideoView, View, ViewGroup, WindowInsets, Animation,
	AnimationSet, AlphaAnimation, TranslateAnimation)

_java_class_names = {}
_desktop_resource_names = {}
_instance_lock = threading.RLock()


def _get_or_create_instance(cls, key):
	"""Avoid eagerly constructing and discarding account-scoped facades."""
	with _instance_lock:
		instance = cls._instances.get(key)
		if instance is None:
			instance = cls(key)
			cls._instances[key] = instance
		return instance


def _desktop_resource_name(resource_id, resource_type="drawable"):
	entry = _desktop_resource_names.get(int(resource_id))
	return (entry[2] if entry and entry[1] == resource_type else None)


def _desktop_icon_pack_payload(resource_name):
	manager = globals().get("_DESKTOP_ICON_MANAGER")
	if manager is None or not isinstance(resource_name, str):
		return None
	return manager.resolveIcon(resource_name)


def _call_notification_observer(observer, notification_id, account, args):
	"""Call Chaquopy's Object... callback shape while retaining Python varargs."""
	callback = observer.didReceivedNotification
	try:
		parameters = inspect.signature(callback).parameters.values()
		positional = [parameter for parameter in parameters
			if parameter.kind in (parameter.POSITIONAL_ONLY,
				parameter.POSITIONAL_OR_KEYWORD)]
		variadic = any(parameter.kind is parameter.VAR_POSITIONAL
			for parameter in parameters)
	except (TypeError, ValueError):
		positional, variadic = [], True
	if not variadic and len(positional) == 3:
		return callback(notification_id, account, list(args))
	return callback(notification_id, account, *args)


def _validate_account(account, adapter):
	if isinstance(account, bool) or not isinstance(account, int) or account < 0:
		raise ValueError(f"{adapter} account must be a non-negative integer")
	return account


def _peer_context_for_account(account):
	base = get_account_context(account)
	context = get_peer_context()
	context_account = context.get("_ayu_account")
	if context_account is None:
		context_account = get_hook_account()
	if context_account is None:
		try:
			context_account = get_selected_account()
		except RuntimeError:
			return base
	return {**base, **context} if context_account == account else base

# Generated from exteraGram NotificationCenter.java at b4d852f.
_NOTIFICATION_NAMES = (
	"didReceiveNewMessages",
	"onUpdateLoginToken",
	"updateInterfaces",
	"dialogsNeedReload",
	"closeChats",
	"closeChatActivity",
	"closeProfileActivity",
	"messagesDeleted",
	"historyCleared",
	"messagesRead",
	"threadMessagesRead",
	"monoForumMessagesRead",
	"commentsRead",
	"changeRepliesCounter",
	"messagesDidLoad",
	"didLoadSponsoredMessages",
	"didLoadSendAsPeers",
	"updateDefaultSendAsPeer",
	"messagesDidLoadWithoutProcess",
	"loadingMessagesFailed",
	"messageReceivedByAck",
	"messageReceivedByServer",
	"messageReceivedByServer2",
	"messageSendError",
	"forceImportContactsStart",
	"contactsDidLoad",
	"contactsImported",
	"hasNewContactsToImport",
	"chatDidCreated",
	"chatDidFailCreate",
	"chatInfoDidLoad",
	"chatInfoCantLoad",
	"mediaDidLoad",
	"mediaCountDidLoad",
	"mediaCountsDidLoad",
	"encryptedChatUpdated",
	"messagesReadEncrypted",
	"encryptedChatCreated",
	"dialogPhotosLoaded",
	"reloadDialogPhotos",
	"folderBecomeEmpty",
	"removeAllMessagesFromDialog",
	"notificationsSettingsUpdated",
	"blockedUsersDidLoad",
	"openedChatChanged",
	"didCreatedNewDeleteTask",
	"mainUserInfoChanged",
	"privacyRulesUpdated",
	"updateMessageMedia",
	"replaceMessagesObjects",
	"didSetPasscode",
	"passcodeDismissed",
	"twoStepPasswordChanged",
	"didSetOrRemoveTwoStepPassword",
	"didRemoveTwoStepPassword",
	"replyMessagesDidLoad",
	"didLoadPinnedMessages",
	"newSessionReceived",
	"didReceivedWebpages",
	"didReceivedWebpagesInUpdates",
	"stickersDidLoad",
	"diceStickersDidLoad",
	"featuredStickersDidLoad",
	"featuredEmojiDidLoad",
	"groupStickersDidLoad",
	"messagesReadContent",
	"botInfoDidLoad",
	"userInfoDidLoad",
	"pinnedInfoDidLoad",
	"botKeyboardDidLoad",
	"chatSearchResultsAvailable",
	"hashtagSearchUpdated",
	"chatSearchResultsLoading",
	"musicDidLoad",
	"moreMusicDidLoad",
	"needShowAlert",
	"needShowPlayServicesAlert",
	"didUpdateMessagesViews",
	"needReloadRecentDialogsSearch",
	"peerSettingsDidLoad",
	"wasUnableToFindCurrentLocation",
	"reloadHints",
	"reloadInlineHints",
	"reloadGuestBotHints",
	"reloadWebappsHints",
	"newDraftReceived",
	"recentDocumentsDidLoad",
	"needAddArchivedStickers",
	"archivedStickersCountDidLoad",
	"paymentFinished",
	"channelRightsUpdated",
	"openArticle",
	"articleClosed",
	"updateMentionsCount",
	"didUpdatePollResults",
	"chatOnlineCountDidLoad",
	"videoLoadingStateChanged",
	"stopAllHeavyOperations",
	"startAllHeavyOperations",
	"stopSpoilers",
	"startSpoilers",
	"sendingMessagesChanged",
	"didUpdateReactions",
	"didUpdateExtendedMedia",
	"didVerifyMessagesStickers",
	"scheduledMessagesUpdated",
	"newSuggestionsAvailable",
	"didLoadChatInviter",
	"didLoadChatAdmins",
	"historyImportProgressChanged",
	"stickersImportProgressChanged",
	"stickersImportComplete",
	"dialogDeleted",
	"webViewResultSent",
	"voiceTranscriptionUpdate",
	"animatedEmojiDocumentLoaded",
	"recentEmojiStatusesUpdate",
	"updateSearchSettings",
	"updateTranscriptionLock",
	"businessMessagesUpdated",
	"quickRepliesUpdated",
	"quickRepliesDeleted",
	"bookmarkAdded",
	"starReactionAnonymousUpdate",
	"businessLinksUpdated",
	"businessLinkCreated",
	"needDeleteBusinessLink",
	"messageTranslated",
	"messageTranslating",
	"dialogIsTranslatable",
	"dialogTranslate",
	"didGenerateFingerprintKeyPair",
	"walletPendingTransactionsChanged",
	"walletSyncProgressChanged",
	"httpFileDidLoad",
	"httpFileDidFailedLoad",
	"didUpdateConnectionState",
	"fileUploaded",
	"fileUploadFailed",
	"fileUploadProgressChanged",
	"fileLoadProgressChanged",
	"fileLoaded",
	"fileLoadFailed",
	"filePreparingStarted",
	"fileNewChunkAvailable",
	"filePreparingFailed",
	"dialogsUnreadCounterChanged",
	"messagePlayingProgressDidChanged",
	"messagePlayingDidReset",
	"messagePlayingPlayStateChanged",
	"messagePlayingDidStart",
	"messagePlayingDidSeek",
	"messagePlayingGoingToStop",
	"recordProgressChanged",
	"recordStarted",
	"recordStartError",
	"recordStopped",
	"recordPaused",
	"recordResumed",
	"screenshotTook",
	"albumsDidLoad",
	"audioDidSent",
	"audioRecordTooShort",
	"audioRouteChanged",
	"didStartedCall",
	"groupCallUpdated",
	"storyGroupCallUpdated",
	"groupCallSpeakingUsersUpdated",
	"groupCallScreencastStateChanged",
	"activeGroupCallsUpdated",
	"applyGroupCallVisibleParticipants",
	"groupCallTypingsUpdated",
	"didEndCall",
	"closeInCallActivity",
	"groupCallVisibilityChanged",
	"liveStoryUpdated",
	"liveStoryMessageUpdate",
	"appDidLogout",
	"configLoaded",
	"needDeleteDialog",
	"newEmojiSuggestionsAvailable",
	"themeUploadedToServer",
	"themeUploadError",
	"dialogFiltersUpdated",
	"filterSettingsUpdated",
	"suggestedFiltersLoaded",
	"updateBotMenuButton",
	"giftsToUserSent",
	"didStartedMultiGiftsSelector",
	"boostedChannelByUser",
	"boostByChannelCreated",
	"didUpdatePremiumGiftStickers",
	"didUpdateTonGiftStickers",
	"didUpdatePremiumGiftFieldIcon",
	"storiesEnabledUpdate",
	"storiesBlocklistUpdate",
	"storiesLimitUpdate",
	"storiesSendAsUpdate",
	"unconfirmedAuthUpdate",
	"dialogPhotosUpdate",
	"channelRecommendationsLoaded",
	"savedMessagesDialogsUpdate",
	"savedReactionTagsUpdate",
	"userIsPremiumBlockedUpadted",
	"storyAlbumsCollectionsUpdate",
	"savedMessagesForwarded",
	"emojiKeywordsLoaded",
	"smsJobStatusUpdate",
	"storyQualityUpdate",
	"openBoostForUsersDialog",
	"groupRestrictionsUnlockedByBoosts",
	"chatWasBoostedByUser",
	"groupPackUpdated",
	"timezonesUpdated",
	"customStickerCreated",
	"premiumFloodWaitReceived",
	"availableEffectsUpdate",
	"starOptionsLoaded",
	"starGiftOptionsLoaded",
	"starGiveawayOptionsLoaded",
	"starBalanceUpdated",
	"starTransactionsLoaded",
	"starSubscriptionsLoaded",
	"factCheckLoaded",
	"botStarsUpdated",
	"botStarsTransactionsLoaded",
	"channelStarsUpdated",
	"updateAllMessages",
	"starGiftsLoaded",
	"starUserGiftsLoaded",
	"starUserGiftCollectionsLoaded",
	"starGiftSoldOut",
	"updateStories",
	"botDownloadsUpdate",
	"channelSuggestedBotsUpdate",
	"channelConnectedBotsUpdate",
	"adminedChannelsLoaded",
	"messagesFeeUpdated",
	"commonChatsLoaded",
	"appConfigUpdated",
	"activeAuctionsUpdated",
	"conferenceEmojiUpdated",
	"contentSettingsLoaded",
	"musicListLoaded",
	"musicIdsLoaded",
	"profileMusicUpdated",
	"updatedChatRanks",
	"joinedGroup",
	"loadedAiComposeTones",
	"updatedChatbot",
	"walletUpdate",
	"walletTransactionsUpdate",
	"activeAccountChanged",
	"pushMessagesUpdated",
	"wallpapersDidLoad",
	"wallpapersNeedReload",
	"didReceiveSmsCode",
	"didReceiveCall",
	"emojiLoaded",
	"invalidateMotionBackground",
	"closeOtherAppActivities",
	"cameraInitied",
	"didReplacedPhotoInMemCache",
	"didSetNewTheme",
	"themeListUpdated",
	"didApplyNewTheme",
	"themeAccentListUpdated",
	"needCheckSystemBarColors",
	"needShareTheme",
	"needSetDayNightTheme",
	"goingToPreviewTheme",
	"locationPermissionGranted",
	"locationPermissionDenied",
	"reloadInterface",
	"suggestedLangpack",
	"didSetNewWallpapper",
	"proxySettingsChanged",
	"proxyCheckDone",
	"proxyChangedByRotation",
	"proxyPingUpdated",
	"liveLocationsChanged",
	"newLocationAvailable",
	"liveLocationsCacheChanged",
	"notificationsCountUpdated",
	"playerDidStartPlaying",
	"closeSearchByActiveAction",
	"messagePlayingSpeedChanged",
	"screenStateChanged",
	"didClearDatabase",
	"voipServiceCreated",
	"webRtcMicAmplitudeEvent",
	"webRtcSpeakerAmplitudeEvent",
	"showBulletin",
	"appUpdateAvailable",
	"appUpdateLoading",
	"onDatabaseMigration",
	"onEmojiInteractionsReceived",
	"emojiPreviewThemesChanged",
	"reactionsDidLoad",
	"attachMenuBotsDidLoad",
	"chatAvailableReactionsUpdated",
	"dialogsUnreadReactionsCounterChanged",
	"dialogsUnreadPollVotesCounterChanged",
	"onDatabaseOpened",
	"onDownloadingFilesChanged",
	"onActivityResultReceived",
	"onRequestPermissionResultReceived",
	"onUserRingtonesUpdated",
	"currentUserPremiumStatusChanged",
	"premiumPromoUpdated",
	"premiumStatusChangedGlobal",
	"currentUserShowLimitReachedDialog",
	"billingProductDetailsUpdated",
	"billingConfirmPurchaseError",
	"premiumStickersPreviewLoaded",
	"userEmojiStatusUpdated",
	"requestPermissions",
	"permissionsGranted",
	"activityPermissionsGranted",
	"topicsDidLoaded",
	"chatSwitchedForum",
	"didUpdateGlobalAutoDeleteTimer",
	"onDatabaseReset",
	"wallpaperSettedToUser",
	"storiesUpdated",
	"storyDeleted",
	"storiesListUpdated",
	"storiesDraftsUpdated",
	"chatlistFolderUpdate",
	"uploadStoryProgress",
	"uploadStoryEnd",
	"customTypefacesLoaded",
	"stealthModeChanged",
	"onReceivedChannelDifference",
	"storiesReadUpdated",
	"nearEarEvent",
	"translationModelDownloading",
	"translationModelDownloaded",
	"botForumTopicDidCreate",
	"botForumDraftUpdate",
	"botForumDraftDelete",
	"tlSchemeParseException",
	"memoryLeakFoundException",
	"callTabsVisibleToggled",
	"contactsTabVisibleToggled",
	"feedTabVisibleToggled",
	"feedNeedReload",
	"contactsPermissionBadgeCheck",
	"guardBotDecisionResult",
	"webBrowserSettingsUpdate",
	"communityPendingRequestsUpdate",
	"communitySwitchedCollapsed",
	"nowPlayingUpdated",
	"rolesUpdated",
	"servicesUpdated",
	"pluginsUpdated",
	"pluginIsNotResponding",
	"pluginSettingsRegistered",
	"pluginSettingsUnregistered",
	"pluginMenuItemsUpdated",
	"iconPackUpdated",
	"pillStackSettingsChanged",
	"pillStackLayoutChanged",
	"pluginsPySdkInfoChanged",
	"pluginAnalyzerUpdateChanged",
	"pluginCatalogUpdated",
	"playerColorsChanged",
	"exportStateChanged"
)


class NotificationCenterDelegate:
	"""Python callback base matching Telegram's notification delegate."""

	def didReceivedNotification(self, id, account, args):
		return self.didReceiveNotification(id, account, args)

	def didReceiveNotification(self, id, account, args):
		pass


class _NotificationObserversGroup:
	"""Manage account and global registrations for one Telegram delegate."""

	def __init__(self, center, observer, weak=False):
		self._center = center
		self._weak = weak
		self._observer = None if weak else observer
		self._observer_ref = weakref.ref(observer) if weak else None
		self._subscriptions = []
		self._ayu_weak_notification_group = weak
		self.__plugin_owner__ = None
		self._capture_owner()

	def _capture_owner(self):
		if self.__plugin_owner__ is not None:
			return
		try:
			from plugin_settings import _plugin
			owner = _plugin()
		except RuntimeError:
			return
		self.__plugin_owner__ = weakref.ref(owner)
		NotificationCenter._groups.add(self)

	def _get_observer(self):
		return self._observer_ref() if self._weak else self._observer

	def _add(self, center, notification_id):
		observer = self._get_observer()
		if center is None or observer is None:
			self.removeAllObservers()
			return self
		self._capture_owner()
		NotificationCenter._groups.add(self)
		center.addObserver(self if self._weak else observer, notification_id)
		self._subscriptions.append((center, notification_id))
		return self

	def add(self, notification_id):
		return self._add(self._center, notification_id)

	def addGlobal(self, notification_id):
		return self._add(NotificationCenter.getGlobalInstance(), notification_id)

	def didReceivedNotification(self, notification_id, account, *args):
		observer = self._get_observer()
		if observer is None:
			self.removeAllObservers()
			return
		_call_notification_observer(observer, notification_id, account, args)

	def removeAllObservers(self):
		observer = self if self._weak else self._get_observer()
		for center, notification_id in self._subscriptions:
			if observer is not None:
				center.removeObserver(observer, notification_id)
		self._subscriptions.clear()
		self._center = None
		self._observer = None
		self._observer_ref = None
		self.__plugin_owner__ = None
		NotificationCenter._groups.discard(self)


class NotificationCenter:
	"""Account and global observer centers for desktop plugin callbacks."""

	_notification_ids = {name: index for index, name in enumerate(
		_NOTIFICATION_NAMES, 1)}
	_notification_ids["messagesDidLoaded"] = _notification_ids["messagesDidLoad"]
	_instances = {}
	_groups = weakref.WeakSet()

	def __init__(self, account):
		self.account = account
		self._observers = {}

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		if isinstance(account, bool) or not isinstance(account, int) or account < 0:
			raise ValueError("NotificationCenter account must be a non-negative integer")
		return _get_or_create_instance(cls, account)

	@classmethod
	def getGlobalInstance(cls):
		return _get_or_create_instance(cls, -1)

	@classmethod
	def _id(cls, name):
		try:
			return cls._notification_ids[name]
		except KeyError as error:
			raise ValueError(f"Unknown Telegram NotificationCenter event: {name}") from error

	def addObserver(self, observer, notification_id):
		self._add_observer(observer, notification_id, weak=False)

	def addWeakObserver(self, observer, notification_id):
		if observer is None:
			return
		self._add_observer(observer, notification_id, weak=True)

	@staticmethod
	def _resolve_observer(observer):
		return observer() if isinstance(observer, weakref.ReferenceType) else observer

	@staticmethod
	def _observer_owner(observer):
		owner = getattr(observer, "__plugin_owner__", None)
		return owner() if isinstance(owner, weakref.ReferenceType) else owner

	def _add_observer(self, observer, notification_id, weak):
		if not callable(getattr(observer, "didReceivedNotification", None)):
			raise TypeError("observer must implement didReceivedNotification")
		if isinstance(notification_id, bool) or not isinstance(notification_id, int):
			raise TypeError("notification_id must be an integer")
		observers = self._observers.setdefault(notification_id, [])
		if not any(self._resolve_observer(item) is observer for item in observers):
			observers.append(weakref.ref(observer) if weak else observer)
			try:
				from plugin_settings import _plugin
				owner = _plugin()
			except RuntimeError:
				owner = None
			if owner is not None:
				setattr(observer, "__plugin_owner__",
					weakref.ref(owner) if getattr(observer,
						"_ayu_weak_notification_group", False) else owner)

	def removeObserver(self, observer, notification_id=None):
		ids = (tuple(self._observers) if notification_id is None
			else (notification_id,))
		for current_id in ids:
			observers = self._observers.get(current_id, [])
			self._observers[current_id] = [
				item for item in observers
				if self._resolve_observer(item) is not observer
			]
			if not self._observers[current_id]:
				self._observers.pop(current_id, None)

	def postNotificationName(self, notification_id, *args):
		for entry in tuple(self._observers.get(notification_id, ())):
			observer = self._resolve_observer(entry)
			if observer is None:
				observers = self._observers.get(notification_id, [])
				if entry in observers:
					observers.remove(entry)
				if not observers:
					self._observers.pop(notification_id, None)
				continue
			owner = self._observer_owner(observer)
			if owner is None:
				_call_notification_observer(
					observer, notification_id, self.account, args)
				continue
			from runtime import _plugin_scope
			with _plugin_scope(owner, self.account if self.account >= 0 else None):
				_call_notification_observer(
					observer, notification_id, self.account, args)

	@classmethod
	def dispatch(cls, name, account=None, args=(), global_center=False):
		if not isinstance(args, (tuple, list)):
			raise TypeError("notification args must be a tuple or list")
		center = cls.getGlobalInstance() if global_center else cls.getInstance(account)
		notification_id = cls._id(name)
		delivered = len(center._observers.get(notification_id, ()))
		center.postNotificationName(notification_id, *args)
		return delivered

	def createObserversGroup(self, observer):
		if not callable(getattr(observer, "didReceivedNotification", None)):
			raise TypeError("observer must implement didReceivedNotification")
		return _NotificationObserversGroup(self, observer)

	def createWeakObserversGroup(self, observer):
		if not callable(getattr(observer, "didReceivedNotification", None)):
			raise TypeError("observer must implement didReceivedNotification")
		return _NotificationObserversGroup(self, observer, weak=True)

	@classmethod
	def removePluginObservers(cls, plugin):
		for group in tuple(cls._groups):
			if cls._observer_owner(group) is plugin:
				group.removeAllObservers()
		for center in tuple(cls._instances.values()):
			for notification_id, observers in tuple(center._observers.items()):
				for entry in tuple(observers):
					observer = cls._resolve_observer(entry)
					if observer is None:
						current = center._observers.get(notification_id, [])
						if entry in current:
							current.remove(entry)
						if not current:
							center._observers.pop(notification_id, None)
						continue
					if cls._observer_owner(observer) is plugin:
						center.removeObserver(observer, notification_id)


class ConnectionsManager:
	"""Narrow account-bound connection-state adapter for plugin callbacks."""

	ConnectionStateConnecting = 1
	ConnectionStateWaitingForNetwork = 2
	ConnectionStateConnected = 3
	ConnectionStateConnectingToProxy = 4
	ConnectionStateUpdating = 5
	_instances = {}
	_states = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		if isinstance(account, bool) or not isinstance(account, int) or account < 0:
			raise ValueError("ConnectionsManager account must be non-negative")
		return _get_or_create_instance(cls, account)

	@classmethod
	def updateConnectionState(cls, account, state):
		if (isinstance(account, bool) or not isinstance(account, int) or account < 0
				or isinstance(state, bool) or state not in {1, 2, 3, 4, 5}):
			raise ValueError("Invalid ConnectionsManager account or connection state")
		cls._states[account] = state

	def getConnectionState(self):
		return self._states.get(self.account, self.ConnectionStateWaitingForNetwork)

	def getCurrentTime(self):
		return int(self._current_server_time())

	def getCurrentTimeMillis(self):
		return int(self._current_server_time() * 1000)

	def getTimeDifference(self):
		"""Return the account's sampled server-minus-local time difference."""
		context = get_account_context(self.account)
		server_time = context.get("server_time")
		wall_time = context.get("server_time_wall")
		if (isinstance(server_time, bool) or not isinstance(server_time, (int, float))
				or isinstance(wall_time, bool)
				or not isinstance(wall_time, (int, float))):
			return 0
		return int(server_time - wall_time)

	def _current_server_time(self):
		context = get_account_context(self.account)
		server_time = context.get("server_time")
		received_at = context.get("server_time_monotonic")
		if (isinstance(server_time, bool) or not isinstance(server_time, (int, float))
				or isinstance(received_at, bool)
				or not isinstance(received_at, (int, float))):
			return time.time()
		return server_time + max(time.monotonic() - received_at, 0)

	def sendRequest(self, request, delegate, flags=0):
		if isinstance(flags, bool) or not isinstance(flags, int):
			raise TypeError("ConnectionsManager.sendRequest flags must be an integer")
		if flags != 0:
			raise NotImplementedError(
				"ConnectionsManager.sendRequest only supports default request flags")
		from client_utils import send_request
		callback = getattr(delegate, "run", None)
		if not callable(callback):
			callback = delegate
		return send_request(request, callback, account=self.account)

	def checkProxy(self, address, port, username, password, secret, delegate):
		"""Asynchronously test a proxy endpoint and report latency in ms.

		SOCKS5 endpoints are tested with a proxy CONNECT to Telegram. MTProxy
		secrets use a TCP reachability probe because Desktop does not expose its
		obfuscated MTProxy handshake as a plugin API.
		"""
		if not isinstance(address, str) or not address.strip():
			raise ValueError("checkProxy address must be a non-empty hostname")
		if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
			raise ValueError("checkProxy port must be between 1 and 65535")
		for name, value in (("username", username), ("password", password),
				("secret", secret)):
			if not isinstance(value, str):
				raise TypeError(f"checkProxy {name} must be a string")
		callback = getattr(delegate, "run", None)
		if not callable(callback):
			callback = delegate
		if not callable(callback):
			raise TypeError("checkProxy delegate must be callable or implement run")

		def probe():
			started = time.monotonic()
			try:
				with socket.create_connection((address.strip(), port), timeout=5) as proxy:
					if not secret:
						proxy.settimeout(5)
						_socks5_connect(proxy, username, password)
					elapsed = max(0, int((time.monotonic() - started) * 1000))
			except (OSError, OverflowError, ValueError):
				elapsed = -1
			try:
				callback(elapsed)
			except Exception:
				# Java callbacks run on a network worker and cannot propagate to
				# the caller after checkProxy has returned.
				pass

		thread = threading.Thread(target=probe,
			name=f"ayugram-proxy-check-{self.account}", daemon=True)
		thread.start()
		return thread

	def setProxySettings(self, enabled, address, port, username="", password="", secret=""):
		if not isinstance(enabled, bool):
			raise TypeError("ConnectionsManager.setProxySettings enabled must be boolean")
		proxy_type = "mtproto" if secret else "socks5"
		from desktop_effects import emit_effect
		emit_effect({"type": "proxy_settings", "selected": {
			"type": proxy_type, "host": str(address), "port": int(port),
			"user": str(username), "password": str(secret or password)},
			"enabled": enabled})


def _socket_read_exact(connection, size):
	chunks = []
	remaining = size
	while remaining:
		chunk = connection.recv(remaining)
		if not chunk:
			raise OSError("Proxy closed during SOCKS5 negotiation")
		chunks.append(chunk)
		remaining -= len(chunk)
	return b"".join(chunks)


def _socks5_connect(connection, username, password):
	"""Authenticate and open a SOCKS5 tunnel to a Telegram DC endpoint."""
	user = username.encode("utf-8")
	secret = password.encode("utf-8")
	if len(user) > 255 or len(secret) > 255:
		raise ValueError("SOCKS5 username and password must fit in one byte")
	methods = b"\x00\x02" if user or secret else b"\x00"
	connection.sendall(b"\x05" + bytes((len(methods),)) + methods)
	version, method = _socket_read_exact(connection, 2)
	if version != 5 or method == 0xFF:
		raise OSError("SOCKS5 proxy rejected authentication methods")
	if method == 2:
		if not user and not secret:
			raise OSError("SOCKS5 proxy requires credentials")
		connection.sendall(b"\x01" + bytes((len(user),)) + user
			+ bytes((len(secret),)) + secret)
		version, status = _socket_read_exact(connection, 2)
		if version != 1 or status != 0:
			raise OSError("SOCKS5 username/password authentication failed")
	elif method != 0:
		raise OSError("SOCKS5 proxy selected an unsupported authentication method")

	destination = ipaddress.ip_address("149.154.167.50").packed
	connection.sendall(b"\x05\x01\x00\x01" + destination + b"\x01\xbb")
	version, status, _reserved, address_type = _socket_read_exact(connection, 4)
	if version != 5 or status != 0:
		raise OSError(f"SOCKS5 CONNECT to Telegram failed with status {status}")
	if address_type == 1:
		address_size = 4
	elif address_type == 4:
		address_size = 16
	elif address_type == 3:
		address_size = _socket_read_exact(connection, 1)[0]
	else:
		raise OSError("SOCKS5 proxy returned an invalid bound address")
	_socket_read_exact(connection, address_size + 2)

class _DesktopProxyInfo:
	def __init__(self, address="", port=0, username="", password="", secret="",
			proxy_type=None):
		self.address = address
		self.port = port
		self.username = username
		self.password = password
		self.secret = secret
		self.proxy_type = proxy_type or ("mtproto" if secret else "socks5")


class _ProxyVector(list):
	def size(self):
		return len(self)

	def get(self, index):
		return self[index]

	def add(self, *args):
		if len(args) == 1:
			self.append(args[0])
		elif len(args) == 2:
			index, value = args
			if isinstance(index, bool) or not isinstance(index, int):
				raise TypeError("ArrayList insertion index must be an integer")
			self.insert(index, value)
		else:
			raise TypeError("ArrayList.add expects a value or index and value")
		return True

	def remove(self, value):
		if isinstance(value, int) and not isinstance(value, bool):
			return self.pop(value)
		return super().remove(value)


class SharedConfig:
	"""Subset of Telegram's process-wide proxy settings used by exteraGram plugins."""

	ProxyInfo = _DesktopProxyInfo
	proxyList = _ProxyVector()
	currentProxy = None
	proxyEnabled = False
	proxyRotationEnabled = False
	_loaded = False
	_initial_selected = None
	_initial_enabled = False
	_initial_rotation = False

	@classmethod
	def _ensure_loaded(cls):
		if cls._loaded:
			return
		try:
			context = get_account_context(get_selected_account())
		except RuntimeError:
			context = {}
		cls._load_context(context)

	@classmethod
	def loadProxyList(cls):
		"""Refresh proxy settings from the active Desktop account context."""
		cls._loaded = False
		cls._ensure_loaded()

	@classmethod
	def _load_context(cls, context):
		if cls._loaded or not isinstance(context, dict):
			return
		proxies = context.get("proxy_list", [])
		def proxy_info(item):
			kind = item.get("type", "socks5")
			password = item.get("password", "")
			return _DesktopProxyInfo(item.get("host", ""), item.get("port", 0),
				item.get("user", ""), password,
				password if kind == "mtproto" else "", kind)
		cls.proxyList = _ProxyVector(
			proxy_info(item) for item in proxies if isinstance(item, dict))
		selected = context.get("selected_proxy")
		cls.currentProxy = (proxy_info(selected)
			if isinstance(selected, dict) and selected.get("type") != "none" else None)
		cls.proxyEnabled = context.get("proxy_enabled", False) is True
		cls.proxyRotationEnabled = context.get("proxy_rotation_enabled", False) is True
		cls._initial_selected = cls._proxy_key(cls.currentProxy)
		cls._initial_enabled = cls.proxyEnabled
		cls._initial_rotation = cls.proxyRotationEnabled
		cls._loaded = True

	@staticmethod
	def _proxy_key(proxy):
		if proxy is None:
			return None
		return (proxy.proxy_type, proxy.address, proxy.port, proxy.username,
			proxy.password, proxy.secret)

	@classmethod
	def addProxy(cls, proxy):
		cls._ensure_loaded()
		if not isinstance(proxy, _DesktopProxyInfo):
			raise TypeError("SharedConfig.addProxy expects ProxyInfo")
		cls.proxyList.add(proxy)

	@classmethod
	def deleteProxy(cls, proxy):
		cls._ensure_loaded()
		for index, current in enumerate(cls.proxyList):
			if current.address == proxy.address and current.port == proxy.port:
				return cls.proxyList.pop(index)
		return None

	@classmethod
	def saveProxyList(cls):
		cls._ensure_loaded()
		from desktop_effects import emit_effect
		def serialize(proxy):
			kind = proxy.proxy_type or ("mtproto" if proxy.secret else "socks5")
			return {"type": kind, "host": str(proxy.address), "port": int(proxy.port),
				"user": str(proxy.username), "password": str(proxy.secret or proxy.password)}
		effect = {"type": "proxy_settings",
			"proxy_list": [serialize(proxy) for proxy in cls.proxyList],
		}
		if (cls._proxy_key(cls.currentProxy) != cls._initial_selected
				or bool(cls.proxyEnabled) != cls._initial_enabled):
			effect["selected"] = serialize(cls.currentProxy) if cls.currentProxy else None
			effect["enabled"] = bool(cls.proxyEnabled)
		if bool(cls.proxyRotationEnabled) != cls._initial_rotation:
			effect["rotation_enabled"] = bool(cls.proxyRotationEnabled)
		emit_effect(effect)


for _notification_name, _notification_id in NotificationCenter._notification_ids.items():
	setattr(NotificationCenter, _notification_name, _notification_id)
NotificationCenter.NotificationCenterDelegate = NotificationCenterDelegate
NotificationCenter.ObserversGroup = _NotificationObserversGroup


class ChatObject:
	CHAT_TYPE_CHAT = 0
	CHAT_TYPE_CHANNEL = 2
	CHAT_TYPE_USER = 3
	CHAT_TYPE_MEGAGROUP = 4
	CHAT_TYPE_FORUM = 5
	ACTION_PIN = 0
	ACTION_CHANGE_INFO = 1
	ACTION_BLOCK_USERS = 2
	ACTION_INVITE = 3
	ACTION_ADD_ADMINS = 4
	ACTION_POST = 5
	ACTION_SEND = 6
	ACTION_SEND_MEDIA = 7
	ACTION_SEND_STICKERS = 8
	ACTION_EMBED_LINKS = 9
	ACTION_SEND_POLLS = 10
	ACTION_VIEW = 11
	ACTION_EDIT_MESSAGES = 12
	ACTION_DELETE_MESSAGES = 13
	ACTION_MANAGE_CALLS = 14
	ACTION_MANAGE_TOPICS = 15
	ACTION_SEND_PHOTO = 16
	ACTION_SEND_VIDEO = 17
	ACTION_SEND_MUSIC = 18
	ACTION_SEND_DOCUMENTS = 19
	ACTION_SEND_VOICE = 20
	ACTION_SEND_ROUND = 21
	ACTION_SEND_TEXT = 22
	ACTION_SEND_PLAIN = 22
	ACTION_SEND_GIFS = 23
	ACTION_MANAGE_DIRECT = 24
	ACTION_MANAGE_TAGS = 25
	ACTION_SEND_REACTIONS = 26
	ACTION_MANAGE_LINKED_CHATS = 27
	ACTION_MANAGE_WELCOME = 28
	VIDEO_FRAME_NO_FRAME = 0
	VIDEO_FRAME_REQUESTING = 1
	VIDEO_FRAME_HAS_FRAME = 2

	@staticmethod
	def isChannel(chat):
		return chat is not None and bool(getattr(chat, "is_channel", False))

	@staticmethod
	def isChannelOrGiga(chat):
		return ChatObject.isChannel(chat) and (
			not getattr(chat, "megagroup", False)
			or getattr(chat, "gigagroup", False))

	@staticmethod
	def isMegagroup(chat):
		return ChatObject.isChannel(chat) and bool(
			getattr(chat, "megagroup", False))

	@staticmethod
	def isChannelAndNotMegaGroup(chat):
		return ChatObject.isChannel(chat) and not ChatObject.isMegagroup(chat)

	@staticmethod
	def isForum(chat):
		return chat is not None and bool(getattr(chat, "forum", False))

	@staticmethod
	def isMonoForum(chat):
		return chat is not None and bool(getattr(chat, "monoforum", False))

	@staticmethod
	def isNotInChat(chat):
		return chat is None or any(bool(getattr(chat, field, False))
			for field in ("empty", "forbidden", "left", "kicked", "deactivated"))

	@staticmethod
	def isInChat(chat):
		return not ChatObject.isNotInChat(chat)

	@staticmethod
	def isKickedFromChat(chat):
		return chat is None or any(bool(getattr(chat, field, False))
			for field in ("empty", "forbidden", "kicked"))

	@staticmethod
	def isCreator(chat):
		return chat is not None and bool(getattr(chat, "creator", False))

	@staticmethod
	def hasAdminRights(chat):
		if chat is None:
			return False
		if hasattr(chat, "has_admin_rights"):
			return bool(chat.has_admin_rights)
		if ChatObject.isCreator(chat):
			return True
		rights = getattr(chat, "admin_rights", None)
		if isinstance(rights, dict):
			return bool(rights.get("flags", 0))
		return bool(getattr(rights, "flags", 0))

	@staticmethod
	def _can_send(chat, permission):
		return chat is not None and bool(getattr(chat, permission, False))

	@classmethod
	def canSendMessages(cls, chat):
		return cls._can_send(chat, "can_send_messages")

	@classmethod
	def canSendPlain(cls, chat):
		return cls.canSendMessages(chat)

	@classmethod
	def canSendPhoto(cls, chat):
		return cls._can_send(chat, "can_send_photos")

	@classmethod
	def canSendVideo(cls, chat):
		return cls._can_send(chat, "can_send_videos")

	@classmethod
	def canSendRoundVideo(cls, chat):
		return cls._can_send(chat, "can_send_round_video")

	@classmethod
	def canSendVoice(cls, chat):
		return cls._can_send(chat, "can_send_voice")

	@classmethod
	def canSendMusic(cls, chat):
		return cls._can_send(chat, "can_send_music")

	@classmethod
	def canSendDocument(cls, chat):
		return cls._can_send(chat, "can_send_documents")

	@classmethod
	def canSendStickers(cls, chat):
		return cls._can_send(chat, "can_send_stickers")

	@classmethod
	def canSendGifs(cls, chat):
		return cls._can_send(chat, "can_send_gifs")

	@classmethod
	def canSendPolls(cls, chat):
		return cls._can_send(chat, "can_send_polls")

	@classmethod
	def canSendEmbed(cls, chat):
		return cls._can_send(chat, "can_send_embed_links")

	@classmethod
	def canSendAnyMedia(cls, chat):
		return cls._can_send(chat, "can_send_media")

	@classmethod
	def canChangeChatInfo(cls, chat):
		return cls._can_send(chat, "can_change_info")

	@classmethod
	def canAddUsers(cls, chat):
		return cls._can_send(chat, "can_add_users")

	@classmethod
	def canAddAdmins(cls, chat):
		return cls._can_send(chat, "can_add_admins")

	@classmethod
	def canBlockUsers(cls, chat):
		return cls._can_send(chat, "can_block_users")

	@classmethod
	def canDeleteMessages(cls, chat):
		return cls._can_send(chat, "can_delete_messages")

	@classmethod
	def canPost(cls, chat):
		return cls._can_send(chat, "can_post_messages")

	@classmethod
	def canPinMessages(cls, chat):
		return cls._can_send(chat, "can_pin_messages")

	@classmethod
	def canCreateTopic(cls, chat):
		return cls._can_send(chat, "can_create_topics")

	@classmethod
	def canManageTopics(cls, chat):
		return cls._can_send(chat, "can_manage_topics")

	@classmethod
	def canManageCalls(cls, chat):
		return cls._can_send(chat, "can_manage_calls")

	@classmethod
	def canManageTags(cls, chat):
		return cls._can_send(chat, "can_manage_tags")

	@classmethod
	def canManageLinkedChats(cls, chat):
		return cls._can_send(chat, "can_manage_linked_chats")

	@classmethod
	def shouldSendAnonymously(cls, chat):
		return cls._can_send(chat, "should_send_anonymously")

	@classmethod
	def canAddBotsToChat(cls, chat):
		return cls._can_send(chat, "can_add_bots")

	@classmethod
	def canManageMyTag(cls, chat):
		return cls._can_send(chat, "can_manage_my_tag")


class UserObject:
	REPLY_BOT = 1271266957
	ANONYMOUS = 2666000
	VERIFY = 489000
	OAUTH = 489001

	@staticmethod
	def _value(user, name, default=None):
		return user.get(name, default) if isinstance(user, dict) else getattr(
			user, name, default)

	@classmethod
	def _integer(cls, user, name, default=0):
		value = cls._value(user, name, default)
		if isinstance(value, bool):
			return default
		if isinstance(value, int):
			return value
		if isinstance(value, float) and value.is_integer():
			return int(value)
		if isinstance(value, str):
			try:
				return int(value)
			except ValueError:
				pass
		return default

	@classmethod
	def isDeleted(cls, user):
		return user is None or bool(cls._value(user, "deleted", False)
			or cls._value(user, "empty", False))

	@classmethod
	def isContact(cls, user):
		return user is not None and bool(cls._value(user, "contact", False)
			or cls._value(user, "mutual_contact", False))

	@classmethod
	def isUserSelf(cls, user):
		return user is not None and bool(cls._value(user, "self", False))

	@classmethod
	def isBot(cls, user):
		return user is not None and bool(cls._value(user, "bot", False))

	@classmethod
	def getColorId(cls, user):
		if user is None:
			return 0
		return cls._integer(user, "color_id",
			cls._integer(user, "id", 0) % 7)

	@classmethod
	def getEmojiId(cls, user):
		if user is None:
			return 0
		color = cls._value(user, "color")
		return cls._integer(color, "background_emoji_id",
			cls._integer(user, "background_emoji_id", 0))

	@classmethod
	def getProfileColorId(cls, user):
		if user is None:
			return 0
		color = cls._value(user, "profile_color")
		return cls._integer(color, "color",
			cls._integer(user, "profile_color_id", -1))

	@classmethod
	def getOnlyProfileEmojiId(cls, user):
		if user is None:
			return 0
		color = cls._value(user, "profile_color")
		return cls._integer(color, "background_emoji_id",
			cls._integer(user, "profile_background_emoji_id", 0))

	@classmethod
	def getProfileEmojiId(cls, user):
		if user is None:
			return 0
		pattern = cls._integer(user, "emoji_status_pattern_document_id", 0)
		return pattern or cls.getOnlyProfileEmojiId(user)

	@classmethod
	def getProfileCollectibleId(cls, user):
		return cls._integer(user, "emoji_status_collectible_id", 0)

	@classmethod
	def getEmojiStatusDocumentId(cls, user):
		return cls._integer(user, "emoji_status_document_id", 0)

	@classmethod
	def isReplyUser(cls, user_id):
		return user_id in (708513, cls.REPLY_BOT)

	@classmethod
	def isAnonymous(cls, user_id):
		return user_id == cls.ANONYMOUS

	@classmethod
	def getPublicUsername(cls, user, editable=False):
		if user is None:
			return None
		username = cls._value(user, "username")
		if isinstance(username, str) and username:
			return username
		for item in cls._value(user, "usernames", ()) or ():
			active = bool(cls._value(item, "active", False))
			can_edit = bool(cls._value(item, "editable", False))
			value = cls._value(item, "username")
			if (active or editable and can_edit) and isinstance(value, str) and value:
				return value
		return None

	@classmethod
	def hasPublicUsername(cls, user, username):
		if user is None or not isinstance(username, str):
			return False
		if username.casefold() == (cls._value(user, "username", "") or "").casefold():
			return True
		for item in cls._value(user, "usernames", ()) or ():
			value = cls._value(item, "username", "") or ""
			if cls._value(item, "active", False) and username.casefold() == value.casefold():
				return True
		return False

	@classmethod
	def getUserName(cls, user):
		if user is None or cls.isDeleted(user):
			return "Hidden Name"
		name = " ".join(part for part in (
			cls._value(user, "first_name", ""),
			cls._value(user, "last_name", "")) if isinstance(part, str) and part)
		return name or "Hidden Name"

	@classmethod
	def getFirstName(cls, user, allowShort=True):
		if user is None or cls.isDeleted(user):
			return "DELETED"
		first = cls._value(user, "first_name", "") or ""
		last = cls._value(user, "last_name", "") or ""
		if not first:
			first = last
		elif not allowShort and len(first) <= 2:
			return cls.getUserName(user)
		return first or "Hidden Name"

	@classmethod
	def getForcedFirstName(cls, user):
		if user is None or cls.isDeleted(user):
			return "Hidden Name"
		name = cls._value(user, "first_name", "") or cls._value(
			user, "last_name", "") or "Hidden Name"
		index = name.find(" ", 2) if isinstance(name, str) else -1
		return name[:index] if index >= 0 else name

	@staticmethod
	def isService(user_id):
		return user_id in (333000, 777000, 42777)


class DialogObject:
	_ENCRYPTED_MASK = 0x4000000000000000
	_FOLDER_MASK = 0x2000000000000000
	_SIGN_MASK = 0x8000000000000000
	_ID_MASK = 0xFFFFFFFF

	@staticmethod
	def _valid_dialog_id(dialog_id):
		return isinstance(dialog_id, int) and not isinstance(dialog_id, bool)

	@staticmethod
	def isEncryptedDialog(dialog_id):
		return bool(DialogObject._valid_dialog_id(dialog_id)
			and dialog_id & DialogObject._ENCRYPTED_MASK
			and not dialog_id & DialogObject._SIGN_MASK)

	@staticmethod
	def isFolderDialogId(dialog_id):
		return bool(DialogObject._valid_dialog_id(dialog_id)
			and dialog_id & DialogObject._FOLDER_MASK
			and not dialog_id & DialogObject._SIGN_MASK)

	@staticmethod
	def isChannel(dialog):
		if dialog is None:
			return False
		flags = getattr(dialog, "flags", 0)
		return bool(getattr(dialog, "is_channel", False)
			or isinstance(flags, int) and not isinstance(flags, bool) and flags & 1)

	@staticmethod
	def isChatDialog(dialog_id):
		return (DialogObject._valid_dialog_id(dialog_id) and dialog_id < 0
			and not DialogObject.isEncryptedDialog(dialog_id)
			and not DialogObject.isFolderDialogId(dialog_id))

	@staticmethod
	def isUserDialog(dialog_id):
		return (DialogObject._valid_dialog_id(dialog_id) and dialog_id > 0
			and not DialogObject.isEncryptedDialog(dialog_id)
			and not DialogObject.isFolderDialogId(dialog_id))

	@staticmethod
	def makeEncryptedDialogId(chat_id):
		return DialogObject._ENCRYPTED_MASK | (chat_id & DialogObject._ID_MASK)

	@staticmethod
	def getEncryptedChatId(dialog_id):
		return dialog_id & DialogObject._ID_MASK

	@staticmethod
	def makeFolderDialogId(folder_id):
		return DialogObject._FOLDER_MASK | (folder_id & DialogObject._ID_MASK)

	@staticmethod
	def getFolderId(dialog_id):
		return dialog_id & DialogObject._ID_MASK

	@staticmethod
	def getDialogId(obj):
		if obj is None:
			return 0
		kind = getattr(obj, "kind", None)
		if kind == "self":
			return 0
		if kind in {"user", "chat", "channel"}:
			value = getattr(obj, "id", getattr(obj,
				{"user": "user_id", "chat": "chat_id",
				"channel": "channel_id"}[kind], 0))
			return value if kind == "user" else -value
		for field, sign in (("user_id", 1), ("chat_id", -1),
				("channel_id", -1)):
			value = getattr(obj, field, 0)
			if isinstance(value, int) and not isinstance(value, bool) and value:
				return sign * value
		value = getattr(obj, "id", 0)
		if isinstance(value, bool) or not isinstance(value, int):
			return 0
		if hasattr(obj, "first_name") or hasattr(obj, "bot"):
			return value
		if hasattr(obj, "title") or hasattr(obj, "participants_count"):
			return -value
		return 0

	@staticmethod
	def getPeerDialogId(peer):
		return DialogObject.getDialogId(peer)

	@staticmethod
	def getLastMessageOrDraftDate(dialog, draft):
		last_message = getattr(dialog, "last_message_date", 0) if dialog else 0
		draft_date = getattr(draft, "date", 0) if draft else 0
		return draft_date if draft and draft_date >= last_message else last_message


class UserConfig:
	_instances = {}
	MAX_ACCOUNT_DEFAULT_COUNT = 3
	MAX_ACCOUNT_COUNT = 4
	selectedAccount = -1

	@staticmethod
	def getInstance(account):
		_validate_account(account, "UserConfig")
		return UserConfig._instances.setdefault(account, UserConfig(account))

	def __init__(self, account):
		self.account = account

	def getClientUserId(self):
		context = _peer_context_for_account(self.account)
		value = context.get("self_user_id", 0)
		if isinstance(value, bool):
			return 0
		if isinstance(value, int):
			return value
		if isinstance(value, float) and value.is_integer():
			return int(value)
		return 0

	def isClientActivated(self):
		return self.getClientUserId() > 0

	def getCurrentUser(self):
		context = _peer_context_for_account(self.account)
		user = context.get("self_user")
		return SimpleNamespace(**user) if isinstance(user, dict) else None

	@staticmethod
	def getActivatedAccountsCount():
		from client_utils import _account_contexts
		return sum(1 for context in _account_contexts.values()
			if isinstance(context, dict) and _valid_self_user_id(
				context.get("self_user_id")))


def _valid_self_user_id(value):
	return (isinstance(value, int) and not isinstance(value, bool) and value > 0
		or isinstance(value, float) and value.is_integer() and value > 0)


class TLContact:
	def __init__(self, user_id=0, mutual=False):
		self.user_id = int(user_id)
		self.mutual = bool(mutual)


class ContactsController:
	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "ContactsController")
		return _get_or_create_instance(cls, account)

	@property
	def contactsLoaded(self):
		return bool(_peer_context_for_account(self.account).get(
			"contacts_loaded", False))

	@property
	def contacts(self):
		values = _peer_context_for_account(self.account).get("contacts", [])
		if not isinstance(values, list):
			return _MutableVector()
		return _MutableVector(TLContact(item.get("user_id", 0),
			item.get("mutual", False)) for item in values
			if isinstance(item, dict))

	@property
	def contactsDict(self):
		return _JavaMap({contact.user_id: contact for contact in self.contacts})

	def isContact(self, userId):
		if isinstance(userId, bool) or not isinstance(userId, (int, float)):
			return False
		if isinstance(userId, float) and not userId.is_integer():
			return False
		userId = int(userId)
		return any(isinstance(item, dict) and item.get("user_id") == userId
			for item in _peer_context_for_account(self.account).get(
				"contacts", []))

	def isLoadingContacts(self):
		return bool(_peer_context_for_account(self.account).get(
			"contacts_loading", False))


class AccountInstance:
	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "AccountInstance")
		return _get_or_create_instance(cls, account)

	def getMessagesController(self):
		return MessagesController.getInstance(self.account)

	def getLocationController(self):
		return _DesktopLocationController.getInstance(self.account)

	def getMessagesStorage(self):
		return _DesktopMessagesStorage.getInstance(self.account)

	def getUserConfig(self):
		return UserConfig.getInstance(self.account)

	def getContactsController(self):
		return ContactsController.getInstance(self.account)

	def getMediaDataController(self):
		return MediaDataController.getInstance(self.account)

	def getConnectionsManager(self):
		return ConnectionsManager.getInstance(self.account)

	def getNotificationCenter(self):
		return NotificationCenter.getInstance(self.account)

	def getSendMessagesHelper(self):
		from android_telegram import _SendMessagesHelper
		return _SendMessagesHelper.getInstance(self.account)

	def getFileLoader(self):
		return FileLoader.getInstance(self.account)

	def getDownloadController(self):
		return _DesktopDownloadController.getInstance(self.account)

	def getNotificationsSettings(self):
		return _DesktopNotificationsSettings.getInstance(self.account)

	def getNotificationsController(self):
		return _DesktopNotificationsController.getInstance(self.account)


class _DesktopNotificationsController:
	"""Account-scoped subset of Telegram's notification controller."""

	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "NotificationsController")
		return _get_or_create_instance(cls, account)


	@property
	def showBadgeMuted(self):
		return self.accountInstance.getNotificationsSettings().getBoolean(
			"badgeNumberMuted", False)

	@property
	def showBadgeMessages(self):
		return self.accountInstance.getNotificationsSettings().getBoolean(
			"badgeNumberMessages", True)

	@property
	def accountInstance(self):
		return AccountInstance.getInstance(self.account)

	@property
	def showBadgeNumber(self):
		return self.accountInstance.getNotificationsSettings().getBoolean(
			"badgeNumberMessages", True)

	@property
	def inChatSoundEnabled(self):
		return self.accountInstance.getNotificationsSettings().getBoolean(
			"inChatSound", True)


class _DesktopSparseArray:
	_KEY_BITS = 32

	def __init__(self, initial_capacity=10):
		if (isinstance(initial_capacity, bool)
				or not isinstance(initial_capacity, int)
				or initial_capacity < 0):
			raise ValueError("SparseArray capacity must be a non-negative integer")
		self._values = {}

	def _validate_key(self, key):
		if isinstance(key, bool) or not isinstance(key, int):
			raise TypeError("SparseArray keys must be integers")
		minimum, maximum = -(1 << (self._KEY_BITS - 1)), (1 << (self._KEY_BITS - 1)) - 1
		if not minimum <= key <= maximum:
			raise OverflowError(
				f"SparseArray key is outside the signed {self._KEY_BITS}-bit range")
		return int(key)

	def _keys(self):
		return sorted(self._values)

	def get(self, key, default=None):
		return self._values.get(self._validate_key(key), default)

	def put(self, key, value):
		self._values[self._validate_key(key)] = value

	def append(self, key, value):
		key = self._validate_key(key)
		if self._values and key <= max(self._values):
			return self.put(key, value)
		self._values[key] = value

	def remove(self, key):
		self._values.pop(self._validate_key(key), None)

	delete = remove

	def removeAt(self, index):
		self._values.pop(self.keyAt(index), None)

	def removeAtRange(self, index, length):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("SparseArray index must be an integer")
		if isinstance(length, bool) or not isinstance(length, int):
			raise TypeError("SparseArray range length must be an integer")
		if index < 0 or index > self.size():
			raise IndexError("SparseArray range index is out of bounds")
		if length <= 0:
			return
		for key in self._keys()[index:index + length]:
			self._values.pop(key, None)

	def clear(self):
		self._values.clear()

	def isEmpty(self):
		return not self._values

	def contains(self, key):
		return self._validate_key(key) in self._values

	def indexOfKey(self, key):
		key = self._validate_key(key)
		try:
			return self._keys().index(key)
		except ValueError:
			return -1

	def indexOfValue(self, value):
		for index, key in enumerate(self._keys()):
			if self._values[key] == value:
				return index
		return -1

	def size(self):
		return len(self._values)

	def keyAt(self, index):
		if (isinstance(index, bool) or not isinstance(index, int)
				or not 0 <= index < self.size()):
			raise IndexError("SparseArray index is out of bounds")
		return self._keys()[index]

	def valueAt(self, index):
		return self._values[self.keyAt(index)]

	def setValueAt(self, index, value):
		self._values[self.keyAt(index)] = value

	def clone(self):
		result = type(self)(self.size())
		result._values.update(self._values)
		return result

	def __len__(self):
		return self.size()


class _DesktopLongSparseArray(_DesktopSparseArray):
	_KEY_BITS = 64


class _DesktopLocationController:
	_instances = {}

	def __init__(self, account):
		self.account = account
		self.locationsCache = _DesktopSparseArray()

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "LocationController")
		return _get_or_create_instance(cls, account)

	def loadLiveLocations(self, dialog_id):
		if isinstance(dialog_id, bool) or not isinstance(dialog_id, int):
			raise TypeError("dialog_id must be an integer")
		from client_utils import send_request
		from org.telegram.tgnet import TLRPC
		peer = MessagesController.getInstance(self.account).getInputPeer(dialog_id)
		if peer is None:
			raise ValueError("dialog_id is not present in the loaded account snapshot")
		request = TLRPC.TL_messages_getRecentLocations()
		request.peer = peer
		request.limit = 100
		request.hash = 0

		def completed(response, error):
			if error is not None or response is None:
				return
			messages = getattr(response, "messages", ())
			live = [message for message in messages
				if getattr(getattr(message, "media", None), "__tl_type__", "")
					== "messageMediaGeoLive"]
			self.locationsCache.put(dialog_id, live)
		send_request(request, completed, account=self.account)

	def markLiveLoactionsAsRead(self, dialog_id):
		messages = self.locationsCache.get(dialog_id, ())
		ids = [getattr(message, "id", 0) for message in messages]
		ids = [message_id for message_id in ids
			if isinstance(message_id, int) and not isinstance(message_id, bool)
			and message_id > 0]
		if not ids:
			return None
		from client_utils import send_request
		from org.telegram.tgnet import TLRPC
		request = TLRPC.TL_messages_readMessageContents()
		if dialog_id < 0:
			chat = MessagesController.getInstance(self.account).getChat(-dialog_id)
			if chat is not None and getattr(chat, "is_channel", False):
				request = TLRPC.TL_channels_readMessageContents()
				request.channel = MessagesController.getInstance(
					self.account).getInputChannel(-dialog_id)
		request.id.addAll(ids)
		return send_request(request, lambda _response, _error: None,
			account=self.account)

	def isSharingLocation(self, dialog_id):
		user_id = UserConfig.getInstance(self.account).getClientUserId()
		now = ConnectionsManager.getInstance(self.account).getCurrentTime()
		return any(
			getattr(getattr(message, "from_id", None), "user_id", None) == user_id
			and getattr(message, "date", 0)
				+ getattr(getattr(message, "media", None), "period", 0) > now
			for message in self.locationsCache.get(dialog_id, ()))


class _DesktopNotificationsSettings:
	"""Android notification preferences backed by Desktop settings."""

	_instances = {}

	def __init__(self, account):
		self.account = account
		self._overrides = {}
		self._listeners = set()
		self._last_host_badge_number_muted = None

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "NotificationsSettings")
		return _get_or_create_instance(cls, account)

	def _values(self):
		settings = _peer_context_for_account(self.account).get(
			"notification_settings", {})
		values = dict(settings) if isinstance(settings, dict) else {}
		host_value = values.get("badgeNumberMuted")
		if isinstance(host_value, bool):
			pending = self._overrides.get("badgeNumberMuted")
			if "badgeNumberMuted" in self._overrides and (
				host_value == pending
				or (self._last_host_badge_number_muted is not None
					and host_value != self._last_host_badge_number_muted)):
				self._overrides.pop("badgeNumberMuted", None)
			self._last_host_badge_number_muted = host_value
		values.update(self._overrides)
		return values

	def getAll(self):
		return dict(self._values())

	def contains(self, key):
		if not isinstance(key, str):
			raise TypeError("preference key must be a string")
		return key in self._values()

	def getBoolean(self, key, default=False):
		if not isinstance(key, str):
			raise TypeError("preference key must be a string")
		if not isinstance(default, bool):
			raise TypeError("boolean preference default must be a boolean")
		values = self._values()
		if key not in values:
			return default
		value = values[key]
		if not isinstance(value, bool):
			raise TypeError(f"preference {key!r} is not a boolean")
		return value

	def getInt(self, key, default=0):
		return self._get_typed(key, default, int, reject_bool=True)

	def getLong(self, key, default=0):
		return self.getInt(key, default)

	def getFloat(self, key, default=0.0):
		return self._get_typed(key, default, (int, float), reject_bool=True)

	def getString(self, key, default=None):
		return self._get_typed(key, default, str)

	def getStringSet(self, key, default=None):
		value = self._get_typed(key, default, (set, frozenset))
		return None if value is None else set(value)

	def _get_typed(self, key, default, expected, reject_bool=False):
		if not isinstance(key, str):
			raise TypeError("preference key must be a string")
		values = self._values()
		if key not in values:
			return default
		value = values[key]
		valid = isinstance(value, expected) and not (
			reject_bool and isinstance(value, bool))
		if not valid:
			name = expected.__name__ if isinstance(expected, type) else "the requested type"
			raise TypeError(f"preference {key!r} is not {name}")
		return set(value) if isinstance(value, set) else value

	def edit(self):
		return _DesktopNotificationsSettingsEditor(self)

	def registerOnSharedPreferenceChangeListener(self, listener):
		if listener is None:
			raise TypeError("listener must not be None")
		self._listeners.add(listener)

	def unregisterOnSharedPreferenceChangeListener(self, listener):
		self._listeners.discard(listener)

	def _commit(self, changes, clear):
		defaults = {"badgeNumberMuted": False, "badgeNumberMessages": True}
		if any(key not in defaults for key in changes):
			unsupported = sorted(key for key in changes if key not in defaults)
			raise NotImplementedError(
				f"Desktop notification preference {unsupported[0]!r} is not mapped")
		if clear:
			updates = {key: changes.get(key, default)
				for key, default in defaults.items()}
		else:
			updates = {key: value for key, value in changes.items()}
		if not clear and not updates:
			return True
		for key, value in updates.items():
			if value is _PREFERENCE_REMOVED:
				value = defaults[key]
				updates[key] = value
			if not isinstance(value, bool):
				raise TypeError(f"{key} must be a boolean")
		for key, value in updates.items():
			if self.getBoolean(key, defaults[key]) == value:
				continue
			from desktop_effects import emit_effect
			emit_effect({"type": "notification_setting", "key": key,
				"value": value})
			self._overrides[key] = value
			for listener in tuple(self._listeners):
				callback = getattr(listener,
					"onSharedPreferenceChanged", None)
				if callable(callback):
					callback(self, key)
		return True


class InputChannel:
	def __init__(self, channel_id=0, access_hash=0):
		self.channel_id = channel_id
		self.access_hash = int(access_hash)


class InputPeer:
	def __init__(self, kind, peer_id, access_hash=0):
		self.kind = kind
		self.id = int(peer_id)
		self.access_hash = int(access_hash)


class _InputPeerUser(InputPeer):
	def __init__(self, user_id=0, access_hash=0):
		super().__init__("user", user_id, access_hash)
		self.user_id = self.id


class _InputPeerChat(InputPeer):
	def __init__(self, chat_id=0):
		super().__init__("chat", chat_id)
		self.chat_id = self.id


class _InputPeerChannel(InputPeer):
	def __init__(self, channel_id=0, access_hash=0):
		super().__init__("channel", channel_id, access_hash)
		self.channel_id = self.id


class _InputPeerSelf(InputPeer):
	def __init__(self):
		super().__init__("self", 0)


class _InputPeerEmpty(InputPeer):
	def __init__(self):
		super().__init__("empty", 0)


class _InputPeerDialog(InputPeer):
	def __init__(self, dialog_id=0):
		super().__init__("dialog", dialog_id)


class InputUser:
	def __init__(self, user_id=0, access_hash=0):
		self.kind = "user"
		self.id = int(user_id)
		self.user_id = self.id
		self.access_hash = int(access_hash)


class _InputUserSelf(InputUser):
	def __init__(self):
		super().__init__()
		self.kind = "self"


class InputDialogPeer:
	def __init__(self, kind, value):
		self.kind = kind
		if kind == "peer":
			self.peer = value
		elif kind == "folder":
			self.folder_id = int(value)
		elif kind == "community":
			self.community = value


class _InputDialogPeer(InputDialogPeer):
	def __init__(self, peer=None):
		super().__init__("peer", peer)


class _InputDialogPeerFolder(InputDialogPeer):
	def __init__(self, folder_id=0):
		super().__init__("folder", folder_id)


class _InputDialogPeerCommunity(InputDialogPeer):
	def __init__(self, community=None):
		super().__init__("community", community)


class _TLPeerEntity:
	def __init__(self, **values):
		self.__dict__.update(values)


class _TLUser(_TLPeerEntity):
	pass


class _TLChat(_TLPeerEntity):
	def __init__(self, **values):
		defaults = dict(kind="chat", flags=0, flags2=0, id=0, access_hash=0,
			title="", username=None, photo=_ChatPhoto("empty"),
			usernames=[], stories_max_id=None, color=None, profile_color=None,
			emoji_status=None, level=None, subscription_until_date=None,
			bot_verification_icon=None, send_paid_messages_stars=None,
			linked_monoforum_id=None, linked_community_id=None, pinned_msg_id=None,
			migrated_to=None, admin_rights=None, banned_rights=None,
			default_banned_rights=None, restriction_reason=None,
			participants_count=None, date=0, version=0, until_date=None)
		defaults.update(values)
		super().__init__(**defaults)


class _TLChannel(_TLPeerEntity):
	def __init__(self, **values):
		defaults = dict(kind="channel", flags=0, flags2=0, id=0, access_hash=0,
			title="", username=None, photo=_ChatPhoto("empty"),
			usernames=[], stories_max_id=None, color=None, profile_color=None,
			emoji_status=None, level=None, subscription_until_date=None,
			bot_verification_icon=None, send_paid_messages_stars=None,
			linked_monoforum_id=None, linked_community_id=None, pinned_msg_id=None,
			migrated_to=None, admin_rights=None, banned_rights=None,
			default_banned_rights=None, restriction_reason=None,
			participants_count=None, date=0, version=0, until_date=None)
		defaults.update(values)
		super().__init__(**defaults)


class MessagesController:
	_instances = {}

	def __init__(self, account=None):
		self.account = account
		self._chats = {}
		self._users = {}
		self._messages = {}

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "MessagesController")
		return _get_or_create_instance(cls, account)

	def getChat(self, chat_id):
		if isinstance(chat_id, bool) or not isinstance(chat_id, int):
			return None
		if chat_id in self._chats:
			return self._chats[chat_id]
		chat = _peer_context_for_account(self.account).get("chat")
		if not isinstance(chat, dict) or chat.get("id") != chat_id:
			return None
		return (_TLChannel if chat.get("is_channel", False) else _TLChat)(**chat)

	def getMessage(self, message_id):
		if isinstance(message_id, bool) or not isinstance(message_id, int):
			return None
		message = self._messages.get(message_id)
		if message is not None:
			return message
		context_message = _peer_context_for_account(self.account).get("message")
		if isinstance(context_message, dict) and context_message.get("id") == message_id:
			from runtime import DesktopMessage
			message = DesktopMessage(context_message)
			self._messages[message_id] = message
			return message
		return None

	def getMessages(self, message_ids):
		return [message for message_id in message_ids or ()
			if (message := self.getMessage(message_id)) is not None]

	def putMessages(self, messages, fromCache=False):
		if type(fromCache) is not bool:
			raise TypeError("fromCache must be a boolean")
		for message in messages or ():
			message_id = getattr(message, "id", None)
			if (isinstance(message_id, bool)
					or not isinstance(message_id, int) or message_id <= 0):
				raise ValueError("putMessages requires messages with positive ids")
			self._messages[message_id] = message

	def putChat(self, chat, withTransaction=False):
		if type(withTransaction) is not bool:
			raise TypeError("withTransaction must be a boolean")
		chat_id = getattr(chat, "id", None)
		if isinstance(chat_id, bool) or not isinstance(chat_id, int) or chat_id <= 0:
			raise ValueError("putChat requires a chat with a positive id")
		values = dict(vars(chat)) if hasattr(chat, "__dict__") else {}
		kind = getattr(chat, "__tl_type__", "")
		is_channel = (kind in {"channel", "channelForbidden"}
			or bool(getattr(chat, "is_channel", False)))
		values["id"] = chat_id
		values["is_channel"] = is_channel
		peer = (_TLChannel if is_channel else _TLChat)(**values)
		self._chats[chat_id] = peer
		return None

	def putChats(self, chats, fromCache=False):
		if type(fromCache) is not bool:
			raise TypeError("fromCache must be a boolean")
		for chat in chats:
			self.putChat(chat, False)

	def putUsers(self, users, fromCache=False):
		if type(fromCache) is not bool:
			raise TypeError("fromCache must be a boolean")
		for user in users:
			self.putUser(user, fromCache)

	def putUser(self, user, fromCache=False):
		if type(fromCache) is not bool:
			raise TypeError("fromCache must be a boolean")
		user_id = getattr(user, "id", None)
		if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
			raise ValueError("putUser requires a user with a positive id")
		values = dict(vars(user)) if hasattr(user, "__dict__") else {}
		values["id"] = user_id
		self._users[user_id] = _TLUser(**values)
		return None

	def deleteMessages(self, messages, randoms=None, encryptedChat=None,
			dialogId=0, mode=0, revoke=True, channelId=0):
		if encryptedChat is not None:
			raise NotImplementedError("Secret chat message deletion is unavailable on Desktop")
		if randoms:
			raise NotImplementedError("Deleting unsent messages by random ID is unavailable on Desktop")
		if isinstance(mode, bool) or not isinstance(mode, int) or mode != 0:
			raise NotImplementedError("Only regular chat message deletion is supported")
		if type(revoke) is not bool:
			raise TypeError("revoke must be a boolean")
		if (isinstance(dialogId, bool) or not isinstance(dialogId, int)
				or dialogId == 0):
			raise ValueError("deleteMessages requires a non-zero dialog id")
		if (isinstance(channelId, bool) or not isinstance(channelId, int)
				or channelId < 0):
			raise ValueError("channelId must be a non-negative integer")
		ids = list(messages or ())
		if not 1 <= len(ids) <= 100 or any(
				isinstance(value, bool) or not isinstance(value, int)
				or not 1 <= value <= 2147483647 for value in ids):
			raise ValueError("deleteMessages requires 1 to 100 positive message ids")
		if not channelId and dialogId < 0:
			chat = self.getChat(-dialogId)
			if chat is not None and getattr(chat, "is_channel", False):
				channelId = chat.id
		from org.telegram.tgnet import TLRPC
		from client_utils import RequestCallback, send_request
		request = None
		if channelId:
			channel = self.getInputChannel(channelId)
			if channel is None:
				raise ValueError("deleteMessages requires a cached channel with access hash")
			request = TLRPC.TL_channels_deleteMessages()
			request.channel = channel
		else:
			request = TLRPC.TL_messages_deleteMessages()
			request.revoke = revoke
		request.id.addAll(ids)
		return send_request(request,
			RequestCallback(lambda _response, _error: None), account=self.account)

	def getChatFull(self, chat_id):
		chat = self.getChat(chat_id)
		if chat is None or not getattr(chat, "full_loaded", False):
			return None
		return SimpleNamespace(id=chat.id, about=getattr(chat, "about", ""),
			participants_count=getattr(chat, "participants_count", 0),
			full_loaded=True)

	def getTopicsController(self):
		return _DesktopTopicsController.getInstance(self.account)

	def getUser(self, user_id):
		if isinstance(user_id, bool) or not isinstance(user_id, int):
			return None
		if user_id in self._users:
			return self._users[user_id]
		context = _peer_context_for_account(self.account)
		for user in (context.get("self_user"), context.get("user")):
			if isinstance(user, dict) and user.get("id") == user_id:
				return _TLUser(**user)
		for user in context.get("contact_users", []):
			if isinstance(user, dict) and user.get("id") == user_id:
				return _TLUser(**user)
		return None

	def getUserFull(self, user_id):
		user = self.getUser(user_id)
		if user is None or not getattr(user, "full_loaded", False):
			return None
		return SimpleNamespace(id=user_id, user_id=user_id,
			about=getattr(user, "about", ""), full_loaded=True)

	def getUserOrChat(self, dialog_id):
		"""Resolve Telegram's signed dialog ID to its cached user or chat."""
		if isinstance(dialog_id, bool) or not isinstance(dialog_id, int) or not dialog_id:
			return None
		return self.getChat(-dialog_id) if dialog_id < 0 else self.getUser(dialog_id)

	def getDialog(self, dialog_id):
		dialog = _peer_context_for_account(self.account).get("dialog")
		if not isinstance(dialog, dict) or dialog.get("id") != dialog_id:
			return None
		return SimpleNamespace(**dialog)

	def getEncryptedChat(self, chat_id):
		encrypted = _peer_context_for_account(self.account).get("encrypted_chat")
		if not isinstance(encrypted, dict) or encrypted.get("id") != chat_id:
			return None
		return SimpleNamespace(**encrypted)

	def getInputChannel(self, channel_id):
		chat = self.getChat(channel_id)
		if chat is None or not getattr(chat, "is_channel", False):
			return None
		return InputChannel(channel_id, getattr(chat, "access_hash", 0))

	def getInputPeer(self, dialog_id):
		if isinstance(dialog_id, bool) or not isinstance(dialog_id, int):
			return None
		context = _peer_context_for_account(self.account)
		if dialog_id == context.get("self_user_id"):
			return _InputPeerSelf()
		if dialog_id < 0:
			chat = self.getChat(-dialog_id)
			if chat is None:
				return None
			if getattr(chat, "is_channel", False):
				return _InputPeerChannel(chat.id, getattr(chat, "access_hash", 0))
			return _InputPeerChat(chat.id)
		user = self.getUser(dialog_id)
		if user is None:
			return None
		return _InputPeerUser(user.id, getattr(user, "access_hash", 0))

	def getInputUser(self, user):
		if isinstance(user, InputPeer):
			if user.kind == "self":
				return _InputUserSelf()
			if user.kind != "user":
				return None
			user_id = user.id
			access_hash = user.access_hash
		elif isinstance(user, int) and not isinstance(user, bool):
			user_id = user
			access_hash = None
		elif hasattr(user, "id"):
			user_id = user.id
			access_hash = getattr(user, "access_hash", 0)
		else:
			return None
		context = _peer_context_for_account(self.account)
		if user_id == context.get("self_user_id"):
			return _InputUserSelf()
		if access_hash is None:
			user = self.getUser(user_id)
			if user is None:
				return None
			access_hash = getattr(user, "access_hash", 0)
		return InputUser(user_id, access_hash)

	def openByUserName(self, username, fragment=None, type=1, progress=None):
		if fragment is None:
			return False
		if not isinstance(username, str) or not username.strip():
			raise ValueError("openByUserName requires a non-empty username")
		if (isinstance(type, bool) or not isinstance(type, int)
				or type not in {0, 1, 2, 3}):
			raise ValueError("openByUserName type must be between 0 and 3")
		username = username.strip().lstrip("@")
		if not username:
			raise ValueError("openByUserName requires a non-empty username")
		from desktop_effects import emit_effect
		emit_effect({"type": "open_username", "account": self.account,
			"username": username, "open_type": type})
		return True


class _DesktopTopicsController:
	"""Read-only forum topic lookup for the currently open desktop topic."""
	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "TopicsController")
		return _get_or_create_instance(cls, account)

	def findTopic(self, dialog_id, topic_id):
		if (isinstance(dialog_id, bool) or not isinstance(dialog_id, int)
				or isinstance(topic_id, bool) or not isinstance(topic_id, int)
				or dialog_id >= 0 or topic_id <= 0):
			return None
		context = _peer_context_for_account(self.account)
		if context.get("dialog_id") != dialog_id:
			return None
		topic = context.get("topic")
		if not isinstance(topic, dict) or topic.get("id") != topic_id:
			return None
		message_data = topic.get("start_message")
		if not isinstance(message_data, dict):
			message_data = {
				"id": topic_id,
				"dialog_id": dialog_id,
				"peer_id": dialog_id,
				"text": "",
				"topic_id": topic_id,
			}
		from runtime import DesktopMessage
		return SimpleNamespace(
			id=topic_id,
			rootId=topic_id,
			topicStartMessage=DesktopMessage(message_data),
			title=str(topic.get("title", "")),
			closed=bool(topic.get("closed", False)),
			hidden=bool(topic.get("hidden", False)))


class _DesktopMessagesStorage:
	"""Account-scoped reads from Telegram data already loaded by Desktop."""

	_instances = {}

	def __init__(self, account):
		self.account = account
		self._messages = MessagesController.getInstance(account)

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "MessagesStorage")
		return _get_or_create_instance(cls, account)

	def getUserSync(self, user_id):
		return self._messages.getUser(user_id)

	def getChatSync(self, chat_id):
		return self._messages.getChat(chat_id)

	def getUsers(self, user_ids):
		return [user for user_id in user_ids
			if (user := self.getUserSync(user_id)) is not None]

	def getChats(self, chat_ids):
		return [chat for chat_id in chat_ids
			if (chat := self.getChatSync(chat_id)) is not None]

	def loadUserInfos(self, user_ids):
		return [info for user_id in user_ids
			if (info := self._messages.getUserFull(user_id)) is not None]

	def loadChatInfo(self, chat_id, *args, **kwargs):
		return self._messages.getChatFull(chat_id)

	def getMessages(self, message_ids, *args, **kwargs):
		"""Read messages already present in Desktop's account cache."""
		ids = list(message_ids or ())
		if len(ids) > 100 or any(isinstance(value, bool)
				or not isinstance(value, int) or value <= 0 for value in ids):
			raise ValueError("getMessages requires at most 100 positive message ids")
		return [message for message_id in ids
			if (message := self._messages.getMessage(message_id)) is not None]

	def getMessagesSync(self, message_ids, *args, **kwargs):
		return self.getMessages(message_ids, *args, **kwargs)

	def getMessagesInternal(self, message_ids, *args, **kwargs):
		return self.getMessages(message_ids, *args, **kwargs)

	def getMessage(self, message_id):
		return self._messages.getMessage(message_id)

	def getMessageById(self, message_id):
		return self.getMessage(message_id)

	def loadMessages(self, dialog_id, count=20, max_id=0, from_cache=False,
			max_date=0, guid=0, load_type=0, *args, **kwargs):
		if type(from_cache) is not bool:
			raise TypeError("from_cache must be a boolean")
		if (isinstance(count, bool) or not isinstance(count, int)
				or not 1 <= count <= 100):
			raise ValueError("count must be between 1 and 100")
		peer = self._messages.getInputPeer(dialog_id)
		if peer is None:
			raise ValueError("loadMessages requires a cached dialog peer")
		from org.telegram.tgnet import TLRPC
		from client_utils import send_request
		request = TLRPC.TL_messages_getHistory()
		request.peer = peer
		request.offset_id = int(kwargs.get("offset_id", max_id or 0))
		request.offset_date = int(max_date or 0)
		request.add_offset = 0
		request.limit = count
		request.max_id = int(max_id or 0)
		request.min_id = 0
		request.hash = 0
		callback = kwargs.get("callback")
		def on_response(response, error):
			if isinstance(response, dict):
				values = response.get("messages", ())
				if isinstance(values, list):
					from runtime import DesktopMessage
					self._messages.putMessages([
						DesktopMessage(value) for value in values
						if isinstance(value, dict) and value.get("id") is not None])
			if callback is not None:
				callback(response, error)
		return send_request(request, on_response, account=self.account)

	def __getattr__(self, name):
		if name.startswith("__"):
			raise AttributeError(name)
		raise NotImplementedError(
			f"MessagesStorage.{name} needs Android's SQLite database or storage queue, which Desktop does not expose"
		)


class _DesktopPluginSettingsActivity:
	"""Marker carrying a plugin ID to the native Desktop settings screen."""
	__java_method_overloads__ = {
		"fillItems": ({"return": "void", "parameters": (
			"java.util.ArrayList",
			"org.telegram.ui.Components.UniversalAdapter")},)
	}

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def __init__(self, plugin):
		plugin_id = getattr(plugin, "getId", None)
		if callable(plugin_id):
			plugin_id = plugin_id()
		if not isinstance(plugin_id, str) or not plugin_id:
			plugin_id = getattr(plugin, "id", None)
		if not isinstance(plugin_id, str) or not plugin_id:
			raise ValueError("PluginSettingsActivity requires a plugin model with an ID")
		self.plugin = plugin
		self.plugin_id = plugin_id
		self.createSubFragmentCallback = None
		self.searching = False

	def getContext(self):
		return _AndroidContext()

	def createView(self, _context=None):
		return LinearLayout(_context or _AndroidContext())

	def fillItems(self, _items, _adapter):
		return None


class _DesktopItemOptions:
	"""Choice-menu subset used by plugins that rely on Telegram ItemOptions."""

	def __init__(self, _container=None, _resource_provider=None, _anchor=None):
		self.items = []
		self.on_top_of_scrim = False

	@classmethod
	def makeOptions(cls, container=None, resource_provider=None, anchor=None):
		return cls(container, resource_provider, anchor)

	def setOnTopOfScrim(self, *_args):
		self.on_top_of_scrim = True
		return self

	def add(self, _icon, text, *args):
		if not isinstance(text, str):
			raise TypeError("ItemOptions text must be a string")
		if not args:
			raise TypeError("ItemOptions.add requires an action callback")
		callback = args[-1]
		callback = getattr(callback, "run", callback)
		if not callable(callback):
			raise TypeError("ItemOptions action must be callable or Runnable")
		self.items.append((text, callback))
		return self

	def show(self):
		if not self.items:
			return None
		from client_utils import get_last_fragment
		from ui.alert import AlertDialogBuilder
		fragment = get_last_fragment()
		context = fragment.getParentActivity() if fragment else None
		builder = AlertDialogBuilder(context)
		builder.set_title("Actions")
		callbacks = [callback for _text, callback in self.items]
		builder.set_items([text for text, _callback in self.items],
			lambda _dialog, index: callbacks[index]())
		return builder.show()


class _DesktopUniversalFragment:
	"""Importable subset of ExteraGram's delegate-backed fragment contract."""

	class UniversalFragmentDelegate:
		pass

	def __init__(self, delegate):
		if delegate is None:
			raise TypeError("UniversalFragment requires a delegate")
		self.delegate = delegate
		self.fragmentView = None
		self._title = ""
		self._action_bar = _DesktopUniversalActionBar(self)
		self._destroyed = False
		self._created = False

	def createView(self, context):
		if not self._created:
			self._created = True
			self._call_delegate("onFragmentCreate")
		callback = getattr(self.delegate, "beforeCreateView", None)
		self.fragmentView = callback() if callable(callback) else None
		self._call_delegate("afterCreateView", self.fragmentView)
		return self.fragmentView

	def onInsets(self, left=0, top=0, right=0, bottom=0):
		self._insets = (int(left), int(top), int(right), int(bottom))

	def _call_delegate(self, name, *args):
		callback = getattr(self.delegate, name, None)
		return callback(*args) if callable(callback) else None

	def setTitle(self, title, *_args):
		self._title = str(title)
		title_view = getattr(self._action_bar, "_title_view", None)
		if title_view is not None:
			title_view.setText(self._title)

	def getTitle(self):
		if self._title:
			return self._title
		callback = getattr(self.delegate, "getTitle", None)
		return str(callback()) if callable(callback) else ""

	def getActionBar(self):
		return self._action_bar

	def finishFragment(self, *_args):
		self._destroy_delegate()
		dialog = getattr(self, "_desktop_dialog", None)
		if dialog is not None and callable(getattr(dialog, "dismiss", None)):
			dialog.dismiss()
		self._desktop_dialog = None
		return None

	def _destroy_delegate(self):
		if self._destroyed:
			return
		self._destroyed = True
		self._call_delegate("onFragmentDestroy")


class _DesktopUniversalActionBar:
	"""Android-style action-bar facade rendered above a universal fragment."""

	class _BackClickListener:
		def __init__(self, fragment):
			self.fragment = fragment
		def onClick(self, _view):
			if self.fragment._call_delegate("onBackPressed"):
				return
			self.fragment.finishFragment()

	class _BackButton(ImageButton):
		def __init__(self):
			super().__init__()
			self.setContentDescription("Back")
			self.setLayoutParams(LinearLayout.LayoutParams(48, 48))

	def __init__(self, fragment):
		self.fragment = fragment
		self.background_color = None
		self._view = None
		self._title_view = None
		self.back_button = self._BackButton()
		self.back_button.setOnClickListener(self._BackClickListener(fragment))

	def setBackgroundColor(self, color):
		self.background_color = color
		if self._view is not None:
			self._view.setBackgroundColor(color)

	def setBackButtonImage(self, _resource_id):
		if isinstance(_resource_id, int) and _resource_id > 0:
			self.back_button.setImageResource(_resource_id)

	def setBackButtonContentDescription(self, description):
		self.back_button.setContentDescription(description)

	def getBackButton(self):
		return self.back_button

	def createView(self, context=None):
		bar = LinearLayout(context)
		bar.setOrientation(LinearLayout.HORIZONTAL)
		if self.background_color is not None:
			bar.setBackgroundColor(self.background_color)
		bar.addView(self.back_button)
		title = TextView(context)
		title.setText(self.fragment.getTitle())
		title.setGravity(0x10)
		bar.addView(title)
		self._view = bar
		self._title_view = title
		return bar


class _DesktopOutlineTextContainerView(FrameLayout):
	def __init__(self, context=None):
		super().__init__(context)
		self.text = ""
		self.error = 0
		self.selection = 0
	def setText(self, text): self.text = str(text)
	def animateError(self, value): self.error = int(value); return self
	def animateSelection(self, value, *_args): self.selection = int(value); return self
	def attachEditText(self, edit_text):
		if edit_text.getParent() is None: self.addView(edit_text)
		return self


class _DesktopMediaActionDrawable:
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)
	@staticmethod
	def getCustomIconDrawable(_icon):
		return None

	@staticmethod
	def isCustomFileIcon(_icon):
		return False


class _DesktopBulletin:
	def __init__(self, text, kind="info", duration=2500):
		self.text = str(text)
		self.kind = kind
		self.duration = duration

	def show(self):
		from ui.bulletin import BulletinHelper
		return BulletinHelper._show(self.text, self.kind, self.duration)


class _DesktopBulletinFactory:
	@staticmethod
	def of(*_args):
		return _DesktopBulletinFactory()

	def createSimpleBulletin(self, text, *_args):
		return _DesktopBulletin(text)

	def createSuccessBulletin(self, text, *_args):
		return _DesktopBulletin(text, "success")

	def createErrorBulletin(self, text, *_args):
		return _DesktopBulletin(text, "error", 3500)


class _DesktopExteraConfig:
	"""Small ExteraGram config facade used by portable UI plugins."""

	_pluginsDevMode = None
	_pluginsSafeMode = None

	@staticmethod
	def _env_bool(key, default=False):
		value = os.environ.get(key)
		if value is None or not value.strip():
			return default
		return value.strip().lower() in {"1", "true", "yes", "on"}

	@property
	def squareFab(self):
		return self._env_bool("AYUGRAM_PLUGINS_SQUARE_FAB", False)

	@property
	def pluginsDevMode(self):
		return self._env_bool("AYUGRAM_PLUGINS_DEV_MODE", False)

	@property
	def pluginsSafeMode(self):
		return self._env_bool("AYUGRAM_PLUGINS_SAFE_MODE", False)

	@staticmethod
	def getAvatarCorners(default=0):
		try:
			return int(os.environ.get("AYUGRAM_AVATAR_CORNERS", default))
		except (TypeError, ValueError):
			return int(default)


_DESKTOP_EXTERA_CONFIG = _DesktopExteraConfig()


class _DesktopIconManager:
	"""Portable .icons archive installer used by ExteraGram plugins."""

	INSTANCE = None
	_MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
	_MAX_ENTRIES = 4096

	def __init__(self):
		self._packs = {}
		self._active = None

	@staticmethod
	def _metadata(path):
		from zipfile import ZipFile
		with ZipFile(path) as archive:
			info = archive.infolist()
			if len(info) > _DesktopIconManager._MAX_ENTRIES:
				raise ValueError("icon pack contains too many files")
			if sum(max(0, item.file_size) for item in info) > _DesktopIconManager._MAX_ARCHIVE_BYTES:
				raise ValueError("icon pack exceeds the Desktop size limit")
			try:
				raw = archive.read("metadata.json")
			except KeyError as error:
				raise ValueError("icon pack metadata.json is missing") from error
			metadata = json.loads(raw.decode("utf-8"))
			if not isinstance(metadata, dict):
				raise ValueError("icon pack metadata must be an object")
			return metadata

	def handleIconPack(self, _fragment, path):
		path = Path(str(path)).resolve()
		metadata = self._metadata(path)
		pack_id = str(metadata.get("packId") or metadata.get("packName") or path.stem)
		if not pack_id or any(char in pack_id for char in "\\/\0"):
			raise ValueError("icon pack has an invalid id")
		self._packs[pack_id] = {
			"id": pack_id,
			"path": str(path),
			"metadata": deepcopy(metadata),
		}
		self._active = pack_id
		return deepcopy(self._packs[pack_id])

	def getInstalledPacks(self):
		return deepcopy(list(self._packs.values()))

	def getActivePack(self):
		return deepcopy(self._packs.get(self._active))

	def resolveIcon(self, resource_name):
		pack = self._packs.get(self._active)
		if not pack or not isinstance(resource_name, str):
			return None
		icons = pack["metadata"].get("icons", {})
		member = icons.get(resource_name)
		if isinstance(member, dict):
			member = member.get("file") or member.get("path")
		if not isinstance(member, str) or not member or member.startswith(("/", "\\")) \
				or ".." in Path(member).parts:
			return None
		from zipfile import ZipFile
		try:
			with ZipFile(pack["path"]) as archive:
				info = archive.getinfo(member)
				if info.file_size > 4 * 1024 * 1024:
					return None
				return base64.b64encode(archive.read(info)).decode("ascii")
		except (KeyError, OSError, ValueError):
			return None


_DESKTOP_ICON_MANAGER = _DesktopIconManager()
_DesktopIconManager.INSTANCE = _DESKTOP_ICON_MANAGER


class _DesktopSecretChatHelper:
	"""Read-only secret-chat facade for desktop plugin context."""
	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account):
		_validate_account(account, "SecretChatHelper")
		return _get_or_create_instance(cls, account)

	def getCurrentEncryptedChat(self):
		chat = _peer_context_for_account(self.account).get("encrypted_chat")
		return SimpleNamespace(**chat) if isinstance(chat, dict) else None

	def isSecretChat(self, dialog_id=None):
		context = _peer_context_for_account(self.account)
		chat = context.get("encrypted_chat")
		if not isinstance(chat, dict):
			return False
		if dialog_id is None:
			return True
		return dialog_id in {chat.get("dialog_id"), chat.get("id")}

	@staticmethod
	def isSecretVisibleMessage(message):
		data = getattr(message, "_data", message)
		return isinstance(data, dict) and bool(
			data.get("secret_visible") or data.get("encrypted_visible"))

	@staticmethod
	def isSecretInvisibleMessage(message):
		data = getattr(message, "_data", message)
		return isinstance(data, dict) and bool(
			data.get("secret_invisible") or data.get("encrypted_invisible"))

	def cleanup(self):
		return None

	def __getattr__(self, name):
		if name.startswith("_"):
			raise AttributeError(name)
		raise NotImplementedError(
			f"SecretChatHelper.{name} requires Telegram Desktop secret-chat cryptography")


class DesktopFragment:
	"""Read-only fragment context for the open desktop peer."""
	_instances = {}

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account):
		_validate_account(account, "DesktopFragment")
		return _get_or_create_instance(cls, account)

	def getDialogId(self):
		value = _peer_context_for_account(self.account).get("dialog_id", 0)
		return value if isinstance(value, int) and not isinstance(value, bool) else 0

	def onTransitionAnimationEnd(self, is_open, backward):
		return None

	def getTopicId(self):
		context = _peer_context_for_account(self.account)
		value = context.get("topic_id", context.get("thread_id", 0))
		return value if isinstance(value, int) and not isinstance(value, bool) else 0

	def getCurrentChat(self):
		chat = _peer_context_for_account(self.account).get("chat")
		return SimpleNamespace(**chat) if isinstance(chat, dict) else None

	def getCurrentUser(self):
		return UserConfig.getInstance(self.account).getCurrentUser()

	def getCurrentEncryptedChat(self):
		chat = _peer_context_for_account(self.account).get("encrypted_chat")
		return SimpleNamespace(**chat) if isinstance(chat, dict) else None

	def getChatMode(self):
		return 0

	def getSavedDialogId(self):
		return 0

	def getMergeDialogId(self):
		return 0

	def getMessagesController(self):
		return MessagesController.getInstance(self.account)

	def getLocationController(self):
		return _DesktopLocationController.getInstance(self.account)

	def getConnectionsManager(self):
		return ConnectionsManager.getInstance(self.account)

	def getUserConfig(self):
		return UserConfig.getInstance(self.account)

	def getParentActivity(self):
		# Portable dialog helpers need a non-null context; Android widgets still
		# fail explicitly and let plugins use their Qt-backed fallback.
		return _DesktopActivityContext.instance()

	def getResourceProvider(self):
		return _DesktopTheme.ResourcesProvider()

	def presentFragment(self, fragment, *args, **kwargs):
		if isinstance(fragment, _DesktopUniversalFragment):
			from ui.alert import AlertDialogBuilder
			view = fragment.createView(self.getParentActivity())
			content = LinearLayout(self.getParentActivity())
			content.setOrientation(LinearLayout.VERTICAL)
			content.addView(fragment.getActionBar().createView(
				self.getParentActivity()))
			if view is not None:
				content.addView(view)
			builder = AlertDialogBuilder(self.getParentActivity())
			builder.set_view(content)
			builder.set_on_dismiss_listener(
				lambda _dialog: fragment._destroy_delegate())
			fragment._desktop_dialog = builder.show()
			return True
		if not isinstance(fragment, _DesktopPluginSettingsActivity):
			raise NotImplementedError(
				"Desktop navigation only supports exteraGram plugin and universal settings screens")
		from desktop_effects import emit_effect
		emit_effect({"type": "open_plugin_settings",
			"plugin_id": fragment.plugin_id})
		return True


class LaunchActivity:
	__java_method_signatures__ = {
		"handleIntent": {
			"return": "boolean",
			"parameters": (
				"android.content.Intent", "boolean", "boolean", "boolean",
				"org.telegram.messenger.browser.Browser$Progress",
				"boolean", "boolean"),
			"declaring_class": "org.telegram.ui.LaunchActivity",
		}
	}

	@staticmethod
	def getSafeLastFragment():
		from client_utils import get_last_fragment
		return get_last_fragment()

	def handleIntent(self, intent, is_new, restore, from_shortcut, progress,
			force, check):
		return False


class _DesktopTheme:
	class ResourcesProvider:
		@classmethod
		def getClass(cls):
			return _JavaClassReflection(cls)


	_colors = {
		"key_windowBackgroundWhite": 0xFFFFFFFF,
		"key_windowBackgroundWhiteBlackText": 0xFF202124,
		"key_dialogBackground": 0xFFFFFFFF,
		"key_dialogTextBlack": 0xFF202124,
		"key_dialogTextHint": 0xFF777777,
		"key_dialogTextLink": 0xFF3390EC,
		"key_dialogButton": 0xFF3390EC,
		"key_dialogButtonSelector": 0x193390EC,
		"key_text_RedBold": 0xFFE53935,
		"key_text_RedRegular": 0xFFE53935,
		"key_text_Blue": 0xFF3390EC,
		"key_text_Blue2": 0xFF3390EC,
		"key_windowBackgroundWhiteBlueIcon": 0xFF3390EC,
		"key_windowBackgroundWhiteBlueText": 0xFF3390EC,
		"key_windowBackgroundWhiteGrayText": 0xFF707579,
		"key_checkbox": 0xFF8A8A8A,
		"key_checkboxCheck": 0xFF3390EC,
	}

	@staticmethod
	def getColor(key):
		return _DesktopTheme._colors.get(key, 0xFF202124)

	@staticmethod
	def multAlpha(color, alpha):
		if isinstance(alpha, bool) or not isinstance(alpha, (int, float)):
			raise TypeError("alpha must be numeric")
		alpha = max(0.0, min(1.0, float(alpha)))
		color = int(color) & 0xFFFFFFFF
		return ((int(((color >> 24) & 0xFF) * alpha) << 24)
			| (color & 0x00FFFFFF))

	@staticmethod
	def isCurrentThemeDark():
		return False

	@staticmethod
	def createSimpleSelectorRoundRectDrawable(radius, color, pressed_color):
		drawable = _AndroidDrawable.GradientDrawable()
		drawable.setCornerRadius(radius)
		drawable.setColor(color)
		drawable.setStroke(1, pressed_color)
		drawable.pressed_color = int(pressed_color) & 0xFFFFFFFF
		return drawable

	def __getattr__(self, name):
		if name.startswith("key_"):
			return name
		raise AttributeError(name)


from tl_shims import RequestDelegate, RequestTimeDelegate, TLObject


class TLRequest(TLObject):
	method = ""

	def __init__(self):
		self.channel = None
		self.chat_id = 0


class _GetFullChannel(TLRequest):
	method = "channels.getFullChannel"


class _JoinChannel(TLRequest):
	method = "channels.joinChannel"


class _GetFullChat(TLRequest):
	method = "messages.getFullChat"


class _SetTyping(TLRequest):
	method = "messages.setTyping"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.action = None
		self.top_msg_id = 0


class _CheckChatInvite(TLRequest):
	method = "messages.checkChatInvite"

	def __init__(self):
		super().__init__()
		self.hash = ""


class _GetFullUser(TLRequest):
	method = "users.getFullUser"

	def __init__(self):
		super().__init__()
		self.id = None


class _GetContacts(TLRequest):
	method = "contacts.getContacts"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _SearchContacts(TLRequest):
	method = "contacts.search"

	def __init__(self):
		super().__init__()
		self.q = ""
		self.limit = 20


class _ResolveUsername(TLRequest):
	method = "contacts.resolveUsername"

	def __init__(self):
		super().__init__()
		self.username = ""
		self.referer = None


class _ResolvePhone(TLRequest):
	method = "contacts.resolvePhone"

	def __init__(self):
		super().__init__()
		self.phone = ""


class _GetBlocked(TLRequest):
	method = "contacts.getBlocked"

	def __init__(self):
		super().__init__()
		self.offset = 0
		self.limit = 100
		self.my_stories_from = False


class _GetDialogFilters(TLRequest):
	method = "messages.getDialogFilters"


class _GetContactIDs(TLRequest):
	method = "contacts.getContactIDs"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetContactStatuses(TLRequest):
	method = "contacts.getStatuses"


class _ReadMessageContents(TLRequest):
	method = "messages.readMessageContents"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()


class _ReadChannelMessageContents(TLRequest):
	method = "channels.readMessageContents"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.id = _MutableVector()


class _GetMessages(TLRequest):
	method = "messages.getMessages"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()


class _GetMessageEditData(TLRequest):
	method = "messages.getMessageEditData"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.id = 0


class _EditMessage(TLRequest):
	method = "messages.editMessage"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.id = 0
		self.message = ""
		self.entities = _MutableVector()
		self.reply_markup = None


class _GetChannelMessages(TLRequest):
	method = "channels.getMessages"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.id = _MutableVector()


class _GetPollResults(TLRequest):
	method = "messages.getPollResults"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0
		self.poll_hash = 0


class _GetOnlines(TLRequest):
	method = "messages.getOnlines"

	def __init__(self):
		super().__init__()
		self.peer = None


class _GetForumTopics(TLRequest):
	method = "messages.getForumTopics"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.q = None
		self.icon_emoji_id = None
		self.closed = None
		self.offset_date = 0
		self.offset_id = 0
		self.offset_topic = 0
		self.limit = 100


class _GetForumTopicsByID(TLRequest):
	method = "messages.getForumTopicsByID"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.topics = _MutableVector()


class _GetDialogUnreadMarks(TLRequest):
	method = "messages.getDialogUnreadMarks"

	def __init__(self):
		super().__init__()
		self.parent_peer = None


class _GetBotApp(TLRequest):
	method = "messages.getBotApp"

	def __init__(self):
		super().__init__()
		self.app = None
		self.hash = 0


class _InputBotAppID:
	kind = "id"

	def __init__(self, id=0, access_hash=0):
		self.id = id
		self.access_hash = access_hash


class _InputBotAppShortName:
	kind = "short_name"

	def __init__(self, bot_id=None, short_name=""):
		self.bot_id = bot_id
		self.short_name = short_name


class _GetDiscussionMessage(TLRequest):
	method = "messages.getDiscussionMessage"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0


class _GetBotCallbackAnswer(TLRequest):
	method = "messages.getBotCallbackAnswer"

	def __init__(self):
		super().__init__()
		self.game = False
		self.peer = None
		self.msg_id = 0
		self.data = None
		self.password = None


class _GetWebPagePreview(TLRequest):
	method = "messages.getWebPagePreview"

	def __init__(self):
		super().__init__()
		self.message = ""
		self.entities = _MutableVector()


class _SendVote(TLRequest):
	method = "messages.sendVote"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0
		self.options = _MutableVector()


class _GetChats(TLRequest):
	method = "messages.getChats"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()


class _GetUsers(TLRequest):
	method = "users.getUsers"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()


class _GetHistory(TLRequest):
	method = "messages.getHistory"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.offset_id = 0
		self.offset_date = 0
		self.add_offset = 0
		self.limit = 100
		self.max_id = 0
		self.min_id = 0
		self.hash = 0


class _GetScheduledHistory(TLRequest):
	method = "messages.getScheduledHistory"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.hash = 0


class _GetScheduledMessages(TLRequest):
	method = "messages.getScheduledMessages"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.id = _MutableVector()


class _GetRecentLocations(TLRequest):
	method = "messages.getRecentLocations"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.limit = 100
		self.hash = 0


class _InputDocumentFileLocation:
	"""Document location used by Telegram's upload.getFile API."""
	kind = "document"

	def __init__(self):
		self.id = 0
		self.access_hash = 0
		self.file_reference = b""
		self.thumb_size = ""


class _GetFile(TLRequest):
	method = "upload.getFile"

	def __init__(self):
		super().__init__()
		self.location = None
		self.offset = 0
		self.limit = 128 * 1024


class _MessagesFilter(TLObject):
	kind = "empty"

	def __init__(self):
		self.missed = False


class _MessagesFilterPhotos(_MessagesFilter):
	kind = "photos"


class _MessagesFilterVideo(_MessagesFilter):
	kind = "video"


class _MessagesFilterPhotoVideo(_MessagesFilter):
	kind = "photo_video"


class _MessagesFilterDocument(_MessagesFilter):
	kind = "document"


class _MessagesFilterUrl(_MessagesFilter):
	kind = "url"


class _MessagesFilterGif(_MessagesFilter):
	kind = "gif"


class _MessagesFilterVoice(_MessagesFilter):
	kind = "voice"


class _MessagesFilterMusic(_MessagesFilter):
	kind = "music"


class _MessagesFilterChatPhotos(_MessagesFilter):
	kind = "chat_photos"


class _MessagesFilterPhoneCalls(_MessagesFilter):
	kind = "phone_calls"


class _MessagesFilterRoundVoice(_MessagesFilter):
	kind = "round_voice"


class _MessagesFilterRoundVideo(_MessagesFilter):
	kind = "round_video"


class _MessagesFilterMyMentions(_MessagesFilter):
	kind = "my_mentions"


class _MessagesFilterGeo(_MessagesFilter):
	kind = "geo"


class _MessagesFilterContacts(_MessagesFilter):
	kind = "contacts"


class _MessagesFilterPinned(_MessagesFilter):
	kind = "pinned"


class _SearchMessages(TLRequest):
	method = "messages.search"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.q = ""
		self.filter = _MessagesFilter()
		self.min_date = 0
		self.max_date = 0
		self.offset_id = 0
		self.add_offset = 0
		self.limit = 100
		self.max_id = 0
		self.min_id = 0
		self.hash = 0


class _SearchGlobal(TLRequest):
	method = "messages.searchGlobal"

	def __init__(self):
		super().__init__()
		self.broadcasts_only = False
		self.groups_only = False
		self.users_only = False
		self.folder_id = None
		self.community = None
		self.q = ""
		self.filter = _MessagesFilter()
		self.min_date = 0
		self.max_date = 0
		self.offset_rate = 0
		self.offset_peer = None
		self.offset_id = 0
		self.limit = 100


class _GetSearchCounters(TLRequest):
	method = "messages.getSearchCounters"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.saved_peer_id = None
		self.top_msg_id = 0
		self.filters = _MutableVector()


class _GetReplies(TLRequest):
	method = "messages.getReplies"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0
		self.offset_id = 0
		self.offset_date = 0
		self.add_offset = 0
		self.limit = 100
		self.max_id = 0
		self.min_id = 0
		self.hash = 0


class _GetDialogs(TLRequest):
	method = "messages.getDialogs"

	def __init__(self):
		super().__init__()
		self.folder_id = 0
		self.offset_date = 0
		self.offset_id = 0
		self.offset_peer = None
		self.limit = 100
		self.hash = 0


class _GetSavedDialogs(TLRequest):
	method = "messages.getSavedDialogs"

	def __init__(self):
		super().__init__()
		self.exclude_pinned = False
		self.parent_peer = None
		self.offset_date = 0
		self.offset_id = 0
		self.offset_peer = None
		self.limit = 100
		self.hash = 0


class _GetPeerDialogs(TLRequest):
	method = "messages.getPeerDialogs"

	def __init__(self):
		super().__init__()
		self.peers = _MutableVector()


class _GetPinnedDialogs(TLRequest):
	method = "messages.getPinnedDialogs"

	def __init__(self):
		super().__init__()
		self.folder_id = 0


class _GetMessageReactionsList(TLRequest):
	method = "messages.getMessageReactionsList"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.id = 0
		self.reaction = None
		self.offset = ""
		self.limit = 100


class _GetUnreadReactions(TLRequest):
	method = "messages.getUnreadReactions"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.top_msg_id = 0
		self.saved_peer_id = None
		self.offset_id = 0
		self.add_offset = 0
		self.limit = 100
		self.max_id = 0
		self.min_id = 0


class _ReadReactions(TLRequest):
	method = "messages.readReactions"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.top_msg_id = 0
		self.saved_peer_id = None


class _GetUnreadMentions(TLRequest):
	method = "messages.getUnreadMentions"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.top_msg_id = 0
		self.offset_id = 0
		self.add_offset = 0
		self.limit = 100
		self.max_id = 0
		self.min_id = 0


class _ReadMentions(TLRequest):
	method = "messages.readMentions"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.top_msg_id = 0


class _ReadHistory(TLRequest):
	method = "messages.readHistory"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.max_id = 0


class _DeleteHistory(TLRequest):
	method = "messages.deleteHistory"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.max_id = 0
		self.just_clear = False
		self.revoke = False
		self.min_date = None
		self.max_date = None


class _ReadChannelHistory(TLRequest):
	method = "channels.readHistory"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.max_id = 0


class _ReadDiscussion(TLRequest):
	method = "messages.readDiscussion"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0
		self.read_max_id = 0


class _DeleteTopicHistory(TLRequest):
	method = "messages.deleteTopicHistory"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.top_msg_id = 0


class _ReadSavedHistory(TLRequest):
	method = "messages.readSavedHistory"

	def __init__(self):
		super().__init__()
		self.parent_peer = None
		self.peer = None
		self.max_id = 0


class _GetMessageReadParticipants(TLRequest):
	method = "messages.getMessageReadParticipants"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0


class _GetMessagesViews(TLRequest):
	method = "messages.getMessagesViews"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.id = _MutableVector()
		self.increment = False


class _GetAvailableReactions(TLRequest):
	method = "messages.getAvailableReactions"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetEmojiGroups(TLRequest):
	method = "messages.getEmojiGroups"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetSavedReactionTags(TLRequest):
	method = "messages.getSavedReactionTags"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.hash = 0


class _GetEmojiStickers(TLRequest):
	method = "messages.getEmojiStickers"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetFeaturedEmojiStickers(TLRequest):
	method = "messages.getFeaturedEmojiStickers"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetStickerSet(TLRequest):
	method = "messages.getStickerSet"

	def __init__(self):
		super().__init__()
		self.stickerset = None
		self.hash = 0


class _GetRecentStickers(TLRequest):
	method = "messages.getRecentStickers"

	def __init__(self):
		super().__init__()
		self.attached = False
		self.hash = 0


class _GetRecentReactions(TLRequest):
	method = "messages.getRecentReactions"

	def __init__(self):
		super().__init__()
		self.limit = 100
		self.hash = 0


class _GetAllStickers(TLRequest):
	method = "messages.getAllStickers"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetFeaturedStickers(TLRequest):
	method = "messages.getFeaturedStickers"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetMaskStickers(TLRequest):
	method = "messages.getMaskStickers"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetFavedStickers(TLRequest):
	method = "messages.getFavedStickers"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetMyStickers(TLRequest):
	method = "messages.getMyStickers"

	def __init__(self):
		super().__init__()
		self.offset_id = 0
		self.limit = 100


class _GetQuickReplies(TLRequest):
	method = "messages.getQuickReplies"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _CheckQuickReplyShortcut(TLRequest):
	method = "messages.checkQuickReplyShortcut"

	def __init__(self):
		super().__init__()
		self.shortcut = ""


class _GetQuickReplyMessages(TLRequest):
	method = "messages.getQuickReplyMessages"

	def __init__(self):
		super().__init__()
		self.shortcut_id = 0
		self.id = _MutableVector()
		self.hash = 0


class _EditQuickReplyShortcut(TLRequest):
	method = "messages.editQuickReplyShortcut"

	def __init__(self):
		super().__init__()
		self.shortcut_id = 0
		self.shortcut = ""


class _DeleteQuickReplyShortcut(TLRequest):
	method = "messages.deleteQuickReplyShortcut"

	def __init__(self):
		super().__init__()
		self.shortcut_id = 0


class _DeleteQuickReplyMessages(TLRequest):
	method = "messages.deleteQuickReplyMessages"

	def __init__(self):
		super().__init__()
		self.shortcut_id = 0
		self.id = _MutableVector()


class _GetEmojiProfilePhotoGroups(TLRequest):
	method = "messages.getEmojiProfilePhotoGroups"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetEmojiStickerGroups(TLRequest):
	method = "messages.getEmojiStickerGroups"

	def __init__(self):
		super().__init__()
		self.hash = 0


class _GetDefaultHistoryTTL(TLRequest):
	method = "messages.getDefaultHistoryTTL"

	def __init__(self):
		super().__init__()


class _GetPeerSettings(TLRequest):
	method = "messages.getPeerSettings"

	def __init__(self):
		super().__init__()
		self.peer = None


class _GetEmojiURL(TLRequest):
	method = "messages.getEmojiURL"

	def __init__(self):
		super().__init__()
		self.lang_code = ""


class _ClearRecentStickers(TLRequest):
	method = "messages.clearRecentStickers"

	def __init__(self):
		super().__init__()
		self.attached = False


class _ClearRecentReactions(TLRequest):
	method = "messages.clearRecentReactions"

	def __init__(self):
		super().__init__()


class _GetCustomEmojiDocuments(TLRequest):
	method = "messages.getCustomEmojiDocuments"

	def __init__(self):
		super().__init__()
		self.document_id = _MutableVector()


class _InputStickerSetID:
	kind = "id"

	def __init__(self, id=0, access_hash=0):
		self.id = id
		self.access_hash = access_hash


class _InputStickerSetShortName:
	kind = "short_name"

	def __init__(self, short_name=""):
		self.short_name = short_name


class _InputStickerSetEmpty:
	kind = "empty"


class _InputStickerSetAnimatedEmoji:
	kind = "animated_emoji"


class _InputStickerSetDice:
	kind = "dice"

	def __init__(self, emoticon=""):
		self.emoticon = emoticon


class _InputStickerSetAnimatedEmojiAnimations:
	kind = "animated_emoji_animations"


class _InputStickerSetPremiumGifts:
	kind = "premium_gifts"


class _InputStickerSetEmojiGenericAnimations:
	kind = "emoji_generic_animations"


class _InputStickerSetEmojiDefaultStatuses:
	kind = "emoji_default_statuses"


class _InputStickerSetEmojiDefaultTopicIcons:
	kind = "emoji_default_topic_icons"


class _InputStickerSetEmojiChannelDefaultStatuses:
	kind = "emoji_channel_default_statuses"


class _InputStickerSetTonGifts:
	kind = "ton_gifts"


class _SendReaction(TLRequest):
	method = "messages.sendReaction"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0
		self.reaction = _MutableVector()
		self.big = False
		self.add_to_recent = False


class _SendPaidReaction(TLRequest):
	method = "messages.sendPaidReaction"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.msg_id = 0
		self.count = 1
		self.random_id = 0
		setattr(self, "private", None)


class _PaidReactionPrivacyDefault:
	kind = "default"


class _PaidReactionPrivacyAnonymous:
	kind = "anonymous"


class _PaidReactionPrivacyPeer:
	kind = "peer"

	def __init__(self, peer=None):
		self.peer = peer


class _ReactionEmoji:
	kind = "emoji"

	def __init__(self, emoticon=""):
		self.emoticon = emoticon


class _ReactionCustomEmoji:
	kind = "custom_emoji"

	def __init__(self, document_id=0):
		self.document_id = document_id


class _ReactionPaid:
	kind = "paid"


class _InputReplyToMessage:
	def __init__(self, reply_to_msg_id=0, top_msg_id=0):
		self.reply_to_msg_id = int(reply_to_msg_id)
		self.top_msg_id = int(top_msg_id)


class _InlineButtonTypeUrl:
	kind = "url"

	def __init__(self, url=""):
		self.url = url


class _InlineButtonTypeUrlAuth:
	kind = "url_auth"

	def __init__(self, url="", fwd_text=None, button_id=0):
		self.url = url
		self.fwd_text = fwd_text
		self.button_id = button_id


class _InlineButtonTypeWebView:
	kind = "webview"

	def __init__(self, url=""):
		self.url = url


class _InlineButtonTypeCallback:
	kind = "callback"

	def __init__(self, data=b"", requires_password=False):
		self.data = data
		self.requires_password = requires_password


class _InlineButtonTypeGame:
	kind = "game"


class _InlineButtonTypeBuy:
	kind = "buy"


class _InlineButtonTypeSwitchInline:
	kind = "switch_inline"

	def __init__(self, query="", same_peer=False):
		self.query = query
		self.same_peer = same_peer
		self.peer_types = _MutableVector()


class _InlineQueryPeerType:
	def __init__(self, kind):
		self.kind = kind


class _InlineButtonTypeUserProfile:
	kind = "user_profile"

	def __init__(self, user_id=0):
		self.user_id = user_id


class _InlineButtonTypeCopy:
	kind = "copy"

	def __init__(self, copy_text=""):
		self.copy_text = copy_text


class _InlineButtonTypeDisabled:
	kind = "disabled"


class _KeyboardButtonStyle:
	def __init__(self):
		self.bg_primary = False
		self.bg_danger = False
		self.bg_success = False
		self.icon = None


class _KeyboardInlineButton:
	def __init__(self, text="", button_type=None):
		self.text = text
		self.type = button_type
		self.style = None


class _KeyboardInlineButtonRow:
	def __init__(self):
		self.buttons = _MutableVector()


class _ReplyInlineMarkup:
	def __init__(self):
		self.rows = _MutableVector()


class _SendMessageAction:
	def __init__(self, kind, progress=0):
		self.kind = kind
		self.progress = int(progress)
		self.can_stop = False
		self.keep_on_stop = False
		self.random_id = 0
		self.text = None
		self.rich_message = None
		self.rtl = False
		self.noautolink = False


class _InputRichMessageText:
	def __init__(self, format_name):
		self.format = format_name
		self.text = ""
		self.rtl = False
		self.noautolink = False
		self.files = _MutableVector()
		self.blocks = _MutableVector()
		self.photos = _MutableVector()
		self.documents = _MutableVector()
		self.users = _MutableVector()


class _RichText:
	def __init__(self, kind):
		self.kind = kind
		self.text = "" if kind == "plain" else None
		self.url = ""
		self.email = ""
		self.phone = ""
		self.alt = ""
		self.document_id = 0
		self.user_id = 0
		self.webpage_id = 0
		self.texts = _MutableVector()


class _PageCaption:
	def __init__(self):
		self.text = None
		self.credit = None


class _PageBlock:
	def __init__(self, kind):
		self.kind = kind
		self.text = None
		self.language = ""
		self.published_date = 0
		self.author = None
		self.name = ""
		self.source = ""
		self.title = None
		self.open = False
		self.blocks = _MutableVector()
		self.items = _MutableVector()
		self.rows = _MutableVector()
		self.articles = _MutableVector()
		self.reversed = False
		self.start = None
		self.type = None
		self.bordered = False
		self.striped = False
		self.compact = False
		self.buttons = _MutableVector()
		self.alignment = "stretch"
		self.cover = None
		self.photo_id = 0
		self.video_id = 0
		self.audio_id = 0
		self.document_id = 0
		self.latitude = 0.0
		self.longitude = 0.0
		self.zoom = 0
		self.width = 0
		self.height = 0
		self.full_width = False
		self.allow_scrolling = False
		self.url = None
		self.html = None
		self.poster_photo_id = None
		self.channel = None
		self.webpage_id = 0
		self.author_photo_id = 0
		self.date = 0
		self.spoiler = False
		self.autoplay = False
		self.loop = False
		self.collapsed = False
		self.caption = _RichText("empty") if kind in {
			"blockquote", "pullquote", "blockquote_blocks"} else _PageCaption()


class _PageListItem:
	def __init__(self, kind):
		self.kind = kind
		self.checkbox = False
		self.checked = False
		self.text = None
		self.blocks = _MutableVector()
		self.num = None
		self.value = None
		self.type = None


class _PageTableCell:
	def __init__(self):
		self.header = False
		self.align_center = False
		self.align_right = False
		self.valign_middle = False
		self.valign_bottom = False
		self.text = None
		self.colspan = 1
		self.rowspan = 1


class _PageTableRow:
	def __init__(self):
		self.cells = _MutableVector()


class _PageRelatedArticle:
	def __init__(self):
		self.url = ""
		self.webpage_id = 0
		self.title = None
		self.description = None
		self.photo_id = None
		self.author = None
		self.published_date = None


class _ChatObject:
	def __init__(self, kind):
		self.kind = kind
		self.flags = 0
		self.flags2 = 0
		self.id = 0
		self.access_hash = 0
		self.title = ""
		self.username = None
		self.usernames = []
		self.stories_max_id = None
		self.color = None
		self.profile_color = None
		self.emoji_status = None
		self.photo = _ChatPhoto("empty")
		self.participants_count = None
		self.date = 0
		self.version = 0
		self.until_date = None
		self.migrated_to = None
		self.admin_rights = None
		self.banned_rights = None
		self.default_banned_rights = None
		self.restriction_reason = None


class _ChatPhoto:
	def __init__(self, kind):
		self.kind = kind
		self.has_video = False
		self.photo_id = 0
		self.stripped_thumb = None
		self.dc_id = 0


class _ChatUsername:
	def __init__(self):
		self.flags = 0
		self.username = ""


class _RecentStory:
	def __init__(self):
		self.flags = 0
		self.live = False
		self.max_id = None


class _PeerColor:
	def __init__(self, kind="regular"):
		self.kind = kind
		self.flags = 0
		self.color = None
		self.background_emoji_id = None
		self.collectible_id = 0
		self.gift_emoji_id = 0
		self.accent_color = 0
		self.colors = []
		self.dark_accent_color = None
		self.dark_colors = None


class _DesktopProfileAction:
	def __init__(self, key):
		self.key = key


class _DesktopProfileActionsView:
	"""Python hook surface for profile actions exposed by the Desktop UI bridge."""
	@staticmethod
	def set(_key, _enabled):
		return None

	@staticmethod
	def getOrCreate(actions, key):
		if isinstance(key, bool) or not isinstance(key, int):
			raise TypeError("profile action key must be an integer")
		if isinstance(actions, list):
			for action in actions:
				if getattr(action, "key", None) == key:
					return action
		action = _DesktopProfileAction(key)
		if isinstance(actions, list):
			actions.append(action)
		return action


class _DesktopSharedMediaLayout:
	"""Hook surface for profile media tabs hosted by AyuGram Desktop."""
	def __init__(self):
		self.info = None
		self.userInfo = None

	def setChatInfo(self, info):
		self.info = info

	def setUserInfo(self, info):
		self.userInfo = info

	def updateTabs(self):
		return None


class _ProfileTabPosts(TLObject):
	pass


class _ProfileTabGifts(TLObject):
	pass


class _ProfileTabMedia(TLObject):
	pass


class _ProfileTabFiles(TLObject):
	pass


class _ProfileTabMusic(TLObject):
	pass


class _ProfileTabVoice(TLObject):
	pass


class _ProfileTabLinks(TLObject):
	pass


class _ProfileTabGifs(TLObject):
	pass


class _EmojiStatus:
	def __init__(self, kind):
		self.kind = kind
		self.flags = 0
		self.document_id = 0
		self.until = None
		self.collectible_id = 0
		self.title = ""
		self.slug = ""
		self.pattern_document_id = 0
		self.center_color = 0
		self.edge_color = 0
		self.pattern_color = 0
		self.text_color = 0


class _ChatRights:
	def __init__(self, kind):
		self.kind = kind
		self.flags = 0
		self.until_date = 0


class _RestrictionReason:
	def __init__(self):
		self.platform = ""
		self.reason = ""
		self.text = ""


class _PageButton:
	def __init__(self):
		self.text = None
		self.type = None
		self.style = None


class _RichButtonStyle:
	def __init__(self):
		self.bg_primary = False
		self.bg_danger = False
		self.bg_success = False
		self.link = False


class _InputRichFile:
	def __init__(self, kind):
		self.kind = kind
		self.id = ""
		self.photo = None
		self.document = None


class _TextWithEntities:
	def __init__(self):
		self.text = ""
		self.entities = _MutableVector()


class _SendMessage(TLRequest):
	method = "messages.sendMessage"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.message = ""
		self.random_id = 0
		self.reply_to = None
		self.reply_markup = None
		self.entities = _MutableVector()
		self.flags = 0
		self.rich_message = None
		self.no_webpage = False
		self.silent = False
		self.background = False
		self.clear_draft = False
		self.noforwards = False
		self.update_stickersets_order = False
		self.invert_media = False
		self.allow_paid_floodskip = False
		self.send_as = None
		self.quick_reply_shortcut = None
		self.effect = 0
		self.allow_paid_stars = 0
		self.schedule_date = 0
		self.schedule_repeat_period = 0
		self.suggested_post = None


class _SendInlineBotResult(TLRequest):
	method = "messages.sendInlineBotResult"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.reply_to = None
		self.random_id = 0
		self.query_id = 0
		self.id = ""
		self.silent = False
		self.background = False
		self.clear_draft = False
		self.hide_via = False
		self.schedule_date = 0
		self.send_as = None
		self.quick_reply_shortcut = None
		self.allow_paid_stars = 0


class _InputPhoto:
	def __init__(self):
		self.id = 0
		self.access_hash = 0
		self.file_reference = b""


class _InputDocument(_InputPhoto):
	pass


class _InputMediaPhoto:
	def __init__(self):
		self.id = None
		self.spoiler = False
		self.ttl_seconds = 0


class _InputMediaDocument:
	def __init__(self):
		self.id = None
		self.spoiler = False
		self.ttl_seconds = 0
		self.video_timestamp = 0
		self.query = ""


class _InputGeoPoint:
	def __init__(self):
		self.lat = 0.0
		self._long = 0.0
		self.accuracy_radius = 0

	@property
	def longitude(self):
		return self._long

	@longitude.setter
	def longitude(self, value):
		self._long = float(value)


class _InputMediaGeoPoint:
	def __init__(self):
		self.geo_point = _InputGeoPoint()


class _InputMediaVenue:
	def __init__(self):
		self.geo_point = _InputGeoPoint()
		self.title = ""
		self.address = ""
		self.provider = ""
		self.venue_id = ""
		self.venue_type = ""


class _InputMediaContact:
	def __init__(self):
		self.phone_number = ""
		self.first_name = ""
		self.last_name = ""
		self.vcard = ""


class _InputMediaWebPage:
	def __init__(self):
		self.url = ""
		self.force_large_media = False
		self.force_small_media = False
		self.optional = False


class _PollAnswer:
	def __init__(self):
		self.text = _TextWithEntities()
		self.option = b""


class _Poll:
	def __init__(self):
		self.id = 0
		self.closed = False
		self.public_voters = False
		self.multiple_choice = False
		self.quiz = False
		self.open_answers = False
		self.revoting_disabled = False
		self.shuffle_answers = False
		self.hide_results_until_close = False
		self.subscribers_only = False
		self.question = _TextWithEntities()
		self.answers = _MutableVector()
		self.close_period = 0
		self.close_date = 0
		self.countries_iso2 = _MutableVector()
		self.hash = 0


class _PollAnswerVoters:
	def __init__(self):
		self.option = b""
		self.voters = 0
		self.chosen = False
		self.correct = False


class _PollResults:
	def __init__(self):
		self.results = _MutableVector()
		self.solution = ""
		self.solution_entities = _MutableVector()


class _MessageMediaPoll:
	def __init__(self):
		self.poll = None
		self.results = _PollResults()


class _InputMediaPoll:
	def __init__(self):
		self.poll = None
		self.correct_answers = _MutableVector()
		self.solution = ""
		self.solution_entities = _MutableVector()


class _InputMediaDice:
	def __init__(self):
		self.emoticon = "🎲"


class _InputMediaStory:
	def __init__(self):
		self.peer = None
		self.id = 0


class _InputMediaStakeDice:
	def __init__(self):
		self.game_hash = b""
		self.ton_amount = 0
		self.client_seed = b""


class _InputQuickReplyShortcut:
	def __init__(self):
		self.kind = "name"
		self.shortcut = ""
		self.shortcut_id = 0


class _InputQuickReplyShortcutId(_InputQuickReplyShortcut):
	def __init__(self):
		super().__init__()
		self.kind = "id"


class _StarsAmount:
	def __init__(self):
		self.amount = 0
		self.nanos = 0


class _SuggestedPost:
	def __init__(self):
		self.accepted = False
		self.rejected = False
		self.price = None
		self.schedule_date = 0


class _InputSingleMedia:
	def __init__(self):
		self.media = None
		self.random_id = 0
		self.message = ""
		self.entities = _MutableVector()
		self.flags = 0


class _SendMedia(TLRequest):
	method = "messages.sendMedia"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.media = None
		self.message = ""
		self.random_id = 0
		self.reply_to = None
		self.reply_markup = None
		self.entities = _MutableVector()
		self.flags = 0
		self.notify = None
		self.schedule_date = 0
		self.schedule_repeat_period = 0
		self.silent = False
		self.background = False
		self.clear_draft = False
		self.noforwards = False
		self.update_stickersets_order = False
		self.invert_media = False
		self.allow_paid_floodskip = False
		self.send_as = None
		self.quick_reply_shortcut = None
		self.effect = 0
		self.allow_paid_stars = 0
		self.suggested_post = None


class _SendMultiMedia(TLRequest):
	method = "messages.sendMultiMedia"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.multi_media = _MutableVector()
		self.reply_to = None
		self.flags = 0
		self.silent = False
		self.background = False
		self.clear_draft = False
		self.noforwards = False
		self.update_stickersets_order = False
		self.invert_media = False
		self.allow_paid_floodskip = False
		self.send_as = None
		self.quick_reply_shortcut = None
		self.effect = 0
		self.allow_paid_stars = 0
		self.schedule_date = 0


class _MessageEntity:
	def __init__(self, kind, offset=0, length=0, **values):
		self.kind = kind
		self.offset = int(offset)
		self.length = int(length)
		for key, value in values.items():
			setattr(self, key, value)


def _entity_constructor(kind, extra=()):
	class Entity(_MessageEntity):
		def __init__(self, offset=0, length=0, *values):
			super().__init__(kind, offset, length,
				**dict(zip(extra, values)))
	name = {
		"text_link": "TextUrl",
		"custom_emoji": "CustomEmoji",
	}.get(kind, kind.title().replace("_", ""))
	return type("TL_messageEntity" + name, (Entity,), {})


class _ForwardMessages(TLRequest):
	method = "messages.forwardMessages"

	def __init__(self):
		super().__init__()
		self.from_peer = None
		self.to_peer = None
		self.id = _MutableVector()
		self.random_id = _MutableVector()
		self.top_msg_id = 0
		self.drop_author = False
		self.drop_media_captions = False
		self.reply_to = None
		self.silent = False
		self.background = False
		self.with_my_score = False
		self.noforwards = False
		self.allow_paid_floodskip = False
		self.from_ephemeral = False
		self.schedule_date = 0
		self.schedule_repeat_period = 0
		self.send_as = None
		self.quick_reply_shortcut = None
		self.effect = 0
		self.video_timestamp = 0
		self.allow_paid_stars = 0
		self.suggested_post = None


class _EditChatAdmin(TLRequest):
	method = "messages.editChatAdmin"

	def __init__(self):
		super().__init__()
		self.chat_id = 0
		self.user_id = None
		self.is_admin = False


class _DeleteChatUser(TLRequest):
	method = "messages.deleteChatUser"

	def __init__(self):
		super().__init__()
		self.chat_id = 0
		self.user_id = None
		self.revoke_history = False


class _DeleteMessages(TLRequest):
	method = "messages.deleteMessages"

	def __init__(self):
		super().__init__()
		self.id = _MutableVector()
		self.revoke = True


class _DeleteChannelMessages(TLRequest):
	method = "channels.deleteMessages"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.id = _MutableVector()


class _DeleteScheduledMessages(TLRequest):
	method = "messages.deleteScheduledMessages"

	def __init__(self):
		super().__init__()
		self.peer = None
		self.id = _MutableVector()


class _GetChannelParticipant(TLRequest):
	method = "channels.getParticipant"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.participant = None


class _ChannelParticipantsFilter(TLObject):
	def __init__(self, kind, q=None, top_msg_id=None):
		self.kind = kind
		if q is not None:
			self.q = q
		if top_msg_id is not None:
			self.top_msg_id = top_msg_id


def _channel_participants_filter(kind, takes_query=False):
	if takes_query:
		def construct(q=""):
			return _ChannelParticipantsFilter(kind, q)
	else:
		def construct():
			return _ChannelParticipantsFilter(kind)
	return construct


def _channel_participants_mentions(q=None, top_msg_id=None):
	return _ChannelParticipantsFilter("mentions", q, top_msg_id)


class _GetChannelParticipants(TLRequest):
	method = "channels.getParticipants"

	def __init__(self):
		super().__init__()
		self.channel = None
		self.filter = None
		self.offset = 0
		self.limit = 200
		self.hash = 0


class _MutableVector(list):
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def __init__(self, initial_capacity=0):
		if isinstance(initial_capacity, bool):
			raise TypeError("ArrayList capacity must be an integer")
		if isinstance(initial_capacity, int):
			if initial_capacity < 0:
				raise ValueError("ArrayList capacity must not be negative")
			super().__init__()
		else:
			super().__init__(initial_capacity)

	def size(self):
		return len(self)

	def get(self, index):
		return self[index]

	def set(self, index, value):
		previous = self[index]
		self[index] = value
		return previous

	def add(self, *args):
		if len(args) == 1:
			self.append(args[0])
		elif len(args) == 2:
			index, value = args
			if isinstance(index, bool) or not isinstance(index, int):
				raise TypeError("ArrayList insertion index must be an integer")
			self.insert(index, value)
		else:
			raise TypeError("ArrayList.add expects a value or index and value")
		return True

	def addAll(self, values):
		previous = len(self)
		self.extend(values)
		return len(self) != previous

	def contains(self, value):
		return value in self

	def isEmpty(self):
		return not self

	def iterator(self):
		return _JavaIterator(self)

	def toArray(self):
		return _JavaArray(self)


class _SendMessagesHelper:
	"""Account-bound send helper plus media-preparation hook targets."""
	_instances = {}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "SendMessagesHelper")
		return _get_or_create_instance(cls, account)

	def sendMessage(self, params, parse_mode=None):
		from client_utils import send_message
		return send_message(params, parse_mode, account=self.account)

	@staticmethod
	def prepareSendingMedia(paths, *args, **kwargs):
		return paths

	@staticmethod
	def prepareSendingDocuments(paths, *args, **kwargs):
		return paths

	@staticmethod
	def prepareSendingDocument(path, *args, **kwargs):
		return path

	@staticmethod
	def prepareSendingDocumentInternal(path, *args, **kwargs):
		return path

	@staticmethod
	def prepareSendingPhoto(path, *args, **kwargs):
		return path

	@staticmethod
	def prepareSendingVideo(path, *args, **kwargs):
		return path


class _Browser:
	class Progress:
		pass

	@staticmethod
	def openUrl(url, *args, **kwargs):
		return url


class _JavaIterator:
	def __init__(self, values):
		self._values = iter(values)
		self._pending = ...

	def hasNext(self):
		if self._pending is ...:
			self._pending = next(self._values, ...)
		return self._pending is not ...

	def next(self):
		if not self.hasNext():
			raise StopIteration
		value, self._pending = self._pending, ...
		return value

	def __iter__(self):
		return self

	def __next__(self):
		return self.next()


class _JavaMapEntry:
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def __init__(self, mapping, key):
		self._mapping = mapping
		self._key = key

	def getKey(self):
		return self._key

	def getValue(self):
		return self._mapping.get(self._key)

	def setValue(self, value):
		previous = self._mapping.get(self._key)
		self._mapping[self._key] = value
		return previous


class _JavaMap(dict):
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	_MISSING = object()

	def getOrDefault(self, key, default):
		value = self.get(key, self._MISSING)
		return default if value is self._MISSING else value

	def put(self, key, value):
		previous = self.get(key)
		super().__setitem__(key, value)
		return previous

	def putIfAbsent(self, key, value):
		previous = self.get(key)
		if previous is None:
			super().__setitem__(key, value)
		return previous

	def putAll(self, values):
		self.update(values)

	def containsKey(self, key):
		return key in self

	def containsValue(self, value):
		return value in self.values()

	def remove(self, key, *expected):
		if not expected:
			return super().pop(key, None)
		if len(expected) != 1:
			raise TypeError("remove expects key or key and value")
		if key not in self or self[key] != expected[0]:
			return False
		del self[key]
		return True

	def replace(self, key, *values):
		if len(values) == 1:
			if key not in self:
				return None
			previous = self[key]
			self[key] = values[0]
			return previous
		if len(values) == 2:
			if key not in self or self[key] != values[0]:
				return False
			self[key] = values[1]
			return True
		raise TypeError("replace expects key/value or key/oldValue/newValue")

	def computeIfAbsent(self, key, mapping_function):
		value = self.get(key)
		if value is not None:
			return value
		value = mapping_function(key)
		if value is not None:
			self[key] = value
		return value

	def computeIfPresent(self, key, remapping_function):
		previous = self.get(key)
		if previous is None:
			return None
		value = remapping_function(key, previous)
		if value is None:
			self.pop(key, None)
		else:
			self[key] = value
		return value

	def compute(self, key, remapping_function):
		value = remapping_function(key, self.get(key))
		if value is None:
			self.pop(key, None)
		else:
			self[key] = value
		return value

	def merge(self, key, value, remapping_function):
		if value is None:
			raise TypeError("merge value must not be None")
		previous = self.get(key)
		merged = value if previous is None else remapping_function(previous, value)
		if merged is None:
			self.pop(key, None)
		else:
			self[key] = merged
		return merged

	def forEach(self, action):
		for key, value in tuple(self.items()):
			action(key, value)

	def size(self):
		return len(self)

	def isEmpty(self):
		return not self

	def keySet(self):
		return _JavaSet(self.keys())

	def values(self):
		return _MutableVector(super().values())

	def entrySet(self):
		return _MutableVector(_JavaMapEntry(self, key) for key in self)


class _AndroidBundle(_JavaMap):
	"""Python-backed Android Bundle with the common typed value API."""
	def __init__(self, source=None):
		super().__init__()
		if source is None:
			return
		if isinstance(source, bool):
			raise TypeError("Bundle capacity must be an integer")
		if isinstance(source, int):
			if source < 0:
				raise ValueError("Bundle capacity must be non-negative")
			return
		if isinstance(source, dict):
			self.putAll(source)
			return
		raise TypeError("Bundle expects a capacity, mapping, or None")

	@staticmethod
	def _check_key(key):
		if not isinstance(key, str):
			raise TypeError("Bundle keys must be strings")
		return key

	def _put(self, key, value):
		return self.put(self._check_key(key), value)

	def _get_typed(self, key, default, expected):
		value = self.get(key)
		if isinstance(value, expected):
			return value
		return default

	def putBoolean(self, key, value):
		if type(value) is not bool: raise TypeError("Bundle boolean value must be bool")
		return self._put(key, value)
	def getBoolean(self, key, default=False): return self._get_typed(key, default, bool)
	def putByte(self, key, value): return self._put(key, _JavaByte(value))
	def getByte(self, key, default=0): return self._get_typed(key, default, _JavaByte)
	def putShort(self, key, value): return self._put(key, _JavaShort(value))
	def getShort(self, key, default=0): return self._get_typed(key, default, _JavaShort)
	def putInt(self, key, value): return self._put(key, _JavaInteger(value))
	def getInt(self, key, default=0): return self._get_typed(key, default, _JavaInteger)
	def putLong(self, key, value): return self._put(key, _JavaLong(value))
	def getLong(self, key, default=0): return self._get_typed(key, default, _JavaLong)
	def putFloat(self, key, value): return self._put(key, _JavaFloat(value))
	def getFloat(self, key, default=0.0): return self._get_typed(key, default, _JavaFloat)
	def putDouble(self, key, value): return self._put(key, _JavaDouble(value))
	def getDouble(self, key, default=0.0): return self._get_typed(key, default, _JavaDouble)
	def putChar(self, key, value): return self._put(key, _JavaCharacter(value))
	def getChar(self, key, default="\\0"):
		return str(self._get_typed(key, default, _JavaCharacter))

	def putString(self, key, value):
		if value is not None and not isinstance(value, str):
			raise TypeError("Bundle string value must be str or None")
		return self._put(key, value)
	def getString(self, key, default=None):
		if key not in self:
			return default
		value = self.get(key)
		return value if value is None or isinstance(value, str) else default
	def putCharSequence(self, key, value): return self._put(key, value)
	def getCharSequence(self, key): return self.get(key)
	def putBundle(self, key, value):
		if value is not None and not isinstance(value, _AndroidBundle):
			raise TypeError("Bundle value must be Bundle or None")
		return self._put(key, value)
	def getBundle(self, key):
		value = self.get(key)
		return value if value is None or isinstance(value, _AndroidBundle) else None
	def putParcelable(self, key, value): return self._put(key, value)
	def getParcelable(self, key, *_args): return self.get(key)
	def putSerializable(self, key, value): return self._put(key, value)
	def getSerializable(self, key, *_args): return self.get(key)

	def _put_array(self, key, value):
		if value is not None and not isinstance(value, (list, tuple, _MutableVector)):
			raise TypeError("Bundle array value must be a sequence or None")
		return self._put(key, None if value is None else _MutableVector(value))

	def _get_array(self, key):
		value = self.get(key)
		return value if isinstance(value, (list, tuple, _MutableVector)) else None

	def putBooleanArray(self, key, value): return self._put_array(key, value)
	def getBooleanArray(self, key): return self._get_array(key)
	def putByteArray(self, key, value): return self._put_array(key, value)
	def getByteArray(self, key): return self._get_array(key)
	def putShortArray(self, key, value): return self._put_array(key, value)
	def getShortArray(self, key): return self._get_array(key)
	def putCharArray(self, key, value): return self._put_array(key, value)
	def getCharArray(self, key): return self._get_array(key)
	def putIntArray(self, key, value): return self._put_array(key, value)
	def getIntArray(self, key): return self._get_array(key)
	def putLongArray(self, key, value): return self._put_array(key, value)
	def getLongArray(self, key): return self._get_array(key)
	def putFloatArray(self, key, value): return self._put_array(key, value)
	def getFloatArray(self, key): return self._get_array(key)
	def putDoubleArray(self, key, value): return self._put_array(key, value)
	def getDoubleArray(self, key): return self._get_array(key)
	def putStringArray(self, key, value): return self._put_array(key, value)
	def getStringArray(self, key): return self._get_array(key)
	def putCharSequenceArray(self, key, value): return self._put_array(key, value)
	def getCharSequenceArray(self, key): return self._get_array(key)
	def putParcelableArray(self, key, value): return self._put_array(key, value)
	def getParcelableArray(self, key): return self._get_array(key)
	def putStringArrayList(self, key, value): return self._put_array(key, value)
	def getStringArrayList(self, key): return self._get_array(key)
	def putIntegerArrayList(self, key, value): return self._put_array(key, value)
	def getIntegerArrayList(self, key): return self._get_array(key)
	def putCharSequenceArrayList(self, key, value): return self._put_array(key, value)
	def getCharSequenceArrayList(self, key): return self._get_array(key)
	def putParcelableArrayList(self, key, value): return self._put_array(key, value)
	def getParcelableArrayList(self, key, *_args): return self._get_array(key)
	def get(self, key, default=None): return super().get(self._check_key(key), default)
	def putAll(self, values):
		if not isinstance(values, dict): raise TypeError("Bundle.putAll expects a mapping")
		for key, value in values.items(): self._put(key, value)
	def clone(self): return _AndroidBundle(self)


class _AndroidParcel:
	"""Small in-process Parcel facade for Python-backed Android shims."""
	class Parcelable:
		class Creator:
			def createFromParcel(self, parcel): raise NotImplementedError
			def newArray(self, size): return [None] * int(size)
	def __init__(self): self._values = []; self._position = 0
	@classmethod
	def obtain(cls, *_args): return cls()
	def recycle(self): self._values.clear(); self._position = 0
	def dataPosition(self): return self._position
	def dataSize(self): return len(self._values)
	def setDataPosition(self, position):
		position = int(position)
		if position < 0 or position > len(self._values): raise IndexError("Parcel data position out of range")
		self._position = position
	def _write(self, value):
		if self._position == len(self._values): self._values.append(value)
		else: self._values[self._position] = value
		self._position += 1
	def _read(self):
		if self._position >= len(self._values): raise IndexError("Parcel data exhausted")
		value = self._values[self._position]; self._position += 1; return value
	def writeInt(self, value): self._write(int(value))
	def readInt(self): return int(self._read())
	def writeLong(self, value): self._write(int(value))
	def readLong(self): return int(self._read())
	def writeFloat(self, value): self._write(float(value))
	def readFloat(self): return float(self._read())
	def writeDouble(self, value): self._write(float(value))
	def readDouble(self): return float(self._read())
	def writeByte(self, value): self._write(int(value) & 0xff)
	def readByte(self): return self._read()
	def writeBoolean(self, value): self._write(bool(value))
	def readBoolean(self): return bool(self._read())
	def writeString(self, value): self._write(None if value is None else str(value))
	def readString(self): return self._read()
	def writeByteArray(self, value): self._write(None if value is None else bytes(value))
	def createByteArray(self):
		value = self._read(); return None if value is None else bytes(value)
	def writeStringList(self, values): self._write(None if values is None else list(values))
	def createStringArrayList(self):
		value = self._read(); return None if value is None else list(value)
	def readStringList(self, output):
		values = self.createStringArrayList()
		if values is not None: output.extend(values)
	def writeBundle(self, bundle): self._write(bundle)
	def readBundle(self, *_args): return self._read()
	def writeParcelable(self, value, *_args): self._write(value)
	def readParcelable(self, *_args): return self._read()
	def marshall(self): return repr(self._values).encode("utf-8")
	def unmarshall(self, data, offset=0, length=None):
		payload = bytes(data)[int(offset):]
		if length is not None: payload = payload[:int(length)]
		self._values = list(ast.literal_eval(payload.decode("utf-8"))); self._position = 0


class _AndroidBinder:
	INTERFACE_TRANSACTION = 0x5f4e5446
	def __init__(self): self._descriptor = None; self._owner = None
	def attachInterface(self, owner, descriptor): self._owner, self._descriptor = owner, descriptor
	def queryLocalInterface(self, descriptor): return self._owner if descriptor == self._descriptor else None
	def getInterfaceDescriptor(self): return self._descriptor
	def asBinder(self): return self
	def transact(self, code, data, reply, flags=0): return bool(self.onTransact(code, data, reply, flags))
	def onTransact(self, *_args): return False


class _JavaSet(set):
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def add(self, value):
		if value in self:
			return False
		super().add(value)
		return True

	def contains(self, value):
		return value in self

	def remove(self, value):
		if value not in self:
			return False
		super().remove(value)
		return True

	def size(self):
		return len(self)

	def isEmpty(self):
		return not self

	def iterator(self):
		return _JavaIterator(self)

	def toArray(self):
		return _JavaArray(self)


class _JavaCollections:
	@staticmethod
	def emptyList():
		return _MutableVector()

	@staticmethod
	def singletonList(value):
		return _MutableVector([value])

	@staticmethod
	def reverse(values):
		values.reverse()

	@staticmethod
	def sort(values, comparator=None):
		values.sort(key=comparator)

	@staticmethod
	def unmodifiableList(values):
		return tuple(values)


class _JavaArray(_MutableVector):
	@property
	def length(self):
		return len(self)


class _JavaArrays:
	@staticmethod
	def asList(*values):
		if len(values) == 1 and isinstance(values[0], (list, tuple)):
			values = tuple(values[0])
		return _MutableVector(values)

	@staticmethod
	def toString(values):
		return "[" + ", ".join(map(str, values)) + "]"

	@staticmethod
	def equals(left, right):
		return list(left) == list(right)

	@staticmethod
	def copyOf(values, new_length):
		result = list(values[:new_length])
		result.extend([None] * max(0, new_length - len(result)))
		return _JavaArray(result)

	@staticmethod
	def sort(values):
		values.sort()


class _JavaLocale:
	@staticmethod
	def getDefault():
		import locale
		language = locale.getlocale()[0] or "en"
		return SimpleNamespace(getLanguage=lambda: language.split("_", 1)[0].split("-", 1)[0])


class _JavaClassReflection:
	def __init__(self, target, name=None, component_type=None):
		self.target = target
		self._name = name
		self._component_type = component_type

	def getName(self):
		if self._name is not None:
			return self._name
		if self.target in _java_class_names:
			return _java_class_names[self.target]
		return getattr(self.target, "__module__", "") + "." + getattr(
			self.target, "__name__", type(self.target).__name__)

	def getSimpleName(self):
		if self.isArray():
			return self._component_type.getSimpleName() + "[]"
		name = self.getName()
		return name.rsplit(".", 1)[-1].rsplit("$", 1)[-1]

	def getCanonicalName(self):
		if self.isArray():
			component = self._component_type.getCanonicalName()
			return None if component is None else component + "[]"
		return self.getName()

	def getPackageName(self):
		if self.isArray():
			return self._component_type.getPackageName()
		name = self.getName()
		return name.rpartition(".")[0]

	def isPrimitive(self):
		return self._name in {"boolean", "byte", "char", "short", "int",
			"long", "float", "double", "void"}

	def isArray(self):
		return self._component_type is not None

	def getModifiers(self):
		return _JavaModifier.PUBLIC

	def getComponentType(self):
		return self._component_type

	def isInstance(self, value):
		if self.isArray():
			if not isinstance(value, _JavaArray):
				return False
			from hook_utils import java_class
			actual_type = java_class(getattr(value, "_component_type", None))
			if actual_type is None:
				return False
			if self._component_type.isPrimitive() or actual_type.isPrimitive():
				return (self._component_type.isPrimitive()
					and actual_type.isPrimitive()
					and self._component_type.getName() == actual_type.getName())
			return self._component_type.isAssignableFrom(actual_type)
		return isinstance(value, self.target)

	def isAssignableFrom(self, other):
		from hook_utils import java_class
		other = java_class(other)
		if other is None:
			return False
		try:
			return issubclass(other.target, self.target)
		except TypeError:
			return False

	def getSuperclass(self):
		parent = getattr(self.target, "__base__", None)
		if parent is None or parent is object:
			return None
		return _JavaClassReflection(parent)

	def getDeclaredMethod(self, name, *parameter_types):
		from hook_utils import get_method
		if not isinstance(self.target, type) or name not in vars(self.target):
			raise LookupError(f"No declared desktop shim method {self.getName()}.{name}")
		method = get_method(self.target, name, *parameter_types)
		if method is None:
			raise LookupError(f"No desktop shim method {self.getName()}.{name}")
		return method

	def getDeclaredField(self, name):
		from hook_utils import get_field
		if not isinstance(self.target, type) or name not in vars(self.target):
			raise LookupError(f"No desktop shim field {self.getName()}.{name}")
		field = get_field(self.target, name)
		if field is None:
			raise LookupError(f"No desktop shim field {self.getName()}.{name}")
		return field

	def getDeclaredFields(self):
		from hook_utils import get_field
		if not isinstance(self.target, type):
			return []
		return [field for name, value in vars(self.target).items()
			if not name.startswith("_")
			and not isinstance(value, (staticmethod, classmethod))
			and not inspect.isroutine(value)
			and (field := get_field(self.target, name)) is not None]

	def getDeclaredMethods(self):
		from hook_utils import get_method
		if not isinstance(self.target, type):
			return []
		methods = []
		for name, descriptor in vars(self.target).items():
			if isinstance(descriptor, (staticmethod, classmethod)) or inspect.isfunction(descriptor):
				overloads = getattr(self.target,
					"__java_method_overloads__", {}).get(name, ())
				if overloads:
					for overload in overloads:
						method = get_method(self.target, name,
							*overload.get("parameters", ()))
						if method is not None:
							methods.append(method)
					continue
				method = get_method(self.target, name)
				if method is not None:
					methods.append(method)
		return methods

	def getMethod(self, name, *parameter_types):
		from hook_utils import get_method
		if not isinstance(self.target, type) or not isinstance(name, str) or name.startswith("_"):
			raise LookupError(f"No public desktop shim method {self.getName()}.{name}")
		for owner in self.target.__mro__:
			if name not in vars(owner):
				continue
			method = get_method(owner, name, *parameter_types)
			if method is not None:
				return method
		raise LookupError(f"No public desktop shim method {self.getName()}.{name}")

	def getDeclaredConstructor(self, *parameter_types):
		from hook_utils import get_constructor
		constructor = get_constructor(self.target, *parameter_types)
		if constructor is None:
			types = ", ".join(map(str, parameter_types))
			raise LookupError(f"No desktop shim constructor {self.getName()}({types})")
		return constructor

	def getConstructor(self, *parameter_types):
		return self.getDeclaredConstructor(*parameter_types)

	def getDeclaredField(self, name):
		from hook_utils import get_field
		if (not isinstance(self.target, type) or name not in vars(self.target)
				and name not in getattr(self.target, "__annotations__", {})):
			raise LookupError(f"No declared desktop shim field {self.getName()}.{name}")
		field = get_field(self.target, name)
		if field is None:
			raise LookupError(f"No desktop shim field {self.getName()}.{name}")
		return field

	def getField(self, name):
		from hook_utils import get_field
		if not isinstance(self.target, type) or not isinstance(name, str) or name.startswith("_"):
			raise LookupError(f"No public desktop shim field {self.getName()}.{name}")
		for owner in self.target.__mro__:
			if name not in vars(owner) and name not in getattr(owner, "__annotations__", {}):
				continue
			field = get_field(owner, name)
			if field is not None:
				return field
		raise LookupError(f"No public desktop shim field {self.getName()}.{name}")


class _JavaObject:
	def getClass(self):
		return _JavaClassReflection(type(self))

	def equals(self, other):
		return self is other

	def hashCode(self):
		return id(self) & 0x7FFFFFFF

	def toString(self):
		return f"{type(self).__module__}.{type(self).__name__}@{self.hashCode():x}"


class _DesktopPyObject:
	def __init__(self, value=None):
		self.value = value

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def toJava(self, _type=None):
		return self.value

	def toString(self):
		return str(self.value)

	def callAttr(self, name, *args):
		return _DesktopPyObject(getattr(self.value, str(name))(*_unwrap_pyobjects(args)))

	def call(self, *args):
		if not callable(self.value):
			raise TypeError("PyObject value is not callable")
		return _DesktopPyObject(self.value(*_unwrap_pyobjects(args)))

	def get(self, key):
		if isinstance(self.value, dict):
			return _DesktopPyObject(self.value[key])
		return _DesktopPyObject(self.value[key])

	def asList(self):
		if self.value is None:
			return []
		return list(self.value)

	def asMap(self):
		if self.value is None:
			return {}
		if not hasattr(self.value, "items"):
			raise TypeError("PyObject value is not a mapping")
		return dict(self.value)

	def isNone(self):
		return self.value is None

	def isCallable(self):
		return callable(self.value)

	def equals(self, other):
		return self.value == (other.value if isinstance(other, _DesktopPyObject) else other)

	def hashCode(self):
		return hash(self.value)

	def __getitem__(self, key):
		return self.get(key)

	def __iter__(self):
		return iter(self.asList())

	def __len__(self):
		try:
			return len(self.value)
		except TypeError:
			return 0


def _unwrap_pyobjects(values):
	return tuple(value.value if isinstance(value, _DesktopPyObject) else value for value in values)


class _DesktopPyException(Exception):
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def equals(self, other):
		return self is other

	def hashCode(self):
		return hash(self)

	def toString(self):
		return str(self)


class _JavaString(str):
	def toString(self):
		return str(self)

	def length(self):
		return len(self.encode("utf-16-le")) // 2

	def charAt(self, index):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("String index must be an integer")
		encoded = self.encode("utf-16-le")
		start = index * 2
		if index < 0 or start + 2 > len(encoded):
			raise IndexError("String index out of bounds")
		return chr(int.from_bytes(encoded[start:start + 2], "little"))


class _JavaSystem:
	@staticmethod
	def currentTimeMillis():
		return int(time.time() * 1000)

	@staticmethod
	def nanoTime():
		return time.perf_counter_ns()

	@staticmethod
	def arraycopy(source, source_pos, destination, destination_pos, length):
		values = (source_pos, destination_pos, length)
		if any(isinstance(value, bool) or not isinstance(value, int)
				for value in values):
			raise TypeError("arraycopy indexes and length must be integers")
		if source is None or destination is None:
			raise TypeError("arraycopy source and destination must not be None")
		if source_pos < 0 or destination_pos < 0 or length < 0:
			raise IndexError("arraycopy indexes and length must be non-negative")
		if source_pos + length > len(source) or destination_pos + length > len(destination):
			raise IndexError("arraycopy range exceeds array bounds")
		copied = [source[source_pos + offset] for offset in range(length)]
		for offset, value in enumerate(copied):
			destination[destination_pos + offset] = value

	@staticmethod
	def identityHashCode(value):
		return 0 if value is None else id(value) & 0x7FFFFFFF

	@staticmethod
	def lineSeparator():
		return os.linesep

	@staticmethod
	def gc():
		return gc.collect()


class _JavaRuntime:
	_instance = None

	@classmethod
	def getRuntime(cls):
		if cls._instance is None:
			cls._instance = cls()
		return cls._instance

	def exit(self, status=0):
		if isinstance(status, bool) or not isinstance(status, int):
			raise TypeError("Runtime.exit status must be an integer")
		raise NotImplementedError(
			"A plugin cannot terminate the AyuGram Desktop process")

	def halt(self, status=0):
		return self.exit(status)


class _JavaMath:
	PI = math.pi
	E = math.e

	@staticmethod
	def abs(value): return abs(value)
	@staticmethod
	def min(first, second):
		if math.isnan(first) or math.isnan(second): return float("nan")
		if first == second == 0: return -0.0 if math.copysign(1, first) < 0 or math.copysign(1, second) < 0 else 0.0
		return first if first < second else second
	@staticmethod
	def max(first, second):
		if math.isnan(first) or math.isnan(second): return float("nan")
		if first == second == 0: return 0.0 if math.copysign(1, first) > 0 or math.copysign(1, second) > 0 else -0.0
		return first if first > second else second
	@staticmethod
	def round(value): return math.floor(float(value) + 0.5)
	@staticmethod
	def ceil(value): return float(math.ceil(value))
	@staticmethod
	def floor(value): return float(math.floor(value))
	@staticmethod
	def rint(value): return float(round(value))
	@staticmethod
	def sqrt(value): return math.sqrt(value)
	@staticmethod
	def cbrt(value): return math.copysign(abs(value) ** (1.0 / 3.0), value)
	@staticmethod
	def pow(base, exponent): return math.pow(base, exponent)
	@staticmethod
	def exp(value): return math.exp(value)
	@staticmethod
	def log(value): return math.log(value)
	@staticmethod
	def log10(value): return math.log10(value)
	@staticmethod
	def sin(value): return math.sin(value)
	@staticmethod
	def cos(value): return math.cos(value)
	@staticmethod
	def tan(value): return math.tan(value)
	@staticmethod
	def asin(value): return math.asin(value)
	@staticmethod
	def acos(value): return math.acos(value)
	@staticmethod
	def atan(value): return math.atan(value)
	@staticmethod
	def atan2(y, x): return math.atan2(y, x)
	@staticmethod
	def toRadians(degrees): return math.radians(degrees)
	@staticmethod
	def toDegrees(radians): return math.degrees(radians)
	@staticmethod
	def signum(value):
		if math.isnan(value) or value == 0: return value
		return math.copysign(1.0, value)
	@staticmethod
	def copySign(magnitude, sign): return math.copysign(magnitude, sign)
	@staticmethod
	def hypot(x, y): return math.hypot(x, y)
	@staticmethod
	def IEEEremainder(value, divisor): return math.remainder(value, divisor)
	@staticmethod
	def random(): return random.random()
	@staticmethod
	def floorDiv(dividend, divisor):
		if divisor == 0: raise ZeroDivisionError("integer division by zero")
		return dividend // divisor
	@staticmethod
	def floorMod(dividend, divisor):
		return dividend - _JavaMath.floorDiv(dividend, divisor) * divisor
	@staticmethod
	def addExact(first, second): return _JavaMath._checked_integer(first + second)
	@staticmethod
	def subtractExact(first, second): return _JavaMath._checked_integer(first - second)
	@staticmethod
	def multiplyExact(first, second): return _JavaMath._checked_integer(first * second)
	@staticmethod
	def toIntExact(value): return _JavaMath._checked_integer(value, 32)
	@staticmethod
	def _checked_integer(value, bits=64):
		minimum, maximum = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
		if isinstance(value, bool) or not isinstance(value, int):
			raise TypeError("exact arithmetic requires integers")
		if not minimum <= value <= maximum:
			raise ArithmeticError("integer overflow")
		return value


class _JavaStringBuilder(_JavaObject):
	def __init__(self, value=""):
		self._parts = [str(value)]

	def append(self, value):
		self._parts.append("null" if value is None else str(value))
		return self

	def length(self):
		return len(str(self))

	def toString(self):
		return str(self)

	def __str__(self):
		return "".join(self._parts)


class _DesktopFile:
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	separator = os.sep
	separatorChar = os.sep
	pathSeparator = os.pathsep
	pathSeparatorChar = os.pathsep
	__slots__ = ("path",)

	def __init__(self, path, child=None):
		self.path = os.path.join(os.fspath(path), os.fspath(child)) \
			if child is not None else os.fspath(path)

	def getPath(self):
		return self.path

	def getAbsolutePath(self):
		return os.path.abspath(self.path)

	def getAbsoluteFile(self):
		return _DesktopFile(self.getAbsolutePath())

	def getCanonicalPath(self):
		return os.path.realpath(self.path)

	def getCanonicalFile(self):
		return _DesktopFile(self.getCanonicalPath())

	def getParent(self):
		parent = os.path.dirname(self.path.rstrip(os.sep))
		return parent or None

	def getParentFile(self):
		parent = self.getParent()
		return _DesktopFile(parent) if parent is not None else None

	def exists(self):
		return os.path.exists(self.path)

	def isFile(self):
		return os.path.isfile(self.path)

	def isDirectory(self):
		return os.path.isdir(self.path)

	def canRead(self):
		return os.access(self.path, os.R_OK)

	def canWrite(self):
		return os.access(self.path, os.W_OK)

	def canExecute(self):
		return os.access(self.path, os.X_OK)

	def length(self):
		try:
			return os.path.getsize(self.path) if self.isFile() else 0
		except OSError:
			return 0

	def lastModified(self):
		try:
			return int(os.path.getmtime(self.path) * 1000)
		except OSError:
			return 0

	def setLastModified(self, timestamp):
		if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
			return False
		try:
			os.utime(self.path, (timestamp / 1000, timestamp / 1000))
			return True
		except OSError:
			return False

	def mkdir(self):
		try:
			os.mkdir(self.path)
			return True
		except OSError:
			return False

	def mkdirs(self):
		try:
			os.makedirs(self.path)
			return True
		except OSError:
			return False

	def createNewFile(self):
		try:
			descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY,
				0o666)
			os.close(descriptor)
			return True
		except FileExistsError:
			return False
		except OSError:
			return False

	def delete(self):
		try:
			os.rmdir(self.path) if self.isDirectory() else os.remove(self.path)
			return True
		except OSError:
			return False

	def list(self, filename_filter=None):
		try:
			entries = os.listdir(self.path)
		except OSError:
			return None
		if filename_filter is not None:
			entries = [name for name in entries
				if filename_filter.accept(self, name)]
		return entries

	def listFiles(self, file_filter=None, filename_filter=None):
		names = self.list(filename_filter)
		if names is None:
			return None
		files = [_DesktopFile(self, name) for name in names]
		return [file for file in files if file_filter is None or
			file_filter.accept(file)]

	def renameTo(self, destination):
		try:
			os.rename(self.path, os.fspath(destination))
			return True
		except OSError:
			return False

	def getTotalSpace(self):
		import shutil
		try:
			return shutil.disk_usage(self.path).total
		except OSError:
			return 0

	def getFreeSpace(self):
		import shutil
		try:
			return shutil.disk_usage(self.path).free
		except OSError:
			return 0

	def getUsableSpace(self):
		import shutil
		try:
			return shutil.disk_usage(self.path).free
		except OSError:
			return 0

	def isHidden(self):
		return self.getName().startswith(".")

	def setReadOnly(self):
		try:
			os.chmod(self.path, os.stat(self.path).st_mode & ~0o222)
			return True
		except OSError:
			return False

	def getName(self):
		return os.path.basename(self.path.rstrip(os.sep))

	def toURI(self):
		from pathlib import Path
		return _DesktopUri(Path(self.getAbsolutePath()).as_uri())

	def __eq__(self, other):
		return isinstance(other, _DesktopFile) and os.path.normcase(
			self.getAbsolutePath()) == os.path.normcase(other.getAbsolutePath())

	def __hash__(self):
		return hash(os.path.normcase(self.getAbsolutePath()))

	def __fspath__(self):
		return self.path

	def __str__(self):
		return self.getAbsolutePath()


class _DesktopApplicationInfo:
	def __init__(self, packageName="org.telegram.messenger", sourceDir=None):
		self.packageName = packageName
		self.sourceDir = sourceDir
		self.publicSourceDir = sourceDir
		self.dataDir = os.path.expanduser("~/.ayugram")
		self.nonLocalizedLabel = "AyuGram"
		self.metaData = _AndroidBundle()
		self.flags = 0
		self.targetSdkVersion = 35
		self.icon = 0

	def loadLabel(self, _package_manager=None):
		return self.nonLocalizedLabel

	def loadIcon(self, _package_manager=None):
		# The desktop host has no Android APK resource table. Return a real
		# Drawable facade so callers can tint and bound an application icon.
		return _AndroidDrawable.ColorDrawable(0xFF6B7280)

	def loadXmlMetaData(self, _package_manager, _name):
		# Android manifest XML is not extracted into the desktop plugin package.
		return None


class _DesktopActivityInfo:
	def __init__(self, packageName="org.telegram.messenger", name="DesktopActivity"):
		self.packageName = packageName
		self.name = name


class _DesktopResolveInfo:
	def __init__(self, activityInfo=None):
		self.activityInfo = activityInfo or _DesktopActivityInfo()


class _DesktopPackageInfo:
	def __init__(self, packageName):
		self.packageName = str(packageName)
		self.versionName = os.environ.get("AYUGRAM_EXTERAGRAM_APP_VERSION", "12.9.0").strip() or "12.9.0"
		try:
			parts = tuple(int(part) for part in self.versionName.split("."))
			if not parts or any(part < 0 for part in parts):
				raise ValueError
		except (TypeError, ValueError):
			self.versionName = "12.9.0"
			parts = (12, 9, 0)
		self.versionCode = (parts[0] * 10000
			+ (parts[1] if len(parts) > 1 else 0) * 100
			+ (parts[2] if len(parts) > 2 else 0))
		self.requestedPermissions = []
		self.applicationInfo = _DesktopApplicationInfo(self.packageName)
		self.applicationInfo.longVersionCode = self.versionCode


class _DesktopPackageManager:
	PERMISSION_GRANTED = 0
	PERMISSION_DENIED = -1
	GET_PERMISSIONS = 0x00001000
	GET_ACTIVITIES = 0x00000001
	class NameNotFoundException(LookupError):
		pass
	_SUPPORTED_PACKAGES = frozenset({"org.telegram.messenger"})
	@staticmethod
	def checkPermission(_permission, _package_name): return _DesktopPackageManager.PERMISSION_DENIED
	def _require_package(self, package_name):
		if not isinstance(package_name, str) or not package_name:
			raise TypeError("package_name must be a non-empty string")
		if package_name not in self._SUPPORTED_PACKAGES:
			raise self.NameNotFoundException(package_name)
		return package_name
	def getPackageInfo(self, package_name, *_args):
		return _DesktopPackageInfo(self._require_package(package_name))
	def getApplicationInfo(self, package_name, *_args):
		return _DesktopApplicationInfo(self._require_package(package_name))
	def getApplicationLabel(self, application_info):
		if application_info is None:
			raise TypeError("application_info cannot be None")
		loader = getattr(application_info, "loadLabel", None)
		return loader(self) if callable(loader) else getattr(
			application_info, "nonLocalizedLabel", "AyuGram")
	def getApplicationIcon(self, application_info):
		if application_info is None:
			raise TypeError("application_info cannot be None")
		loader = getattr(application_info, "loadIcon", None)
		if not callable(loader):
			raise TypeError("application_info does not expose loadIcon")
		return loader(self)
	def getResourcesForApplication(self, application_info):
		if application_info is None:
			raise TypeError("application_info cannot be None")
		return _DesktopResources()
	def getInstalledPackages(self, *_args):
		return [_DesktopPackageInfo("org.telegram.messenger")]
	def getLaunchIntentForPackage(self, package_name):
		if str(package_name) != "org.telegram.messenger":
			return None
		return _DesktopIntent(_DesktopIntent.ACTION_MAIN).setPackage(str(package_name))
	def queryIntentActivities(self, intent, *_args):
		resolved = self.resolveActivity(intent)
		return [] if resolved is None else [resolved]
	def hasSystemFeature(self, _feature): return False
	def resolveActivity(self, intent, *_args):
		if not isinstance(intent, _DesktopIntent):
			return None
		action = intent.getAction()
		if action in {_DesktopIntent.ACTION_MAIN, _DesktopIntent.ACTION_SEND, _DesktopIntent.ACTION_SEND_MULTIPLE,
				_DesktopIntent.ACTION_SENDTO, _DesktopIntent.ACTION_CHOOSER}:
			return _DesktopResolveInfo(_DesktopActivityInfo(
				"org.telegram.messenger", "DesktopActivity"))
		if action == _DesktopIntent.ACTION_VIEW:
			url = intent.getDataString()
			if not isinstance(url, str) or not url:
				return None
			try:
				parsed = urllib.parse.urlsplit(url)
			except ValueError:
				return None
			if parsed.scheme.lower() in {"http", "https", "tg"} and parsed.netloc:
				return _DesktopResolveInfo(_DesktopActivityInfo(
					"org.telegram.messenger", "DesktopActivity"))
			if parsed.scheme.lower() == "file" and parsed.netloc in ("", "localhost"):
				path = urllib.request.url2pathname(urllib.parse.unquote(parsed.path))
				if path and os.path.isfile(path):
					return _DesktopResolveInfo(_DesktopActivityInfo(
						"org.telegram.messenger", "DesktopActivity"))
		return None


class _DesktopManifest:
	permission = SimpleNamespace(
		INTERNET="android.permission.INTERNET",
		ACCESS_NETWORK_STATE="android.permission.ACCESS_NETWORK_STATE",
		ACCESS_FINE_LOCATION="android.permission.ACCESS_FINE_LOCATION",
		ACCESS_COARSE_LOCATION="android.permission.ACCESS_COARSE_LOCATION",
		POST_NOTIFICATIONS="android.permission.POST_NOTIFICATIONS",
		CAMERA="android.permission.CAMERA",
		RECORD_AUDIO="android.permission.RECORD_AUDIO",
		READ_EXTERNAL_STORAGE="android.permission.READ_EXTERNAL_STORAGE",
		WRITE_EXTERNAL_STORAGE="android.permission.WRITE_EXTERNAL_STORAGE",
		VIBRATE="android.permission.VIBRATE",
	)


class _DesktopSettingsStore:
	_values = {}
	@classmethod
	def getString(cls, _resolver, name): return cls._values.get(str(name))
	@classmethod
	def putString(cls, _resolver, name, value): cls._values[str(name)] = None if value is None else str(value); return True
	@classmethod
	def getInt(cls, resolver, name, default=0):
		try: return int(cls.getString(resolver, name))
		except (TypeError, ValueError): return int(default)
	@classmethod
	def putInt(cls, resolver, name, value): return cls.putString(resolver, name, int(value))
	@classmethod
	def getFloat(cls, resolver, name, default=0.0):
		try: return float(cls.getString(resolver, name))
		except (TypeError, ValueError): return float(default)
	@classmethod
	def putFloat(cls, resolver, name, value): return cls.putString(resolver, name, float(value))


class _DesktopSettings:
	Secure = _DesktopSettingsStore
	System = _DesktopSettingsStore
	Global = _DesktopSettingsStore


class _DesktopSurface:
	def __init__(self, source=None): self.source = source; self._released = False
	def release(self): self._released = True
	def isValid(self): return not self._released


class _DesktopSurfaceHolder:
	def __init__(self): self._surface = _DesktopSurface(self); self._callbacks = []
	def getSurface(self): return self._surface
	def addCallback(self, callback):
		if callback not in self._callbacks: self._callbacks.append(callback)
	def removeCallback(self, callback):
		if callback in self._callbacks: self._callbacks.remove(callback)


class _DesktopSurfaceView(View):
	def __init__(self, context=None): super().__init__(context); self._holder = _DesktopSurfaceHolder()
	def getHolder(self): return self._holder


class _DesktopTextureView(View):
	def __init__(self, context=None): super().__init__(context); self._surface_texture = object(); self._listener = None
	def getSurfaceTexture(self): return self._surface_texture
	def setSurfaceTextureListener(self, listener): self._listener = listener


class _DesktopWebSettings:
	def __init__(self): self.javaScriptEnabled = False; self.domStorageEnabled = False
	def setJavaScriptEnabled(self, enabled): self.javaScriptEnabled = bool(enabled)
	def setDomStorageEnabled(self, enabled): self.domStorageEnabled = bool(enabled)
	def setUserAgentString(self, value): self.userAgentString = str(value)


class _DesktopWebViewClient: pass
class _DesktopWebChromeClient: pass


class _DesktopWebView(View):
	def __init__(self, context=None):
		super().__init__(context); self._settings = _DesktopWebSettings(); self._url = None; self._history = []; self._client = None; self._chrome = None; self._javascript_interfaces = {}; self._destroyed = False
	def getSettings(self): return self._settings
	def setWebViewClient(self, client): self._client = client
	def setWebChromeClient(self, client): self._chrome = client
	def addJavascriptInterface(self, object, name):
		if not isinstance(name, str) or not name:
			raise ValueError("Javascript interface name must be non-empty")
		self._javascript_interfaces[name] = object
	def removeJavascriptInterface(self, name): self._javascript_interfaces.pop(str(name), None)
	def loadUrl(self, url, *_args):
		self._url = str(url); self._history.append(self._url)
	def loadDataWithBaseURL(self, base_url, *_args): self.loadUrl(base_url or "about:blank")
	def getUrl(self): return self._url
	def getOriginalUrl(self): return self._history[0] if self._history else None
	def reload(self):
		if self._url is not None: self.loadUrl(self._url)
	def stopLoading(self): return None
	def canGoBack(self): return len(self._history) > 1
	def goBack(self):
		if self.canGoBack(): self._history.pop(); self._url = self._history[-1]
	def evaluateJavascript(self, script, callback=None):
		if callback is not None and callable(getattr(callback, "onReceiveValue", None)): callback.onReceiveValue("null")
	def clearCache(self, *_args): return None
	def clearHistory(self): self._history = [self._url] if self._url else []
	def onPause(self): return None
	def onResume(self): return None
	def destroy(self): self._destroyed = True


class _DesktopLocation:
	def __init__(self, provider="desktop"): self.provider = str(provider); self.latitude = 0.0; self.longitude = 0.0; self.time = 0
	def setLatitude(self, value): self.latitude = float(value)
	def setLongitude(self, value): self.longitude = float(value)
	def getLatitude(self): return self.latitude
	def getLongitude(self): return self.longitude
	def getProvider(self): return self.provider
	def getTime(self): return self.time


class _DesktopCriteria:
	def setAccuracy(self, value): self.accuracy = value; return self
	def setPowerRequirement(self, value): self.power = value; return self


class _DesktopLocationManager:
	GPS_PROVIDER = "gps"
	NETWORK_PROVIDER = "network"
	PASSIVE_PROVIDER = "passive"
	def isProviderEnabled(self, _provider): return False
	def getProviders(self, _enabled_only=False): return []
	def getBestProvider(self, *_args): return None
	def getLastKnownLocation(self, _provider): return None
	def requestLocationUpdates(self, *_args): return None
	def removeUpdates(self, *_args): return None


class _DesktopVibrator:
	def __init__(self): self._vibrating = False
	def hasVibrator(self): return False
	def vibrate(self, *_args): self._vibrating = False
	def cancel(self): self._vibrating = False
	def isVibrating(self): return self._vibrating


class _DesktopPowerManager:
	PARTIAL_WAKE_LOCK = 1
	SCREEN_DIM_WAKE_LOCK = 6
	class WakeLock:
		def __init__(self): self._held = False
		def acquire(self, *_args): self._held = True
		def release(self): self._held = False
		def isHeld(self): return self._held
	def newWakeLock(self, *_args): return self.WakeLock()
	def isPowerSaveMode(self): return False


class _DesktopNetworkInfo:
	TYPE_MOBILE = 0
	TYPE_WIFI = 1
	TYPE_ETHERNET = 9
	def __init__(self, connected=False, network_type=TYPE_ETHERNET): self._connected = bool(connected); self._type = int(network_type)
	def isConnected(self): return self._connected
	def isConnectedOrConnecting(self): return self._connected
	def isAvailable(self): return True
	def getType(self): return self._type
	def getTypeName(self): return "ETHERNET"
	def getState(self): return "CONNECTED" if self._connected else "DISCONNECTED"


class _DesktopNetwork:
	def __init__(self, connected=False): self._connected = connected
	def isConnected(self): return self._connected


class _DesktopNetworkCapabilities:
	NET_CAPABILITY_INTERNET = 12
	NET_CAPABILITY_VALIDATED = 16
	TRANSPORT_CELLULAR = 0
	TRANSPORT_WIFI = 1
	TRANSPORT_ETHERNET = 3
	def __init__(self, connected=False): self._connected = connected
	def hasCapability(self, capability): return self._connected and capability in (12, 16)
	def hasTransport(self, transport): return self._connected and transport == self.TRANSPORT_ETHERNET


class _DesktopNetworkRequest:
	class Builder:
		def __init__(self): self.capabilities = set()
		def addCapability(self, capability): self.capabilities.add(int(capability)); return self
		def removeCapability(self, capability): self.capabilities.discard(int(capability)); return self
		def build(self): return _DesktopNetworkRequest(self.capabilities)

	def __init__(self, capabilities=()): self.capabilities = frozenset(capabilities)


class _AndroidTransition:
	ORDERING_TOGETHER = 0
	ORDERING_SEQUENTIAL = 1
	def __init__(self): self.duration = 0; self.interpolator = None
	def setDuration(self, duration): self.duration = int(duration); return self
	def setInterpolator(self, interpolator): self.interpolator = interpolator; return self


class _AndroidTransitionSet(_AndroidTransition):
	def __init__(self): super().__init__(); self.ordering = self.ORDERING_TOGETHER; self.transitions = []
	def setOrdering(self, ordering): self.ordering = int(ordering); return self
	def addTransition(self, transition): self.transitions.append(transition); return self


class _AndroidTransitionManager:
	@staticmethod
	def beginDelayedTransition(_scene_root, _transition=None): return None


class _DesktopConnectivityManager:
	TYPE_MOBILE = 0
	TYPE_WIFI = 1
	TYPE_ETHERNET = 9
	@staticmethod
	def _has_active_interface():
		try:
			import psutil
			return any(bool(stats.isup) and "loopback" not in name.casefold()
				for name, stats in psutil.net_if_stats().items())
		except (ImportError, OSError, AttributeError):
			return False
	def getActiveNetworkInfo(self): return _DesktopNetworkInfo(self._has_active_interface())
	def isActiveNetworkMetered(self): return False
	def getActiveNetwork(self):
		connected = self._has_active_interface()
		return _DesktopNetwork(connected) if connected else None
	def getNetworkCapabilities(self, network): return _DesktopNetworkCapabilities(network is not None and network.isConnected())
	def getNetworkInfo(self, *_args): return self.getActiveNetworkInfo()


class _DesktopIntentFilter:
	def __init__(self, action=None):
		self.actions = set()
		self.categories = set()
		if action is not None:
			self.addAction(action)

	def addAction(self, action):
		if not isinstance(action, str) or not action:
			raise TypeError("IntentFilter action must be a non-empty string")
		self.actions.add(action)

	def hasAction(self, action):
		return action in self.actions

	def countActions(self):
		return len(self.actions)

	def addCategory(self, category):
		if not isinstance(category, str) or not category:
			raise TypeError("IntentFilter category must be a non-empty string")
		self.categories.add(category)

	def hasCategory(self, category):
		return category in self.categories

	def matches(self, intent):
		if self.actions and intent.getAction() not in self.actions:
			return False
		intent_categories = intent.getCategories() or set()
		return self.categories.issubset(intent_categories)


class _DesktopComponentName:
	def __init__(self, package, class_name):
		if not isinstance(package, str) or not package or not isinstance(class_name, str) or not class_name:
			raise TypeError("ComponentName requires non-empty package and class")
		self.package_name = package
		self.class_name = class_name
	def getPackageName(self): return self.package_name
	def getClassName(self): return self.class_name
	def flattenToString(self): return f"{self.package_name}/{self.class_name}"
	def __str__(self): return self.flattenToString()
	def __eq__(self, other): return isinstance(other, _DesktopComponentName) and str(self) == str(other)
	def __hash__(self): return hash(str(self))


class _DesktopBroadcastReceiver:
	def onReceive(self, _context, _intent):
		raise NotImplementedError("BroadcastReceiver.onReceive must be implemented")

	def goAsync(self):
		return _DesktopBroadcastPendingResult()


class _DesktopBroadcastPendingResult:
	def __init__(self):
		self.finished = False

	def finish(self):
		self.finished = True


class _DesktopServiceConnection:
	def onServiceConnected(self, _name, _service):
		raise NotImplementedError("ServiceConnection.onServiceConnected must be implemented")
	def onServiceDisconnected(self, _name):
		raise NotImplementedError("ServiceConnection.onServiceDisconnected must be implemented")


class _AndroidContext:
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	_receivers = []
	_services = {}
	_sticky_broadcasts = {}
	LAYOUT_INFLATER_SERVICE = "layout_inflater"
	CLIPBOARD_SERVICE = "clipboard"
	NSD_SERVICE = "servicediscovery"
	WINDOW_SERVICE = "window"
	INPUT_METHOD_SERVICE = "input_method"
	NOTIFICATION_SERVICE = "notification"
	AUDIO_SERVICE = "audio"
	LOCATION_SERVICE = "location"
	VIBRATOR_SERVICE = "vibrator"
	POWER_SERVICE = "power"
	CONNECTIVITY_SERVICE = "connectivity"
	MODE_PRIVATE = 0
	MODE_WORLD_READABLE = 1
	MODE_WORLD_WRITEABLE = 2
	MODE_MULTI_PROCESS = 4

	def getApplicationContext(self):
		return ApplicationLoader.applicationContext

	def getClassLoader(self):
		return _DesktopHostClassLoader()

	def getResources(self):
		return _DesktopResources()

	def getAssets(self):
		return self.getResources().getAssets()

	def getString(self, resource_id, *format_args):
		value = self.getResources().getString(resource_id)
		return value % format_args if format_args else value

	def getText(self, resource_id):
		return self.getResources().getText(resource_id)

	def getColor(self, resource_id, theme=None):
		return self.getResources().getColor(resource_id, theme)

	def getDrawable(self, resource_id, theme=None):
		return self.getResources().getDrawable(resource_id, theme)

	def getColorStateList(self, resource_id, theme=None):
		return self.getResources().getColorStateList(resource_id, theme)

	def getMainLooper(self):
		return _DesktopLooper.getMainLooper()

	def getPackageName(self):
		return "org.telegram.messenger"

	def getApplicationInfo(self):
		return SimpleNamespace(packageName=self.getPackageName(),
			dataDir=self.getFilesDir().getAbsolutePath()
			if callable(getattr(self, "getFilesDir", None)) else None)

	def registerReceiver(self, receiver, intent_filter, *_args):
		if receiver is None or not callable(getattr(receiver, "onReceive", None)) \
				and not callable(receiver):
			raise TypeError("Broadcast receiver must implement onReceive")
		if intent_filter is not None and not isinstance(intent_filter, _DesktopIntentFilter):
			raise TypeError("registerReceiver requires an IntentFilter")
		entry = (self, receiver, intent_filter)
		if entry not in self._receivers:
			self._receivers.append(entry)
		for intent in reversed(tuple(self._sticky_broadcasts.values())):
			if intent_filter is None or intent_filter.matches(intent):
				return intent.clone()
		return None

	def unregisterReceiver(self, receiver):
		removed = False
		for entry in list(self._receivers):
			if entry[0] is self and entry[1] is receiver:
				self._receivers.remove(entry)
				removed = True
		if not removed:
			raise ValueError("Broadcast receiver is not registered")

	def sendBroadcast(self, intent):
		if not isinstance(intent, _DesktopIntent):
			raise TypeError("sendBroadcast expects an Intent")
		for context, receiver, intent_filter in list(self._receivers):
			if intent_filter is not None and not intent_filter.matches(intent):
				continue
			callback = getattr(receiver, "onReceive", receiver)
			callback(context, intent)
		return None

	def sendStickyBroadcast(self, intent):
		if not isinstance(intent, _DesktopIntent):
			raise TypeError("sendStickyBroadcast expects an Intent")
		action = intent.getAction()
		if not action:
			raise ValueError("Sticky broadcast requires an action")
		self._sticky_broadcasts[action] = intent.clone()
		return self.sendBroadcast(intent)

	def removeStickyBroadcast(self, intent):
		if not isinstance(intent, _DesktopIntent):
			raise TypeError("removeStickyBroadcast expects an Intent")
		action = intent.getAction()
		if action:
			self._sticky_broadcasts.pop(action, None)

	def startService(self, intent):
		if not isinstance(intent, _DesktopIntent):
			raise TypeError("startService expects an Intent")
		key = intent.getComponent() or intent.getPackage() or intent.getAction()
		if not key:
			raise ValueError("startService requires an explicit component, package, or action")
		service = self._services.get(key)
		if service is None:
			service = _DesktopService()
			service.onCreate()
			self._services[key] = service
		service.onStartCommand(intent, 0, len(self._services))
		return key

	def stopService(self, intent):
		if not isinstance(intent, _DesktopIntent):
			raise TypeError("stopService expects an Intent")
		key = intent.getComponent() or intent.getPackage() or intent.getAction()
		service = self._services.pop(key, None)
		if service is None:
			return False
		service.onDestroy()
		return True

	def bindService(self, intent, connection, _flags=0):
		if not isinstance(intent, _DesktopIntent) or connection is None:
			raise TypeError("bindService expects an Intent and ServiceConnection")
		key = intent.getComponent() or intent.getPackage() or intent.getAction()
		if not key:
			raise ValueError("bindService requires an explicit component, package, or action")
		service = self._services.get(key)
		if service is None:
			service = _DesktopService(); service.onCreate(); self._services[key] = service
		callback = getattr(connection, "onServiceConnected", None)
		if callable(callback):
			callback(SimpleNamespace(packageName=str(key)), service.onBind(intent))
		return True

	def unbindService(self, connection):
		if connection is None:
			raise TypeError("unbindService expects a ServiceConnection")
		return None

	def startActivity(self, intent, options=None):
		if not callable(getattr(intent, "getAction", None)) \
				or not callable(getattr(intent, "getDataString", None)):
			raise TypeError("Context.startActivity expects an Intent")
		if options is not None and not isinstance(options, _AndroidBundle):
			raise TypeError("Context.startActivity options must be a Bundle or None")
		if intent.getAction() == _DesktopIntent.ACTION_CHOOSER:
			target = intent.getParcelableExtra(_DesktopIntent.EXTRA_INTENT)
			if not isinstance(target, _DesktopIntent):
				raise ValueError("ACTION_CHOOSER requires EXTRA_INTENT")
			return self.startActivity(target, options)
		if intent.getAction() == _DesktopIntent.ACTION_SEND_MULTIPLE:
			streams = intent.getParcelableArrayListExtra(_DesktopIntent.EXTRA_STREAM)
			if streams is None:
				clip_data = intent.getClipData()
				if clip_data is not None:
					streams = [clip_data.getItemAt(index).getUri()
						for index in range(clip_data.getItemCount())]
					streams = [stream for stream in streams if stream is not None]
			if not isinstance(streams, list) or not streams:
				raise ValueError("ACTION_SEND_MULTIPLE requires EXTRA_STREAM files")
			text = intent.getCharSequenceExtra(_DesktopIntent.EXTRA_TEXT)
			for stream in streams:
				child = _DesktopIntent(_DesktopIntent.ACTION_SEND)
				child.setType(intent.getType()).putExtra(
					_DesktopIntent.EXTRA_STREAM, stream)
				if isinstance(text, str):
					child.putExtra(_DesktopIntent.EXTRA_TEXT, text)
				self.startActivity(child, options)
			return None
		if intent.getAction() == _DesktopIntent.ACTION_SEND:
			text = intent.getCharSequenceExtra(_DesktopIntent.EXTRA_TEXT)
			from desktop_effects import emit_effect
			stream = intent.getParcelableExtra(_DesktopIntent.EXTRA_STREAM)
			clip_data = intent.getClipData()
			if stream is None and clip_data is not None \
					and clip_data.getItemCount() > 0:
				item = clip_data.getItemAt(0)
				stream = item.getUri()
				if stream is None and not isinstance(text, str):
					text = item.getText()
			if stream is not None:
				stream_url = str(stream)
				if stream_url.startswith("file://"):
					parsed_stream = urllib.parse.urlsplit(stream_url)
					if parsed_stream.netloc not in ("", "localhost"):
						raise ValueError(
							"ACTION_SEND EXTRA_STREAM must use a local file URI")
					stream_url = urllib.request.url2pathname(
						urllib.parse.unquote(parsed_stream.path))
				if not stream_url or not os.path.isabs(stream_url):
					raise ValueError(
						"ACTION_SEND EXTRA_STREAM must be an absolute local file")
				stream_path = os.path.normpath(stream_url)
				peer_context = get_peer_context()
				peer = peer_context.get("dialog_id")
				if isinstance(peer, int) and not isinstance(peer, bool) and peer:
					mime_type = intent.getType() or ""
					media_type = (
						"photo" if mime_type.startswith("image/") else
						"video" if mime_type.startswith("video/") else
						"audio" if mime_type.startswith("audio/") else
						"document")
					effect = {
						"type": "send_media",
						"peer": peer,
						"path": stream_path,
						"media_type": media_type,
						"caption": text if isinstance(text, str) else "",
					}
					account = peer_context.get("_ayu_account")
					if isinstance(account, int) and not isinstance(account, bool) and account >= 0:
						effect["account"] = account
					emit_effect(effect)
				else:
					effect = {
						"type": "open_file",
						"path": stream_path,
						"mime_type": intent.getType(),
						"subject": intent.getStringExtra(_DesktopIntent.EXTRA_SUBJECT),
					}
					emit_effect(effect)
			elif isinstance(text, str):
				emit_effect({"type": "clipboard", "text": text})
			if not isinstance(text, str) and stream is None:
				raise NotImplementedError(
					"ACTION_SEND requires EXTRA_TEXT or EXTRA_STREAM")
			return None
		if intent.getAction() == _DesktopIntent.ACTION_SENDTO:
			url = intent.getDataString()
			if not isinstance(url, str) or not url:
				raise ValueError("ACTION_SENDTO requires a URI")
			parsed = urllib.parse.urlsplit(url)
			if parsed.scheme.lower() not in {"mailto", "tg"} or not parsed.path:
				raise ValueError("ACTION_SENDTO URI must use mailto or tg")
			from desktop_effects import emit_effect
			emit_effect({"type": "open_url", "url": url})
			return None
		if intent.getAction() != _DesktopIntent.ACTION_VIEW:
			raise NotImplementedError(
				"Desktop Context.startActivity supports ACTION_VIEW, ACTION_SEND, and ACTION_SENDTO")
		url = intent.getDataString()
		if not isinstance(url, str) or not url or len(url) > 8192 \
				or any(ord(character) < 0x20 for character in url):
			raise ValueError("ACTION_VIEW requires a valid URL")
		try:
			parsed = urllib.parse.urlsplit(url)
		except ValueError as error:
			raise ValueError("ACTION_VIEW requires a valid URL") from error
		if parsed.scheme.lower() == "file":
			if parsed.netloc not in ("", "localhost"):
				raise ValueError("ACTION_VIEW file URI must be local")
			path = urllib.request.url2pathname(urllib.parse.unquote(parsed.path))
			if not path or not os.path.isabs(path) or not os.path.isfile(path):
				raise ValueError("ACTION_VIEW URL must use http, https, or tg")
			from desktop_effects import emit_effect
			emit_effect({"type": "open_file", "path": os.path.normpath(path)})
			return None
		if parsed.scheme.lower() not in {"http", "https", "tg"} \
				or not parsed.netloc:
			raise ValueError("ACTION_VIEW URL must use http, https, or tg")
		from desktop_effects import emit_effect
		emit_effect({"type": "open_url", "url": url})
		return None

	def getPackageManager(self): return _DesktopPackageManager()
	def getContentResolver(self): return self

	def openInputStream(self, uri):
		uri_text = uri.toString() if callable(getattr(uri, "toString", None)) else str(uri)
		parsed = urllib.parse.urlsplit(uri_text)
		if parsed.scheme.lower() != "file" or parsed.netloc not in ("", "localhost"):
			raise NotImplementedError(
				"Desktop ContentResolver supports local file URIs only")
		path = urllib.request.url2pathname(urllib.parse.unquote(parsed.path))
		if not path or not os.path.isfile(path):
			raise FileNotFoundError(path)
		return _DesktopFileInputStream(path)

	def openOutputStream(self, uri, mode="w"):
		uri_text = uri.toString() if callable(getattr(uri, "toString", None)) else str(uri)
		parsed = urllib.parse.urlsplit(uri_text)
		if parsed.scheme.lower() != "file" or parsed.netloc not in ("", "localhost"):
			raise NotImplementedError(
				"Desktop ContentResolver supports local file URIs only")
		path = urllib.request.url2pathname(urllib.parse.unquote(parsed.path))
		if not path or not os.path.isabs(path):
			raise ValueError("ContentResolver output URI must be an absolute file")
		if mode not in {"w", "wt", "wa"}:
			raise ValueError("Unsupported ContentResolver output mode")
		return _DesktopFileOutputStream(path, append=mode == "wa")

	def openFileDescriptor(self, uri, mode="r", _signal=None):
		uri_text = uri.toString() if callable(getattr(uri, "toString", None)) else str(uri)
		parsed = urllib.parse.urlsplit(uri_text)
		if parsed.scheme.lower() != "file" or parsed.netloc not in ("", "localhost"):
			raise NotImplementedError(
				"Desktop ContentResolver supports local file URIs only")
		path = urllib.request.url2pathname(urllib.parse.unquote(parsed.path))
		if not path or not os.path.isabs(path):
			raise ValueError("ContentResolver descriptor URI must be an absolute file")
		return _DesktopParcelFileDescriptor(path, mode)

	def getType(self, uri):
		uri_text = uri.toString() if callable(getattr(uri, "toString", None)) else str(uri)
		return mimetypes.guess_type(urllib.parse.urlsplit(uri_text).path, strict=False)[0]

	def delete(self, uri, _where=None, _args=None):
		uri_text = uri.toString() if callable(getattr(uri, "toString", None)) else str(uri)
		parsed = urllib.parse.urlsplit(uri_text)
		if parsed.scheme.lower() != "file" or parsed.netloc not in ("", "localhost"):
			raise NotImplementedError(
				"Desktop ContentResolver supports local file URIs only")
		path = urllib.request.url2pathname(urllib.parse.unquote(parsed.path))
		if not path or not os.path.isfile(path):
			return 0
		os.remove(path)
		return 1

	def query(self, uri, projection=None, _selection=None, _args=None, _sort=None):
		uri_text = uri.toString() if callable(getattr(uri, "toString", None)) else str(uri)
		parsed = urllib.parse.urlsplit(uri_text)
		if parsed.scheme.lower() != "file" or parsed.netloc not in ("", "localhost"):
			raise NotImplementedError(
				"Desktop ContentResolver supports local file URIs only")
		path = urllib.request.url2pathname(urllib.parse.unquote(parsed.path))
		if not path or not os.path.isfile(path):
			return None
		columns = list(projection or ("_display_name", "_size", "_mime_type"))
		values = {
			"_display_name": os.path.basename(path),
			"_size": os.path.getsize(path),
			"_mime_type": mimetypes.guess_type(path, strict=False)[0],
		}
		return _DesktopCursor(columns, [[values.get(column) for column in columns]])
	def checkSelfPermission(self, permission): return _DesktopPackageManager.checkPermission(permission, self.getPackageName())
	def checkCallingOrSelfPermission(self, permission): return self.checkSelfPermission(permission)

	def getTheme(self):
		return _DesktopTheme()

	def getSystemService(self, name):
		if not isinstance(name, str):
			name = self.getSystemServiceName(name)
			if name is None:
				return None
		if name == self.LAYOUT_INFLATER_SERVICE:
			return _DesktopLayoutInflater(self)
		if name == self.CLIPBOARD_SERVICE:
			return _DesktopClipboard.Manager()
		if name == self.NSD_SERVICE:
			return NsdManager.getInstance()
		if name == self.WINDOW_SERVICE:
			return _DesktopWindowManager()
		if name == self.INPUT_METHOD_SERVICE:
			return _DesktopInputMethodManager()
		if name == self.AUDIO_SERVICE:
			return _DesktopAudioManager()
		if name == self.NOTIFICATION_SERVICE:
			return _DesktopNotificationManager()
		if name == self.LOCATION_SERVICE:
			return _DesktopLocationManager()
		if name == self.VIBRATOR_SERVICE:
			return _DesktopVibrator()
		if name == self.POWER_SERVICE:
			return _DesktopPowerManager()
		if name == self.CONNECTIVITY_SERVICE:
			return _DesktopConnectivityManager()
		return None

	def getSystemServiceName(self, service_class):
		"""Return the Android service name for a class-based service lookup."""
		if service_class is None:
			raise TypeError("service_class cannot be None")
		import sys
		services = (
			("android.view", "LayoutInflater", self.LAYOUT_INFLATER_SERVICE),
			("android.content", "ClipboardManager", self.CLIPBOARD_SERVICE),
			("android.net.nsd", "NsdManager", self.NSD_SERVICE),
			("android.view", "WindowManager", self.WINDOW_SERVICE),
			("android.view.inputmethod", "InputMethodManager", self.INPUT_METHOD_SERVICE),
			("android.app", "NotificationManager", self.NOTIFICATION_SERVICE),
			("android.media", "AudioManager", self.AUDIO_SERVICE),
			("android.location", "LocationManager", self.LOCATION_SERVICE),
			("android.os", "Vibrator", self.VIBRATOR_SERVICE),
			("android.os", "PowerManager", self.POWER_SERVICE),
			("android.net", "ConnectivityManager", self.CONNECTIVITY_SERVICE),
		)
		for module_name, class_name, service_name in services:
			module = sys.modules.get(module_name)
			if module is not None and getattr(module, class_name, None) is service_class:
				return service_name
		return None

	def getSharedPreferences(self, name, mode=MODE_PRIVATE):
		if not isinstance(name, str) or not name or any(
			character in name for character in ("/", "\\", "\0")):
			raise ValueError("SharedPreferences name must be a non-empty filename")
		if isinstance(mode, bool) or not isinstance(mode, int) or mode < 0:
			raise ValueError("SharedPreferences mode must be a non-negative integer")
		from file_utils import get_plugins_dir
		return _DesktopSharedPreferences.get(os.path.join(
			get_plugins_dir(), "shared_prefs", name + ".json"))


class _DesktopApplicationContext(_AndroidContext):
	def getFilesDir(self):
		from file_utils import get_files_dir
		return _DesktopFile(get_files_dir())

	def getExternalFilesDir(self, name=None):
		if name is not None and (not isinstance(name, str) or os.path.isabs(name)
				or any(part in {"", ".", ".."} for part in name.replace("\\", "/").split("/"))):
			raise ValueError("External files directory name must be a relative path")
		from file_utils import get_files_dir
		path = os.path.join(get_files_dir(), "external", name or "")
		os.makedirs(path, exist_ok=True)
		return _DesktopFile(path)

	def getExternalFilesDirs(self, name=None):
		return [self.getExternalFilesDir(name)]

	def getCacheDir(self):
		return self._cache_path("android-cache")

	def getExternalCacheDir(self):
		return self._cache_path("android-external-cache")

	def getExternalCacheDirs(self):
		return [self.getExternalCacheDir()]

	def getNoBackupFilesDir(self):
		return self._cache_path("android-no-backup")

	def getDatabasePath(self, name):
		if not isinstance(name, str) or not name or os.path.isabs(name) \
				or any(part in {"", ".", ".."} for part in name.replace("\\", "/").split("/")):
			raise ValueError("Database name must be a relative filename")
		from file_utils import get_files_dir
		path = os.path.join(get_files_dir(), "databases", name)
		os.makedirs(os.path.dirname(path), exist_ok=True)
		return _DesktopFile(path)

	def getDir(self, name, mode=0):
		if not isinstance(name, str) or not name or os.path.isabs(name) \
				or any(part in {"", ".", ".."} for part in name.replace("\\", "/").split("/")):
			raise ValueError("Directory name must be a relative filename")
		from file_utils import get_files_dir
		path = os.path.join(get_files_dir(), "app", name)
		os.makedirs(path, exist_ok=True)
		return _DesktopFile(path)

	@staticmethod
	def _cache_path(name):
		from file_utils import get_cache_dir
		path = os.path.join(get_cache_dir(), name)
		os.makedirs(path, exist_ok=True)
		return _DesktopFile(path)


class NsdServiceInfo:
	"""Android DNS-SD service metadata shape used by plugin APIs."""
	def __init__(self):
		self._service_name = ""
		self._service_type = ""
		self._port = 0
		self._attributes = {}

	def setServiceName(self, value):
		if not isinstance(value, str):
			raise TypeError("service name must be a string")
		self._service_name = value

	def getServiceName(self):
		return self._service_name

	def setServiceType(self, value):
		if not isinstance(value, str):
			raise TypeError("service type must be a string")
		self._service_type = value

	def getServiceType(self):
		return self._service_type

	def setPort(self, value):
		if isinstance(value, bool) or not isinstance(value, int) \
				or not 1 <= value <= 65535:
			raise ValueError("service port must be in range 1..65535")
		self._port = value

	def getPort(self):
		return self._port

	def setAttribute(self, key, value):
		if not isinstance(key, str) or not key or "=" in key:
			raise ValueError("service attribute key must be non-empty and contain no '='")
		if isinstance(value, str):
			value = value.encode("utf-8")
		elif isinstance(value, (bytes, bytearray)):
			value = bytes(value)
		else:
			raise TypeError("service attribute value must be a string or bytes")
		encoded_key = key.encode("utf-8")
		if len(encoded_key) + len(value) + 1 > 255:
			raise ValueError("service attribute exceeds the DNS-SD TXT limit")
		self._attributes[key] = value

	def getAttributes(self):
		return dict(self._attributes)


class NsdManager:
	PROTOCOL_DNS_SD = 1
	FAILURE_INTERNAL_ERROR = 0
	FAILURE_ALREADY_ACTIVE = 3
	FAILURE_MAX_LIMIT = 4
	_FAILURE_BAD_PARAMETERS = 2
	_default_instance = None
	_default_lock = threading.Lock()

	def __init__(self, backend_factory=WindowsDnsSd):
		self._backend_factory = backend_factory
		self._backend = None
		self._registrations = {}
		self._lock = threading.RLock()

	@classmethod
	def getInstance(cls):
		with cls._default_lock:
			if cls._default_instance is None:
				cls._default_instance = cls()
			return cls._default_instance

	def registerService(self, service_info, protocol_type, listener):
		if listener is None:
			raise TypeError("registration listener is required")
		if protocol_type != self.PROTOCOL_DNS_SD:
			raise ValueError("only DNS-SD service registration is supported")
		try:
			self._validate_service_info(service_info)
		except (AttributeError, TypeError, ValueError):
			self._notify(listener, "onRegistrationFailed", service_info,
				self._FAILURE_BAD_PARAMETERS)
			return
		with self._lock:
			if id(listener) in self._registrations:
				self._notify(listener, "onRegistrationFailed", service_info,
					self.FAILURE_ALREADY_ACTIVE)
				return
			try:
				if self._backend is None:
					self._backend = self._backend_factory()
				from extera_utils.lifecycle import capture_scope
				scope = capture_scope()
				registration = {
					"info": service_info,
					"listener": listener,
					"callback_listener": _ScopedNsdListener(listener),
				}
				self._registrations[id(listener)] = registration
				if scope is not None:
					def unregister_on_unload():
						with self._lock:
							if self._registrations.get(id(listener)) is registration:
								self.unregisterService(listener)
					registration["cleanup"] = scope.register_cleanup(
						unregister_on_unload)
				registration["native"] = self._backend.register(service_info,
					lambda status: self._registration_complete(registration, status))
			except Exception:
				self._registrations.pop(id(listener), None)
				self._notify(listener, "onRegistrationFailed", service_info,
					self.FAILURE_INTERNAL_ERROR)

	def unregisterService(self, listener):
		if listener is None:
			raise TypeError("registration listener is required")
		with self._lock:
			registration = self._registrations.get(id(listener))
			if registration is None:
				self._notify(listener, "onUnregistrationFailed", None,
					self.FAILURE_MAX_LIMIT)
				return
			registration["unregistering"] = True
			try:
				self._backend.unregister(registration,
					lambda status: self._unregistration_complete(registration, status))
			except Exception:
				registration.pop("unregistering", None)
				self._notify(listener, "onUnregistrationFailed",
					registration["info"], self.FAILURE_INTERNAL_ERROR)

	@staticmethod
	def _validate_service_info(service_info):
		name = service_info.getServiceName()
		service_type = service_info.getServiceType()
		port = service_info.getPort()
		if not isinstance(name, str) or not name.strip() or len(name.encode("utf-8")) > 63:
			raise ValueError("invalid DNS-SD service name")
		if not isinstance(service_type, str) or not re.fullmatch(
			r"_[A-Za-z0-9-]+\._(?:tcp|udp)\.?", service_type):
			raise ValueError("service type must look like '_service._tcp'")
		if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
			raise ValueError("service port must be in range 1..65535")
		for key, value in service_info.getAttributes().items():
			if not isinstance(key, str) or not isinstance(value, bytes):
				raise ValueError("invalid DNS-SD TXT record")
			value.decode("utf-8")

	def _registration_complete(self, registration, status):
		with self._lock:
			listener = registration["listener"]
			if registration.get("unregistering"):
				return
			if status:
				self._registrations.pop(id(listener), None)
			self._notify(registration["callback_listener"], "onServiceRegistered" if not status
				else "onRegistrationFailed", registration["info"], status)

	def _unregistration_complete(self, registration, status):
		with self._lock:
			listener = registration["listener"]
			if not status:
				self._registrations.pop(id(listener), None)
			self._notify(registration["callback_listener"], "onServiceUnregistered" if not status
				else "onUnregistrationFailed", registration["info"], status)
			if status:
				registration.pop("unregistering", None)

	@staticmethod
	def _notify(listener, method, service_info, error_code):
		callback = getattr(listener, method, None)
		if callable(callback):
			callback(service_info, error_code) if method.endswith("Failed") else callback(service_info)

	class RegistrationListener:
		pass

	class DiscoveryListener:
		pass

	class ResolveListener:
		pass


class _ScopedNsdListener:
	"""Keep asynchronous native callbacks inside their plugin lifecycle."""

	def __init__(self, listener):
		from extera_utils.lifecycle import bind
		self._listener = listener
		self._callbacks = {}
		for method in ("onServiceRegistered", "onRegistrationFailed",
				"onServiceUnregistered", "onUnregistrationFailed"):
			callback = getattr(listener, method, None)
			if callable(callback):
				self._callbacks[method] = bind(callback)

	def __getattr__(self, name):
		if name in self._callbacks:
			return self._callbacks[name]
		return getattr(self._listener, name)


class _AndroidColor:
	BLACK = 0xFF000000
	DKGRAY = 0xFF444444
	GRAY = 0xFF888888
	LTGRAY = 0xFFCCCCCC
	WHITE = 0xFFFFFFFF
	RED = 0xFFFF0000
	GREEN = 0xFF00FF00
	BLUE = 0xFF0000FF
	YELLOW = 0xFFFFFF00
	CYAN = 0xFF00FFFF
	MAGENTA = 0xFFFF00FF
	TRANSPARENT = 0x00000000

	@staticmethod
	def parseColor(value):
		if not isinstance(value, str):
			raise TypeError("color must be a string")
		text = value.strip()
		if text.startswith("#"):
			digits = text[1:]
			if len(digits) == 3:
				digits = "FF" + "".join(char * 2 for char in digits)
			elif len(digits) == 4:
				digits = "".join(char * 2 for char in digits)
			elif len(digits) == 6:
				digits = "FF" + digits
			elif len(digits) != 8:
				raise ValueError("Unknown color")
			try:
				return int(digits, 16)
			except ValueError as error:
				raise ValueError("Unknown color") from error
		colors = {"black": _AndroidColor.BLACK, "darkgray": _AndroidColor.DKGRAY,
			"gray": _AndroidColor.GRAY, "lightgray": _AndroidColor.LTGRAY,
			"white": _AndroidColor.WHITE, "red": _AndroidColor.RED,
			"green": _AndroidColor.GREEN, "blue": _AndroidColor.BLUE,
			"yellow": _AndroidColor.YELLOW, "cyan": _AndroidColor.CYAN,
			"magenta": _AndroidColor.MAGENTA, "transparent": _AndroidColor.TRANSPARENT}
		try:
			return colors[text.lower()]
		except KeyError as error:
			raise ValueError("Unknown color") from error


class _AndroidPorterDuff:
	class Mode:
		CLEAR = 0
		SRC = 1
		DST = 2
		SRC_OVER = 3
		DST_OVER = 4
		SRC_IN = 5
		DST_IN = 6
		SRC_OUT = 7
		DST_OUT = 8
		SRC_ATOP = 9
		DST_ATOP = 10
		XOR = 11
		DARKEN = 12
		LIGHTEN = 13
		MULTIPLY = 14
		SCREEN = 15
		ADD = 16
		OVERLAY = 17


class _AndroidShader:
	class TileMode:
		CLAMP = 0
		REPEAT = 1
		MIRROR = 2


class _AndroidLinearGradient(_AndroidShader):
	def __init__(self, x0, y0, x1, y1, colors, positions=None, tile_mode=None):
		self.bounds = (float(x0), float(y0), float(x1), float(y1))
		self.colors = list(colors) if isinstance(colors, (list, tuple)) else [colors]
		self.positions = positions
		self.tile_mode = tile_mode


class _AndroidDashPathEffect:
	def __init__(self, intervals, phase=0):
		self.intervals = list(intervals) if isinstance(intervals, (list, tuple)) else [intervals]
		self.phase = float(phase)


class _AndroidPorterDuffColorFilter:
	def __init__(self, color, mode):
		self.color = int(color)
		self.mode = mode


class _AndroidDrawable:
	class Drawable:
		@classmethod
		def getClass(cls):
			return _JavaClassReflection(cls)

		def __init__(self):
			self._bounds = _AndroidRect(); self._alpha = 255
			self._tint = None; self._color_filter = None
		def setBounds(self, *args): self._bounds.set(*args)
		def getBounds(self): return self._bounds
		def setAlpha(self, alpha): self._alpha = int(alpha)
		def getAlpha(self): return self._alpha
		def setTint(self, color): self._tint = int(color) & 0xFFFFFFFF
		def getTint(self): return self._tint
		def setColorFilter(self, color_filter): self._color_filter = color_filter
		def getColorFilter(self): return self._color_filter
		def draw(self, canvas): return None

	class ColorDrawable(Drawable):
		def __init__(self, color=0): super().__init__(); self._color = int(color)
		def setColor(self, color): self._color = int(color)
		def getColor(self): return self._color
		def draw(self, canvas):
			return canvas.drawColor(self._color)

	class BitmapDrawable(Drawable):
		def __init__(self, _resources=None, bitmap=None): super().__init__(); self._bitmap = bitmap
		def getBitmap(self): return self._bitmap
		def draw(self, canvas): return canvas.drawBitmap(self._bitmap, self._bounds, None)

	class InsetDrawable(Drawable):
		def __init__(self, drawable=None, *insets):
			super().__init__()
			self.drawable = drawable
			if len(insets) == 1:
				insets = (insets[0],) * 4
			if len(insets) not in (0, 4):
				raise TypeError("InsetDrawable expects one or four inset values")
			self.insets = tuple(int(value) for value in insets) if insets else (0, 0, 0, 0)
		def getDrawable(self): return self.drawable

	class StateListDrawable(Drawable):
		def __init__(self):
			super().__init__()
			self.states = []
		def addState(self, state_set, drawable):
			if drawable is None:
				raise TypeError("state drawable must not be None")
			self.states.append((tuple(int(state) for state in state_set), drawable))
		def getStateCount(self): return len(self.states)
		def getStateDrawable(self, index): return self.states[int(index)][1]
		def getStateSet(self, index): return self.states[int(index)][0]

	class GradientDrawable:
		RECTANGLE = 0
		OVAL = 1
		LINE = 2
		RING = 3
		Orientation = type("Orientation", (), {
			"TOP_BOTTOM": 0, "TR_BL": 1, "RIGHT_LEFT": 2,
			"BR_TL": 3, "BOTTOM_TOP": 4, "BL_TR": 5,
			"LEFT_RIGHT": 6, "TL_BR": 7})

		def __init__(self, orientation=None, colors=None):
			self.shape = self.RECTANGLE
			self.color = None
			self.colors = None
			self.orientation = None
			self.stroke = None
			self.corner_radii = None
			self.corner_radius = 0
			if orientation is not None or colors is not None:
				self.setOrientation(orientation)
				self.setColors(colors)

		def setShape(self, shape):
			self.shape = int(shape)

		def setColor(self, color):
			self.color = int(color) & 0xFFFFFFFF
			self.colors = None

		def setColors(self, colors):
			if colors is None:
				self.colors = None
				return
			values = tuple(int(color) & 0xFFFFFFFF for color in colors)
			if len(values) < 2:
				raise ValueError("a gradient needs at least two colors")
			self.colors = values
			self.color = None

		def setOrientation(self, orientation):
			if orientation not in range(8):
				raise ValueError("unknown GradientDrawable orientation")
			self.orientation = int(orientation)

		def setStroke(self, width, color):
			self.stroke = (int(width), int(color) & 0xFFFFFFFF)

		def setCornerRadius(self, radius):
			self.corner_radius = float(radius)

		def setCornerRadii(self, radii):
			if len(radii) != 8:
				raise ValueError("corner radii must contain eight values")
			self.corner_radii = tuple(float(value) for value in radii)

	class RippleDrawable:
		def __init__(self, color, content, mask=None):
			self.color = color
			self.content = content
			self.mask = mask

	class PaintDrawable:
		def __init__(self, color=0):
			self.color = int(color) & 0xFFFFFFFF
			self.intrinsic_width = -1
			self.intrinsic_height = -1

		def setIntrinsicWidth(self, width):
			self.intrinsic_width = int(width)

		def setIntrinsicHeight(self, height):
			self.intrinsic_height = int(height)

	class LayerDrawable:
		def __init__(self, layers):
			self.layers = list(layers)
			if any(layer is None for layer in self.layers):
				raise TypeError("LayerDrawable layers cannot be None")
			self.insets = {}
			self.heights = {}
			self.widths = {}
			self.gravities = {}

		def _index(self, index):
			if isinstance(index, bool) or not isinstance(index, int):
				raise TypeError("layer index must be an integer")
			if not 0 <= index < len(self.layers):
				raise IndexError("LayerDrawable index out of range")
			return index

		def setLayerInset(self, index, left, top, right, bottom):
			index = self._index(index)
			self.insets[index] = [int(value) for value in
				(left, top, right, bottom)]

		def setLayerHeight(self, index, height):
			self.heights[self._index(index)] = int(height)

		def setLayerWidth(self, index, width):
			self.widths[self._index(index)] = int(width)

		def setLayerGravity(self, index, gravity):
			self.gravities[self._index(index)] = int(gravity)

		def getNumberOfLayers(self):
			return len(self.layers)

		def getDrawable(self, index):
			return self.layers[self._index(index)]


class _AndroidSpannableString(str):
	SPAN_EXCLUSIVE_EXCLUSIVE = 0x21

	def __new__(cls, value=""):
		instance = super().__new__(cls, str(value))
		instance.spans = []
		return instance

	def toString(self):
		return str(self)

	def setSpan(self, span, start, end, flags):
		if not 0 <= start <= end <= len(self):
			raise IndexError("span range is outside text")
		self.spans.append((span, int(start), int(end), int(flags)))

	def removeSpan(self, span):
		self.spans = [entry for entry in self.spans if entry[0] is not span]

	def getSpans(self, start, end, span_type):
		return [span for span, span_start, span_end, _flags in self.spans
			if span_start < end and span_end > start and isinstance(span, span_type)]

	def getSpanStart(self, span):
		return next((start for item, start, _end, _flags in self.spans
			if item is span), -1)

	def getSpanEnd(self, span):
		return next((end for item, _start, end, _flags in self.spans
			if item is span), -1)

class _AndroidSpannableStringBuilder:
	SPAN_EXCLUSIVE_EXCLUSIVE = 0x21

	def __init__(self, value=""):
		self._text = str(value)
		self.spans = []

	def __str__(self):
		return self._text

	def __repr__(self):
		return repr(self._text)

	def __len__(self):
		return len(self._text)

	def __getitem__(self, index):
		return self._text[index]

	def toString(self):
		return self._text

	def append(self, value):
		self._text += str(value)
		return self

	def setSpan(self, span, start, end, flags):
		if not 0 <= start <= end <= len(self._text):
			raise IndexError("span range is outside text")
		self.spans.append((span, int(start), int(end), int(flags)))

	def getSpans(self, start, end, span_type):
		return [span for span, span_start, span_end, _flags in self.spans
			if span_start < end and span_end > start and isinstance(span, span_type)]

	def getSpanStart(self, span):
		return next((start for item, start, _end, _flags in self.spans
			if item is span), -1)

	def getSpanEnd(self, span):
		return next((end for item, _start, end, _flags in self.spans
			if item is span), -1)


class _AndroidTextUtils:
	class TruncateAt:
		START = "start"
		MIDDLE = "middle"
		END = "end"
		MARQUEE = "marquee"

	@staticmethod
	def isEmpty(value):
		return value is None or len(value) == 0

	@staticmethod
	def equals(left, right):
		return left == right

	@staticmethod
	def join(delimiter, tokens):
		return str(delimiter).join(str(item) for item in tokens)

	@staticmethod
	def concat(*parts):
		return "".join(str(part) for part in parts)

	@staticmethod
	def getTrimmedLength(value):
		return 0 if value is None else len(str(value).strip())

	@staticmethod
	def isDigitsOnly(value):
		return bool(value) and all(str(character).isdigit() for character in value)

	@staticmethod
	def getChars(text, start, end, destination, destination_start):
		value = str(text)
		if not 0 <= start <= end <= len(value):
			raise IndexError("TextUtils range is outside text")
		for offset, character in enumerate(value[start:end]):
			destination[destination_start + offset] = character

	@staticmethod
	def substring(text, start, end=None):
		value = str(text)
		return value[start:] if end is None else value[start:end]


class _AndroidInputFilter:
	class LengthFilter:
		def __init__(self, maximum): self.maximum = max(0, int(maximum))
		def filter(self, source, start, end, dest, dstart, dend):
			available = self.maximum - (len(str(dest)) - (int(dend) - int(dstart)))
			if available <= 0:
				return ""
			value = str(source)[int(start):int(end)]
			return None if len(value) <= available else value[:available]


class _AndroidTextLayout:
	BREAK_STRATEGY_SIMPLE = 0
	BREAK_STRATEGY_HIGH_QUALITY = 1
	BREAK_STRATEGY_BALANCED = 2


class _AndroidTextStyle:
	class RelativeSizeSpan:
		def __init__(self, proportion):
			self.size = float(proportion)

		def getSizeChange(self):
			return self.size

	class StrikethroughSpan:
		pass

	class UnderlineSpan:
		pass

	class ForegroundColorSpan:
		def __init__(self, color):
			self.color = int(color) & 0xFFFFFFFF

		def getForegroundColor(self):
			return self.color

	class URLSpan:
		def __init__(self, url):
			self.url = str(url)

		def getURL(self):
			return self.url

	class StyleSpan:
		def __init__(self, style):
			self.style = int(style)

		def getStyle(self):
			return self.style


class _AndroidMovementMethod:
	_instance = None

	@classmethod
	def getInstance(cls):
		if cls._instance is None:
			cls._instance = cls()
		return cls._instance


class _AndroidMotionEvent:
	ACTION_DOWN = 0
	ACTION_UP = 1
	ACTION_MOVE = 2
	ACTION_CANCEL = 3
	ACTION_MASK = 0xFF

	def __init__(self, action=ACTION_DOWN, x=0.0, y=0.0,
			raw_x=None, raw_y=None, event_time=0, down_time=0,
			button_state=0):
		self.action = int(action)
		self.x = float(x)
		self.y = float(y)
		self.raw_x = float(self.x if raw_x is None else raw_x)
		self.raw_y = float(self.y if raw_y is None else raw_y)
		self.event_time = int(event_time)
		self.down_time = int(down_time)
		self.button_state = int(button_state)

	def getAction(self):
		return self.action

	def getActionMasked(self):
		return self.action & self.ACTION_MASK

	def getX(self, pointer_index=0):
		return self.x

	def getY(self, pointer_index=0):
		return self.y

	def getRawX(self, pointer_index=0):
		return self.raw_x

	def getRawY(self, pointer_index=0):
		return self.raw_y

	def getEventTime(self):
		return self.event_time

	def getDownTime(self):
		return self.down_time

	def getPointerCount(self):
		return 1

	def getPointerId(self, pointer_index=0):
		return 0

	def getPressure(self, pointer_index=0):
		return 1.0

	def getSize(self, pointer_index=0):
		return 1.0

	def getButtonState(self):
		return self.button_state


class _AndroidVelocityTracker:
	"""Single-pointer velocity estimation for Android-style touch handlers."""

	_HISTORY_MS = 100
	_MAX_SAMPLES = 20

	def __init__(self):
		self._samples = []
		self._x_velocity = 0.0
		self._y_velocity = 0.0
		self._recycled = False

	@classmethod
	def obtain(cls):
		return cls()

	def _ensure_active(self):
		if self._recycled:
			raise RuntimeError("VelocityTracker has been recycled")

	def addMovement(self, event):
		self._ensure_active()
		if not callable(getattr(event, "getEventTime", None)):
			raise TypeError("addMovement expects an Android MotionEvent")
		sample = (float(event.getEventTime()), float(event.getX()),
			float(event.getY()))
		if self._samples and sample[0] < self._samples[-1][0]:
			self._samples.clear()
		self._samples.append(sample)
		cutoff = sample[0] - self._HISTORY_MS
		self._samples = [item for item in self._samples if item[0] >= cutoff]
		if len(self._samples) > self._MAX_SAMPLES:
			self._samples = self._samples[-self._MAX_SAMPLES:]
		self._x_velocity = self._y_velocity = 0.0
		return True

	@staticmethod
	def _slope(samples, axis):
		if len(samples) < 2:
			return 0.0
		mean_time = sum(item[0] for item in samples) / len(samples)
		mean_value = sum(item[axis] for item in samples) / len(samples)
		variance = sum((item[0] - mean_time) ** 2 for item in samples)
		if variance <= 0.0:
			return 0.0
		covariance = sum((item[0] - mean_time) * (item[axis] - mean_value)
			for item in samples)
		return covariance / variance

	def computeCurrentVelocity(self, units, max_velocity=None):
		self._ensure_active()
		if isinstance(units, bool) or not isinstance(units, (int, float)):
			raise TypeError("velocity units must be numeric")
		units = float(units)
		if not math.isfinite(units) or units < 0:
			raise ValueError("velocity units must be finite and non-negative")
		limit = None if max_velocity is None else float(max_velocity)
		if limit is not None and (not math.isfinite(limit) or limit < 0):
			raise ValueError("maximum velocity must be finite and non-negative")
		self._x_velocity = self._slope(self._samples, 1) * units
		self._y_velocity = self._slope(self._samples, 2) * units
		if limit is not None:
			self._x_velocity = max(-limit, min(limit, self._x_velocity))
			self._y_velocity = max(-limit, min(limit, self._y_velocity))

	def getXVelocity(self, pointer_id=0):
		self._ensure_active()
		return self._x_velocity if pointer_id == 0 else 0.0

	def getYVelocity(self, pointer_id=0):
		self._ensure_active()
		return self._y_velocity if pointer_id == 0 else 0.0

	def clear(self):
		self._ensure_active()
		self._samples.clear()
		self._x_velocity = self._y_velocity = 0.0

	def recycle(self):
		self._samples.clear()
		self._x_velocity = self._y_velocity = 0.0
		self._recycled = True


class _AndroidHapticFeedbackConstants:
	VIRTUAL_KEY = 1
	KEYBOARD_TAP = 3
	KEYBOARD_PRESS = 3
	KEYBOARD_RELEASE = 4
	LONG_PRESS = 0
	CONTEXT_CLICK = 6
	CLOCK_TICK = 4
	SAFE_MODE_ENABLED = 10000


class _AndroidKeyEvent:
	ACTION_DOWN = 0
	ACTION_UP = 1
	ACTION_MULTIPLE = 2
	KEYCODE_UNKNOWN = 0
	KEYCODE_HOME = 3
	KEYCODE_BACK = 4
	KEYCODE_CALL = 5
	KEYCODE_ENDCALL = 6
	KEYCODE_0 = 7
	KEYCODE_1 = 8
	KEYCODE_2 = 9
	KEYCODE_3 = 10
	KEYCODE_4 = 11
	KEYCODE_5 = 12
	KEYCODE_6 = 13
	KEYCODE_7 = 14
	KEYCODE_8 = 15
	KEYCODE_9 = 16
	KEYCODE_STAR = 17
	KEYCODE_POUND = 18
	KEYCODE_DPAD_UP = 19
	KEYCODE_DPAD_DOWN = 20
	KEYCODE_DPAD_LEFT = 21
	KEYCODE_DPAD_RIGHT = 22
	KEYCODE_DPAD_CENTER = 23
	KEYCODE_VOLUME_UP = 24
	KEYCODE_VOLUME_DOWN = 25
	KEYCODE_POWER = 26
	KEYCODE_CAMERA = 27
	KEYCODE_CLEAR = 28
	KEYCODE_A = 29
	KEYCODE_B = 30
	KEYCODE_C = 31
	KEYCODE_D = 32
	KEYCODE_E = 33
	KEYCODE_F = 34
	KEYCODE_G = 35
	KEYCODE_H = 36
	KEYCODE_I = 37
	KEYCODE_J = 38
	KEYCODE_K = 39
	KEYCODE_L = 40
	KEYCODE_M = 41
	KEYCODE_N = 42
	KEYCODE_O = 43
	KEYCODE_P = 44
	KEYCODE_Q = 45
	KEYCODE_R = 46
	KEYCODE_S = 47
	KEYCODE_T = 48
	KEYCODE_U = 49
	KEYCODE_V = 50
	KEYCODE_W = 51
	KEYCODE_X = 52
	KEYCODE_Y = 53
	KEYCODE_Z = 54
	KEYCODE_COMMA = 55
	KEYCODE_PERIOD = 56
	KEYCODE_ALT_LEFT = 57
	KEYCODE_ALT_RIGHT = 58
	KEYCODE_SHIFT_LEFT = 59
	KEYCODE_SHIFT_RIGHT = 60
	KEYCODE_TAB = 61
	KEYCODE_SPACE = 62
	KEYCODE_SYM = 63
	KEYCODE_EXPLORER = 64
	KEYCODE_ENVELOPE = 65
	KEYCODE_ENTER = 66
	KEYCODE_DEL = 67
	KEYCODE_GRAVE = 68
	KEYCODE_MINUS = 69
	KEYCODE_EQUALS = 70
	KEYCODE_LEFT_BRACKET = 71
	KEYCODE_RIGHT_BRACKET = 72
	KEYCODE_BACKSLASH = 73
	KEYCODE_SEMICOLON = 74
	KEYCODE_APOSTROPHE = 75
	KEYCODE_SLASH = 76
	KEYCODE_AT = 77
	KEYCODE_NUM = 78
	KEYCODE_HEADSETHOOK = 79
	KEYCODE_FOCUS = 80
	KEYCODE_PLUS = 81
	KEYCODE_MENU = 82
	KEYCODE_NOTIFICATION = 83
	KEYCODE_SEARCH = 84
	KEYCODE_MEDIA_PLAY_PAUSE = 85
	KEYCODE_MEDIA_STOP = 86
	KEYCODE_MEDIA_NEXT = 87
	KEYCODE_MEDIA_PREVIOUS = 88
	KEYCODE_MEDIA_REWIND = 89
	KEYCODE_MEDIA_FAST_FORWARD = 90
	KEYCODE_MUTE = 91
	KEYCODE_PAGE_UP = 92
	KEYCODE_PAGE_DOWN = 93
	KEYCODE_PICTSYMBOLS = 94
	KEYCODE_SWITCH_CHARSET = 95
	KEYCODE_BUTTON_A = 96
	KEYCODE_BUTTON_B = 97
	KEYCODE_BUTTON_C = 98
	KEYCODE_BUTTON_X = 99
	KEYCODE_BUTTON_Y = 100
	KEYCODE_BUTTON_Z = 101
	KEYCODE_BUTTON_L1 = 102
	KEYCODE_BUTTON_R1 = 103
	KEYCODE_BUTTON_L2 = 104
	KEYCODE_BUTTON_R2 = 105
	KEYCODE_BUTTON_THUMBL = 106
	KEYCODE_BUTTON_THUMBR = 107
	KEYCODE_BUTTON_START = 108
	KEYCODE_BUTTON_SELECT = 109
	KEYCODE_BUTTON_MODE = 110
	KEYCODE_ESCAPE = 111
	KEYCODE_FORWARD_DEL = 112
	KEYCODE_CTRL_LEFT = 113
	KEYCODE_CTRL_RIGHT = 114
	KEYCODE_CAPS_LOCK = 115
	KEYCODE_SCROLL_LOCK = 116
	KEYCODE_META_LEFT = 117
	KEYCODE_META_RIGHT = 118
	KEYCODE_FUNCTION = 119
	KEYCODE_SYSRQ = 120
	KEYCODE_BREAK = 121
	KEYCODE_MOVE_HOME = 122
	KEYCODE_MOVE_END = 123
	KEYCODE_INSERT = 124
	KEYCODE_FORWARD = 125
	KEYCODE_MEDIA_PLAY = 126
	KEYCODE_MEDIA_PAUSE = 127
	KEYCODE_MEDIA_CLOSE = 128
	KEYCODE_MEDIA_EJECT = 129
	KEYCODE_MEDIA_RECORD = 130
	KEYCODE_F1 = 131
	KEYCODE_F2 = 132
	KEYCODE_F3 = 133
	KEYCODE_F4 = 134
	KEYCODE_F5 = 135
	KEYCODE_F6 = 136
	KEYCODE_F7 = 137
	KEYCODE_F8 = 138
	KEYCODE_F9 = 139
	KEYCODE_F10 = 140
	KEYCODE_F11 = 141
	KEYCODE_F12 = 142
	KEYCODE_NUM_LOCK = 143
	KEYCODE_NUMPAD_0 = 144
	KEYCODE_NUMPAD_1 = 145
	KEYCODE_NUMPAD_2 = 146
	KEYCODE_NUMPAD_3 = 147
	KEYCODE_NUMPAD_4 = 148
	KEYCODE_NUMPAD_5 = 149
	KEYCODE_NUMPAD_6 = 150
	KEYCODE_NUMPAD_7 = 151
	KEYCODE_NUMPAD_8 = 152
	KEYCODE_NUMPAD_9 = 153
	KEYCODE_NUMPAD_DIVIDE = 154
	KEYCODE_NUMPAD_MULTIPLY = 155
	KEYCODE_NUMPAD_SUBTRACT = 156
	KEYCODE_NUMPAD_ADD = 157
	KEYCODE_NUMPAD_DOT = 158
	KEYCODE_NUMPAD_COMMA = 159
	KEYCODE_NUMPAD_ENTER = 160
	KEYCODE_NUMPAD_EQUALS = 161
	KEYCODE_NUMPAD_LEFT_PAREN = 162
	KEYCODE_NUMPAD_RIGHT_PAREN = 163
	KEYCODE_VOLUME_MUTE = 164
	KEYCODE_INFO = 165
	KEYCODE_CHANNEL_UP = 166
	KEYCODE_CHANNEL_DOWN = 167
	KEYCODE_ZOOM_IN = 168
	KEYCODE_ZOOM_OUT = 169
	KEYCODE_TV = 170
	KEYCODE_WINDOW = 171
	KEYCODE_GUIDE = 172
	KEYCODE_DVR = 173
	KEYCODE_BOOKMARK = 174
	KEYCODE_CAPTIONS = 175
	KEYCODE_SETTINGS = 176
	KEYCODE_TV_POWER = 177
	KEYCODE_TV_INPUT = 178
	KEYCODE_STB_POWER = 179
	KEYCODE_STB_INPUT = 180
	KEYCODE_AVR_POWER = 181
	KEYCODE_AVR_INPUT = 182
	KEYCODE_PROG_RED = 183
	KEYCODE_PROG_GREEN = 184
	KEYCODE_PROG_YELLOW = 185
	KEYCODE_PROG_BLUE = 186
	KEYCODE_APP_SWITCH = 187
	KEYCODE_BUTTON_1 = 188
	KEYCODE_BUTTON_2 = 189
	KEYCODE_BUTTON_3 = 190
	KEYCODE_BUTTON_4 = 191
	KEYCODE_BUTTON_5 = 192
	KEYCODE_BUTTON_6 = 193
	KEYCODE_BUTTON_7 = 194
	KEYCODE_BUTTON_8 = 195
	KEYCODE_BUTTON_9 = 196
	KEYCODE_BUTTON_10 = 197
	KEYCODE_BUTTON_11 = 198
	KEYCODE_BUTTON_12 = 199
	KEYCODE_BUTTON_13 = 200
	KEYCODE_BUTTON_14 = 201
	KEYCODE_BUTTON_15 = 202
	KEYCODE_BUTTON_16 = 203
	KEYCODE_LANGUAGE_SWITCH = 204
	KEYCODE_MANNER_MODE = 205
	KEYCODE_3D_MODE = 206
	KEYCODE_CONTACTS = 207
	KEYCODE_CALENDAR = 208
	KEYCODE_MUSIC = 209
	KEYCODE_CALCULATOR = 210
	KEYCODE_ZENKAKU_HANKAKU = 211
	KEYCODE_EISU = 212
	KEYCODE_MUHENKAN = 213
	KEYCODE_HENKAN = 214
	KEYCODE_KATAKANA_HIRAGANA = 215
	KEYCODE_YEN = 216
	KEYCODE_RO = 217
	KEYCODE_KANA = 218
	KEYCODE_ASSIST = 219
	KEYCODE_BRIGHTNESS_DOWN = 220
	KEYCODE_BRIGHTNESS_UP = 221
	KEYCODE_MEDIA_AUDIO_TRACK = 222
	KEYCODE_SLEEP = 223
	KEYCODE_WAKEUP = 224
	KEYCODE_PAIRING = 225
	KEYCODE_MEDIA_TOP_MENU = 226
	KEYCODE_11 = 227
	KEYCODE_12 = 228
	KEYCODE_LAST_CHANNEL = 229
	KEYCODE_TV_DATA_SERVICE = 230
	KEYCODE_VOICE_ASSIST = 231
	KEYCODE_TV_RADIO_SERVICE = 232
	KEYCODE_TV_TELETEXT = 233
	KEYCODE_TV_NUMBER_ENTRY = 234
	KEYCODE_TV_TERRESTRIAL_ANALOG = 235
	KEYCODE_TV_TERRESTRIAL_DIGITAL = 236
	KEYCODE_TV_SATELLITE = 237
	KEYCODE_TV_SATELLITE_BS = 238
	KEYCODE_TV_SATELLITE_CS = 239
	KEYCODE_TV_SATELLITE_SERVICE = 240
	KEYCODE_TV_NETWORK = 241
	KEYCODE_TV_ANTENNA_CABLE = 242
	KEYCODE_TV_INPUT_HDMI_1 = 243
	KEYCODE_TV_INPUT_HDMI_2 = 244
	KEYCODE_TV_INPUT_HDMI_3 = 245
	KEYCODE_TV_INPUT_HDMI_4 = 246
	KEYCODE_TV_INPUT_COMPOSITE_1 = 247
	KEYCODE_TV_INPUT_COMPOSITE_2 = 248
	KEYCODE_TV_INPUT_COMPONENT_1 = 249
	KEYCODE_TV_INPUT_COMPONENT_2 = 250
	KEYCODE_TV_INPUT_VGA_1 = 251
	KEYCODE_TV_AUDIO_DESCRIPTION = 252
	KEYCODE_TV_AUDIO_DESCRIPTION_MIX_UP = 253
	KEYCODE_TV_AUDIO_DESCRIPTION_MIX_DOWN = 254
	KEYCODE_TV_ZOOM_MODE = 255
	KEYCODE_TV_CONTENTS_MENU = 256
	KEYCODE_TV_MEDIA_CONTEXT_MENU = 257
	KEYCODE_TV_TIMER_PROGRAMMING = 258
	KEYCODE_HELP = 259
	KEYCODE_NAVIGATE_PREVIOUS = 260
	KEYCODE_NAVIGATE_NEXT = 261
	KEYCODE_NAVIGATE_IN = 262
	KEYCODE_NAVIGATE_OUT = 263
	KEYCODE_STEM_PRIMARY = 264
	KEYCODE_STEM_1 = 265
	KEYCODE_STEM_2 = 266
	KEYCODE_STEM_3 = 267
	KEYCODE_DPAD_UP_LEFT = 268
	KEYCODE_DPAD_DOWN_LEFT = 269
	KEYCODE_DPAD_UP_RIGHT = 270
	KEYCODE_DPAD_DOWN_RIGHT = 271
	KEYCODE_MEDIA_SKIP_FORWARD = 272
	KEYCODE_MEDIA_SKIP_BACKWARD = 273
	KEYCODE_MEDIA_STEP_FORWARD = 274
	KEYCODE_MEDIA_STEP_BACKWARD = 275
	KEYCODE_SOFT_SLEEP = 276
	KEYCODE_CUT = 277
	KEYCODE_COPY = 278
	KEYCODE_PASTE = 279
	KEYCODE_SYSTEM_NAVIGATION_UP = 280
	KEYCODE_SYSTEM_NAVIGATION_DOWN = 281
	KEYCODE_SYSTEM_NAVIGATION_LEFT = 282
	KEYCODE_SYSTEM_NAVIGATION_RIGHT = 283
	KEYCODE_ALL_APPS = 284
	KEYCODE_REFRESH = 285
	KEYCODE_THUMBS_UP = 286
	KEYCODE_THUMBS_DOWN = 287
	KEYCODE_PROFILE_SWITCH = 288
	KEYCODE_VIDEO_APP_1 = 289
	KEYCODE_VIDEO_APP_2 = 290
	KEYCODE_VIDEO_APP_3 = 291
	KEYCODE_VIDEO_APP_4 = 292
	KEYCODE_VIDEO_APP_5 = 293
	KEYCODE_VIDEO_APP_6 = 294
	KEYCODE_VIDEO_APP_7 = 295
	KEYCODE_VIDEO_APP_8 = 296
	KEYCODE_FEATURED_APP_1 = 297
	KEYCODE_FEATURED_APP_2 = 298
	KEYCODE_FEATURED_APP_3 = 299
	KEYCODE_FEATURED_APP_4 = 300
	KEYCODE_DEMO_APP_1 = 301
	KEYCODE_DEMO_APP_2 = 302
	KEYCODE_DEMO_APP_3 = 303
	KEYCODE_DEMO_APP_4 = 304
	KEYCODE_KEYBOARD_BACKLIGHT_DOWN = 305
	KEYCODE_KEYBOARD_BACKLIGHT_UP = 306
	KEYCODE_KEYBOARD_BACKLIGHT_TOGGLE = 307
	KEYCODE_STYLUS_BUTTON_PRIMARY = 308
	KEYCODE_STYLUS_BUTTON_SECONDARY = 309
	KEYCODE_STYLUS_BUTTON_TERTIARY = 310
	KEYCODE_STYLUS_BUTTON_TAIL = 311
	KEYCODE_RECENT_APPS = 312
	KEYCODE_MACRO_1 = 313
	KEYCODE_MACRO_2 = 314
	KEYCODE_MACRO_3 = 315
	KEYCODE_MACRO_4 = 316
	KEYCODE_EMOJI_PICKER = 317
	KEYCODE_SCREENSHOT = 318
	KEYCODE_DICTATE = 319
	KEYCODE_NEW = 320
	KEYCODE_CLOSE = 321
	KEYCODE_DO_NOT_DISTURB = 322
	KEYCODE_PRINT = 323
	KEYCODE_LOCK = 324
	KEYCODE_FULLSCREEN = 325
	KEYCODE_F13 = 326
	KEYCODE_F14 = 327
	KEYCODE_F15 = 328
	KEYCODE_F16 = 329
	KEYCODE_F17 = 330
	KEYCODE_F18 = 331
	KEYCODE_F19 = 332
	KEYCODE_F20 = 333
	KEYCODE_F21 = 334
	KEYCODE_F22 = 335
	KEYCODE_F23 = 336
	KEYCODE_F24 = 337
	META_SHIFT_ON = 0x01
	META_ALT_ON = 0x02
	META_SYM_ON = 0x04
	META_FUNCTION_ON = 0x08
	META_ALT_LEFT_ON = 0x10
	META_ALT_RIGHT_ON = 0x20
	META_SHIFT_LEFT_ON = 0x40
	META_SHIFT_RIGHT_ON = 0x80
	META_CTRL_ON = 0x1000
	META_CTRL_LEFT_ON = 0x2000
	META_CTRL_RIGHT_ON = 0x4000
	META_META_ON = 0x10000
	META_META_LEFT_ON = 0x20000
	META_META_RIGHT_ON = 0x40000
	META_CAPS_LOCK_ON = 0x100000
	META_NUM_LOCK_ON = 0x200000
	META_SCROLL_LOCK_ON = 0x400000
	META_SHIFT_MASK = META_SHIFT_ON | META_SHIFT_LEFT_ON | META_SHIFT_RIGHT_ON
	META_ALT_MASK = META_ALT_ON | META_ALT_LEFT_ON | META_ALT_RIGHT_ON
	META_CTRL_MASK = META_CTRL_ON | META_CTRL_LEFT_ON | META_CTRL_RIGHT_ON
	META_META_MASK = META_META_ON | META_META_LEFT_ON | META_META_RIGHT_ON
	_QT_TO_ANDROID_KEY = {
		0x01000000: 111,  # Escape
		0x01000001: KEYCODE_TAB,
		0x01000002: KEYCODE_TAB,  # Backtab
		0x01000003: KEYCODE_DEL,
		0x01000004: KEYCODE_ENTER,
		0x01000005: KEYCODE_ENTER,
		0x01000006: KEYCODE_INSERT,
		0x01000007: KEYCODE_FORWARD_DEL,
		0x01000010: KEYCODE_MOVE_HOME,
		0x01000011: KEYCODE_MOVE_END,
		0x01000012: KEYCODE_DPAD_LEFT,
		0x01000013: KEYCODE_DPAD_UP,
		0x01000014: KEYCODE_DPAD_RIGHT,
		0x01000015: KEYCODE_DPAD_DOWN,
		0x01000016: KEYCODE_PAGE_UP,
		0x01000017: KEYCODE_PAGE_DOWN,
		0x01000030: KEYCODE_F1,
		0x01000031: KEYCODE_F2,
		0x01000032: KEYCODE_F3,
		0x01000033: KEYCODE_F4,
		0x01000034: KEYCODE_F5,
		0x01000035: KEYCODE_F6,
		0x01000036: KEYCODE_F7,
		0x01000037: KEYCODE_F8,
		0x01000038: KEYCODE_F9,
		0x01000039: KEYCODE_F10,
		0x0100003A: KEYCODE_F11,
		0x0100003B: KEYCODE_F12,
		0x0100003C: KEYCODE_F13,
		0x0100003D: KEYCODE_F14,
		0x0100003E: KEYCODE_F15,
		0x0100003F: KEYCODE_F16,
		0x01000040: KEYCODE_F17,
		0x01000041: KEYCODE_F18,
		0x01000042: KEYCODE_F19,
		0x01000043: KEYCODE_F20,
		0x01000044: KEYCODE_F21,
		0x01000045: KEYCODE_F22,
		0x01000046: KEYCODE_F23,
		0x01000047: KEYCODE_F24,
		0x2C: KEYCODE_COMMA,
		0x2E: KEYCODE_PERIOD,
		0x60: KEYCODE_GRAVE,
		0x2D: KEYCODE_MINUS,
		0x3D: KEYCODE_EQUALS,
		0x5B: KEYCODE_LEFT_BRACKET,
		0x5D: KEYCODE_RIGHT_BRACKET,
		0x5C: KEYCODE_BACKSLASH,
		0x3B: KEYCODE_SEMICOLON,
		0x27: KEYCODE_APOSTROPHE,
		0x2F: KEYCODE_SLASH,
		0x40: KEYCODE_AT,
		0x2B: KEYCODE_PLUS,
		0x20: KEYCODE_SPACE,
	}

	def __init__(self, action=ACTION_DOWN, qt_key=0, text="", repeat=False,
			modifiers=0, repeat_count=None):
		self.action = int(action)
		self.qt_key = int(qt_key)
		self.text = str(text)
		self.repeat = bool(repeat)
		self.repeat_count = (int(self.repeat) if repeat_count is None
			else max(0, int(repeat_count)))
		qt_modifiers = int(modifiers)
		self.meta_state = 0
		if qt_modifiers & 0x02000000:
			self.meta_state |= self.META_SHIFT_ON
		if qt_modifiers & 0x04000000:
			self.meta_state |= self.META_CTRL_ON
		if qt_modifiers & 0x08000000:
			self.meta_state |= self.META_ALT_ON
		if qt_modifiers & 0x10000000:
			self.meta_state |= self.META_META_ON
		if 0x41 <= self.qt_key <= 0x5A:
			self.key_code = 29 + self.qt_key - 0x41
		elif 0x30 <= self.qt_key <= 0x39:
			self.key_code = 7 + self.qt_key - 0x30
		else:
			self.key_code = self._QT_TO_ANDROID_KEY.get(self.qt_key, self.qt_key)

	def getAction(self):
		return self.action

	def getActionMasked(self):
		return self.action & 0xFF

	def getKeyCode(self):
		return self.key_code

	def getMetaState(self):
		return self.meta_state

	def getRepeatCount(self):
		return self.repeat_count

	@classmethod
	def keyCodeToString(cls, key_code):
		key_code = int(key_code)
		if cls.KEYCODE_A <= key_code <= cls.KEYCODE_Z:
			return "KEYCODE_" + chr(ord("A") + key_code - cls.KEYCODE_A)
		if cls.KEYCODE_0 <= key_code <= cls.KEYCODE_9:
			return "KEYCODE_" + chr(ord("0") + key_code - cls.KEYCODE_0)
		for name, value in vars(cls).items():
			if name.startswith("KEYCODE_") and value == key_code:
				return name
		return str(key_code)

	def getUnicodeChar(self, *_args):
		return ord(self.text[0]) if self.text else 0

	def getCharacters(self):
		return self.text or None

	def isShiftPressed(self):
		return bool(self.meta_state & self.META_SHIFT_ON)

	def isCtrlPressed(self):
		return bool(self.meta_state & self.META_CTRL_ON)

	def isAltPressed(self):
		return bool(self.meta_state & self.META_ALT_ON)

	def isMetaPressed(self):
		return bool(self.meta_state & self.META_META_ON)

	def isSymPressed(self):
		return bool(self.meta_state & self.META_SYM_ON)

	def isFunctionPressed(self):
		return bool(self.meta_state & self.META_FUNCTION_ON)

	@classmethod
	def isModifierKey(cls, key_code):
		return int(key_code) in {
			cls.KEYCODE_ALT_LEFT, cls.KEYCODE_ALT_RIGHT,
			cls.KEYCODE_SHIFT_LEFT, cls.KEYCODE_SHIFT_RIGHT,
			cls.KEYCODE_CTRL_LEFT, cls.KEYCODE_CTRL_RIGHT,
			cls.KEYCODE_META_LEFT, cls.KEYCODE_META_RIGHT,
			cls.KEYCODE_SYM, cls.KEYCODE_NUM, cls.KEYCODE_FUNCTION,
		}

	def isRepeat(self):
		return self.repeat


class _DesktopAvatarDrawable:
	"""Identity-backed placeholder used by Telegram BackupImageView avatars."""

	def __init__(self, user_or_chat=None):
		self.user_or_chat = user_or_chat
		self.alpha = 255

	def setInfo(self, user_or_chat, *_args):
		self.user_or_chat = user_or_chat

	def setAlpha(self, alpha):
		self.alpha = max(0, min(255, int(alpha)))

	def getAlpha(self):
		return self.alpha


class _AndroidBuild:
	MODEL = "AyuGram Desktop"
	MANUFACTURER = "AyuGram"
	_machine = (os.environ.get("PROCESSOR_ARCHITEW6432")
		or os.environ.get("PROCESSOR_ARCHITECTURE") or platform.machine()).lower()
	_abi = {"amd64": "x86_64", "x64": "x86_64", "x86_64": "x86_64",
		"arm64": "arm64-v8a", "aarch64": "arm64-v8a",
		"x86": "x86", "i386": "x86", "i686": "x86"}.get(_machine, _machine)
	SUPPORTED_ABIS = (_abi,)
	SUPPORTED_32_BIT_ABIS = ("x86",) if _abi == "x86_64" else ()
	SUPPORTED_64_BIT_ABIS = (_abi,) if _abi in {"x86_64", "arm64-v8a"} else ()
	CPU_ABI = _abi
	CPU_ABI2 = ""

	class VERSION_CODES:
		BASE = 1
		BASE_1_1 = 2
		CUPCAKE = 3
		DONUT = 4
		ECLAIR = 5
		ECLAIR_0_1 = 6
		ECLAIR_MR1 = 7
		FROYO = 8
		GINGERBREAD = 9
		GINGERBREAD_MR1 = 10
		HONEYCOMB = 11
		HONEYCOMB_MR1 = 12
		HONEYCOMB_MR2 = 13
		ICE_CREAM_SANDWICH = 14
		ICE_CREAM_SANDWICH_MR1 = 15
		JELLY_BEAN = 16
		JELLY_BEAN_MR1 = 17
		JELLY_BEAN_MR2 = 18
		KITKAT = 19
		KITKAT_WATCH = 20
		LOLLIPOP = 21
		LOLLIPOP_MR1 = 22
		M = 23
		N = 24
		N_MR1 = 25
		O = 26
		O_MR1 = 27
		P = 28
		Q = 29
		R = 30
		S = 31
		S_V2 = 32
		TIRAMISU = 33
		UPSIDE_DOWN_CAKE = 34
		VANILLA_ICE_CREAM = 35
		BAKLAVA = 36
		CINNAMON_BUN = 37
		CUR_DEVELOPMENT = 10000

	class VERSION:
		RELEASE = "Desktop"
		CODENAME = "DESKTOP"
		SDK_INT = 0


class _AndroidRect:
	def __init__(self, left=0, top=0, right=0, bottom=0):
		self.set(left, top, right, bottom)

	def set(self, left, top, right, bottom):
		self.left, self.top, self.right, self.bottom = map(
			int, (left, top, right, bottom))

	def width(self):
		return self.right - self.left

	def height(self):
		return self.bottom - self.top


class _AndroidPoint:
	def __init__(self, x=0, y=0):
		self.set(x, y)

	def set(self, x, y):
		self.x, self.y = int(x), int(y)

	def offset(self, dx, dy):
		self.x += int(dx)
		self.y += int(dy)

	def negate(self):
		self.x, self.y = -self.x, -self.y

	def equals(self, x, y):
		if hasattr(x, "x") and hasattr(x, "y"):
			x, y = x.x, x.y
		return self.x == int(x) and self.y == int(y)

	def __eq__(self, other):
		return (hasattr(other, "x") and hasattr(other, "y")
			and self.x == other.x and self.y == other.y)

	def __repr__(self):
		return f"Point({self.x}, {self.y})"


class _AndroidRectF(_AndroidRect):
	def set(self, left, top, right, bottom):
		self.left, self.top, self.right, self.bottom = map(float, (left, top, right, bottom))


class _AndroidPaint:
	FILL = 1
	STROKE = 2
	ANTI_ALIAS_FLAG = 1
	CAP_BUTT = 0
	CAP_ROUND = 1
	CAP_SQUARE = 2
	JOIN_MITER = 0
	JOIN_ROUND = 1
	JOIN_BEVEL = 2
	ALIGN_LEFT = 0
	ALIGN_CENTER = 1
	ALIGN_RIGHT = 2
	def __init__(self, flags=0):
		self.flags = int(flags); self.color = 0xff000000; self.style = self.FILL
		self.stroke_width = 1.0; self.text_size = 12.0; self.alpha = 255
		self.typeface = None; self.stroke_cap = self.CAP_BUTT
		self.stroke_join = self.JOIN_MITER; self.text_align = self.ALIGN_LEFT
		self.shader = None
	def setColor(self, color): self.color = int(color)
	def getColor(self): return self.color
	def setStyle(self, style): self.style = style
	def getStyle(self): return self.style
	def setStrokeWidth(self, width): self.stroke_width = float(width)
	def getStrokeWidth(self): return self.stroke_width
	def setTextSize(self, size): self.text_size = float(size)
	def getTextSize(self): return self.text_size
	def setAlpha(self, alpha): self.alpha = max(0, min(255, int(alpha)))
	def getAlpha(self): return self.alpha
	def setTypeface(self, typeface): self.typeface = typeface; return typeface
	def getTypeface(self): return self.typeface
	def setStrokeCap(self, cap): self.stroke_cap = cap
	def getStrokeCap(self): return self.stroke_cap
	def setStrokeJoin(self, join): self.stroke_join = join
	def getStrokeJoin(self): return self.stroke_join
	def setTextAlign(self, align): self.text_align = align
	def getTextAlign(self): return self.text_align
	def setShader(self, shader): self.shader = shader; return shader
	def getShader(self): return self.shader


class _AndroidPath:
	def __init__(self): self.commands = []
	def moveTo(self, x, y): self.commands.append(("move", float(x), float(y)))
	def lineTo(self, x, y): self.commands.append(("line", float(x), float(y)))
	def close(self): self.commands.append(("close",))
	def reset(self): self.commands.clear()


class _AndroidCanvas:
	def __init__(self, width=0, height=0):
		self.width, self.height = int(width), int(height); self.operations = []; self._save_depth = 0
	def getWidth(self): return self.width
	def getHeight(self): return self.height
	def _record(self, name, *args): self.operations.append((name, *args)); return True
	def drawColor(self, color, *_args): return self._record("color", int(color))
	def drawRect(self, *args): return self._record("rect", *args)
	def drawRoundRect(self, *args): return self._record("round_rect", *args)
	def drawCircle(self, *args): return self._record("circle", *args)
	def drawLine(self, *args): return self._record("line", *args)
	def drawText(self, *args): return self._record("text", *args)
	def drawBitmap(self, *args): return self._record("bitmap", *args)
	def drawPath(self, path, paint): return self._record("path", path, paint)
	def save(self): self._save_depth += 1; return self._save_depth
	def restore(self): self._save_depth = max(0, self._save_depth - 1)
	def restoreToCount(self, count): self._save_depth = max(0, int(count) - 1)
	def translate(self, x, y): return self._record("translate", float(x), float(y))
	def scale(self, x, y, *_args): return self._record("scale", float(x), float(y))
	def rotate(self, degrees, *_args): return self._record("rotate", float(degrees))
	def clipRect(self, *args): return self._record("clip_rect", *args)


class _AndroidProcess:
	@staticmethod
	def myPid():
		try:
			host_pid = int(os.environ.get("AYUGRAM_DESKTOP_HOST_PID", ""))
			if host_pid > 0:
				return host_pid
		except (TypeError, ValueError):
			pass
		return os.getpid()

	@staticmethod
	def killProcess(_pid):
		raise NotImplementedError(
			"Android process termination is unavailable on AyuGram Desktop")


class _AndroidEnvironment:
	MEDIA_MOUNTED = "mounted"
	MEDIA_MOUNTED_READ_ONLY = "mounted_ro"
	MEDIA_UNMOUNTED = "unmounted"
	DIRECTORY_DOWNLOADS = "Downloads"
	DIRECTORY_PICTURES = "Pictures"
	DIRECTORY_MOVIES = "Movies"
	DIRECTORY_MUSIC = "Music"
	DIRECTORY_DOCUMENTS = "Documents"
	DIRECTORY_DCIM = "DCIM"

	@staticmethod
	def getExternalStorageDirectory():
		return _DesktopFile(os.path.expanduser("~"))

	@staticmethod
	def getExternalStorageState(_path=None):
		return _AndroidEnvironment.MEDIA_MOUNTED

	@staticmethod
	def isExternalStorageManager():
		return True

	@staticmethod
	def isExternalStorageEmulated(_path=None):
		return True

	@staticmethod
	def getExternalStoragePublicDirectory(directory_type):
		allowed = {
			_AndroidEnvironment.DIRECTORY_DOWNLOADS,
			_AndroidEnvironment.DIRECTORY_PICTURES,
			_AndroidEnvironment.DIRECTORY_MOVIES,
			_AndroidEnvironment.DIRECTORY_MUSIC,
			_AndroidEnvironment.DIRECTORY_DOCUMENTS,
			_AndroidEnvironment.DIRECTORY_DCIM,
		}
		if directory_type not in allowed:
			raise ValueError("Unsupported public external storage directory")
		path = os.path.join(os.path.expanduser("~"), str(directory_type))
		os.makedirs(path, exist_ok=True)
		return _DesktopFile(path)


class _DesktopDocumentsContract:
	DOCUMENT_ID = "android.provider.extra.DOCUMENT_ID"
	@staticmethod
	def isDocumentUri(_context, uri):
		value = uri.toString() if callable(getattr(uri, "toString", None)) else str(uri)
		return urllib.parse.urlsplit(value).scheme.casefold() == "content"
	@staticmethod
	def getDocumentId(uri):
		value = uri.toString() if callable(getattr(uri, "toString", None)) else str(uri)
		parsed = urllib.parse.urlsplit(value)
		if parsed.scheme.casefold() != "content":
			raise ValueError("Document URI must use content scheme")
		return urllib.parse.unquote(parsed.path.rstrip("/").split("/")[-1])


class _DesktopColorStateList:
	def __init__(self, color): self._color = int(color)
	def getDefaultColor(self): return self._color
	def getColorForState(self, _state, fallback): return self._color if self._color is not None else fallback


class _DesktopContextCompat:
	@staticmethod
	def getDrawable(_context, resource_id):
		return _DesktopResources().getDrawable(resource_id)

	@staticmethod
	def getColor(context, resource_id):
		resources = (context.getResources() if context is not None
			and callable(getattr(context, "getResources", None))
			else _DesktopResources())
		return resources.getColor(resource_id)

	@staticmethod
	def getColorStateList(context, resource_id):
		color = _DesktopContextCompat.getColor(context, resource_id)
		return _DesktopColorStateList(color)

	@staticmethod
	def checkSelfPermission(_context, _permission):
		# Desktop has no Android permission prompt.  The bridge exposes the same
		# granted constant so plugins can continue through their normal code path.
		return 0


class _DesktopFileProvider:
	@staticmethod
	def getUriForFile(_context, _authority, file):
		path = file.getPath() if callable(getattr(file, "getPath", None)) else os.fspath(file)
		if not os.path.isfile(path):
			raise ValueError("FileProvider requires an existing regular file")
		return _DesktopUri.fromFile(path)


class _DesktopLocaleController:
	isRTL = False

	@staticmethod
	def formatShortNumber(number, _rounded=None):
		"""Format Telegram-style compact counts for Python plugin shims."""
		try:
			value = int(number)
		except (TypeError, ValueError, OverflowError):
			return str(number)
		absolute = abs(value)
		if absolute < 1_000:
			return str(value)
		for threshold, suffix in ((1_000_000_000, "B"),
				(1_000_000, "M"), (1_000, "K")):
			if absolute >= threshold:
				scaled = value / threshold
				return f"{scaled:.1f}".rstrip("0").rstrip(".") + suffix
		return str(value)

	@staticmethod
	def formatUserStatus(_current_time, user, _is_online, _is_hidden, _is_premium):
		"""Provide a conservative status string for shim-based plugin hooks."""
		if UserObject.isDeleted(user):
			return "last seen a long time ago"
		status = UserObject._value(user, "status")
		if isinstance(status, str) and status:
			return status
		return "last seen recently"

	class _Locale:
		@staticmethod
		def getLanguage():
			import locale
			return (locale.getlocale()[0] or "en").split("_")[0].lower()

	@classmethod
	def getInstance(cls):
		return cls()

	def getCurrentLocale(self):
		return self._Locale()


class _DesktopDialogCell:
	"""Semantic bridge for a Java name lookup used while painting dialog rows."""

	@staticmethod
	def buildLayout(user):
		return UserObject.getUserName(user)


class _DesktopTLRPCMessage:
	"""Small Java-message facade used by partial hooks on message views."""
	views: int

	def __init__(self, views=0):
		self.views = int(views)

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)


class _DesktopTLRPCDocument:
	"""Portable document marker used by SDK proxy and type declarations."""

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)


class _JavaStackTraceElement:
	def __init__(self, class_name="", method_name="", file_name=None, line_number=-1):
		self._class_name = str(class_name)
		self._method_name = str(method_name)
		self._file_name = file_name
		self._line_number = int(line_number)

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def getClassName(self): return self._class_name
	def getMethodName(self): return self._method_name
	def getFileName(self): return self._file_name
	def getLineNumber(self): return self._line_number
	def toString(self):
		return f"{self._class_name}.{self._method_name}({self._file_name or 'Unknown Source'}:{self._line_number})"


class _DesktopChatMessageCell:
	"""Bridge the Android time-layout method's read of Message.views."""

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	@staticmethod
	def measureTime(message_object):
		return message_object.messageOwner.views


class _DesktopMentionsDelegate:
	"""Capture the visibility update used by plugin command suggestions."""

	def __init__(self):
		self.panelVisible = False

	def needChangePanelVisibility(self, visible):
		self.panelVisible = bool(visible)


class _DesktopMentionsAdapter:
	"""Synthetic Android adapter used by the desktop command-suggestion bridge."""

	searchResultCommands = None
	searchResultCommandsHelp = None
	delegate = None
	__java_method_overloads__ = {
		"searchUsernameOrHashtag": ({
			"return": "void",
			"parameters": (
				"java.lang.CharSequence",
				"int",
				"java.util.ArrayList",
				"boolean",
				"boolean",
			),
		},),
	}

	def __init__(self):
		self.searchResultCommands = _MutableVector()
		self.searchResultCommandsHelp = _MutableVector()
		self.delegate = _DesktopMentionsDelegate()
		self._lastSearch = ""
		self._notifyCount = 0

	def searchUsernameOrHashtag(
			self,
			text,
			_scope,
			_recipients,
			_check_username,
			_check_hashtag):
		self._lastSearch = str(text)

	def notifyDataSetChanged(self):
		self._notifyCount += 1


class _DesktopImageLocation:
	@staticmethod
	def getForDocument(document):
		return SimpleNamespace(document=document)

	@staticmethod
	def getForPath(path):
		return SimpleNamespace(path=os.fspath(path))


class _DesktopRlottieImageView(ImageView):
	def setAnimation(self, animation, *args):
		from elyxcore.assets import Asset, DesktopLottieDrawable
		if isinstance(animation, DesktopLottieDrawable):
			drawable = animation
		else:
			path = getattr(animation, "path", animation)
			if not isinstance(path, (str, os.PathLike)):
				raise TypeError("setAnimation expects an Elyx Lottie drawable or JSON file")
			width = args[0] if len(args) > 0 else 32
			height = args[1] if len(args) > 1 else width
			drawable = Asset.from_path(path).to_lottie_drawable(width, height)
		self.setImageDrawable(drawable)
		return drawable

	def playAnimation(self):
		return self.drawable.playAnimation() if self.drawable else None

	def stopAnimation(self):
		return self.drawable.stopAnimation() if self.drawable else None

	def isPlaying(self):
		return bool(self.drawable and self.drawable.isRunning())


class _DesktopRLottieDrawable:
	"""Constructor-compatible RLottieDrawable facade for Python plugins."""

	def __init__(self, source, width=32, height=None, auto_repeat=False,
			callback=None, *args):
		from elyxcore.assets import Asset, DesktopLottieDrawable
		if height is None:
			height = width
		if isinstance(source, _DesktopRLottieDrawable):
			self._drawable = source._drawable
			if auto_repeat:
				self._drawable.setAutoRepeat(auto_repeat)
			if callback is not None:
				self._drawable.setCallback(callback)
			return
		if isinstance(source, DesktopLottieDrawable):
			self._drawable = source
			if auto_repeat:
				self._drawable.setAutoRepeat(auto_repeat)
			if callback is not None:
				self._drawable.setCallback(callback)
			return
		path = getattr(source, "path", source)
		if not isinstance(path, (str, os.PathLike)):
			raise TypeError("RLottieDrawable expects a Lottie asset path")
		if isinstance(path, (str, os.PathLike)) and not Path(path).is_file():
			# Android resource ids have no desktop file equivalent. Keep the
			# constructor deterministic and report the unsupported resource.
			raise FileNotFoundError(os.fspath(path))
		self._drawable = Asset.from_path(path).to_lottie_drawable(int(width), int(height))
		if auto_repeat:
			self._drawable.setAutoRepeat(auto_repeat)
		if callback is not None:
			self._drawable.setCallback(callback)

	def __getattr__(self, name):
		return getattr(self._drawable, name)

	def getClass(self):
		return _JavaClassReflection(type(self))


class _DesktopPartialHookTarget:
	def __init__(self, kind, **fields):
		self.kind = kind
		for name, value in fields.items():
			setattr(self, name, value)


class _DesktopHookTarget:
	@staticmethod
	def callSite(in_method, callee, occurrence=-1):
		return _DesktopPartialHookTarget("call_site", in_method=in_method,
			callee=callee, occurrence=occurrence)

	@staticmethod
	def fieldRead(in_method, field, occurrence=-1):
		return _DesktopPartialHookTarget("field_read", in_method=in_method,
			field=field, occurrence=occurrence)

	@staticmethod
	def fieldWrite(in_method, field, occurrence=-1):
		return _DesktopPartialHookTarget("field_write", in_method=in_method,
			field=field, occurrence=occurrence)

	@staticmethod
	def instruction(in_method, matcher):
		return _DesktopPartialHookTarget(matcher.kind, in_method=in_method,
			matcher=matcher, occurrence=getattr(matcher, "occurrence", -1))


class _DesktopInstructionMatcher:
	@staticmethod
	def constString(text, occurrence=-1):
		return _DesktopPartialHookTarget("string_constant", text=text,
			occurrence=occurrence)

	@staticmethod
	def returnValue(occurrence=-1):
		return _DesktopPartialHookTarget("return_value", occurrence=occurrence)


class _DesktopPartialInterceptor:
	def __init__(self, plugin, callback, param_types=None, result_type=None):
		self.plugin = plugin
		self.callback = callback
		self.param_types = param_types or []
		self.result_type = result_type

	def intercept(self, chain):
		return self.callback(chain)


class _DesktopPartialHookBuilder:
	def __init__(self, target):
		self.target = target
		self._priority = 0

	def priority(self, value):
		self._priority = value
		return self

	def intercept(self, interceptor):
		from xposed import (hook_call_site, hook_field_read, hook_field_write,
			hook_return_value, hook_string_constant)
		target = self.target
		callback = interceptor.intercept
		if target.kind == "call_site":
			return hook_call_site(interceptor.plugin, target.in_method,
				target.callee, callback, target.occurrence, self._priority)
		if target.kind == "field_read":
			return hook_field_read(interceptor.plugin, target.in_method,
				target.field, callback, target.occurrence, self._priority)
		if target.kind == "field_write":
			return hook_field_write(interceptor.plugin, target.in_method,
				target.field, callback, target.occurrence, self._priority)
		if target.kind == "return_value":
			return hook_return_value(interceptor.plugin, target.in_method,
				callback, target.occurrence, self._priority)
		if target.kind == "string_constant":
			return hook_string_constant(interceptor.plugin, target.in_method,
				callback, target.matcher.occurrence, self._priority)
		raise ValueError(f"unsupported desktop partial hook target {target.kind!r}")


class _DesktopExteraHook:
	@staticmethod
	def hook(target):
		return _DesktopPartialHookBuilder(target)


class _DesktopClassProxy:
	"""Python subclass bridge for exteraGram's dynamic ClassProxy API."""

	class DexMakerHook:
		pass

	class ProxyMethodSpec:
		def __init__(self, name, returnType=None, parameterTypes=None,
				modifiers=0, overrideExisting=False, implementation="python",
				mvelCode=None, argumentNames=None):
			self.name = name
			self.returnType = returnType
			self.parameterTypes = parameterTypes or []
			self.modifiers = modifiers
			self.overrideExisting = overrideExisting
			self.implementation = implementation
			self.mvelCode = mvelCode
			self.argumentNames = argumentNames

		def isMvel(self):
			return self.implementation == "mvel" and self.mvelCode is not None

	class FieldMethodSpec:
		def __init__(self, name, modifiers=0, getter=False):
			self.name = name
			self.modifiers = modifiers
			self.getter = getter

	class FieldSpec:
		def __init__(self, name, fieldType=None, modifiers=0, methods=None):
			self.name = name
			self.fieldType = fieldType
			self.type = fieldType
			self.modifiers = modifiers
			self.methods = methods or []

	class TypeHelper:
		@staticmethod
		def getClass():
			return _DesktopClassProxy

		@staticmethod
		def box(value):
			return value

		@staticmethod
		def unboxInt(value):
			return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0

		@staticmethod
		def unboxBool(value):
			return value if isinstance(value, bool) else False

		@staticmethod
		def unboxLong(value):
			return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0

		@staticmethod
		def unboxDouble(value):
			return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0

		@staticmethod
		def unboxFloat(value):
			return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0

		@staticmethod
		def unboxShort(value):
			return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0

		@staticmethod
		def unboxByte(value):
			return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0

		@staticmethod
		def unboxChar(value):
			return value[0] if isinstance(value, str) and value else "\0"

	@staticmethod
	def getClass():
		return _JavaClassReflection(_DesktopClassProxy)

	@staticmethod
	def runPythonRunnable(runnable):
		if callable(runnable):
			return runnable()
		run = getattr(runnable, "run", None)
		return run() if callable(run) else None

	@staticmethod
	def createProxyClass(baseClass, handler, *args, **kwargs):
		if not isinstance(baseClass, type):
			raise TypeError("ClassProxy baseClass must be a Python class")
		methods = []
		for value in args:
			if isinstance(value, (list, tuple)):
				methods.extend(value)
		method_specs = kwargs.get("methodSpecs") or kwargs.get("method_specs") or []
		methods.extend(method_specs)
		field_methods = []
		for spec in methods:
			if isinstance(spec, _DesktopClassProxy.FieldSpec):
				field_methods.extend(spec.methods or [])
		methods.extend(field_methods)
		namespace = {}
		seen = set()
		for spec in methods:
			name = getattr(spec, "name", None)
			if not name or name in seen:
				continue
			seen.add(name)
			original = getattr(baseClass, name, None)
			def proxy(self, *call_args, _name=name, _original=original):
				if callable(handler):
					return handler(self, _name, list(call_args))
				run = getattr(handler, "run", None)
				if callable(run):
					return run(self, _name, list(call_args))
				method = getattr(handler, "invoke", None)
				if callable(method):
					return method(self, _name, list(call_args))
				return _original(self, *call_args) if callable(_original) else None
			namespace[name] = proxy
		proxy_name = kwargs.get("customName") or kwargs.get("custom_name")
		if not proxy_name:
			proxy_name = f"{baseClass.__name__}DesktopProxy"
		return type(proxy_name, (baseClass,), namespace)


class _DesktopJavaList(list):
	def toArray(self):
		return list(self)


class _DesktopPipController:
	"""Per-plugin dependency installer using isolated desktop target folders."""

	pythonVersion = "3.11.17"

	class InstallerDelegate:
		def onProgress(self, _text):
			return None

		def isCancelled(self):
			return False

	INSTANCE = None

	def __init__(self):
		self._root = Path(os.environ.get("AYUGRAM_PLUGIN_DEPS_DIR",
			Path.home() / ".ayugram" / "plugin-deps"))

	def installDependencies(self, requirements, plugin_id, delegate=None):
		requirements = [str(item).strip() for item in requirements or [] if str(item).strip()]
		if not requirements:
			return _DesktopJavaList()
		if delegate is not None and callable(getattr(delegate, "isCancelled", None)) \
				and delegate.isCancelled():
			raise RuntimeError("Installation cancelled")
		progress = getattr(delegate, "onProgress", None)
		if callable(progress):
			progress(f"Installing {len(requirements)} dependencies")
		target = self._root / re.sub(r"[^A-Za-z0-9_.-]+", "_", str(plugin_id))
		target.mkdir(parents=True, exist_ok=True)
		command = [os.fspath(Path(os.sys.executable)), "-m", "pip", "install",
			"--disable-pip-version-check", "--no-input", "--target", str(target),
			*requirements]
		result = subprocess.run(command, stdout=subprocess.PIPE,
			stderr=subprocess.PIPE, text=True, check=False)
		if result.returncode:
			raise RuntimeError(result.stderr.strip() or "pip dependency installation failed")
		if callable(progress):
			progress("Dependencies installed")
		return _DesktopJavaList([str(target)])

	def uninstallDependencies(self, plugin_id):
		target = self._root / re.sub(r"[^A-Za-z0-9_.-]+", "_", str(plugin_id))
		if target.is_dir():
			shutil.rmtree(target)
		return True


class _DesktopHookFilter:
	def __init__(self, filter_type):
		self.filterType = filter_type
		self.argIndex = None
		self.orFilters = None
		self.mvelExpression = None
		self.instanceOf = None
		self.object = None


class _DesktopPluginsHooks:
	class PostRequestResult:
		def __init__(self, response=None, error=None):
			self.response = response
			self.error = error


class _DesktopBottomSheet:
	"""BottomSheet facade rendered through the native plugin dialog surface."""

	def __init__(self, context=None, *args):
		from ui.alert import AlertDialogBuilder
		self._dialog = AlertDialogBuilder(context)
		self._view = None
		self._shown = False

	def setApplyBottomPadding(self, _apply):
		return self

	def setApplyTopPadding(self, _apply):
		return self

	def setCanDismissWithSwipe(self, _enabled):
		return self

	def setCustomView(self, view, height=-2):
		self._view = view
		self._dialog.set_view(view, height)
		return self

	def show(self):
		self._shown = True
		self._dialog.show()
		return self

	def dismiss(self):
		if self._shown:
			self._shown = False
			self._dialog.dismiss()
		return None


class _DesktopShareAlert(_DesktopBottomSheet):
	"""ShareAlert constructor and delegate surface used by export plugins."""

	class ShareAlertDelegate:
		@classmethod
		def getClass(cls):
			return _JavaClassReflection(cls)

	def __init__(self, context=None, *args):
		super().__init__(context, *args)
		self._delegate = None

	def setDelegate(self, delegate):
		self._delegate = delegate
		return self


class _DesktopDialogsActivity(DesktopFragment):
	class DialogsActivityDelegate:
		@classmethod
		def getClass(cls):
			return _JavaClassReflection(cls)

	def __init__(self, bundle=None, account=0):
		super().__init__(account)
		self.bundle = bundle
		self._delegate = None

	def setDelegate(self, delegate):
		self._delegate = delegate
		return self

	def getParentActivity(self):
		return _AndroidContext()


class _DesktopActionBarMenuItem:
	class Item:
		@classmethod
		def getClass(cls):
			return _JavaClassReflection(cls)

		@staticmethod
		def asSubItem(item_id, icon_id, drawable, title, enabled=True, with_divider=False):
			return SimpleNamespace(id=int(item_id), icon=int(icon_id), title=str(title),
				enabled=bool(enabled), withDivider=bool(with_divider))


class _DesktopBaseCell:
	pass


class _DesktopChatActivityEnterView(View):
	def setText(self, text, _parse=True):
		self.text = str(text)
		return self

	def createGiftButton(self):
		return object()


class _DesktopChatActivityChannelButtonsLayout:
	def showButton(self, _button_id):
		return True


class _DesktopEditTextCaption(EditText):
	pass


class _DesktopGiftSheet:
	"""Safe GiftSheet facade for plugins that offer a support action."""

	def __init__(self, context=None, account=0, user_id=0, *args):
		self.context = context
		self.account = account
		self.user_id = user_id
		self._shown = False

	def show(self):
		self._shown = True
		return self

	def dismiss(self):
		self._shown = False


class ApplicationLoader:
	applicationContext = _DesktopApplicationContext()


class _DesktopActivityContext(_AndroidContext):
	_instance = None
	_on_back_pressed_dispatchers = {}

	@classmethod
	def instance(cls):
		if cls._instance is None:
			cls._instance = cls()
		return cls._instance

	def getApplicationContext(self):
		return ApplicationLoader.applicationContext

	def getCacheDir(self):
		return ApplicationLoader.applicationContext.getCacheDir()

	def getFilesDir(self):
		from file_utils import get_files_dir
		return _DesktopFile(get_files_dir())

	def getExternalCacheDir(self):
		return ApplicationLoader.applicationContext.getExternalCacheDir()

	def getResources(self):
		return _DesktopResources()

	def getOnBackPressedDispatcher(self):
		from plugin_settings import _current_plugin
		plugin = _current_plugin.get()
		plugin_id = getattr(plugin, "id", None) if plugin else None
		dispatcher = self._on_back_pressed_dispatchers.get(plugin_id)
		if dispatcher is None:
			dispatcher = _DesktopOnBackPressedDispatcher()
			self._on_back_pressed_dispatchers[plugin_id] = dispatcher
		return dispatcher

	def onBackPressed(self):
		return self.getOnBackPressedDispatcher().onBackPressed()

	@classmethod
	def dispatchPluginBackPressed(cls, plugin_id):
		dispatcher = cls._on_back_pressed_dispatchers.get(plugin_id)
		return dispatcher.onBackPressed() if dispatcher is not None else False

	@classmethod
	def clearPluginBackCallbacks(cls, plugin_id):
		dispatcher = cls._on_back_pressed_dispatchers.pop(plugin_id, None)
		if dispatcher is not None:
			dispatcher.removeAllCallbacks()



class _DesktopDisplayMetrics:
	def __init__(self):
		width, height, dpi_x, dpi_y = self._read_system_metrics()
		self.widthPixels = width
		self.heightPixels = height
		self.xdpi = dpi_x
		self.ydpi = dpi_y
		self.densityDpi = round((dpi_x + dpi_y) / 2)
		self.density = self.densityDpi / 160.0
		self.scaledDensity = self.density

	@staticmethod
	def _read_system_metrics():
		if os.name == "nt":
			try:
				import ctypes
				user32 = ctypes.windll.user32
				width = int(user32.GetSystemMetrics(0))
				height = int(user32.GetSystemMetrics(1))
				get_dpi = getattr(user32, "GetDpiForSystem", None)
				dpi = int(get_dpi()) if get_dpi else 96
				if width > 0 and height > 0 and dpi > 0:
					return width, height, float(dpi), float(dpi)
			except (AttributeError, OSError, TypeError, ValueError):
				pass
		return 0, 0, 96.0, 96.0


class _DesktopDisplay:
	@staticmethod
	def _copy_metrics(target):
		metrics = _DesktopDisplayMetrics()
		for name in ("widthPixels", "heightPixels", "xdpi", "ydpi",
				"densityDpi", "density", "scaledDensity"):
			setattr(target, name, getattr(metrics, name))
		return metrics

	def getMetrics(self, out_metrics):
		return self._copy_metrics(out_metrics)

	def getRealMetrics(self, out_metrics):
		return self._copy_metrics(out_metrics)

	def getWidth(self):
		return _DesktopDisplayMetrics().widthPixels

	def getHeight(self):
		return _DesktopDisplayMetrics().heightPixels

	def getSize(self, point):
		metrics = _DesktopDisplayMetrics()
		point.x, point.y = metrics.widthPixels, metrics.heightPixels

	def getRealSize(self, point):
		self.getSize(point)


class _DesktopWindowManager:
	def getDefaultDisplay(self):
		return _DesktopDisplay()


class _DesktopInputMethodManager:
	SHOW_IMPLICIT = 1
	SHOW_FORCED = 2
	HIDE_IMPLICIT_ONLY = 1
	HIDE_NOT_ALWAYS = 2

	def showSoftInput(self, view, _flags=0):
		if view is not None and hasattr(view, "requestFocus"):
			view.requestFocus()
		return True

	def hideSoftInputFromWindow(self, _token, _flags=0):
		return True

	def isActive(self, _view=None):
		return False


class _DesktopWindow:
	class LayoutParams:
		FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS = 0x80000000
		FLAG_TRANSLUCENT_STATUS = 0x04000000
		MATCH_PARENT = -1
		WRAP_CONTENT = -2
		def __init__(self): self.width = self.WRAP_CONTENT; self.height = self.WRAP_CONTENT; self.flags = 0
	def __init__(self): self._decor_view = None; self._flags = 0; self._status_color = 0; self._navigation_color = 0; self._attributes = self.LayoutParams()
	def getDecorView(self): return self._decor_view
	def setDecorView(self, view): self._decor_view = view
	def addFlags(self, flags): self._flags |= int(flags)
	def clearFlags(self, flags): self._flags &= ~int(flags)
	def getAttributes(self): return self._attributes
	def setAttributes(self, attributes): self._attributes = attributes
	def setStatusBarColor(self, color): self._status_color = int(color)
	def getStatusBarColor(self): return self._status_color
	def setNavigationBarColor(self, color): self._navigation_color = int(color)
	def getNavigationBarColor(self): return self._navigation_color
	def setFlags(self, flags, mask): self._flags = (self._flags & ~int(mask)) | (int(flags) & int(mask))


class _DesktopLayoutInflater:
	def __init__(self, context): self.context = context
	@classmethod
	def from_(cls, context): return cls(context)
	def cloneInContext(self, context): return type(self)(context)
	def inflate(self, resource, root=None, attach_to_root=False):
		if isinstance(resource, View):
			view = resource
		else:
			view = LinearLayout(self.context)
		if attach_to_root:
			if root is None or not callable(getattr(root, "addView", None)):
				raise ValueError("attach_to_root requires a ViewGroup root")
			root.addView(view)
		return root if attach_to_root else view


class _DesktopResourceId(int):
	"""Integer-compatible Android resource id retaining its drawable name."""
	def __new__(cls, namespace, resource_type, name):
		key = (str(namespace), str(resource_type), str(name))
		value = 0x01000000 | (
			zlib.crc32("/".join(key).encode("utf-8")) & 0x00FFFFFF)
		while (value in _desktop_resource_names
				and _desktop_resource_names[value] != key):
			value = 0x01000000 | ((value + 1) & 0x00FFFFFF)
		instance = int.__new__(cls, value)
		instance.namespace, instance.resource_type, instance.resource_name = key
		_desktop_resource_names[value] = key
		return instance


class _DesktopResourceNamespace:
	def __init__(self, namespace, resource_type):
		self._namespace = str(namespace)
		self._resource_type = str(resource_type)

	def __getattr__(self, name):
		if not name.isidentifier() or name.startswith("_"):
			raise AttributeError(name)
		return _DesktopResourceId(self._namespace, self._resource_type, name)


class _DesktopResourceTable:
	def __init__(self, namespace):
		self.drawable = _DesktopResourceNamespace(namespace, "drawable")
		self.color = _DesktopResourceNamespace(namespace, "color")
		self.string = _DesktopResourceNamespace(namespace, "string")
		self.bool = _DesktopResourceNamespace(namespace, "bool")
		self.integer = _DesktopResourceNamespace(namespace, "integer")
		self.dimen = _DesktopResourceNamespace(namespace, "dimen")
		self.array = _DesktopResourceNamespace(namespace, "array")


class _DesktopResourceDrawable:
	def __init__(self, resource_id):
		self.resource_id = int(resource_id)
		entry = _desktop_resource_names.get(self.resource_id)
		self.resource_name = entry[2] if entry else None
		self.color_filter = None
		self.color_filter_mode = None
		self.alpha = 255
		self.bounds = (0, 0, 32, 32)

	def mutate(self):
		return self

	def setTint(self, color):
		self.setColorFilter(color, _AndroidPorterDuff.Mode.SRC_IN)

	def setColorFilter(self, color, mode=None):
		self.color_filter = int(color) & 0xFFFFFFFF
		self.color_filter_mode = mode

	def setAlpha(self, alpha):
		if isinstance(alpha, bool) or not isinstance(alpha, int):
			raise TypeError("drawable alpha must be an integer")
		self.alpha = max(0, min(255, alpha))

	def getAlpha(self):
		return self.alpha

	def setBounds(self, *bounds):
		if len(bounds) == 1:
			bounds = tuple(bounds[0])
		if len(bounds) != 4 or any(
				isinstance(value, bool) or not isinstance(value, int)
				for value in bounds):
			raise TypeError("drawable bounds must be four integers")
		self.bounds = tuple(bounds)

	def getBounds(self):
		return self.bounds

	def getIntrinsicWidth(self):
		return self.bounds[2] - self.bounds[0]

	def getIntrinsicHeight(self):
		return self.bounds[3] - self.bounds[1]

	def getMinimumWidth(self):
		return self.getIntrinsicWidth()

	def getMinimumHeight(self):
		return self.getIntrinsicHeight()


_ANDROID_RESOURCE_COLORS = {
	"black": 0xFF000000,
	"white": 0xFFFFFFFF,
	"transparent": 0x00000000,
	"darker_gray": 0xFF444444,
	"background_dark": 0xFF000000,
	"background_light": 0xFFFAF9F6,
	"holo_blue_dark": 0xFF0099CC,
	"holo_blue_light": 0xFF33B5E5,
	"holo_green_dark": 0xFF669900,
	"holo_green_light": 0xFF99CC00,
	"holo_red_dark": 0xFFCC0000,
	"holo_red_light": 0xFFFF4444,
	"holo_orange_dark": 0xFFCC7A00,
	"holo_orange_light": 0xFFFFBB33,
	"holo_purple": 0xFF9933CC,
}

# Stable Android framework values that are commonly used by plugin dialogs and
# menus. App-specific resources still require a native desktop mapping.
_ANDROID_RESOURCE_STRINGS = {
	"ok": "OK", "cancel": "Cancel", "yes": "Yes", "no": "No",
	"selectAll": "Select all", "copy": "Copy", "cut": "Cut",
	"paste": "Paste", "search_go": "Go", "untitled": "Untitled",
	"dialog_alert_title": "Alert",
}
_ANDROID_RESOURCE_BOOLEANS = {
	"config_showNavigationBar": True,
	"config_enableTranslucentDecor": False,
	"config_animateScreenLights": True,
}
_ANDROID_RESOURCE_INTEGERS = {
	"config_shortAnimTime": 200,
	"config_mediumAnimTime": 400,
	"config_longAnimTime": 500,
}
_ANDROID_RESOURCE_DIMENS = {
	"status_bar_height": 24.0,
	"navigation_bar_height": 48.0,
	"action_bar_default_height": 56.0,
}



class _DesktopConfiguration:
	ORIENTATION_UNDEFINED = 0
	ORIENTATION_PORTRAIT = 1
	ORIENTATION_LANDSCAPE = 2
	SCREENLAYOUT_SIZE_UNDEFINED = 0
	SCREENLAYOUT_SIZE_SMALL = 1
	SCREENLAYOUT_SIZE_NORMAL = 2
	SCREENLAYOUT_SIZE_LARGE = 3
	SCREENLAYOUT_SIZE_XLARGE = 4
	def __init__(self):
		self.orientation = self.ORIENTATION_UNDEFINED
		self.screenWidthDp = 0; self.screenHeightDp = 0; self.smallestScreenWidthDp = 0
		self.uiMode = 0; self.densityDpi = _DesktopDisplayMetrics().densityDpi
		self.locale = self._system_locale()
		self.locales = [self.locale] if self.locale else []
	@staticmethod
	def _system_locale():
		try:
			import locale
			language, encoding = locale.getlocale()
			return language
		except (ValueError, OSError): return None
	def setToDefaults(self):
		self.__init__()
	def setLocale(self, value):
		self.locale = value; self.locales = [value] if value else []


class _DesktopAssetManager:
	ACCESS_UNKNOWN = 0
	ACCESS_RANDOM = 1
	ACCESS_STREAMING = 2
	ACCESS_BUFFER = 3
	def _root(self):
		try:
			from plugin_settings import _plugin
			plugin = _plugin()
			root = getattr(plugin, "_asset_root", None)
		except (ImportError, RuntimeError):
			root = None
		if not root:
			return None
		root = Path(root).resolve()
		assets = root / "assets"
		return assets if assets.is_dir() else root

	@staticmethod
	def _relative(path):
		if path is None:
			path = ""
		if not isinstance(path, str):
			path = os.fspath(path)
		path = path.replace("\\", "/")
		if path.startswith("/") or any(part == ".." for part in path.split("/")):
			raise ValueError("Asset path must stay inside the plugin assets directory")
		return Path(path)

	def _resolve(self, path):
		root = self._root()
		if root is None:
			raise FileNotFoundError(str(path))
		relative = self._relative(path)
		candidate = (root / relative).resolve()
		try:
			candidate.relative_to(root)
		except ValueError as error:
			raise ValueError("Asset path must stay inside the plugin assets directory") from error
		return candidate

	def list(self, path=""):
		if self._root() is None and (path is None or path == ""):
			return []
		directory = self._resolve(path)
		if not directory.is_dir():
			raise FileNotFoundError(str(path))
		return sorted(child.name for child in directory.iterdir())

	def open(self, path, *_args):
		asset = self._resolve(path)
		if not asset.is_file():
			raise FileNotFoundError(str(path))
		return asset.open("rb")

	def openFd(self, path):
		asset = self._resolve(path)
		if not asset.is_file():
			raise FileNotFoundError(str(path))
		return _DesktopAssetFileDescriptor(asset.open("rb"), asset.stat().st_size)

	def openNonAsset(self, *args):
		if not args:
			raise TypeError("openNonAsset requires a path")
		path = args[-1] if isinstance(args[-1], str) else args[0]
		return self.open(path)

	def openNonAssetFd(self, *args):
		if not args:
			raise TypeError("openNonAssetFd requires a path")
		path = args[-1] if isinstance(args[-1], str) else args[0]
		return self.openFd(path)

	def close(self):
		return None


class _DesktopAssetFileDescriptor:
	def __init__(self, stream, length):
		self._stream = stream
		self._length = int(length)

	@property
	def fileDescriptor(self):
		return self._stream.fileno()

	def getFileDescriptor(self):
		return self.fileDescriptor

	def getStartOffset(self):
		return 0

	def getLength(self):
		return self._length

	def close(self):
		self._stream.close()

	def __enter__(self):
		return self

	def __exit__(self, _exc_type, _exc_value, _traceback):
		self.close()


class _DesktopResources:
	def __init__(self): self._configuration = _DesktopConfiguration(); self._assets = _DesktopAssetManager()
	def getConfiguration(self): return self._configuration
	def getAssets(self): return self._assets
	@staticmethod
	def _entry(resource_id):
		if isinstance(resource_id, bool) or not isinstance(resource_id, int):
			raise TypeError("Android resource id must be an integer")
		entry = _desktop_resource_names.get(int(resource_id))
		if entry is None:
			raise ValueError(f"Unknown desktop resource id: {resource_id}")
		return entry
	@classmethod
	def getResourceName(cls, resource_id):
		namespace, resource_type, name = cls._entry(resource_id)
		return f"{namespace}:{resource_type}/{name}"
	@classmethod
	def getResourcePackageName(cls, resource_id): return cls._entry(resource_id)[0]
	@classmethod
	def getResourceTypeName(cls, resource_id): return cls._entry(resource_id)[1]
	@classmethod
	def getResourceEntryName(cls, resource_id): return cls._entry(resource_id)[2]
	@classmethod
	def getString(cls, resource_id, *_args):
		entry = cls._entry(resource_id)
		if entry[1] == "string" and entry[0] == "android":
			value = _ANDROID_RESOURCE_STRINGS.get(entry[2])
			if value is not None:
				return value % _args if _args else value
		raise ValueError(f"No desktop string mapping for {entry[0]}.R.{entry[1]}.{entry[2]}")
	getText = getString
	@classmethod
	def _typed_entry(cls, resource_id, resource_type):
		entry = cls._entry(resource_id)
		if entry[1] != resource_type:
			raise TypeError(f"Expected Android {resource_type} resource, got {entry[1]}")
		return entry
	@classmethod
	def getBoolean(cls, resource_id):
		entry = cls._typed_entry(resource_id, "bool")
		if entry[0] == "android":
			value = _ANDROID_RESOURCE_BOOLEANS.get(entry[2])
			if value is not None: return value
		raise ValueError(f"No desktop boolean mapping for {entry[0]}.R.bool.{entry[2]}")
	@classmethod
	def getInteger(cls, resource_id):
		entry = cls._typed_entry(resource_id, "integer")
		if entry[0] == "android":
			value = _ANDROID_RESOURCE_INTEGERS.get(entry[2])
			if value is not None: return value
		raise ValueError(f"No desktop integer mapping for {entry[0]}.R.integer.{entry[2]}")
	@classmethod
	def getDimension(cls, resource_id):
		entry = cls._typed_entry(resource_id, "dimen")
		if entry[0] == "android":
			value = _ANDROID_RESOURCE_DIMENS.get(entry[2])
			if value is not None: return value
		raise ValueError(f"No desktop dimension mapping for {entry[0]}.R.dimen.{entry[2]}")
	@classmethod
	def getDimensionPixelSize(cls, resource_id): return int(round(cls.getDimension(resource_id)))
	@classmethod
	def getDimensionPixelOffset(cls, resource_id): return int(cls.getDimension(resource_id))
	@classmethod
	def getStringArray(cls, resource_id):
		entry = cls._typed_entry(resource_id, "array")
		from plugin_settings import _current_plugin
		plugin = _current_plugin.get()
		plugin_id = getattr(plugin, "id", None) if plugin else None
		if plugin_id:
			controller = _DesktopPluginsController.getInstance()
			runtime = getattr(controller, "_runtime", None)
			if runtime is not None:
				return runtime.get_plugin_string_array(plugin_id, entry[2])
		raise ValueError(f"No desktop string-array mapping for {entry[0]}.R.array.{entry[2]}")
	@classmethod
	def getIntArray(cls, resource_id):
		entry = cls._typed_entry(resource_id, "array")
		from plugin_settings import _current_plugin
		plugin = _current_plugin.get()
		plugin_id = getattr(plugin, "id", None) if plugin else None
		if plugin_id:
			controller = _DesktopPluginsController.getInstance()
			runtime = getattr(controller, "_runtime", None)
			if runtime is not None:
				return runtime.get_plugin_int_array(plugin_id, entry[2])
		raise ValueError(f"No desktop integer-array mapping for {entry[0]}.R.array.{entry[2]}")
	getTextArray = getStringArray
	@staticmethod
	def getDisplayMetrics():
		return _DesktopDisplayMetrics()

	@staticmethod
	def getIdentifier(name, resource_type, package):
		if not isinstance(name, str) or not name:
			return 0
		if not isinstance(resource_type, str) or not resource_type:
			return 0
		if not isinstance(package, str):
			return 0
		for resource_id, entry in _desktop_resource_names.items():
			namespace, registered_type, registered_name = entry
			if (registered_name == name and registered_type == resource_type
					and (not package or namespace == package)):
				return resource_id
		return 0

	@staticmethod
	def getDrawable(resource_id, _theme=None):
		if isinstance(resource_id, bool) or not isinstance(resource_id, int):
			raise TypeError("Android drawable resource id must be an integer")
		if resource_id <= 0:
			return None
		entry = _desktop_resource_names.get(int(resource_id))
		if entry is not None and entry[1] != "drawable":
			raise TypeError(f"Expected Android drawable resource, got {entry[1]}")
		return _DesktopResourceDrawable(resource_id)

	@staticmethod
	def getColor(resource_id, _theme=None):
		if isinstance(resource_id, bool) or not isinstance(resource_id, int):
			raise TypeError("Android color resource id must be an integer")
		entry = _desktop_resource_names.get(resource_id)
		if entry is None or entry[1] != "color":
			raise ValueError(f"Unknown desktop color resource id: {resource_id}")
		namespace, _resource_type, name = entry
		if namespace == "android":
			color = _ANDROID_RESOURCE_COLORS.get(name)
			if color is not None:
				return color
		if namespace == "org.telegram.messenger":
			color = _DesktopTheme._colors.get(name)
			if color is not None:
				return color
			raise ValueError(f"No desktop color mapping for R.color.{name}")
		raise ValueError(
			f"No desktop color mapping for {namespace}.R.color.{name}")

	@classmethod
	def getColorStateList(cls, resource_id, _theme=None):
		color = cls.getColor(resource_id, _theme)
		return ColorStateList.valueOf(color)


class _DesktopSharedPreferences:
	_instances = {}
	_instances_lock = threading.RLock()

	@classmethod
	def get(cls, path):
		path = os.path.abspath(path)
		with cls._instances_lock:
			if path not in cls._instances:
				cls._instances[path] = cls(path)
			return cls._instances[path]

	def __init__(self, path):
		self._path = path
		self._lock = threading.RLock()
		self._listeners = set()
		try:
			with open(path, "r", encoding="utf-8") as source:
				values = json.load(source)
			if not isinstance(values, dict):
				values = {}
		except (OSError, ValueError, TypeError):
			values = {}
		self._values = {key: set(value) if isinstance(value, list) else value
			for key, value in values.items() if isinstance(key, str)}

	def getAll(self):
		with self._lock:
			return {key: set(value) if isinstance(value, set) else value
				for key, value in self._values.items()}

	def contains(self, key):
		with self._lock:
			return key in self._values

	def getString(self, key, default=None):
		return self._get_typed(key, default, str)

	def getInt(self, key, default=0):
		return self._get_typed(key, default, int, reject_bool=True)

	def getLong(self, key, default=0):
		return self.getInt(key, default)

	def getFloat(self, key, default=0.0):
		return self._get_typed(key, default, (int, float), reject_bool=True)

	def getBoolean(self, key, default=False):
		return self._get_typed(key, default, bool)

	def getStringSet(self, key, default=None):
		value = self._get_typed(key, default, (set, frozenset))
		return None if value is None else set(value)

	def _get_typed(self, key, default, expected, reject_bool=False):
		with self._lock:
			if key not in self._values:
				return default
			value = self._values[key]
			valid = isinstance(value, expected) and not (
				reject_bool and isinstance(value, bool))
			if not valid:
				type_name = expected.__name__ if isinstance(expected, type) else "the requested type"
				raise TypeError(f"Preference {key!r} is not {type_name}")
			return set(value) if isinstance(value, set) else value

	def edit(self):
		return _DesktopSharedPreferencesEditor(self)

	def registerOnSharedPreferenceChangeListener(self, listener):
		if listener is None:
			raise TypeError("listener must not be None")
		with self._lock:
			self._listeners.add(listener)

	def unregisterOnSharedPreferenceChangeListener(self, listener):
		with self._lock:
			self._listeners.discard(listener)

	def _commit(self, changes, clear):
		with self._lock:
			updated = set(self._values) if clear else set()
			if clear:
				self._values.clear()
			for key, value in changes.items():
				if value is _PREFERENCE_REMOVED:
					if key in self._values:
						updated.add(key)
					self._values.pop(key, None)
				else:
					copy = set(value) if isinstance(value, (set, frozenset)) else value
					if self._values.get(key, _PREFERENCE_REMOVED) != copy:
						updated.add(key)
					self._values[key] = copy
			listeners = tuple(self._listeners)
			try:
				os.makedirs(os.path.dirname(self._path), exist_ok=True)
				temporary = self._path + ".tmp"
				serialized = {key: sorted(value) if isinstance(value, set) else value
					for key, value in self._values.items()}
				with open(temporary, "w", encoding="utf-8") as destination:
					json.dump(serialized, destination, ensure_ascii=False,
						allow_nan=False)
					destination.flush()
				os.replace(temporary, self._path)
			except (OSError, TypeError, ValueError):
				return False
		for key in updated:
			for listener in listeners:
				callback = getattr(listener, "onSharedPreferenceChanged", None)
				if callable(callback):
					callback(self, key)
		return True


_PREFERENCE_REMOVED = object()


class _DesktopSharedPreferencesEditor:
	def __init__(self, preferences):
		self._preferences = preferences
		self._changes = {}
		self._clear = False

	def putString(self, key, value):
		return self._put(key, value, (str, type(None)))

	def putInt(self, key, value):
		return self._put(key, value, int, reject_bool=True)

	def putLong(self, key, value):
		return self.putInt(key, value)

	def putFloat(self, key, value):
		return self._put(key, value, (int, float), reject_bool=True)

	def putBoolean(self, key, value):
		return self._put(key, value, bool)

	def putStringSet(self, key, value):
		if value is not None and (not isinstance(value, (set, frozenset)) or
			any(not isinstance(item, str) for item in value)):
			raise TypeError("String set preferences require a set of strings")
		return self._put(key, value, (set, frozenset, type(None)))

	def _put(self, key, value, expected, reject_bool=False):
		if not isinstance(key, str):
			raise TypeError("Preference key must be a string")
		if not isinstance(value, expected) or (reject_bool and isinstance(value, bool)):
			raise TypeError("Preference value has the wrong type")
		self._changes[key] = _PREFERENCE_REMOVED if value is None else value
		return self

	def remove(self, key):
		if not isinstance(key, str):
			raise TypeError("Preference key must be a string")
		self._changes[key] = _PREFERENCE_REMOVED
		return self

	def clear(self):
		self._clear = True
		return self

	def commit(self):
		return self._preferences._commit(self._changes, self._clear)

	def apply(self):
		self.commit()


class _DesktopNotificationsSettingsEditor(_DesktopSharedPreferencesEditor):
	def __init__(self, preferences):
		self._preferences = preferences
		self._changes = {}
		self._clear = False

	def commit(self):
		return self._preferences._commit(self._changes, self._clear)

	def apply(self):
		self.commit()


class _TypedValue:
	COMPLEX_UNIT_DIP = 1
	COMPLEX_UNIT_SP = 2

	@staticmethod
	def applyDimension(unit, value, metrics):
		density = metrics.scaledDensity if unit == _TypedValue.COMPLEX_UNIT_SP else metrics.density
		return float(value) * density


class _AndroidSystemClock:
	"""Monotonic Android clock subset used by portable plugins."""

	@staticmethod
	def uptimeMillis():
		return time.monotonic_ns() // 1_000_000

	@staticmethod
	def elapsedRealtime():
		return _AndroidSystemClock.uptimeMillis()

	@staticmethod
	def elapsedRealtimeNanos():
		return time.monotonic_ns()

	@staticmethod
	def currentThreadTimeMillis():
		return getattr(time, "thread_time_ns", time.process_time_ns)() // 1_000_000

	@staticmethod
	def sleep(milliseconds):
		time.sleep(max(0, float(milliseconds)) / 1000)


class _AndroidLog:
	VERBOSE, DEBUG, INFO, WARN, ERROR, ASSERT = 2, 3, 4, 5, 6, 7
	_levels = {2: 5, 3: 10, 4: 20, 5: 30, 6: 40, 7: 50}

	@staticmethod
	def println(priority, tag, message):
		import logging
		level = _AndroidLog._levels.get(int(priority))
		if level is None:
			return -1
		text = "null" if message is None else str(message)
		logging.getLogger("ayugram.plugin.android." + str(tag)).log(
			level, text)
		return len(text)

	@staticmethod
	def _write(priority, tag, message, throwable=None):
		import traceback
		text = "null" if message is None else str(message)
		if throwable is not None:
			text += "\\n" + "".join(traceback.format_exception(throwable))
		return _AndroidLog.println(priority, tag, text)

	@staticmethod
	def v(tag, message, throwable=None): return _AndroidLog._write(2, tag, message, throwable)
	@staticmethod
	def d(tag, message, throwable=None): return _AndroidLog._write(3, tag, message, throwable)
	@staticmethod
	def i(tag, message, throwable=None): return _AndroidLog._write(4, tag, message, throwable)
	@staticmethod
	def w(tag, message, throwable=None): return _AndroidLog._write(5, tag, message, throwable)
	@staticmethod
	def e(tag, message, throwable=None): return _AndroidLog._write(6, tag, message, throwable)
	@staticmethod
	def wtf(tag, message, throwable=None): return _AndroidLog._write(7, tag, message, throwable)

	@staticmethod
	def isLoggable(_tag, priority): return int(priority) >= _AndroidLog.VERBOSE

	@staticmethod
	def getStackTraceString(throwable):
		import traceback
		return "".join(traceback.format_exception(throwable)) if throwable else ""


class _AndroidBase64:
	DEFAULT = 0
	NO_PADDING = 1
	NO_WRAP = 2
	CRLF = 4
	URL_SAFE = 8
	NO_CLOSE = 16

	@staticmethod
	def _flags(flags):
		if isinstance(flags, bool) or not isinstance(flags, int):
			raise TypeError("Base64 flags must be an integer")
		return flags

	@staticmethod
	def _bytes(value):
		if isinstance(value, str):
			return value.encode("utf-8")
		if isinstance(value, (bytes, bytearray, memoryview)):
			return bytes(value)
		raise TypeError("Base64 input must be a string or byte sequence")

	@classmethod
	def _slice(cls, value, offset, length):
		data = cls._bytes(value)
		if (isinstance(offset, bool) or not isinstance(offset, int)
				or isinstance(length, bool) or not isinstance(length, int)):
			raise TypeError("Base64 offset and length must be integers")
		if offset < 0 or length < 0 or offset + length > len(data):
			raise ValueError("Base64 input range is out of bounds")
		return data[offset:offset + length]

	@classmethod
	def encode(cls, input_data, *args):
		if len(args) == 1:
			data, flags = cls._bytes(input_data), cls._flags(args[0])
		elif len(args) == 3:
			offset, length, flags = args
			data = cls._slice(input_data, offset, length)
			flags = cls._flags(flags)
		else:
			raise TypeError("encode expects input/flags or input/offset/length/flags")
		import base64
		encoded = (base64.urlsafe_b64encode(data) if flags & cls.URL_SAFE
			else base64.b64encode(data))
		if flags & cls.NO_PADDING:
			encoded = encoded.rstrip(b"=")
		if flags & cls.NO_WRAP or not data:
			return encoded
		separator = b"\r\n" if flags & cls.CRLF else b"\n"
		return separator.join(encoded[i:i + 76]
			for i in range(0, len(encoded), 76)) + separator

	@classmethod
	def encodeToString(cls, input_data, *args):
		return cls.encode(input_data, *args).decode("ascii")

	@classmethod
	def decode(cls, input_data, *args):
		if len(args) == 1:
			data, flags = cls._bytes(input_data), cls._flags(args[0])
		elif len(args) == 3:
			offset, length, flags = args
			data = cls._slice(input_data, offset, length)
			flags = cls._flags(flags)
		else:
			raise TypeError("decode expects input/flags or input/offset/length/flags")
		import base64
		if flags & cls.URL_SAFE:
			alphabet = (b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
				b"0123456789-_=")
		else:
			alphabet = (b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
				b"0123456789+/=")
		compact = bytes(byte for byte in data if byte in alphabet)
		padding = compact.find(b"=")
		if padding >= 0:
			padding_count = len(compact) - padding
			if (padding_count not in (1, 2) or len(compact) % 4
					or any(byte != ord("=") for byte in compact[padding:])
					or padding % 4 != 4 - padding_count):
				raise ValueError("Invalid Base64 padding")
		else:
			if len(compact) % 4 == 1:
				raise ValueError("Invalid Base64 input length")
			compact += b"=" * ((-len(compact)) % 4)
		try:
			return base64.b64decode(compact,
				altchars=b"-_" if flags & cls.URL_SAFE else None, validate=True)
		except (ValueError, base64.binascii.Error) as error:
			raise ValueError(f"Invalid Base64 input: {error}") from error


class _AndroidBase64InputStream:
	"""Incremental Base64 decoder over a Python or Java-style byte stream."""
	def __init__(self, stream, flags):
		self._stream = stream
		self._flags = _AndroidBase64._flags(flags)
		self._alphabet = (b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
			b"0123456789-_=" if self._flags & _AndroidBase64.URL_SAFE else
			b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")
		self._encoded = bytearray()
		self._decoded = bytearray()
		self._eof = False
		self._closed = False

	def _read_chunk(self):
		try:
			data = self._stream.read(4096)
		except TypeError:
			buffer = bytearray(4096)
			count = self._stream.read(buffer, 0, len(buffer))
			data = b"" if count < 0 else buffer[:count]
		if isinstance(data, int):
			data = b"" if data < 0 else bytes((data & 0xff,))
		elif data is None:
			data = b""
		else:
			data = _AndroidBase64._bytes(data)
		return data

	def _fill(self, minimum=1):
		while len(self._decoded) < minimum and not self._eof:
			data = self._read_chunk()
			if not data:
				self._eof = True
				if self._encoded:
					self._decoded.extend(_AndroidBase64.decode(
						self._encoded, self._flags | _AndroidBase64.NO_WRAP))
					self._encoded.clear()
				break
			self._encoded.extend(byte for byte in data
				if byte in self._alphabet)
			while len(self._encoded) >= 4:
				group = bytes(self._encoded[:4])
				del self._encoded[:4]
				self._decoded.extend(_AndroidBase64.decode(
					group, self._flags | _AndroidBase64.NO_WRAP))
				if b"=" in group:
					self._encoded.clear()
					self._eof = True
					break

	def read(self, buffer=None, offset=0, length=None):
		if self._closed:
			raise OSError("Base64InputStream is closed")
		if buffer is None:
			chunks = bytearray()
			while True:
				self._fill()
				if not self._decoded:
					return bytes(chunks)
				chunks.extend(self._decoded)
				self._decoded.clear()
		if not isinstance(buffer, (bytearray, memoryview)):
			raise TypeError("InputStream.read expects a mutable byte buffer")
		if (isinstance(offset, bool) or not isinstance(offset, int)
				or offset < 0):
			raise ValueError("InputStream byte offset must be non-negative")
		if length is None:
			length = len(buffer) - offset
		if (isinstance(length, bool) or not isinstance(length, int)
				or length < 0):
			raise ValueError("InputStream byte length must be non-negative")
		if offset + length > len(buffer):
			raise ValueError("InputStream byte range is out of bounds")
		if not length:
			return 0
		self._fill(length)
		data = self._decoded[:length]
		if not data:
			return -1
		buffer[offset:offset + len(data)] = data
		del self._decoded[:len(data)]
		return len(data)

	def available(self):
		available = getattr(self._stream, "available", None)
		if available:
			return len(self._decoded) + max(0, int(available()))
		try:
			position = self._stream.tell()
			self._stream.seek(0, os.SEEK_END)
			end = self._stream.tell()
			self._stream.seek(position)
			return len(self._decoded) + max(0, end - position)
		except (AttributeError, OSError):
			return len(self._decoded)

	def skip(self, count):
		if isinstance(count, bool) or not isinstance(count, int):
			raise TypeError("InputStream.skip expects an integer")
		if count <= 0:
			return 0
		buffer = bytearray(min(count, 4096))
		skipped = 0
		while skipped < count:
			read = self.read(buffer, 0, min(len(buffer), count - skipped))
			if read < 0:
				break
			skipped += read
		return skipped

	def markSupported(self):
		seekable = getattr(self._stream, "seekable", None)
		if seekable:
			return bool(seekable())
		mark_supported = getattr(self._stream, "markSupported", None)
		return bool(mark_supported()) if mark_supported else False

	def mark(self, _read_limit=0):
		if not self.markSupported():
			self._mark_state = None
			return
		if hasattr(self._stream, "tell") and hasattr(self._stream, "seek"):
			position = self._stream.tell()
			reset = lambda: self._stream.seek(position)
		else:
			self._stream.mark(_read_limit)
			reset = self._stream.reset
		self._mark_state = (reset, bytes(self._encoded),
			bytes(self._decoded), self._eof)

	def reset(self):
		if not self._mark_state:
			raise OSError("Base64InputStream has no valid mark")
		reset, encoded, decoded, eof = self._mark_state
		reset()
		self._encoded = bytearray(encoded)
		self._decoded = bytearray(decoded)
		self._eof = eof

	def close(self):
		if not self._closed:
			self._closed = True
			if not (self._flags & _AndroidBase64.NO_CLOSE):
				self._stream.close()

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		self.close()
		return False


class _AndroidBase64OutputStream:
	"""Incremental Base64 encoder that bounds memory to one input block."""
	def __init__(self, stream, flags):
		self._stream = stream
		self._flags = _AndroidBase64._flags(flags)
		self._pending = bytearray()
		self._column = 0
		self._wrote_data = False
		self._closed = False

	def _write_encoded(self, data):
		if not data:
			return
		self._wrote_data = True
		if self._flags & _AndroidBase64.NO_WRAP:
			self._stream.write(data)
			return
		separator = b"\r\n" if self._flags & _AndroidBase64.CRLF else b"\n"
		position = 0
		while position < len(data):
			length = min(76 - self._column, len(data) - position)
			self._stream.write(data[position:position + length])
			position += length
			self._column += length
			if self._column == 76:
				self._stream.write(separator)
				self._column = 0

	def _encode_complete_groups(self):
		complete = len(self._pending) // 3 * 3
		if not complete:
			return
		data = bytes(self._pending[:complete])
		del self._pending[:complete]
		self._write_encoded(_AndroidBase64.encode(data,
			self._flags | _AndroidBase64.NO_WRAP | _AndroidBase64.NO_PADDING))

	def write(self, data, offset=None, length=None):
		if self._closed:
			raise OSError("Base64OutputStream is closed")
		if isinstance(data, int) and not isinstance(data, bool):
			self._pending.append(data & 0xff)
			self._encode_complete_groups()
			return 1
		data = _AndroidBase64._bytes(data)
		if offset is None and length is None:
			self._pending.extend(data)
			self._encode_complete_groups()
			return len(data)
		if offset is None or length is None:
			raise TypeError("write range requires both offset and length")
		self._pending.extend(_AndroidBase64._slice(data, offset, length))
		self._encode_complete_groups()
		return length

	def flush(self):
		if self._closed:
			raise OSError("Base64OutputStream is closed")
		flush = getattr(self._stream, "flush", None)
		if flush:
			flush()

	def close(self):
		if self._closed:
			return
		self._closed = True
		try:
			if self._pending:
				self._write_encoded(_AndroidBase64.encode(
					self._pending, self._flags | _AndroidBase64.NO_WRAP))
			if (self._wrote_data and not self._flags & _AndroidBase64.NO_WRAP
					and self._column):
				self._stream.write(b"\r\n" if self._flags & _AndroidBase64.CRLF
					else b"\n")
			flush = getattr(self._stream, "flush", None)
			if flush:
				flush()
		finally:
			self._pending.clear()
			if not (self._flags & _AndroidBase64.NO_CLOSE):
				self._stream.close()

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		self.close()
		return False


class _DesktopLayoutHelper:
	MATCH_PARENT = -1
	WRAP_CONTENT = -2

	@staticmethod
	def createLinear(width=-2, height=-2, gravity=0,
			left=0, top=0, right=0, bottom=0):
		params = LinearLayout.LayoutParams(width, height)
		params.gravity = int(gravity)
		params.setMargins(left, top, right, bottom)
		return params

	@staticmethod
	def createFrame(width=-2, height=-2, gravity=0,
			left=0, top=0, right=0, bottom=0):
		params = FrameLayout.LayoutParams(width, height)
		params.gravity = int(gravity)
		params.setMargins(left, top, right, bottom)
		return params


class _DesktopButtonWithCounterView(Button):
	"""ButtonWithCounterView subset used by PackIt's mismatch sheet."""
	def __init__(self, context=None, _with_counter=False, _resources=None):
		super().__init__(context)
		self.rounded = False
		self.neutral = False

	def setRound(self):
		self.rounded = True

	def setNeutral(self):
		self.neutral = True

	def setText(self, text, _animated=False):
		super().setText(text)


class _DesktopLocaleUtils:
	"""Text conversion surface for Telegram TextView consumers."""
	@staticmethod
	def fullyFormatText(text):
		return str(text)


class _DesktopAppUtils:
	@staticmethod
	def log(message):
		from android_utils import log
		return log(str(message))

	@staticmethod
	def runOnUiThread(runnable):
		from android_utils import run_on_ui_thread
		return run_on_ui_thread(runnable)


class _DesktopIntentsController:
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	@staticmethod
	def handleIntent(_intent):
		return False


class _DesktopSvgHelper:
	"""Bridge Telegram's SvgHelper calls to the Elyx Qt SVG renderer."""

	class SvgDrawable:
		pass

	@staticmethod
	def _asset(svg):
		if not isinstance(svg, str) or not svg.strip():
			raise ValueError("SVG content must be a non-empty string")
		path = Path(tempfile.gettempdir()) / f"ayugram-svg-{uuid.uuid4().hex}.svg"
		path.write_text(svg, encoding="utf-8")
		from elyxcore.assets import Asset
		return Asset.from_path(path)

	@classmethod
	def getDrawable(cls, svg):
		from elyxcore.assets import DesktopSvgDrawable
		return DesktopSvgDrawable(cls._asset(svg))

	@classmethod
	def getBitmap(cls, svg, width=0, height=0, white=False):
		if not isinstance(white, bool):
			raise TypeError("white must be a boolean")
		return cls._asset(svg).to_svg_bitmap(width or None, height or None, white)


class _DesktopDocumentObject:
	class _SvgThumb:
		def __init__(self, drawable):
			self.drawable = drawable
			self.width = None
			self.height = None
		def overrideWidthAndHeight(self, width, height):
			self.width = int(width); self.height = int(height)
			return self
		def __getattr__(self, name):
			return getattr(self.drawable, name)

	@staticmethod
	def getSvgThumb(document, _placeholder_color=0, _scale=1.0):
		for attribute in ("svg", "svg_data", "mime_type"):
			value = getattr(document, attribute, None)
			if isinstance(value, str) and value.lstrip().startswith("<svg"):
				try:
					drawable = _DesktopSvgHelper.getDrawable(value)
				except (FileNotFoundError, OSError):
					drawable = SimpleNamespace(svg=value)
				return _DesktopDocumentObject._SvgThumb(drawable)
		return None


class _DesktopCircularProgressDrawable(_AndroidDrawable.Drawable):
	def __init__(self, *args):
		super().__init__()
		self.size = float(args[0]) if len(args) >= 3 else 24.0
		self.thickness = float(args[1]) if len(args) >= 3 else 2.0
		self.color = int(args[-1]) if args else 0
		self.progress = 0.0
		self.running = False
	def setColor(self, color): self.color = int(color)
	def setProgress(self, progress): self.progress = float(progress)
	def start(self): self.running = True
	def stop(self): self.running = False
	def isRunning(self): return self.running


class _DesktopAnimatedEmojiSpan:
	def __init__(self, document_id=0, paint_metrics=None):
		self.document_id = int(document_id)
		self.paint_metrics = paint_metrics


class _DesktopCubicBezierInterpolator:
	class _Ease:
		def getInterpolation(self, value):
			value = max(0.0, min(1.0, float(value)))
			return 1.0 - (1.0 - value) ** 5
	EASE_OUT_QUINT = _Ease()


class _DesktopScaleStateListAnimator:
	@staticmethod
	def apply(view, *_args):
		set_animator = getattr(view, "setStateListAnimator", None)
		if callable(set_animator):
			set_animator({"scale": tuple(_args)})
		return view


class _DesktopStickerImageView(BackupImageView):
	def __init__(self, context=None, current_account=0):
		super().__init__(context)
		self.currentAccount = int(current_account)
	def setImage(self, location, *args):
		return super().setImage(location, *args)


class _DesktopActionBarMenuSubItem(TextView):
	def __init__(self, context=None, *_args):
		super().__init__(context)
		self.subtext = None
		self.item_height = None
		self.icon = None
	def setTextAndIcon(self, text, icon):
		self.setText(text); self.icon = int(icon)
	def setSubtext(self, text): self.subtext = str(text)
	def setItemHeight(self, height): self.item_height = int(height)


class _DesktopSlideIntChooseView(View):
	class Options:
		toString: object
		def getClass(self): return _JavaClassReflection(type(self))
		@classmethod
		def make(cls, _label_type, minimum, maximum, to_string):
			value = cls(); value.minimum = int(minimum); value.maximum = int(maximum)
			value.toString = to_string; return value
	def __init__(self, context=None, *_args):
		super().__init__(context); self.value = 0; self.options = None; self.callback = None
	def set(self, value, options, callback):
		self.value = int(value); self.options = options; self.callback = callback
	def setValue(self, value):
		self.value = int(value)
		if self.callback is not None and hasattr(self.callback, "run"):
			self.callback.run(self.value)


class _DesktopHintView2(FrameLayout):
	def __init__(self, context=None, *_args):
		super().__init__(context); self.text = ""; self.max_width = 0; self.duration = 0; self.joint = 0
	def setText(self, text): self.text = str(text)
	def getText(self): return self.text
	def getTextPaint(self): return SimpleNamespace()
	def setMaxWidthPx(self, width): self.max_width = int(width)
	def setDuration(self, duration): self.duration = int(duration)
	def setJointPx(self, joint): self.joint = int(joint)
	def show(self): self.setVisibility(View.VISIBLE)
	@staticmethod
	def cutInFancyHalf(text, _paint=None): return max(1, len(str(text)) // 2)


class _DesktopPillList(list):
	def size(self):
		return len(self)

	def get(self, index):
		return self[int(index)]

	def indexOf(self, value):
		try:
			return self.index(value)
		except ValueError:
			return -1

	def contains(self, value):
		return value in self

	def add(self, *args):
		if len(args) == 1:
			self.append(args[0])
		elif len(args) == 2:
			self.insert(int(args[0]), args[1])
		else:
			raise TypeError("add expects a value or index and value")
		return True


class _DesktopPillStackConfig:
	activePills = _DesktopPillList()
	hiddenPills = _DesktopPillList()
	_state_file = None
	_state_loaded = False
	_state_lock = threading.RLock()

	@classmethod
	def loadPillsLayout(cls, path=None):
		with cls._state_lock:
			if path is not None:
				path = Path(path)
				if cls._state_file != path:
					cls._state_loaded = False
				cls._state_file = path
			if cls._state_loaded:
				return
			cls._state_loaded = True
			if cls._state_file is None:
				try:
					controller = _DesktopPluginsController.getInstance()
					registry = controller._registry
					if registry is not None:
						cls._state_file = Path(registry.path).parent / "pill-stack.json"
				except Exception:
					return
			if cls._state_file is None:
				return
			try:
				data = json.loads(cls._state_file.read_text(encoding="utf-8"))
				if not isinstance(data, dict) or data.get("version") != 1:
					return
				active = data.get("active", [])
				hidden = data.get("hidden", [])
				if (not isinstance(active, list) or not isinstance(hidden, list)
						or len(active) > 256 or len(hidden) > 256
						or any(isinstance(v, bool) or not isinstance(v, int)
							for v in active + hidden)):
					return
				cls.activePills[:] = active
				cls.hiddenPills[:] = hidden
				cls.sanitizePills()
			except (OSError, ValueError, TypeError):
				return

	@classmethod
	def sanitizePills(cls):
		seen = set()
		cls.activePills[:] = [value for value in cls.activePills
			if isinstance(value, int) and not isinstance(value, bool)
			and value not in seen and not seen.add(value)]
		cls.hiddenPills[:] = [value for value in cls.hiddenPills
			if isinstance(value, int) and not isinstance(value, bool)
			and value not in seen and not seen.add(value)]

	@classmethod
	def savePillsLayout(cls):
		cls.loadPillsLayout()
		with cls._state_lock:
			cls.sanitizePills()
			if cls._state_file is None:
				return False
			cls._state_file.parent.mkdir(parents=True, exist_ok=True)
			data = json.dumps({"version": 1,
				"active": list(cls.activePills),
				"hidden": list(cls.hiddenPills)}, separators=(",", ":"))
			descriptor, temporary = tempfile.mkstemp(
				prefix=".pill-stack-", suffix=".tmp",
				dir=cls._state_file.parent)
			try:
				with os.fdopen(descriptor, "w", encoding="utf-8",
						newline="\n") as output:
					output.write(data + "\n")
					output.flush()
					os.fsync(output.fileno())
				os.replace(temporary, cls._state_file)
			finally:
				if os.path.exists(temporary):
					os.unlink(temporary)
			cls._notify_desktop()
			return True

	@staticmethod
	def _notify_desktop():
		try:
			from desktop_effects import emit_effect
			emit_effect({"type": "pill_stack_changed"})
		except RuntimeError:
			# Unit probes and pre-host initialization can save the local profile
			# without an active worker request collecting UI effects.
			pass

	@classmethod
	def notifySettingsChanged(cls):
		cls._notify_desktop()


class _DesktopPillRegistry:
	class PillCreator:
		def create(self, context, resources_provider):
			raise NotImplementedError

	class PillInfo:
		def __init__(self, pill_id, label, icon_res, color_top, color_bottom, creator):
			self.id = int(pill_id)
			self.label = str(label)
			self.icon_res = int(icon_res)
			self.color_top = int(color_top)
			self.color_bottom = int(color_bottom)
			self.creator = creator
			try:
				from plugin_settings import _plugin
				self.plugin_id = _plugin().id
			except RuntimeError:
				self.plugin_id = None

	_pills = {}

	@classmethod
	def register(cls, pill_info):
		if not isinstance(pill_info, cls.PillInfo):
			raise TypeError("pill registry requires PillInfo")
		cls._pills[pill_info.id] = pill_info

	@classmethod
	def unregister(cls, pill_id):
		cls._pills.pop(int(pill_id), None)

	@classmethod
	def unregisterPlugin(cls, plugin_id):
		for pill_id, pill_info in tuple(cls._pills.items()):
			if pill_info.plugin_id == plugin_id:
				cls._pills.pop(pill_id, None)


class _DesktopBasePill(ViewGroup):
	def __init__(self, context=None, resources_provider=None):
		super().__init__(context)
		self.resources_provider = resources_provider
		self.loading_target = None

	def setLoadingTargetView(self, view):
		self.loading_target = view

	def getThemedColor(self, key, alpha=1.0):
		from android_telegram import _DesktopTheme
		color = _DesktopTheme.getColor(key)
		alpha = max(0.0, min(1.0, float(alpha)))
		return (color & 0x00FFFFFF) | (int(((color >> 24) & 0xFF) * alpha) << 24)

	def updateLoadingColors(self):
		return None


class _DesktopPillStackPreferencesActivity(_DesktopUniversalFragment):
	"""Desktop settings screen for enabling and ordering registered plugin pills."""

	class _Delegate:
		def beforeCreateView(self):
			return _create_pill_stack_preferences_view()

	def __init__(self):
		super().__init__(self._Delegate())
		self.setTitle("Plugin pills")


def _create_pill_stack_preferences_view():
	_DesktopPillStackConfig.loadPillsLayout()
	root = ScrollView()
	content = LinearLayout()
	content.setOrientation(LinearLayout.VERTICAL)
	root.addView(content, ScrollView.LayoutParams(
		ScrollView.LayoutParams.MATCH_PARENT,
		ScrollView.LayoutParams.WRAP_CONTENT))
	pills = sorted(_DesktopPillRegistry._pills.values(),
		key=lambda item: (item.label.casefold(), item.id))
	if not pills:
		empty = TextView()
		empty.setText("No registered plugin pills yet")
		content.addView(empty)
		return root

	active = _DesktopPillStackConfig.activePills
	labels = {}
	def refresh_order():
		for pill_id, (label, name) in labels.items():
			label.setText((f"{active.index(pill_id) + 1}. "
				if pill_id in active else "— ") + name)
	def move_pill(pill_id, direction):
		if pill_id not in active:
			return
		index = active.index(pill_id)
		target = max(0, min(len(active) - 1, index + direction))
		if target != index:
			active[index], active[target] = active[target], active[index]
			_DesktopPillStackConfig.savePillsLayout()
			refresh_order()
	for info in pills:
		row = LinearLayout()
		row.setOrientation(LinearLayout.HORIZONTAL)
		label = TextView()
		labels[info.id] = (label, info.label)
		row.addView(label, LinearLayout.LayoutParams(
			LinearLayout.LayoutParams.MATCH_PARENT,
			LinearLayout.LayoutParams.WRAP_CONTENT, 1))
		check = CheckBox()
		check.setChecked(info.id in active)
		class Toggle:
			def onCheckedChanged(self, _button, enabled, pill_id=info.id):
				active_ids = _DesktopPillStackConfig.activePills
				hidden_ids = _DesktopPillStackConfig.hiddenPills
				for values in (active_ids, hidden_ids):
					while pill_id in values:
						values.remove(pill_id)
				(active_ids if enabled else hidden_ids).append(pill_id)
				_DesktopPillStackConfig.savePillsLayout()
				refresh_order()
		check.setOnCheckedChangeListener(Toggle())
		row.addView(check)
		for direction, title in ((-1, "↑"), (1, "↓")):
			button = Button()
			button.setText(title)
			class Move:
				def onClick(self, _view, pill_id=info.id, step=direction):
					move_pill(pill_id, step)
			button.setOnClickListener(Move())
			row.addView(button)
		content.addView(row)
	refresh_order()
	return root


class _ActionBarPopupWindowLayout(LinearLayout):
	"""Popup content container; actual popup is presented as a Qt dialog."""
	def setFitItems(self, _fit):
		return None


class _DesktopActionBarPopupWindow:
	"""Menu popup facade hosted by AyuGram's native custom-view dialog."""
	ActionBarPopupWindowLayout = _ActionBarPopupWindowLayout

	def __init__(self, content, width=-2, height=-2):
		from ui.alert import AlertDialogBuilder
		self._dialog = AlertDialogBuilder(getattr(content, "context", None))
		self._dialog.set_view(content, height)
		self._shown = False

	def setOutsideTouchable(self, _enabled):
		return None

	def setClippingEnabled(self, _enabled):
		return None

	def setAnimationStyle(self, _style):
		return None

	def setFocusable(self, _enabled):
		return None

	def showAtLocation(self, _anchor, _gravity, _x, _y):
		self._shown = True
		self._dialog.show()

	def showAsDropDown(self, _anchor, _x=0, _y=0):
		self._shown = True
		self._dialog.show()

	def dismiss(self):
		if self._shown:
			self._shown = False
			self._dialog.dismiss()


class _RecyclerListViewOnItemClickListener:
	def onItemClick(self, view, position):
		raise NotImplementedError


class _RecyclerListViewOnItemLongClickListener:
	def onItemClick(self, view, position):
		raise NotImplementedError


class _ViewTreeGlobalLayoutListener:
	def onGlobalLayout(self):
		raise NotImplementedError


class _ViewTreeScrollChangedListener:
	def onScrollChanged(self):
		raise NotImplementedError


class _AndroidTextWatcher:
	def beforeTextChanged(self, text, start, count, after):
		raise NotImplementedError

	def onTextChanged(self, text, start, before, count):
		raise NotImplementedError

	def afterTextChanged(self, editable):
		raise NotImplementedError


class _AnimatorListener:
	def onAnimationStart(self, animator, *args):
		raise NotImplementedError

	def onAnimationEnd(self, animator, *args):
		raise NotImplementedError

	def onAnimationCancel(self, animator, *args):
		raise NotImplementedError

	def onAnimationRepeat(self, animator, *args):
		raise NotImplementedError


class _AnimatorUpdateListener:
	def onAnimationUpdate(self, animator):
		raise NotImplementedError


class _DialogOnClickListener:
	def onClick(self, dialog, which):
		raise NotImplementedError


class _DialogOnCancelListener:
	def onCancel(self, dialog):
		raise NotImplementedError


class _DialogOnDismissListener:
	def onDismiss(self, dialog):
		raise NotImplementedError


class _DialogOnShowListener:
	def onShow(self, dialog):
		raise NotImplementedError


class _DesktopArgbEvaluator:
	def evaluate(self, fraction, start, end):
		fraction = max(0.0, min(1.0, float(fraction)))
		start, end = int(start), int(end)
		channels = []
		for shift in (24, 16, 8, 0):
			a = (start >> shift) & 0xFF
			b = (end >> shift) & 0xFF
			channels.append(round(a + (b - a) * fraction))
		return ((channels[0] << 24) | (channels[1] << 16)
			| (channels[2] << 8) | channels[3])


class _DesktopAnimator:
	"""Timed Android animator facade for Python-backed desktop objects."""
	AnimatorListener = _AnimatorListener
	AnimatorUpdateListener = _AnimatorUpdateListener
	DEFAULT_DURATION = 300
	INFINITE = -1
	RESTART = 1
	REVERSE = 2
	_FRAME_INTERVAL = 1 / 60

	def __init__(self, values):
		self.values = tuple(values)
		self.duration = self.DEFAULT_DURATION
		self.start_delay = 0
		self.repeat_count = 0
		self.repeat_mode = self.RESTART
		self.listeners = []
		self.update_listeners = []
		self.animated_fraction = 0.0
		self.animated_value = self.values[-1] if self.values else 0
		self.interpolator = None
		self._started = False
		self._running = False
		self._start_time = None
		self._timer = None
		self._generation = 0
		self._completed_repeats = 0
		self._lock = threading.RLock()

	@classmethod
	def ofInt(cls, *values):
		return cls(tuple(int(value) for value in values))

	@classmethod
	def ofFloat(cls, *values):
		return cls(tuple(float(value) for value in values))

	def setDuration(self, duration):
		if isinstance(duration, bool) or not isinstance(duration, (int, float)):
			raise TypeError("animation duration must be numeric")
		if duration < 0:
			raise ValueError("animation duration must be non-negative")
		self.duration = int(duration)
		return self

	def getDuration(self):
		return self.duration

	def setStartDelay(self, delay):
		if isinstance(delay, bool) or not isinstance(delay, (int, float)):
			raise TypeError("animation start delay must be numeric")
		if delay < 0:
			raise ValueError("animation start delay must be non-negative")
		self.start_delay = int(delay)
		return self

	def getStartDelay(self):
		return self.start_delay

	def setRepeatCount(self, count):
		if isinstance(count, bool) or not isinstance(count, int) or count < self.INFINITE:
			raise ValueError("animation repeat count must be -1 or a non-negative integer")
		self.repeat_count = count
		return self

	def setRepeatMode(self, mode):
		if mode not in (self.RESTART, self.REVERSE):
			raise ValueError("animation repeat mode must be RESTART or REVERSE")
		self.repeat_mode = mode
		return self

	def setInterpolator(self, interpolator):
		self.interpolator = interpolator
		return self

	def addListener(self, listener):
		self.listeners.append(listener)
		return self

	def removeListener(self, listener):
		self.listeners = [item for item in self.listeners if item is not listener]
		return self

	def addUpdateListener(self, listener):
		self.update_listeners.append(listener)
		return self

	def removeUpdateListener(self, listener):
		self.update_listeners = [item for item in self.update_listeners
			if item is not listener]
		return self

	def getAnimatedValue(self):
		return self.animated_value

	def getAnimatedFraction(self):
		return self.animated_fraction

	def isRunning(self):
		with self._lock:
			return self._running

	def isStarted(self):
		with self._lock:
			return self._started

	def _notify(self, callback_name):
		for listener in tuple(self.listeners):
			callback = getattr(listener, callback_name, None)
			if callable(callback):
				try:
					callback(self)
				except Exception:
					import logging
					logging.getLogger("ayugram.plugin.animation").exception(
						"Android animator listener failed")

	def _notify_update(self):
		self._apply_animated_value()
		for listener in tuple(self.update_listeners):
			callback = getattr(listener, "onAnimationUpdate", None)
			if callable(callback):
				try:
					callback(self)
				except Exception:
					import logging
					logging.getLogger("ayugram.plugin.animation").exception(
						"Android animator update listener failed")

	def _apply_animated_value(self):
		pass

	def _value_at(self, fraction):
		if not self.values:
			return 0
		if len(self.values) == 1:
			return self.values[0]
		position = max(0.0, min(1.0, fraction)) * (len(self.values) - 1)
		index = min(int(position), len(self.values) - 2)
		part = position - index
		start, end = self.values[index], self.values[index + 1]
		value = start + (end - start) * part
		if isinstance(start, int) and not isinstance(start, bool) and isinstance(end, int):
			return round(value)
		return value

	def _schedule(self, generation, delay, callback):
		callback_context = contextvars.copy_context()
		from extera_utils.lifecycle import bind_task
		managed = bind_task(lambda: callback_context.run(callback, generation),
			once=True)
		def run():
			with self._lock:
				if generation != self._generation or not self._started:
					return
			self._timer = None
			managed()
		timer = threading.Timer(max(0.0, delay), run)
		timer.daemon = True
		managed.set_cancel(timer.cancel)
		with self._lock:
			if generation != self._generation or not self._started:
				return
			self._timer = timer
		timer.start()

	def _begin(self, generation):
		with self._lock:
			if generation != self._generation or not self._started:
				return
			self._running = True
			self._start_time = time.monotonic()
		self._notify("onAnimationStart")
		self._tick(generation)

	def _tick(self, generation):
		with self._lock:
			if generation != self._generation or not self._running:
				return
			duration = self.duration / 1000.0
			elapsed = max(0.0, time.monotonic() - self._start_time)
			if duration <= 0:
				cycle = max(0, self.repeat_count)
				fraction = 1.0
				done = True
			else:
				cycle = int(elapsed / duration)
				done = self.repeat_count != self.INFINITE and cycle > self.repeat_count
				if done:
					cycle = self.repeat_count
					fraction = 1.0
				else:
					fraction = (elapsed - cycle * duration) / duration
			repeat_limit = (cycle if self.repeat_count == self.INFINITE
				else min(cycle, self.repeat_count))
			if self._completed_repeats < repeat_limit:
				self._completed_repeats += 1
				repeated = True
				boundary_fraction = (0.0 if self.repeat_mode == self.REVERSE
					and (self._completed_repeats - 1) % 2 else 1.0)
			else:
				repeated = False
				boundary_fraction = None
			if self.repeat_mode == self.REVERSE and cycle % 2:
				fraction = 1.0 - fraction
			if done:
				self._running = False
				self._started = False
			self._timer = None
			interpolator = self.interpolator
			generation = self._generation
		if repeated:
			boundary = boundary_fraction
			if interpolator is not None:
				transform = getattr(interpolator, "getInterpolation", None)
				if callable(transform):
					boundary = float(transform(boundary))
			self.animated_fraction = boundary
			self.animated_value = self._value_at(boundary)
			self._notify_update()
			self._notify("onAnimationRepeat")
		fraction = max(0.0, min(1.0, fraction))
		if interpolator is not None:
			transform = getattr(interpolator, "getInterpolation", None)
			if callable(transform):
				fraction = float(transform(fraction))
		self.animated_fraction = fraction
		self.animated_value = self._value_at(fraction)
		self._notify_update()
		if done:
			self._notify("onAnimationEnd")
		elif duration <= 0:
			self._schedule(generation, self._FRAME_INTERVAL, self._tick)
		else:
			self._schedule(generation, min(self._FRAME_INTERVAL,
				max(0.001, duration - (elapsed % duration))), self._tick)

	def start(self):
		if self.isStarted():
			self.cancel()
		with self._lock:
			self._generation += 1
			generation = self._generation
			self._started = True
			self._running = False
			self._completed_repeats = 0
			self.animated_fraction = 0.0
			self.animated_value = self._value_at(0.0)
		if self.start_delay:
			self._schedule(generation, self.start_delay / 1000.0, self._begin)
		else:
			self._begin(generation)
		return self

	def cancel(self):
		with self._lock:
			if not self._started:
				return self
			self._started = False
			self._running = False
			self._generation += 1
			timer, self._timer = self._timer, None
		if timer is not None:
			timer.cancel()
		self._notify("onAnimationCancel")
		self._notify("onAnimationEnd")
		return self

	def end(self):
		if not self.isStarted():
			with self._lock:
				self._started = True
				self._running = True
				self._generation += 1
		self._notify("onAnimationStart")
		with self._lock:
			self._started = False
			self._running = False
			self._generation += 1
			timer, self._timer = self._timer, None
		if timer is not None:
			timer.cancel()
		self.animated_fraction = 1.0
		self.animated_value = self._value_at(1.0)
		self._notify_update()
		self._notify("onAnimationEnd")
		return self


class _DesktopObjectAnimator(_DesktopAnimator):
	def __init__(self, target, property_name, values):
		super().__init__(values)
		self.target = target
		self.property_name = str(property_name)

	@classmethod
	def ofFloat(cls, target, property_name, *values):
		return cls(target, property_name, tuple(float(value) for value in values))

	@classmethod
	def ofInt(cls, target, property_name, *values):
		return cls(target, property_name, tuple(int(value) for value in values))

	def start(self):
		return super().start()

	def _apply_animated_value(self):
		setter = getattr(self.target, "set" + self.property_name[:1].upper()
			+ self.property_name[1:], None)
		if callable(setter):
			setter(self.animated_value)


class _DesktopAnimatorSet(_DesktopAnimator):
	def __init__(self):
		super().__init__(())
		self.animations = []
		self.sequential = False
		self._sequence_generation = 0
		self._pending_animations = 0

	def playTogether(self, *animations):
		self.animations = list(animations)
		return self

	def playSequentially(self, *animations):
		self.animations = list(animations)
		self.sequential = True
		return self

	def start(self):
		if self.isStarted():
			self.cancel()
		self._sequence_generation += 1
		generation = self._sequence_generation
		with self._lock:
			self._generation += 1
			timer_generation = self._generation
			self._started = True
			self._running = False
		if self.start_delay:
			self._schedule(timer_generation, self.start_delay / 1000.0,
				lambda _generation: self._begin_children(generation))
		else:
			self._begin_children(generation)
		return self

	def _begin_children(self, generation):
		with self._lock:
			if generation != self._sequence_generation or not self._started:
				return
			self._running = True
		self._notify("onAnimationStart")
		if not self.animations:
			with self._lock:
				self._started = self._running = False
			self._notify("onAnimationEnd")
			return self
		if self.sequential:
			self._start_sequence_item(generation, 0)
		else:
			self._pending_animations = len(self.animations)
			owner = self
			class _TogetherChild:
				def onAnimationEnd(self, animator, *args):
					animator.removeListener(self)
					owner._together_child_ended(generation)
			for animation in self.animations:
				animation.addListener(_TogetherChild())
				animation.start()

	def _together_child_ended(self, generation):
		with self._lock:
			if generation != self._sequence_generation or not self._started:
				return
			self._pending_animations -= 1
			finished = self._pending_animations <= 0
			if finished:
				self._started = self._running = False
		if finished:
			self._notify("onAnimationEnd")

	def _start_sequence_item(self, generation, index):
		if generation != self._sequence_generation or index >= len(self.animations):
			if index >= len(self.animations):
				with self._lock:
					if generation != self._sequence_generation:
						return
					self._running = False
					self._started = False
				self._notify("onAnimationEnd")
			return
		animation = self.animations[index]
		owner = self
		class _Next:
			def onAnimationEnd(self, animator, *args):
				animator.removeListener(self)
				owner._start_sequence_item(generation, index + 1)
		animation.addListener(_Next())
		animation.start()

	def cancel(self):
		if not self.isStarted():
			return self
		self._sequence_generation += 1
		for animation in self.animations:
			animation.cancel()
		return super().cancel()

	def end(self):
		self._sequence_generation += 1
		for animation in self.animations:
			animation.end()
		return super().end()

	def setDuration(self, duration):
		super().setDuration(duration)
		for animation in self.animations:
			animation.setDuration(duration)
		return self


class _DesktopDecelerateInterpolator:
	def __init__(self, factor=1.0):
		self.factor = float(factor)

	def getInterpolation(self, value):
		value = max(0.0, min(1.0, float(value)))
		return 1.0 - (1.0 - value) ** (2.0 * self.factor)


class _DesktopAccelerateInterpolator:
	def __init__(self, factor=1.0):
		self.factor = float(factor)

	def getInterpolation(self, value):
		value = max(0.0, min(1.0, float(value)))
		return value ** (2.0 * self.factor)


class _DesktopAccelerateDecelerateInterpolator:
	def getInterpolation(self, value):
		value = float(value)
		return (math.cos((value + 1.0) * math.pi) / 2.0) + 0.5


class _DesktopCycleInterpolator:
	def __init__(self, cycles=1.0):
		self.cycles = float(cycles)

	def getInterpolation(self, value):
		return math.sin(2.0 * self.cycles * math.pi * float(value))


class _DesktopOvershootInterpolator:
	def __init__(self, tension=2.0):
		self.tension = float(tension)

	def getInterpolation(self, value):
		value = float(value) - 1.0
		return value * value * ((self.tension + 1.0) * value + self.tension) + 1.0


class _MediaPlayerPreparedListener:
	def onPrepared(self, player):
		raise NotImplementedError


class _MediaPlayerCompletionListener:
	def onCompletion(self, player):
		raise NotImplementedError


class _DesktopMediaPlayer:
	"""Stateful desktop media facade for plugins that manage local previews."""
	OnPreparedListener = _MediaPlayerPreparedListener
	OnCompletionListener = _MediaPlayerCompletionListener

	def __init__(self):
		self._source = None
		self._duration = 0
		self._position = 0
		self._playing = False
		self._prepared = False
		self._released = False
		self._prepared_listener = None
		self._completion_listener = None

	@classmethod
	def create(cls, _context, source):
		player = cls(); player.setDataSource(source); player.prepare(); return player

	def setOnPreparedListener(self, listener): self._prepared_listener = listener
	def setOnCompletionListener(self, listener): self._completion_listener = listener

	def setDataSource(self, source):
		if self._released: raise RuntimeError("MediaPlayer has been released")
		value = getattr(source, "toString", lambda: source)()
		value = str(value)
		if value.startswith("file://"): value = urllib.parse.urlparse(value).path
		self._source = value; self._prepared = False; self._position = 0

	def _probe_duration(self):
		if not self._source or urllib.parse.urlparse(self._source).scheme in ("http", "https"):
			return 0
		ffprobe = shutil.which("ffprobe")
		if not ffprobe or not os.path.exists(self._source): return 0
		try:
			result = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", self._source], capture_output=True, text=True, timeout=10, check=True)
			return max(0, int(float(result.stdout.strip()) * 1000))
		except (OSError, ValueError, subprocess.SubprocessError):
			return 0

	def prepare(self):
		if self._released: raise RuntimeError("MediaPlayer has been released")
		self._duration = self._probe_duration(); self._prepared = True
		if self._prepared_listener is not None: self._prepared_listener.onPrepared(self)

	def prepareAsync(self): self.prepare()
	def start(self):
		if not self._prepared: self.prepare()
		self._playing = True
	def pause(self): self._playing = False
	def stop(self): self._playing = False; self._position = 0
	def reset(self): self._playing = False; self._prepared = False; self._source = None; self._position = 0; self._duration = 0
	def release(self): self.reset(); self._released = True
	def isPlaying(self): return self._playing
	def getDuration(self): return self._duration
	def getCurrentPosition(self): return self._position
	def seekTo(self, position, *_args): self._position = max(0, min(int(position), self._duration or int(position)))


class _DesktopMediaCodecInfo:
	class CodecCapabilities:
		COLOR_FormatYUV420Flexible = 0x7F420888
		class VideoCapabilities:
			class Range:
				def __init__(self, upper): self._upper = int(upper)
				def getUpper(self): return self._upper
				def getLower(self): return 1
				def contains(self, value): return 1 <= int(value) <= self._upper
				def __repr__(self): return f"Range(1, {self._upper})"
			def __init__(self): self._widths = self.Range(8192); self._heights = self.Range(8192)
			def getSupportedWidths(self): return self._widths
			def getSupportedHeights(self): return self._heights
			def isSizeSupported(self, width, height): return self._widths.contains(width) and self._heights.contains(height)
		def __init__(self, mime): self.mime = str(mime); self.colorFormats = [self.COLOR_FormatYUV420Flexible]; self._video = self.VideoCapabilities()
		def getVideoCapabilities(self): return self._video
		def getAudioCapabilities(self): return None
		def getEncoderCapabilities(self): return None
		def isFeatureSupported(self, *_args): return False
		def isFeatureRequired(self, *_args): return False

	def __init__(self, name, mime_types, encoder=False):
		self._name, self._types, self._encoder = name, tuple(mime_types), bool(encoder)
	def getName(self): return self._name
	def isEncoder(self): return self._encoder
	def isSoftwareOnly(self): return True
	def isHardwareAccelerated(self): return False
	def isVendor(self): return False
	def getSupportedTypes(self): return list(self._types)
	def getCapabilitiesForType(self, mime):
		if str(mime).lower() not in self._types: raise ValueError("unsupported media type")
		return self.CodecCapabilities(mime)

class _DesktopByteBuffer:
	def __init__(self, capacity=0): self._data = bytearray(int(capacity)); self._position = 0; self._limit = len(self._data)
	@classmethod
	def allocate(cls, capacity): return cls(capacity)
	@classmethod
	def wrap(cls, value):
		buffer = cls(len(value)); buffer.put(value); buffer.flip(); return buffer
	def capacity(self): return len(self._data)
	def position(self, value=None):
		if value is None: return self._position
		self._position = max(0, min(int(value), self._limit)); return self
	def limit(self, value=None):
		if value is None: return self._limit
		self._limit = max(0, min(int(value), len(self._data))); self._position = min(self._position, self._limit); return self
	def remaining(self): return self._limit - self._position
	def clear(self): self._position = 0; self._limit = len(self._data); return self
	def flip(self): self._limit = self._position; self._position = 0; return self
	def rewind(self): self._position = 0; return self
	def put(self, value, offset=0, length=None):
		payload = bytes(value)
		if length is not None: payload = payload[int(offset):int(offset) + int(length)]
		end = self._position + len(payload)
		if end > len(self._data): self._data.extend(b"\0" * (end - len(self._data)))
		self._data[self._position:end] = payload; self._position = end; self._limit = max(self._limit, end); return self
	def get(self, target=None):
		if target is None:
			if self._position >= self._limit: raise IndexError("ByteBuffer exhausted")
			value = self._data[self._position]; self._position += 1; return value
		count = min(len(target), self.remaining()); target[:count] = self._data[self._position:self._position + count]; self._position += count; return target
	def array(self): return bytes(self._data)


class _DesktopDexClassLoader:
	"""Safe import facade for Android DEX loaders.

	Desktop has no ART VM, so this records the payload and reports a precise
	failure when a plugin asks for a Java class instead of pretending it loaded.
	"""
	def __init__(self, payload, parent=None):
		self.parent = parent
		self.byte_buffer = payload
		self.path = None

	def getParent(self):
		return self.parent

	def loadClass(self, class_name):
		if not isinstance(class_name, str) or not class_name:
			raise TypeError("DEX class name must be a non-empty string")
		from hook_utils import java_class
		resolved = java_class(class_name)
		if resolved is not None:
			return resolved
		raise LookupError(
			f"Dalvik class {class_name!r} is unavailable in the Desktop runtime")


class _DesktopInMemoryDexClassLoader(_DesktopDexClassLoader):
	"""Import-compatible in-memory Dalvik loader with an explicit miss path."""


class _DesktopHostClassLoader(_DesktopDexClassLoader):
	"""Class loader exposed as the parent of plugin-created DEX loaders."""
	def __init__(self):
		super().__init__(b"", None)


class _DesktopPathDexClassLoader(_DesktopDexClassLoader):
	"""Import-compatible file-backed DexClassLoader facade."""
	def __init__(self, dex_path, _optimized_directory=None,
			_library_search_path=None, parent=None):
		if not isinstance(dex_path, (str, bytes, os.PathLike)):
			raise TypeError("DEX path must be path-like")
		self.path = os.fspath(dex_path)
		if not os.path.isfile(self.path):
			raise FileNotFoundError(self.path)
		with open(self.path, "rb") as payload:
			byte_buffer = payload.read(64 * 1024 * 1024 + 1)
		if len(byte_buffer) > 64 * 1024 * 1024:
			raise ValueError("DEX payload exceeds 64 MiB")
		super().__init__(byte_buffer, parent)
		self.path = os.fspath(dex_path)


class _DesktopMediaFormat(_AndroidBundle):
	KEY_MIME = "mime"
	KEY_WIDTH = "width"
	KEY_HEIGHT = "height"
	KEY_COLOR_FORMAT = "color-format"
	KEY_FRAME_RATE = "frame-rate"
	KEY_BIT_RATE = "bitrate"
	@classmethod
	def createVideoFormat(cls, mime, width, height): return cls({cls.KEY_MIME: str(mime), cls.KEY_WIDTH: int(width), cls.KEY_HEIGHT: int(height)})
	@classmethod
	def createAudioFormat(cls, mime, sample_rate, channel_count): return cls({cls.KEY_MIME: str(mime), "sample-rate": int(sample_rate), "channel-count": int(channel_count)})
	def setInteger(self, key, value): self.putInt(key, value)
	def getInteger(self, key): return int(self.get(key, 0))
	def setString(self, key, value): self.putString(key, value)
	def containsKey(self, key): return key in self
	def __str__(self): return dict.__repr__(self)


class _DesktopMediaCodecList:
	ALL_CODECS = 1
	REGULAR_CODECS = 0
	_CODECS = (
		_DesktopMediaCodecInfo("c2.ffmpeg.h264.decoder", ("video/avc",)),
		_DesktopMediaCodecInfo("c2.ffmpeg.hevc.decoder", ("video/hevc",)),
		_DesktopMediaCodecInfo("c2.ffmpeg.vp9.decoder", ("video/x-vnd.on2.vp9",)),
		_DesktopMediaCodecInfo("c2.ffmpeg.av1.decoder", ("video/av01",)),
	)
	def __init__(self, *_args): self._infos = list(self._CODECS)
	def getCodecCount(self): return len(self._infos)
	def getCodecInfoAt(self, index): return self._infos[int(index)]
	@classmethod
	def findDecoderForFormat(cls, format):
		mime = format.getString("mime") if hasattr(format, "getString") else (format.get("mime") if isinstance(format, dict) else getattr(format, "mime", None))
		for info in cls._CODECS:
			if mime in info.getSupportedTypes(): return info.getName()
		return None
	@classmethod
	def getCodecInfos(cls): return list(cls._CODECS)


class _DesktopMediaCodec:
	INFO_TRY_AGAIN_LATER = -1
	INFO_OUTPUT_FORMAT_CHANGED = -2
	BUFFER_FLAG_END_OF_STREAM = 4
	CONFIGURE_FLAG_ENCODE = 1
	def __init__(self, name):
		self.name = name; self._format = None; self._started = False; self._released = False
		self._input = _DesktopByteBuffer(0); self._output = _DesktopByteBuffer(0)
		self._pending = bytearray(); self._output_ready = False
	class BufferInfo:
		def __init__(self): self.offset = 0; self.size = 0; self.presentationTimeUs = 0; self.flags = 0
		def set(self, offset, size, presentation_time_us, flags): self.offset, self.size, self.presentationTimeUs, self.flags = int(offset), int(size), int(presentation_time_us), int(flags)
	@classmethod
	def createDecoderByType(cls, mime):
		name = _DesktopMediaCodecList.findDecoderForFormat(_AndroidBundle({"mime": mime}))
		if name is None: raise ValueError("no decoder for media type")
		return cls(name)
	@classmethod
	def createEncoderByType(cls, mime): raise ValueError("desktop codec facade has no encoder")
	def configure(self, format, *_args):
		self._format = format; self._input = _DesktopByteBuffer(0); self._output = _DesktopByteBuffer(0)
		self._pending.clear(); self._output_ready = False
	def start(self):
		if self._released: raise RuntimeError("MediaCodec has been released")
		self._started = True
	def stop(self): self._started = False
	def flush(self): return None
	def release(self): self.stop(); self._released = True
	def dequeueInputBuffer(self, *_args): return 0 if self._started else self.INFO_TRY_AGAIN_LATER
	def getInputBuffer(self, index): return self._input if int(index) == 0 else None
	def getOutputBuffer(self, index): return self._output if int(index) == 0 else None
	def getInputBuffers(self): return [self._input]
	def getOutputBuffers(self): return [self._output]
	def queueInputBuffer(self, index, offset, size, presentation_time_us, flags):
		if not self._started: raise RuntimeError("MediaCodec is not started")
		buffer = self.getInputBuffer(index)
		if buffer is not None: self._pending.extend(buffer.array()[int(offset):int(offset) + int(size)])
		if int(flags) & self.BUFFER_FLAG_END_OF_STREAM: self._decode_pending()

	def _decode_pending(self):
		if self._output_ready or not self._pending: return
		mime = self._format.getString("mime") if hasattr(self._format, "getString") else None
		input_format = {"video/av01": "av1", "video/avc": "h264", "video/hevc": "hevc", "video/x-vnd.on2.vp9": "ivf"}.get(mime)
		if self._pending[:4] == b"DKIF": input_format = "ivf"
		ffmpeg = shutil.which("ffmpeg")
		if not ffmpeg or input_format is None: return
		try:
			result = subprocess.run([ffmpeg, "-v", "error", "-f", input_format, "-i", "pipe:0", "-f", "rawvideo", "-pix_fmt", "rgba", "pipe:1"], input=bytes(self._pending), capture_output=True, timeout=30, check=True)
		except (OSError, subprocess.SubprocessError):
			return
		if result.stdout:
			self._output = _DesktopByteBuffer(len(result.stdout)); self._output.put(result.stdout).flip(); self._output_ready = True

	def dequeueOutputBuffer(self, info, *_args):
		if not self._output_ready: return self.INFO_TRY_AGAIN_LATER
		if info is not None: info.set(0, self._output.remaining(), 0, 0)
		return 0
	def getOutputFormat(self): return self._format or _AndroidBundle()
	def releaseOutputBuffer(self, index, *_args):
		if int(index) == 0: self._output_ready = False; self._output = _DesktopByteBuffer(0)


class _DesktopAudioManager:
	STREAM_MUSIC = 3
	STREAM_VOICE_CALL = 0
	STREAM_SYSTEM = 1
	STREAM_RING = 2
	STREAM_ALARM = 4
	STREAM_NOTIFICATION = 5
	GET_STREAM_VOLUME = 0
	FLAG_SHOW_UI = 1
	_MODE_NORMAL = 0
	_MODE_IN_CALL = 2

	def __init__(self, *_args, **_kwargs):
		self._volumes = {self.STREAM_MUSIC: 8}
		self._max_volumes = {self.STREAM_MUSIC: 15}
		self._muted = set()
		self._mode = self._MODE_NORMAL

	def getStreamVolume(self, stream): return self._volumes.get(int(stream), 0)
	def getStreamMaxVolume(self, stream): return self._max_volumes.get(int(stream), 15)
	def setStreamVolume(self, stream, value, *_args):
		stream = int(stream); maximum = self.getStreamMaxVolume(stream)
		self._volumes[stream] = max(0, min(int(value), maximum)); self._muted.discard(stream)
	def adjustStreamVolume(self, stream, direction, *_args):
		self.setStreamVolume(stream, self.getStreamVolume(stream) + int(direction))
	def setStreamMute(self, stream, muted):
		stream = int(stream)
		if muted: self._muted.add(stream)
		else: self._muted.discard(stream)
	def isStreamMute(self, stream): return int(stream) in self._muted
	def getMode(self): return self._mode
	def setMode(self, mode): self._mode = int(mode)
	def isMusicActive(self): return False
	def requestAudioFocus(self, *_args): return 1
	def abandonAudioFocus(self, *_args): return 1


class _Media3MediaItem:
	def __init__(self, uri=None, media_id=None, mime_type=None): self.uri, self.mediaId, self.mimeType = uri, media_id or str(uri or ""), mime_type
	@classmethod
	def fromUri(cls, uri): return cls(str(uri))
	class Builder:
		def __init__(self): self._uri = None; self._id = None; self._mime = None
		def setUri(self, uri): self._uri = str(uri); return self
		def setMediaId(self, media_id): self._id = str(media_id); return self
		def setMimeType(self, mime_type): self._mime = str(mime_type); return self
		def build(self): return _Media3MediaItem(self._uri, self._id, self._mime)


class _Media3Format:
	class Builder:
		def __init__(self): self._values = {}
		def setSampleMimeType(self, value): self._values["sampleMimeType"] = str(value); return self
		def setWidth(self, value): self._values["width"] = int(value); return self
		def setHeight(self, value): self._values["height"] = int(value); return self
		def setFrameRate(self, value): self._values["frameRate"] = float(value); return self
		def build(self): return _Media3Format(self._values)
	def __init__(self, values=None): self.__dict__.update(values or {})


class _Media3Player:
	STATE_IDLE = 1
	STATE_BUFFERING = 2
	STATE_READY = 3
	STATE_ENDED = 4
	PLAY_WHEN_READY_CHANGE_REASON_USER_REQUEST = 1
	class Listener: pass


class _DesktopExoPlayer(_Media3Player):
	def __init__(self): self.mediaItems = []; self.currentMediaItem = None; self._state = self.STATE_IDLE; self._playing = False; self._listeners = []; self._surface = None
	class Builder:
		def __init__(self, *_args): pass
		def build(self): return _DesktopExoPlayer()
	def addListener(self, listener): self._listeners.append(listener); return self
	def removeListener(self, listener):
		if listener in self._listeners: self._listeners.remove(listener)
	def setMediaItem(self, item): self.mediaItems = [item]; self.currentMediaItem = item
	def setMediaItems(self, items): self.mediaItems = list(items); self.currentMediaItem = self.mediaItems[0] if self.mediaItems else None
	def prepare(self): self._state = self.STATE_READY
	def play(self): self._playing = True
	def pause(self): self._playing = False
	def stop(self): self._playing = False; self._state = self.STATE_IDLE
	def release(self): self.stop(); self._listeners.clear()
	def isPlaying(self): return self._playing
	def getPlaybackState(self): return self._state
	def getCurrentMediaItem(self): return self.currentMediaItem
	def setVideoSurface(self, surface): self._surface = surface
	def clearVideoSurface(self, surface=None):
		if surface is None or surface is self._surface: self._surface = None
	def setVideoSurfaceView(self, view): self._surface = view
	def clearVideoSurfaceView(self, view): self.clearVideoSurface(view)
	def setVideoTextureView(self, view): self._surface = view
	def clearVideoTextureView(self, view): self.clearVideoSurface(view)


class _DesktopMediaCodecVideoRenderer:
	"""Reflection target used by ExoPlayer decoder compatibility plugins."""
	def supportsFormat(self, *_args): return 0
	def onCodecInitialized(self, *_args): return None
	def onCodecError(self, *_args): return None


class _DesktopExoPlayerCodecInfo:
	"""ExoPlayer decoder metadata (distinct from android.media.MediaCodecInfo)."""
	def __init__(self, name, mime_type):
		self.name = str(name)
		self.mimeType = str(mime_type)
		self.codecMimeType = str(mime_type)
		self.capabilities = None
		self.hardwareAccelerated = False
		self.softwareOnly = True
		self.vendor = False
		self.passthrough = False
		self.forceDisableAdaptive = False
		self.forceSecure = False

	def getCapabilitiesForType(self, _mime_type): return self.capabilities
	def isSeamlessAdaptationSupported(self, *_args): return False
	def isCodecSupported(self, *_args): return True


class _DesktopMediaCodecUtil:
	"""ExoPlayer's decoder query surface, backed by desktop codec discovery."""
	@staticmethod
	def getDecoderInfos(mime_type, secure, tunneling):
		# These flags are accepted to preserve ExoPlayer's Java signature. The
		# desktop FFmpeg decoder facade has no secure or tunneled codec modes.
		if secure or tunneling:
			return []
		return [_DesktopExoPlayerCodecInfo(info.getName(), mime_type)
			for info in _DesktopMediaCodecList.getCodecInfos()
			if str(mime_type).lower() in info.getSupportedTypes()]


class _DesktopDefaultRenderersFactory(_JavaObject):
	"""Constructor and mutable fallback flag exposed for renderer hooks."""
	enableDecoderFallback: bool

	def __init__(self, *_args):
		self.enableDecoderFallback = False


class _DesktopViewTreeObserver:
	"""Python callback interface types; native layout observation is unavailable."""
	OnGlobalLayoutListener = _ViewTreeGlobalLayoutListener
	OnScrollChangedListener = _ViewTreeScrollChangedListener


class _DesktopApplication:
	def getApplicationContext(self): return self
	def getPackageName(self): return "org.telegram.messenger"


class _DesktopOnBackPressedCallback:
	def __init__(self, enabled):
		if type(enabled) is not bool:
			raise TypeError("OnBackPressedCallback enabled must be a boolean")
		self._enabled = enabled
		self._dispatcher = None

	def handleOnBackPressed(self):
		return None

	def isEnabled(self):
		return self._enabled

	def setEnabled(self, enabled):
		if type(enabled) is not bool:
			raise TypeError("OnBackPressedCallback enabled must be a boolean")
		self._enabled = enabled

	def remove(self):
		dispatcher, self._dispatcher = self._dispatcher, None
		if dispatcher is not None:
			dispatcher.removeCallback(self)


class _DesktopOnBackPressedDispatcher:
	def __init__(self, fallback=None):
		self._callbacks = []
		self._fallback = fallback

	def addCallback(self, owner, callback=None):
		# Android has ownerless and lifecycle-owner overloads.
		if callback is None:
			callback = owner
		if not isinstance(callback, _DesktopOnBackPressedCallback):
			raise TypeError("callback must be an OnBackPressedCallback")
		if callback._dispatcher is not None:
			callback.remove()
		callback._dispatcher = self
		self._callbacks.append(callback)
		return None

	def removeCallback(self, callback):
		try:
			self._callbacks.remove(callback)
		except ValueError:
			pass
		if callback._dispatcher is self:
			callback._dispatcher = None

	def removeAllCallbacks(self):
		for callback in self._callbacks:
			if callback._dispatcher is self:
				callback._dispatcher = None
		self._callbacks.clear()

	def hasEnabledCallbacks(self):
		return any(callback.isEnabled() for callback in self._callbacks)

	def onBackPressed(self):
		for callback in reversed(self._callbacks):
			if callback.isEnabled():
				callback.handleOnBackPressed()
				return True
		if self._fallback is not None:
			self._fallback()
		return False


class _DesktopActivity(_DesktopApplication):
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	RESULT_OK = -1
	RESULT_CANCELED = 0
	PERMISSION_GRANTED = 0
	PERMISSION_DENIED = -1
	def __init__(self): self._content_view = None; self._finishing = False; self._fragment_manager = None; self._window = _DesktopWindow(); self._on_back_pressed_dispatcher = _DesktopOnBackPressedDispatcher(self.finish)
	def onCreate(self, *_args): return None
	def onStart(self): return None
	def onResume(self): return None
	def onPause(self): return None
	def onStop(self): return None
	def onDestroy(self): return None
	def setContentView(self, view): self._content_view = view
	def getContentView(self): return self._content_view
	def findViewById(self, view_id): return self._content_view.findViewById(view_id) if self._content_view is not None else None
	def finish(self): self._finishing = True; self._on_back_pressed_dispatcher.removeAllCallbacks()
	def isFinishing(self): return self._finishing
	def isDestroyed(self): return self._finishing
	def getApplication(self): return self
	def getApplicationContext(self): return self
	def getWindow(self): return self._window
	def getOnBackPressedDispatcher(self): return self._on_back_pressed_dispatcher
	def onBackPressed(self): return self._on_back_pressed_dispatcher.onBackPressed()
	def checkSelfPermission(self, permission): return _DesktopPackageManager.checkPermission(permission, self.getPackageName())
	def requestPermissions(self, permissions, request_code): self._last_permission_request = (list(permissions), int(request_code))
	def shouldShowRequestPermissionRationale(self, _permission): return False
	def getFragmentManager(self):
		if self._fragment_manager is None: self._fragment_manager = _DesktopFragmentManager(self)
		return self._fragment_manager


class _DesktopFragment:
	def __init__(self): self._activity = None; self._arguments = None; self._view = None; self._added = False
	def setArguments(self, arguments): self._arguments = arguments
	def getArguments(self): return self._arguments
	def getActivity(self): return self._activity
	def getContext(self): return self._activity
	def getView(self): return self._view
	def onAttach(self, activity): self._activity = activity
	def onCreate(self, *_args): return None
	def onCreateView(self, *_args): return self._view
	def onViewCreated(self, *_args): return None
	def onStart(self): return None
	def onResume(self): return None
	def onPause(self): return None
	def onStop(self): return None
	def onDestroyView(self): self._view = None
	def onDestroy(self): return None
	def isAdded(self): return self._added


class _DesktopFragmentTransaction:
	def __init__(self, manager): self._manager = manager; self._ops = []
	def add(self, container_id, fragment, *_args): self._ops.append(("add", fragment)); return self
	def replace(self, container_id, fragment, *_args): self._ops.append(("replace", fragment)); return self
	def remove(self, fragment): self._ops.append(("remove", fragment)); return self
	def addToBackStack(self, *_args): return self
	def commit(self):
		for operation, fragment in self._ops:
			if operation in ("add", "replace"):
				fragment._activity = self._manager.activity; fragment._added = True
				self._manager.fragments.append(fragment)
			elif fragment in self._manager.fragments:
				fragment._added = False; self._manager.fragments.remove(fragment)
		return len(self._manager.fragments)
	def commitNow(self): return self.commit()


class _DesktopFragmentManager:
	def __init__(self, activity=None): self.activity = activity; self.fragments = []
	def beginTransaction(self): return _DesktopFragmentTransaction(self)
	def findFragmentById(self, _fragment_id): return self.fragments[-1] if self.fragments else None
	def findFragmentByTag(self, tag): return next((f for f in self.fragments if getattr(f, "tag", None) == tag), None)
	def getFragments(self): return list(self.fragments)


class _DesktopFragmentActivity(_DesktopActivity):
	def getSupportFragmentManager(self): return self.getFragmentManager()


class _DesktopDialogFragment(_DesktopFragment):
	def __init__(self): super().__init__(); self._dialog = _DesktopDialog()
	def show(self, manager, tag=None): self.tag = tag; self._dialog.show(); self._added = True; return self
	def dismiss(self): self._dialog.dismiss(); self._added = False
	def getDialog(self): return self._dialog


class _DesktopDialog:
	class Builder:
		def __init__(self, *_args):
			self._dialog = _DesktopDialog()
		def setView(self, view): self._dialog.setContentView(view); return self
		def setTitle(self, _title): return self
		def setMessage(self, _message): return self
		def setPositiveButton(self, *_args): return self
		def setNegativeButton(self, *_args): return self
		def setNeutralButton(self, *_args): return self
		def setCancelable(self, _value): return self
		def create(self): return self._dialog
		def show(self): self._dialog.show(); return self._dialog

	def __init__(self, *_args): self._showing = False; self._content = None
	def setContentView(self, view): self._content = view
	def show(self): self._showing = True
	def dismiss(self): self._showing = False
	def cancel(self): self.dismiss()
	def isShowing(self): return self._showing
	def getWindow(self): return None


class _DesktopService(_DesktopApplication):
	START_STICKY = 1
	START_NOT_STICKY = 2
	START_REDELIVER_INTENT = 3
	def __init__(self):
		self._stopped = False
		self._foreground = None
	def onCreate(self): return None
	def onStartCommand(self, *_args): return self.START_NOT_STICKY
	def onBind(self, _intent): return None
	def onUnbind(self, _intent): return False
	def onDestroy(self): self._stopped = True
	def stopSelf(self): self._stopped = True
	def stopSelfResult(self, _start_id): self.stopSelf(); return True
	def startForeground(self, notification_id, notification):
		self._foreground = (int(notification_id), notification)
	def stopForeground(self, _remove_notification=True): self._foreground = None
	def getApplicationContext(self): return ApplicationLoader.applicationContext


class _DesktopNotification:
	class BigTextStyle:
		def __init__(self): self.values = {}
		def bigText(self, value): self.values["big_text"] = str(value); return self
		def setBigContentTitle(self, value): self.values["big_title"] = str(value); return self
		def setSummaryText(self, value): self.values["summary"] = str(value); return self

	class Builder:
		def __init__(self, *_args): self.values = {}
		def setContentTitle(self, value): self.values["title"] = str(value); return self
		def setContentText(self, value): self.values["text"] = str(value); return self
		def setSmallIcon(self, value): self.values["icon"] = value; return self
		def setContentIntent(self, value): self.values["content_intent"] = value; return self
		def setDeleteIntent(self, value): self.values["delete_intent"] = value; return self
		def setAutoCancel(self, value): self.values["auto_cancel"] = bool(value); return self
		def setOngoing(self, value): self.values["ongoing"] = bool(value); return self
		def setPriority(self, value): self.values["priority"] = int(value); return self
		def setChannelId(self, value): self.values["channel_id"] = str(value); return self
		def setWhen(self, value): self.values["when"] = int(value); return self
		def setShowWhen(self, value): self.values["show_when"] = bool(value); return self
		def setOnlyAlertOnce(self, value): self.values["only_alert_once"] = bool(value); return self
		def setSubText(self, value): self.values["sub_text"] = str(value); return self
		def setNumber(self, value): self.values["number"] = int(value); return self
		def setStyle(self, value): self.values["style"] = value; return self
		def build(self): return _DesktopNotification(self.values)
	def __init__(self, values=None): self.values = values or {}


class _DesktopNotificationChannel:
	def __init__(self, channel_id, name, importance):
		self.id = str(channel_id)
		self.name = str(name)
		self.importance = int(importance)
		self.description = None
		self._show_badge = True
	def getId(self): return self.id
	def getName(self): return self.name
	def getImportance(self): return self.importance
	def setDescription(self, description): self.description = description
	def getDescription(self): return self.description
	def setShowBadge(self, show): self._show_badge = bool(show)
	def canShowBadge(self): return self._show_badge


class _DesktopNotificationManager:
	IMPORTANCE_DEFAULT = 3
	IMPORTANCE_LOW = 2
	IMPORTANCE_HIGH = 4
	_notifications = {}
	_channels = {}
	def notify(self, notification_id, notification):
		self._notifications[int(notification_id)] = notification
		values = getattr(notification, "values", {})
		text = values.get("text", "")
		style = values.get("style")
		if style is not None:
			text = getattr(style, "values", {}).get("big_text", text)
		title = values.get("title")
		if title:
			text = f"{title}\n{text}" if text else str(title)
		if text:
			from desktop_effects import emit_effect
			emit_effect({"type": "bulletin", "text": str(text), "kind": "info",
				"duration": 3500})
	def cancel(self, notification_id): self._notifications.pop(int(notification_id), None)
	def cancelAll(self): self._notifications.clear()
	def getActiveNotifications(self): return list(self._notifications.items())
	def createNotificationChannel(self, channel):
		self._channels[channel.getId()] = channel
		return channel
	def getNotificationChannel(self, channel_id): return self._channels.get(str(channel_id))
	def deleteNotificationChannel(self, channel_id): self._channels.pop(str(channel_id), None)


class _DesktopPendingIntent:
	FLAG_UPDATE_CURRENT = 0x08000000
	FLAG_IMMUTABLE = 0x04000000
	FLAG_CANCEL_CURRENT = 0x10000000
	FLAG_ONE_SHOT = 0x40000000
	def __init__(self, context=None, intent=None, kind="activity"):
		self.context = context
		self.intent = intent
		self.kind = kind
	@classmethod
	def getActivity(cls, context, _request_code, intent, _flags=0):
		return cls(context, intent, "activity")
	@classmethod
	def getService(cls, context, _request_code, intent, _flags=0):
		return cls(context, intent, "service")
	@classmethod
	def getBroadcast(cls, context, _request_code, intent, _flags=0):
		return cls(context, intent, "broadcast")
	def send(self):
		if self.context is None or self.intent is None:
			return None
		if self.kind == "broadcast":
			return self.context.sendBroadcast(self.intent)
		if self.kind == "service":
			return self.context.startService(self.intent)
		return self.context.startActivity(self.intent)


class _DesktopRecyclerListView:
	"""Callback interface subset used by Telegram RecyclerListView plugins."""
	OnItemClickListener = _RecyclerListViewOnItemClickListener
	OnItemLongClickListener = _RecyclerListViewOnItemLongClickListener


class _DesktopUItem:
	_factories = []

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def __init__(self, kind, text=""):
		self.kind = kind
		self.text = str(text)
		self.view = None
		self.settingItem = None
		self.transparent = False

	@classmethod
	def asCustom(cls, view):
		if not callable(getattr(view, "serialize", None)):
			raise TypeError("UItem.asCustom requires a serializable Android View")
		item = cls("custom")
		item.view = view
		return item

	def setTransparent(self, value):
		if type(value) is not bool:
			raise TypeError("UItem transparent state must be a boolean")
		self.transparent = value
		return self

	def to_dict(self):
		return {"kind": self.kind, "text": self.text}

	@classmethod
	def asShadow(cls, text=""):
		return cls("shadow", text)

	@classmethod
	def ofFactory(cls, factory_class):
		item = cls("factory")
		item.factory_class = factory_class
		return item

	class UItemFactory:
		@classmethod
		def getClass(cls):
			return _JavaClassReflection(cls)

		@staticmethod
		def setup(factory):
			if factory not in _DesktopUItem._factories:
				_DesktopUItem._factories.append(factory)
			return factory


class _DesktopSettingsActivity:
	"""Reflection facade for Telegram's settings item insertion hooks."""
	__java_method_overloads__ = {
		"fillItems": ({"return": "void", "parameters": (
			"java.util.ArrayList",
			"org.telegram.ui.Components.UniversalAdapter")},)
	}

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def fillItems(self, *_args):
		return None

	class SettingCell:
		class Factory:
			@classmethod
			def getClass(cls):
				return _JavaClassReflection(cls)

			@staticmethod
			def of(item_id, icon_color, icon_background, icon_id, text):
				item = _DesktopUItem("settings", text)
				item.id = int(item_id)
				item.iconColor = int(icon_color)
				item.iconBgColor = int(icon_background)
				item.icon = int(icon_id)
				return item


class _DesktopCustomSettingFactory:
	def create(self, plugin, setting, args):
		return _DesktopUItem.ofFactory(type(self))

	def createView(self, context, list_view, current_account,
			class_guid, resources_provider):
		return None

	def bindView(self, view, item, divider, adapter, list_view):
		return False

	def onClick(self, plugin, item, view):
		return None

	def onLongClick(self, plugin, item, view):
		return False

	def attachedView(self, list_view, view, item):
		return None

	def isClickable(self):
		return False

	def isShadow(self):
		return False


class FileLoader:
	"""Account-bound file metadata and local-path helpers for plugins."""

	MEDIA_DIR_CACHE = 0
	MEDIA_DIR_IMAGE = 1
	MEDIA_DIR_AUDIO = 2
	MEDIA_DIR_VIDEO = 3
	MEDIA_DIR_FILES = 4

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	_instances = {}
	_loading = set()

	def __init__(self, account=0):
		self.account = account
		self._notification_observer = _FileLoaderNotificationObserver(account)
		center = NotificationCenter.getInstance(account)
		center.addObserver(self._notification_observer,
			NotificationCenter._id("fileLoaded"))
		center.addObserver(self._notification_observer,
			NotificationCenter._id("fileLoadFailed"))

	@classmethod
	def getInstance(cls, account=0):
		return _get_or_create_instance(cls, account)

	@staticmethod
	def _local_path(value):
		if value is None:
			return ""
		if isinstance(value, (str, os.PathLike)):
			return os.fspath(value)
		for name in ("attachPath", "attach_path", "file_path", "path"):
			path = getattr(value, name, None)
			if isinstance(path, (str, os.PathLike)) and os.fspath(path):
				return os.fspath(path)
		data = getattr(value, "_data", None)
		if isinstance(data, dict):
			for name in ("attachPath", "attach_path", "file_path", "path"):
				path = data.get(name)
				if isinstance(path, (str, os.PathLike)) and os.fspath(path):
					return os.fspath(path)
		return ""

	def getPathToMessage(self, owner):
		owner = getattr(owner, "messageOwner", owner)
		return _DesktopFile(self._local_path(owner))

	def getPathToAttach(self, attachment, *_args):
		path = self._local_path(attachment)
		if path:
			return _DesktopFile(path)
		from file_utils import get_cache_dir
		name = self.fixFileName(self.getAttachFileName(attachment))
		if not name:
			name = str(self._document_id(attachment) or "attachment")
		return _DesktopFile(os.path.join(get_cache_dir(), "downloads", name))

	@staticmethod
	def getDirectory(*_args):
		from file_utils import get_cache_dir
		path = os.path.join(get_cache_dir(), "downloads")
		os.makedirs(path, exist_ok=True)
		return _DesktopFile(path)

	@staticmethod
	def getClosestPhotoSizeWithSize(sizes, side, *_args):
		if isinstance(side, bool) or not isinstance(side, (int, float)):
			raise TypeError("photo side must be numeric")
		best = None
		best_distance = None
		for photo_size in sizes or ():
			width = getattr(photo_size, "w", 0)
			height = getattr(photo_size, "h", 0)
			if isinstance(width, bool) or isinstance(height, bool):
				continue
			if not isinstance(width, (int, float)) or not isinstance(height, (int, float)):
				continue
			long_side = max(width, height)
			if long_side <= 0:
				continue
			distance = abs(long_side - side)
			if best is None or distance < best_distance:
				best, best_distance = photo_size, distance
		return best

	@classmethod
	def getAttachFileName(cls, attachment, *_args):
		name = cls.getDocumentFileName(attachment)
		if isinstance(name, str) and name:
			return cls.fixFileName(name) or str(
				getattr(attachment, "id", "attachment"))
		path = cls._local_path(attachment)
		if path:
			name = cls.fixFileName(os.path.basename(path))
			if name:
				return name
		sizes = getattr(attachment, "sizes", None)
		identifier = getattr(attachment, "id", None)
		if sizes and isinstance(identifier, int) and not isinstance(identifier, bool):
			largest = max((max(getattr(size, "w", 0), getattr(size, "h", 0))
				for size in sizes), default=0)
			selected = cls.getClosestPhotoSizeWithSize(sizes, largest)
			kind = getattr(selected, "type", "") if selected is not None else ""
			return f"{identifier}_{kind}.jpg" if kind else f"{identifier}.jpg"
		mime = getattr(attachment, "mime_type", "")
		extension = str(mime).partition("/")[2].split(";")[0]
		if not extension.isalnum() or len(extension) > 16:
			extension = ""
		if isinstance(identifier, bool) or not isinstance(identifier, int):
			raise TypeError("attachment must expose a file name or integer id")
		if extension:
			return f"{identifier}.{extension}"
		return str(identifier)

	@staticmethod
	def getExtensionByMimeType(mime_type):
		import mimetypes
		return mimetypes.guess_extension(str(mime_type or "").split(";", 1)[0]) or ""

	@classmethod
	def getFileExtension(cls, file):
		path = cls._local_path(file)
		name = os.path.basename(path) if path else cls.getDocumentFileName(file)
		return name.rsplit(".", 1)[-1] if "." in name else ""

	@staticmethod
	def fixFileName(name):
		return "".join(char for char in str(name or "")
			if char not in '<>:"/\\|?*' and ord(char) >= 32).strip(" .")

	@staticmethod
	def getDocumentFileName(document):
		name = getattr(document, "file_name", None)
		if isinstance(name, str) and name:
			return name
		for attribute in getattr(document, "attributes", ()) or ():
			name = getattr(attribute, "file_name", None)
			if isinstance(name, str) and name:
				return name
		return ""

	@staticmethod
	def _document_id(value):
		for _ in range(4):
			if value is None:
				return None
			if getattr(value, "document", None) is not None:
				value = value.document
				continue
			media = getattr(value, "media", None)
			if media is not None and getattr(media, "document", None) is not None:
				value = media.document
				continue
			owner = getattr(value, "messageOwner", None)
			if owner is not None:
				value = owner
				continue
			break
		ident = getattr(value, "id", None)
		if isinstance(ident, bool) or not isinstance(ident, int) or ident <= 0:
			return None
		return ident

	def loadFile(self, attachment=None, *_args, **_kwargs):
		ident = self._document_id(attachment)
		if ident is None:
			return None
		from desktop_effects import emit_effect
		path = self.getPathToAttach(attachment).getAbsolutePath()
		os.makedirs(os.path.dirname(path), exist_ok=True)
		name = os.path.basename(path)
		key = (self.account, name)
		expected = getattr(attachment, "size", 0)
		if isinstance(expected, bool) or not isinstance(expected, int):
			expected = 0
		if os.path.isfile(path) and (expected <= 0 or
				os.path.getsize(path) >= expected):
			return None
		if key in self._loading:
			return None
		self._loading.add(key)
		try:
			emit_effect({"type": "file_loader", "action": "load",
				"account": self.account, "document_id": str(ident),
				"file_path": path})
		except BaseException:
			self._loading.discard(key)
			raise
		return None

	def cancelLoadFile(self, attachment=None, *_args, **_kwargs):
		ident = self._document_id(attachment)
		if ident is None:
			return None
		name = self.getAttachFileName(attachment)
		self._loading.discard((self.account, name))
		from desktop_effects import emit_effect
		emit_effect({"type": "file_loader", "action": "cancel",
			"account": self.account, "document_id": str(ident)})
		return None

	def isLoadingFile(self, attachment=None, *_args):
		ident = self._document_id(attachment)
		if ident is None:
			return False
		key = (self.account, self.getAttachFileName(attachment))
		path = self.getPathToAttach(attachment).getAbsolutePath()
		if key in self._loading and os.path.isfile(path):
			expected = getattr(attachment, "size", 0)
			if isinstance(expected, bool) or not isinstance(expected, int) or expected <= 0:
				self._loading.discard(key)
			else:
				try:
					if os.path.getsize(path) >= expected:
						self._loading.discard(key)
				except OSError:
					pass
		return key in self._loading


class _FileLoaderNotificationObserver:
	def __init__(self, account):
		self.account = account

	def didReceivedNotification(self, notification_id, account, *args):
		if account != self.account or not args or not isinstance(args[0], str):
			return
		if notification_id in {
			NotificationCenter._id("fileLoaded"),
			NotificationCenter._id("fileLoadFailed"),
		}:
			FileLoader._loading.discard((account, args[0]))


class _DesktopDownloadController:
	"""Read-only DownloadController subset backed by Desktop auto-download rules."""
	@classmethod
	def getName(cls):
		return "org.telegram.messenger.DownloadController"

	__java_method_overloads__ = {
		"canDownloadMedia": (
			{"return": "boolean", "parameters": (
				"org.telegram.messenger.MessageObject",),
				"declaring_class": "org.telegram.messenger.DownloadController"},
			{"return": "boolean", "parameters": ("int", "long"),
				"declaring_class": "org.telegram.messenger.DownloadController"},
		)
	}

	AUTODOWNLOAD_TYPE_PHOTO = 1
	AUTODOWNLOAD_TYPE_AUDIO = 2
	AUTODOWNLOAD_TYPE_VIDEO = 4
	AUTODOWNLOAD_TYPE_DOCUMENT = 8

	_instances = {}
	_TYPES = {
		AUTODOWNLOAD_TYPE_PHOTO: "photo",
		AUTODOWNLOAD_TYPE_AUDIO: "audio",
		AUTODOWNLOAD_TYPE_VIDEO: "video",
		AUTODOWNLOAD_TYPE_DOCUMENT: "document",
	}

	def __init__(self, account):
		self.account = account

	@classmethod
	def getInstance(cls, account=None):
		if account is None:
			account = get_selected_account()
		_validate_account(account, "DownloadController")
		return _get_or_create_instance(cls, account)

	def _settings(self):
		context = _peer_context_for_account(self.account)
		rows = context.get("auto_download_settings", [])
		source = context.get("auto_download_source", 0)
		if not isinstance(rows, (list, tuple)):
			return {}
		if (isinstance(source, bool) or not isinstance(source, int)
			or source < 0 or source >= len(rows)):
			return {}
		row = rows[source]
		if not isinstance(row, dict):
			return {}
		override = context.get("auto_download_peer_override", 0)
		if isinstance(override, bool) or not isinstance(override, int):
			override = 0
		if override == 2:
			return {key: 0 for key in self._TYPES.values()}
		if override == 1:
			return {
				"photo": row.get("photo") or 12 * 1024 * 1024,
				"video": row.get("video") or 50 * 1024 * 1024,
				"audio": 0,
				"document": row.get("document") or (
					0 if source == 2 else 12 * 1024 * 1024),
			}
		return row

	def getCurrentDownloadMask(self):
		row = self._settings()
		mask = 0
		for flag, key in self._TYPES.items():
			limit = row.get(key, 0)
			if (isinstance(limit, int) and not isinstance(limit, bool)
				and limit > 0):
				mask |= flag
		return mask

	def canDownloadMedia(self, media_type, size=None):
		if size is None and not isinstance(media_type, int):
			message = media_type
			owner = getattr(message, "messageOwner", None)
			media = getattr(owner, "media", None)
			if media is None:
				return False
			if media.__class__.__name__ == "TL_messageMediaPhoto":
				media_type = self.AUTODOWNLOAD_TYPE_PHOTO
			elif media.__class__.__name__ == "TL_messageMediaDocument":
				document = getattr(media, "document", None)
				attributes = getattr(document, "attributes", ())
				attribute_names = {
					getattr(item.__class__, "__name__", "")
					for item in (attributes or ())
				}
				if getattr(document, "is_voice", False) or getattr(
						document, "is_music", False) or any(
						"Audio" in name for name in attribute_names):
					media_type = self.AUTODOWNLOAD_TYPE_AUDIO
				elif getattr(document, "is_animation", False) or getattr(
						document, "is_round_video", False) or any(
						"Video" in name or "Animated" in name
						for name in attribute_names):
					media_type = self.AUTODOWNLOAD_TYPE_VIDEO
				else:
					media_type = self.AUTODOWNLOAD_TYPE_DOCUMENT
			else:
				return False
			size = getattr(getattr(media, "document", None), "size", 0) or 0
		if (isinstance(media_type, bool) or not isinstance(media_type, int)
			or isinstance(size, bool) or not isinstance(size, (int, float))):
			raise TypeError("media type and size must be numeric")
		if not isinstance(size, int) and not size.is_integer():
			return False
		if size < 0:
			return False
		key = self._TYPES.get(media_type)
		if key is None:
			return False
		limit = self._settings().get(key, 0)
		return (isinstance(limit, int) and not isinstance(limit, bool)
			and limit > 0 and size <= limit)


class _DesktopPlayingMessage:
	"""Small MessageObject-shaped handle for the track active in Desktop."""

	def __init__(self, playback):
		self.id = playback["message_id"]
		self.dialog_id = playback["peer_id"]
		self.type = playback["type"]
		position = max(0, playback.get("position_ms", 0))
		duration = max(0, playback.get("duration_ms", 0))
		self.audioProgress = position / duration if duration else 0.
		self.audioProgressSec = int(position / 1000)
		self.audioPlayerDuration = int(duration / 1000)
		self.messageOwner = SimpleNamespace(
			id=self.id, dialog_id=self.dialog_id)

	def getId(self):
		return self.id

	def getDialogId(self):
		return self.dialog_id

	def getDuration(self):
		return self.audioPlayerDuration

	def isVoice(self):
		return self.type == 1

	def isMusic(self):
		return self.type == 2

	def isVideo(self):
		return self.type == 3


class _DesktopMediaController:
	"""Global media controls mapped to Desktop's active streamed track."""

	_instance = None

	@classmethod
	def getInstance(cls, *_args):
		if cls._instance is None:
			cls._instance = cls()
		return cls._instance

	@staticmethod
	def _playback():
		peer_context = get_peer_context()
		account = peer_context.get("_ayu_account")
		if isinstance(account, bool) or not isinstance(account, int):
			try:
				account = get_selected_account()
			except RuntimeError:
				account = None
		if account is not None:
			live = get_account_context(account).get("media_playback")
			if isinstance(live, dict):
				return live
		playback = peer_context.get("media_playback", {})
		return playback if isinstance(playback, dict) else {}

	@classmethod
	def _matches(cls, message):
		playback = cls._playback()
		if not playback or message is None:
			return False
		try:
			message_id = message.getId()
			peer_id = message.getDialogId()
		except (AttributeError, TypeError, KeyError):
			return False
		return (not isinstance(message_id, bool)
			and not isinstance(peer_id, bool)
			and message_id == playback.get("message_id")
			and peer_id == playback.get("peer_id"))

	def getPlayingMessageObject(self):
		playback = self._playback()
		if not playback.get("playing") and not playback.get("paused"):
			return None
		if not playback.get("message_id") or not playback.get("peer_id"):
			return None
		return _DesktopPlayingMessage(playback)

	def getCurrentPosition(self):
		return max(0, self._playback().get("position_ms", 0))

	def getDuration(self):
		return max(0, self._playback().get("duration_ms", 0))

	def isPlayingMessage(self, message):
		return self._matches(message) and bool(
			self._playback().get("playing") or self._playback().get("paused"))

	def isMessagePaused(self, message=None):
		playback = self._playback()
		return bool(playback.get("paused") and (
			message is None or self._matches(message)))

	def _control(self, operation, message=None, **values):
		playback = self._playback()
		if not playback or not (playback.get("playing") or playback.get("paused")):
			return False
		if message is not None and not self._matches(message):
			return False
		from desktop_effects import emit_effect
		effect = {"type": "media_controller", "operation": operation,
			"media_type": playback.get("type")}
		effect.update(values)
		emit_effect(effect)
		return True

	def playMessage(self, message=None):
		return self._control("play", message)

	def pauseMessage(self, message=None):
		return self._control("pause", message)

	def seekToProgress(self, message, progress):
		if (isinstance(progress, bool) or not isinstance(progress, (int, float))
			or not math.isfinite(progress) or progress < 0 or progress > 1):
			raise ValueError("progress must be a finite number from 0 to 1")
		return self._control("seek", message, progress=float(progress))

	def setPlaybackSpeed(self, speed):
		if (isinstance(speed, bool) or not isinstance(speed, (int, float))
			or not math.isfinite(speed) or speed < .25 or speed > 4):
			raise ValueError("playback speed must be from 0.25 to 4")
		return self._control("speed", speed=float(speed))


class _DesktopMediaDataController:
	_instances = {}

	def __init__(self, account=0):
		self.account = account

	@classmethod
	def getInstance(cls, account=0):
		return _get_or_create_instance(cls, account)

	@staticmethod
	def setPlaceholderImageByIndex(view, sticker_set_name, sticker_index, size):
		setter = getattr(view, "setImageToken", None)
		if callable(setter):
			setter(sticker_set_name, sticker_index, size)

	@staticmethod
	def setPlaceholderImage(view, *_args):
		return None

	def getStickerSet(self, sticker_set, _cache_type=0, _force=False, callback=None):
		"""Bridge Telegram's sticker-set lookup used by Elyx plugins.

		Android delivers the result through ``Utilities.Callback``.  Desktop sends
		the equivalent MTProto request through the existing account bridge and
		keeps the callback shape intact.
		"""
		from client_utils import send_request
		from org.telegram.tgnet import TLRPC
		request = TLRPC.TL_messages_getStickerSet()
		request.stickerset = sticker_set
		request.hash = 0
		if callback is None:
			return send_request(request, lambda _response, _error: None,
				account=self.account)
		run = getattr(callback, "run", None)
		if not callable(run):
			raise TypeError("sticker callback must implement run(sticker_set)")
		return send_request(request,
			lambda response, _error: run(response), account=self.account)

	def loadStickersByEmojiOrName(self, sticker_name, _allow_cache=False,
			_force=False):
		from client_utils import send_request
		from org.telegram.tgnet import TLRPC
		request = TLRPC.TL_messages_getStickerSet()
		request.stickerset = TLRPC.TL_inputStickerSetShortName(str(sticker_name))
		request.hash = 0
		return send_request(request, lambda _response, _error: None,
			account=self.account)


MediaDataController = _DesktopMediaDataController


class _DesktopJavaCollection(list):
	def toArray(self):
		return list(self)


class _DesktopPluginMap(_JavaMap):
	"""Java Map view used by exteraGram's plugin controller API."""


class _DesktopPluginQueue:
	def postRunnable(self, runnable):
		callback = getattr(runnable, "run", None)
		if not callable(callback):
			raise TypeError("pluginsQueue expects a Runnable")
		return callback()


class _DesktopPluginValidationResult:
	def __init__(self, plugin=None, error=None):
		self.plugin = plugin
		self.error = error

	def getPlugin(self):
		return self.plugin

	def getError(self):
		return self.error


class _DesktopPluginMetadata:
	def __init__(self, metadata):
		for key in ("id", "name", "description", "author", "version", "icon"):
			setattr(self, key, metadata.get(key, "") or "")

	def getId(self): return self.id
	def getName(self): return self.name
	def getDescription(self): return self.description
	def getAuthor(self): return self.author
	def getVersion(self): return self.version


class _DesktopPythonPluginsEngine:
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def __init__(self, controller):
		self._controller = controller
		self.debuggerListener = None

	def setDebuggerListener(self, listener):
		self.debuggerListener = listener

	def validatePluginFromFile(self, file_path):
		try:
			from metadata import inspect_source
			path = str(file_path)
			if not path.lower().endswith((".plugin", ".py")):
				return _DesktopPluginValidationResult(error="Unsupported Python plugin file")
			inspection = inspect_source(Path(path))
			if inspection.warnings:
				return _DesktopPluginValidationResult(
					error="; ".join(inspection.warnings))
			return _DesktopPluginValidationResult(
				_DesktopPluginMetadata(inspection.metadata))
		except Exception as error:
			return _DesktopPluginValidationResult(
				error=f"{type(error).__name__}: {error}")

	def loadPluginFromFile(self, file_path, plugin_metadata=None,
			callback=None, delegate=None):
		try:
			runtime = self._controller._runtime
			if runtime is None:
				raise RuntimeError("Python plugin engine is not active")
			# Dependency installation is handled synchronously by PluginRuntime.
			# Android supplies a delegate for progress UI, while Desktop can still
			# complete the same install contract without requiring that Java object.
			runtime.load_plugin_from_file(
				file_path, self._controller._registry, plugin_metadata)
			result = None
		except Exception as error:
			result = f"{type(error).__name__}: {error}"
		if callback is not None:
			run = getattr(callback, "run", None)
			if not callable(run):
				raise TypeError("plugin callback must implement run(error)")
			run(result)
		return result


class _DesktopElyxEngine:
	def __init__(self, controller):
		self._controller = controller

	def validatePluginFromFile(self, file_path):
		try:
			from metadata import inspect_source
			inspection = inspect_source(Path(str(file_path)))
			return _DesktopPluginValidationResult(
				_DesktopPluginMetadata(inspection.metadata))
		except Exception as error:
			return _DesktopPluginValidationResult(
				error=f"{type(error).__name__}: {error}")

	def loadPluginFromFile(self, file_path, plugin_metadata=None, callback=None,
			delegate=None):
		try:
			runtime = self._controller._runtime
			if runtime is None:
				raise RuntimeError("Elyx plugin engine is not active")
			runtime.load_plugin_from_file(
				file_path, self._controller._registry, plugin_metadata)
			result = None
		except Exception as error:
			result = f"{type(error).__name__}: {error}"
		if callback is not None:
			callback.run(result)
		return result

	def load_from_archive(self, plugin, _enabled, on_complete=None, on_error=None):
		try:
			runtime = self._controller._runtime
			if runtime is None:
				raise RuntimeError("Elyx plugin engine is not active")
			runtime.load_plugin_from_file(
				plugin.file_path, self._controller._registry)
			if callable(on_complete):
				on_complete()
			return None
		except Exception as error:
			if callable(on_error):
				on_error(f"{type(error).__name__}: {error}")
				return None
			if plugin.raise_errors:
				raise
			return error
		finally:
			archive = getattr(plugin, "plzip", None)
			close = getattr(archive, "close", None)
			if callable(close):
				close()

	def showInstallDialog(self, fragment, params):
		path = getattr(params, "file_path", None) or getattr(params, "path", None)
		if not path:
			raise ValueError("Elyx install dialog needs a plugin archive path")
		return self._controller.showInstallDialog(fragment, path, True)


class _DesktopRequiredPluginInfo:
	STATE_MISSING = 0
	STATE_DISABLED = 1
	STATE_OUTDATED = 2
	STATE_SATISFIED = 3

	def __init__(self, plugin_id):
		self.id = str(plugin_id)
		self.name = None
		self.requiredVersion = None
		self.currentVersion = None
		self.downloadUrl = None
		self.state = self.STATE_MISSING

	@property
	def isSatisfied(self):
		return self.state == self.STATE_SATISFIED

	def title(self):
		return self.name or self.id

	def subtitle(self):
		if self.state == self.STATE_DISABLED:
			return "Plugin disabled"
		if self.state == self.STATE_OUTDATED:
			return f"Installed {self.currentVersion or ''}, required {self.requiredVersion or ''}"
		if self.state == self.STATE_SATISFIED:
			return f"Version {self.currentVersion or ''}"
		return (f"Required version {self.requiredVersion}"
			if self.requiredVersion else "Plugin is missing")

	def actionText(self):
		return {
			self.STATE_DISABLED: "Enable",
			self.STATE_OUTDATED: "Update",
			self.STATE_SATISFIED: "Installed",
		}.get(self.state, "Download")

	def contentKey(self):
		return f"{self.state}|{self.name}|{self.currentVersion}|{self.requiredVersion}"


class _DesktopPluginRequirementsView:
	def __init__(self, context=None, *args):
		self.context = context
		self.requirements = []
		self.visibility = True

	def setRequirements(self, requirements):
		self.requirements = list(requirements or [])
		self.visibility = bool(self.requirements)
		return self

	@staticmethod
	def requirementName(requirement):
		value = str(requirement).strip()
		match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", value)
		if not match:
			return value
		name = match.group(0)
		extra = re.match(r"\[[A-Za-z0-9,._\s-]*\]", value[len(name):])
		return name + (extra.group(0) if extra else "")

	@staticmethod
	def requirementUrl(requirement):
		value = str(requirement).strip()
		if "://" in value:
			return None
		name = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", value)
		return f"https://pypi.org/project/{name.group(0)}/" if name else None


class _DesktopPluginCellDelegate:
	def sharePlugin(self):
		return None

	def openInExternalApp(self):
		return None

	def deletePlugin(self):
		return None

	def togglePlugin(self, _view=None):
		return None

	def openPluginSettings(self):
		return None

	def pinPlugin(self, _view=None):
		return None

	def canOpenInExternalApp(self):
		return True

	def onPluginClick(self, info):
		return None


class _DesktopPluginFileViewer:
	@staticmethod
	def openExternally(_fragment, archive, _name=None):
		path = getattr(archive, "path", archive)
		if isinstance(path, (str, os.PathLike)) and os.name == "nt":
			try:
				os.startfile(os.fspath(path))
			except OSError:
				return False
			return True
		return False


class _DesktopInstallPluginBottomSheet:
	class PluginInstallParams:
		def __init__(self, file_path, _from_plugin=False):
			self.file_path = str(file_path)
			self.from_plugin = bool(_from_plugin)


class _DesktopHeaderSetting:
	TYPE = "header"

	def __init__(self, text=None):
		self.text = text
		self.type = self.TYPE

	def __str__(self):
		return "" if self.text is None else str(self.text)


class _DesktopStarParticlesView(View):
	def __init__(self, *_args, **_kwargs):
		# exteraGram creates this view for optional premium decoration.  Desktop
		# keeps the view contract and lets the surrounding layout continue even
		# though native particle rendering is unavailable.
		super().__init__(_args[0] if _args else _kwargs.get("context"))
		self.particles_enabled = False

	def start(self):
		self.particles_enabled = True
		return self

	def stop(self):
		self.particles_enabled = False
		return self


class _DesktopPluginsController:
	_instance = None
	pluginsQueue = _DesktopPluginQueue()

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def __init__(self):
		self.plugins = _DesktopPluginMap()
		from file_utils import get_plugins_dir
		self.pluginsDir = _DesktopFile(get_plugins_dir())
		self._runtime = None
		self._registry = None
		self.engines = {"python": _DesktopPythonPluginsEngine(self)}
		self.elyx_engine = _DesktopElyxEngine(self)

	@classmethod
	def getInstance(cls):
		if cls._instance is None:
			cls._instance = cls()
		cls._instance._sync_plugins()
		return cls._instance

	@classmethod
	def getEngines(cls):
		return cls.getInstance().engines

	def _sync_plugins(self, include_registered=False):
		registry = self._registry
		if registry is None:
			return
		registered = set(registry.entries)
		for plugin_id, entry in registry.entries.items():
			loaded = (self._runtime._plugins.get(plugin_id)
				if self._runtime is not None else None)
			if loaded:
				self.plugins[plugin_id] = _DesktopPlugin(loaded[0])
			elif include_registered:
				self.plugins[plugin_id] = _DesktopRegisteredPlugin(
					plugin_id, entry.get("metadata", {}), self)
		for plugin_id in tuple(self.plugins):
			if plugin_id not in registered or (
					not include_registered and not self._runtime.is_loaded(plugin_id)):
				self.plugins.pop(plugin_id, None)

	def setPluginEnabled(self, plugin_id, enabled, callback=None):
		if type(enabled) is not bool:
			raise TypeError("enabled must be a boolean")
		if self._registry is None or self._runtime is None:
			raise RuntimeError("Plugin registry and runtime are not active")
		try:
			if enabled:
				self._registry.enable(plugin_id, self._runtime)
			else:
				self._registry.disable(plugin_id, self._runtime)
			result = None
		except Exception as error:
			result = f"{type(error).__name__}: {error}"
		self._sync_plugins()
		if callback is not None:
			run = getattr(callback, "run", None)
			if not callable(run):
				raise TypeError("plugin callback must implement run(error)")
			run(result)
		return result is None

	def deletePlugin(self, plugin_id, callback=None):
		if self._registry is None or self._runtime is None:
			raise RuntimeError("Plugin registry and runtime are not active")
		removed = self._registry.remove(plugin_id, self._runtime)
		self._sync_plugins()
		if callback is not None:
			run = getattr(callback, "run", None)
			if not callable(run):
				raise TypeError("plugin callback must implement run(error)")
			run(None if removed else "Plugin not found")
		return removed

	def getPluginPath(self, plugin_id):
		if self._registry is None:
			return None
		entry = self._registry.entries.get(plugin_id)
		return entry.get("path") if entry else None

	@classmethod
	def getPluginEngine(cls, file_path):
		if str(file_path).lower().endswith((".plugin", ".py")):
			return cls.getInstance().engines["python"]
		return None

	@classmethod
	def runOnPluginsQueue(cls, runnable):
		return cls.pluginsQueue.postRunnable(runnable)

	def _runtime_plugin(self, plugin_id):
		if not isinstance(plugin_id, str) or not plugin_id:
			raise TypeError("plugin id must be a non-empty string")
		runtime = self._runtime
		entry = getattr(runtime, "_plugins", {}).get(plugin_id) if runtime else None
		return entry[0] if entry else None

	def loadPluginSettings(self, plugin_id):
		"""Build the current portable settings rows for a loaded plugin."""
		plugin = self._runtime_plugin(plugin_id)
		if plugin is None:
			return None
		try:
			return self._runtime.settings(plugin_id)
		except (KeyError, RuntimeError):
			return None

	def getAllPluginSettings(self, plugin_id, to_java_map=True):
		plugin = self._runtime_plugin(plugin_id)
		if plugin is None:
			return None
		from copy import deepcopy
		from runtime import _plugin_scope
		with _plugin_scope(plugin):
			settings = deepcopy(plugin.export_settings())
		if not settings:
			return None if to_java_map else {}
		return settings

	def setPluginSetting(self, plugin_id, key, value):
		plugin = self._runtime_plugin(plugin_id)
		if plugin is None:
			return None
		from runtime import _plugin_scope
		with _plugin_scope(plugin):
			plugin.set_setting(key, value)
		return None

	def clearPluginSettings(self, plugin_id):
		plugin = self._runtime_plugin(plugin_id)
		if plugin is None:
			return None
		from runtime import _plugin_scope
		with _plugin_scope(plugin):
			plugin.import_settings({})
		return None

	def showInstallDialog(self, _fragment, file_path, _from_plugin=False):
		engine = self.getPluginEngine(file_path)
		if engine is None and str(file_path).lower().endswith(
				(".elyx", ".eaf", ".elyx.zip", ".eaf.zip")):
			engine = self.elyx_engine
		if engine is None:
			raise ValueError("No plugin engine supports this file")
		validation = engine.validatePluginFromFile(file_path)
		plugin = validation.getPlugin()
		if plugin is None:
			raise ValueError(validation.getError() or "Invalid plugin file")
		from ui.alert import AlertDialogBuilder
		dialog = AlertDialogBuilder()
		dialog.set_title("Install plugin")
		dialog.set_message(plugin.getName())
		def install(*_args):
			error = engine.loadPluginFromFile(file_path, plugin)
			if error:
				from desktop_effects import emit_effect
				emit_effect({"type": "bulletin", "text": error,
					"duration": 5000})
		dialog.set_positive_button("Install", install)
		dialog.set_negative_button("Cancel")
		return dialog.show()

	def loadRepository(self, repository_url):
		"""Load and validate an exteraGram HTTPS plugin catalog."""
		from plugin_repositories import RepositoryIndex
		return RepositoryIndex.load(repository_url)

	def installRepositoryPlugin(self, repository, plugin_id, enable=True):
		"""Install one verified catalog entry through the active runtime."""
		if not hasattr(repository, "plugin") or not hasattr(repository, "install"):
			raise TypeError("repository must be a validated RepositoryIndex")
		plugin = repository.plugin(plugin_id)
		if plugin is None:
			raise KeyError(f"Unknown repository plugin: {plugin_id}")
		if self._runtime is None or self._registry is None:
			raise RuntimeError("Python plugin engine is not active")
		return repository.install(plugin, self._registry, self._runtime,
			enable=bool(enable))

	def getRepositoryUpdates(self, repository):
		if self._registry is None:
			raise RuntimeError("Plugin registry is not active")
		updates = getattr(repository, "updates_for", None)
		if not callable(updates):
			raise TypeError("repository must be a validated RepositoryIndex")
		return updates(self._registry)


class _DesktopPlugin:
	"""Metadata model exposed by exteraGram's PluginsController API."""

	def __init__(self, plugin):
		self._plugin = plugin

	def getId(self):
		return self._plugin.id

	def getName(self):
		return self._plugin.name

	def getDescription(self):
		return self._plugin.description

	def getAuthor(self):
		return self._plugin.author

	def getVersion(self):
		return self._plugin.version

	def getPack(self):
		icon = self._plugin.icon
		if not isinstance(icon, str) or "/" not in icon:
			return None
		return icon.rsplit("/", 1)[0]

	def getIndex(self):
		icon = self._plugin.icon
		if not isinstance(icon, str) or "/" not in icon:
			return -1
		try:
			return int(icon.rsplit("/", 1)[1])
		except ValueError:
			return -1

	def isEnabled(self):
		"""Report whether this plugin is currently loaded by the Desktop runtime."""
		controller = _DesktopPluginsController.getInstance()
		runtime = controller._runtime
		if runtime is None:
			return False
		entry = runtime._plugins.get(self._plugin.id)
		return bool(entry and entry[0] is self._plugin)

	def hasError(self):
		"""Loaded plugins have no controller-level error state on Desktop."""
		return False

	def getError(self):
		return None


class _DesktopRegisteredPlugin:
	"""Metadata view for registered plugins that are currently disabled."""

	def __init__(self, plugin_id, metadata, controller):
		self._id = plugin_id
		self._metadata = metadata if isinstance(metadata, dict) else {}
		self._controller = controller

	def getId(self): return self._id
	def getName(self): return self._metadata.get("name", self._id)
	def getDescription(self): return self._metadata.get("description", "")
	def getAuthor(self): return self._metadata.get("author", "")
	def getVersion(self): return self._metadata.get("version", "")
	def getError(self): return None
	def hasError(self): return False
	def isEnabled(self):
		runtime = self._controller._runtime
		return bool(runtime and runtime.is_loaded(self._id))


class AndroidUtilities:
	TYPEFACE_ROBOTO_MEDIUM = "fonts/rmedium.ttf"
	TYPEFACE_ROBOTO_EXTRA_BOLD = "fonts/rextrabold.ttf"
	TYPEFACE_ROBOTO_MEDIUM_ITALIC = "fonts/rmediumitalic.ttf"
	TYPEFACE_ROBOTO_MONO = "fonts/rmono.ttf"

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	@staticmethod
	def getTypeface(asset_name):
		if not isinstance(asset_name, str) or not asset_name:
			raise TypeError("AndroidUtilities.getTypeface expects a font asset name")
		return asset_name

	@staticmethod
	def bold():
		return _DesktopTypeface.create(_DesktopTypeface.DEFAULT,
			_DesktopTypeface.BOLD)

	@staticmethod
	def getPhotoSize(is_big=False):
		if type(is_big) is not bool:
			raise TypeError("AndroidUtilities.getPhotoSize expects a boolean")
		return 1280 if is_big else 800

	@staticmethod
	def notifyDataSetChanged(view):
		if view is None:
			return False
		adapter = view.getAdapter() if callable(getattr(view, "getAdapter", None)) else None
		callback = getattr(adapter, "notifyDataSetChanged", None)
		if callable(callback):
			callback()
			return True
		callback = getattr(view, "notifyDataSetChanged", None)
		if callable(callback):
			callback()
			return True
		return False

	@staticmethod
	def openSharing(_fragment, text):
		if not isinstance(text, str):
			raise TypeError("AndroidUtilities.openSharing text must be a string")
		from desktop_effects import emit_effect
		emit_effect({"type": "share_text", "text": text})
		return True

	_callbacks = {}
	__java_method_signatures__ = {
		"openForView": {
			"return": "boolean",
			"parameters": (
				"java.io.File", "java.lang.String", "java.lang.String",
				"android.app.Activity",
				"org.telegram.ui.ActionBar.Theme$ResourcesProvider", "boolean"),
			"declaring_class": "org.telegram.messenger.AndroidUtilities",
		}
	}

	@staticmethod
	def openForView(file, filename, mime_type, activity, resources_provider, force):
		"""Android file-open entry point used by hooks such as Packit's AFP handler."""
		return True

	@staticmethod
	def _run(runnable):
		callback = getattr(runnable, "run", None)
		if callable(callback):
			return callback()
		if callable(runnable):
			return runnable()
		raise TypeError("runOnUIThread requires a Runnable or callable")

	@classmethod
	def runOnUIThread(cls, runnable, delay=0):
		from android_utils import run_on_ui_thread
		entry = {"runnable": runnable, "handle": None}
		def invoke():
			try:
				return cls._run(runnable)
			finally:
				entries = cls._callbacks.get(id(runnable), [])
				if entry in entries:
					entries.remove(entry)
				if not entries:
					cls._callbacks.pop(id(runnable), None)
		entry["handle"] = run_on_ui_thread(invoke, delay=delay)
		cls._callbacks.setdefault(id(runnable), []).append(entry)
		return None

	@classmethod
	def cancelRunOnUIThread(cls, runnable):
		entries = cls._callbacks.pop(id(runnable), [])
		for entry in entries:
			if entry["runnable"] is runnable and entry["handle"] is not None:
				entry["handle"].cancel()
		return None

	@staticmethod
	def dp(value):
		return value

	@staticmethod
	def addToClipboard(text):
		if not isinstance(text, str):
			raise TypeError("Clipboard text must be a string")
		_DesktopClipboard._text = text
		from desktop_effects import emit_effect
		emit_effect({"type": "clipboard", "text": text})
		return True


AndroidUtilities.decelerateInterpolator = _DesktopDecelerateInterpolator()


class _JavaRunnable:
	def run(self):
		raise NotImplementedError


class _JavaThread:
	MIN_PRIORITY = 1
	NORM_PRIORITY = 5
	MAX_PRIORITY = 10

	def __init__(self, target=None, name=None):
		if target is not None and not callable(target) \
				and not callable(getattr(target, "run", None)):
			raise TypeError("Thread target must be callable or Runnable")
		self._target = target
		self._context = contextvars.copy_context()
		self._interrupted = threading.Event()
		self._thread = threading.Thread(target=self._entry, name=name)

	def _entry(self):
		self._context.run(self.run)

	def run(self):
		if self._target is None:
			return None
		callback = getattr(self._target, "run", None)
		return callback() if callable(callback) else self._target()

	def start(self):
		self._thread.start()

	def join(self, milliseconds=None):
		if milliseconds is None:
			self._thread.join()
			return None
		if isinstance(milliseconds, bool) or not isinstance(milliseconds, (int, float)):
			raise TypeError("Thread.join timeout must be numeric")
		if milliseconds < 0:
			raise ValueError("Thread.join timeout must be non-negative")
		self._thread.join(milliseconds / 1000)
		return None

	def isAlive(self):
		return self._thread.is_alive()

	def is_alive(self):
		return self.isAlive()

	def getName(self):
		return self._thread.name

	def setName(self, name):
		self._thread.name = str(name)

	def getId(self):
		return self._thread.ident or -1

	def setDaemon(self, daemon):
		self._thread.daemon = bool(daemon)

	def isDaemon(self):
		return self._thread.daemon

	def interrupt(self):
		self._interrupted.set()

	def isInterrupted(self):
		return self._interrupted.is_set()

	@staticmethod
	def sleep(milliseconds):
		if isinstance(milliseconds, bool) or not isinstance(milliseconds, (int, float)):
			raise TypeError("Thread.sleep duration must be numeric")
		if milliseconds < 0:
			raise ValueError("Thread.sleep duration must be non-negative")
		time.sleep(milliseconds / 1000)

	@staticmethod
	def yield_():
		time.sleep(0)

	@classmethod
	def currentThread(cls):
		thread = cls.__new__(cls)
		thread._thread = threading.current_thread()
		thread._target = None
		thread._context = contextvars.copy_context()
		thread._interrupted = threading.Event()
		return thread


class _JavaTimeUnit:
	_LONG_MIN = -(1 << 63)
	_LONG_MAX = (1 << 63) - 1
	_UNITS = (
		("NANOSECONDS", 1), ("MICROSECONDS", 1_000),
		("MILLISECONDS", 1_000_000), ("SECONDS", 1_000_000_000),
		("MINUTES", 60_000_000_000), ("HOURS", 3_600_000_000_000),
		("DAYS", 86_400_000_000_000),
	)

	def __init__(self, name, nanos_per_unit):
		self._name = name
		self._nanos_per_unit = nanos_per_unit

	@classmethod
	def values(cls):
		return [getattr(cls, name) for name, _factor in cls._UNITS]

	@classmethod
	def valueOf(cls, name):
		try:
			return getattr(cls, str(name))
		except AttributeError as error:
			raise ValueError(f"No TimeUnit named {name!r}") from error

	def name(self):
		return self._name

	def ordinal(self):
		return next(index for index, (name, _factor) in enumerate(self._UNITS)
			if name == self._name)

	def toNanos(self, duration): return self._scale(duration, self._nanos_per_unit)
	def toMicros(self, duration): return _JavaTimeUnit.MICROSECONDS.convert(duration, self)
	def toMillis(self, duration): return _JavaTimeUnit.MILLISECONDS.convert(duration, self)
	def toSeconds(self, duration): return _JavaTimeUnit.SECONDS.convert(duration, self)
	def toMinutes(self, duration): return _JavaTimeUnit.MINUTES.convert(duration, self)
	def toHours(self, duration): return _JavaTimeUnit.HOURS.convert(duration, self)
	def toDays(self, duration): return _JavaTimeUnit.DAYS.convert(duration, self)

	def convert(self, duration, source_unit):
		if isinstance(duration, bool) or not isinstance(duration, int):
			raise TypeError("TimeUnit duration must be an integer")
		if not isinstance(source_unit, _JavaTimeUnit):
			raise TypeError("source_unit must be a TimeUnit")
		numerator = source_unit._nanos_per_unit
		denominator = self._nanos_per_unit
		if numerator >= denominator:
			return self._clamp(duration * (numerator // denominator))
		divisor = denominator // numerator
		return self._clamp(abs(duration) // divisor * (-1 if duration < 0 else 1))

	def sleep(self, duration):
		if isinstance(duration, bool) or not isinstance(duration, int):
			raise TypeError("TimeUnit duration must be an integer")
		if duration > 0:
			time.sleep(min(self.toNanos(duration), self._LONG_MAX) / 1_000_000_000)

	def timedJoin(self, thread, duration):
		if isinstance(duration, bool) or not isinstance(duration, int):
			raise TypeError("TimeUnit duration must be an integer")
		if not isinstance(thread, _JavaThread):
			raise TypeError("timedJoin expects a java.lang.Thread")
		if duration > 0:
			thread._thread.join(duration * self._nanos_per_unit / 1_000_000_000)

	@classmethod
	def _scale(cls, duration, factor):
		if isinstance(duration, bool) or not isinstance(duration, int):
			raise TypeError("TimeUnit duration must be an integer")
		return cls._clamp(duration * factor)

	@classmethod
	def _clamp(cls, value):
		return min(max(value, cls._LONG_MIN), cls._LONG_MAX)

	def __str__(self):
		return self._name


for _time_unit_name, _time_unit_factor in _JavaTimeUnit._UNITS:
	setattr(_JavaTimeUnit, _time_unit_name,
		_JavaTimeUnit(_time_unit_name, _time_unit_factor))


class _JavaCallable:
	def call(self):
		raise NotImplementedError


class _JavaExecutionException(Exception):
	def __init__(self, cause):
		super().__init__(str(cause))
		self._cause = cause

	def getCause(self):
		return self._cause


class _JavaFuture:
	def __init__(self, future):
		self._future = future

	def cancel(self, mayInterruptIfRunning=False):
		return self._future.cancel()

	def isCancelled(self):
		return self._future.cancelled()

	def isDone(self):
		return self._future.done()

	def get(self, timeout=None, unit=None):
		if timeout is not None:
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("Future timeout must be numeric")
			if unit is not None and not isinstance(unit, _JavaTimeUnit):
				raise TypeError("Future timeout unit must be a TimeUnit")
			timeout = (timeout / 1000 if unit is None
				else timeout * unit._nanos_per_unit / 1_000_000_000)
		try:
			return self._future.result(timeout)
		except concurrent.futures.CancelledError:
			raise RuntimeError("Future was cancelled") from None
		except concurrent.futures.TimeoutError:
			raise TimeoutError("Future timed out") from None
		except BaseException as error:
			raise _JavaExecutionException(error) from error


class _JavaExecutorService:
	def __init__(self, max_workers, thread_name_prefix="plugin-executor"):
		self._executor = concurrent.futures.ThreadPoolExecutor(
			max_workers=max_workers, thread_name_prefix=thread_name_prefix)
		self._shutdown = False

	@staticmethod
	def _invoke(task):
		call = getattr(task, "call", None)
		if callable(call):
			return call()
		run = getattr(task, "run", None)
		if callable(run):
			return run()
		if callable(task):
			return task()
		raise TypeError("executor task must be callable, Runnable, or Callable")

	def submit(self, task, *args):
		if self._shutdown:
			raise RuntimeError("Executor has been shut down")
		if args:
			callback = getattr(task, "call", None) or getattr(task, "run", None)
			if not callable(callback):
				if not callable(task):
					raise TypeError("executor task must be callable")
				callback = task
			task = lambda: callback(*args)
		context = contextvars.copy_context()
		return _JavaFuture(self._executor.submit(
			lambda: context.run(self._invoke, task)))

	def execute(self, task):
		self.submit(task)
		return None

	def shutdown(self):
		if not self._shutdown:
			self._shutdown = True
			self._executor.shutdown(wait=False)

	def shutdownNow(self):
		self._shutdown = True
		self._executor.shutdown(wait=False, cancel_futures=True)
		return []

	def isShutdown(self):
		return self._shutdown

	def isTerminated(self):
		return (self._shutdown and all(not thread.is_alive()
			for thread in self._executor._threads))

	def awaitTermination(self, timeout, unit):
		if not self._shutdown:
			return False
		if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
			raise TypeError("termination timeout must be numeric")
		if not isinstance(unit, _JavaTimeUnit):
			raise TypeError("termination timeout unit must be a TimeUnit")
		seconds = max(0, timeout) * unit._nanos_per_unit / 1_000_000_000
		deadline = time.monotonic() + seconds
		for thread in tuple(self._executor._threads):
			thread.join(max(0, deadline - time.monotonic()))
		return self.isTerminated()


class _JavaExecutors:
	@staticmethod
	def newSingleThreadExecutor():
		return _JavaExecutorService(1)

	@staticmethod
	def newFixedThreadPool(count):
		if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
			raise ValueError("thread pool size must be a positive integer")
		return _JavaExecutorService(count)

	@staticmethod
	def newCachedThreadPool():
		return _JavaExecutorService(min(32, (os.cpu_count() or 1) + 4))


class _JavaAtomicBoolean:
	def __init__(self, value=False):
		if type(value) is not bool:
			raise TypeError("AtomicBoolean value must be boolean")
		self._value = value
		self._lock = threading.RLock()

	def get(self):
		with self._lock: return self._value

	def set(self, value):
		if type(value) is not bool: raise TypeError("value must be boolean")
		with self._lock: self._value = value

	lazySet = set

	def getAndSet(self, value):
		if type(value) is not bool: raise TypeError("value must be boolean")
		with self._lock:
			previous, self._value = self._value, value
			return previous

	def compareAndSet(self, expected, update):
		if type(expected) is not bool or type(update) is not bool:
			raise TypeError("expected and update must be boolean")
		with self._lock:
			if self._value is not expected: return False
			self._value = update
			return True

	weakCompareAndSet = compareAndSet

	def __bool__(self):
		return self.get()


class _JavaAtomicNumber:
	_BITS = 32

	def __init__(self, value=0):
		self._lock = threading.RLock()
		self._value = self._normalize(value)

	def _normalize(self, value):
		if isinstance(value, bool) or not isinstance(value, int):
			raise TypeError("atomic numeric value must be an integer")
		mask = (1 << self._BITS) - 1
		value &= mask
		return value - (1 << self._BITS) if value >= (1 << (self._BITS - 1)) else value

	def get(self):
		with self._lock: return self._value

	def set(self, value):
		value = self._normalize(value)
		with self._lock: self._value = value

	lazySet = set

	def getAndSet(self, value):
		value = self._normalize(value)
		with self._lock:
			previous, self._value = self._value, value
			return previous

	def compareAndSet(self, expected, update):
		expected, update = self._normalize(expected), self._normalize(update)
		with self._lock:
			if self._value != expected: return False
			self._value = update
			return True

	weakCompareAndSet = compareAndSet

	def getAndAdd(self, delta):
		delta = self._normalize(delta)
		with self._lock:
			previous = self._value
			self._value = self._normalize(previous + delta)
			return previous

	def addAndGet(self, delta):
		delta = self._normalize(delta)
		with self._lock:
			self._value = self._normalize(self._value + delta)
			return self._value

	def getAndIncrement(self): return self.getAndAdd(1)
	def incrementAndGet(self): return self.addAndGet(1)
	def getAndDecrement(self): return self.getAndAdd(-1)
	def decrementAndGet(self): return self.addAndGet(-1)

	def __int__(self): return self.get()
	def __index__(self): return self.get()
	def __repr__(self): return f"{type(self).__name__}({self.get()})"


class _JavaAtomicInteger(_JavaAtomicNumber):
	_BITS = 32


class _JavaAtomicLong(_JavaAtomicNumber):
	_BITS = 64


class _JavaAtomicReference:
	def __init__(self, value=None):
		self._value = value
		self._lock = threading.RLock()

	def get(self):
		with self._lock: return self._value

	def set(self, value):
		with self._lock: self._value = value

	lazySet = set

	def getAndSet(self, value):
		with self._lock:
			previous, self._value = self._value, value
			return previous

	def compareAndSet(self, expected, update):
		with self._lock:
			if self._value is not expected: return False
			self._value = update
			return True

	weakCompareAndSet = compareAndSet


class _JavaCountDownLatch:
	def __init__(self, count):
		if isinstance(count, bool) or not isinstance(count, int) or count < 0:
			raise ValueError("latch count must be a non-negative integer")
		self._count = count
		self._condition = threading.Condition()

	def countDown(self):
		with self._condition:
			if self._count > 0:
				self._count -= 1
				if self._count == 0:
					self._condition.notify_all()

	def getCount(self):
		with self._condition: return self._count

	def await_(self, timeout=None, unit=None):
		if timeout is not None:
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("latch timeout must be numeric")
			if unit is not None and not isinstance(unit, _JavaTimeUnit):
				raise TypeError("latch timeout unit must be a TimeUnit")
			seconds = (timeout / 1000 if unit is None else
				timeout * unit._nanos_per_unit / 1_000_000_000)
			deadline = time.monotonic() + max(seconds, 0)
		else:
			deadline = None
		with self._condition:
			while self._count:
				remaining = None if deadline is None else deadline - time.monotonic()
				if remaining is not None and remaining <= 0:
					return False
				self._condition.wait(remaining)
			return True

	def __getattr__(self, name):
		if name == "await":
			return self.await_
		raise AttributeError(name)


setattr(_JavaCountDownLatch, "await", _JavaCountDownLatch.await_)


class _JavaSemaphore:
	def __init__(self, permits, fair=False):
		if isinstance(permits, bool) or not isinstance(permits, int) or permits < 0:
			raise ValueError("semaphore permits must be a non-negative integer")
		if type(fair) is not bool:
			raise TypeError("fair must be a boolean")
		self._permits = permits
		self._condition = threading.Condition()
		self._fair = fair

	def acquire(self, permits=1):
		self._validate_permits(permits)
		with self._condition:
			while self._permits < permits:
				self._condition.wait()
			self._permits -= permits
			return None

	def tryAcquire(self, *args):
		if not args:
			permits, timeout, unit = 1, None, None
		elif len(args) == 1:
			permits, timeout, unit = args[0], None, None
		elif len(args) == 2 and isinstance(args[1], _JavaTimeUnit):
			permits, timeout, unit = 1, args[0], args[1]
		elif len(args) == 3:
			permits, timeout, unit = args
		else:
			raise TypeError("tryAcquire expects (), (permits), (timeout, unit), or (permits, timeout, unit)")
		self._validate_permits(permits)
		if timeout is not None:
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("semaphore timeout must be numeric")
			if unit is not None and not isinstance(unit, _JavaTimeUnit):
				raise TypeError("semaphore timeout unit must be a TimeUnit")
			seconds = (timeout / 1000 if unit is None else
				timeout * unit._nanos_per_unit / 1_000_000_000)
			deadline = time.monotonic() + max(seconds, 0)
		else:
			deadline = time.monotonic()
		with self._condition:
			while self._permits < permits:
				remaining = deadline - time.monotonic()
				if remaining <= 0:
					return False
				self._condition.wait(remaining)
			self._permits -= permits
			return True

	def release(self, permits=1):
		self._validate_permits(permits)
		with self._condition:
			self._permits += permits
			self._condition.notify_all()

	def availablePermits(self):
		with self._condition: return self._permits

	def drainPermits(self):
		with self._condition:
			previous, self._permits = self._permits, 0
			return previous

	@staticmethod
	def _validate_permits(permits):
		if isinstance(permits, bool) or not isinstance(permits, int) or permits <= 0:
			raise ValueError("permits must be a positive integer")


class _JavaReentrantLock:
	def __init__(self, fair=False):
		if type(fair) is not bool:
			raise TypeError("fair must be a boolean")
		self._fair = fair
		self._lock = threading.RLock()
		self._state_lock = threading.Lock()
		self._owner = None
		self._hold_count = 0

	def lock(self):
		self._lock.acquire()
		self._record_acquire()

	lockInterruptibly = lock

	def tryLock(self, *args):
		if not args:
			acquired = self._lock.acquire(blocking=False)
		elif len(args) == 2 and isinstance(args[1], _JavaTimeUnit):
			timeout, unit = args
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("lock timeout must be numeric")
			seconds = max(0, timeout) * unit._nanos_per_unit / 1_000_000_000
			acquired = self._lock.acquire(timeout=seconds)
		else:
			raise TypeError("tryLock expects () or (timeout, TimeUnit)")
		if acquired:
			self._record_acquire()
		return acquired

	def _record_acquire(self):
		owner = threading.get_ident()
		with self._state_lock:
			if self._owner == owner:
				self._hold_count += 1
			else:
				self._owner = owner
				self._hold_count = 1

	def unlock(self):
		owner = threading.get_ident()
		with self._state_lock:
			if self._owner != owner or self._hold_count == 0:
				raise RuntimeError("current thread does not hold this lock")
			self._hold_count -= 1
			if self._hold_count == 0:
				self._owner = None
		self._lock.release()

	def isLocked(self):
		with self._state_lock: return self._owner is not None

	def isHeldByCurrentThread(self):
		with self._state_lock: return self._owner == threading.get_ident()

	def getHoldCount(self):
		with self._state_lock:
			return self._hold_count if self._owner == threading.get_ident() else 0

	def newCondition(self):
		return _JavaCondition(self)

	def __enter__(self):
		self.lock()
		return self

	def __exit__(self, *_error):
		self.unlock()
		return False


class _JavaCondition:
	def __init__(self, lock):
		self._java_lock = lock
		self._condition = threading.Condition(lock._lock)

	def await_(self, timeout=None, unit=None):
		lock = self._java_lock
		owner = threading.get_ident()
		seconds = None
		if timeout is not None:
			if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
				raise TypeError("condition timeout must be numeric")
			if unit is not None and not isinstance(unit, _JavaTimeUnit):
				raise TypeError("condition timeout unit must be a TimeUnit")
			seconds = (timeout / 1000 if unit is None else
				timeout * unit._nanos_per_unit / 1_000_000_000)
		with lock._state_lock:
			if lock._owner != owner or lock._hold_count == 0:
				raise RuntimeError("current thread does not hold the associated lock")
			hold_count = lock._hold_count
			lock._owner = None
			lock._hold_count = 0
		try:
			signaled = self._condition.wait(seconds)
		finally:
			with lock._state_lock:
				lock._owner = owner
				lock._hold_count = hold_count
		return signaled if timeout is not None else None

	def awaitUninterruptibly(self):
		return self.await_()

	def awaitNanos(self, nanos_timeout):
		if isinstance(nanos_timeout, bool) or not isinstance(nanos_timeout, int):
			raise TypeError("awaitNanos timeout must be an integer")
		deadline = time.monotonic() + max(nanos_timeout, 0) / 1_000_000_000
		self.await_(nanos_timeout, _JavaTimeUnit.NANOSECONDS)
		return max(0, int((deadline - time.monotonic()) * 1_000_000_000))

	def signal(self):
		self._require_lock()
		self._condition.notify(1)

	def signalAll(self):
		self._require_lock()
		self._condition.notify_all()

	def _require_lock(self):
		if not self._java_lock.isHeldByCurrentThread():
			raise RuntimeError("current thread does not hold the associated lock")


setattr(_JavaCondition, "await", _JavaCondition.await_)


class _JavaConcurrentHashMap(_JavaMap):
	def __init__(self, initial=None, **values):
		super().__init__()
		self._concurrent_lock = threading.RLock()
		if initial is not None:
			self.update(initial)
		if values:
			self.update(values)

	@staticmethod
	def _validate_entry(key, value):
		if key is None or value is None:
			raise TypeError("ConcurrentHashMap does not allow null keys or values")

	def __getitem__(self, key):
		with self._concurrent_lock: return super().__getitem__(key)

	def __setitem__(self, key, value):
		self._validate_entry(key, value)
		with self._concurrent_lock: super().__setitem__(key, value)

	def __delitem__(self, key):
		with self._concurrent_lock: super().__delitem__(key)

	def __iter__(self):
		with self._concurrent_lock: return iter(tuple(super().keys()))

	def __len__(self):
		with self._concurrent_lock: return super().__len__()

	def __contains__(self, key):
		with self._concurrent_lock: return super().__contains__(key)

	def get(self, key, default=None):
		with self._concurrent_lock: return super().get(key, default)

	def getOrDefault(self, key, default):
		return self.get(key, default)

	def update(self, values=(), **kwargs):
		pairs = values.items() if hasattr(values, "items") else values
		with self._concurrent_lock:
			for key, value in pairs:
				self._validate_entry(key, value)
				super().__setitem__(key, value)
			for key, value in kwargs.items():
				self._validate_entry(key, value)
				super().__setitem__(key, value)

	def pop(self, key, *default):
		if len(default) > 1: raise TypeError("pop expected at most 2 arguments")
		with self._concurrent_lock:
			if key in self: return super().pop(key)
			if default: return default[0]
			raise KeyError(key)

	def setdefault(self, key, default=None):
		with self._concurrent_lock:
			if key in self: return super().__getitem__(key)
			self._validate_entry(key, default)
			super().__setitem__(key, default)
			return default

	def put(self, key, value):
		self._validate_entry(key, value)
		with self._concurrent_lock:
			previous = super().get(key)
			super().__setitem__(key, value)
			return previous

	def putIfAbsent(self, key, value):
		self._validate_entry(key, value)
		with self._concurrent_lock:
			previous = super().get(key)
			if key not in self: super().__setitem__(key, value)
			return previous

	def remove(self, key, *expected):
		with self._concurrent_lock:
			if key not in self: return False if expected else None
			previous = super().__getitem__(key)
			if expected:
				if len(expected) != 1: raise TypeError("remove expects key or key and value")
				if previous != expected[0]: return False
			super().__delitem__(key)
			return True if expected else previous

	def replace(self, key, *values):
		with self._concurrent_lock:
			if key not in self: return False if len(values) == 2 else None
			previous = super().__getitem__(key)
			if len(values) == 1:
				self._validate_entry(key, values[0])
				super().__setitem__(key, values[0])
				return previous
			if len(values) != 2: raise TypeError("replace expects key/value or key/old/new")
			old, new = values
			self._validate_entry(key, new)
			if previous != old: return False
			super().__setitem__(key, new)
			return True

	def computeIfAbsent(self, key, function):
		with self._concurrent_lock:
			if key in self: return super().__getitem__(key)
			value = function(key)
			if value is not None: self._validate_entry(key, value); super().__setitem__(key, value)
			return value

	def computeIfPresent(self, key, function):
		with self._concurrent_lock:
			if key not in self: return None
			value = function(key, super().__getitem__(key))
			if value is None: super().__delitem__(key)
			else: self._validate_entry(key, value); super().__setitem__(key, value)
			return value

	def compute(self, key, function):
		with self._concurrent_lock:
			previous = super().get(key)
			value = function(key, previous)
			if value is None: super().pop(key, None)
			else: self._validate_entry(key, value); super().__setitem__(key, value)
			return value

	def merge(self, key, value, function):
		self._validate_entry(key, value)
		with self._concurrent_lock:
			previous = super().get(key)
			result = value if previous is None else function(previous, value)
			if result is None: super().pop(key, None)
			else: self._validate_entry(key, result); super().__setitem__(key, result)
			return result

	def containsKey(self, key): return key in self
	def containsValue(self, value):
		with self._concurrent_lock: return value in super().values()
	def size(self): return len(self)
	def isEmpty(self): return not self
	def clear(self):
		with self._concurrent_lock: super().clear()
	def keySet(self):
		with self._concurrent_lock: return set(super().keys())
	def values(self):
		with self._concurrent_lock: return list(super().values())
	def items(self):
		with self._concurrent_lock: return list(super().items())
	def entrySet(self): return set(self.items())


class _UtilitiesCallback:
	def run(self, value):
		raise NotImplementedError


class _UtilitiesCallback2:
	def run(self, first, second):
		raise NotImplementedError


class _UtilitiesCallback3:
	def run(self, first, second, third):
		raise NotImplementedError


class _UtilitiesCallbackReturn:
	def run(self, value):
		raise NotImplementedError


class _UtilitiesCallback2Return:
	def run(self, first, second):
		raise NotImplementedError


class _UtilitiesCallback3Return:
	def run(self, first, second, third):
		raise NotImplementedError


setattr(_JavaThread, "yield", staticmethod(_JavaThread.yield_))


class _DesktopMessageQueue:
	class IdleHandler:
		def queueIdle(self):
			raise NotImplementedError

	def __init__(self):
		self._idle_handlers = []
		self._lock = threading.RLock()

	def addIdleHandler(self, handler):
		if handler is None or not callable(getattr(handler, "queueIdle", None)):
			raise TypeError("IdleHandler must define queueIdle")
		with self._lock:
			if handler not in self._idle_handlers:
				self._idle_handlers.append(handler)
		return True

	def removeIdleHandler(self, handler):
		with self._lock:
			try:
				self._idle_handlers.remove(handler)
			except ValueError:
				return False
		return True

	def isIdle(self):
		with self._lock:
			return not self._idle_handlers

	def _dispatch_idle(self):
		with self._lock:
			handlers = list(self._idle_handlers)
		for handler in handlers:
			if handler.queueIdle() is False:
				self.removeIdleHandler(handler)


class _DesktopLooper:
	_main = None
	_local = threading.local()

	def __init__(self):
		self._thread = threading.current_thread()
		self._quit_requested = False
		self._queue = _DesktopMessageQueue()

	@classmethod
	def getMainLooper(cls):
		if cls._main is None:
			cls._main = cls()
		return cls._main

	@classmethod
	def myLooper(cls):
		return getattr(cls._local, "looper", None) or cls.getMainLooper()

	@classmethod
	def myQueue(cls):
		return cls.myLooper().getQueue()

	@classmethod
	def prepare(cls):
		if getattr(cls._local, "looper", None) is not None:
			raise RuntimeError("Only one Looper may be created per thread")
		cls._local.looper = cls()
		return cls._local.looper

	@classmethod
	def loop(cls):
		# Desktop callbacks are driven by Qt's event loop. Do not block a
		# plugin worker waiting for an Android MessageQueue that does not exist.
		cls.myLooper().getQueue()._dispatch_idle()
		return None

	def getQueue(self):
		return self._queue

	def getThread(self):
		return _JavaThread.currentThread() if self._thread is threading.current_thread() \
			else self._thread

	def isCurrentThread(self):
		return self._thread is threading.current_thread()

	def quit(self):
		self._quit_requested = True
		return True

	def quitSafely(self):
		return self.quit()


_HANDLER_ANY_OBJECT = object()


class _AndroidMessage:
	"""Android Message fields and helpers for the main-thread Handler shim."""
	def __init__(self):
		self.what = self.arg1 = self.arg2 = 0
		self.obj = self.replyTo = self.target = self.callback = None
		self.sendingUid = 0
		self.when = 0
		self._data = None
		self._recycled = False

	@classmethod
	def obtain(cls, *args):
		message = cls()
		if args and isinstance(args[0], cls):
			message.copyFrom(args[0])
			return message
		args = list(args)
		if args and isinstance(args[0], _DesktopHandler):
			message.target = args.pop(0)
		if len(args) > 4:
			raise TypeError("Message.obtain accepts at most four message fields")
		if len(args) == 1:
			message.what = args[0]
		elif len(args) == 2:
			message.what, message.obj = args
		elif len(args) == 3:
			message.what, message.arg1, message.arg2 = args
		elif len(args) == 4:
			message.what, message.arg1, message.arg2, message.obj = args
		return message

	def copyFrom(self, other):
		if not isinstance(other, _AndroidMessage):
			raise TypeError("Message.copyFrom expects a Message")
		for name in ("what", "arg1", "arg2", "obj", "replyTo", "target",
				"callback", "sendingUid", "when", "_data"):
			setattr(self, name, getattr(other, name))

	def getData(self):
		if self._data is None:
			self._data = _AndroidBundle()
		return self._data

	def peekData(self):
		return self._data

	def setData(self, data):
		if not isinstance(data, _AndroidBundle):
			raise TypeError("Message data must be an Android Bundle")
		self._data = data

	def getTarget(self): return self.target
	def setTarget(self, target): self.target = target
	def getWhen(self): return self.when
	def sendToTarget(self):
		if self.target is None:
			raise RuntimeError("Message has no target Handler")
		return self.target.sendMessage(self)
	def recycle(self): self._recycled = True
	def recycleUnchecked(self): self._recycled = True
	def isRecycled(self): return self._recycled


class _DesktopHandler:
	def __init__(self, looper=None):
		if looper is not None and not isinstance(looper, _DesktopLooper):
			raise TypeError("Handler expects a Looper or None")
		self.looper = looper or _DesktopLooper.getMainLooper()
		self._callbacks = {}
		self._message_callbacks = {}

	def post(self, runnable):
		return self.postDelayed(runnable, 0)

	def postDelayed(self, runnable, delay, token=None):
		if isinstance(delay, bool) or not isinstance(delay, int) or delay < 0:
			raise ValueError("Handler delay must be a non-negative integer")
		entries = self._callbacks.setdefault(id(runnable), [])
		entry = {"runnable": runnable, "callback": None, "token": token}
		def invoke():
			try:
				return AndroidUtilities._run(runnable)
			finally:
				current = self._callbacks.get(id(runnable), [])
				if entry in current:
					current.remove(entry)
				if not current:
					self._callbacks.pop(id(runnable), None)
		entry["callback"] = invoke
		entries.append(entry)
		AndroidUtilities.runOnUIThread(invoke, delay)
		return True

	def removeCallbacks(self, runnable):
		entries = self._callbacks.pop(id(runnable), [])
		removed = False
		for entry in entries:
			if entry["runnable"] is runnable:
				AndroidUtilities.cancelRunOnUIThread(entry["callback"])
				removed = True
		return removed

	def removeCallbacksAndMessages(self, token=None):
		for identity, entries in tuple(self._callbacks.items()):
			remaining = []
			for entry in entries:
				if token is None or entry["token"] is token:
					AndroidUtilities.cancelRunOnUIThread(entry["callback"])
				else:
					remaining.append(entry)
			if remaining:
				self._callbacks[identity] = remaining
			else:
				self._callbacks.pop(identity, None)
		for what, entries in tuple(self._message_callbacks.items()):
			for entry in tuple(entries):
				if token is None or entry["message"].obj is token:
					self.removeCallbacks(entry["callback"])
					if entry in entries:
						entries.remove(entry)
			if not entries:
				self._message_callbacks.pop(what, None)

	def handleMessage(self, _message):
		return None

	def dispatchMessage(self, message):
		if not isinstance(message, _AndroidMessage):
			raise TypeError("Handler.dispatchMessage expects a Message")
		if message.callback is not None:
			return AndroidUtilities._run(message.callback)
		return self.handleMessage(message)

	def obtainMessage(self, *args):
		return _AndroidMessage.obtain(self, *args)

	def sendMessage(self, message):
		return self.sendMessageDelayed(message, 0)

	def sendEmptyMessage(self, what):
		return self.sendMessage(self.obtainMessage(what))

	def sendEmptyMessageDelayed(self, what, delay_millis):
		return self.sendMessageDelayed(self.obtainMessage(what), delay_millis)

	def sendEmptyMessageAtTime(self, what, uptime_millis):
		return self.sendMessageAtTime(self.obtainMessage(what), uptime_millis)

	def sendMessageAtFrontOfQueue(self, message):
		return self.sendMessage(message)

	def sendMessageAtTime(self, message, uptime_millis):
		return self.sendMessageDelayed(message,
			max(0, int(uptime_millis) - _AndroidSystemClock.uptimeMillis()))

	def sendMessageDelayed(self, message, delay_millis):
		if not isinstance(message, _AndroidMessage):
			raise TypeError("Handler.sendMessage expects a Message")
		if (isinstance(delay_millis, bool)
				or not isinstance(delay_millis, (int, float))
				or delay_millis < 0):
			raise ValueError("Handler message delay must be non-negative")
		message.target = self
		message.when = (_AndroidSystemClock.uptimeMillis()
			+ int(delay_millis))
		message_what = message.what
		entries = self._message_callbacks.setdefault(message_what, [])
		entry = {"message": message, "callback": None}
		def dispatch():
			try:
				return self.dispatchMessage(message)
			finally:
				current = self._message_callbacks.get(message_what, [])
				if entry in current:
					current.remove(entry)
				if not current:
					self._message_callbacks.pop(message_what, None)
		entry["callback"] = dispatch
		entries.append(entry)
		return self.postDelayed(dispatch, int(delay_millis))

	def removeMessages(self, what, obj=_HANDLER_ANY_OBJECT):
		entries = self._message_callbacks.get(int(what), [])
		remove = [entry for entry in entries
			if obj is _HANDLER_ANY_OBJECT or entry["message"].obj is obj]
		for entry in remove:
			self.removeCallbacks(entry["callback"])
			if entry in entries:
				entries.remove(entry)
		if not entries:
			self._message_callbacks.pop(int(what), None)

	def hasMessages(self, what, obj=_HANDLER_ANY_OBJECT):
		return any(obj is _HANDLER_ANY_OBJECT or entry["message"].obj is obj
			for entry in self._message_callbacks.get(int(what), ()))

	def postAtTime(self, runnable, uptime_millis, token=None):
		return self.postDelayed(runnable, max(0,
			int(uptime_millis) - _AndroidSystemClock.uptimeMillis()), token)
		return None


class _JavaScanner:
	def __init__(self, source, *_args):
		self._text = source.read() if callable(getattr(source, "read", None)) else source
		if isinstance(self._text, bytes):
			encoding = _args[0] if _args and isinstance(_args[0], str) else "utf-8"
			self._text = self._text.decode(encoding)
		else:
			self._text = str(self._text)
		self._delimiter = "\\n"
		self._whole_input = False
		self._tokens = None
		self._index = 0

	def useDelimiter(self, delimiter):
		if not isinstance(delimiter, str):
			raise TypeError("Scanner delimiter must be a string")
		self._delimiter = delimiter
		self._whole_input = delimiter == "\\A"
		self._tokens = None
		self._index = 0
		return self

	def _ensure_tokens(self):
		if self._tokens is None:
			import re
			values = ([self._text] if self._whole_input
				else re.split(self._delimiter, self._text))
			self._tokens = iter(values)
			self._index = 0

	def hasNext(self):
		self._ensure_tokens()
		if hasattr(self, "_next") and self._next is not None:
			return True
		self._next = next(self._tokens, None)
		return self._next is not None

	def next(self):
		if not self.hasNext():
			raise StopIteration
		result, self._next = self._next, None
		return result

	def hasNextLine(self):
		return self.hasNext()

	def nextLine(self):
		return self.next()

	def close(self):
		return None


class _DesktopUri:
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def __init__(self, value):
		self._value = str(value)
		self._parsed = urllib.parse.urlparse(self._value)

	@classmethod
	def parse(cls, value):
		return cls(value)

	@classmethod
	def fromFile(cls, file):
		path = file.getPath() if callable(getattr(file, "getPath", None)) else os.fspath(file)
		return cls(urllib.parse.urljoin("file:", urllib.request.pathname2url(path)))

	@classmethod
	def withAppendedPath(cls, base_uri, path_segment):
		if not isinstance(path_segment, str):
			raise TypeError("Uri path segment must be a string")
		base = cls(base_uri)
		path = base._parsed.path.rstrip("/") + "/" + urllib.parse.quote(path_segment, safe="")
		return cls(urllib.parse.urlunparse(base._parsed._replace(path=path)))

	def getPath(self):
		return self._parsed.path

	def getEncodedPath(self):
		return self._parsed.path or None

	def getScheme(self):
		return self._parsed.scheme or None

	def getAuthority(self):
		return self._parsed.netloc or None

	def getHost(self):
		return self._parsed.hostname

	def getPort(self):
		try:
			return self._parsed.port
		except ValueError:
			return -1

	def getUserInfo(self):
		return self._parsed.username

	def getQuery(self):
		return self._parsed.query or None

	def getEncodedQuery(self):
		return self._parsed.query or None

	def getFragment(self):
		return self._parsed.fragment or None

	def toString(self):
		return self._value

	def toURL(self):
		return _DesktopUrl(self._value)

	def getLastPathSegment(self):
		return self._parsed.path.rstrip("/").split("/")[-1]

	def getPathSegments(self):
		return [urllib.parse.unquote(part) for part in self._parsed.path.split("/") if part]

	def getQueryParameter(self, name):
		return urllib.parse.parse_qs(self._parsed.query).get(name, [None])[0]

	def getQueryParameterNames(self):
		return set(urllib.parse.parse_qs(self._parsed.query, keep_blank_values=True))

	def getBooleanQueryParameter(self, name, default):
		value = self.getQueryParameter(name)
		if value is None:
			return bool(default)
		return value.casefold() in {"1", "true", "yes", "on"}

	def normalizeScheme(self):
		return _DesktopUri(urllib.parse.urlunparse(
			self._parsed._replace(scheme=self._parsed.scheme.casefold())))

	def isHierarchical(self):
		return not self._parsed.path.startswith("//")

	def buildUpon(self):
		return _DesktopUriBuilder(self)

	def __str__(self):
		return self._value


class _DesktopUriBuilder:
	def __init__(self, uri):
		self._parts = uri._parsed
		self._query = urllib.parse.parse_qsl(self._parts.query, keep_blank_values=True)

	def appendQueryParameter(self, name, value):
		self._query.append((str(name), str(value)))
		return self

	def appendPath(self, path):
		self._parts = self._parts._replace(path=(self._parts.path.rstrip("/")
			+ "/" + urllib.parse.quote(str(path).strip("/"), safe="")))
		return self

	def clearQuery(self):
		self._query.clear()
		return self

	def fragment(self, value):
		self._parts = self._parts._replace(fragment="" if value is None else str(value))
		return self

	def build(self):
		query = urllib.parse.urlencode(self._query, doseq=True)
		return _DesktopUri(urllib.parse.urlunparse(self._parts._replace(query=query)))


class _DesktopMimeTypeMap:
	_instance = None

	@classmethod
	def getSingleton(cls):
		if cls._instance is None:
			cls._instance = cls()
		return cls._instance

	@staticmethod
	def getMimeTypeFromExtension(extension):
		if not isinstance(extension, str):
			return None
		extension = extension.strip().lstrip(".").casefold()
		if not extension or any(char in extension for char in "/\\?#"):
			return None
		return mimetypes.guess_type(
			"file." + extension, strict=False)[0]

	@staticmethod
	def getExtensionFromMimeType(mime_type):
		if not isinstance(mime_type, str):
			return None
		extension = mimetypes.guess_extension(
			mime_type.partition(";")[0].strip().casefold(), strict=False)
		return extension[1:] if extension else None

	@classmethod
	def hasExtension(cls, extension):
		return cls.getMimeTypeFromExtension(extension) is not None

	@classmethod
	def hasMimeType(cls, mime_type):
		return cls.getExtensionFromMimeType(mime_type) is not None

	@staticmethod
	def getFileExtensionFromUrl(url):
		if not isinstance(url, str):
			return ""
		path = urllib.parse.unquote(urllib.parse.urlparse(url).path)
		name = path.rsplit("/", 1)[-1]
		return name.rsplit(".", 1)[1] if "." in name else ""


class _DesktopHttpConnection:
	HTTP_OK = 200
	HTTP_NOT_FOUND = 404
	HTTP_BAD_REQUEST = 400
	HTTP_INTERNAL_ERROR = 500
	_default_follow_redirects = True

	def __init__(self, url):
		self.url = str(url)
		self.headers = {}
		self.timeout = None
		self._response = None
		self._method = "GET"
		self._do_input = True
		self._do_output = False
		self._use_caches = True
		self._follow_redirects = type(self)._default_follow_redirects
		self._output = io.BytesIO()

	@classmethod
	def setFollowRedirects(cls, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setFollowRedirects expects a boolean")
		cls._default_follow_redirects = enabled

	@classmethod
	def getFollowRedirects(cls):
		return cls._default_follow_redirects

	def setInstanceFollowRedirects(self, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setInstanceFollowRedirects expects a boolean")
		if self._response is not None:
			raise RuntimeError("Cannot change redirect mode after connecting")
		self._follow_redirects = enabled

	def getInstanceFollowRedirects(self):
		return self._follow_redirects

	def setRequestProperty(self, key, value):
		if self._response is not None:
			raise RuntimeError("Cannot change request headers after connecting")
		key, value = str(key), str(value)
		previous = next((name for name in self.headers
			if name.casefold() == key.casefold()), key)
		self.headers[previous] = value

	def addRequestProperty(self, key, value):
		if self._response is not None:
			raise RuntimeError("Cannot change request headers after connecting")
		key, value = str(key), str(value)
		previous = next((name for name in self.headers
			if name.casefold() == key.casefold()), key)
		if previous in self.headers:
			self.headers[previous] += ", " + value
		else:
			self.headers[previous] = value

	def getRequestProperty(self, key):
		key = str(key).casefold()
		return next((value for name, value in self.headers.items()
			if name.casefold() == key), None)

	def getRequestProperties(self):
		if self._response is not None:
			raise RuntimeError("Request headers are unavailable after connecting")
		return {name: [value] for name, value in self.headers.items()}

	def setConnectTimeout(self, timeout):
		self.timeout = max(0, int(timeout)) / 1000

	def setReadTimeout(self, timeout):
		self.timeout = max(0, int(timeout)) / 1000

	def setDoInput(self, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setDoInput expects a boolean")
		self._do_input = enabled

	def getDoInput(self):
		return self._do_input

	def setUseCaches(self, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setUseCaches expects a boolean")
		self._use_caches = enabled

	def getUseCaches(self):
		return self._use_caches

	def setRequestMethod(self, method):
		method = str(method).upper()
		if method not in {"GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS", "PATCH"}:
			raise ValueError(f"Unsupported HTTP method: {method}")
		if self._response is not None:
			raise RuntimeError("Cannot change HTTP method after connecting")
		self._method = method

	def setDoOutput(self, enabled):
		if not isinstance(enabled, bool):
			raise TypeError("setDoOutput expects a boolean")
		if self._response is not None:
			raise RuntimeError("Cannot change output mode after connecting")
		self._do_output = enabled

	def getOutputStream(self):
		if not self._do_output:
			raise RuntimeError("setDoOutput(True) must be called first")
		if self._response is not None:
			raise RuntimeError("Cannot write request body after connecting")
		return self._output

	def connect(self):
		body = self._output.getvalue() if self._do_output else None
		request = urllib.request.Request(
			self.url, data=body, headers=self.headers, method=self._method)
		try:
			if self._follow_redirects:
				self._response = urllib.request.urlopen(request, timeout=self.timeout)
			else:
				handler = urllib.request.HTTPRedirectHandler()
				handler.redirect_request = lambda *args, **kwargs: None
				self._response = urllib.request.build_opener(handler).open(
					request, timeout=self.timeout)
		except urllib.error.HTTPError as error:
			# Java exposes non-2xx bodies through getErrorStream().
			self._response = error

	def getResponseCode(self):
		if self._response is None:
			self.connect()
		return int(self._response.status)

	def getInputStream(self):
		if not self._do_input:
			raise RuntimeError("Input is disabled for this connection")
		if self._response is None:
			self.connect()
		return _DesktopHttpInputStream(self._response)

	def getErrorStream(self):
		if self._response is None:
			self.connect()
		return (_DesktopHttpInputStream(self._response)
			if int(self._response.status) >= 400 else None)

	def getResponseMessage(self):
		if self._response is None:
			self.connect()
		return str(self._response.reason)

	def getHeaderField(self, name):
		if self._response is None:
			self.connect()
		if isinstance(name, bool):
			raise TypeError("header index must be an integer or name")
		if isinstance(name, int):
			headers = list(self._response.headers.items())
			return headers[name][1] if 0 <= name < len(headers) else None
		return self._response.headers.get(str(name))

	def getHeaderFieldKey(self, index):
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("header index must be an integer")
		if self._response is None:
			self.connect()
		headers = list(self._response.headers.items())
		return headers[index][0] if 0 <= index < len(headers) else None

	def getHeaderFields(self):
		if self._response is None:
			self.connect()
		return {name: [value] for name, value in self._response.headers.items()}

	def getContentType(self):
		return self.getHeaderField("Content-Type")

	def getContentLength(self):
		value = self.getHeaderField("Content-Length")
		try:
			return int(value)
		except (TypeError, ValueError):
			return -1

	def getContentLengthLong(self):
		return self.getContentLength()

	def getHeaderFieldInt(self, name, default):
		try:
			return int(self.getHeaderField(name))
		except (TypeError, ValueError):
			return int(default)

	def getHeaderFieldLong(self, name, default):
		return self.getHeaderFieldInt(name, default)

	def getHeaderFieldDate(self, name, default):
		value = self.getHeaderField(name)
		try:
			return int(email.utils.parsedate_to_datetime(value).timestamp() * 1000)
		except (TypeError, ValueError, OverflowError):
			return int(default)

	def getURL(self):
		return _DesktopUri(self.url)

	def disconnect(self):
		if self._response is not None:
			self._response.close()
			self._response = None
		self._output.close()


class _DesktopHttpInputStream:
	"""Java InputStream-compatible adapter for HTTP response reads."""
	def __init__(self, response):
		self._response = response

	def read(self, buffer=None, offset=0, length=None):
		if buffer is None:
			return self._response.read()
		if isinstance(buffer, bool) or not isinstance(buffer, (bytearray, memoryview)):
			raise TypeError("InputStream.read expects a mutable byte buffer")
		if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
			raise ValueError("InputStream byte offset must be non-negative")
		if length is None:
			length = len(buffer) - offset
		if isinstance(length, bool) or not isinstance(length, int) or length < 0:
			raise ValueError("InputStream byte length must be non-negative")
		if offset + length > len(buffer):
			raise ValueError("InputStream byte range is out of bounds")
		if not length:
			return 0
		data = self._response.read(length)
		if not data:
			return -1
		buffer[offset:offset + len(data)] = data
		return len(data)

	def close(self):
		return self._response.close()

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		self.close()
		return False

	def available(self):
		try:
			position = self._response.tell()
			self._response.seek(0, os.SEEK_END)
			end = self._response.tell()
			self._response.seek(position)
			return max(0, end - position)
		except (AttributeError, OSError):
			return 0

	def skip(self, count):
		if isinstance(count, bool) or not isinstance(count, int):
			raise TypeError("InputStream.skip expects an integer")
		if count <= 0:
			return 0
		try:
			position = self._response.tell()
			self._response.seek(count, os.SEEK_CUR)
			return self._response.tell() - position
		except (AttributeError, OSError):
			return len(self._response.read(count))

	def mark(self, _read_limit=0):
		self._mark = self._response.tell()

	def reset(self):
		if not hasattr(self, "_mark"):
			raise OSError("InputStream has no mark")
		self._response.seek(self._mark)

	def markSupported(self):
		return bool(getattr(self._response, "seekable", lambda: False)())


class _DesktopUrl:
	def __init__(self, value):
		self.value = str(value)

	def openConnection(self):
		return _DesktopHttpConnection(self.value)

	def __str__(self):
		return self.value


class _DesktopTypeface:
	DEFAULT = "default"
	NORMAL = 0
	BOLD = 1
	ITALIC = 2
	BOLD_ITALIC = 3

	@staticmethod
	def create(_family, style):
		return int(style)


class _DesktopClipboard:
	_text = ""

	class _Clip:
		def __init__(self, text=None, uri=None, html_text=None):
			self._text = None if text is None else str(text)
			self._uri = uri
			self._html_text = None if html_text is None else str(html_text)
			self._items = [self]

		def getItemAt(self, index):
			if not isinstance(index, int) or isinstance(index, bool) \
					or index < 0 or index >= len(self._items):
				raise IndexError(index)
			return self._items[index]

		def getItemCount(self):
			return len(self._items)

		def addItem(self, item):
			if not hasattr(item, "getText") or not hasattr(item, "getUri"):
				raise TypeError("ClipData item must expose getText and getUri")
			self._items.append(item)
			return self

		def getDescription(self):
			return _DesktopClipDescription(self)

		def getText(self):
			return self._text

		def getUri(self):
			return self._uri

		def getHtmlText(self):
			return self._html_text

		def coerceToText(self, _context=None):
			return self._text if self._text is not None else str(self._uri)

	@classmethod
	def newPlainText(cls, _label, text):
		return cls._Clip(text)

	@classmethod
	def newUri(cls, _label, uri):
		return cls._Clip(uri=uri)

	@classmethod
	def newRawUri(cls, _label, uri):
		return cls._Clip(uri=uri)

	@classmethod
	def newHtmlText(cls, _label, text, html_text):
		return cls._Clip(text=text, html_text=html_text)

	@classmethod
	def newIntent(cls, _label, intent):
		return cls._Clip(text=str(intent))

	class Manager:
		def setPrimaryClip(self, clip):
			item = clip.getItemAt(0)
			value = item.getText()
			_DesktopClipboard._text = "" if value is None else str(value)

		def getPrimaryClip(self):
			return _DesktopClipboard._Clip(_DesktopClipboard._text)

		def hasPrimaryClip(self):
			return bool(_DesktopClipboard._text)

		def clearPrimaryClip(self):
			_DesktopClipboard._text = ""

		def getText(self):
			return _DesktopClipboard._text


class _DesktopClipDescription:
	MIMETYPE_TEXT_PLAIN = "text/plain"
	MIMETYPE_TEXT_HTML = "text/html"

	def __init__(self, clip):
		self._clip = clip

	def getLabel(self):
		return None

	def getMimeTypeCount(self):
		return 2 if self._clip.getItemAt(0).getHtmlText() is not None else 1

	def getMimeType(self, index):
		mime_types = [self.MIMETYPE_TEXT_PLAIN]
		if self._clip.getItemAt(0).getHtmlText() is not None:
			mime_types.append(self.MIMETYPE_TEXT_HTML)
		return mime_types[index]

	def hasMimeType(self, mime_type):
		if not isinstance(mime_type, str):
			return False
		return any(mime_type == "*/*" or mime_type.casefold() == self.getMimeType(index).casefold()
			for index in range(self.getMimeTypeCount()))


class _DesktopIntent:
	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	ACTION_VIEW = "android.intent.action.VIEW"
	ACTION_SEND = "android.intent.action.SEND"
	ACTION_SEND_MULTIPLE = "android.intent.action.SEND_MULTIPLE"
	ACTION_SENDTO = "android.intent.action.SENDTO"
	ACTION_CHOOSER = "android.intent.action.CHOOSER"
	ACTION_MAIN = "android.intent.action.MAIN"
	FLAG_ACTIVITY_NEW_TASK = 0x10000000
	FLAG_ACTIVITY_CLEAR_TOP = 0x04000000
	FLAG_ACTIVITY_SINGLE_TOP = 0x20000000
	FLAG_GRANT_READ_URI_PERMISSION = 0x00000001
	FLAG_GRANT_WRITE_URI_PERMISSION = 0x00000002
	FLAG_GRANT_PERSISTABLE_URI_PERMISSION = 0x00000040
	FLAG_GRANT_PREFIX_URI_PERMISSION = 0x00000080
	CATEGORY_DEFAULT = "android.intent.category.DEFAULT"
	CATEGORY_BROWSABLE = "android.intent.category.BROWSABLE"
	CATEGORY_LAUNCHER = "android.intent.category.LAUNCHER"
	CATEGORY_OPENABLE = "android.intent.category.OPENABLE"
	EXTRA_TEXT = "android.intent.extra.TEXT"
	EXTRA_STREAM = "android.intent.extra.STREAM"
	EXTRA_SUBJECT = "android.intent.extra.SUBJECT"
	EXTRA_INTENT = "android.intent.extra.INTENT"
	EXTRA_TITLE = "android.intent.extra.TITLE"

	@classmethod
	def createChooser(cls, target, title=None):
		if not isinstance(target, cls):
			raise TypeError("Intent.createChooser expects an Intent")
		chooser = cls(cls.ACTION_CHOOSER)
		chooser.putExtra(cls.EXTRA_INTENT, target)
		if title is not None:
			if not isinstance(title, str):
				raise TypeError("Intent chooser title must be a string or None")
			chooser.putExtra(cls.EXTRA_TITLE, title)
		return chooser

	@classmethod
	def makeMainActivity(cls, component):
		return cls(cls.ACTION_MAIN).setComponent(component)

	def __init__(self, action=None, uri=None):
		self.action = action
		self.data = uri
		self.type = None
		self.flags = 0
		self.categories = set()
		self.package = None
		self.component = None
		self.clip_data = None
		self.selector = None
		self.extras = _AndroidBundle()

	def setData(self, uri):
		self.data = uri
		return self

	def setDataAndType(self, uri, mime_type):
		return self.setData(uri).setType(mime_type)

	def getData(self):
		return self.data

	def getAction(self):
		return self.action

	def setAction(self, action):
		self.action = action
		return self

	def addFlags(self, flags):
		if isinstance(flags, bool) or not isinstance(flags, int):
			raise TypeError("Intent flags must be an integer")
		self.flags |= flags
		return self

	def setFlags(self, flags):
		if isinstance(flags, bool) or not isinstance(flags, int):
			raise TypeError("Intent flags must be an integer")
		self.flags = flags
		return self

	def getFlags(self):
		return self.flags

	def addCategory(self, category):
		if not isinstance(category, str) or not category:
			raise TypeError("Intent category must be a non-empty string")
		self.categories.add(category)
		return self

	def removeCategory(self, category):
		self.categories.discard(category)
		return self

	def getCategories(self):
		return set(self.categories) if self.categories else None

	def setPackage(self, package):
		if package is not None and (not isinstance(package, str) or not package):
			raise TypeError("Intent package must be a non-empty string or None")
		self.package = package
		return self

	def getPackage(self):
		return self.package

	def setClassName(self, package, class_name):
		if (not isinstance(package, str) or not package
				or not isinstance(class_name, str) or not class_name):
			raise TypeError("Intent class name must use non-empty strings")
		self.package = package
		self.component = f"{package}/{class_name}"
		return self

	def setClass(self, _context, cls):
		name = cls if isinstance(cls, str) else getattr(cls, "__name__", None)
		if not isinstance(name, str) or not name:
			raise TypeError("Intent class must be a class or non-empty string")
		package = getattr(_context, "getPackageName", lambda: "org.telegram.messenger")()
		return self.setClassName(package, name)

	def getComponent(self):
		return self.component

	def setSelector(self, selector):
		if selector is not None and not isinstance(selector, _DesktopIntent):
			raise TypeError("Intent selector must be an Intent or None")
		self.selector = selector
		return self

	def getSelector(self):
		return self.selector

	def resolveActivity(self, package_manager):
		if package_manager is None or not callable(getattr(package_manager, "resolveActivity", None)):
			return None
		return package_manager.resolveActivity(self)

	def setClipData(self, clip_data):
		if clip_data is not None and not hasattr(clip_data, "getItemAt"):
			raise TypeError("Intent ClipData must expose getItemAt")
		self.clip_data = clip_data
		return self

	def getClipData(self):
		return self.clip_data

	def setComponent(self, component):
		if component is None:
			self.component = None
		elif not isinstance(component, str) or not component:
			raise TypeError("Intent component must be a non-empty string or None")
		else:
			self.component = component
		return self

	def getDataString(self):
		return None if self.data is None else str(self.data)

	def toUri(self, _flags=0):
		parts = ["intent:"]
		if self.data is not None:
			parts.append(str(self.data))
		if self.action:
			parts.append("#Intent;action=" + urllib.parse.quote(self.action, safe="."))
		if self.type:
			parts.append(";type=" + urllib.parse.quote(self.type, safe="/"))
		if self.component:
			parts.append(";component=" + urllib.parse.quote(self.component, safe="/"))
		parts.append(";end")
		return "".join(parts)

	@classmethod
	def parseUri(cls, uri, _flags=0):
		if not isinstance(uri, str) or not uri.startswith("intent:"):
			raise ValueError("Intent URI must use the intent: scheme")
		body = uri[len("intent:"):]
		if "#Intent;" not in body:
			return cls(cls.ACTION_VIEW, _DesktopUri(body))
		data, fragment = body.split("#Intent;", 1)
		intent = cls(cls.ACTION_VIEW, _DesktopUri(data) if data else None)
		for field in fragment.removesuffix(";end").split(";"):
			if "=" not in field:
				continue
			key, value = field.split("=", 1)
			value = urllib.parse.unquote(value)
			if key == "action": intent.setAction(value)
			elif key == "type": intent.setType(value)
			elif key == "component": intent.setComponent(value)
		return intent

	def setType(self, mime_type):
		if mime_type is not None and not isinstance(mime_type, str):
			raise TypeError("Intent MIME type must be a string or None")
		self.type = mime_type
		return self

	def getType(self):
		return self.type

	def putExtra(self, key, value):
		self.extras.put(key, value)
		return self

	def putExtras(self, extras):
		if extras is None:
			return self
		if not hasattr(extras, "items"):
			raise TypeError("Intent extras must be a Bundle")
		for key, value in extras.items():
			self.extras.put(key, value)
		return self

	def replaceExtras(self, extras):
		self.extras = _AndroidBundle()
		return self.putExtras(extras)

	def getStringExtra(self, key):
		value = self.extras.get(key)
		return value if isinstance(value, str) else None

	def getBooleanExtra(self, key, default=False):
		value = self.extras.get(key)
		return value if type(value) is bool else default

	def getIntExtra(self, key, default=0):
		value = self.extras.get(key)
		return int(value) if isinstance(value, int) and not isinstance(value, bool) else default

	def getLongExtra(self, key, default=0):
		return self.getIntExtra(key, default)

	def getFloatExtra(self, key, default=0.0):
		value = self.extras.get(key)
		return float(value) if isinstance(value, float) else default

	def getDoubleExtra(self, key, default=0.0):
		return self.getFloatExtra(key, default)

	def getCharSequenceExtra(self, key):
		value = self.extras.get(key)
		return value if isinstance(value, str) else None

	def getBundleExtra(self, key):
		value = self.extras.get(key)
		return value if isinstance(value, _AndroidBundle) else None

	def getParcelableExtra(self, key, *_args):
		return self.extras.get(key)

	def getParcelableArrayListExtra(self, key, *_args):
		value = self.extras.get(key)
		return list(value) if isinstance(value, (list, tuple)) else None

	def getStringArrayListExtra(self, key):
		value = self.extras.get(key)
		if not isinstance(value, (list, tuple)) or not all(isinstance(item, str) for item in value):
			return None
		return list(value)

	def getSerializableExtra(self, key, *_args):
		return self.extras.get(key)

	def hasExtra(self, key):
		return self.extras.containsKey(key)

	def removeExtra(self, key):
		self.extras.remove(key)
		return self

	def getExtras(self):
		return self.extras if self.extras else None

	def clone(self):
		copy = _DesktopIntent(self.action, self.data)
		copy.type = self.type
		copy.flags = self.flags
		copy.categories = set(self.categories)
		copy.package = self.package
		copy.component = self.component
		copy.clip_data = self.clip_data
		copy.selector = self.selector
		copy.extras = _AndroidBundle(self.extras)
		return copy

	def filterEquals(self, other):
		return isinstance(other, _DesktopIntent) and (
			self.action, self.data, self.type, self.categories,
			self.package, self.component) == (
			other.action, other.data, other.type, other.categories,
			other.package, other.component)

	def putExtras(self, extras):
		if not isinstance(extras, dict):
			raise TypeError("Intent.putExtras expects a Bundle or mapping")
		self.extras.putAll(extras)
		return self

	def replaceExtras(self, extras):
		self.extras = _AndroidBundle(extras)
		return self


class _DesktopFileOutputStream:
	def __init__(self, path, append=False):
		if not isinstance(append, bool):
			raise TypeError("FileOutputStream append flag must be boolean")
		if isinstance(path, _DesktopFile):
			path = path.path
		self._stream = open(os.fspath(path), "ab" if append else "wb")

	def write(self, data, offset=None, length=None):
		if offset is not None or length is not None:
			if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
				raise ValueError("FileOutputStream byte offset must be non-negative")
			if isinstance(length, bool) or not isinstance(length, int) or length < 0:
				raise ValueError("FileOutputStream byte length must be non-negative")
			buffer = memoryview(data)
			if offset + length > len(buffer):
				raise ValueError("FileOutputStream byte range is out of bounds")
			data = buffer[offset:offset + length]
		return self._stream.write(data)

	def flush(self):
		return self._stream.flush()

	def close(self):
		return self._stream.close()

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		self.close()
		return False


class _DesktopFileInputStream(_DesktopHttpInputStream):
	def __init__(self, path):
		if isinstance(path, _DesktopFile):
			path = path.path
		super().__init__(open(os.fspath(path), "rb"))


class _DesktopByteArrayInputStream(_DesktopHttpInputStream):
	def __init__(self, data, offset=0, length=None):
		value = bytes(data)
		if offset < 0 or offset > len(value):
			raise ValueError("ByteArrayInputStream offset is out of bounds")
		if length is None:
			length = len(value) - offset
		if length < 0 or offset + length > len(value):
			raise ValueError("ByteArrayInputStream length is out of bounds")
		import io as _io
		super().__init__(_io.BytesIO(value[offset:offset + length]))


class _DesktopByteArrayOutputStream:
	"""In-memory java.io.ByteArrayOutputStream used by export plugins."""

	def __init__(self, _size=32):
		self._buffer = bytearray()

	def write(self, data, offset=None, length=None):
		if isinstance(data, int):
			if not 0 <= data <= 255:
				raise ValueError("byte value must be in range 0..255")
			self._buffer.append(data)
			return None
		value = bytes(data)
		if offset is not None or length is not None:
			if offset is None or length is None or offset < 0 or length < 0:
				raise ValueError("byte range must be non-negative")
			if offset + length > len(value):
				raise ValueError("byte range is out of bounds")
			value = value[offset:offset + length]
		self._buffer.extend(value)

	def writeBytes(self, data, offset=0, length=None):
		self.write(data, offset, len(data) - offset if length is None else length)

	def toByteArray(self):
		return bytes(self._buffer)

	def toString(self, encoding="utf-8"):
		return self.toByteArray().decode(encoding)

	def size(self):
		return len(self._buffer)

	def reset(self):
		self._buffer.clear()

	def flush(self):
		return None

	def close(self):
		return None


class _DesktopParcelFileDescriptor:
	class AutoCloseInputStream(_DesktopHttpInputStream):
		def __init__(self, descriptor):
			if not isinstance(descriptor, _DesktopParcelFileDescriptor):
				raise TypeError("AutoCloseInputStream expects a ParcelFileDescriptor")
			super().__init__(descriptor._stream)

	class AutoCloseOutputStream:
		def __init__(self, descriptor):
			if not isinstance(descriptor, _DesktopParcelFileDescriptor):
				raise TypeError("AutoCloseOutputStream expects a ParcelFileDescriptor")
			self._stream = descriptor._stream

		def write(self, data):
			return self._stream.write(data)

		def flush(self):
			return self._stream.flush()

		def close(self):
			return self._stream.close()

	def __init__(self, path, mode):
		if mode in {"r", "rb"}:
			file_mode = "rb"
		elif mode in {"w", "wt"}:
			file_mode = "wb"
		elif mode in {"wa", "a"}:
			file_mode = "ab"
		else:
			raise ValueError("Unsupported ParcelFileDescriptor mode")
		self._stream = open(path, file_mode)

	def getFd(self):
		return self._stream.fileno()

	def getFileDescriptor(self):
		return self._stream

	def close(self):
		return self._stream.close()

	def __enter__(self):
		return self

	def __exit__(self, *_error):
		self.close()
		return False


class _DesktopCursor:
	def __init__(self, columns, rows):
		self.columns = list(columns)
		self.rows = list(rows)
		self.position = -1
		self.closed = False

	def moveToFirst(self):
		self.position = 0 if self.rows else -1
		return bool(self.rows)

	def moveToNext(self):
		if self.position < len(self.rows):
			self.position += 1
		return self.position < len(self.rows)

	def moveToPosition(self, position):
		if isinstance(position, bool) or not isinstance(position, int):
			raise TypeError("Cursor position must be an integer")
		if position < 0 or position >= len(self.rows):
			self.position = -1 if position < 0 else len(self.rows)
			return False
		self.position = position
		return True

	def getColumnIndex(self, name):
		try:
			return self.columns.index(name)
		except ValueError:
			return -1

	def getColumnIndexOrThrow(self, name):
		index = self.getColumnIndex(name)
		if index < 0:
			raise KeyError(name)
		return index

	def _value(self, index):
		if self.position < 0 or self.position >= len(self.rows):
			raise IndexError("Cursor is not positioned on a row")
		return self.rows[self.position][index]

	def getString(self, index):
		value = self._value(index)
		return None if value is None else str(value)

	def getLong(self, index):
		return int(self._value(index))

	def getCount(self):
		return len(self.rows)

	def isClosed(self):
		return self.closed

	def close(self):
		self.closed = True


class _DesktopCompressFormat:
	JPEG = "JPEG"
	PNG = "PNG"


class _DesktopMatrix:
	def __init__(self):
		self._operations = []

	def setRotate(self, degrees):
		self._operations = [("rotate", float(degrees))]

	def setScale(self, x, y):
		self._operations = [("scale", float(x), float(y))]

	def postScale(self, x, y):
		self._operations.append(("scale", float(x), float(y)))

	def _apply(self, image, filtering=True):
		from PIL import Image
		transpose = Image.Transpose
		for operation in self._operations:
			if operation[0] == "rotate":
				image = image.rotate(-operation[1], expand=True,
					resample=Image.Resampling.BICUBIC if filtering
						else Image.Resampling.NEAREST)
				continue
			_, x, y = operation
			width = max(1, round(image.width * abs(x)))
			height = max(1, round(image.height * abs(y)))
			if (width, height) != image.size:
				image = image.resize((width, height),
					resample=Image.Resampling.BICUBIC if filtering
						else Image.Resampling.NEAREST)
			if x < 0:
				image = image.transpose(transpose.FLIP_LEFT_RIGHT)
			if y < 0:
				image = image.transpose(transpose.FLIP_TOP_BOTTOM)
		return image


class _DesktopBitmap:
	CompressFormat = _DesktopCompressFormat

	def __init__(self, image):
		self._image = image

	def getWidth(self):
		return self._require_image().width

	def getHeight(self):
		return self._require_image().height

	def recycle(self):
		if self._image is not None:
			self._image.close()
			self._image = None

	@staticmethod
	def createBitmap(source, x, y, width, height, matrix=None, filter=True):
		image = source._require_image().crop((x, y, x + width, y + height))
		if matrix is not None:
			image = matrix._apply(image, filter)
		return _DesktopBitmap(image)

	def compress(self, format, quality, stream):
		image = self._require_image()
		format = getattr(format, "value", format)
		if format not in {_DesktopCompressFormat.JPEG,
				_DesktopCompressFormat.PNG}:
			raise ValueError("Unsupported desktop bitmap compression format")
		output = getattr(stream, "_stream", stream)
		options = {"format": format}
		if format == _DesktopCompressFormat.JPEG:
			options["quality"] = max(0, min(100, int(quality)))
			if image.mode not in ("RGB", "L"):
				image = image.convert("RGB")
		image.save(output, **options)
		return True

	def _require_image(self):
		if self._image is None:
			raise ValueError("Bitmap has been recycled")
		return self._image


class _DesktopBitmapFactory:
	@staticmethod
	def decodeFile(path):
		from PIL import Image
		with Image.open(os.fspath(path)) as image:
			image.load()
			decoded = image.copy()
			decoded.info.clear()
			return _DesktopBitmap(decoded)


class _DesktopImageLoader:
	"""Small ImageLoader bridge for SDK photo and video helper paths."""

	@staticmethod
	def loadBitmap(path, _filter=None, max_width=0, max_height=0, _allow_inexact=True):
		try:
			from PIL import Image
			with Image.open(os.fspath(path)) as image:
				image.load()
				copy = image.copy()
			if max_width and max_height:
				copy.thumbnail((int(max_width), int(max_height)), Image.Resampling.LANCZOS)
			return _DesktopBitmap(copy)
		except (OSError, ValueError, TypeError):
			return None

	@staticmethod
	def scaleAndSaveImage(*args):
		if not args:
			return None
		bitmap = args[1] if isinstance(args[0], (str, type(None))) and len(args) > 1 else args[0]
		if not isinstance(bitmap, _DesktopBitmap):
			return None
		ints = [item for item in args if isinstance(item, int) and not isinstance(item, bool)]
		if len(ints) < 2:
			return None
		width, height = max(1, ints[0]), max(1, ints[1])
		from file_utils import get_cache_dir
		from PIL import Image
		image = bitmap._require_image().copy()
		image.thumbnail((width, height), Image.Resampling.LANCZOS)
		path = Path(get_cache_dir()) / f"plugin-image-{uuid.uuid4().hex}.jpg"
		path.parent.mkdir(parents=True, exist_ok=True)
		if image.mode not in ("RGB", "L"):
			image = image.convert("RGB")
		image.save(path, format="JPEG", quality=80)
		return SimpleNamespace(type="x", w=image.width, h=image.height,
			size=path.stat().st_size, location=SimpleNamespace(path=str(path)),
			path=str(path))


class _DesktopExifInterface:
	TAG_ORIENTATION = "Orientation"

	def __init__(self, path):
		self.path = os.fspath(path)

	def getAttributeInt(self, attribute, default):
		if attribute not in (self.TAG_ORIENTATION, "274"):
			return default
		try:
			from PIL import Image
			with Image.open(self.path) as image:
				return int(image.getexif().get(274, default))
		except (OSError, ValueError, TypeError):
			return default

	def getAttribute(self, attribute):
		value = self.getAttributeInt(attribute, -1)
		return None if value < 0 else str(value)


class _DesktopMediaMetadataRetriever:
	"""Read common media metadata and a preview frame through FFmpeg tools."""
	OPTION_PREVIOUS_SYNC = 0
	OPTION_NEXT_SYNC = 1
	OPTION_CLOSEST_SYNC = 2
	OPTION_CLOSEST = 3
	METADATA_KEY_CD_TRACK_NUMBER = 0
	METADATA_KEY_ALBUM = 1
	METADATA_KEY_ARTIST = 2
	METADATA_KEY_AUTHOR = 3
	METADATA_KEY_COMPOSER = 4
	METADATA_KEY_DATE = 5
	METADATA_KEY_GENRE = 6
	METADATA_KEY_TITLE = 7
	METADATA_KEY_YEAR = 8
	METADATA_KEY_DURATION = 9
	METADATA_KEY_NUM_TRACKS = 10
	METADATA_KEY_WRITER = 11
	METADATA_KEY_MIMETYPE = 12
	METADATA_KEY_ALBUMARTIST = 13
	METADATA_KEY_DISC_NUMBER = 14
	METADATA_KEY_COMPILATION = 15
	METADATA_KEY_HAS_AUDIO = 16
	METADATA_KEY_HAS_VIDEO = 17
	METADATA_KEY_VIDEO_WIDTH = 18
	METADATA_KEY_VIDEO_HEIGHT = 19
	METADATA_KEY_BITRATE = 20
	METADATA_KEY_TIMED_TEXT_LANGUAGES = 21
	METADATA_KEY_IS_DRM = 22
	METADATA_KEY_LOCATION = 23
	METADATA_KEY_VIDEO_ROTATION = 24
	METADATA_KEY_CAPTURE_FRAMERATE = 25
	METADATA_KEY_HAS_IMAGE = 26
	METADATA_KEY_IMAGE_COUNT = 27
	METADATA_KEY_IMAGE_PRIMARY = 28
	METADATA_KEY_IMAGE_WIDTH = 29
	METADATA_KEY_IMAGE_HEIGHT = 30
	METADATA_KEY_IMAGE_ROTATION = 31
	METADATA_KEY_VIDEO_FRAME_COUNT = 32
	METADATA_KEY_EXIF_OFFSET = 33
	METADATA_KEY_EXIF_LENGTH = 34
	METADATA_KEY_COLOR_STANDARD = 35
	METADATA_KEY_COLOR_TRANSFER = 36
	METADATA_KEY_COLOR_RANGE = 37
	METADATA_KEY_SAMPLERATE = 38
	METADATA_KEY_XMP_OFFSET = 41
	METADATA_KEY_XMP_LENGTH = 42

	def __init__(self):
		self._path = None
		self._headers = {}
		self._metadata = {}

	def setDataSource(self, path, *args):
		if isinstance(path, _AndroidContext):
			if len(args) != 1:
				raise TypeError("setDataSource(context, uri) requires one Uri")
			uri = args[0]
			uri_text = uri.toString() if callable(getattr(uri,
				"toString", None)) else str(uri)
			parsed_uri = urllib.parse.urlsplit(uri_text)
			if parsed_uri.scheme.lower() == "file":
				path = urllib.request.url2pathname(parsed_uri.path)
				if parsed_uri.netloc and parsed_uri.netloc.lower() != "localhost":
					path = "\\\\" + parsed_uri.netloc + path
				args = ()
			elif parsed_uri.scheme.lower() in {"http", "https"}:
				path = uri_text
				args = ()
			else:
				raise NotImplementedError(
					"MediaMetadataRetriever supports file and HTTP(S) Uris on Desktop")
		if len(args) > 1:
			raise TypeError("setDataSource accepts a path and optional HTTP headers")
		try:
			source = os.fspath(path)
		except TypeError as error:
			raise TypeError("setDataSource path must be a string or path-like object") from error
		if not isinstance(source, str) or not source:
			raise ValueError("setDataSource path must be a non-empty string")
		parsed_source = urllib.parse.urlsplit(source)
		remote = parsed_source.scheme.lower() in {"http", "https"}
		if not remote:
			source = os.path.abspath(source)
			if not os.path.isfile(source):
				raise FileNotFoundError(source)
		headers = {}
		if args:
			supplied_headers = args[0]
			if supplied_headers is None:
				supplied_headers = {}
			if not hasattr(supplied_headers, "items"):
				raise TypeError("HTTP headers must be a mapping")
			for key, value in supplied_headers.items():
				key = str(key)
				value = str(value)
				if (not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", key)
						or any(char in key + value for char in "\r\n")):
					raise ValueError("HTTP header names must be valid tokens and values cannot contain newlines")
				headers[key] = value
		ffprobe = shutil.which("ffprobe")
		if not ffprobe:
			raise RuntimeError("ffprobe is required for media metadata on AyuGram Desktop")
		args = [ffprobe, "-v", "error", "-show_format", "-show_streams",
			"-of", "json"]
		if remote and headers:
			args.extend(("-headers", "".join(f"{key}: {value}\r\n"
				for key, value in headers.items())))
		args.append(source)
		result = subprocess.run(
			args, check=True, capture_output=True,
			text=True, timeout=30)
		probe = json.loads(result.stdout)
		format_data = probe.get("format") or {}
		streams = probe.get("streams") or []
		video = next((stream for stream in streams
			if stream.get("codec_type") == "video"), {})
		values = {}
		for key, value in (format_data.get("tags") or {}).items():
			values[key.lower()] = str(value)
		for key, value in (video.get("tags") or {}).items():
			values.setdefault(key.lower(), str(value))
		values["num_tracks"] = str(len(streams))
		media_name = parsed_source.path if remote else source
		values["mime_type"] = mimetypes.guess_type(media_name, strict=False)[0] or ""
		if format_data.get("duration") is not None:
			values["duration_ms"] = str(round(float(format_data["duration"]) * 1000))
		elif video.get("duration") is not None:
			values["duration_ms"] = str(round(float(video["duration"]) * 1000))
		for field, key in (("width", "width"), ("height", "height"),
				("bit_rate", "bitrate")):
			if video.get(field) is not None:
				values[key] = str(video[field])
		if format_data.get("bit_rate") is not None:
			values.setdefault("bitrate", str(format_data["bit_rate"]))
		if video.get("codec_type"):
			rotation = video.get("tags", {}).get("rotate")
			if rotation is None:
				for side_data in video.get("side_data_list", []):
					if "rotation" in side_data:
						rotation = side_data["rotation"]
						break
			if rotation is not None:
				values["rotation"] = str(rotation)
		self._path = source
		self._headers = headers if remote else {}
		self._metadata = values

	def extractMetadata(self, key):
		if self._path is None:
			raise RuntimeError("Media data source has not been set")
		return self._metadata.get({
			self.METADATA_KEY_ALBUM: "album",
			self.METADATA_KEY_ARTIST: "artist",
			self.METADATA_KEY_AUTHOR: "author",
			self.METADATA_KEY_COMPOSER: "composer",
			self.METADATA_KEY_DATE: "date",
			self.METADATA_KEY_GENRE: "genre",
			self.METADATA_KEY_TITLE: "title",
			self.METADATA_KEY_YEAR: "year",
			self.METADATA_KEY_DURATION: "duration_ms",
			self.METADATA_KEY_NUM_TRACKS: "num_tracks",
			self.METADATA_KEY_WRITER: "writer",
			self.METADATA_KEY_MIMETYPE: "mime_type",
			self.METADATA_KEY_VIDEO_WIDTH: "width",
			self.METADATA_KEY_VIDEO_HEIGHT: "height",
			self.METADATA_KEY_BITRATE: "bitrate",
			self.METADATA_KEY_VIDEO_ROTATION: "rotation",
		}.get(key, "__unsupported__"))

	def getFrameAtTime(self, timeUs=0, option=OPTION_PREVIOUS_SYNC):
		if self._path is None:
			raise RuntimeError("Media data source has not been set")
		if isinstance(timeUs, bool) or not isinstance(timeUs, (int, float)):
			raise TypeError("frame time must be in microseconds")
		if isinstance(option, bool) or option not in {
				self.OPTION_PREVIOUS_SYNC, self.OPTION_NEXT_SYNC,
				self.OPTION_CLOSEST_SYNC, self.OPTION_CLOSEST}:
			raise ValueError("unsupported frame selection option")
		ffmpeg = shutil.which("ffmpeg")
		if not ffmpeg:
			return None
		args = [ffmpeg, "-v", "error"]
		if timeUs > 0:
			args.extend(("-ss", str(float(timeUs) / 1_000_000)))
		if self._headers:
			args.extend(("-headers", "".join(f"{key}: {value}\r\n"
				for key, value in self._headers.items())))
		args.extend(("-i", self._path, "-frames:v", "1", "-f", "image2pipe",
			"-vcodec", "png", "pipe:1"))
		result = subprocess.run(args, check=True, capture_output=True, timeout=30)
		if not result.stdout:
			return None
		from PIL import Image
		from io import BytesIO
		with Image.open(BytesIO(result.stdout)) as image:
			image.load()
			return _DesktopBitmap(image.copy())

	def getScaledFrameAtTime(self, timeUs, option, dstWidth, dstHeight):
		for value, name in ((dstWidth, "dstWidth"), (dstHeight, "dstHeight")):
			if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
				raise ValueError(f"{name} must be a positive integer")
		frame = self.getFrameAtTime(timeUs, option)
		if frame is None:
			return None
		from PIL import Image, ImageOps
		image = frame._require_image()
		scaled = ImageOps.contain(image, (dstWidth, dstHeight),
			method=Image.Resampling.LANCZOS).copy()
		frame.recycle()
		return _DesktopBitmap(scaled)

	def release(self):
		self._path = None
		self._headers.clear()
		self._metadata.clear()


class _JavaClassAdapterMeta(type):
	"""Make a Python-backed Java class proxy usable in isinstance checks."""
	def __call__(cls, *args, **kwargs):
		if cls.__dict__.get("_java_class_adapter", False):
			return cls._target(*args, **kwargs)
		return super().__call__(*args, **kwargs)

	def __getattr__(cls, name):
		if cls.__dict__.get("_java_class_adapter", False):
			return getattr(cls._target, name)
		raise AttributeError(name)

	def __instancecheck__(cls, instance):
		if cls.__dict__.get("_java_class_adapter_root", False):
			return bool(getattr(instance, "_java_class_adapter", False))
		if cls.__dict__.get("_java_class_adapter", False):
			return isinstance(instance, cls._target)
		return super().__instancecheck__(instance)

	def __subclasscheck__(cls, subclass):
		if cls.__dict__.get("_java_class_adapter_root", False):
			return bool(getattr(subclass, "_java_class_adapter", False))
		if cls.__dict__.get("_java_class_adapter", False):
			return issubclass(subclass, cls._target)
		return super().__subclasscheck__(subclass)


class _JavaClassAdapter(metaclass=_JavaClassAdapterMeta):
	"""Marker base for class proxies backed by Desktop Python shims."""
	_java_class_adapter_root = True

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls._target, cls._name)

	@classmethod
	def getName(cls):
		return cls.getClass().getName()


_java_class_adapters = {}


def _make_java_class_adapter(target, name=None):
	if not isinstance(target, type):
		return target
	name = name or getattr(target, "__qualname__", target.__name__)
	key = (target, name)
	adapter = _java_class_adapters.get(key)
	if adapter is None:
		if name is not None:
			_java_class_names.setdefault(target, name)
		simple_name = name.replace("$", ".").rsplit(".", 1)[-1]
		adapter = _JavaClassAdapterMeta(simple_name, (_JavaClassAdapter,), {
			"__module__": target.__module__,
			"_java_class_adapter": True,
			"_target": target,
			"_name": name,
		})
		_java_class_adapters[key] = adapter
	return adapter


def jclass(name):
	if not isinstance(name, str) or not name:
		raise TypeError("Java class name must be a non-empty string")
	from hook_utils import find_class
	target = find_class(name)
	if target is None:
		raise LookupError(f"Java class {name!r} is not available in AyuGram Desktop")
	if isinstance(target, _JavaClassAdapter):
		return target
	return _make_java_class_adapter(target)


class _JavaClassObject:
	@staticmethod
	def forName(name):
		from hook_utils import java_class
		resolved = java_class(name)
		if resolved is None:
			raise LookupError(f"Java class {name!r} is not available in AyuGram Desktop")
		return resolved


class _JavaModifier:
	PUBLIC = 0x0001
	PRIVATE = 0x0002
	PROTECTED = 0x0004
	STATIC = 0x0008
	FINAL = 0x0010
	SYNCHRONIZED = 0x0020
	VOLATILE = 0x0040
	TRANSIENT = 0x0080
	NATIVE = 0x0100
	INTERFACE = 0x0200
	ABSTRACT = 0x0400
	STRICT = 0x0800

	@staticmethod
	def isPublic(value): return bool(value & _JavaModifier.PUBLIC)
	@staticmethod
	def isPrivate(value): return bool(value & _JavaModifier.PRIVATE)
	@staticmethod
	def isProtected(value): return bool(value & _JavaModifier.PROTECTED)
	@staticmethod
	def isStatic(value): return bool(value & _JavaModifier.STATIC)
	@staticmethod
	def isFinal(value): return bool(value & _JavaModifier.FINAL)
	@staticmethod
	def isAbstract(value): return bool(value & _JavaModifier.ABSTRACT)
	@staticmethod
	def isInterface(value): return bool(value & _JavaModifier.INTERFACE)
	@staticmethod
	def isSynchronized(value): return bool(value & _JavaModifier.SYNCHRONIZED)
	@staticmethod
	def isVolatile(value): return bool(value & _JavaModifier.VOLATILE)
	@staticmethod
	def isTransient(value): return bool(value & _JavaModifier.TRANSIENT)
	@staticmethod
	def isNative(value): return bool(value & _JavaModifier.NATIVE)
	@staticmethod
	def isStrict(value): return bool(value & _JavaModifier.STRICT)


class _JavaReflectionArray:
	"""Common java.lang.reflect.Array operations over desktop arrays."""
	@staticmethod
	def newInstance(component_type, *dimensions):
		from hook_utils import java_class
		component = java_class(component_type)
		if component is None or component.isPrimitive() and component.getName() == "void":
			raise TypeError("Array component type must resolve to a non-void Java class")
		if len(dimensions) == 1 and isinstance(dimensions[0], (list, tuple)):
			dimensions = tuple(dimensions[0])
		if not dimensions:
			raise TypeError("Array.newInstance requires at least one dimension")
		for dimension in dimensions:
			if isinstance(dimension, bool) or not isinstance(dimension, int):
				raise TypeError("Array dimensions must be integers")
			if dimension < 0:
				raise ValueError("Array dimensions must be non-negative")

		def create(level):
			length = dimensions[level]
			if level + 1 < len(dimensions):
				result = _JavaArray(create(level + 1) for _ in range(length))
				result._component_type = _JavaArray
				return result
			default = {bool: False, int: 0, float: 0.0, str: "\0"}.get(component.target)
			result = _JavaArray([default] * length)
			result._component_type = component.target
			return result

		return create(0)

	@staticmethod
	def getLength(array):
		if not isinstance(array, _JavaArray):
			raise TypeError("Array.getLength requires a Java array")
		return array.length

	@staticmethod
	def get(array, index):
		return _JavaReflectionArray._at(array, index)

	@staticmethod
	def set(array, index, value):
		array, index = _JavaReflectionArray._at(array, index, return_index=True)
		component = getattr(array, "_component_type", None)
		if component is bool and type(value) is not bool:
			raise TypeError("Array.set requires a boolean value for boolean[]")
		if component is str and (not isinstance(value, str) or len(value) != 1):
			raise TypeError("Array.set requires a one-character string for char[]")
		if component is int and (isinstance(value, bool) or not isinstance(value, int)):
			raise TypeError("Array.set requires an integer value for an integer array")
		if component is float and (isinstance(value, bool) or not isinstance(value, (int, float))):
			raise TypeError("Array.set requires a number for a floating-point array")
		if component not in {None, bool, str, int, float} and not isinstance(value, component):
			raise TypeError("Array.set value is not assignable to the component type")
		array[index] = value

	@staticmethod
	def _at(array, index, return_index=False):
		if not isinstance(array, _JavaArray):
			raise TypeError("Array access requires a Java array")
		if isinstance(index, bool) or not isinstance(index, int):
			raise TypeError("Array index must be an integer")
		if index < 0 or index >= len(array):
			raise IndexError("Java array index out of bounds")
		return (array, index) if return_index else array[index]


class _JavaBoolean:
	"""Value wrapper for the common java.lang.Boolean constructor contract."""
	TYPE = bool

	def __init__(self, value=False):
		self._value = bool(value)

	def booleanValue(self):
		return self._value

	def __bool__(self):
		return self._value

	def __eq__(self, other):
		return self._value == bool(other)

	def __repr__(self):
		return "true" if self._value else "false"


class _JavaInteger(int):
	def __new__(cls, value=0, truncate=False):
		if isinstance(value, bool) or not isinstance(value, int):
			raise TypeError("int value must be an integer")
		if truncate:
			value = (value + (1 << 31)) % (1 << 32) - (1 << 31)
		elif not -(1 << 31) <= value < (1 << 31):
			raise OverflowError("int value is outside the signed 32-bit range")
		return super().__new__(cls, value)


class _JavaLong(int):
	def __new__(cls, value=0, truncate=False):
		if isinstance(value, bool) or not isinstance(value, int):
			raise TypeError("long value must be an integer")
		if truncate:
			value = (value + (1 << 63)) % (1 << 64) - (1 << 63)
		elif not -(1 << 63) <= value < (1 << 63):
			raise OverflowError("long value is outside the signed 64-bit range")
		return super().__new__(cls, value)


class _JavaShort(int):
	def __new__(cls, value=0, truncate=False):
		if isinstance(value, bool) or not isinstance(value, int):
			raise TypeError("short value must be an integer")
		if truncate:
			value = (value + (1 << 15)) % (1 << 16) - (1 << 15)
		elif not -(1 << 15) <= value < (1 << 15):
			raise OverflowError("short value must be between -32768 and 32767")
		return super().__new__(cls, value)


class _JavaFloat(float):
	def __new__(cls, value=0.0, truncate=False):
		if isinstance(value, bool) or not isinstance(value, (int, float)):
			raise TypeError("float value must be numeric")
		try:
			number = struct.unpack("!f", struct.pack("!f", float(value)))[0]
		except OverflowError:
			if not truncate:
				raise OverflowError("float value is outside the Java float range")
			number = -math.inf if value < 0 else math.inf
		return super().__new__(cls, number)


class _JavaDouble(float):
	def __new__(cls, value=0.0, truncate=False):
		if isinstance(value, bool) or not isinstance(value, (int, float)):
			raise TypeError("double value must be numeric")
		try:
			number = float(value)
		except OverflowError:
			if not truncate:
				raise OverflowError("double value is outside the Java double range")
			number = -math.inf if value < 0 else math.inf
		return super().__new__(cls, number)


class _JavaCharacter(str):
	def __new__(cls, value="\0"):
		if not isinstance(value, str) or len(value) != 1 or ord(value) > 0xFFFF:
			raise ValueError("char value must be one UTF-16 code unit")
		return super().__new__(cls, value)


class _JavaByte(int):
	def __new__(cls, value=0, truncate=False):
		if isinstance(value, bool) or not isinstance(value, int):
			raise TypeError("byte value must be an integer")
		if truncate:
			value = (value + 128) % 256 - 128
		elif not -128 <= value <= 127:
			raise OverflowError("byte value must be between -128 and 127")
		return super().__new__(cls, value)


class _JavaVoid:
	"""Chaquopy-compatible marker for methods with a Java void return type."""
	TYPE = type(None)

	def __new__(cls, *args, **kwargs):
		raise TypeError("java.jvoid cannot be instantiated")


class _JavaEnum:
	def __init__(self, name, ordinal=0):
		self._name = str(name)
		self._ordinal = int(ordinal)

	@classmethod
	def getClass(cls):
		return _JavaClassReflection(cls)

	def name(self):
		return self._name

	def ordinal(self):
		return self._ordinal

	def toString(self):
		return self._name


_JavaBoolean.TYPE = bool
_JavaByte.TYPE = int
_JavaByte.MAX_VALUE = (1 << 7) - 1
_JavaByte.MIN_VALUE = -(1 << 7)
_JavaShort.TYPE = int
_JavaShort.MAX_VALUE = (1 << 15) - 1
_JavaShort.MIN_VALUE = -(1 << 15)
_JavaInteger.TYPE = int
_JavaInteger.MAX_VALUE = (1 << 31) - 1
_JavaInteger.MIN_VALUE = -(1 << 31)
_JavaLong.TYPE = int
_JavaLong.MAX_VALUE = (1 << 63) - 1
_JavaLong.MIN_VALUE = -(1 << 63)
_JavaFloat.TYPE = float
_JavaDouble.TYPE = float
_JavaCharacter.TYPE = str
_JavaCharacter.MAX_VALUE = "\uffff"
_JavaCharacter.MIN_VALUE = "\0"


def install_modules():
	"""Install the import names used by common Telegram-only SDK plugins."""
	import importlib.util
	import sys
	import types

	def package(name):
		module = sys.modules.get(name)
		if module is None:
			module = types.ModuleType(name)
			module.__path__ = []
			sys.modules[name] = module
		return module

	org = package("org")
	telegram = package("org.telegram")
	messenger = package("org.telegram.messenger")
	browser = package("org.telegram.messenger.browser")
	tgnet = package("org.telegram.tgnet")
	ui = package("org.telegram.ui")
	adapters = package("org.telegram.ui.Adapters")
	stories = package("org.telegram.ui.Stories")
	stories_recorder = package("org.telegram.ui.Stories.recorder")
	actionbar = package("org.telegram.ui.ActionBar")
	cells = package("org.telegram.ui.Cells")
	components = package("org.telegram.ui.Components")
	premium = package("org.telegram.ui.Components.Premium")
	gifts = package("org.telegram.ui.Gifts")
	org.telegram = telegram
	telegram.messenger = messenger
	messenger.browser = browser
	browser.Browser = _Browser
	telegram.tgnet = tgnet
	telegram.ui = ui
	ui.Adapters = adapters
	adapters.MentionsAdapter = _DesktopMentionsAdapter
	ui.DialogsActivity = _DesktopDialogsActivity
	ui.Stories = stories
	stories.recorder = stories_recorder
	stories_recorder.ButtonWithCounterView = _DesktopButtonWithCounterView
	stories_recorder.HintView2 = _DesktopHintView2
	ui.ActionBar = actionbar
	actionbar.ActionBarMenuItem = _DesktopActionBarMenuItem
	actionbar.ActionBarMenuSubItem = _DesktopActionBarMenuSubItem
	ui.Cells = cells
	cells.DialogCell = _DesktopDialogCell
	cells.ChatMessageCell = _DesktopChatMessageCell
	cells.TextCheckCell = TextCheckCell
	cells.TextSettingsCell = TextSettingsCell
	cells.BaseCell = _DesktopBaseCell
	cells.BaseCell.RippleDrawableSafe = _AndroidDrawable.RippleDrawable
	cells.SlideIntChooseView = _DesktopSlideIntChooseView
	ui.Components = components
	components.ProfileActionsView = _DesktopProfileActionsView
	components.SharedMediaLayout = _DesktopSharedMediaLayout
	components.RecyclerListView = _DesktopRecyclerListView
	components.Premium = premium
	ui.Gifts = gifts
	actionbar.Theme = _DesktopTheme()
	actionbar.ActionBarPopupWindow = _DesktopActionBarPopupWindow
	actionbar.BottomSheet = _DesktopBottomSheet
	components.LayoutHelper = _DesktopLayoutHelper
	components.UItem = _DesktopUItem
	components.ItemOptions = _DesktopItemOptions
	components.EffectsTextView = TextView
	components.BulletinFactory = _DesktopBulletinFactory
	components.BackupImageView = BackupImageView
	components.AvatarDrawable = _DesktopAvatarDrawable
	components.CheckBox2 = CheckBox2
	components.EditTextBoldCursor = EditText
	components.RLottieImageView = _DesktopRlottieImageView
	components.ShareAlert = _DesktopShareAlert
	components.ChatActivityEnterView = _DesktopChatActivityEnterView
	chat = package("org.telegram.ui.Components.chat")
	layouts = package("org.telegram.ui.Components.chat.layouts")
	components.chat = chat
	chat.layouts = layouts
	layouts.ChatActivityChannelButtonsLayout = _DesktopChatActivityChannelButtonsLayout
	components.EditTextCaption = _DesktopEditTextCaption
	premium.StarParticlesView = _DesktopStarParticlesView
	gifts.GiftSheet = _DesktopGiftSheet
	messenger.ChatObject = ChatObject
	messenger.UserObject = UserObject
	messenger.DialogObject = DialogObject
	messenger.ContactsController = ContactsController
	messenger.UserConfig = UserConfig
	messenger.AccountInstance = AccountInstance
	messenger.FileLoader = FileLoader
	messenger.DownloadController = _DesktopDownloadController
	messenger.MediaDataController = _DesktopMediaDataController
	messenger.ApplicationLoader = ApplicationLoader
	messenger.NotificationCenterDelegate = NotificationCenterDelegate
	messenger.NotificationCenter = NotificationCenter
	messenger.SharedConfig = SharedConfig
	messenger.MessagesController = MessagesController
	messenger.LocationController = _DesktopLocationController
	messenger.MessagesStorage = _DesktopMessagesStorage
	messenger.MediaController = _DesktopMediaController
	messenger.AndroidUtilities = AndroidUtilities
	messenger.LocaleController = _DesktopLocaleController
	messenger.ImageLocation = _DesktopImageLocation
	messenger.DocumentObject = _DesktopDocumentObject
	messenger.SendMessagesHelper = _SendMessagesHelper
	from runtime import (
		DesktopMessage,
		TL_peerUser,
		TL_peerChat,
		TL_peerChannel,
		TL_messageMediaPhoto,
		TL_messageMediaDocument,
		TL_messageMediaEmpty,
		TL_messageMediaWebPage,
		TL_geoPoint,
		TL_messageMediaGeo,
		TL_documentAttributeFilename,
		TL_documentAttributeVideo,
		TL_documentAttributeAnimated,
		TL_documentAttributeAudio,
		TL_documentAttributeSticker,
		TL_documentAttributeImageSize,
	)
	class _DesktopMessageObject(DesktopMessage):
		"""Message proxy accepting Desktop data and Android's common ctor."""

		@classmethod
		def getClass(cls):
			return _JavaClassReflection(cls)

		def __init__(self, *args):
			if len(args) == 1:
				self.currentAccount = get_selected_account()
				super().__init__(args[0])
				return
			if len(args) != 4:
				raise TypeError(
					"MessageObject expects a desktop message or "
					"(account, message, generateLayout, checkMediaExists)")
			account, message, _generate_layout, _check_media_exists = args
			if isinstance(account, bool) or not isinstance(account, int):
				raise TypeError("MessageObject account must be an integer")
			if isinstance(message, DesktopMessage):
				data = message._data
			elif isinstance(message, dict):
				data = message
			else:
				raise TypeError(
					"MessageObject requires a desktop message proxy")
			self.currentAccount = account
			super().__init__(data)

	messenger.MessageObject = _DesktopMessageObject
	messenger.R = _DesktopResourceTable("org.telegram.messenger")
	from client_utils import _DesktopDispatchQueue
	messenger.DispatchQueue = _DesktopDispatchQueue
	messenger.Utilities = SimpleNamespace(
		Callback=_UtilitiesCallback,
		Callback2=_UtilitiesCallback2,
		Callback3=_UtilitiesCallback3,
		CallbackReturn=_UtilitiesCallbackReturn,
		Callback2Return=_UtilitiesCallback2Return,
		Callback3Return=_UtilitiesCallback3Return,
		pluginsQueue=_DesktopPluginsController.pluginsQueue,
		getClass=lambda: _JavaClassReflection(_UtilitiesCallback))
	ui.LaunchActivity = LaunchActivity
	ui.SettingsActivity = _DesktopSettingsActivity
	# Telegram exposes ChatActivity as the current chat fragment. AyuGram's
	# worker bridge supplies a read-only peer fragment with the same portable
	# getters, so alias it for plugins that perform isinstance checks.
	ui.ChatActivity = DesktopFragment
	tgnet.ConnectionsManager = ConnectionsManager
	tgnet.TLRPC = SimpleNamespace(
		Message=_DesktopTLRPCMessage,
		Document=_DesktopTLRPCDocument,
		TL_profileTabPosts=_ProfileTabPosts,
		TL_profileTabGifts=_ProfileTabGifts,
		TL_profileTabMedia=_ProfileTabMedia,
		TL_profileTabFiles=_ProfileTabFiles,
		TL_profileTabMusic=_ProfileTabMusic,
		TL_profileTabVoice=_ProfileTabVoice,
		TL_profileTabLinks=_ProfileTabLinks,
		TL_profileTabGifs=_ProfileTabGifs,
		TL_channels_getFullChannel=_GetFullChannel,
		TL_messages_getFullChat=_GetFullChat,
		TL_messages_setTyping=_SetTyping,
		TL_messages_checkChatInvite=_CheckChatInvite,
		TL_users_getFullUser=_GetFullUser,
		TL_contacts_getContacts=_GetContacts,
		TL_contacts_search=_SearchContacts,
		TL_contacts_resolveUsername=_ResolveUsername,
		TL_contacts_resolvePhone=_ResolvePhone,
		TL_contacts_getBlocked=_GetBlocked,
		TL_messages_getDialogFilters=_GetDialogFilters,
		TL_contacts_getContactIDs=_GetContactIDs,
		TL_contacts_getStatuses=_GetContactStatuses,
		TL_messages_getHistory=_GetHistory,
		TL_messages_getScheduledHistory=_GetScheduledHistory,
		TL_messages_getScheduledMessages=_GetScheduledMessages,
		TL_messages_getRecentLocations=_GetRecentLocations,
		TL_inputDocumentFileLocation=_InputDocumentFileLocation,
		TL_upload_getFile=_GetFile,
		TL_messages_search=_SearchMessages,
		TL_messages_searchGlobal=_SearchGlobal,
		TL_messages_getSearchCounters=_GetSearchCounters,
		TL_inputMessagesFilterEmpty=_MessagesFilter,
		TL_inputMessagesFilterPhotos=_MessagesFilterPhotos,
		TL_inputMessagesFilterVideo=_MessagesFilterVideo,
		TL_inputMessagesFilterPhotoVideo=_MessagesFilterPhotoVideo,
		TL_inputMessagesFilterDocument=_MessagesFilterDocument,
		TL_inputMessagesFilterUrl=_MessagesFilterUrl,
		TL_inputMessagesFilterGif=_MessagesFilterGif,
		TL_inputMessagesFilterVoice=_MessagesFilterVoice,
		TL_inputMessagesFilterMusic=_MessagesFilterMusic,
		TL_inputMessagesFilterChatPhotos=_MessagesFilterChatPhotos,
		TL_inputMessagesFilterPhoneCalls=_MessagesFilterPhoneCalls,
		TL_inputMessagesFilterRoundVoice=_MessagesFilterRoundVoice,
		TL_inputMessagesFilterRoundVideo=_MessagesFilterRoundVideo,
		TL_inputMessagesFilterMyMentions=_MessagesFilterMyMentions,
		TL_inputMessagesFilterGeo=_MessagesFilterGeo,
		TL_inputMessagesFilterContacts=_MessagesFilterContacts,
		TL_inputMessagesFilterPinned=_MessagesFilterPinned,
		TL_messages_getReplies=_GetReplies,
		TL_messages_getDialogs=_GetDialogs,
		TL_messages_getSavedDialogs=_GetSavedDialogs,
		TL_messages_getPeerDialogs=_GetPeerDialogs,
		TL_messages_getPinnedDialogs=_GetPinnedDialogs,
		TL_messages_getMessageReactionsList=_GetMessageReactionsList,
		TL_messages_getUnreadReactions=_GetUnreadReactions,
		TL_messages_readReactions=_ReadReactions,
		TL_messages_getUnreadMentions=_GetUnreadMentions,
		TL_messages_readMentions=_ReadMentions,
		TL_messages_readHistory=_ReadHistory,
		TL_messages_deleteHistory=_DeleteHistory,
		TL_channels_readHistory=_ReadChannelHistory,
		TL_messages_readDiscussion=_ReadDiscussion,
		TL_messages_deleteTopicHistory=_DeleteTopicHistory,
		TL_messages_readSavedHistory=_ReadSavedHistory,
		TL_messages_getMessageReadParticipants=_GetMessageReadParticipants,
		TL_messages_getMessagesViews=_GetMessagesViews,
		TL_messages_getAvailableReactions=_GetAvailableReactions,
		TL_messages_getEmojiGroups=_GetEmojiGroups,
		TL_messages_getSavedReactionTags=_GetSavedReactionTags,
		TL_messages_getEmojiStickers=_GetEmojiStickers,
		TL_messages_getFeaturedEmojiStickers=_GetFeaturedEmojiStickers,
		TL_messages_getStickerSet=_GetStickerSet,
		TL_messages_getRecentStickers=_GetRecentStickers,
		TL_messages_getRecentReactions=_GetRecentReactions,
		TL_messages_getAllStickers=_GetAllStickers,
		TL_messages_getFeaturedStickers=_GetFeaturedStickers,
		TL_messages_getMaskStickers=_GetMaskStickers,
		TL_messages_getFavedStickers=_GetFavedStickers,
		TL_messages_getMyStickers=_GetMyStickers,
		TL_messages_getQuickReplies=_GetQuickReplies,
		TL_messages_checkQuickReplyShortcut=_CheckQuickReplyShortcut,
		TL_messages_getQuickReplyMessages=_GetQuickReplyMessages,
		TL_messages_editQuickReplyShortcut=_EditQuickReplyShortcut,
		TL_messages_deleteQuickReplyShortcut=_DeleteQuickReplyShortcut,
		TL_messages_deleteQuickReplyMessages=_DeleteQuickReplyMessages,
		TL_messages_getEmojiProfilePhotoGroups=_GetEmojiProfilePhotoGroups,
		TL_messages_getEmojiStickerGroups=_GetEmojiStickerGroups,
		TL_messages_getDefaultHistoryTTL=_GetDefaultHistoryTTL,
		TL_messages_getPeerSettings=_GetPeerSettings,
		TL_messages_getEmojiURL=_GetEmojiURL,
		TL_messages_clearRecentStickers=_ClearRecentStickers,
		TL_messages_clearRecentReactions=_ClearRecentReactions,
		TL_messages_getCustomEmojiDocuments=_GetCustomEmojiDocuments,
		TL_inputStickerSetID=_InputStickerSetID,
		TL_inputStickerSetShortName=_InputStickerSetShortName,
		TL_inputStickerSetEmpty=_InputStickerSetEmpty,
		TL_inputStickerSetAnimatedEmoji=_InputStickerSetAnimatedEmoji,
		TL_inputStickerSetDice=_InputStickerSetDice,
		TL_inputStickerSetAnimatedEmojiAnimations=_InputStickerSetAnimatedEmojiAnimations,
		TL_inputStickerSetPremiumGifts=_InputStickerSetPremiumGifts,
		TL_inputStickerSetEmojiGenericAnimations=_InputStickerSetEmojiGenericAnimations,
		TL_inputStickerSetEmojiDefaultStatuses=_InputStickerSetEmojiDefaultStatuses,
		TL_inputStickerSetEmojiDefaultTopicIcons=_InputStickerSetEmojiDefaultTopicIcons,
		TL_inputStickerSetEmojiChannelDefaultStatuses=_InputStickerSetEmojiChannelDefaultStatuses,
		TL_inputStickerSetTonGifts=_InputStickerSetTonGifts,
		TL_messages_sendReaction=_SendReaction,
		TL_messages_sendPaidReaction=_SendPaidReaction,
		TL_paidReactionPrivacyDefault=_PaidReactionPrivacyDefault,
		TL_paidReactionPrivacyAnonymous=_PaidReactionPrivacyAnonymous,
		TL_paidReactionPrivacyPeer=_PaidReactionPrivacyPeer,
		TL_reactionEmoji=_ReactionEmoji,
		TL_reactionCustomEmoji=_ReactionCustomEmoji,
		TL_reactionPaid=_ReactionPaid,
		TL_replyInlineMarkup=_ReplyInlineMarkup,
		TL_keyboardInlineButtonRow=_KeyboardInlineButtonRow,
		TL_keyboardInlineButton=_KeyboardInlineButton,
		TL_inlineButtonTypeUrl=_InlineButtonTypeUrl,
		TL_inlineButtonTypeUrlAuth=_InlineButtonTypeUrlAuth,
		TL_inlineButtonTypeWebView=_InlineButtonTypeWebView,
		TL_inlineButtonTypeCallback=_InlineButtonTypeCallback,
		TL_inlineButtonTypeGame=_InlineButtonTypeGame,
		TL_inlineButtonTypeBuy=_InlineButtonTypeBuy,
		TL_inlineButtonTypeSwitchInline=_InlineButtonTypeSwitchInline,
		TL_inlineButtonTypeUserProfile=_InlineButtonTypeUserProfile,
		TL_inlineButtonTypeCopy=_InlineButtonTypeCopy,
		TL_inlineButtonTypeDisabled=_InlineButtonTypeDisabled,
		TL_inlineQueryPeerTypeSameBotPM=lambda: _InlineQueryPeerType("same_bot_pm"),
		TL_inlineQueryPeerTypePM=lambda: _InlineQueryPeerType("pm"),
		TL_inlineQueryPeerTypeChat=lambda: _InlineQueryPeerType("chat"),
		TL_inlineQueryPeerTypeMegagroup=lambda: _InlineQueryPeerType("megagroup"),
		TL_inlineQueryPeerTypeBroadcast=lambda: _InlineQueryPeerType("broadcast"),
		TL_inlineQueryPeerTypeBotPM=lambda: _InlineQueryPeerType("bot_pm"),
		TL_keyboardButtonStyle=_KeyboardButtonStyle,
		TL_messages_sendMessage=_SendMessage,
		TL_messages_sendInlineBotResult=_SendInlineBotResult,
		TL_sendMessageTypingAction=lambda: _SendMessageAction("typing"),
		TL_sendMessageCancelAction=lambda: _SendMessageAction("cancel"),
		TL_sendMessageRecordVideoAction=lambda: _SendMessageAction("record_video"),
		TL_sendMessageUploadVideoAction=lambda progress=0: _SendMessageAction("upload_video", progress),
		TL_sendMessageRecordAudioAction=lambda: _SendMessageAction("record_audio"),
		TL_sendMessageUploadAudioAction=lambda progress=0: _SendMessageAction("upload_audio", progress),
		TL_sendMessageUploadPhotoAction=lambda progress=0: _SendMessageAction("upload_photo", progress),
		TL_sendMessageUploadDocumentAction=lambda progress=0: _SendMessageAction("upload_document", progress),
		TL_sendMessageGeoLocationAction=lambda: _SendMessageAction("geo_location"),
		TL_sendMessageChooseContactAction=lambda: _SendMessageAction("choose_contact"),
		TL_sendMessageGamePlayAction=lambda: _SendMessageAction("game_play"),
		TL_speakingInGroupCallAction=lambda: _SendMessageAction("speaking_in_group_call"),
		TL_sendMessageRecordRoundAction=lambda: _SendMessageAction("record_round"),
		TL_sendMessageUploadRoundAction=lambda progress=0: _SendMessageAction("upload_round", progress),
		TL_sendMessageHistoryImportAction=lambda progress=0: _SendMessageAction("history_import", progress),
		TL_sendMessageChooseStickerAction=lambda: _SendMessageAction("choose_sticker"),
		TL_sendMessageTextDraftAction=lambda: _SendMessageAction("text_draft"),
		TL_inputSendMessageRichMessageDraftAction=lambda: _SendMessageAction("rich_draft"),
		TL_sendMessageStopDraftAction=lambda: _SendMessageAction("stop_draft"),
		TL_inputRichMessageHTML=lambda: _InputRichMessageText("html"),
		TL_inputRichMessageMarkdown=lambda: _InputRichMessageText("markdown"),
		TL_inputRichMessage=lambda: _InputRichMessageText("blocks"),
		TL_inputRichFilePhoto=lambda: _InputRichFile("photo"),
		TL_inputRichFileDocument=lambda: _InputRichFile("document"),
		TL_textEmpty=lambda: _RichText("empty"),
		TL_textPlain=lambda: _RichText("plain"),
		TL_textBold=lambda: _RichText("bold"),
		TL_textItalic=lambda: _RichText("italic"),
		TL_textUnderline=lambda: _RichText("underline"),
		TL_textStrike=lambda: _RichText("strike"),
		TL_textFixed=lambda: _RichText("fixed"),
		TL_textUrl=lambda: _RichText("url"),
		TL_textEmail=lambda: _RichText("email"),
		TL_textConcat=lambda: _RichText("concat"),
		TL_textSubscript=lambda: _RichText("subscript"),
		TL_textSuperscript=lambda: _RichText("superscript"),
		TL_textMarked=lambda: _RichText("marked"),
		TL_textSpoiler=lambda: _RichText("spoiler"),
		TL_textPhone=lambda: _RichText("phone"),
		TL_textCustomEmoji=lambda: _RichText("custom_emoji"),
		TL_textMentionName=lambda: _RichText("mention_name"),
		TL_textMention=lambda: _RichText("mention"),
		TL_textHashtag=lambda: _RichText("hashtag"),
		TL_textBotCommand=lambda: _RichText("bot_command"),
		TL_textCashtag=lambda: _RichText("cashtag"),
		TL_textAutoUrl=lambda: _RichText("auto_url"),
		TL_textAutoEmail=lambda: _RichText("auto_email"),
		TL_textAutoPhone=lambda: _RichText("auto_phone"),
		TL_textBankCard=lambda: _RichText("bank_card"),
		TL_textTonAddress=lambda: _RichText("ton_address"),
		TL_pageCaption=_PageCaption,
		TL_pageBlockPhoto=lambda: _PageBlock("photo"),
		TL_pageBlockVideo=lambda: _PageBlock("video"),
		TL_pageBlockBlockquote=lambda: _PageBlock("blockquote"),
		TL_pageBlockPullquote=lambda: _PageBlock("pullquote"),
		TL_pageBlockParagraph=lambda: _PageBlock("paragraph"),
		TL_pageBlockTitle=lambda: _PageBlock("title"),
		TL_pageBlockSubtitle=lambda: _PageBlock("subtitle"),
		TL_pageBlockHeader=lambda: _PageBlock("header"),
		TL_pageBlockSubheader=lambda: _PageBlock("subheader"),
		TL_pageBlockPreformatted=lambda: _PageBlock("preformatted"),
		TL_pageBlockFooter=lambda: _PageBlock("footer"),
		TL_pageBlockAuthorDate=lambda: _PageBlock("author_date"),
		TL_pageBlockKicker=lambda: _PageBlock("kicker"),
		TL_pageBlockHeading1=lambda: _PageBlock("heading1"),
		TL_pageBlockHeading2=lambda: _PageBlock("heading2"),
		TL_pageBlockHeading3=lambda: _PageBlock("heading3"),
		TL_pageBlockHeading4=lambda: _PageBlock("heading4"),
		TL_pageBlockHeading5=lambda: _PageBlock("heading5"),
		TL_pageBlockHeading6=lambda: _PageBlock("heading6"),
		TL_pageBlockThinking=lambda: _PageBlock("thinking"),
		TL_pageBlockUnsupported=lambda: _PageBlock("unsupported"),
		TL_pageBlockDivider=lambda: _PageBlock("divider"),
		TL_pageBlockAnchor=lambda: _PageBlock("anchor"),
		TL_pageBlockMath=lambda: _PageBlock("math"),
		TL_pageBlockCover=lambda: _PageBlock("cover"),
		TL_pageBlockDetails=lambda: _PageBlock("details"),
		TL_pageBlockBlockquoteBlocks=lambda: _PageBlock("blockquote_blocks"),
		TL_pageBlockCollage=lambda: _PageBlock("collage"),
		TL_pageBlockSlideshow=lambda: _PageBlock("slideshow"),
		TL_inputPageBlockMap=lambda: _PageBlock("map"),
		TL_pageBlockAudio=lambda: _PageBlock("audio"),
		TL_pageBlockDocument=lambda: _PageBlock("document"),
		TL_pageBlockList=lambda: _PageBlock("list"),
		TL_pageBlockOrderedList=lambda: _PageBlock("ordered_list"),
		TL_pageBlockTable=lambda: _PageBlock("table"),
		TL_pageBlockRelatedArticles=lambda: _PageBlock("related_articles"),
		TL_pageRelatedArticle=_PageRelatedArticle,
		TL_pageBlockButtonRow=lambda: _PageBlock("button_row"),
		TL_pageBlockEmbed=lambda: _PageBlock("embed"),
		TL_pageBlockEmbedPost=lambda: _PageBlock("embed_post"),
		TL_pageBlockChannel=lambda: _PageBlock("channel"),
		TL_pageButton=_PageButton,
		TL_richButtonStyle=_RichButtonStyle,
		TL_pageListItemText=lambda: _PageListItem("text"),
		TL_pageListItemBlocks=lambda: _PageListItem("blocks"),
		TL_pageListOrderedItemText=lambda: _PageListItem("ordered_text"),
		TL_pageListOrderedItemBlocks=lambda: _PageListItem("ordered_blocks"),
		TL_pageTableCell=_PageTableCell,
		TL_pageTableRow=_PageTableRow,
		TL_textWithEntities=_TextWithEntities,
		TL_messages_sendMedia=_SendMedia,
		TL_messages_sendMultiMedia=_SendMultiMedia,
		TL_inputQuickReplyShortcut=_InputQuickReplyShortcut,
		TL_inputQuickReplyShortcutId=_InputQuickReplyShortcutId,
		TL_starsAmount=_StarsAmount,
		TL_suggestedPost=_SuggestedPost,
		TL_inputPhoto=_InputPhoto,
		TL_inputDocument=_InputDocument,
		TL_inputMediaPhoto=_InputMediaPhoto,
		TL_inputMediaDocument=_InputMediaDocument,
		TL_inputGeoPoint=_InputGeoPoint,
		TL_inputMediaGeoPoint=_InputMediaGeoPoint,
		TL_inputMediaVenue=_InputMediaVenue,
		TL_inputMediaContact=_InputMediaContact,
		TL_inputMediaWebPage=_InputMediaWebPage,
		TL_poll=_Poll,
		TL_pollAnswer=_PollAnswer,
		TL_pollAnswerVoters=_PollAnswerVoters,
		TL_pollResults=_PollResults,
		TL_messageMediaPoll=_MessageMediaPoll,
		TL_inputMediaPoll=_InputMediaPoll,
		TL_inputMediaDice=_InputMediaDice,
		TL_inputMediaStory=_InputMediaStory,
		TL_inputMediaStakeDice=_InputMediaStakeDice,
		TL_inputSingleMedia=_InputSingleMedia,
		TL_messageEntityBold=_entity_constructor("bold"),
		TL_messageEntityItalic=_entity_constructor("italic"),
		TL_messageEntityUnderline=_entity_constructor("underline"),
		TL_messageEntityStrike=_entity_constructor("strike"),
		TL_messageEntityCode=_entity_constructor("code"),
		TL_messageEntityPre=_entity_constructor("pre", ("language",)),
		TL_messageEntitySpoiler=_entity_constructor("spoiler"),
		TL_messageEntityBlockquote=_entity_constructor("blockquote", ("collapsed",)),
		TL_messageEntityTextUrl=_entity_constructor("text_link", ("url",)),
		TL_messageEntityCustomEmoji=_entity_constructor("custom_emoji", ("document_id",)),
		TL_messageEntityUrl=_entity_constructor("url"),
		TL_messageEntityEmail=_entity_constructor("email"),
		TL_messageEntityMention=_entity_constructor("mention"),
		TL_messageEntityHashtag=_entity_constructor("hashtag"),
		TL_messageEntityBotCommand=_entity_constructor("bot_command"),
		TL_messageEntityPhone=_entity_constructor("phone"),
		TL_messageEntityCashtag=_entity_constructor("cashtag"),
		TL_messages_forwardMessages=_ForwardMessages,
		TL_inputReplyToMessage=_InputReplyToMessage,
		TL_messages_deleteMessages=_DeleteMessages,
		TL_messages_deleteChatUser=_DeleteChatUser,
		TL_messages_editChatAdmin=_EditChatAdmin,
		TL_channels_deleteMessages=_DeleteChannelMessages,
		TL_messages_deleteScheduledMessages=_DeleteScheduledMessages,
		TL_channels_getParticipant=_GetChannelParticipant,
		TL_channels_getParticipants=_GetChannelParticipants,
		TL_channels_joinChannel=_JoinChannel,
		TL_contact=TLContact,
		TL_channelParticipantsRecent=_channel_participants_filter("recent"),
		TL_channelParticipantsAdmins=_channel_participants_filter("admins"),
		TL_channelParticipantsBots=_channel_participants_filter("bots"),
		TL_channelParticipantsSearch=_channel_participants_filter("search", True),
		TL_channelParticipantsBanned=_channel_participants_filter("banned", True),
		TL_channelParticipantsKicked=_channel_participants_filter("kicked", True),
		TL_channelParticipantsContacts=_channel_participants_filter("contacts", True),
		TL_channelParticipantsMentions=_channel_participants_mentions,
		TL_inputChannel=InputChannel,
		TL_chatEmpty=lambda: _ChatObject("chat_empty"),
		TL_chatForbidden=lambda: _ChatObject("chat_forbidden"),
		TL_channelForbidden=lambda: _ChatObject("channel_forbidden"),
		TL_communityForbidden=lambda: _ChatObject("community_forbidden"),
		TL_chatPhotoEmpty=lambda: _ChatPhoto("empty"),
		TL_chatPhoto=lambda: _ChatPhoto("photo"),
		TL_username=_ChatUsername,
		TL_recentStory=_RecentStory,
		TL_peerColor=_PeerColor,
		TL_peerColorCollectible=lambda: _PeerColor("collectible"),
		TL_emojiStatusEmpty=lambda: _EmojiStatus("empty"),
		TL_emojiStatus=lambda: _EmojiStatus("emoji"),
		TL_emojiStatusCollectible=lambda: _EmojiStatus("collectible"),
		TL_chatAdminRights=lambda: _ChatRights("admin"),
		TL_chatBannedRights=lambda: _ChatRights("banned"),
		TL_restrictionReason=_RestrictionReason,
		TL_inputPeerSelf=_InputPeerSelf,
		TL_inputUser=InputUser,
		TL_inputUserSelf=_InputUserSelf,
		TL_inputDialogPeer=_InputDialogPeer,
		TL_inputDialogPeerFolder=_InputDialogPeerFolder,
		TL_inputDialogPeerCommunity=_InputDialogPeerCommunity,
		TL_messages_getMessages=_GetMessages,
		TL_messages_getMessageEditData=_GetMessageEditData,
		TL_messages_editMessage=_EditMessage,
		TL_channels_getMessages=_GetChannelMessages,
		TL_messages_getPollResults=_GetPollResults,
		TL_messages_getDiscussionMessage=_GetDiscussionMessage,
		TL_messages_getBotApp=_GetBotApp,
		TL_messages_getOnlines=_GetOnlines,
		TL_messages_getForumTopics=_GetForumTopics,
		TL_messages_getForumTopicsByID=_GetForumTopicsByID,
		TL_messages_getDialogUnreadMarks=_GetDialogUnreadMarks,
		TL_inputBotAppID=_InputBotAppID,
		TL_inputBotAppShortName=_InputBotAppShortName,
		TL_messages_getBotCallbackAnswer=_GetBotCallbackAnswer,
		TL_messages_getWebPagePreview=_GetWebPagePreview,
		TL_messages_sendVote=_SendVote,
		TL_messages_getChats=_GetChats,
		TL_users_getUsers=_GetUsers,
		TL_messages_readMessageContents=_ReadMessageContents,
		TL_channels_readMessageContents=_ReadChannelMessageContents,
		TL_inputPeerUser=_InputPeerUser,
		TL_inputPeerChat=_InputPeerChat,
		TL_inputPeerChannel=_InputPeerChannel,
		TL_inputPeerEmpty=_InputPeerEmpty,
		TL_inputPeerDialog=_InputPeerDialog,
		TL_peerUser=TL_peerUser,
		TL_peerChat=TL_peerChat,
		TL_peerChannel=TL_peerChannel,
		TL_user=_TLUser,
		TL_chat=_TLChat,
		TL_channel=_TLChannel,
		TL_messageMediaPhoto=TL_messageMediaPhoto,
		TL_messageMediaDocument=TL_messageMediaDocument,
		TL_messageMediaEmpty=TL_messageMediaEmpty,
		TL_messageMediaWebPage=TL_messageMediaWebPage,
		TL_geoPoint=TL_geoPoint,
		TL_messageMediaGeo=TL_messageMediaGeo,
		TL_documentAttributeFilename=TL_documentAttributeFilename,
		TL_documentAttributeVideo=TL_documentAttributeVideo,
		TL_documentAttributeAnimated=TL_documentAttributeAnimated,
		TL_documentAttributeAudio=TL_documentAttributeAudio,
		TL_documentAttributeSticker=TL_documentAttributeSticker,
		TL_documentAttributeImageSize=TL_documentAttributeImageSize,
	)
	tgnet.TLObject = TLObject
	tgnet.RequestDelegate = RequestDelegate
	tgnet.RequestTimeDelegate = RequestTimeDelegate
	java = package("java")
	java.jboolean = _JavaBoolean
	java.jbyte = _JavaByte
	java.jshort = _JavaShort
	java.jint = _JavaInteger
	java.jlong = _JavaLong
	java.jfloat = _JavaFloat
	java.jdouble = _JavaDouble
	java.jchar = _JavaCharacter
	java.jvoid = _JavaVoid
	java_lang = package("java.lang")
	java.lang = java_lang
	java_lang.Boolean = _JavaBoolean
	java_lang.Byte = _JavaByte
	java_lang.Short = _JavaShort
	java_lang.Integer = _JavaInteger
	java_lang.Long = _JavaLong
	java_lang.Float = _JavaFloat
	java_lang.Double = _JavaDouble
	java_lang.Character = _JavaCharacter
	java_lang.Void = _JavaVoid
	java_lang.String = _JavaString
	java_lang.CharSequence = str
	java_lang.System = _JavaSystem
	java_lang.Runtime = _JavaRuntime
	java_lang.Math = _JavaMath
	java_lang.StrictMath = _JavaMath
	java_lang.Object = _JavaObject
	java_lang.Enum = _JavaEnum
	java_lang.StringBuilder = _JavaStringBuilder
	java_lang.Class = _JavaClassObject
	java_lang.Runnable = _JavaRunnable
	java_lang.Thread = _JavaThread
	java_lang.StackTraceElement = _JavaStackTraceElement
	for _java_type in (_JavaBoolean, _JavaByte, _JavaShort, _JavaInteger,
			_JavaLong, _JavaFloat, _JavaDouble, _JavaCharacter, _JavaString,
			_JavaObject):
		if not hasattr(_java_type, "getClass") or not isinstance(
				getattr(_java_type, "getClass"), classmethod):
			setattr(_java_type, "getClass", classmethod(
				lambda cls: _JavaClassReflection(cls)))
	java_reflect = package("java.lang.reflect")
	java_lang.reflect = java_reflect
	java_reflect.Array = _JavaReflectionArray
	from xposed import FieldReference
	java_reflect.Field = FieldReference
	java_reflect.Modifier = _JavaModifier
	java_util = package("java.util")
	java.util = java_util
	java_util_concurrent = package("java.util.concurrent")
	java_util.concurrent = java_util_concurrent
	java_util_concurrent.TimeUnit = _JavaTimeUnit
	java_util_concurrent.Callable = _JavaCallable
	java_util_concurrent.Future = _JavaFuture
	java_util_concurrent.ExecutorService = _JavaExecutorService
	java_util_concurrent.Executors = _JavaExecutors
	java_util_concurrent.CountDownLatch = _JavaCountDownLatch
	java_util_concurrent.Semaphore = _JavaSemaphore
	java_util_concurrent.ConcurrentHashMap = _JavaConcurrentHashMap
	java_util_concurrent_locks = package("java.util.concurrent.locks")
	java_util_concurrent.locks = java_util_concurrent_locks
	java_util_concurrent_locks.ReentrantLock = _JavaReentrantLock
	java_util_concurrent_atomic = package("java.util.concurrent.atomic")
	java_util_concurrent.atomic = java_util_concurrent_atomic
	java_util_concurrent_atomic.AtomicBoolean = _JavaAtomicBoolean
	java_util_concurrent_atomic.AtomicInteger = _JavaAtomicInteger
	java_util_concurrent_atomic.AtomicLong = _JavaAtomicLong
	java_util_concurrent_atomic.AtomicReference = _JavaAtomicReference
	java_util.ArrayList = _MutableVector
	java_util.List = _MutableVector
	java_util.Collection = _MutableVector
	java_util.Iterator = _JavaIterator
	java_util.HashMap = _JavaMap
	java_util.LinkedHashMap = _JavaMap
	java_util.Map = _JavaMap
	_JavaMap.Entry = _JavaMapEntry
	java_util.HashSet = _JavaSet
	java_util.LinkedHashSet = _JavaSet
	java_util.Set = _JavaSet
	java_util.Arrays = _JavaArrays
	java_util.Collections = _JavaCollections
	java_util.Locale = _JavaLocale
	java_util.Scanner = _JavaScanner
	from hook_utils import dynamic_proxy, jarray
	java.jclass = jclass
	java.dynamic_proxy = dynamic_proxy
	java.static_proxy = dynamic_proxy
	java.jarray = jarray
	java.jbyte = _JavaByte
	chaquopy = package("java.chaquopy")
	chaquopy.dynamic_proxy = dynamic_proxy
	chaquopy_dynamic_proxy = types.ModuleType(
		"java.chaquopy.dynamic_proxy")
	chaquopy_dynamic_proxy.dynamic_proxy = dynamic_proxy
	sys.modules[chaquopy_dynamic_proxy.__name__] = chaquopy_dynamic_proxy
	java.chaquopy = chaquopy
	java_io = package("java.io")
	java.io = java_io
	java_io.File = _DesktopFile
	java_io.FileInputStream = _DesktopFileInputStream
	java_io.FileOutputStream = _DesktopFileOutputStream
	java_io.ByteArrayInputStream = _DesktopByteArrayInputStream
	java_io.ByteArrayOutputStream = _DesktopByteArrayOutputStream
	java_reflect.Member = MethodReference
	java_reflect.Method = MethodReference
	java_lang_ref = package("java.lang.ref")
	java_lang.ref = java_lang_ref
	class _DesktopWeakReference:
		def __init__(self, value): self._reference = weakref.ref(value)
		def get(self): return self._reference()
		def clear(self): self._reference = lambda: None
	java_lang_ref.WeakReference = _DesktopWeakReference
	java_net = package("java.net")
	java.net = java_net
	java_net.URL = _DesktopUrl
	java_net.URI = _DesktopUri
	java_net.HttpURLConnection = _DesktopHttpConnection
	java_nio = package("java.nio")
	java.nio = java_nio
	java_nio.ByteBuffer = _DesktopByteBuffer
	dalvik = package("dalvik")
	dalvik_system = package("dalvik.system")
	dalvik.system = dalvik_system
	dalvik_system.InMemoryDexClassLoader = _DesktopInMemoryDexClassLoader
	dalvik_system.DexClassLoader = _DesktopPathDexClassLoader
	de = package("de")
	de_robv = package("de.robv")
	de_robv_android = package("de.robv.android")
	de_robv_android_xposed = package("de.robv.android.xposed")
	de.robv = de_robv
	de_robv.android = de_robv_android
	de_robv_android.xposed = de_robv_android_xposed
	de_robv_android_xposed.XC_MethodHook = XC_MethodHook
	de_robv_android_xposed.XposedBridge = XposedBridge
	android = package("android")
	android_app = package("android.app")
	android_pm = package("android.content.pm")
	android.R = _DesktopResourceTable("android")
	android.Manifest = _DesktopManifest
	android.content = package("android.content")
	android_content = android.content
	android_content.pm = android_pm
	android_pm.PackageManager = _DesktopPackageManager
	android_pm.ApplicationInfo = _DesktopApplicationInfo
	android_pm.ActivityInfo = _DesktopActivityInfo
	android_pm.ResolveInfo = _DesktopResolveInfo
	android_pm.PackageInfo = _DesktopPackageInfo
	android_content.ClipDescription = _DesktopClipDescription
	android_content.IntentFilter = _DesktopIntentFilter
	android_content.ComponentName = _DesktopComponentName
	android_content.BroadcastReceiver = _DesktopBroadcastReceiver
	android_content.ServiceConnection = _DesktopServiceConnection
	android.app = android_app
	android_app.Activity = _DesktopActivity
	android_app.Fragment = _DesktopFragment
	android_app.FragmentManager = _DesktopFragmentManager
	android_app.FragmentTransaction = _DesktopFragmentTransaction
	android_app.Application = _DesktopApplication
	android_app.Dialog = _DesktopDialog
	android_app.Service = _DesktopService
	android_app.Notification = _DesktopNotification
	android_app.NotificationChannel = _DesktopNotificationChannel
	android_app.NotificationManager = _DesktopNotificationManager
	android_app.PendingIntent = _DesktopPendingIntent
	android_os = package("android.os")
	android.os = android_os
	android_os.Handler = _DesktopHandler
	android_os.Message = _AndroidMessage
	android_os.Parcel = _AndroidParcel
	android_os.Parcelable = _AndroidParcel.Parcelable
	android_os.Binder = _AndroidBinder
	android_os.IBinder = _AndroidBinder
	android_os.Looper = _DesktopLooper
	android_os.MessageQueue = _DesktopMessageQueue
	android_os.SystemClock = _AndroidSystemClock
	android_os.Bundle = _AndroidBundle
	android_os.ParcelFileDescriptor = _DesktopParcelFileDescriptor
	android_graphics = package("android.graphics")
	android_graphics_drawable = package("android.graphics.drawable")
	android_media = package("android.media")
	android_widget = package("android.widget")
	android_animation = package("android.animation")
	android_view = package("android.view")
	android_view_inputmethod = package("android.view.inputmethod")
	android_view_animation = package("android.view.animation")
	android_util = package("android.util")
	android_content = package("android.content")
	android_content.pm = android_pm
	android_content_res = package("android.content.res")
	android_text = package("android.text")
	android_text_style = package("android.text.style")
	android_text_method = package("android.text.method")
	android_net = package("android.net")
	android_transition = package("android.transition")
	android_net_ConnectivityManager = _DesktopConnectivityManager
	android_net_Network = _DesktopNetwork
	android_net_NetworkRequest = _DesktopNetworkRequest
	android_net_NetworkCapabilities = _DesktopNetworkCapabilities
	android_net_NetworkInfo = _DesktopNetworkInfo
	android_net_nsd = package("android.net.nsd")
	android_webkit = package("android.webkit")
	android_provider = package("android.provider")
	android_location = package("android.location")
	androidx = package("androidx")
	androidx_activity = package("androidx.activity")
	androidx_core = package("androidx.core")
	androidx_core_content = package("androidx.core.content")
	androidx_core_widget = package("androidx.core.widget")
	androidx_fragment = package("androidx.fragment")
	androidx_fragment_app = package("androidx.fragment.app")
	androidx_appcompat = package("androidx.appcompat")
	androidx_appcompat_app = package("androidx.appcompat.app")
	androidx_appcompat_widget = package("androidx.appcompat.widget")
	androidx_recyclerview = package("androidx.recyclerview")
	androidx_recyclerview_widget = package("androidx.recyclerview.widget")
	androidx_media3 = package("androidx.media3")
	androidx_media3_common = package("androidx.media3.common")
	androidx_media3_exoplayer = package("androidx.media3.exoplayer")
	androidx_media3_exoplayer_video = package("androidx.media3.exoplayer.video")
	androidx_media3_exoplayer_mediacodec = package("androidx.media3.exoplayer.mediacodec")
	google = package("com.google")
	google_android = package("com.google.android")
	google_exoplayer2 = package("com.google.android.exoplayer2")
	google_exoplayer2_video = package("com.google.android.exoplayer2.video")
	google_exoplayer2_mediacodec = package("com.google.android.exoplayer2.mediacodec")
	android.graphics = android_graphics
	android.media = android_media
	android.widget = android_widget
	android.animation = android_animation
	android_animation.Animator = _DesktopAnimator
	android_animation.ArgbEvaluator = _DesktopArgbEvaluator
	android_animation.ValueAnimator = _DesktopAnimator
	android_animation.ObjectAnimator = _DesktopObjectAnimator
	android_animation.AnimatorSet = _DesktopAnimatorSet
	android.view = android_view
	android_view.Surface = _DesktopSurface
	android_view.SurfaceHolder = _DesktopSurfaceHolder
	android_view.SurfaceView = _DesktopSurfaceView
	android_view.TextureView = _DesktopTextureView
	android_view.inputmethod = android_view_inputmethod
	android_view.animation = android_view_animation
	android_view_animation.Animation = Animation
	android_view_animation.AnimationSet = AnimationSet
	android_view_animation.AlphaAnimation = AlphaAnimation
	android_view_animation.TranslateAnimation = TranslateAnimation
	android_view_animation.DecelerateInterpolator = _DesktopDecelerateInterpolator
	android_view_animation.AccelerateInterpolator = _DesktopAccelerateInterpolator
	android_view_animation.AccelerateDecelerateInterpolator = _DesktopAccelerateDecelerateInterpolator
	android_view_animation.CycleInterpolator = _DesktopCycleInterpolator
	android_view_animation.OvershootInterpolator = _DesktopOvershootInterpolator
	android_view_inputmethod.EditorInfo = SimpleNamespace(
		IME_ACTION_SEARCH=3, IME_ACTION_DONE=6)
	android_view_inputmethod.InputMethodManager = _DesktopInputMethodManager
	android.util = android_util
	android_util.Log = _AndroidLog
	android_util.Base64 = _AndroidBase64
	android_util.Base64InputStream = _AndroidBase64InputStream
	android_util.Base64OutputStream = _AndroidBase64OutputStream
	android.content = android_content
	android_content.res = android_content_res
	android_content_res.Configuration = _DesktopConfiguration
	android_content_res.AssetManager = _DesktopAssetManager
	android_content_res.AssetFileDescriptor = _DesktopAssetFileDescriptor
	android_content_res.Resources = _DesktopResources
	android.text = android_text
	android_text.style = android_text_style
	android.text.method = android_text_method
	android.net = android_net
	android_net.ConnectivityManager = android_net_ConnectivityManager
	android_net.Network = android_net_Network
	android_net.NetworkRequest = android_net_NetworkRequest
	android_net.NetworkCapabilities = android_net_NetworkCapabilities
	android_net.NetworkInfo = android_net_NetworkInfo
	android_net.nsd = android_net_nsd
	android.transition = android_transition
	android_transition.TransitionManager = _AndroidTransitionManager
	android_transition.ChangeBounds = _AndroidTransition
	android_transition.Fade = _AndroidTransition
	android_transition.TransitionSet = _AndroidTransitionSet
	android.webkit = android_webkit
	android_webkit.WebView = _DesktopWebView
	android_webkit.WebSettings = _DesktopWebSettings
	android_webkit.WebViewClient = _DesktopWebViewClient
	android_webkit.WebChromeClient = _DesktopWebChromeClient
	android.provider = android_provider
	android.location = android_location
	android_location.Location = _DesktopLocation
	android_location.LocationManager = _DesktopLocationManager
	android_location.Criteria = _DesktopCriteria
	android_location.LocationListener = type("LocationListener", (), {})
	android_provider.Settings = _DesktopSettings
	android_provider.DocumentsContract = _DesktopDocumentsContract
	androidx.core = androidx_core
	androidx.activity = androidx_activity
	androidx_activity.OnBackPressedCallback = _DesktopOnBackPressedCallback
	androidx_core.content = androidx_core_content
	androidx_core.widget = androidx_core_widget
	androidx.media3 = androidx_media3
	androidx_media3.common = androidx_media3_common
	androidx_media3.exoplayer = androidx_media3_exoplayer
	androidx_media3_exoplayer.video = androidx_media3_exoplayer_video
	androidx_media3_exoplayer.mediacodec = androidx_media3_exoplayer_mediacodec
	androidx_media3_common.MediaItem = _Media3MediaItem
	androidx_media3_common.MediaFormat = _Media3Format
	androidx_media3_common.MimeTypes = SimpleNamespace(VIDEO_AV1="video/av01", VIDEO_H264="video/avc", VIDEO_H265="video/hevc")
	androidx_media3_common.Player = _Media3Player
	androidx_media3_exoplayer.ExoPlayer = _DesktopExoPlayer
	androidx_media3_exoplayer_video.MediaCodecVideoRenderer = _DesktopMediaCodecVideoRenderer
	androidx_media3_exoplayer_mediacodec.MediaCodecUtil = _DesktopMediaCodecUtil
	androidx_media3_exoplayer_mediacodec.MediaCodecInfo = _DesktopExoPlayerCodecInfo
	androidx_media3_exoplayer.DefaultRenderersFactory = _DesktopDefaultRenderersFactory
	androidx.fragment = androidx_fragment
	androidx.fragment.app = androidx_fragment_app
	androidx_fragment_app.Fragment = _DesktopFragment
	androidx_fragment_app.FragmentManager = _DesktopFragmentManager
	androidx_fragment_app.FragmentActivity = _DesktopFragmentActivity
	androidx_fragment_app.DialogFragment = _DesktopDialogFragment
	androidx.appcompat = androidx_appcompat
	androidx.appcompat.app = androidx_appcompat_app
	androidx.appcompat.widget = androidx_appcompat_widget
	androidx.recyclerview = androidx_recyclerview
	androidx.recyclerview.widget = androidx_recyclerview_widget
	androidx_appcompat_app.AppCompatActivity = _DesktopFragmentActivity
	androidx_appcompat_widget.AppCompatTextView = TextView
	androidx_appcompat_widget.AppCompatButton = Button
	androidx_appcompat_widget.AppCompatImageView = ImageView
	androidx_appcompat_widget.SwitchCompat = Switch
	androidx_recyclerview_widget.RecyclerView = RecyclerView
	androidx_recyclerview_widget.LinearLayoutManager = RecyclerView.LinearLayoutManager
	google.android = google_android
	google_android.exoplayer2 = google_exoplayer2
	google_exoplayer2.video = google_exoplayer2_video
	google_exoplayer2.mediacodec = google_exoplayer2_mediacodec
	google_exoplayer2.ExoPlayer = _DesktopExoPlayer
	google_exoplayer2.MediaItem = _Media3MediaItem
	google_exoplayer2.Player = _Media3Player
	google_exoplayer2_video.MediaCodecVideoRenderer = _DesktopMediaCodecVideoRenderer
	google_exoplayer2_mediacodec.MediaCodecUtil = _DesktopMediaCodecUtil
	google_exoplayer2_mediacodec.MediaCodecInfo = _DesktopExoPlayerCodecInfo
	google_exoplayer2.DefaultRenderersFactory = _DesktopDefaultRenderersFactory
	androidx_core_content.ContextCompat = _DesktopContextCompat
	androidx_core_content.FileProvider = _DesktopFileProvider
	android_widget.Button = Button
	android_widget.AdapterView = AdapterView
	android_widget.ArrayAdapter = ArrayAdapter
	android_widget.BaseAdapter = BaseAdapter
	android_widget.CheckBox = CheckBox
	android_widget.CompoundButton = CompoundButton
	android_widget.EditText = EditText
	android_widget.FrameLayout = FrameLayout
	android_widget.HorizontalScrollView = HorizontalScrollView
	android_widget.ImageView = ImageView
	android_widget.ImageButton = ImageButton
	android_widget.ListView = ListView
	android_widget.LinearLayout = LinearLayout
	android_widget.ProgressBar = ProgressBar
	android_widget.PopupWindow = PopupWindow
	android_widget.SeekBar = SeekBar
	android_widget.RadioButton = RadioButton
	android_widget.ScrollView = ScrollView
	android_widget.Space = Space
	android_widget.Spinner = Spinner
	android_widget.Switch = Switch
	android_widget.TextView = TextView
	android_widget.Toast = Toast
	android_widget.VideoView = VideoView
	android_view.View = View
	android_view.ViewGroup = ViewGroup
	android_view.Gravity = Gravity
	android_view.WindowInsets = WindowInsets
	android_view.MotionEvent = _AndroidMotionEvent
	android_view.VelocityTracker = _AndroidVelocityTracker
	android_view.KeyEvent = _AndroidKeyEvent
	android_view.HapticFeedbackConstants = _AndroidHapticFeedbackConstants
	android_view.ViewTreeObserver = _DesktopViewTreeObserver
	android_util.TypedValue = _TypedValue
	android_util.DisplayMetrics = _DesktopDisplayMetrics
	android_util.SparseArray = _DesktopSparseArray
	android_util.LongSparseArray = _DesktopLongSparseArray
	android_content_res.ColorStateList = ColorStateList
	android_content.DialogInterface = SimpleNamespace(
		OnClickListener=_DialogOnClickListener,
		OnCancelListener=_DialogOnCancelListener,
		OnDismissListener=_DialogOnDismissListener,
		OnShowListener=_DialogOnShowListener)
	android_text.InputType = SimpleNamespace(
		TYPE_NULL=0,
		TYPE_MASK_CLASS=0x0000000F,
		TYPE_MASK_VARIATION=0x00000FF0,
		TYPE_MASK_FLAGS=0x00FFF000,
		TYPE_CLASS_TEXT=1,
		TYPE_CLASS_NUMBER=2,
		TYPE_CLASS_PHONE=3,
		TYPE_CLASS_DATETIME=4,
		TYPE_TEXT_VARIATION_NORMAL=0x00,
		TYPE_TEXT_VARIATION_URI=0x10,
		TYPE_TEXT_VARIATION_EMAIL_ADDRESS=0x20,
		TYPE_TEXT_VARIATION_PERSON_NAME=0x60,
		TYPE_TEXT_VARIATION_PASSWORD=0x80,
		TYPE_TEXT_VARIATION_VISIBLE_PASSWORD=0x90,
		TYPE_TEXT_VARIATION_WEB_EMAIL_ADDRESS=0xD0,
		TYPE_TEXT_VARIATION_WEB_PASSWORD=0xE0,
		TYPE_TEXT_FLAG_CAP_CHARACTERS=0x1000,
		TYPE_TEXT_FLAG_CAP_WORDS=0x2000,
		TYPE_TEXT_FLAG_CAP_SENTENCES=0x4000,
		TYPE_TEXT_FLAG_AUTO_CORRECT=0x8000,
		TYPE_TEXT_FLAG_AUTO_COMPLETE=0x10000,
		TYPE_TEXT_FLAG_MULTI_LINE=0x20000,
		TYPE_TEXT_FLAG_IME_MULTI_LINE=0x40000,
		TYPE_TEXT_FLAG_NO_SUGGESTIONS=0x80000,
		TYPE_TEXT_FLAG_ENABLE_TEXT_CONVERSION_SUGGESTIONS=0x100000,
		TYPE_NUMBER_FLAG_SIGNED=0x1000,
		TYPE_NUMBER_FLAG_DECIMAL=0x2000,
		TYPE_NUMBER_VARIATION_NORMAL=0x00,
		TYPE_NUMBER_VARIATION_PASSWORD=0x10,
		TYPE_DATETIME_VARIATION_NORMAL=0x00,
		TYPE_DATETIME_VARIATION_DATE=0x10,
		TYPE_DATETIME_VARIATION_TIME=0x20,
	)
	android_text.TextWatcher = _AndroidTextWatcher
	android_text.InputFilter = _AndroidInputFilter
	android_text.Layout = _AndroidTextLayout
	android_text.Html = SimpleNamespace(
		fromHtml=lambda value, *_args: str(value),
		FROM_HTML_MODE_LEGACY=0,
	)
	android_text_method.LinkMovementMethod = type(
		"LinkMovementMethod", (_AndroidMovementMethod,), {})
	android_text_method.ArrowKeyMovementMethod = type(
		"ArrowKeyMovementMethod", (_AndroidMovementMethod,), {})
	android_graphics.BitmapFactory = _DesktopBitmapFactory
	android_graphics.Bitmap = _DesktopBitmap
	android_graphics.Matrix = _DesktopMatrix
	android_graphics.Rect = _AndroidRect
	android_graphics.RectF = _AndroidRectF
	android_graphics.Point = _AndroidPoint
	android_graphics.Paint = _AndroidPaint
	android_graphics.Shader = _AndroidShader
	android_graphics.LinearGradient = _AndroidLinearGradient
	android_graphics.DashPathEffect = _AndroidDashPathEffect
	android_graphics.PorterDuffColorFilter = _AndroidPorterDuffColorFilter
	android_graphics.Path = _AndroidPath
	android_graphics.Canvas = _AndroidCanvas
	android_graphics.Typeface = _DesktopTypeface
	android_graphics.Color = _AndroidColor
	android_graphics.PorterDuff = _AndroidPorterDuff
	android_graphics_drawable.GradientDrawable = _AndroidDrawable.GradientDrawable
	android_graphics_drawable.Drawable = _AndroidDrawable.Drawable
	android_graphics_drawable.ColorDrawable = _AndroidDrawable.ColorDrawable
	android_graphics_drawable.BitmapDrawable = _AndroidDrawable.BitmapDrawable
	android_graphics_drawable.InsetDrawable = _AndroidDrawable.InsetDrawable
	android_graphics_drawable.LayerDrawable = _AndroidDrawable.LayerDrawable
	android_graphics_drawable.PaintDrawable = _AndroidDrawable.PaintDrawable
	android_graphics_drawable.RippleDrawable = _AndroidDrawable.RippleDrawable
	android_graphics_drawable.StateListDrawable = _AndroidDrawable.StateListDrawable
	android_graphics.drawable = android_graphics_drawable
	android_text.SpannableString = _AndroidSpannableString
	android_text.SpannableStringBuilder = _AndroidSpannableStringBuilder
	android_text.Spanned = _AndroidSpannableString
	android_text.Editable = _AndroidSpannableStringBuilder
	android_text.TextUtils = _AndroidTextUtils
	android_text_style.StrikethroughSpan = _AndroidTextStyle.StrikethroughSpan
	android_text_style.UnderlineSpan = _AndroidTextStyle.UnderlineSpan
	android_text_style.RelativeSizeSpan = _AndroidTextStyle.RelativeSizeSpan
	android_text_style.ForegroundColorSpan = _AndroidTextStyle.ForegroundColorSpan
	android_text_style.URLSpan = _AndroidTextStyle.URLSpan
	android_text_style.StyleSpan = _AndroidTextStyle.StyleSpan
	android_os.Build = _AndroidBuild
	android_os.Process = _AndroidProcess
	android_os.Environment = _AndroidEnvironment
	android_os.Vibrator = _DesktopVibrator
	android_os.PowerManager = _DesktopPowerManager
	androidx_core_widget.NestedScrollView = ScrollView
	android_media.ExifInterface = _DesktopExifInterface
	android_media.MediaMetadataRetriever = _DesktopMediaMetadataRetriever
	android_media.MediaPlayer = _DesktopMediaPlayer
	android_media.MediaCodecInfo = _DesktopMediaCodecInfo
	android_media.MediaCodecList = _DesktopMediaCodecList
	android_media.MediaCodec = _DesktopMediaCodec
	android_media.MediaFormat = _DesktopMediaFormat
	android_media.AudioManager = _DesktopAudioManager
	android_net.Uri = _DesktopUri
	android_webkit.MimeTypeMap = _DesktopMimeTypeMap
	android_net_nsd.NsdManager = NsdManager
	android_net_nsd.NsdServiceInfo = NsdServiceInfo
	android_content.ClipData = _DesktopClipboard
	android_content.ClipboardManager = _DesktopClipboard.Manager
	android_content.Context = _AndroidContext
	android_view.WindowManager = _DesktopWindowManager
	android_view.LayoutInflater = _DesktopLayoutInflater
	android_view.Window = _DesktopWindow
	android_content.SharedPreferences = _DesktopSharedPreferences
	android_content.Intent = _DesktopIntent
	com = package("com")
	chaquo = package("com.chaquo")
	chaquo_python = package("com.chaquo.python")
	com.chaquo = chaquo
	chaquo.python = chaquo_python
	chaquo_python.PyObject = _DesktopPyObject
	chaquo_python.PyException = _DesktopPyException
	exteragram = package("com.exteragram")
	exteragram_hook = package("com.exteragram.hook")
	exteragram_messenger = package("com.exteragram.messenger")
	exteragram_plugins = package("com.exteragram.messenger.plugins")
	exteragram_plugins_hooks = package("com.exteragram.messenger.plugins.hooks")
	exteragram_plugins_pip = package("com.exteragram.messenger.plugins.pip")
	exteragram_plugins_utils = package("com.exteragram.messenger.plugins.utils")
	exteragram_plugins_xposed = package("com.exteragram.messenger.plugins.xposed")
	exteragram_utils = package("com.exteragram.messenger.utils")
	exteragram_utils_text = package("com.exteragram.messenger.utils.text")
	exteragram_pillstack = package("com.exteragram.messenger.pillstack")
	exteragram_pillstack_core = package("com.exteragram.messenger.pillstack.core")
	exteragram_pillstack_ui = package("com.exteragram.messenger.pillstack.ui")
	exteragram_pillstack_ui_pills = package("com.exteragram.messenger.pillstack.ui.pills")
	exteragram_plugins_ui = package("com.exteragram.messenger.plugins.ui")
	exteragram_plugins_ui_components = package(
		"com.exteragram.messenger.plugins.ui.components")
	exteragram_plugins_ui_templates = package(
		"com.exteragram.messenger.plugins.ui.components.templates")
	exteragram_models = package("com.exteragram.messenger.plugins.models")
	elyxcore = package("elyxcore")
	elyxcore.__path__ = [str(Path(__file__).resolve().parent / "elyxcore")]
	plugin_spec = importlib.util.spec_from_file_location(
		"elyxcore._plugin", Path(__file__).resolve().parent
		/ "elyxcore" / "_plugin.py")
	if plugin_spec is None or plugin_spec.loader is None:
		raise ImportError("AyuGram Elyx compatibility module is unavailable")
	elyx_plugin_module = importlib.util.module_from_spec(plugin_spec)
	sys.modules["elyxcore._plugin"] = elyx_plugin_module
	plugin_spec.loader.exec_module(elyx_plugin_module)
	elyx_engine_module = package("elyxcore._plugin_engine")
	com.exteragram = exteragram
	exteragram.hook = exteragram_hook
	exteragram.messenger = exteragram_messenger
	exteragram_messenger.plugins = exteragram_plugins
	exteragram_icons = package("com.exteragram.messenger.icons")
	exteragram_icons_ui = package("com.exteragram.messenger.icons.ui")
	exteragram_preferences = package("com.exteragram.messenger.preferences")
	exteragram_preferences_utils = package(
		"com.exteragram.messenger.preferences.utils")
	exteragram_preferences_appearance = package(
		"com.exteragram.messenger.preferences.appearance")
	exteragram_messenger.icons = exteragram_icons
	exteragram_icons.ui = exteragram_icons_ui
	exteragram_messenger.preferences = exteragram_preferences
	exteragram_preferences.utils = exteragram_preferences_utils
	exteragram_preferences.appearance = exteragram_preferences_appearance
	from extera_settings import SettingsRegistry as _DesktopSettingsRegistry
	exteragram_preferences_utils.SettingsRegistry = _DesktopSettingsRegistry
	exteragram_icons.IconManager = _DesktopIconManager
	exteragram_icons_ui.IconPacksActivity = _DesktopUniversalFragment
	exteragram_preferences_appearance.AppNavigationPreferencesActivity = (
		_DesktopSettingsActivity)
	exteragram_plugins.hooks = exteragram_plugins_hooks
	exteragram_plugins.pip = exteragram_plugins_pip
	exteragram_plugins.utils = exteragram_plugins_utils
	exteragram_plugins.xposed = exteragram_plugins_xposed
	exteragram_messenger.utils = exteragram_utils
	exteragram_utils.text = exteragram_utils_text
	exteragram_utils_text.LocaleUtils = _DesktopLocaleUtils
	exteragram_messenger.pillstack = exteragram_pillstack
	exteragram_pillstack.core = exteragram_pillstack_core
	exteragram_pillstack.ui = exteragram_pillstack_ui
	exteragram_pillstack_ui.pills = exteragram_pillstack_ui_pills
	exteragram_pillstack_core.PillStackConfig = _DesktopPillStackConfig
	exteragram_pillstack_core.PillRegistry = _DesktopPillRegistry
	exteragram_pillstack_ui.PillStackPreferencesActivity = (
		_DesktopPillStackPreferencesActivity)
	exteragram_pillstack_ui_pills.BasePill = _DesktopBasePill
	exteragram_plugins.ui = exteragram_plugins_ui
	exteragram_plugins_ui.components = exteragram_plugins_ui_components
	exteragram_plugins_ui_components.templates = exteragram_plugins_ui_templates
	exteragram_plugins_ui_templates.UniversalFragment = _DesktopUniversalFragment
	exteragram_plugins_ui_templates.UniversalView = _DesktopUniversalFragment
	exteragram_plugins.models = exteragram_models
	exteragram_plugins.Plugin = _DesktopPlugin
	exteragram_plugins.PluginsController = _DesktopPluginsController
	exteragram_plugins.PythonPluginsEngine = _DesktopPythonPluginsEngine
	exteragram_plugins.PluginsConstants = SimpleNamespace(
		PYTHON="python",
		SEND_MESSAGE_HOOK="send_message_hook", STRATEGY="strategy", PARAMS="params",
		UPDATE="update", UPDATES="updates", REQUEST="request", RESPONSE="response",
		ERROR="error", PLUGINS="plugins", PLUGINS_EXT=".plugin", PLUGINS_SDK="plugins-sdk",
		CREATE_SETTINGS="create_settings", APP_START="app_start", APP_STOP="app_stop",
		APP_PAUSE="app_pause", APP_RESUME="app_resume", ON_APP_EVENT="on_app_event",
		ON_PLUGIN_LOAD="on_plugin_load", ON_PLUGIN_UNLOAD="on_plugin_unload",
		Settings=SimpleNamespace(TYPE="type", KEY="key", TEXT="text", SUBTEXT="subtext",
			ICON="icon", ACCENT="accent", RED="red", ON_CLICK="on_click", DEFAULT="default",
			ITEMS="items", HINT="hint", MULTILINE="multiline", MAX_LENGTH="max_length",
			MASK="mask", ON_CHANGE="on_change", TYPE_SWITCH="switch", TYPE_INPUT="input",
			TYPE_SELECTOR="selector", TYPE_HEADER="header", TYPE_DIVIDER="divider",
			TYPE_TEXT="text", TYPE_EDIT_TEXT="edit_text", TYPE_CUSTOM="custom", VIEW="view",
			ITEM="item", FACTORY="factory", FACTORY_ARGS="factory_args",
			CREATE_SUB_FRAGMENT="create_sub_fragment", ON_LONG_CLICK="on_long_click",
			LINK_ALIAS="link_alias"),
		Strategy=SimpleNamespace(MODIFY="MODIFY", CANCEL="CANCEL", DEFAULT="DEFAULT",
			MODIFY_FINAL="MODIFY_FINAL"),
		Xposed=SimpleNamespace(REPLACE_HOOKED_METHOD="replace_hooked_method",
			BEFORE_HOOKED_METHOD="before_hooked_method", AFTER_HOOKED_METHOD="after_hooked_method",
			HOOK_FILTERS="__hook_filters__"),
		DevServer=SimpleNamespace(MODULE="dev_server", CLASS="DevServer",
			START_SERVER="start_server", STOP_SERVER="stop_server"),
		MenuItemTypes=SimpleNamespace(MESSAGE_CONTEXT_MENU="message_context_menu",
			DRAWER_MENU="drawer_menu", MAIN_MENU="main_menu", CHAT_ACTION_MENU="chat_action_menu",
			PROFILE_ACTION_MENU="profile_action_menu"),
		MenuItemProperties=SimpleNamespace(MENU_TYPE="menu_type", ITEM_ID="item_id",
			TEXT="text", SUBTEXT="subtext", ICON="icon", ON_CLICK="on_click",
			ON_LONG_CLICK="on_long_click", CONDITION="condition", PRIORITY="priority"),
		HookFilterTypes=SimpleNamespace(
			RESULT_IS_NULL="result_is_null", RESULT_IS_TRUE="result_is_true",
			RESULT_IS_FALSE="result_is_false", RESULT_NOT_NULL="result_not_null",
			RESULT_IS_INSTANCE_OF="result_is_instance_of", RESULT_EQUAL="result_equal",
			RESULT_NOT_EQUAL="result_not_equal", ARGUMENT_IS_NULL="argument_is_null",
			ARGUMENT_IS_TRUE="argument_is_true", ARGUMENT_IS_FALSE="argument_is_false",
			ARGUMENT_NOT_NULL="argument_not_null",
			ARGUMENT_IS_INSTANCE_OF="argument_is_instance_of",
			ARGUMENT_EQUAL="argument_equal", ARGUMENT_NOT_EQUAL="argument_not_equal",
			CONDITION="condition", OR="or"))
	exteragram_models.CustomSetting = SimpleNamespace(
	Factory=_DesktopCustomSettingFactory)
	exteragram_models.HeaderSetting = _DesktopHeaderSetting
	from ui.settings import (Divider as _DesktopDivider, EditText as _DesktopEditText,
		Input as _DesktopInputSetting, Selector as _DesktopSelectorSetting,
		Switch as _DesktopSwitchSetting, Text as _DesktopTextSetting)
	exteragram_models.DividerSetting = _DesktopDivider
	exteragram_models.EditTextSetting = _DesktopEditText
	exteragram_models.InputSetting = _DesktopInputSetting
	exteragram_models.SelectorSetting = _DesktopSelectorSetting
	exteragram_models.SwitchSetting = _DesktopSwitchSetting
	exteragram_models.TextSetting = _DesktopTextSetting
	exteragram_hook.ExteraHook = _DesktopExteraHook
	exteragram_hook.HookTarget = _DesktopHookTarget
	exteragram_hook.InstructionMatcher = _DesktopInstructionMatcher
	exteragram_hook.Interceptor = _DesktopPartialInterceptor
	exteragram_plugins_hooks.HookFilter = _DesktopHookFilter
	exteragram_plugins_hooks.PluginsHooks = _DesktopPluginsHooks
	_DesktopPipController.INSTANCE = _DesktopPipController()
	exteragram_plugins_pip.PipController = _DesktopPipController
	exteragram_plugins_utils.ClassProxy = _DesktopClassProxy
	from base_plugin import (MethodHook, MethodReplacement, PyMethodHook,
		PyMethodReplacement)
	exteragram_plugins_xposed.PyMethodHook = PyMethodHook
	exteragram_plugins_xposed.PyMethodReplacement = PyMethodReplacement
	exteragram_plugins_ui.PluginSettingsActivity = _DesktopPluginSettingsActivity
	exteragram_plugins_ui.PluginsActivity = _DesktopPluginSettingsActivity
	exteragram_plugins_ui.PluginsInfoActivity = _DesktopPluginSettingsActivity
	exteragram_plugins_ui_components.InstallPluginBottomSheet = (
		_DesktopInstallPluginBottomSheet)
	exteragram_plugins_ui_components.PluginCellDelegate = _DesktopPluginCellDelegate
	exteragram_plugins_ui_components.PluginFileViewer = _DesktopPluginFileViewer
	exteragram_plugins_ui_components.PluginRequirementsView = _DesktopPluginRequirementsView
	exteragram_plugins_ui_components.RequiredPluginInfo = _DesktopRequiredPluginInfo
	_bool_env = lambda key: os.environ.get(key, "").strip().lower() in {"1", "true", "yes", "on"}
	exteragram_messenger.ExteraConfig = _DESKTOP_EXTERA_CONFIG
	exteragram_utils.AppUtils = _DesktopAppUtils
	exteragram_utils.IntentsController = _DesktopIntentsController
	# PackIt and many exteraGram plugins gate features through BuildVars.  Keep
	# this explicit bridge level configurable without pretending it is a native
	# Telegram Desktop build number.
	_bridge_app_version = os.environ.get("AYUGRAM_EXTERAGRAM_APP_VERSION", "12.9.0").strip() or "12.9.0"
	try:
		_bridge_version_parts = tuple(int(part) for part in _bridge_app_version.split("."))
		if not _bridge_version_parts or any(part < 0 for part in _bridge_version_parts):
			raise ValueError
	except (TypeError, ValueError):
		_bridge_app_version = "12.9.0"
		_bridge_version_parts = (12, 9, 0)
	_bridge_build_version = (_bridge_version_parts[0] * 10000
		+ (_bridge_version_parts[1] if len(_bridge_version_parts) > 1 else 0) * 100
		+ (_bridge_version_parts[2] if len(_bridge_version_parts) > 2 else 0))
	try:
		import base_plugin
		base_plugin.__compat_app_version__ = _bridge_app_version
	except ImportError:
		pass
	messenger.BuildVars = SimpleNamespace(DEBUG_VERSION=False, APP_VERSION=_bridge_app_version,
		BUILD_VERSION=_bridge_build_version, BUILD_VERSION_STRING=_bridge_app_version)
	messenger.ImageLoader = _DesktopImageLoader
	messenger.SvgHelper = _DesktopSvgHelper
	actionbar.AlertDialog = _DesktopDialog
	actionbar.BaseFragment = DesktopFragment
	components.Bulletin = _DesktopBulletin
	components.MediaActionDrawable = _DesktopMediaActionDrawable
	components.OutlineTextContainerView = _DesktopOutlineTextContainerView
	components.AnimatedEmojiSpan = _DesktopAnimatedEmojiSpan
	components.CircularProgressDrawable = _DesktopCircularProgressDrawable
	components.CubicBezierInterpolator = _DesktopCubicBezierInterpolator
	components.ScaleStateListAnimator = _DesktopScaleStateListAnimator
	components.StickerImageView = _DesktopStickerImageView
	components.SvgHelper = _DesktopSvgHelper
	components.Switch = Switch
	components.RLottieDrawable = _DesktopRLottieDrawable
	components.UniversalAdapter = RecyclerView.Adapter
	from exteragram_badges import install_modules as install_badge_modules
	install_badge_modules(package)
	elyxcore._plugin = elyx_plugin_module
	elyxcore._plugin_engine = elyx_engine_module
	elyxcore.ElyxPlugin = elyx_plugin_module.ElyxPlugin
	for _name in elyx_plugin_module.__all__:
		setattr(elyxcore, _name, getattr(elyx_plugin_module, _name))
	elyxcore.ElyxEngine = _DesktopElyxEngine
	elyx_engine_module.ElyxEngine = _DesktopElyxEngine
	_DesktopElyxEngine.instance = _DesktopElyxEngine(
		_DesktopPluginsController.getInstance())
	from elyxcore.assets import (
		Asset, AssetNotFoundException, Assets, AssetsDirNotFoundException)
	from elyxcore.localization import Strings
	from elyxcore.settings import SettingsController
	from elyxcore.utils import LazyDict, gen, gen2, mvel_execute
	from android_utils import OnClickListener as _DesktopOnClickListener, R as _DesktopRunnable
	class _ElyxCallback:
		def __init__(self, callback):
			if not callable(callback):
				raise TypeError("callback must be callable")
			self.callback = callback
		def run(self, value):
			return self.callback(value)
	class _ElyxRunnable(_DesktopRunnable):
		pass
	class _ElyxOnClickListener(_DesktopOnClickListener):
		pass
	class _ElyxCallback3Return:
		def __init__(self, callback):
			if not callable(callback):
				raise TypeError("callback must be callable")
			self.callback = callback
		def run(self, instance, method_name, args):
			try:
				return self.callback(instance, method_name, *(args or ()))
			except Exception as error:
				from android_utils import log
				log(f"Elyx Callback3Return failed: {error}")
				if instance is not None and method_name:
					return getattr(instance, f"SUPER_{method_name}")(*(args or ()))
				return None
	elyxcore.Callback = _ElyxCallback
	elyxcore.OnClickListener = _ElyxOnClickListener
	elyxcore.Runnable = _ElyxRunnable
	elyxcore.Callback3Return = _ElyxCallback3Return
	elyxcore.Asset = Asset
	elyxcore.AssetNotFoundException = AssetNotFoundException
	elyxcore.Assets = Assets
	elyxcore.AssetsDirNotFoundException = AssetsDirNotFoundException
	elyxcore.Strings = Strings
	elyxcore.SettingsController = SettingsController
	elyxcore.LazyDict = LazyDict
	elyxcore.gen = gen
	elyxcore.gen2 = gen2
	elyxcore.mvel_execute = mvel_execute
	return ("org", "org.telegram", "org.telegram.messenger", "org.telegram.tgnet",
		"org.telegram.ui", "org.telegram.ui.Adapters", "org.telegram.ui.Stories",
		"org.telegram.ui.Stories.recorder", "org.telegram.ui.ActionBar", "java", "java.lang",
		"org.telegram.ui.Cells",
		"java.lang.ref", "java.lang.reflect", "java.util", "java.io", "java.net",
		"java.chaquopy", "java.chaquopy.dynamic_proxy", "java.nio", "dalvik", "dalvik.system", "de", "de.robv",
		"de.robv.android", "de.robv.android.xposed",
		"android", "android.app", "android.content.pm", "android.graphics", "android.graphics.drawable",
		"android.media", "android.os",
		"android.widget", "android.view", "android.util", "android.content",
		"android.content.res", "android.text", "android.text.style", "android.provider", "android.location",
		"android.text.method", "androidx", "androidx.core",
		"androidx.core.content",
		"androidx.core.widget", "androidx.media3", "androidx.media3.common",
		"androidx.media3.exoplayer", "com.google", "com.google.android",
		"com.google.android.exoplayer2", "androidx.fragment", "androidx.fragment.app",
		"androidx.appcompat", "androidx.appcompat.app",
		"android.net", "android.net.nsd", "com", "com.chaquo", "com.chaquo.python",
		"com.exteragram", "com.exteragram.messenger",
		"com.exteragram.hook", "com.exteragram.messenger.plugins",
		"com.exteragram.messenger.plugins.hooks", "com.exteragram.messenger.plugins.pip",
		"com.exteragram.messenger.plugins.utils", "com.exteragram.messenger.plugins.xposed",
		"com.exteragram.messenger.plugins.ui",
		"com.exteragram.messenger.plugins.ui.components",
		"com.exteragram.messenger.plugins.ui.components.templates",
		"com.exteragram.messenger.plugins.models", "org.telegram.ui.Gifts",
		"com.exteragram.messenger.pillstack",
		"com.exteragram.messenger.pillstack.core",
		"com.exteragram.messenger.pillstack.ui",
		"com.exteragram.messenger.pillstack.ui.pills",
		"org.telegram.ui.Components", "org.telegram.messenger.browser",
		"org.telegram.ui.Components.Premium",
		"elyxcore", "elyxcore._plugin", "elyxcore._plugin_engine")
