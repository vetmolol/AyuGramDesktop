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

## Observed compatibility status

Status below is tied to current source evidence, not metadata inspection alone.

| Surface | Desktop status | Evidence / remaining work |
| --- | --- | --- |
| `.plugin` Python metadata and import inventory | Implemented | Static AST inspection; two public sample files parse successfully. Known Android-only module imports and literal `find_class`/`jclass`/`java_class` targets are recorded as compatibility warnings, persisted for installed plugins, shown in the manager list, and surfaced during manual and catalog installation. `__sdk_version__` is checked against the host bridge level (1.4.6.5); plugins requiring a newer or invalid SDK constraint are reported at inspection and rejected before code execution. `__app_version__` syntax is checked, but AyuGram Desktop has no exteraGram Android app-version identity, so valid app-version constraints are surfaced as unverifiable warnings and not used as a gate. This is a conservative static scan, not proof that all runtime dependencies were found. |
| Python 3.11 lifecycle, settings, outgoing text hook | Implemented in worker | `START`/`STOP` callbacks are tied to plugin restore and worker shutdown; Qt application foreground/background changes dispatch `RESUME`/`PAUSE`. Unit tests cover callback semantics and JSON worker transport. Unmodified public Chat Member Count and Privacy Cleaner sources pass plugin loading and outgoing-message behavior through the Python worker; native Qt UI, authenticated Telegram requests, and native media-send hooks remain unverified. |
| Elyx Python archive | Implemented for source and matching-runtime bytecode archives | Archive safety, Python 3.11 `.pyc` validation/loading, relative imports, lifecycle and hook tests pass. Java, DEX, native payloads, and encrypted archives remain unsupported. |
| Pure-Python plugin dependencies | Partially implemented | `__requirements__` accepts PEP 508 lists and comma-separated strings, resolves shared constraints together, and installs only universal pure-Python wheels into an atomically replaced shared library directory. Version-range commas, extras, and environment markers are preserved. Direct URLs/VCS requirements and binary wheels are rejected; Android-specific prebundled libraries are not included. |
| Request/update callback API | Partially connected | `send_request` performs full-chat and full-channel lookups through Desktop's MTP session and dispatches asynchronous results to `RequestCallback`. For those bridged methods, `pre_request_hook` can cancel or modify request fields and `post_request_hook` receives a modifiable response object. Incoming `TL_update...` and `TL_updates...` hooks are dispatched asynchronously from Desktop's update path. The generated TL dump is decoded into nested Python attribute objects and lists, with `__tl_type__` on constructors and the original text at `__tl_dump__`; these are structural data objects, not Android TLRPC classes. Update-hook MODIFY/CANCEL results do not alter Desktop's already-running update application. Other Telegram-originated MTP requests remain unconnected. |
| Narrow Telegram Java object shims | Partially implemented | Import shims for `ChatObject`, `DialogObject`, `UserConfig`, `ApplicationLoader`, `TLRPC.TL_channels_getFullChannel`, `TLRPC.TL_messages_getFullChat`, `SendMessagesHelper`, and `browser.Browser` support public plugin paths. Desktop adapters for `BitmapFactory`, `Bitmap`, `Matrix`, `ExifInterface`, `CompressFormat`, and `FileOutputStream` let Privacy Cleaner rotate and re-encode JPEG/PNG images without EXIF when Pillow is installed. `SendMessagesHelper` media-preparation hooks now cover path-backed and memory-backed prepared lists in the main composer, chat-history composer, scheduled-message composer, and welcome-message composer. Memory-backed static images are materialized as temporary files whose lifetime is retained through Desktop's prepared-media upload; files added later inside an already-open send box are also dispatched through the hook. Media replacement/edit flows and other entry points remain unsupported. The expanded native integration compiled and linked in the Debug AyuGram build, which initialized its renderer in a fresh isolated profile. Interactive plugin-flow validation remains outstanding. `Browser.openUrl` hooks can rewrite or cancel external HTTP(S) links before Desktop routes them. These are Python adapters, not general Java objects. |
| Portable `android_utils` helpers | Partially implemented | Logging and runnable adapters are available. `run_on_ui_thread(func, delay=0)` queues zero-delay and delayed callbacks on the Qt main thread, returns a cancellable handle, and preserves plugin lifecycle scope; `run_on_ui_thread_async` completes its future after that dispatch. The callback runs on the desktop UI thread, not Android. `copy_to_clipboard(text)` sends a validated clipboard effect to the Qt host, which applies it only after matching the worker response to a pending host request. Android click listeners, basic serializable views, and bulletin confirmation callbacks are bridged into Qt; Android activity lifecycle and other unimplemented Java-backed helpers remain unavailable. |
| `file_utils` filesystem API | Partially implemented | Standard plugin/cache/media directories, directory listing, and text/binary file read/write/delete helpers use a persistent AyuGram plugin data root. `FilesController` registers unique extension handlers, applies place filters, and intercepts local document opens from chat with a Java-like file path proxy and message context. Android activities, other Android file-open places, and custom icons are unavailable. |
| Portable `client_utils` queues and sending | Partially implemented | Named desktop serial queues support immediate and delayed callbacks, return futures, validate callback/queue/delay inputs, and capture the current Python context across executor dispatch. The host now supplies the selected Telegram account to the worker before restoring plugins and updates it on account switches, so `get_selected_account()` and account-bound client helpers work during `on_plugin_load()`. `send_text(...)` delegates to dictionary-based `send_message(...)`; text effects support HTML/Markdown formatting (including links and UTF-16 entity offsets), reply IDs, notify/silent mode and scheduling through an account-bound native effect. `send_document`, `send_photo`, `send_video`, and `send_audio` use Desktop's native file preparation/upload pipeline, with parsed captions, replies, notify/silent and scheduling options; high-quality photo upload maps to Desktop's large-photo option. `send_message` routes local `path` plus `photo`/`document` selectors through the same pipeline, including caption formatting, spoiler, TTL and high-quality photo options. `edit_message` accepts AyuGram's read-only message-context proxy and edits its text or replaces its media through Desktop's native APIs. `BulletinHelper.show_info/show_success/show_error` and camelCase aliases emit native Desktop toasts; all plugin callback responses apply supported effects, including menu callbacks. On outgoing-message hooks the bridge supplies a read-only snapshot for the current peer and account; `get_messages_controller()` exposes its loaded chat/user data plus contextual `getInputPeer()` and `getInputUser()` adapters that preserve known IDs and access hashes. The peer snapshot carries the authenticated account user separately from the chat peer; `UserConfig.getCurrentUser()` and `getClientUserId()` now resolve that identity correctly, including integral JSON numbers, and `getUser()` can return it. `get_contacts_controller()` exposes an account-scoped snapshot of contacts and matching users before plugin restore, refreshes after the desktop contacts request completes, and clears on logout; it no longer serializes the full contacts list for every outgoing message. `get_connections_manager()` and `AccountInstance.getConnectionsManager()` expose the account-scoped connection-state adapter and route direct `sendRequest(request, delegate)` calls with default flags through the same native request bridge. The account-bound `get_client(account)` facade exposes `send_request` and supported account/user/messages/notification helpers alongside send/edit methods. `send_request` currently bridges full-channel/full-chat/user/contact lookups including `contacts.search`, `contacts.resolveUsername` and `contacts.resolvePhone` and paginated `contacts.getBlocked`, `contacts.getContactIDs` and `contacts.getStatuses`; message history/search/replies/dialogs/peer dialogs/filter lists, message read/fetch, text send/forward/delete, single-participant lookup and paginated participant listing with all pinned-schema filters (recent/admins/bots/search/banned/kicked/contacts/mentions); and user/chat fetches through the selected account's native API session, returning asynchronous callback results. Other controller methods, unlisted MTProto methods, non-default `sendRequest` flags, Android `replyMarkup`/`params`, arbitrary Java `MessageObject` instances and delivery-result callbacks remain unsupported. Python tests cover the callback bridge, and the public Chat Member Count plugin source passed a worker-level simulation; an in-app run remains outstanding. |
| `AccountInstance` controller getters | Partially implemented | Account-bound adapters exist for `MessagesController`, `UserConfig`, `ContactsController`, `MediaDataController`, `ConnectionsManager`, `NotificationCenter`, `SendMessagesHelper`, `FileLoader`, `NotificationsController`, and `DownloadController`; tests verify controller account identity. `get_notifications_settings()` maps `badgeNumberMuted` to Desktop's global `includeMutedCounter` setting and `badgeNumberMessages` to `countUnreadMessages`, including typed SharedPreferences access, editor operations, change listeners, live host-state resynchronization, and native persistence effects. `NotificationsController.showBadgeMuted` and `.showBadgeMessages` expose those settings. `DownloadController.canDownloadMedia(type, size)` and `getCurrentDownloadMask()` use the selected peer's AyuGram per-source limits and per-peer force-allow/force-deny overrides, carried from the native session into the worker context. Its separate Android mobile/Wi-Fi/roaming presets and active download queue are not mapped; `FileLoader.loadFile/cancelLoadFile` remain unsupported. Android app-icon badge and in-chat sound toggles have no Desktop equivalent and raise `NotImplementedError`. The SDK's `get_location_controller`, `get_messages_storage`, and `get_secret_chat_helper` still lack Desktop host implementations. The account snapshot is not a live replacement for the remaining Android controllers. Commit `aec103e9e` compiled into a fresh AyuGram Debug executable; packaged compatibility modules match source by SHA-256, the packaged DownloadController smoke check including per-peer overrides passes, and the compatibility suite passes (374 tests, 1 skipped). UI inspection remains outstanding: the previous isolated launch's AyuGram-titled window was attributed to Codex by the Windows window enumerator, so it was not interacted with. |
| `MenuItemData` registration and callbacks | Partially implemented | Main/drawer actions can be listed and invoked from the plugin manager dialog; `drawer_menu` items are also inserted asynchronously into the main navigation drawer with the current account context. Message-context actions are inserted into both Desktop message menus; plugin priority ordering and subtext are honored. `chat_action_menu` actions are inserted into chat-list context menus, and `profile_action_menu` actions into the profile top-bar menu; both receive the current account and peer snapshot and invoke the plugin callback. A safe MVEL subset supports boolean literals, context paths, `!`, comparisons, parentheses, `&&`, and `||`; unsupported expressions are hidden. The worker exposes a read-only `message` proxy with `getId()`, `getDialogId()`, `getFromId()`, `messageText`, `messageOwner.message`, `isOutOwner()`, `isService()`, and `isMediaEmpty()`, plus JSON context fields. The drawer uses a generic settings icon; menu item icons, subtext there, Android `MessageObject` members, long-click callbacks, and callback return values remain unsupported. Other Android/Xposed surfaces documented below remain partial or unsupported, and a linked client smoke test remains outstanding. |
| `IntentsManager` URL handlers | Implemented for AyuGram URL opens | Before/after handlers registered through `BasePlugin.add_intent_hook()` are now dispatched from Desktop's `File::OpenUrl()` path. AyuGram strips web-auth tokens before exposing the URL to plugin code. A before handler returning `True` consumes the link; unmatched, unhandled, failed, or unavailable plugin dispatch falls back to Desktop's existing URL opener. Android activity intents and launch-result callbacks are not available. The native Debug build succeeds; an account-backed plugin URL interaction has not yet been smoke-tested in the running client. |
| Declarative plugin settings | Partially implemented | Header, divider, switch, input, selector, text, and edit-text rows render in the desktop dialog. `Text.create_sub_fragment` opens recursively nested settings pages through the same Qt row renderer; values, change callbacks, click/long-click callbacks, and custom-view actions carry the nested row path back to the plugin runtime. Disabled plugins are loaded temporarily to read or edit nested settings, then unloaded without enabling them. Setting changes persist and invoke `on_change`; edit-text multiline mode uses a multiline widget with an explicit save button and enforces `max_length`. `EditText.mask` is applied as a Qt regular-expression validator in single-line fields and rejects invalid edits in multiline fields; invalid patterns are shown in the dialog. `Text` rows invoke `on_click`; `Text`, `Input`, `Switch`, and `Selector` rows plus serializable custom-view rows invoke `on_long_click` from a Qt context gesture. Because Android `View` cannot cross the bridge, callbacks receive `None`. Unsupported Android custom row types, icons, and complete widget semantics remain unavailable. |
| `AlertDialogBuilder` | Partially implemented | Message dialogs, item selection, positive/negative/neutral callbacks, cancel/dismiss/back callbacks, and progress/spinner dialogs map to native Qt dialogs. `get_button()` returns a desktop handle for configured message-dialog buttons; text, enabled state, and ARGB text color updates are sent to the active Qt dialog. `make_button_red()` applies a desktop red text color. `set_message_text_view_clickable()` enables rich-text link interaction in the Qt message. Custom `View` content is supported for the serializable widget subset, and named drawable resources use the desktop icon adapter. Android animations, theme color keys, dimming, blur, and unsupported item icon resource IDs remain unavailable; unsupported item icon IDs are rejected instead of silently dropped. |
| Java/Xposed reflection and method/constructor hooks | Partially implemented | `java.dynamic_proxy`, `java.jarray`, `java.jbyte`, `org.telegram.tgnet.TLObject/RequestDelegate`, `hook_utils.java_class`, `get_method/get_constructor`, Java-like declared and inherited method/field lookups, primitive and array class metadata, `java.lang.reflect.Array/Modifier`, and Xposed-style method/constructor hooks operate on Python-backed Desktop shim classes. `getDeclaredMethods()` now enumerates shim methods; the `AndroidUtilities.openForView(File,String,String,Activity,ResourcesProvider,boolean)` shim provides Packit's exact Java reflection signature and participates in Xposed hooks. Native Android classes, Java bytecode interception, and arbitrary Android hook targets remain unavailable. |
| PackIt-specific runtime imports | Partially implemented | `packutil.logx` honors PackIt's per-plugin `debug_logs` setting, `org.telegram.ui.ChatActivity` maps to the read-only desktop peer facade, `RecyclerListView` callback interfaces support Python dynamic proxies, and `ProgressBar` maps to a Qt-rendered custom dialog view. PackIt's unmodified `Main()` and isolated `on_plugin_load()` smoke probes pass. The upstream `PillWidget` source resolves the `msg_plugins` resource ID, and the desktop `ImageView` bridge preserves its name and tint through serialization; the native Qt Debug build now succeeds. Live PackIt UI/hook behavior remains unverified. General Android resources and process termination remain unsupported, as do PackIt's ARM64 database library and Android navigation. |
| exteraGram partial-hook targets | Partially implemented | The unmodified public `partial_hooks_demo.plugin` loads in the Python runtime and installs all four SDK partial-hook kinds: call-site, field-read, string-constant, and return-value. Its behavior is exercised on the desktop compatibility shims (dialog names gain `✦`, view counts multiply by 10, short numbers use `к`, and user status gains `◷`). Native UI bridges route dialog names, message view counts, user-status strings, and compact views/reply counters in message history and expanded news-feed rows through matching plugin hooks, with asynchronous caching and repaint. Other compact-number render paths are not wired yet. General Android bytecode instruction interception remains unavailable. |
| Android UI and Telegram Java controllers | Partially implemented | Basic bulletins map to Desktop toasts; `BulletinHelper.show_with_button()` renders a native toast action button and dispatches its one-shot Python callback through the plugin worker, with callback cleanup tied to plugin unload. This matches Packit's restart and error-details actions. `get_messages_controller()` exposes a read-only snapshot for the current outgoing-message peer. Its account-scoped `MessagesController` resolves cached `getUser()`, `getChat()`, and signed `getUserOrChat(dialogId)` lookups, alongside supported dialog/input-peer helpers. `get_last_fragment()` and `LaunchActivity.getSafeLastFragment()` return the same account-scoped read-only desktop fragment facade, exposing dialog/topic IDs, current chat, messages controller, connection manager, and user config; `getParentActivity()` returns a desktop context facade (not an Android Activity) with application context, `Resources`, and theme access for resource helpers such as PackIt's drawable fallback. `MessagesController.openByUserName()` routes usernames through Desktop's peer navigation, mapping type `0` to a profile and other supported types to the normal chat destination. `NotificationCenter` exposes all 368 event constants from the pinned exteraGram SDK, account and global observer registries, strong/weak observer registration and groups, plugin-side posts, and unload/deallocation cleanup. Switching Telegram accounts dispatches the global `activeAccountChanged` event. Main-DC connection changes dispatch account-scoped `didUpdateConnectionState` with the SDK's empty argument list; the narrow `ConnectionsManager` shim returns the current mapped state. Other native Android controller and lifecycle notifications are not yet broadcast into those registries. Custom dialog `ImageView`s now render bitmap drawables, including Elyx raster and SVG adapters; PNG data is capped at 4 MiB per drawable and 5 MiB per dialog, and Qt rejects dimensions above 4096 edges or 16 million pixels. Rectangle/oval `GradientDrawable` backgrounds render their fill, stroke and corner radius, including live changes after the dialog opens; changing a drawable, background color, text color or checkbox tint preserves the other Qt styles. `RippleDrawable` preserves its static content but has no animated press ripple, and Android ring geometry remains unsupported. Android dialogs outside the supported builder/custom-view subset, native fragment methods outside this facade, controller methods outside supported snapshots, and arbitrary Java object behavior remain unavailable. |
| ExteraGram Pill Stack | Partially implemented | `PillRegistry` records the owning plugin, active and hidden IDs persist to the AyuGram plugin profile, and `PillCreator` instances are invoked for data refresh and click/long-click callbacks. Active serializable Android view trees are passed into the existing Qt custom-view renderer; button, checkbox, and text-edit actions route back to the correct pill instance. Container gravity, minimum dimensions, margins, single-line labels, solid and multi-stop gradient backgrounds are supported for these views. Config notifications trigger native refreshes and visible pills can be reordered by drag. Named `R.drawable` IDs survive `ImageView` serialization and common Telegram names such as `msg_plugins`, `msg_retry`, and `msg_download` render with themed Qt standard icons; `ContextCompat.getDrawable` uses the same adapter. Other resource IDs fall back to a generic file icon, and packaged Android drawable assets are not extracted. The full AyuGram Debug build succeeds and the fresh isolated profile initializes the renderer; the interactive plugin UI has not yet been verified. The plugin settings screen and nested settings fragments route into the AyuGram plugin dialog, which renders supported setting rows and custom-view actions; Android-only row and fragment behavior outside that bridge remains incomplete. |
| Custom Android view layout fidelity | Partially implemented | In custom settings views, `ScrollView` and `HorizontalScrollView` map to native Qt scroll areas; `setOnScrollChangeListener()` receives current/previous scroll coordinates and viewport dimensions through the plugin worker. `addOnLayoutChangeListener()` / `removeOnLayoutChangeListener()` bridge Qt move/resize events with Android bounds, and the view facade exposes measured width/height. Dialog view containers honor `LayoutParams.gravity`, including relative START/END under the desktop layout direction, and `MATCH_PARENT` requests expanding Qt size policies. `INVISIBLE` preserves layout space while `GONE` collapses it, including after live visibility changes. `TextView.setTextSize()` accepts Android `px/dp/sp/pt/in/mm` units and converts physical units through the display DPI; `sp` uses a desktop scale factor of 1. Pixel-perfect Android font metrics and animated ripple remain different on Desktop. |
| DEX and Android native libraries | Unsupported | No Android VM or compatible native ABI is loaded by the Desktop client. |

### SDK and real-plugin probes

- Observed upstream source `exteraSquad/exteraGram` commit
  `b4d852f48f2734a0bee1a74a0939be621612262a` (`2026-11-24`) reports SDK
  `1.4.6.5` in `plugins-pysdk/src/_sdk_version.py`. The live SDK introduction
  page reported `1.4.4.3` when checked on `2026-12-10`; use the source value
  for compatibility work and recheck it before releases.
- `makarworld/awesome-telegram-plugins/ListOfCommands/list_of_commands.plugin`
  (version `1.0.8`, SHA-256
  `a24aebe0cdb6b2d43827b5eec690682773459073a0601f8955f40f8c3623cb03`):
  static metadata/import inspection passed. It imports `java.util`, resolves
  `org.telegram.ui.Adapters.MentionsAdapter`, reads Java reflection fields,
  installs an Xposed method hook, and schedules Android UI work. Runtime was
  not run because those Android/JVM APIs are absent.
- `makarworld/awesome-telegram-plugins/CuteMessages/cutemessagesenhanced.plugin`
  (version `1.8.0`, SHA-256
  `c2f2b6f1d05c9e8cd57a9db14217bb0fdd1199fdc7d0e9a1fa42d6f9361e914f`):
  static metadata/import inspection passed. It imports `org.telegram`,
  `com.exteragram`, `java.util`, Telegram `TLRPC`, plugin UI controllers,
  Android utilities, and client utilities. Runtime was not run because these
  contracts are not available in AyuGram Desktop.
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
  Pillow is required for photo decoding and re-encoding. The native source
  integration is not yet verified in an AyuGram build; media replacement/edit
  flows, other prepared-media entry points, and Android dialog UI remain
  unavailable.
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
  AyuGram runtime or that its Telegram hooks and UI flows work. Animated values
  currently jump to their endpoint synchronously, and `ActionBarPopupWindow`
  is shown as a desktop custom-view dialog rather than an anchored Android
  popup. PackIt's ARM64 `libpackitdb.so` cannot load on Windows, so native
  PackIt database features remain unavailable. `VideoView` and `MediaPlayer`
  callback names resolve so other PackIt modules can import, but playback
  calls fail explicitly because the Android media engine is not implemented.
  The upstream PackIt `PackitPill` class successfully constructs and serializes
  into a 1.9 KiB Android view tree on the desktop compatibility runtime. Active
  pills serialize their `BasePill` hierarchy into native Qt widgets, with click,
  checkbox, and edit actions routed to the plugin. This native rendering change
  still needs a built-client smoke test. Packaged Android resource icons and
  the ExteraGram preferences UI are not implemented.
- `ogr42/telegram/chat_member_count.py` (version `1.1.0`, upstream commit
  `31a0f262d69d6dcc9cd4ec1236db2abcaac535d8`, SHA-256
  `c818d197e63f7610adb53dc87513d2ca1e298cca803c2d5b5eebc716574b81c6`):
  downloaded and loaded the exact, unmodified public source through
  `PluginRuntime` on Python 3.11. It cancelled `.members`, emitted
  `channels.getFullChannel` with the channel ID and access hash, accepted a
  simulated response with 1,234 members, and emitted the expected bulletin.
  This validates the Python runtime/worker path only; it does not exercise
  AyuGram's in-app UI, native MTProto transport, or a live Telegram account.

The two `makarworld` probes establish package/metadata compatibility only;
they were not run. Chat Member Count and Privacy Cleaner both pass selected
worker-level behavior, while native Qt UI behavior and live Telegram requests
remain unverified in AyuGram Desktop.

## References

- exteraGram SDK introduction: https://plugins.exteragram.app/docs
- Plugin lifecycle and hooks: https://plugins.exteragram.app/docs/plugin-class
- Alert dialogs: https://plugins.exteragram.app/docs/alert-dialog-builder
- Plugin examples: https://plugins.exteragram.app/docs/first-plugin
- SDK source: https://github.com/exteraSquad/exteraGram/tree/main/plugins-pysdk/src
- Telegram notification IDs: https://github.com/exteraSquad/exteraGram/blob/main/TMessagesProj/src/main/java/org/telegram/messenger/NotificationCenter.java
- Privacy Cleaner probe: https://github.com/py-sato/Privacy-Cleaner/blob/69398b801af3bff1f1e6c9ea089cac9229e354e5/privacy_cleaner.plugin
- Chat Member Count probe: https://github.com/ogr42/telegram/blob/31a0f262d69d6dcc9cd4ec1236db2abcaac535d8/chat_member_count.py
- exteraless compatibility and package formats: https://github.com/exteraless/exteraless
- exteria compatibility observations: https://github.com/sqmrak/exteria/blob/main/docs/plugins.md

The exteria project license requires permission to use its code in a separate
project; its implementation must not be copied without the required rights.
