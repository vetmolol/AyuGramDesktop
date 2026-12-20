#pragma once

#include "ayu/plugins/plugin_worker.h"

#include <QtCore/QHash>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonObject>
#include <QtCore/QJsonValue>
#include <QtCore/QList>
#include <QtCore/QSet>
#include <QtCore/QStringList>

namespace Ayu::Plugins {

// Owns the worker and exposes the operations needed by the settings screen.
class Manager final : public QObject {
public:
	using Callback = Worker::Callback;
	explicit Manager(QObject *parent = nullptr);

	bool start(const QString &python, const QString &workerScript, const QString &registryPath);
	[[nodiscard]] bool active() const;
	[[nodiscard]] bool mayHaveHook(const QString &kind,
		const QString &eventName) const;
	bool inspect(const QString &filePath, Callback callback);
	bool registerPlugin(const QString &filePath, Callback callback);
	bool updatePlugin(const QString &filePath, Callback callback);
	bool enable(const QString &id, Callback callback);
	bool disable(const QString &id, Callback callback);
	bool list(Callback callback);
	bool restore(Callback callback);
	bool settings(const QString &id, Callback callback);
	bool dispatchBackPressed(const QString &id, Callback callback);
	bool settingsSubFragment(const QString &id, QList<int> path,
		Callback callback);
	bool setSetting(const QString &id, const QString &key, QJsonValue value,
		Callback callback, QList<int> settingsPath = {});
	bool invokeSettingAction(const QString &id, int rowIndex, bool longPress,
		Callback callback, QList<int> settingsPath = {});
	bool invokeCustomSettingViewAction(const QString &id, int rowIndex,
		QList<int> viewPath, const QString &action, QJsonValue value,
		Callback callback, QList<int> settingsPath = {});
	bool pillStack(Callback callback);
	bool setPillLayout(QJsonArray active, QJsonArray hidden, Callback callback);
	bool invokePill(int pillId, const QString &action, Callback callback);
	QWidget *buildPillView(const QJsonObject &spec, int pillId, QWidget *parent);
	bool sendMessage(int account, QJsonObject peerContext,
		const QString &text, Callback callback);
	bool prepareMediaPaths(int account, const QStringList &paths,
		const QString &method, Callback callback);
	bool openBrowserUrl(const QString &url, Callback callback);
	bool menuItems(const QString &menuType, Callback callback,
		QJsonObject context = {});
	bool invokeMenuItem(const QString &pluginId, const QString &itemId,
		QJsonObject context, bool longPress, Callback callback);
	bool openFile(const QString &path, const QString &place,
		QJsonObject context, Callback callback);
	[[nodiscard]] bool hasIntentHandlers() const;
	bool dispatchIntent(const QString &url, Callback callback);
	bool pluginHook(const QString &kind, const QString &eventName, int account,
		QJsonValue payload, QJsonValue error, Callback callback);
	bool appEvent(const QString &event, Callback callback);
	bool setSelectedAccount(int account, Callback callback);
	bool notificationEvent(const QString &name, int account,
		QJsonArray args, bool global, Callback callback);
	bool connectionStateChanged(int account, int state, Callback callback);
	bool accountContextChanged(int account, QJsonObject context, Callback callback);
	bool chatTransition(int account, QJsonObject context, Callback callback);
	bool mediaPlaybackContextChanged(int account, QJsonObject context, Callback callback);
	QString displayPeerName(int account, qint64 peerId, const QString &name,
		std::function<void()> changed);
	int displayMessageViews(int account, qint64 peerId, qint64 messageId,
		int views, std::function<void()> changed);
	QString displayUserStatus(int account, qint64 peerId,
		const QString &status, std::function<void()> changed);
	QString displayShortNumber(int account, qint64 peerId, qint64 messageId,
		int number, const QString &formatted, std::function<void()> changed);
	bool displayProfileAction(int account, int actionKey,
		std::function<void()> changed);
	bool displayProfileTab(int account, const QString &tab,
		std::function<void(bool)> changed);
	bool displayComposeGiftButton(int account, const QString &surface,
		const QString &owner, std::function<void()> changed);
	void stop();

private:
	void invalidateHookCache(bool refreshProfileActions = false);
	void refreshIntentHandlerState();

	Worker _worker;
	QSet<QString> _knownUnobservedEvents;
	QHash<QString, QString> _peerNameCache;
	QHash<QString, int> _peerNamePending;
	QHash<QString, int> _messageViewsCache;
	QHash<QString, int> _messageViewsPending;
	QHash<QString, QString> _userStatusCache;
	QHash<QString, int> _userStatusPending;
	QHash<QString, QString> _shortNumberCache;
	QHash<QString, int> _shortNumberPending;
	QHash<QString, bool> _profileActionCache;
	QSet<QString> _profileActionPending;
	QHash<QString, std::function<void()>> _profileActionRefresh;
	QHash<QString, bool> _profileTabCache;
	QSet<QString> _profileTabPending;
	QHash<QString, std::function<void()>> _profileTabRefresh;
	QHash<QString, bool> _composeGiftCache;
	QSet<QString> _composeGiftPending;
	QHash<QString, std::function<void()>> _composeGiftRefresh;
	int _hookGeneration = 0;
	bool _hasIntentHandlers = false;
};

} // namespace Ayu::Plugins
