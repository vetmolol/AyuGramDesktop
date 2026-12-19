# exteraGram plugin compatibility

## Goal

Run exteraGram plugins in AyuGram Desktop while preserving the existing
desktop client and user profile. The implementation is developed separately
from the stable release branch.

## Compatibility target

exteraGram plugins use Python 3.11 and a Python SDK whose high-level APIs
include `BasePlugin`, lifecycle callbacks, event hooks, settings, menus, and
client utilities. Plugins may also use Android Java classes, Xposed-style
method hooks, DEX payloads, and native Android libraries. Those interfaces
refer to an Android Telegram implementation and are not directly provided by
the C++ desktop application. Python embedding alone cannot provide full
compatibility.

The host must report unsupported dependencies and failed initialization
explicitly. It must not mark a plugin as working merely because its metadata
can be read or its Python module imports.

## Work areas

1. Inventory the current exteraGram SDK and representative real plugins,
   including Python, Elyx, DEX, Java hooks, and native Android libraries.
2. Design a runtime with plugin discovery, lifecycle, error reporting,
   activation controls, settings, and safe recovery after startup crashes.
3. Implement a versioned host bridge for desktop message, update, request,
   menu, UI, and settings operations; preserve callback semantics.
4. Implement Android and Java compatibility where the host can supply the
   corresponding behavior; distinguish unsupported classes and methods.
5. Connect runtime and plugin management to the AyuGram desktop interface.
6. Exercise real plugins end to end on a test profile, track each capability
   and failure, and verify that the existing desktop features still work.

The desktop launcher accepts `-many` for isolated plugin UI smoke tests. It
keeps the existing single-instance behavior by default, explicitly marks only
the requested process as a multi-instance client, and gives that process a
distinct Windows AppUserModelID so UI automation cannot confuse it with the
installed client.

## Observed compatibility status

Status below is tied to current source evidence, not metadata inspection alone.

The table tracks 24 top-level compatibility surfaces: 4 are implemented within
their stated scope, 19 are partial, and 1 is partially connected. These are
grouped surfaces, not individual SDK methods. The pinned
SDK import audit separately resolves 129 Android, Java, Xposed, Telegram, and
Chaquopy references with no missing exports; successful imports do not prove
that every method has complete runtime behavior.

The native request dispatcher currently recognizes 99 named MTProto methods.
This is a count of explicitly handled method names, not a count of fully
implemented Telegram API methods: individual handlers can still reject
unsupported fields or variants, and the SDK can construct any request in its
Telegram TL schema. There is therefore no finite total from which to calculate
an overall “remaining methods” count. The 24 compatibility surfaces above are
the finite progress measure; the named request handlers are tracked separately.

The full Python compatibility suite collects 705 test items. Its latest
unrestricted run passed 701 tests with four expected skips and 25 subtests.
Catalog update selection follows the [exteraGram repository version rules](https://plugins.exteragram.app/docs/plugin-repositories): it compares leading numeric components and ignores suffixes. Malformed installed versions remain recoverable by offering the verified repository entry. The `.elyx.zip` repository path is covered end to end with canonical Elyx `refmap` and `metainfo`: it verifies archive ID/version, installs into the managed plugin directory, enables the entry, and runs `on_plugin_load`. The native desktop catalog and Telegram channel import now preserve the compound `.elyx.zip` and `.eaf.zip` formats when validating downloads and choosing installation filenames. Live catalog updates across `.plugin` to `.elyx.zip` preserve plugin settings and start the replacement runtime. The reverse `.elyx.zip` to `.plugin` update path is also exercised with settings preservation and replacement startup. If Elyx startup fails, the previous Python file, registry state, settings, and running plugin are restored. The Release build packages the current
`dev_server_transport.py` module, verified against the source tree by SHA-256.
The pinned exteraGram SDK `DevServer` was exercised end to end on Windows with
a registered test plugin. Its `get_plugins`, enable, enabled-state reporting,
disable, remove, and stop paths work over the authenticated named-pipe bridge.
The test found that the SDK's own `getInstance()` call removed disabled plugins
from its map before management commands could find them. The transport adapter
now refreshes registered entries around that lookup. SDK-driven UI callbacks
were executed synchronously in this headless probe, so native Qt callback
delivery still needs an in-app check.
Manual runtime probes additionally load the public ADB Lite, Auto Forwarder,
and Templates plugins from the reference collection, including their startup
effects and background worker cleanup.
ADB Lite's five clickable settings actions also execute with a selected
desktop account after the AndroidUtilities helper bridge is installed.
Templates' five clickable settings actions also execute after the fragment
resource-provider and Android over-scroll constants are available.
The nested Templates language picker also opens after fading-edge controls and
the legacy visible-value normalization are provided by the view bridge.
The public Plugin creator source now installs without a `SettingsActivity.fillItems`
reflection warning because its exact Java overload is registered.
Templates' five top-level settings actions also pass inside an explicit
`account_scope(0)` worker callback, confirming the earlier headless failures
were caused by missing probe context.
The Plugin creator's delegate-backed `UniversalFragment` for panel buttons now
opens through the desktop alert-dialog bridge, preserving its interactive view
within the supported desktop widget subset.
The rebuilt native Release worker was verified end to end with an enabled
probe plugin in an isolated profile. `android.os.Process.myPid()` returned the
same PID as the AyuGram host process.
Android `Context.getSystemService(Class)` and `getSystemServiceName(Class)`
resolve all eleven implemented desktop service facades. Tests verify the class
and string lookup paths return compatible service objects and names.
`PackageManager` resolves only the known Telegram package and raises `NameNotFoundException` for unknown package IDs, instead of fabricating installed packages. `getApplicationLabel()` and `ApplicationInfo.loadLabel()` expose the AyuGram desktop label. `getApplicationIcon()` returns a tintable generic desktop `Drawable` facade. `loadXmlMetaData()` fails safely with no APK XML, and `getResourcesForApplication()` returns the supported desktop `Resources` facade. `ApplicationInfo.metaData`, source paths, target SDK, and package version fields are available through the same safe facade. `PackageManager.getPackageInfo()` reports the bridge app version from
`AYUGRAM_EXTERAGRAM_APP_VERSION` and derives the matching numeric
`versionCode`, falling back together with `BuildVars` when the value is
invalid, so SDK app-version checks see one consistent host identity.
Both `dalvik.system.InMemoryDexClassLoader` and file-backed
`dalvik.system.DexClassLoader` now have import-compatible facades. They retain
the payload, parent loader, and file path, validate the file and size limits,
and report the missing ART execution capability when `loadClass()` is called.
`Context.getClassLoader()` now returns the same explicit host-loader facade, so
the normal Android parent-loader chain is preserved before that diagnostic.
The loaders resolve Python-backed desktop shim classes through the existing
reflection registry, so a DEX plugin can reuse supported classes such as
`android.os.Bundle`; classes provided only by Android ART remain explicit
unsupported misses.

For `messages.sendMessage`, `messages.sendMedia`, and
`messages.sendMultiMedia`, the bridge also preserves `send_as`, both
`InputQuickReplyShortcut` constructors, message effect IDs, paid-star limits,
and the schedule fields supported by each request's TL schema.
`messages.sendMessage` and `messages.sendMedia` also bridge `suggested_post`
status, scheduling, and StarsAmount price fields.
`messages.sendInlineBotResult` bridges the inline query result, reply target,
send flags, schedule date, send-as peer, quick-reply shortcut, and paid Stars
limit. `messages.forwardMessages` bridges the schema's forwarding flags, reply target,
schedule, send-as peer, quick-reply shortcut, effect, video timestamp, paid
Stars limit, and suggested-post fields.

| Surface | Desktop status | Evidence / remaining work |
| --- | --- | --- |
| `.plugin` Python metadata and import inventory | Implemented | Static AST inspection; two public sample files parse successfully. Known Android-only module imports and literal `find_class`/`jclass`/`java_class` targets are recorded as compatibility warnings, persisted for installed plugins, shown in the manager list, and surfaced during manual and catalog installation. `__sdk_version__` is checked against the host bridge level (1.4.6.5); plugins requiring a newer or invalid SDK constraint are reported at inspection and rejected before code execution. `__app_version__` syntax is checked against the configurable desktop bridge version. `BuildVars`, `PackageManager`, and the SDK compatibility constant use the same validated value, so incompatible requirements are reported before code execution. This is a conservative static scan, not proof that all runtime dependencies were found. |
| Python 3.11 lifecycle, settings, outgoing text hook | Implemented in worker | `START`/`STOP` callbacks are tied to plugin restore and worker shutdown; worker startup queues the selected account, connection states, and account contexts before restore; Qt application foreground/background changes dispatch `RESUME`/`PAUSE`. Unit tests cover callback semantics and JSON worker transport. The unmodified public Chat Member Count source passes an isolated worker scenario covering plugin load, the outgoing `.members` hook, `channels.getFullChannel` request/response delivery, a scheduled UI-thread callback, and the resulting bulletin effect. The RPC and UI effect are simulated; rendering in the native Qt UI and an authenticated live Telegram request remain unverified. Privacy Cleaner source tests cover loading and outgoing-message behavior; native media-send hooks remain unverified. |
| Elyx Python archive | Implemented for source and matching-runtime bytecode archives | Elyx source project directories and archives load through `ElyxPlugin`; `load_structure()` and `validate()` check the declared main module and assets/strings/wheels paths, and source projects expose their assets to Elyx environments; directory string catalogs load from the refmap target or the SDK default strings paths. Archive safety, Python 3.11 `.pyc` validation/loading, relative imports, plugin-isolated local absolute imports, and JSON/YAML/TXT data modules pass tests with two simultaneously loaded archives. Data modules expose mapping attributes, nested attribute access, item access, and text `.content`. Localization loads JSON, YAML and Python files with locale fallback; Python translations expose only public simple values. The public `elyx` facade exports `Callback`, `Callback2`, `Callback3`, `CallbackReturn`, `OnClickListener`, and `Runnable` with appended callback arguments and exception logging. Java, DEX, native payloads, and encrypted archives remain unsupported. |
| Python plugin dependencies | Partially implemented | `__requirements__` accepts PEP 508 lists and comma-separated strings, resolves shared constraints together, and installs wheels compatible with the running Python interpreter, ABI, and platform into an atomically replaced shared library directory. Elyx `refmap.yml` wheelhouses are unpacked into content-addressed, plugin-isolated storage and imported only by that plugin, so replacing a wheel under the same filename invalidates the old cache. Archive paths and sizes are checked. Universal pure-Python wheels and compatible platform-specific binary wheels are supported within the wheelhouse and expanded-size limits. Version-range commas, extras, and environment markers are preserved. Direct URLs/VCS requirements and source-only distributions are rejected; Android-specific prebundled libraries are not included. |
| Request/update callback API | Partially connected | `send_request` performs bridged MTProto methods through Desktop's MTP session and dispatches asynchronous results to `RequestCallback`. `messages.sendMessage` accepts HTML/Markdown rich content and text-based `InputRichMessage` blocks, including paragraph/title/subtitle/header/subheader/footer/preformatted, kicker, heading1–heading6, thinking, author/date, divider, anchor, math, unsupported, cover, details, nested blockquote, collage, slideshow, ordered/unordered lists and tables, audio/document blocks with uploaded document references, map blocks with validated coordinates, button rows with inline button types and rich styles, embed and nested embed-post blocks, related-article blocks with optional metadata, page-block channel references for supported chat, forbidden-chat and basic-channel constructors (channel flags2 booleans, usernames, recent-story metadata, regular and collectible peer colors and emoji statuses, level/subscription fields, verification and stars IDs, linked chat IDs, and pinned message ID are supported; chat admin/banned rights, migrated-to channel references, and channel restriction reasons are supported), photo/video blocks with uploaded media references, plus blockquote/pullquote blocks with nested captions. Nested `RichText` supports plain/formatting, URL/email/phone, mention/hashtag/bot-command/cashtag, auto-link/email/phone, bank-card, TON-address, custom-emoji, textMentionName with matching InputUser, and concatenation constructors, alongside existing plain text/entities, reply markup, and reply-to fields. HTML/Markdown rich messages can reference previously uploaded photo/document files. `messages.sendMessage`, `messages.sendMedia`, and `messages.sendMultiMedia` preserve Telegram's `no_webpage`, `silent`, `background`, `clear_draft`, `noforwards`, `update_stickersets_order`, `invert_media`, and `allow_paid_floodskip` flags where defined by their TL schemas. Text-only `messages.editMessage` requests bridge an account-scoped peer, message ID, message text, entities, and optional inline reply markup, apply returned updates to the Desktop session, and return decoded updates. `messages.sendVote` bridges poll option byte identifiers and returns decoded updates. `messages.getStickerSet` bridges sticker-set IDs with access hashes, public short names, dice packs, and the built-in emoji/status/topic/gift sticker sets; signed hashes and the native session's decoded sticker-set response are preserved. `messages.getRecentStickers` bridges the attached flag and signed 64-bit hash and returns the decoded recent sticker collection. `messages.clearRecentStickers` and `messages.clearRecentReactions` bridge the corresponding clear operations and return Telegram Boolean results. `messages.getRecentReactions` bridges limit and signed hash; `messages.getDefaultHistoryTTL` returns the decoded account default TTL. `messages.getPeerSettings` and `messages.getEmojiURL` bridge peer settings and localized emoji URLs, respectively. `messages.getAllStickers`, `messages.getFeaturedStickers`, `messages.getMaskStickers`, and `messages.getFavedStickers` bridge signed sticker-cache hashes and return decoded sticker collections. `messages.getMyStickers` bridges offset pagination, while `messages.getEmojiProfilePhotoGroups` and `messages.getEmojiStickerGroups` bridge signed 32-bit group hashes. `messages.getQuickReplies`, `messages.checkQuickReplyShortcut`, and `messages.getQuickReplyMessages` bridge quick-reply lookup, validation, and message retrieval. `messages.editQuickReplyShortcut`, `messages.deleteQuickReplyShortcut`, and `messages.deleteQuickReplyMessages` bridge quick-reply mutation and deletion. `messages.getCustomEmojiDocuments` bridges up to 200 64-bit document IDs through the native account session and returns the decoded document vector. `messages.getEmojiStickers` and `messages.getFeaturedEmojiStickers` bridge signed 64-bit hashes and return the native decoded emoji sticker collections. `messages.getSavedReactionTags` bridges the optional peer and signed 64-bit hash and returns the native decoded response. `messages.sendPaidReaction` bridges count, random ID, and default, anonymous, or peer-targeted privacy through the native account session; `messages.sendReaction` continues to reject paid reaction values because Telegram uses this separate method. `messages.getDiscussionMessage` bridges an account-scoped peer and message ID and returns the decoded discussion-message response. `messages.getBotCallbackAnswer` bridges game and callback-data flags and returns the decoded bot callback answer. `messages.getBotApp` bridges ID/access-hash and bot/short-name input variants and returns the decoded BotApp response. `messages.getOnlines` bridges an account-scoped peer and returns the decoded online-count response. `messages.getForumTopics` and `messages.getForumTopicsByID` bridge forum topic filtering/pagination and topic-ID lookup, returning decoded ForumTopics responses. `messages.getDialogUnreadMarks` returns account-scoped unread dialog marks, optionally filtered beneath a parent peer. `messages.getUnreadReactions` and `messages.readReactions` bridge forum topic and saved-peer fields, and `messages.getUnreadMentions` and `messages.readMentions` bridge paginated mention history and topic-scoped read state, all through the native account session with decoded MTProto responses; `messages.readHistory`, `channels.readHistory`, `messages.readDiscussion`, and `messages.readSavedHistory` bridge peer-specific read state for basic dialogs, channels, discussion threads, and saved monoforum topics. `messages.deleteHistory` bridges bounded, revoked, cleared, and date-filtered history deletion, and applies the returned affected-history state to loaded peers. `messages.deleteChatUser` bridges basic-group member removal, optional history revocation, and returned updates. `messages.editChatAdmin` bridges basic-group admin promotion/demotion for user and self InputUser variants. `messages.deleteTopicHistory` bridges forum-topic history deletion and applies the returned affected-history state to the loaded Desktop channel. `messages.searchGlobal` supports pagination, peer folders and all current Telegram message filters; `messages.getSearchCounters` returns scoped counters for up to 64 filters, including forum topics and saved peers. Password SRP input remains unsupported. `messages.getWebPagePreview` bridges text and supported message entities and returns the decoded preview response. `messages.setTyping` bridges typing/cancel, media recording/upload progress, location/contact/game/sticker selection, group-call speaking, history-import, text-draft, rich HTML/Markdown and text-block draft with photo/document `InputRichFile` references, and stop-draft actions for an account-scoped peer and optional forum topic, returning the API's Boolean result through the callback bridge. Rich messages accept RTL/no-autolink options and previously uploaded Telegram media references. Other embed/document blocks, block media references in rich drafts, uploading new local files, and user references outside textMentionName remain unsupported. For bridged methods, `pre_request_hook` can cancel or modify request fields and `post_request_hook` receives a modifiable response object. Incoming `TL_update...` and `TL_updates...` hooks are dispatched asynchronously from Desktop's update path. `BasePlugin.__init_subclass__` applies SDK-compatible account scopes to `on_send_message_hook`, request hooks, and update hooks, including nested context restoration. The generated TL dump is decoded into nested Python attribute objects and lists, with `__tl_type__` on constructors and the original text at `__tl_dump__`; these are structural data objects, not Android TLRPC classes. Update-hook MODIFY/CANCEL results do not alter Desktop's already-running update application. Other Telegram-originated MTP requests remain unconnected. |
| Narrow Telegram Java object shims | Partially implemented | Import shims for `ChatObject`, `DialogObject`, `UserConfig`, `ApplicationLoader`, `TLRPC.TL_channels_getFullChannel`, `TLRPC.TL_messages_getFullChat`, `SendMessagesHelper`, and `browser.Browser` support public plugin paths. `android.webkit.MimeTypeMap` supplies URL extension and MIME lookups used by the SDK. `org.telegram.messenger.DispatchQueue` uses the account-independent serial desktop queue facade, including delayed callbacks, cancellation, and dispatch-thread checks. `Context.startActivity()` routes `ACTION_VIEW` intents using `http`, `https`, and `tg` URLs through AyuGram's link handling and plugin intent hooks. Other actions and schemes fail explicitly. Desktop adapters for `BitmapFactory`, `Bitmap`, `Matrix`, `ExifInterface`, `CompressFormat`, and `FileOutputStream` let Privacy Cleaner rotate and re-encode JPEG/PNG images without EXIF when Pillow is installed. `MediaMetadataRetriever` reads local files and HTTP(S) sources with optional request headers through `ffprobe`, accepts the `Context, Uri` overload for `file://` and HTTP(S) sources, and extracts full or aspect-preserving scaled preview frames through `ffmpeg`; both executables must be on `PATH`. It exposes Android metadata and frame-option constants, reports stream count, and uses the system MIME mapping. Frame selection is approximate and does not guarantee Android's exact sync-frame choice. `content://` URIs, file descriptors, and systems without the FFmpeg executables remain unsupported. `SendMessagesHelper` media-preparation hooks now cover path-backed and memory-backed prepared lists in the main composer, chat-history composer, scheduled-message composer, and welcome-message composer. Memory-backed static images are materialized as temporary files whose lifetime is retained through Desktop's prepared-media upload; files added later inside an already-open send box are also dispatched through the hook. Chat media replacement and plugin `edit_message(file_path=...)` now pass through the same asynchronous hook before Desktop prepares the upload, preserving caption, media type, spoiler, TTL, and edit target. Other media entry points remain unsupported. The expanded native integration compiled and linked in the Debug AyuGram build, which initialized its renderer in a fresh isolated profile. Interactive plugin-flow validation remains outstanding. `Browser.openUrl` hooks can rewrite or cancel external HTTP(S) links before Desktop routes them. These are Python adapters, not general Java objects. |
| Portable `android_utils` helpers | Partially implemented | Legacy `log()` writes to the active plugin's DEBUG logger and safely dumps non-primitive objects, matching the documented SDK behavior; runnable and click-listener adapters are also available. `run_on_ui_thread(func, delay=0)` queues zero-delay and delayed callbacks on the Qt main thread, returns a cancellable handle, and preserves plugin lifecycle scope; `run_on_ui_thread_async` completes its future after that dispatch. The callback runs on the desktop UI thread, not Android. `copy_to_clipboard(text)` sends a validated clipboard effect to the Qt host, which applies it only after matching the worker response to a pending host request. Android click listeners and basic serializable views are bridged into Qt. Android `View.OnTouchListener` and `View.OnKeyListener` receive native Qt input events through the plugin worker; `KeyEvent` exposes the common Android key-code constants, action, text, modifiers, and repeat state. Since these callbacks cross a process boundary, the host holds the Qt key event until the plugin replies: `true` consumes it, and `false` replays the original event to the still-focused widget. A slow callback delays the key, and the host drops replay if the widget loses focus or closes. Bulletin confirmation callbacks are also bridged; Android activity lifecycle and other unimplemented Java-backed helpers remain unavailable. |
| `file_utils` filesystem API | Partially implemented | Standard plugin/cache/media directories, directory listing, and text/binary file read/write/delete helpers use a persistent AyuGram plugin data root. `FilesController` registers unique extension handlers, applies place filters, and intercepts local document opens from chat, shared-media tabs (`SharedMediaLayout`), and channel admin logs (`ChannelAdminLogActivity`), passing the actual open surface to plugin callbacks. The Release build and place-filter tests pass. Filtered-search/download-container routing, Android activities, and custom icons remain unavailable. |
| Portable `client_utils` queues and sending | Partially implemented | Named desktop serial queues support immediate and delayed callbacks, return futures, validate callback/queue/delay inputs, and capture the current Python context across executor dispatch. The host now supplies the selected Telegram account to the worker before restoring plugins and updates it on account switches, so `get_selected_account()` and account-bound client helpers work during `on_plugin_load()`. `send_text(...)` delegates to dictionary-based `send_message(...)`; text effects support HTML/Markdown formatting (including links and UTF-16 entity offsets), reply IDs, notify/silent mode and scheduling through an account-bound native effect. `send_document`, `send_photo`, `send_video`, and `send_audio` use Desktop's native file preparation/upload pipeline, with parsed captions, replies, notify/silent and scheduling options; high-quality photo upload maps to Desktop's large-photo option. `send_message` routes local `path` plus `photo`/`document` selectors through the same pipeline, including caption formatting, spoiler, TTL and high-quality photo options. `edit_message` accepts AyuGram's read-only message-context proxy and edits its text or replaces its media through Desktop's native APIs. `BulletinHelper.show_info/show_success/show_error` and camelCase aliases emit native Desktop toasts; all plugin callback responses apply supported effects, including menu callbacks. On outgoing-message hooks the bridge supplies a read-only snapshot for the current peer and account; `get_messages_controller()` exposes its loaded chat/user data plus contextual `getInputPeer()` and `getInputUser()` adapters that preserve known IDs and access hashes. The peer snapshot carries the authenticated account user separately from the chat peer; `UserConfig.getCurrentUser()` and `getClientUserId()` now resolve that identity correctly, including integral JSON numbers, and `getUser()` can return it. `get_contacts_controller()` exposes an account-scoped snapshot of contacts and matching users before plugin restore, refreshes after the desktop contacts request completes, and clears on logout; it no longer serializes the full contacts list for every outgoing message. `get_connections_manager()` and `AccountInstance.getConnectionsManager()` expose the account-scoped connection-state adapter and route direct `sendRequest(request, delegate)` calls with default flags through the same native request bridge. The account-bound `get_client(account)` facade exposes `send_request` and supported account/user/messages/notification helpers alongside send/edit methods. `send_request` currently bridges full-channel/full-chat/user/contact lookups including `contacts.search`, `contacts.resolveUsername` and `contacts.resolvePhone` and paginated `contacts.getBlocked`, `contacts.getContactIDs` and `contacts.getStatuses`; message history/recent locations/local search, filtered global search and search counters/replies/dialogs/saved dialogs/peer dialogs/filter lists, message read/fetch, text send/forward/delete, single-participant lookup and paginated participant listing with all pinned-schema filters (recent/admins/bots/search/banned/kicked/contacts/mentions); and user/chat fetches through the selected account's native API session, returning asynchronous callback results. Other controller methods, unlisted MTProto methods, non-default `sendRequest` flags, `SendMessageParams.params` internal keys, non-inline reply-markup constructors and reply markup on multi-media sends, arbitrary Java `MessageObject` instances and delivery-result callbacks remain unsupported. Inline `replyMarkup` is bridged for text, single-file media and location sends, including URL, URL-auth, webview, callback, game, buy, copy, user-profile, disabled and switch-inline buttons with supported button styles. Python tests cover the callback bridge, and the public Chat Member Count plugin source passed a worker-level simulation; an in-app run remains outstanding. |
| `AccountInstance` controller getters | Partially implemented | Account-bound adapters exist for `MessagesController`, `LocationController`, cached-read `MessagesStorage`, `UserConfig`, `ContactsController`, `MediaDataController`, `ConnectionsManager`, `NotificationCenter`, `SendMessagesHelper`, `FileLoader`, `NotificationsController`, and `DownloadController`; tests verify controller account identity. `LocationController.loadLiveLocations(dialogId)` requests recent geolocations through Desktop's account MTP session, filters live-location media into an account-scoped `locationsCache` with Java-style sparse-array accessors, and `markLiveLoactionsAsRead(dialogId)` marks cached entries read. `isSharingLocation(dialogId)` only reflects the loaded cache; Android's GPS provider, active background sharing lifecycle, and its location notifications are not present. `get_secret_chat_helper` remains unsupported because Desktop does not implement Telegram Secret Chats. `get_notifications_settings()` maps `badgeNumberMuted` to Desktop's global `includeMutedCounter` setting and `badgeNumberMessages` to `countUnreadMessages`, including typed SharedPreferences access, editor operations, change listeners, live host-state resynchronization, and native persistence effects. `NotificationsController.showBadgeMuted` and `.showBadgeMessages` expose those settings. `DownloadController.canDownloadMedia(type, size)` and `getCurrentDownloadMask()` use the selected peer's AyuGram per-source limits and per-peer force-allow/force-deny overrides, carried from the native session into the worker context. Its separate Android mobile/Wi-Fi/roaming presets and active download queue are not mapped. `FileLoader` exposes account-scoped attachment paths/names and routes `loadFile`/`cancelLoadFile` through the native Desktop download bridge. Native worker source emits `fileLoadProgressChanged(fileName, offset, totalSize)`, then `fileLoaded(fileName, path)` or `fileLoadFailed(fileName, 0)`; Python tests verify the effect, progress notification payload, and loading-state transition. A built-client download flow has not been reverified for the current branch. The global get_media_controller() and org.telegram.messenger.MediaController.getInstance() now expose the active Desktop track through a minimal message proxy, paused/playing checks, play/pause, seek, current position/duration, and playback-speed controls backed by the native player effect bridge. A throttled native update refreshes only playback state every 250 ms, preserving the rest of the account snapshot. This is limited to Desktop current streamed track; Android message objects, downloaded-file playback, queue metadata and media-controller listener APIs are not bridged. Android app-icon badge and in-chat sound toggles have no Desktop equivalent and raise `NotImplementedError`. The active-chat context now includes a dialog snapshot with its ID, cached top message, last-message date, unread count, and unread mark, allowing `MessagesController.getDialog(dialogId)` to resolve the current conversation in message hooks. The SDK's `get_messages_storage()` is account-scoped and reads cached users, chats, and loaded full-info records through `getUserSync`, `getChatSync`, `getUsers`, `getChats`, `loadUserInfos`, and `loadChatInfo`; it does not expose Android's SQLite database or storage queue. The account snapshot is not a live replacement for the remaining Android controllers. Commit `aec103e9e` compiled into a fresh AyuGram Debug executable; packaged compatibility modules match source by SHA-256, the packaged DownloadController smoke check including per-peer overrides passes, and the earlier compatibility suite passed (374 tests, 1 skipped). For the media-controller change, the focused client utility and worker suites pass (60 tests). The current Python compatibility suite passes 384 tests with 1 skipped when the Elyx fixture can bind its local loopback HTTP server. The isolated Debug executable starts with a fresh -workdir profile, and its log records Application Info: showing and QRhi: SurfaceRhi created. The build source checkout at 23e97097a predates the active-chat hook update and its executable does not include that change. Windows UI automation did not enumerate the isolated window, so plugin manager and live controller flows remain unverified. The current plugin_service.cpp, plugin_manager.cpp, and window_controller.cpp pass MSVC /Zs syntax checks against feature-branch headers. They have not been linked into a fresh client. The packaged runtime passes an active-track snapshot smoke check, and SHA-256 matches source for the packaged android_telegram.py, client_utils.py, runtime.py, worker.py and xposed.py. The current native changes still need a relink and in-app check. An in-app controller probe remains outstanding. The latest isolated process log records Application Info: showing and QRhi: SurfaceRhi created, but Windows UI automation did not enumerate its window, so the plugin manager and live controller flows remain unverified. |
| `MenuItemData` registration and callbacks | Partially implemented | Main/drawer actions can be listed and invoked from the plugin manager dialog; `drawer_menu` items are also inserted asynchronously into the main navigation drawer with the current account context. Message-context actions are inserted into both Desktop message menus; plugin priority ordering and subtext are honored. `chat_action_menu` actions are inserted into chat-list context menus, and `profile_action_menu` actions into the profile top-bar menu; both receive the current account and peer snapshot and invoke the plugin callback. A safe MVEL subset supports boolean literals, context paths, `!`, comparisons, parentheses, `&&`, and `||`; unsupported expressions are hidden. The worker exposes a read-only `message` proxy with `getId()`, `getDialogId()`, `getFromId()`, `messageText`, `messageOwner.message`, `isOutOwner()`, `isService()`, and `isMediaEmpty()`, plus JSON context fields. Drawer subtext is shown as a second line, common Android drawable names map to matching AyuGram icons, and long presses dispatch `on_long_click` or open the plugin manager when no handler is registered. Unrecognized drawable names use the settings icon. Android `MessageObject` members and callback return values remain unsupported. Other Android/Xposed surfaces documented below remain partial or unsupported, and a linked client smoke test remains outstanding. |
| `IntentsManager` and Xposed URL handlers | Implemented for registered URL opens | Before/after handlers registered through `BasePlugin.add_intent_hook()` are dispatched from Desktop's `File::OpenUrl()` path. Xposed hooks on the exact seven-argument `LaunchActivity.handleIntent` signature receive an `ACTION_VIEW` intent, Android-compatible URI access, and `Browser.Progress`; setting a null result consumes the URL. AyuGram strips web-auth tokens before exposing the URL to plugin code. Unmatched, unhandled, failed, or unavailable plugin dispatch falls back to Desktop's existing URL opener. Other Android activity intents and launch-result callbacks remain unavailable. Runtime tests cover the hook path, and the unmodified CuteMessages source installs and consumes its `tg://cutemessages_import` deeplink in an isolated worker. A click through the running client's URL-opening UI remains unverified. |
| Declarative plugin settings | Partially implemented | Header, divider, switch, input, selector, text, and edit-text rows render in the desktop dialog. `Text.create_sub_fragment` opens recursively nested settings pages through the same Qt row renderer; values, change callbacks, click/long-click callbacks, and custom-view actions carry the nested row path back to the plugin runtime. Disabled plugins are loaded temporarily to read or edit nested settings, then unloaded without enabling them. Setting changes persist and invoke `on_change`; edit-text multiline mode uses a multiline widget with an explicit save button and enforces `max_length`. `EditText.mask` is applied as a Qt regular-expression validator in single-line fields and rejects invalid edits in multiline fields; invalid patterns are shown in the dialog. `Text` rows invoke `on_click`; `Text`, `Input`, `Switch`, and `Selector` rows plus serializable custom-view rows invoke `on_long_click` from a Qt context gesture. Because Android `View` cannot cross the bridge, callbacks receive `None`. Custom Android views support `TextView`, `EditText`, `Button`, `CheckBox`, `ProgressBar`, `SeekBar`, layout/scroll containers, and `ImageView`; `SeekBar.OnSeekBarChangeListener` receives Qt value changes and tracking start/stop events. Reflected `PluginSettingsActivity.fillItems(ArrayList, UniversalAdapter)` hooks now run while the matching plugin settings screen is built; inserted serializable `UItem.asCustom` views and shadows are converted to native custom rows/dividers. The unmodified Packit archive injects and serializes both its profile header and footer into the AyuGram plugin settings page in the packaged Release runtime, producing 22 rows with custom views at indices 0 and 21. `AndroidUtilities.getTypeface` now preserves the Android font asset name for Qt text rendering. The Release client links successfully; native interaction and remaining Android view classes still need validation. |
| `AlertDialogBuilder` | Partially implemented | Message dialogs, item selection, positive/negative/neutral callbacks, cancel/dismiss/back callbacks, and progress/spinner dialogs map to native Qt dialogs. `get_button()` returns a desktop handle for configured message-dialog buttons; text, enabled state, and ARGB text color updates are sent to the active Qt dialog. `make_button_red()` applies a desktop red text color. `set_message_text_view_clickable()` enables rich-text link interaction in the Qt message. Custom `View` content is supported for the serializable widget subset, and named drawable resources use the desktop icon adapter. The SDK `set_top_animation_is_new()` option is validated, serialized, and rendered by the native worker as a compact centered animation badge; the full desktop widget has not yet been visually reviewed. Animator callbacks and Python-backed property values follow the Android timing subset documented below; Qt-side pixel animation, theme color keys, dimming, blur, and unsupported item icon resource IDs remain unavailable. Unsupported item icon IDs are rejected instead of silently dropped. |
| Java/Xposed reflection and method/constructor hooks | Partially implemented | `extera_utils.classes.JavaClass` matches the reflected class type returned by `jclass()`. `java.dynamic_proxy`, `java.jarray`, `java.jbyte`, `org.telegram.tgnet.TLObject/RequestDelegate`, `hook_utils.java_class`, `get_method/get_constructor`, Java-like declared and inherited method/field lookups, primitive and array class metadata, `java.lang.reflect.Array/Modifier`, and Xposed-style method/constructor hooks operate on Python-backed Desktop shim classes. `HookFilter.ArgumentIsInstanceOf` and `ResultIsInstanceOf` now accept SDK-style reflected Java class objects through `Class.isInstance()` as well as native Python types; array class checks validate their component types, including primitive arrays. `get_private_field`/`get_static_private_field` return `None` for absent fields, while setter helpers return `False`, matching the documented SDK contract. `MethodHookParam` also supports `getResultOrThrowable`, `getExtra` as a persistent Android `Bundle` shim, and `getObjectExtra/setObjectExtra` values scoped to the hook callback. Managed `Base` peers support the SDK `on_pre_init(*args)` argument-rewrite hook, `@jpreconstructor`, constructor handlers, and `on_post_init`; tests cover the pre-init rewrite through direct peer and generated proxy construction. `Base.on_post_init()` now provides the SDK no-op method, with post-construction invocation and `super()` behavior covered for managed peers. `getDeclaredMethods()` now enumerates shim methods; the `AndroidUtilities.openForView(File,String,String,Activity,ResourcesProvider,boolean)` shim provides PackIt's exact Java reflection signature and participates in Xposed hooks. `LaunchActivity.handleIntent(Intent,boolean,boolean,boolean,Browser.Progress,boolean,boolean)` provides the reflected deep-link hook used by CuteMessages. `ChatActivity.onTransitionAnimationEnd(boolean,boolean)` maps Qt active-chat changes to Python hook callbacks with account and peer context. Native Android classes, Java bytecode interception, and arbitrary Android hook targets remain unavailable. |
| PackIt-specific runtime imports | Partially implemented | `packutil.logx` honors PackIt's per-plugin `debug_logs` setting, `org.telegram.ui.ChatActivity` maps to the read-only desktop peer facade, `RecyclerListView` callback interfaces support Python dynamic proxies, and `ProgressBar` maps to a Qt-rendered custom dialog view. The AndroidX `OnBackPressedCallback` and dispatcher shims support Java-subclass callbacks, enabled-state checks, LIFO dispatch, removal, and cleanup on plugin unload. Escape in a plugin settings dialog now dispatches to that plugin's callbacks through the worker IPC; an unhandled Escape closes the dialog. The runtime and worker protocol tests cover plugin isolation and callback cleanup, and the Release client builds. Native interactive confirmation is still pending. PackIt's unmodified `Main()` and isolated `on_plugin_load()` smoke probes pass. The upstream `PillWidget` source resolves the `msg_plugins` resource ID, and the desktop `ImageView` bridge preserves its name and tint through serialization. General Android resources and process termination remain unsupported, as do PackIt's ARM64 database library and Android navigation. |
| exteraGram partial-hook targets | Partially implemented | The unmodified public `partial_hooks_demo.plugin` loads in the Python runtime and installs all four SDK partial-hook kinds: call-site, field-read, string-constant, and return-value. Its behavior is exercised on the desktop compatibility shims (dialog names gain `✦`, view counts multiply by 10, short numbers use `к`, and user status gains `◷`). The current Debug package's 25 top-level compatibility modules match source by SHA-256; its packaged worker loaded this plugin and returned `12к` for the short-number transform. Native UI bridges route dialog names, message view counts, user-status strings, and compact views/reply counters in message history and expanded news-feed rows through matching plugin hooks, with asynchronous caching and repaint. Other compact-number render paths are not wired yet. The packaged-worker probe does not verify native Qt typing or clicks. General Android bytecode instruction interception remains unavailable. |
| Android UI and Telegram Java controllers | Partially implemented | Basic bulletins map to Desktop toasts; `BulletinHelper.show_with_button()` renders a native toast action button and dispatches its one-shot Python callback through the plugin worker, with callback cleanup tied to plugin unload. This matches Packit's restart and error-details actions. `get_messages_controller()` exposes a read-only snapshot for the current outgoing-message peer. Its account-scoped `MessagesController` resolves cached `getUser()`, `getChat()`, and signed `getUserOrChat(dialogId)` lookups, alongside supported dialog/input-peer helpers. `MessagesController.getTopicsController().findTopic()` resolves the currently open forum topic by signed dialog ID and topic root ID, exposing its title and state. Its root message is returned as a desktop message proxy, synthesized from the topic ID if the root message is not cached yet. The `MessageObject(account, message, generateLayout, checkMediaExists)` constructor accepts this proxy for PackIt's forum-aware inline-send path when the desktop has the topic open; layout generation and media-existence checks are ignored. Other cached topics and their history are not exposed. `get_last_fragment()` and `LaunchActivity.getSafeLastFragment()` return the same account-scoped read-only desktop fragment facade, exposing dialog/topic IDs, current chat, messages controller, connection manager, and user config; `getParentActivity()` returns a desktop context facade (not an Android Activity) with application context, `Resources`, and theme access for resource helpers such as PackIt's drawable fallback. `MessagesController.openByUserName()` routes usernames through Desktop's peer navigation, mapping type `0` to a profile and other supported types to the normal chat destination. `NotificationCenter` exposes all 368 event constants from the pinned exteraGram SDK, account and global observer registries, strong/weak observer registration and groups, plugin-side posts, and unload/deallocation cleanup. Switching Telegram accounts dispatches the global `activeAccountChanged` event. Main-DC connection changes dispatch account-scoped `didUpdateConnectionState` with the SDK's empty argument list, and a session's first contacts-loaded transition dispatches account-scoped `contactsDidLoad` with no arguments. A change to an account chat list dispatches account-scoped `dialogsNeedReload` with no arguments. A newly assigned server message ID dispatches account-scoped `messageReceivedByServer` and `messageReceivedByServer2` with old/new IDs, a read-only desktop message proxy, dialog/group IDs and scheduled state; Android `existFlags` are currently zero. A failed send dispatches account-scoped `messageSendError` once per message with its local ID. Confirmed MTProto message-deletion updates dispatch account-scoped `messagesDeleted` with the deleted ID list, channel ID (`0` for non-channel messages), and `scheduled=false`. MTProto content-read updates dispatch account-scoped `messagesReadContent` with the read message ID list for ordinary messages and channels. Inbox and outbox read updates dispatch `messagesRead` with Java-style inbox and outbox maps keyed by signed dialog ID. Forum discussion updates dispatch `threadMessagesRead` with dialog, root-message, inbox-max, and outbox-max arguments, plus `commentsRead` for linked broadcast posts; monoforum updates dispatch `monoForumMessagesRead` with the Android peer ID and separate inbox/outbox maxima. After Desktop applies any cached message edition through `Session::updateEditedMessage`, the plugin bridge dispatches account-scoped `replaceMessagesObjects` with the dialog ID, a vector containing the read-only Desktop message proxy, and `scheduled=false`. This central dispatch also covers Desktop call paths that refresh existing edited message objects. The narrow `ConnectionsManager` shim returns the current mapped state. Other native Android controller and lifecycle notifications are not yet broadcast into those registries. Custom dialog `ImageView`s now render bitmap drawables, including Elyx raster and SVG adapters; `AlertDialogBuilder.set_top_drawable()` renders bitmap-backed and Elyx Lottie drawable headers, `set_top_image()` maps Android drawable IDs to themed Qt icons, and `set_items(..., icons=...)` attaches the matching drawable resource to each item button. Header images preserve their background color, and supported Lottie headers animate with their repeat setting. Header PNG data is capped at 4 MiB, and Qt rejects dimensions above 4096 edges or 16 million pixels. Custom-view dialog image data is capped at 5 MiB per dialog. Rectangle/oval `GradientDrawable` backgrounds render their fill, stroke and corner radius, including live changes after the dialog opens; changing a drawable, background color, text color or checkbox tint preserves the other Qt styles. `RippleDrawable` preserves its static content but has no animated press ripple, and Android ring geometry remains unsupported. Android dialogs outside the supported builder/custom-view subset, native fragment methods outside this facade, controller methods outside supported snapshots, and arbitrary Java object behavior remain unavailable. |
| ExteraGram Pill Stack | Partially implemented | `PillRegistry` records the owning plugin, active and hidden IDs persist to the AyuGram plugin profile, and `PillCreator` instances are invoked for data refresh and click/long-click callbacks. Active serializable Android view trees are passed into the existing Qt custom-view renderer; button, checkbox, text-edit, and keyboard actions route back to the correct pill instance; key-listener consumption is tested for key-down and key-up. Container gravity, minimum dimensions, margins, single-line labels, solid and multi-stop gradient backgrounds are supported for these views. Config notifications trigger native refreshes and visible pills can be reordered by drag. Named `R.drawable` IDs survive `ImageView` serialization and common Telegram names such as `msg_plugins`, `msg_retry`, and `msg_download` render with themed Qt standard icons; `ContextCompat.getDrawable` uses the same adapter. Other resource IDs fall back to a generic file icon, and packaged Android drawable assets are not extracted. The full AyuGram Debug build succeeds and the fresh isolated profile initializes the renderer; the interactive plugin UI has not yet been verified. The plugin settings screen and nested settings fragments route into the AyuGram plugin dialog, which renders supported setting rows and custom-view actions. Settings opened from a plugin callback retain the active `cWorkingDir()` for catalog and download paths; Android-only row and fragment behavior outside that bridge remains incomplete. |
| Android animation | Partially implemented | `ValueAnimator`, `ObjectAnimator`, and `AnimatorSet` honor durations, start delays, repeat count/mode, interpolators, listener callbacks, and together/sequential child completion on the Python worker. Timed callbacks preserve plugin context and are canceled on unload. `View.animate()` alpha, scale, and translation setters emit intermediate live-view updates for open Android dialogs; a shared Qt graphics effect applies opacity, centered scale, and translation while keeping those properties together. Interactive rendering has not been visually confirmed. Animations in pill/custom-settings views and Android's remaining animator APIs are incomplete. |
| Android resources and display context | Partially implemented | `Resources` exposes `Configuration` and `AssetManager`, resolves generated desktop `R` IDs through `getResourceName()`, package/type/entry-name accessors, and `getIdentifier()`, and returns desktop colors and single-color `ColorStateList`s for mapped Android and Telegram color IDs. `Context.getAssets()` and `Resources.getAssets()` expose the active plugin's bundled `assets` directory through traversal-safe `list()` and binary `open()` streams. `AssetManager.openFd()` returns a closable `AssetFileDescriptor` for local assets with descriptor, offset, and length accessors. `openNonAsset()` and `openNonAssetFd()` accept Android cookie/path forms and use the same safe local asset bridge. Common Android framework strings, booleans, animation integers, and window dimensions are mapped for dialog and menu code. `Resources.getString()` and `Context.getString()` honor format arguments for mapped strings. `getDrawable()` preserves symbolic drawable names and rejects IDs known to be another resource type. App-specific resource values without a desktop mapping fail explicitly. Android XML resource contents are not extracted. `Context.WINDOW_SERVICE` returns a `WindowManager` facade. Its default display provides width, height, real and logical metrics, and `Resources.getDisplayMetrics()` exposes resolution and DPI-based density on Windows. Other platforms use a 96-DPI fallback and report zero dimensions. Multi-monitor selection, Android cutout/inset metrics, and per-window scaling are not modeled. |
| Android media and codec APIs | Partially implemented | `MediaMetadataRetriever` reads supported local and HTTP(S) sources through `ffprobe`/`ffmpeg`. `MediaPlayer` provides a stateful local-preview facade with data-source, prepare, play/pause, seek and duration APIs. `MediaCodecList` enumerates desktop FFmpeg software decoders; `MediaCodec` provides decoder discovery, configuration, start/stop, input-buffer lifecycle, and output polling, with decoded RGBA exposed through output buffers. Native Android codec buffers and hardware acceleration are unavailable. `VideoView` exposes a local preview lifecycle; `AudioManager` exposes desktop stream volume, mute, mode and focus. Both ExoPlayer namespaces expose reflection targets for `MediaCodecVideoRenderer`, `MediaCodecUtil`, `MediaCodecInfo`, `DefaultRenderersFactory`, and basic player lifecycle classes. `getDecoderInfos(String, boolean, boolean)` returns ExoPlayer-shaped software codec metadata, and secure/tunneled requests return no codecs. These shims do not run ExoPlayer or connect its hooks to AyuGram's Qt video pipeline; native playback remains driven by the desktop FFmpeg path. Android hardware codec registration and native decoder libraries are not provided. |
| Android OS utility APIs | Partially implemented | `SystemClock` exposes monotonic uptime/elapsed time, nanosecond time, current-thread CPU time, and sleep. `Build.VERSION_CODES` exports Android API constants through API 37 (`CINNAMON_BUN`) while `SDK_INT` remains `0` to identify the host as non-Android and avoid enabling unavailable Android-only behavior. `android.util.Log` maps Android priorities to plugin-scoped Python logging; `Base64` supports Android flags, URL-safe encoding, padding options, wrapping, ranges, and decoding. `Base64InputStream` and `Base64OutputStream` bridge byte streams, honor `NO_CLOSE`, and finalize encoded data on close. `SparseArray` and `LongSparseArray` provide sorted-key indexing, append, range removal, lookup and clone operations. `android.os.Bundle` supports typed scalar access, nested bundles, arrays/lists, and Java-style map operations; the Intent adapter stores extras in that Bundle and exposes typed getters and replacement/removal operations. `Parcel` supports primitive, string, byte-array, Bundle and Parcelable round trips, while `Binder` provides local interface attachment and transaction dispatch. `android.text.InputType` includes Android text, number, phone and date/time classes, standard variations and flags. Custom `EditText` widgets map password variations and signed/decimal numeric validation into Qt controls. `Looper` exposes main/current thread lookup, one-per-thread preparation, safe quit flags and non-blocking `loop()` semantics backed by Qt's event loop. `MessageQueue` exposes idle handlers, queue lookup and dispatch compatible with desktop callbacks. `Handler`/`Message` queue methods schedule on Qt's UI thread, with cancellable callbacks, message lookup/removal, and token-scoped queue clearing. `Process.myPid()` reports the AyuGram host PID passed by the native worker launcher, and falls back to the Python PID in standalone tests. `killProcess()` remains unavailable, and Android process lifecycle semantics are not emulated. |
| Custom Android view layout fidelity | Partially implemented | Android view groups preserve parent links, support `getParent()`, `getRootView()`, and recursive ID-based `findViewById()`, and reject reparented or cyclic trees. Views retain object and keyed tags for `getTag()` / `findViewWithTag()`. Content descriptions are exposed to Qt accessibility APIs and update live. In custom settings views, `ScrollView` and `HorizontalScrollView` map to native Qt scroll areas; `setOnScrollChangeListener()` receives current/previous scroll coordinates and viewport dimensions through the plugin worker. `addOnLayoutChangeListener()` / `removeOnLayoutChangeListener()` bridge Qt move/resize events with Android bounds, `setOnFocusChangeListener()` dispatches Qt focus-in/focus-out events for dialog and pill views; `setFocusable()`, `requestFocus()`, `requestFocusFromTouch()`, `clearFocus()`, and `hasFocus()` map to Qt focus policy and commands, and the view facade exposes measured width/height. Dialog view containers honor `LayoutParams.gravity`, including relative START/END under the desktop layout direction, and `MATCH_PARENT` requests expanding Qt size policies. `INVISIBLE` preserves layout space while `GONE` collapses it, including after live visibility changes. `TextView.setTextSize()` accepts Android `px/dp/sp/pt/in/mm` units and converts physical units through the display DPI; `sp` uses a desktop scale factor of 1. `View.post()`, `postDelayed()`, and `removeCallbacks()` now use the account-independent desktop UI queue with Android millisecond delays and cancellable callbacks. Canvas, Paint, Path and RectF drawing calls record into the desktop renderer facade. Pixel-perfect Android font metrics and animated ripple remain different on Desktop. |
| DEX and Android native libraries | Partially implemented | Both Android DEX loader entry points have safe Desktop facades with payload size/path validation and explicit diagnostics. No Android VM or compatible native ABI is loaded by the Desktop client. The upstream [exteraHook](https://github.com/exteraSquad/exteraHook) runtime operates on Java methods in the app's Android process through ART/LSPlant, and its experimental partial hooks rewrite DEX methods. This desktop implementation emulates selected hook behavior only on explicitly modeled Python-backed shims. It cannot execute arbitrary Android Java targets or ARM native extensions. |

### SDK and real-plugin probes

- Upstream `exteraSquad/exteraGram` commit
  `b4d852f48f2734a0bee1a74a0939be621612262a` (`2026-11-24`) reports SDK
  `1.4.6.5` in `plugins-pysdk/src/_sdk_version.py`; the pinned source still
  reports this version when rechecked on `2026-12-17`. The live SDK
  introduction page still reports `1.4.4.3`, so it is stale relative to the
  source tree. Use the source value for compatibility work and recheck it
  before releases.
- `makarworld/awesome-telegram-plugins/ListOfCommands/list_of_commands.plugin`
  (version `1.0.8`, SHA-256
  `a24aebe0cdb6b2d43827b5eec690682773459073a0601f8955f40f8c3623cb03`):
  the unmodified public source loaded in an isolated `PluginRuntime`. With a
  separate `.members` companion plugin enabled, its reflection hook harvested
  that command and the Desktop `command_suggestions` bridge returned the
  expected command, help text, and visible state. This exposed and fixed
  missing Java-style map operations (`keySet()`, `entrySet()`,
  `containsKey()`, `size()`, default lookups, conditional updates, compute,
  and merge), `Set.toArray()`, `Plugin.isEnabled()`, and `Plugin.hasError()`
  adapters. Runtime tests cover these controller methods; the full
  compatibility suite passes. The probe uses a synthetic companion
  and does not verify native Qt typing, settings interaction, or a live chat.
- `makarworld/awesome-telegram-plugins/CuteMessages/cutemessagesenhanced.plugin`
  (version `1.8.0`, SHA-256
  `c2f2b6f1d05c9e8cd57a9db14217bb0fdd1199fdc7d0e9a1fa42d6f9361e914f`):
  downloaded and loaded unmodified with Python 3.11. Its exact reflected
  `LaunchActivity.handleIntent` hook registered, and dispatching
  `tg://cutemessages_import?data=YWJj` returned handled by the launch-activity
  hook. Its `ChatActivity.onTransitionAnimationEnd` hook also registers and
  receives the worker's account-scoped peer context when dispatched through
  `chat_transition`; the worker emits the two scheduled UI effects expected by
  its callback. In the packaged Release worker, both context-menu entries
  registered, invoking Cutify on a synthetic outgoing message emitted an
  account-bound `edit_message` effect and success bulletin, and invoking Undo
  emitted an `edit_message` effect restoring the original text. Callback cleanup
  and worker shutdown also succeeded. A later packaged Release probe confirmed
  that `hello` passes through the outgoing hook as `hello 😊`, all 24 settings
  rows and four menu entries serialize, and the drawer settings action queues a
  UI callback that emits `open_plugin_settings` for the plugin. Its callback
  returns a lifecycle-managed UI handle, so the worker now omits only that
  non-JSON return value while preserving the queued effect; a worker regression
  test covers this SDK pattern. These checks use synthetic messages and do not
  send a Telegram request or visually verify native Qt menu rendering. Its other
  `org.telegram`, `com.exteragram`, `java.util`, Telegram `TLRPC`, plugin UI,
  Android utility, and client utility paths are not thereby proven compatible.
- The unmodified public `mr-Vestr-plugins/ADB Lite/adb_lite.plugin` (version
  `1.0`, SHA-256
  `977aeb38875f67f3092920c155548e4fa138cf1691bd22bf760a31d7aef01737`): loaded
  in the packaged Release worker with no runtime load errors. Its 14 settings
  settings rows and the saved-device subpage serialized; its top-level plugin
  menu list was empty. Unload canceled both scheduled UI callbacks. The
  management subpage is empty in the unmodified plugin because its callback
  references an undefined global `R`. In a temporary probe copy with the
  missing `R` import supplied, the page serialized one custom Android view and
  two input rows. That exposed and fixed `Resources.getIdentifier()` lookup
  and `LayoutHelper.createFrame()` support. The install/download action was
  not invoked, and Android widget rendering was not visually verified.
- `py-sato/Privacy-Cleaner/privacy_cleaner.plugin` (version `0.3.0`, upstream
  commit `69398b801af3bff1f1e6c9ea089cac9229e354e5`, SHA-256
  `f24b67cf2ec04690256ae08ab9e1b8110b6b855adea176c738240e6d17de55fe`):
  downloaded and loaded unmodified with Python 3.11. All four menu items
  registered, outgoing text had `utm_source` removed, and `_process_path`
  produced a correctly rotated 3x2 JPEG with orientation EXIF removed from a
  2x3 orientation-6 source. Its six `SendMessagesHelper` methods now all
  register as hooks; an unmodified `prepareSendingMedia` hook changed the path
  to the cleaned image before Desktop media preparation, preserving its
  3x2 orientation and removing EXIF. The worker transport test also verifies
  the media-path hook round trip. Its `Browser.openUrl` hook also registers and
  removes `utm_source` from an external URL using the desktop browser bridge.
  The same pinned source also completed `PluginRuntime.load()` in a fresh
  Python process with its cache redirected to a temporary directory: seven
  event hooks, eight method hooks, four menu actions, and 17 settings rows
  registered, then unloaded cleanly. This checks the actual loader lifecycle,
  not Qt rendering or live Telegram interactions. Pillow is required for
  photo decoding and re-encoding. The native source
  integration is not yet verified in an AyuGram build; media replacement/edit
  flows, other prepared-media entry points, and Android dialog UI remain
  unavailable. A fresh packaged Release-worker run loaded this exact SHA-256
  file, registered all six media-preparation hooks plus `Browser.openUrl`,
  removed `utm_source` from an outgoing URL, and unloaded with clean worker
  shutdown; this did not send a Telegram request.
- Packit's local `integrations/chat/AfpFile.py` source and
  `integrations/chat/export/DecryptorBottomSheet.py` both locate the exact
  reflected `AndroidUtilities.openForView` signature and cancel matching file
  opens from an Xposed hook. A runtime test mirrors that lookup and cancellation
  path, including the Java-like absolute file path. This verifies the shared
  hook seam; the full Packit plugin, its AFP/Packit parsing, and its Android UI
  have not been run on Desktop.
- PackIt's unmodified `python.BasePlugin.Main()` completes construction and
  creates 19 settings rows against the desktop shims. In an isolated offline
  probe, `on_plugin_load()` also returned without an uncaught exception after
  adding ExteraGram locale and pill-stack compatibility shims; network calls
  were blocked and the plugin used a temporary data directory. This is a
  startup smoke test, not proof that the plugin is registered in the live
  AyuGram runtime or that its Telegram hooks and UI flows work. `View.animate()`
  currently jumps to endpoint values synchronously, and `ActionBarPopupWindow`
  is shown as a desktop custom-view dialog rather than an anchored Android
  popup. PackIt's ARM64 `libpackitdb.so` cannot load on Windows, so native
  PackIt database features remain unavailable. `VideoView` and `MediaPlayer`
  expose desktop lifecycle and local-preview playback facades. FFmpeg-backed
  codec decoding is available through the MediaCodec path, while Android
  hardware playback remains unavailable.
  The upstream PackIt `PackitPill` class successfully constructs and serializes
  into a 1.9 KiB Android view tree on the desktop compatibility runtime. Active
  pills serialize their `BasePill` hierarchy into native Qt widgets, with click,
  checkbox, and edit actions routed to the plugin. The Packit
  `PluginSettingsActivity.fillItems` hook now inserts its custom profile header
  and footer into the AyuGram plugin settings page; the unmodified archive's
  22 settings rows and both views serialized in the packaged Release runtime
  after the client relinked. The
  Windows ABI shim reports the actual x86_64 host architecture, so PackIt
  no longer defaults its native loader to Android ARM64 on Windows.
  Packaged Android resource icons and
  packaged Android drawable assets are not extracted. Per-plugin settings pages
  are implemented through the AyuGram plugin dialog; the app-wide Android
  ExteraGram Preferences screen is not part of this desktop port.
- `ogr42/telegram/chat_member_count.py` (version `1.1.0`, upstream commit
  `31a0f262d69d6dcc9cd4ec1236db2abcaac535d8`, SHA-256
  `c818d197e63f7610adb53dc87513d2ca1e298cca803c2d5b5eebc716574b81c6`):
  downloaded and loaded the exact, unmodified public source through
  `PluginRuntime` on Python 3.11. It cancelled `.members`, emitted
  `channels.getFullChannel` with the channel ID and access hash, accepted a
  simulated response with 1,234 members, and emitted the expected bulletin.
  The same source and SHA-256 also passed through the packaged Debug worker:
  it cancelled the outgoing message, produced the expected RPC effect, accepted
  a simulated response, and emitted `👥 Probe — 1 234 members.` This validates
  the current Release worker too: it emitted the expected `channels.getFullChannel`
  parameters, accepted the simulated 1,234-member response, emitted the expected
  `👥 Smoke Group — 1 234 members.` bulletin, and shut down cleanly. The packaged
  worker probes simulated RPC delivery, so the live AyuGram UI, native MTProto
  transport, and an authenticated Telegram account remain unverified.

The two `makarworld` probes establish package/metadata compatibility only;
they were not run. Chat Member Count and Privacy Cleaner pass selected
worker-level behavior. The native Qt UI and live Telegram requests still need
verification in AyuGram Desktop.

- `ListOfCommands` (public source, version `1.0.8`, SHA-256
  `a24aebe0cdb6b2d43827b5eec690682773459073a0601f8955f40f8c3623cb03`): the
  unmodified source was re-fetched at upstream commit
  `3b2671b92cfe6c222975e213bc54cbde2255b99e`; its SHA-256 matches the local
  plugin file. In the packaged Release worker, `.memb` produced the expected
  `.members` suggestion and help text with `visible=true`. Both the real plugin
  and companion fixture unloaded, then the worker shut down successfully.
  Worker regressions cover `handle.unhook()` from `on_plugin_unload()` and
  direct unhook for method and partial-hook handles. Native Qt typing and
  suggestion rendering remain unverified.

- `MKultra6969/MK_OlbanskiyLang/olbanskiy.plugin` (version `0.6.9`, upstream
  commit `972d557dada63c65a7a7ad15495f024164cb5053`, SHA-256
  `a0dc543ab4fc1cb0526eab96b3fc2e0dd7a154b6aada586fb32710f0f3ea06c1`):
  the unmodified public source loaded in an isolated Python 3.11 runtime;
  its settings builder produced 25 rows and `on_plugin_load()` registered two
  menu entries. Sending `.padonki` cancelled the outgoing message, toggled the
  plugin setting, and emitted the expected bulletin effect. The source imports
  `client_utils.log` in its exception path; the real-plugin probe exposed that
  missing legacy alias, which is now bridged to the plugin-scoped logger and
  covered by a regression test. The probe ran against the Release-staged
  runtime modules with effects collected by the isolated harness;
  native Qt rendering and live Telegram interaction remain unverified.

- `stxlvn/exteragram-av1-sw-decoder/av1_sw_decoder.plugin` (version `1.0.1`,
  upstream commit `6367bdcabbf2f7b4b08baa133284f4f122927947`, SHA-256
  `c4498d215a140a85ff77c1ad2def6402d5da8be14e33dce22c13e6b0fdf70bf8`):
  static inspection of the unmodified public source identifies its
  `android.media.MediaCodecList` import and dynamically declared Google
  ExoPlayer/AndroidX Media3 package alternatives. The Desktop runtime exposes
  those class names and the decoder metadata contract, but does not connect
  ExoPlayer hooks to native video playback. The plugin was not executed: its
  diagnostics send runtime information to an external endpoint, and the plugin
  requires Android codec integration that Desktop does not provide.

- `Auto Forwarder` 1.9.0 (SHA-256
  `ba2533fb703fb4fd1e3917981b2c21e9026cc85ca7082434e479085d6c1b6b93`): its
  unmodified source imports through the compatibility modules, and its actual
  `MessageListener.didReceivedNotification` callback handled a synthetic
  `didReceiveNewMessages` event containing a desktop message proxy. The callback
  received message ID and text as expected. Its actual `_send_forwarded_message`
  method serialized synthetic text and a pre-uploaded document through the
  worker request serializer into `messages.sendMessage` and `messages.sendMedia`
  effects, including the peer access hash and document file reference. Its
  `_send_album` method also serialized two pre-uploaded documents through
  `messages.sendMultiMedia`, keeping the album caption on the first item. The
  probe did not call `on_plugin_load()` (which starts network polling), exercise
  the forwarding rules, upload a local file, or send a live Telegram request;
  those paths remain unverified.

## References

- exteraGram SDK introduction: https://plugins.exteragram.app/docs
- Plugin lifecycle and hooks: https://plugins.exteragram.app/docs/plugin-class
- Alert dialogs: https://plugins.exteragram.app/docs/alert-dialog-builder
- Plugin examples: https://plugins.exteragram.app/docs/first-plugin
- Plugin settings: https://plugins.exteragram.app/docs/plugin-settings
- Android Build API: https://developer.android.com/reference/android/os/Build.VERSION_CODES
- SDK source: https://github.com/exteraSquad/exteraGram/tree/main/plugins-pysdk/src
- exteraHook runtime and host integration notes: https://github.com/exteraSquad/exteraHook
- Telegram notification IDs: https://github.com/exteraSquad/exteraGram/blob/main/TMessagesProj/src/main/java/org/telegram/messenger/NotificationCenter.java
- Privacy Cleaner probe: https://github.com/py-sato/Privacy-Cleaner/blob/69398b801af3bff1f1e6c9ea089cac9229e354e5/privacy_cleaner.plugin
- Chat Member Count probe: https://github.com/ogr42/telegram/blob/31a0f262d69d6dcc9cd4ec1236db2abcaac535d8/chat_member_count.py
- Olbanskiy Language probe: https://github.com/MKultra6969/MK_OlbanskiyLang/blob/972d557dada63c65a7a7ad15495f024164cb5053/olbanskiy.plugin
- AV1 Software Decoder probe: https://github.com/stxlvn/exteragram-av1-sw-decoder/blob/6367bdcabbf2f7b4b08baa133284f4f122927947/av1_sw_decoder.plugin
- exteraless compatibility and package formats: https://github.com/exteraless/exteraless
- exteria compatibility observations: https://github.com/sqmrak/exteria/blob/main/docs/plugins.md

The exteria project license requires permission to use its code in a separate
project; its implementation must not be copied without the required rights.
















