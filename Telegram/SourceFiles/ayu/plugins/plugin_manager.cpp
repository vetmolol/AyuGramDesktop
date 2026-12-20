#include "ayu/plugins/plugin_manager.h"

#include <QtCore/QJsonArray>
#include <QtCore/QFileInfo>

#include <utility>

namespace Ayu::Plugins {

Manager::Manager(QObject *parent) : QObject(parent) {
}

bool Manager::active() const {
	return _worker.active();
}

bool Manager::mayHaveHook(const QString &kind, const QString &eventName) const {
	return !_knownUnobservedEvents.contains(kind + QLatin1Char('\n') + eventName);
}

void Manager::invalidateHookCache(bool refreshProfileActions) {
	_knownUnobservedEvents.clear();
	_peerNameCache.clear();
	_peerNamePending.clear();
	_messageViewsCache.clear();
	_messageViewsPending.clear();
	_userStatusCache.clear();
	_userStatusPending.clear();
	_shortNumberCache.clear();
	_shortNumberPending.clear();
	_profileActionCache.clear();
	_profileActionPending.clear();
	_profileTabCache.clear();
	_profileTabPending.clear();
	_composeGiftCache.clear();
	_composeGiftPending.clear();
	++_hookGeneration;
	if (refreshProfileActions) {
		const auto refresh = _profileActionRefresh;
		for (const auto &callback : refresh) {
			if (callback) {
				callback();
			}
		}
		const auto refreshTabs = _profileTabRefresh;
		for (const auto &callback : refreshTabs) {
			if (callback) {
				callback();
			}
		}
		const auto refreshGifts = _composeGiftRefresh;
		for (const auto &callback : refreshGifts) {
			if (callback) {
				callback();
			}
		}
	}
}

bool Manager::start(const QString &python, const QString &workerScript, const QString &registryPath) {
	if (!QFileInfo::exists(python) || !QFileInfo::exists(workerScript)) {
		return false;
	}
	return _worker.start(python, workerScript, registryPath);
}

bool Manager::inspect(const QString &filePath, Callback callback) {
	return _worker.request({{"op", "inspect"}, {"path", filePath}}, std::move(callback));
}

bool Manager::registerPlugin(const QString &filePath, Callback callback) {
	invalidateHookCache();
	return _worker.request({{"op", "register"}, {"path", filePath}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			if (response.value(QStringLiteral("ok")).toBool()) {
				invalidateHookCache(true);
			}
			callback(std::move(response));
		});
}

bool Manager::updatePlugin(const QString &filePath, Callback callback) {
	invalidateHookCache();
	return _worker.request({{"op", "update"}, {"path", filePath}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			if (response.value(QStringLiteral("ok")).toBool()) {
				invalidateHookCache(true);
			}
			callback(std::move(response));
		});
}

bool Manager::enable(const QString &id, Callback callback) {
	invalidateHookCache();
	return _worker.request({{"op", "enable"}, {"id", id}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			if (response.value(QStringLiteral("ok")).toBool()) {
				invalidateHookCache(true);
			}
			refreshIntentHandlerState();
			callback(std::move(response));
		}, 240000);
}

bool Manager::disable(const QString &id, Callback callback) {
	invalidateHookCache();
	return _worker.request({{"op", "disable"}, {"id", id}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			if (response.value(QStringLiteral("ok")).toBool()) {
				invalidateHookCache(true);
			}
			refreshIntentHandlerState();
			callback(std::move(response));
		});
}

bool Manager::list(Callback callback) {
	return _worker.request({{"op", "list"}}, std::move(callback));
}

bool Manager::restore(Callback callback) {
	invalidateHookCache();
	return _worker.request({{"op", "restore"}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			if (response.value(QStringLiteral("ok")).toBool()) {
				invalidateHookCache(true);
			}
			refreshIntentHandlerState();
			callback(std::move(response));
		}, 300000);
}

bool Manager::settings(const QString &id, Callback callback) {
	return _worker.request({{"op", "settings"}, {"id", id}}, std::move(callback));
}

bool Manager::setSetting(const QString &id, const QString &key, QJsonValue value,
		Callback callback, QList<int> settingsPath) {
	if (settingsPath.size() > 32) return false;
	auto request = QJsonObject{{"op", "save_setting"}, {"id", id},
		{"key", key}, {"value", std::move(value)}};
	if (!settingsPath.isEmpty()) {
		auto path = QJsonArray();
		for (const auto index : settingsPath) {
			if (index < 0) return false;
			path.push_back(index);
		}
		request.insert(QStringLiteral("settings_path"), path);
	}
	return _worker.request(request,
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache(true);
			refreshIntentHandlerState();
			callback(std::move(response));
		});
}

bool Manager::hasIntentHandlers() const {
	return _hasIntentHandlers;
}

bool Manager::dispatchIntent(const QString &url, Callback callback) {
	if (!_hasIntentHandlers) return false;
	return _worker.request({{"op", "dispatch_intent"}, {"url", url}},
		std::move(callback), 5000);
}

bool Manager::dispatchBackPressed(const QString &id, Callback callback) {
	if (id.isEmpty()) return false;
	return _worker.request({{"op", "dispatch_back_pressed"}, {"id", id}},
		std::move(callback), 5000);
}

void Manager::refreshIntentHandlerState() {
	if (!_worker.active()) {
		_hasIntentHandlers = false;
		return;
	}
	_worker.request({{"op", "has_intent_handlers"}}, [this](QJsonObject response) {
		_hasIntentHandlers = response.value(QStringLiteral("ok")).toBool()
			&& response.value(QStringLiteral("result")).toBool();
	});
}

bool Manager::invokeSettingAction(const QString &id, int rowIndex, bool longPress,
		Callback callback, QList<int> settingsPath) {
	if (rowIndex < 0 || settingsPath.size() > 32) return false;
	auto request = QJsonObject{{"op", "invoke_setting_action"}, {"id", id},
		{"row_index", rowIndex}, {"long_press", longPress}};
	if (!settingsPath.isEmpty()) {
		auto path = QJsonArray();
		for (const auto index : settingsPath) {
			if (index < 0) return false;
			path.push_back(index);
		}
		request.insert(QStringLiteral("settings_path"), path);
	}
	return _worker.request(request,
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache(true);
			callback(std::move(response));
		}, 5000);
}

bool Manager::settingsSubFragment(const QString &id, QList<int> path,
		Callback callback) {
	if (path.isEmpty() || path.size() > 32) return false;
	auto jsonPath = QJsonArray();
	for (const auto index : path) {
		if (index < 0) return false;
		jsonPath.push_back(index);
	}
	return _worker.request({{"op", "settings_sub_fragment"}, {"id", id},
		{"path", jsonPath}}, std::move(callback), 15000);
}

bool Manager::invokeCustomSettingViewAction(const QString &id, int rowIndex,
		QList<int> viewPath, const QString &action, QJsonValue value,
		Callback callback, QList<int> settingsPath) {
	if (rowIndex < 0 || viewPath.size() > 32 || settingsPath.size() > 32) return false;
	auto path = QJsonArray();
	for (const auto index : viewPath) {
		if (index < 0) return false;
		path.push_back(index);
	}
	auto request = QJsonObject{{"op", "custom_setting_view_action"},
		{"id", id}, {"row_index", rowIndex}, {"view_path", path},
		{"action", action}, {"value", std::move(value)}};
	if (!settingsPath.isEmpty()) {
		auto settingsJsonPath = QJsonArray();
		for (const auto index : settingsPath) {
			if (index < 0) return false;
			settingsJsonPath.push_back(index);
		}
		request.insert(QStringLiteral("settings_path"), settingsJsonPath);
	}
	return _worker.request(request,
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache(true);
			callback(std::move(response));
		}, 5000);
}

bool Manager::pillStack(Callback callback) {
	return _worker.request({{"op", "pill_stack"}}, std::move(callback), 15000);
}

bool Manager::setPillLayout(QJsonArray active, QJsonArray hidden,
		Callback callback) {
	return _worker.request({{"op", "set_pill_layout"},
		{"active", std::move(active)}, {"hidden", std::move(hidden)}},
		std::move(callback), 15000);
}

bool Manager::invokePill(int pillId, const QString &action,
		Callback callback) {
	return _worker.request({{"op", "invoke_pill"}, {"pill_id", pillId},
		{"action", action}}, std::move(callback), 15000);
}

QWidget *Manager::buildPillView(
		const QJsonObject &spec,
		int pillId,
		QWidget *parent) {
	return BuildPluginPillView(spec, &_worker, pillId, parent);
}

bool Manager::sendMessage(int account, QJsonObject peerContext,
		const QString &text, Callback callback) {
	return _worker.request({{"op", "send_message"}, {"account", account},
		{"message", text}, {"peer_context", std::move(peerContext)}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache();
			callback(std::move(response));
		}, 1000);
}

bool Manager::prepareMediaPaths(int account, const QStringList &paths,
		const QString &method, Callback callback) {
	auto jsonPaths = QJsonArray();
	for (const auto &path : paths) {
		jsonPaths.push_back(path);
	}
	return _worker.request({{"op", "prepare_media_paths"}, {"account", account},
		{"paths", jsonPaths}, {"method", method}}, std::move(callback), 15000);
}

bool Manager::openBrowserUrl(const QString &url, Callback callback) {
	return _worker.request({{"op", "open_browser_url"}, {"url", url}},
		std::move(callback), 15000);
}

bool Manager::menuItems(const QString &menuType, Callback callback,
		QJsonObject context) {
	auto request = QJsonObject{{"op", "menu_items"}};
	if (!menuType.isEmpty()) request.insert(QStringLiteral("menu_type"), menuType);
	if (!context.isEmpty()) request.insert(QStringLiteral("context"),
		QJsonObject(std::move(context)));
	return _worker.request(std::move(request), std::move(callback));
}

bool Manager::invokeMenuItem(const QString &pluginId, const QString &itemId,
		QJsonObject context, bool longPress, Callback callback) {
	return _worker.request({{"op", "invoke_menu_item"}, {"plugin_id", pluginId},
		{"item_id", itemId}, {"context", std::move(context)},
		{"long_press", longPress}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache(true);
			callback(std::move(response));
		}, 5000);
}

bool Manager::openFile(const QString &path, const QString &place,
		QJsonObject context, Callback callback) {
	return _worker.request({{"op", "open_file"}, {"path", path},
		{"place", place}, {"context", std::move(context)}},
		std::move(callback), 5000);
}

bool Manager::pluginHook(const QString &kind, const QString &eventName, int account,
		QJsonValue payload, QJsonValue error, Callback callback) {
	if (kind != QStringLiteral("pre_request")
		&& kind != QStringLiteral("post_request")
		&& kind != QStringLiteral("update")
		&& kind != QStringLiteral("updates")
		&& kind != QStringLiteral("ui_transform")) {
		return false;
	}
	const auto cacheKey = kind + QLatin1Char('\n') + eventName;
	return _worker.request({{"op", "plugin_hook"}, {"kind", kind},
		{"event_name", eventName}, {"account", account},
		{"payload", std::move(payload)}, {"error", std::move(error)}},
		[this, cacheKey, kind, callback = std::move(callback)](
				QJsonObject response) mutable {
		if (response.value(QStringLiteral("ok")).toBool()) {
			const auto plugins = response.value(QStringLiteral("result"))
				.toObject().value(QStringLiteral("plugins")).toArray();
			if (plugins.isEmpty()) {
				_knownUnobservedEvents.insert(cacheKey);
			} else if (kind == QStringLiteral("ui_transform")) {
				_knownUnobservedEvents.remove(cacheKey);
			} else {
				invalidateHookCache();
				_knownUnobservedEvents.remove(cacheKey);
			}
		} else {
			invalidateHookCache();
		}
		callback(std::move(response));
	}, 5000);
}

QString Manager::displayPeerName(
		int account,
		qint64 peerId,
		const QString &name,
		std::function<void()> changed) {
	if (name.isEmpty() || !active()
		|| !mayHaveHook(QStringLiteral("ui_transform"),
			QStringLiteral("peer_name"))) {
		return name;
	}
	const auto key = QString::number(account) + QLatin1Char('\n')
		+ QString::number(peerId) + QLatin1Char('\n') + name;
	if (_peerNameCache.contains(key)) {
		return _peerNameCache.value(key);
	} else if (_peerNamePending.contains(key)) {
		return name;
	}
	const auto generation = _hookGeneration;
	_peerNamePending.insert(key, generation);
	const auto accepted = pluginHook(QStringLiteral("ui_transform"),
		QStringLiteral("peer_name"), account,
		QJsonObject{
			{QStringLiteral("peer_id"), double(peerId)},
			{QStringLiteral("name"), name},
		}, QJsonValue(),
		[this, key, name, generation, changed = std::move(changed)](
				QJsonObject response) mutable {
			if (_peerNamePending.value(key, -1) == generation) {
				_peerNamePending.remove(key);
			}
			if (generation != _hookGeneration) {
				return;
			}
			auto result = name;
			if (response.value(QStringLiteral("ok")).toBool()) {
				const auto value = response.value(QStringLiteral("result"))
					.toObject().value(QStringLiteral("name"));
				if (value.isString()) {
					result = value.toString();
				}
			}
			_peerNameCache.insert(key, result);
			if (result != name && changed) {
				changed();
			}
	});
	if (!accepted && _peerNamePending.value(key, -1) == generation) {
		_peerNamePending.remove(key);
	}
	return name;
}

int Manager::displayMessageViews(
		int account,
		qint64 peerId,
		qint64 messageId,
		int views,
		std::function<void()> changed) {
	if (views < 0 || !active()
		|| !mayHaveHook(QStringLiteral("ui_transform"),
			QStringLiteral("message_views"))) {
		return views;
	}
	const auto key = QString::number(account) + QLatin1Char('\n')
		+ QString::number(peerId) + QLatin1Char('\n')
		+ QString::number(messageId) + QLatin1Char('\n')
		+ QString::number(views);
	if (_messageViewsCache.contains(key)) {
		return _messageViewsCache.value(key);
	} else if (_messageViewsPending.contains(key)) {
		return views;
	}
	const auto generation = _hookGeneration;
	_messageViewsPending.insert(key, generation);
	const auto accepted = pluginHook(QStringLiteral("ui_transform"),
		QStringLiteral("message_views"), account,
		QJsonObject{
			{QStringLiteral("peer_id"), double(peerId)},
			{QStringLiteral("message_id"), double(messageId)},
			{QStringLiteral("views"), views},
		}, QJsonValue(),
		[this, key, views, generation, changed = std::move(changed)](
				QJsonObject response) mutable {
			if (_messageViewsPending.value(key, -1) == generation) {
				_messageViewsPending.remove(key);
			}
			if (generation != _hookGeneration) {
				return;
			}
			auto result = views;
			if (response.value(QStringLiteral("ok")).toBool()) {
				const auto value = response.value(QStringLiteral("result"))
					.toObject().value(QStringLiteral("views"));
				if (value.isDouble()) {
					result = value.toInt(views);
				}
			}
			_messageViewsCache.insert(key, result);
			if (result != views && changed) {
				changed();
			}
	});
	if (!accepted && _messageViewsPending.value(key, -1) == generation) {
		_messageViewsPending.remove(key);
	}
	return views;
}

QString Manager::displayUserStatus(
		int account,
		qint64 peerId,
		const QString &status,
		std::function<void()> changed) {
	if (status.isEmpty() || !active()
		|| !mayHaveHook(QStringLiteral("ui_transform"),
			QStringLiteral("user_status"))) {
		return status;
	}
	const auto key = QString::number(account) + QLatin1Char('\n')
		+ QString::number(peerId) + QLatin1Char('\n') + status;
	if (_userStatusCache.contains(key)) {
		return _userStatusCache.value(key);
	} else if (_userStatusPending.contains(key)) {
		return status;
	}
	const auto generation = _hookGeneration;
	_userStatusPending.insert(key, generation);
	const auto accepted = pluginHook(QStringLiteral("ui_transform"),
		QStringLiteral("user_status"), account,
		QJsonObject{
			{QStringLiteral("peer_id"), double(peerId)},
			{QStringLiteral("status"), status},
		}, QJsonValue(),
		[this, key, status, generation, changed = std::move(changed)](
				QJsonObject response) mutable {
			if (_userStatusPending.value(key, -1) == generation) {
				_userStatusPending.remove(key);
			}
			if (generation != _hookGeneration) {
				return;
			}
			auto result = status;
			if (response.value(QStringLiteral("ok")).toBool()) {
				const auto value = response.value(QStringLiteral("result"))
					.toObject().value(QStringLiteral("status"));
				if (value.isString()) {
					result = value.toString();
				}
			}
			_userStatusCache.insert(key, result);
			if (result != status && changed) {
				changed();
			}
	});
	if (!accepted && _userStatusPending.value(key, -1) == generation) {
		_userStatusPending.remove(key);
	}
	return status;
}

QString Manager::displayShortNumber(
		int account,
		qint64 peerId,
		qint64 messageId,
		int number,
		const QString &formatted,
		std::function<void()> changed) {
	if (!active() || !mayHaveHook(QStringLiteral("ui_transform"),
			QStringLiteral("number_short"))) {
		return formatted;
	}
	const auto key = QString::number(account) + QLatin1Char('\n')
		+ QString::number(peerId) + QLatin1Char('\n')
		+ QString::number(messageId) + QLatin1Char('\n')
		+ QString::number(number) + QLatin1Char('\n') + formatted;
	if (_shortNumberCache.contains(key)) {
		return _shortNumberCache.value(key);
	} else if (_shortNumberPending.contains(key)) {
		return formatted;
	}
	const auto generation = _hookGeneration;
	_shortNumberPending.insert(key, generation);
	const auto accepted = pluginHook(QStringLiteral("ui_transform"),
		QStringLiteral("number_short"), account,
		QJsonObject{
			{QStringLiteral("peer_id"), double(peerId)},
			{QStringLiteral("message_id"), double(messageId)},
			{QStringLiteral("number"), number},
		}, QJsonValue(),
		[this, key, formatted, generation, changed = std::move(changed)](
				QJsonObject response) mutable {
			if (_shortNumberPending.value(key, -1) == generation) {
				_shortNumberPending.remove(key);
			}
			if (generation != _hookGeneration) {
				return;
			}
			auto result = formatted;
			if (response.value(QStringLiteral("ok")).toBool()) {
				const auto value = response.value(QStringLiteral("result"))
					.toObject().value(QStringLiteral("text"));
				if (value.isString() && value.toString().size() <= 256) {
					result = value.toString();
				}
			}
			_shortNumberCache.insert(key, result);
			if (result != formatted && changed) {
				changed();
			}
	});
	if (!accepted && _shortNumberPending.value(key, -1) == generation) {
		_shortNumberPending.remove(key);
	}
	return formatted;
}

bool Manager::displayProfileAction(
		int account,
		int actionKey,
		std::function<void()> changed) {
	if (actionKey < 0 || !active() || !mayHaveHook(
			QStringLiteral("ui_transform"), QStringLiteral("profile_action"))) {
		return true;
	}
	const auto key = QString::number(account) + QLatin1Char('\n')
		+ QString::number(actionKey);
	if (changed) {
		_profileActionRefresh.insert(key, changed);
	}
	if (_profileActionCache.contains(key)) {
		return _profileActionCache.value(key);
	} else if (_profileActionPending.contains(key)) {
		return true;
	}
	const auto generation = _hookGeneration;
	_profileActionPending.insert(key);
	const auto accepted = pluginHook(QStringLiteral("ui_transform"),
		QStringLiteral("profile_action"), account,
		QJsonObject{{QStringLiteral("key"), actionKey}}, QJsonValue(),
		[this, key, generation, changed = std::move(changed)](
				QJsonObject response) mutable {
			_profileActionPending.remove(key);
			if (generation != _hookGeneration) {
				return;
			}
			auto visible = true;
			if (response.value(QStringLiteral("ok")).toBool()) {
				const auto value = response.value(QStringLiteral("result"))
					.toObject().value(QStringLiteral("visible"));
				if (value.isBool()) {
					visible = value.toBool();
				}
			}
			_profileActionCache.insert(key, visible);
			if (changed) {
				changed();
			}
	});
	if (!accepted) {
		_profileActionPending.remove(key);
	}
	return true;
}

bool Manager::displayProfileTab(
		int account,
		const QString &tab,
		std::function<void(bool)> changed) {
	if ((tab != u"stories"_q && tab != u"gifts"_q) || !active()
		|| !mayHaveHook(QStringLiteral("ui_transform"),
			QStringLiteral("profile_tab"))) {
		return true;
	}
	const auto key = QString::number(account) + QLatin1Char('\n') + tab;
	if (changed) {
		_profileTabRefresh.insert(key, [this, account, tab, changed] {
			displayProfileTab(account, tab, changed);
		});
	}
	if (_profileTabCache.contains(key)) {
		return _profileTabCache.value(key);
	} else if (_profileTabPending.contains(key)) {
		return true;
	}
	const auto generation = _hookGeneration;
	_profileTabPending.insert(key);
	const auto accepted = pluginHook(QStringLiteral("ui_transform"),
		QStringLiteral("profile_tab"), account,
		QJsonObject{{QStringLiteral("tab"), tab}}, QJsonValue(),
		[this, key, generation, changed = std::move(changed)](
				QJsonObject response) mutable {
			_profileTabPending.remove(key);
			if (generation != _hookGeneration) {
				return;
			}
			auto visible = true;
			if (response.value(QStringLiteral("ok")).toBool()) {
				const auto value = response.value(QStringLiteral("result"))
					.toObject().value(QStringLiteral("visible"));
				if (value.isBool()) {
					visible = value.toBool();
				}
			}
			_profileTabCache.insert(key, visible);
			if (changed) {
				changed(visible);
			}
	});
	if (!accepted) {
		_profileTabPending.remove(key);
	}
	return true;
}

bool Manager::displayComposeGiftButton(
		int account,
		const QString &surface,
		const QString &owner,
		std::function<void()> changed) {
	if (surface.isEmpty() || owner.isEmpty() || !active()
		|| !mayHaveHook(QStringLiteral("ui_transform"),
			QStringLiteral("compose_gift"))) {
		return true;
	}
	const auto key = QString::number(account) + QLatin1Char('\n')
		+ surface + QLatin1Char('\n') + owner;
	if (changed) {
		_composeGiftRefresh.insert(key, [this, account, surface, owner, changed] {
			displayComposeGiftButton(account, surface, owner, changed);
		});
	}
	if (_composeGiftCache.contains(key)) {
		return _composeGiftCache.value(key);
	} else if (_composeGiftPending.contains(key)) {
		return true;
	}
	_composeGiftPending.insert(key);
	const auto generation = _hookGeneration;
	const auto accepted = pluginHook(QStringLiteral("ui_transform"),
		QStringLiteral("compose_gift"), account,
		QJsonObject{{QStringLiteral("surface"), surface}}, QJsonValue(),
		[this, key, generation, changed = std::move(changed)](
				QJsonObject response) mutable {
			_composeGiftPending.remove(key);
			if (generation != _hookGeneration) {
				return;
			}
			auto visible = true;
			if (response.value(QStringLiteral("ok")).toBool()) {
				const auto value = response.value(QStringLiteral("result"))
					.toObject().value(QStringLiteral("visible"));
				if (value.isBool()) {
					visible = value.toBool();
				}
			}
			_composeGiftCache.insert(key, visible);
			if (changed) {
				changed();
			}
	});
	if (!accepted) {
		_composeGiftPending.remove(key);
	}
	return true;
}

bool Manager::appEvent(const QString &event, Callback callback) {
	return _worker.request({{"op", "app_event"}, {"event", event}},
		[this, callback = std::move(callback)](QJsonObject response) mutable {
			invalidateHookCache();
			callback(std::move(response));
		}, 5000);
}

bool Manager::setSelectedAccount(int account, Callback callback) {
	return _worker.request({{"op", "set_selected_account"}, {"account", account}},
		std::move(callback), 5000);
}

bool Manager::notificationEvent(const QString &name, int account,
		QJsonArray args, bool global, Callback callback) {
	return _worker.request({{"op", "notification_event"}, {"name", name},
		{"account", account}, {"args", std::move(args)}, {"global", global}},
		std::move(callback), 5000);
}

bool Manager::connectionStateChanged(int account, int state, Callback callback) {
	return _worker.request({{"op", "connection_state_changed"},
		{"account", account}, {"state", state}},
		std::move(callback), 5000);
}

bool Manager::accountContextChanged(int account, QJsonObject context,
		Callback callback) {
	return _worker.request({{"op", "set_account_context"},
		{"account", account}, {"context", std::move(context)}},
		std::move(callback), 5000);
}

bool Manager::chatTransition(int account, QJsonObject context,
		Callback callback) {
	return _worker.request({{"op", "chat_transition"},
		{"account", account}, {"context", std::move(context)}},
		std::move(callback), 5000);
}

bool Manager::mediaPlaybackContextChanged(int account, QJsonObject context,
		Callback callback) {
	return _worker.request({{"op", "set_media_playback_context"},
		{"account", account}, {"context", std::move(context)}},
		std::move(callback), 5000);
}

void Manager::stop() {
	invalidateHookCache();
	_hasIntentHandlers = false;
	_worker.stop();
}

} // namespace Ayu::Plugins
