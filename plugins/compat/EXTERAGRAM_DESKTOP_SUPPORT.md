# exteraGram plugin support on AyuGram Desktop

The desktop runtime loads exteraGram Python plugins through `PluginRuntime` and
keeps the existing AyuGram plugin lifecycle, settings, hooks, notifications,
queues, and Telegram client helpers.

Supported compatibility areas include

- `BasePlugin`, metadata, lifecycle callbacks, settings, hooks, and plugin unload
- `client_utils` queues, controllers, notifications, requests, message and media helpers
- Android `Context`, `Intent`, `Uri`, `Bundle`, `ContentResolver`, broadcasts, services, resources, and storage directories
- Android widgets used by plugin settings, including AppCompat and RecyclerView shims
- Java, exteraGram class proxy, and Xposed callback helpers exposed by the compatibility package
- Elyx and Python plugin loading with managed dependencies
- Git catalog version checks and verified updates that preserve settings across file extensions
- Partial ExteraHook targets, ClassProxy dynamic methods and fields, and isolated PipController dependencies
- Plugin requirement views, plugin cell delegates, RLottie drawables, and desktop file viewing facades
- LegacyGram `ProfileActionsView` hooks for hiding gift, story, voice-chat, and live-stream actions in the native profile bar
- LegacyGram `SharedMediaLayout` hooks for hiding the native profile Stories and Gifts tabs
- LegacyGram `ChatActivityEnterView` and `ChatActivityChannelButtonsLayout` hooks for hiding native compose gift buttons

Desktop-specific behavior

- Android-only activities, camera services, GPS providers, and native JVM codecs are represented by safe desktop facades.
- On Windows, the SDK development server is adapted to an authenticated named pipe. Its endpoint and key are stored under `%LOCALAPPDATA%/AyuGramDesktop`. A local development client can connect with `dev_server_transport.connect()`.
- `java.lang.Runtime` imports for legacy plugins resolve to a safe desktop facade. `Runtime.exit()` and `halt()` report that plugins cannot terminate the AyuGram host process.
- Plugin development mode is selected with `AYUGRAM_PLUGINS_DEV_MODE`. Safe mode is selected with `AYUGRAM_PLUGINS_SAFE_MODE` and skips automatic restoration while retaining the saved enablement state for recovery in the plugin manager.
- Local file URIs are supported by `ContentResolver`. Unsupported remote provider operations raise an explicit compatibility error.
- Plugin effects are dispatched to the native AyuGram UI and messaging pipeline.

The runtime is packaged into the Release build by the AyuGram plugin runtime
packaging step. Every source change to this compatibility package is committed
on the `feature/exteragram-plugins` branch.

Compatibility inventory

- 159 public Android exports are installed by `install_modules()`.
- 167 Android symbols are indexed by the source compatibility inspector across
  28 Android package namespaces.
- The index also tracks 22 fully qualified Android or Telegram classes and five
  AndroidX and Xposed package families.
- The pinned official exteraGram SDK import audit resolves 129 Android, Java, Xposed, Telegram, and Chaquopy references with zero missing exports.
- Release smoke loads and unloads the official partial-hooks demo and the real ADB Lite plugin; ADB Lite emits two host UI effects during load.
- The SDK dynamic-class audit resolves all 17 literal jclass(...) targets in the packaged Release runtime.
- ADB Lite dynamic lookup audit resolves all 15 literal find_class(...) and jclass(...) targets.
- SDK template dynamic audit resolves all 34 literal class lookups in the packaged Release runtime.
- The full SDK Templates module imports successfully from the packaged Release runtime.
- Isolated AyuGram startup smoke with the packaged Release runtime reaches `QRhi: SurfaceRhi created` without a crash.
- The SDK developer-server module imports successfully from the packaged Release runtime.
- All 29 Python modules in the pinned exteraGram SDK import successfully against the packaged Release runtime.
- The real LegacyGram 1.2.0 `.plugin` archive loads through the packaged Release `PluginRuntime`, and its settings UI materializes 38 rows. Its TL profile-tab types support Java-style `isinstance` checks and its Python removal helpers work. Desktop source bridges cover `ProfileActionsView.getOrCreate` (keys 3, 10, 11, and 12), `SharedMediaLayout` (Stories and Gifts tabs), and both compose gift button hooks. The actual plugin behaviors were smoke-tested against the packaged Python runtime. Native UI behavior still needs a compiled build test. Other Android UI method hooks still need matching Desktop host call sites before they can affect native views.
- LegacyGram's `SettingsRegistry.handleLink()` resolves on Desktop. Text settings rows with `link_alias` are clickable and route through it. Ayu settings aliases open the Ayu settings route, and links carrying a plugin ID open that plugin's settings view.
- Real PackIt Elyx archive `real-plugin-packit-static.elyx` loads and unloads through `PluginRuntime`; START and STOP events return no errors, and settings materialize 22 rows. Its real `Md3Slider` component creates successfully, applies the custom two-argument label formatter, and dispatches changed values.
- The real [Chat Member Count 1.1.0 plugin](https://github.com/ogr42/telegram/blob/claude/chat-member-count-plugin-daxob4/chat_member_count.py) loads with four settings rows. Its outgoing hook preserves ordinary text, cancels the configured command, and builds the expected full-channel and full-chat MTProto requests. The integration test accepts its path through `AYUGRAM_REAL_CHAT_MEMBER_COUNT_PLUGIN`.
- The real [Th3ProxyTools plugin](https://github.com/Th3Nekit/Th3ProxyTools) loads through `PluginRuntime` and materializes all 15 settings rows. Its `RequestTimeDelegate`, `SharedConfig.loadProxyList`, and asynchronous `ConnectionsManager.checkProxy` are covered by tests. SOCKS5 checks authenticate when configured and CONNECT to a Telegram DC. MTProxy checks only test TCP reachability because Desktop does not expose its obfuscated handshake to plugins. Its Android `ProxyListActivity` screen and native UI hooks are not implemented in the Desktop UI, so this remains a runtime/API integration test rather than full proxy-manager support.
- 193 of PackIt's 195 Python files imported in the source audit; the other two were the synthetic root package and the unwrapped `BasePlugin.py` entrypoint. The real Elyx archive loads through `PluginRuntime`. Android DEX and ARM native code remain unavailable and use plugin Python fallbacks where provided.
- PackIt's Kotlin DEX has four host entrypoint classes: badges, open-file viewer, catalogue chrome, and SFX UI. These optimize or implement Android UI surfaces and are not executed on Desktop.
- PackIt Release compatibility facades cover all Android, AndroidX, and Telegram imports found by scanning the pinned PackIt source tree.

The indexed count is intentionally larger than the runtime export count because
it includes qualified classes and compatibility aliases used by plugin source
inspection.
