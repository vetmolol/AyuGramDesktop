#pragma once

#include <QtCore/QString>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonObject>

#include <functional>

class PeerData;
class HistoryItem;
class QObject;
class QWidget;
namespace Main {
class Session;
} // namespace Main

namespace Window {
class Controller;
} // namespace Window

namespace Ui {
struct PreparedList;
}

namespace Ayu::Plugins {

class Manager;

enum class MediaHookDispatch {
	NotApplicable,
	Queued,
	Failed,
};
using PreparedMediaCallback = std::function<void(
	bool,
	::Ui::PreparedList&&)>;

// Returns an existing manager, creating one owned by the application if needed.
Manager *Instance();
// Build the account-scoped peer and cached contacts snapshot for send hooks.
QJsonObject BuildPeerContext(Main::Session &session, PeerData *peer);
// Build and publish cached account data for controllers outside chat hooks.
QJsonObject BuildAccountContext(Main::Session &session);
// Build context for plugin actions invoked from the active desktop window.
QJsonObject BuildActivePeerContext();
void UpdateAccountContext(Main::Session &session);
void DispatchActiveChatTransition(Window::Controller *window);
void ClearAccountContext(int account);
// Starts the process if needed. `started` tells the caller to request restore.
bool EnsureStarted(const QString &workingDirectory, bool *started = nullptr);
// Set the active Telegram account index exposed to compatibility plugins.
void SetSelectedAccount(int account);
// Broadcast the Telegram global active-account notification after a real switch.
void NotifySelectedAccountChanged(int account);
// Dispatch an account-scoped exteraGram NotificationCenter event.
void DispatchNotificationEvent(const QString &name, int account,
	QJsonArray args);
// Dispatch an edited message with the Android-compatible message vector shape.
void DispatchMessageEdited(Main::Session *session, HistoryItem *item);
// Update the worker's account-bound connection state and notify observers.
void DispatchConnectionState(int account, int state);
// Restores existing enabled plugins at app startup without creating a registry.
void RestoreAtStartup(const QString &workingDirectory);
// Notify the worker that AyuGram has finished restoring plugins at startup.
void NotifyAppStart();
// True if a configured plugin should handle outgoing messages. Invalid
// registry data is treated as enabled to avoid silently bypassing plugins.
bool HasEnabledPlugins(const QString &workingDirectory);
MediaHookDispatch PrepareOutgoingMedia(
	const QString &workingDirectory,
	int account,
	::Ui::PreparedList &&list,
	int previewWidth,
	bool premium,
	PreparedMediaCallback callback);
[[nodiscard]] bool HooksActive();
[[nodiscard]] bool HookMayExist(const QString &kind,
	const QString &eventName);
QString DisplayPeerName(int account, qint64 peerId, const QString &name,
	std::function<void()> changed);
int DisplayMessageViews(int account, qint64 peerId, qint64 messageId,
	int views, std::function<void()> changed);
QString DisplayUserStatus(int account, qint64 peerId,
	const QString &status, std::function<void()> changed);
QString DisplayShortNumber(int account, qint64 peerId, qint64 messageId,
	int number, const QString &formatted, std::function<void()> changed);
// Let exteraGram-style profile action hooks filter matching Desktop buttons.
bool DisplayProfileAction(Main::Session &session, int actionKey,
	std::function<void()> changed);
bool DisplayProfileTab(Main::Session &session, const QString &tab,
	std::function<void(bool)> changed);
bool DisplayComposeGiftButton(Main::Session &session, const QString &surface,
	const QObject *owner, std::function<void()> changed);
// Deliver observational update hooks without blocking Telegram's update loop.
void DispatchHook(const QString &kind, int account, QString eventName,
	QJsonValue payload);
// Run exteraGram's outgoing text hook before a message enters the send pipeline.
bool DispatchOutgoingMessage(Main::Session &session, PeerData *peer,
	const QString &text,
	std::function<void(bool, QString, qint64)> callback);
bool QueryCommandSuggestions(Main::Session &session, const QString &text,
	std::function<void(QJsonObject)> callback);
[[nodiscard]] bool HasIntentHandlers();
bool DispatchIntent(const QString &url, std::function<void(QJsonObject)> callback);
bool QueryPillStack(std::function<void(QJsonObject)> callback);
bool SetPillLayout(QJsonArray active, QJsonArray hidden,
	std::function<void(QJsonObject)> callback);
bool InvokePill(int pillId, const QString &action,
	std::function<void(QJsonObject)> callback);
QWidget *CreatePillView(const QJsonObject &spec, int pillId, QWidget *parent);
void ObservePillStackUpdates(QObject *lifetime, std::function<void()> callback);
void NotifyPillStackUpdated();
bool QueryPillStack(std::function<void(QJsonObject)> callback);
bool SetPillLayout(QJsonArray active, QJsonArray hidden,
	std::function<void(QJsonObject)> callback);
bool InvokePill(int pillId, const QString &action,
	std::function<void(QJsonObject)> callback);

} // namespace Ayu::Plugins
