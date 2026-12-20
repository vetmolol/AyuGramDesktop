#include "ayu/plugins/plugin_service.h"

#include "ayu/plugins/plugin_manager.h"
#include "api/api_text_entities.h"
#include "core/application.h"
#include "core/core_settings_proxy.h"
#include "base/unixtime.h"
#include "data/data_channel.h"
#include "data/data_peer_id.h"
#include "data/data_chat.h"
#include "data/data_chat_participant_status.h"
#include "data/data_auto_download.h"
#include "data/data_emoji_statuses.h"
#include "data/data_forum_topic.h"
#include "data/data_histories.h"
#include "data/data_media_types.h"
#include "data/data_photo.h"
#include "data/data_document.h"
#include "data/data_session.h"
#include "data/data_user.h"
#include "data/data_msg_id.h"
#include "dialogs/dialogs_row.h"
#include "history/history.h"
#include "history/history_item_components.h"
#include "apiwrap.h"
#include "main/main_session.h"
#include "main/main_session_settings.h"
#include "main/main_account.h"
#include "main/main_domain.h"
#include "media/audio/media_audio.h"
#include "media/player/media_player_instance.h"
#include "storage/storage_media_prepare.h"
#include "ui/chat/attach/attach_prepare.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"

#include <QtCore/QBuffer>
#include <QtCore/QCoreApplication>
#include <QtCore/QDebug>
#include <QtCore/QDir>
#include <QtCore/QFileInfo>
#include <QtCore/QFile>
#include <QtCore/QHash>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QMimeDatabase>
#include <QtCore/QPointer>
#include <QtCore/QMap>
#include <QtCore/QProcess>
#include <QtCore/QSettings>
#include <QtCore/QSet>
#include <QtCore/QTimer>
#include <QtCore/QStandardPaths>
#include <QtCore/QTemporaryFile>
#include <QtGui/QGuiApplication>

#include "rpl/producer.h"

#include <memory>
#include <cmath>
#include <utility>
#include <vector>

namespace Ayu::Plugins {
namespace {

QString RegistryPath(const QString &workingDirectory) {
	return QDir(workingDirectory).filePath(QStringLiteral("tdata/ayu/plugins/registry.json"));
}

bool &LifecycleStarted() {
	static auto started = false;
	return started;
}

bool &LifecycleActive() {
	static auto active = false;
	return active;
}

bool &LifecycleTracked() {
	static auto tracked = false;
	return tracked;
}

rpl::lifetime &MediaPlaybackLifetime() {
	static auto lifetime = rpl::lifetime();
	return lifetime;
}

bool &MediaPlaybackObserved() {
	static auto observed = false;
	return observed;
}

bool &MediaPlaybackUpdateQueued() {
	static auto queued = false;
	return queued;
}

int &SelectedAccount() {
	static auto account = -1;
	return account;
}

int &LastNotifiedAccount() {
	static auto account = -1;
	return account;
}

struct PillStackObserver {
	QPointer<QObject> lifetime;
	std::function<void()> callback;
};

std::vector<PillStackObserver> &PillStackObservers() {
	static auto observers = std::vector<PillStackObserver>();
	return observers;
}

QMap<int, int> &ConnectionStates() {
	static auto states = QMap<int, int>();
	return states;
}

QSet<Main::Session*> &ObservedMessageSessions() {
	static auto sessions = QSet<Main::Session*>();
	return sessions;
}

QSet<Main::Session*> &ObservedContactSessions() {
	static auto sessions = QSet<Main::Session*>();
	return sessions;
}

QSet<Main::Session*> &ObservedMessageIdSessions() {
	static auto sessions = QSet<Main::Session*>();
	return sessions;
}

QSet<Main::Session*> &ObservedDialogListSessions() {
	static auto sessions = QSet<Main::Session*>();
	return sessions;
}

QHash<Main::Session*, QSet<int>> &FailedMessageIds() {
	static auto ids = QHash<Main::Session*, QSet<int>>();
	return ids;
}

qint64 PluginDialogId(PeerId peer) {
	if (peerIsUser(peer)) return qint64(peerToUser(peer).bare);
	if (peerIsChat(peer)) return -qint64(peerToChat(peer).bare);
	return -qint64(peerToChannel(peer).bare);
}

QString PluginPeerKind(PeerId peer) {
	if (peerIsUser(peer)) return QStringLiteral("user");
	if (peerIsChat(peer)) return QStringLiteral("chat");
	return QStringLiteral("channel");
}

QJsonObject PluginMediaData(const Data::Media *media) {
	if (!media) return {};
	if (const auto photo = media->photo()) {
		auto result = QJsonObject { { QStringLiteral("kind"), QStringLiteral("photo") } };
		photo->mtpInput().match([&](const MTPDinputPhoto &input) {
			result.insert(QStringLiteral("photo"), QJsonObject {
				{QStringLiteral("id"), qint64(input.vid().v)},
				{QStringLiteral("access_hash"), QString::number(input.vaccess_hash().v)},
				{QStringLiteral("file_reference"), QString::fromLatin1(input.vfile_reference().v.toBase64())},
			});
		}, [](const auto &) {
		});
		return result;
	}
	if (const auto document = media->document()) {
		auto result = QJsonObject { { QStringLiteral("kind"), QStringLiteral("document") } };
		document->mtpInput().match([&](const MTPDinputDocument &input) {
			result.insert(QStringLiteral("document"), QJsonObject {
				{QStringLiteral("id"), qint64(input.vid().v)},
				{QStringLiteral("access_hash"), QString::number(input.vaccess_hash().v)},
				{QStringLiteral("file_reference"), QString::fromLatin1(input.vfile_reference().v.toBase64())},
				{QStringLiteral("file_name"), document->filename()},
				{QStringLiteral("mime_type"), document->mimeString()},
				{QStringLiteral("is_sticker"), document->type == StickerDocument},
				{QStringLiteral("is_animation"), document->isAnimation()},
				{QStringLiteral("is_voice"), document->isVoiceMessage()},
				{QStringLiteral("is_round_video"), document->type == RoundVideoDocument},
				{QStringLiteral("is_music"), document->isSong() || document->isAudioFile()},
			});
		}, [](const auto &) {
		});
		return result;
	}
	return { { QStringLiteral("kind"), QStringLiteral("other") } };
}

template <typename Entity>
QJsonObject PluginTextEntity(
		const QString &type,
		const Entity &entity) {
	return {
		{QStringLiteral("type"), type},
		{QStringLiteral("offset"), entity.voffset().v},
		{QStringLiteral("length"), entity.vlength().v},
	};
}

QJsonArray PluginTextEntities(HistoryItem *item) {
	const auto original = item->originalText();
	const auto mtp = Api::EntitiesToMTP(
		&item->history()->session(), original.entities);
	auto result = QJsonArray();
	for (const auto &entity : mtp.v) {
		const auto json = entity.match(
			[](const MTPDmessageEntityBold &data) {
				return PluginTextEntity(QStringLiteral("bold"), data);
			}, [](const MTPDmessageEntityItalic &data) {
				return PluginTextEntity(QStringLiteral("italic"), data);
			}, [](const MTPDmessageEntityUnderline &data) {
				return PluginTextEntity(QStringLiteral("underline"), data);
			}, [](const MTPDmessageEntityStrike &data) {
				return PluginTextEntity(QStringLiteral("strike"), data);
			}, [](const MTPDmessageEntityCode &data) {
				return PluginTextEntity(QStringLiteral("code"), data);
			}, [](const MTPDmessageEntityPre &data) {
				auto result = PluginTextEntity(QStringLiteral("pre"), data);
				result.insert(QStringLiteral("language"), QString::fromUtf8(data.vlanguage().v));
				return result;
			}, [](const MTPDmessageEntitySpoiler &data) {
				return PluginTextEntity(QStringLiteral("spoiler"), data);
			}, [](const MTPDmessageEntityBlockquote &data) {
				auto result = PluginTextEntity(QStringLiteral("blockquote"), data);
				result.insert(QStringLiteral("collapsed"), data.is_collapsed());
				return result;
			}, [](const MTPDmessageEntityTextUrl &data) {
				auto result = PluginTextEntity(QStringLiteral("text_link"), data);
				result.insert(QStringLiteral("url"), QString::fromUtf8(data.vurl().v));
				return result;
			}, [text = original.text](const MTPDmessageEntityUrl &data) {
				auto result = PluginTextEntity(QStringLiteral("text_link"), data);
				result.insert(QStringLiteral("url"), text.mid(
					data.voffset().v,
					data.vlength().v));
				return result;
			}, [](const MTPDmessageEntityCustomEmoji &data) {
				auto result = PluginTextEntity(QStringLiteral("custom_emoji"), data);
				result.insert(QStringLiteral("document_id"), qint64(data.vdocument_id().v));
				return result;
			}, [](const auto &) {
				return QJsonObject();
			});
		if (!json.isEmpty()) result.push_back(json);
	}
	return result;
}

QJsonValue PluginForwardedData(not_null<HistoryItem*> item) {
	const auto forwarded = item->Get<HistoryMessageForwarded>();
	if (!forwarded) return QJsonValue(QJsonValue::Null);
	auto result = QJsonObject {
		{QStringLiteral("date"), qint64(forwarded->originalDate)},
		{QStringLiteral("channel_post"), qint64(forwarded->savedFromMsgId.bare)},
		{QStringLiteral("from_name"), forwarded->originalPostAuthor},
	};
	if (const auto sender = forwarded->originalSender) {
		result.insert(QStringLiteral("from_id"), PluginDialogId(sender->id));
		result.insert(QStringLiteral("from_kind"), PluginPeerKind(sender->id));
	}
	if (const auto hidden = item->originalHiddenSenderInfo();
			hidden && result.value(QStringLiteral("from_name")).toString().isEmpty()) {
		result.insert(QStringLiteral("from_name"), hidden->name);
	}
	if (const auto source = forwarded->savedFromPeer) {
		result.insert(QStringLiteral("saved_from_peer"), PluginDialogId(source->id));
		result.insert(QStringLiteral("saved_from_kind"), PluginPeerKind(source->id));
	}
	return result;
}

QJsonObject MessageEventData(not_null<HistoryItem*> item, bool includeReply = true);

QJsonObject MessageEventData(not_null<HistoryItem*> item, bool includeReply) {
	const auto id = item->fullId();
	const auto peer = item->history()->peer->id;
	const auto sender = item->from()->id;
	const auto dialogId = PluginDialogId(peer);
	const auto media = item->media();
	const auto mediaData = PluginMediaData(media);
	auto result = QJsonObject {
		{QStringLiteral("id"), qint64(id.msg.bare)},
		{QStringLiteral("dialog_id"), dialogId},
		{QStringLiteral("peer_id"), dialogId},
		{QStringLiteral("from_id"), PluginDialogId(sender)},
		{QStringLiteral("peer_kind"), PluginPeerKind(peer)},
		{QStringLiteral("from_kind"), PluginPeerKind(sender)},
		{QStringLiteral("date"), qint64(item->date())},
		{QStringLiteral("text"), item->originalText().text},
		{QStringLiteral("entities"), PluginTextEntities(item)},
		{QStringLiteral("out"), item->out()},
		{QStringLiteral("service"), item->isService()},
		{QStringLiteral("has_media"), media != nullptr},
		{QStringLiteral("media"), mediaData},
		{QStringLiteral("grouped_id"), qint64(item->groupId().value)},
		{QStringLiteral("reply_to_msg_id"), qint64(item->replyToId().bare)},
		{QStringLiteral("reply_to_top_id"), qint64(item->replyToTop().bare)},
		{QStringLiteral("topic_id"), qint64(item->topicRootId().bare)},
		{QStringLiteral("fwd_from"), PluginForwardedData(item)},
	};
	if (includeReply) {
		const auto replyId = item->replyToFullId();
		if (replyId) {
			if (const auto reply = item->history()->owner().message(replyId)) {
				result.insert(QStringLiteral("reply_message"),
					MessageEventData(reply, false));
			}
		}
	}
	return result;
}

void ObserveNewMessages(Main::Session &session, int account) {
	if (ObservedMessageSessions().contains(&session)) return;
	ObservedMessageSessions().insert(&session);
	session.lifetime().add([raw = &session] {
		ObservedMessageSessions().remove(raw);
	});
	session.data().newItemAdded() | rpl::on_next([account](not_null<HistoryItem*> item) {
		// Android's didReceiveNewMessages also carries outgoing messages; plugins
		// use them for reply-driven actions such as the Auto Forwarder setup flow.
		const auto manager = Instance();
		if (!manager->active()) return;
		const auto data = MessageEventData(item);
		const auto dialogId = data.value(QStringLiteral("dialog_id"));
		const auto args = QJsonArray {
			dialogId,
			QJsonArray { data },
			false,
		};
		if (!manager->notificationEvent(QStringLiteral("didReceiveNewMessages"),
				account, args, false, [](QJsonObject response) {
				if (!response.value(QStringLiteral("ok")).toBool()) {
					qWarning() << "Could not dispatch new-message notification:"
						<< response.value(QStringLiteral("error")).toString();
				}
			})) {
			qWarning() << "Could not queue new-message notification" << account;
		}
	}, session.lifetime());
}

void ObserveContactsLoaded(Main::Session &session, int account) {
	if (ObservedContactSessions().contains(&session)) return;
	ObservedContactSessions().insert(&session);
	session.lifetime().add([raw = &session] {
		ObservedContactSessions().remove(raw);
	});
	session.data().contactsLoaded().changes(
	) | rpl::filter(rpl::mappers::_1) | rpl::on_next([account] {
		const auto manager = Instance();
		if (!manager->active()) return;
		if (!manager->notificationEvent(QStringLiteral("contactsDidLoad"),
				account, {}, false, [](QJsonObject response) {
				if (!response.value(QStringLiteral("ok")).toBool()) {
					qWarning() << "Could not dispatch contacts-loaded notification:"
						<< response.value(QStringLiteral("error")).toString();
				}
			})) {
			qWarning() << "Could not queue contacts-loaded notification" << account;
		}
	}, session.lifetime());
}

void ObserveDialogListChanges(Main::Session &session, int account) {
	if (ObservedDialogListSessions().contains(&session)) return;
	ObservedDialogListSessions().insert(&session);
	session.lifetime().add([raw = &session] {
		ObservedDialogListSessions().remove(raw);
	});
	session.data().chatsListChanges() | rpl::on_next([account](Data::Folder*) {
		const auto manager = Instance();
		if (!manager->active()) return;
		if (!manager->notificationEvent(QStringLiteral("dialogsNeedReload"),
				account, {}, false, [](QJsonObject response) {
				if (!response.value(QStringLiteral("ok")).toBool()) {
					qWarning() << "Could not dispatch dialogs-reload notification:"
						<< response.value(QStringLiteral("error")).toString();
				}
			})) {
			qWarning() << "Could not queue dialogs-reload notification" << account;
		}
	}, session.lifetime());
}

void ObserveMessageSendFailures(Main::Session &session, int account) {
	if (FailedMessageIds().contains(&session)) return;
	FailedMessageIds().insert(&session, {});
	session.lifetime().add([raw = &session] {
		FailedMessageIds().remove(raw);
	});
	session.data().itemDataChanges() | rpl::on_next(
		[account, &session](not_null<HistoryItem*> item) {
			if (!item->hasFailed()) return;
			const auto id = item->fullId().msg.bare;
			auto &failed = FailedMessageIds()[&session];
			if (failed.contains(id)) return;
			failed.insert(id);
			const auto manager = Instance();
			if (!manager->active()) return;
			if (!manager->notificationEvent(QStringLiteral("messageSendError"),
					account, QJsonArray { id }, false, [](QJsonObject response) {
					if (!response.value(QStringLiteral("ok")).toBool()) {
						qWarning() << "Could not dispatch message-send-error notification:"
							<< response.value(QStringLiteral("error")).toString();
					}
				})) {
				qWarning() << "Could not queue message-send-error notification"
					<< account;
			}
		}, session.lifetime());
}

void ObserveMessageIdChanges(Main::Session &session, int account) {
	if (ObservedMessageIdSessions().contains(&session)) return;
	ObservedMessageIdSessions().insert(&session);
	session.lifetime().add([raw = &session] {
		ObservedMessageIdSessions().remove(raw);
	});
	session.data().itemIdChanged() | rpl::on_next(
		[account, &session](const auto &change) {
			if (!IsClientMsgId(change.oldId)) return;
			const auto manager = Instance();
			if (!manager->active()) return;
			const auto item = session.data().message(change.newId);
			if (!item) return;
			const auto message = QJsonValue(
				MessageEventData(not_null<HistoryItem*>(item)));
			const auto dialogId = PluginDialogId(change.newId.peer);
			const auto groupedId = qint64(item->groupId().value);
			const auto scheduled = item->isScheduled();
			const auto args = QJsonArray {
				change.oldId.bare,
				change.newId.msg.bare,
				message,
				dialogId,
				groupedId,
				0,
				scheduled,
			};
			for (const auto &name : {
					QStringLiteral("messageReceivedByServer"),
					QStringLiteral("messageReceivedByServer2") }) {
				if (!manager->notificationEvent(name, account, args, false,
						[name, account](QJsonObject response) {
						if (!response.value(QStringLiteral("ok")).toBool()) {
							qWarning() << "Could not dispatch" << name
								<< "notification for account" << account << ":"
								<< response.value(QStringLiteral("error")).toString();
						}
						})) {
					qWarning() << "Could not queue" << name
						<< "notification for account" << account;
				}
			}
		}, session.lifetime());
}

void LogAppEventResult(const QString &event, const QJsonObject &response) {
	if (!response.value(QStringLiteral("ok")).toBool()) {
		qWarning() << "Plugin" << event << "event failed:"
			<< response.value(QStringLiteral("error")).toString();
		return;
	}
	const auto errors = response.value(QStringLiteral("result")).toObject();
	for (auto i = errors.begin(); i != errors.end(); ++i) {
		qWarning() << "Plugin" << i.key() << "failed during" << event
			<< ":" << i.value().toString();
	}
}

void DispatchAppEvent(const QString &event) {
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->appEvent(event, [event](QJsonObject response) {
		LogAppEventResult(event, response);
	})) {
		qWarning() << "Could not queue plugin" << event << "event";
	}
}

void TrackApplicationLifecycle() {
	if (LifecycleTracked()) return;
	const auto app = qobject_cast<QGuiApplication*>(QCoreApplication::instance());
	if (!app) {
		// Headless service tests have no foreground/background lifecycle.
		LifecycleActive() = true;
		return;
	}
	LifecycleActive() = (app->applicationState() == Qt::ApplicationActive);
	QObject::connect(app, &QGuiApplication::applicationStateChanged, app,
		[](Qt::ApplicationState state) {
			const auto active = (state == Qt::ApplicationActive);
			if (active == LifecycleActive()) return;
			LifecycleActive() = active;
			if (!LifecycleStarted()) return;
			DispatchAppEvent(active
				? QStringLiteral("resume")
				: QStringLiteral("pause"));
		});
	LifecycleTracked() = true;
}

QString ValidatedPython311(const QString &candidate) {
	auto executable = candidate.trimmed();
	if (executable.size() >= 2 && executable.startsWith(QLatin1Char('"'))
		&& executable.endsWith(QLatin1Char('"'))) {
		executable = executable.mid(1, executable.size() - 2);
	}
	if (executable.isEmpty() || !QFileInfo(executable).isFile()) return {};
#ifdef Q_OS_WIN
	const auto normalized = QDir::fromNativeSeparators(
		QFileInfo(executable).absoluteFilePath());
	if (normalized.contains(QStringLiteral("/WindowsApps/"), Qt::CaseInsensitive)) {
		return {};
	}
#endif
	auto process = QProcess();
	process.start(executable, { QStringLiteral("--version") });
	if (!process.waitForStarted(1000)) return {};
	if (!process.waitForFinished(3000)) {
		process.kill();
		process.waitForFinished(1000);
		return {};
	}
	const auto version = QString::fromUtf8(
		process.readAllStandardOutput() + process.readAllStandardError()).trimmed();
	return (process.exitStatus() == QProcess::NormalExit
		&& process.exitCode() == 0
		&& version.startsWith(QStringLiteral("Python 3.11.")))
		? executable
		: QString();
}

QString Python311() {
	const auto bundled = QCoreApplication::applicationDirPath()
		+ QStringLiteral("/modules/plugins/python/python.exe");
	if (const auto python = ValidatedPython311(bundled); !python.isEmpty()) {
		return python;
	}
#ifdef Q_OS_WIN
	if (const auto configured = qEnvironmentVariable("AYUGRAM_PYTHON311"); !configured.isEmpty()) {
		if (const auto python = ValidatedPython311(configured); !python.isEmpty()) {
			return python;
		}
	}
	for (const auto &root : {QStringLiteral("HKEY_CURRENT_USER"), QStringLiteral("HKEY_LOCAL_MACHINE")}) {
		QSettings registry(root + QStringLiteral("\\Software\\Python\\PythonCore\\3.11\\InstallPath"),
			QSettings::NativeFormat);
		const auto executable = registry.value(QStringLiteral("ExecutablePath")).toString();
		if (const auto python = ValidatedPython311(executable); !python.isEmpty()) {
			return python;
		}
		const auto path = registry.value(QStringLiteral(".")).toString();
		const auto candidate = QDir(path).filePath(QStringLiteral("python.exe"));
		if (const auto python = ValidatedPython311(candidate); !python.isEmpty()) {
			return python;
		}
	}
	for (const auto &name : { QStringLiteral("python3.11.exe"),
			QStringLiteral("python3.11"), QStringLiteral("python.exe") }) {
		if (const auto candidate = QStandardPaths::findExecutable(name);
				!candidate.isEmpty()) {
			if (const auto python = ValidatedPython311(candidate); !python.isEmpty()) {
				return python;
			}
		}
	}
#else
	const auto python = QStandardPaths::findExecutable(QStringLiteral("python3.11"));
	if (const auto validated = ValidatedPython311(python); !validated.isEmpty()) {
		return validated;
	}
#endif
	return {};
}

} // namespace

Manager *Instance() {
	static auto manager = QPointer<Manager>();
	if (!manager) manager = new Manager(QCoreApplication::instance());
	return manager;
}

void DispatchNotificationEvent(
		const QString &name,
		int account,
		QJsonArray args) {
	if (account < 0) return;
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->notificationEvent(name, account, std::move(args), false,
			[name, account](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Could not dispatch plugin notification" << name
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
		qWarning() << "Could not queue plugin notification" << name << account;
	}
}

void DispatchMessageEdited(Main::Session *session, HistoryItem *item) {
	if (!session || !item) return;
	const auto account = [&] {
		for (const auto &[index, candidate] : Core::App().domain().accounts()) {
			if (candidate && candidate->maybeSession() == session) return index;
		}
		return -1;
	}();
	if (account < 0) return;
	const auto peerId = item->history()->peer->id;
	DispatchNotificationEvent(
		QStringLiteral("replaceMessagesObjects"),
		account,
		QJsonArray {
			PluginDialogId(peerId),
			QJsonArray { MessageEventData(not_null<HistoryItem*>(item)) },
			false,
		});
}

void AddUserProfileContext(QJsonObject &result, const UserData *user) {
	const auto status = user->emojiStatusId();
	result.insert(QStringLiteral("color_id"), int(user->colorIndex()));
	result.insert(QStringLiteral("background_emoji_id"),
		QString::number(user->backgroundEmojiId()));
	result.insert(QStringLiteral("profile_color_id"),
		user->colorProfileIndex()
			? int(*user->colorProfileIndex())
			: -1);
	result.insert(QStringLiteral("profile_background_emoji_id"),
		QString::number(user->profileBackgroundEmojiId()));
	result.insert(QStringLiteral("emoji_status_document_id"),
		QString::number(status.documentId));
	result.insert(QStringLiteral("emoji_status_collectible_id"),
		QString::number(status.collectible ? status.collectible->id : 0));
	result.insert(QStringLiteral("emoji_status_pattern_document_id"),
		QString::number(status.collectible
			? status.collectible->patternDocumentId
			: 0));
}

QJsonObject BuildMediaPlaybackContext() {
	auto result = QJsonObject();
	const auto player = Media::Player::instance();
	const auto activeType = player->getActiveType();
	const auto playback = player->getState(activeType);
	if (!playback.id) return result;
	const auto contextId = playback.id.contextId();
	auto dialogId = qint64(0);
	if (contextId.peer.is<UserId>()) {
		dialogId = qint64(peerToUser(contextId.peer).bare);
	} else if (contextId.peer.is<ChatId>()) {
		dialogId = -qint64(peerToChat(contextId.peer).bare);
	} else if (contextId.peer.is<ChannelId>()) {
		dialogId = -qint64(peerToChannel(contextId.peer).bare);
	}
	result.insert(QStringLiteral("peer_id"), double(dialogId));
	result.insert(QStringLiteral("message_id"), double(contextId.msg.bare));
	result.insert(QStringLiteral("type"), int(playback.id.type()));
	result.insert(QStringLiteral("state"), int(playback.state));
	result.insert(QStringLiteral("playing"), player->isPlaying(activeType));
	result.insert(QStringLiteral("paused"), Media::Player::IsPaused(playback.state));
	result.insert(QStringLiteral("position_ms"), double(playback.position));
	result.insert(QStringLiteral("duration_ms"), double(playback.length));
	return result;
}

QJsonObject BuildPeerContext(Main::Session &session, PeerData *peer) {
	auto result = QJsonObject();
	const auto playback = BuildMediaPlaybackContext();
	if (!playback.isEmpty()) {
		result.insert(QStringLiteral("media_playback"), playback);
	}
	const auto &autoDownload = session.settings().autoDownload();
	const auto sources = QJsonArray{
		QJsonObject{
			{"photo", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::User,
				Data::AutoDownload::Type::Photo))},
			{"video", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::User,
				Data::AutoDownload::Type::AutoPlayVideo))},
			{"audio", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::User,
				Data::AutoDownload::Type::VoiceMessage))},
			{"document", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::User,
				Data::AutoDownload::Type::File))},
		},
		QJsonObject{
			{"photo", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::Group,
				Data::AutoDownload::Type::Photo))},
			{"video", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::Group,
				Data::AutoDownload::Type::AutoPlayVideo))},
			{"audio", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::Group,
				Data::AutoDownload::Type::VoiceMessage))},
			{"document", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::Group,
				Data::AutoDownload::Type::File))},
		},
		QJsonObject{
			{"photo", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::Channel,
				Data::AutoDownload::Type::Photo))},
			{"video", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::Channel,
				Data::AutoDownload::Type::AutoPlayVideo))},
			{"audio", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::Channel,
				Data::AutoDownload::Type::VoiceMessage))},
			{"document", qint64(autoDownload.bytesLimit(
				Data::AutoDownload::Source::Channel,
				Data::AutoDownload::Type::File))},
		},
	};
	result.insert(QStringLiteral("auto_download_settings"), sources);
	result.insert(QStringLiteral("auto_download_source"), peer
		? peer->isUser() ? int(Data::AutoDownload::Source::User)
		: peer->isChat() || peer->isMegagroup()
			? int(Data::AutoDownload::Source::Group)
			: int(Data::AutoDownload::Source::Channel)
		: int(Data::AutoDownload::Source::User));
	result.insert(QStringLiteral("auto_download_peer_override"), peer
		? int(autoDownload.peerOverride(peer->id))
		: int(Data::AutoDownload::Override::Default));
	result.insert(QStringLiteral("notification_settings"), QJsonObject{
		{"badgeNumberMuted", Core::App().settings().includeMutedCounter()},
		{"badgeNumberMessages", Core::App().settings().countUnreadMessages()},
	});
	if (peer) {
		auto dialogId = qint64(0);
		if (peer->isUser()) {
			const auto user = peer->asUser();
			dialogId = qint64(peerToUser(peer->id).bare);
			auto userContext = QJsonObject{
				{"id", double(peerToUser(peer->id).bare)},
				{"first_name", user->firstName},
				{"last_name", user->lastName},
				{"username", user->username()},
				{"bot", user->isBot()},
				{"about", user->about()},
				{"full_loaded", user->wasFullUpdated()},
				{"access_hash", QString::number(user->accessHash())},
			};
			AddUserProfileContext(userContext, user);
			result.insert(QStringLiteral("user"), userContext);
		} else if (const auto chat = peer->asChat()) {
			dialogId = -qint64(peerToChat(peer->id).bare);
			const auto rights = chat->adminRights();
			const auto chatContext = QJsonObject{
				{"id", double(peerToChat(peer->id).bare)},
				{"title", peer->name()},
				{"is_channel", false},
				{"participants_count", chat->count},
				{"about", chat->about()},
				{"full_loaded", chat->wasFullUpdated()},
				{"creator", chat->amCreator()},
				{"left", !chat->amIn()},
				{"has_admin_rights", chat->hasAdminRights()},
				{"can_change_info", chat->canEditInformation()},
				{"can_add_users", chat->canAddMembers()},
				{"can_add_admins", chat->canAddAdmins()},
				{"can_block_users", chat->canBanMembers()},
				{"can_delete_messages", chat->canDeleteMessages()},
				{"can_pin_messages", chat->canPinMessages()},
				{"can_create_topics", chat->canCreateTopics()},
				{"can_manage_topics", chat->canManageTopics()},
				{"can_manage_calls", (rights & ChatAdminRight::ManageCall) != 0},
				{"can_manage_tags", (rights & ChatAdminRight::ManageRanks) != 0},
				{"can_manage_linked_chats", (rights & ChatAdminRight::ManageLinkedPeers) != 0},
				{"should_send_anonymously", (rights & ChatAdminRight::Anonymous) != 0},
				{"can_add_bots", !chat->isMigrated()},
				{"can_manage_my_tag", chat->amCreator()
					|| !bool(peer->amRestricted(ChatRestriction::EditRank))},
			};
			result.insert(QStringLiteral("chat"), chatContext);
		} else if (const auto channel = peer->asChannel()) {
			dialogId = -qint64(peerToChannel(peer->id).bare);
			const auto rights = channel->adminRights();
			result.insert(QStringLiteral("chat"), QJsonObject{
				{"id", double(peerToChannel(peer->id).bare)},
				{"title", peer->name()},
				{"is_channel", true},
				{"participants_count", channel->membersCount()},
				{"about", channel->about()},
				{"full_loaded", channel->wasFullUpdated()},
				{"access_hash", QString::number(channel->accessHash())},
				{"megagroup", channel->isMegagroup()},
				{"gigagroup", channel->isGigagroup()},
				{"forum", channel->isForum()},
				{"monoforum", channel->isMonoforum()},
				{"creator", channel->amCreator()},
				{"left", !channel->amIn()},
				{"has_admin_rights", channel->hasAdminRights()},
				{"can_change_info", channel->canEditInformation()},
				{"can_add_users", channel->canAddMembers()},
				{"can_add_admins", channel->canAddAdmins()},
				{"can_block_users", channel->canBanMembers()},
				{"can_delete_messages", channel->canDeleteMessages()},
				{"can_post_messages", channel->canPostMessages()},
				{"can_pin_messages", channel->canPinMessages()},
				{"can_create_topics", channel->canCreateTopics()},
				{"can_manage_topics", channel->canManageTopics()},
				{"can_manage_calls", (rights & ChatAdminRight::ManageCall) != 0},
				{"can_manage_tags", (rights & ChatAdminRight::ManageRanks) != 0},
				{"can_manage_linked_chats", (rights & ChatAdminRight::ManageLinkedPeers) != 0},
				{"should_send_anonymously", (rights & ChatAdminRight::Anonymous) != 0},
				{"can_add_bots", channel->isMegagroup()
					&& (channel->canPostMessages() || channel->canAddAdmins()
						|| channel->amCreator())},
				{"can_manage_my_tag", channel->amCreator()
					|| !bool(peer->amRestricted(ChatRestriction::EditRank))},
			});
		}
		if (result.contains(QStringLiteral("chat"))) {
			auto chatContext = result.value(QStringLiteral("chat")).toObject();
			const auto canSend = [peer](ChatRestriction restriction) {
				return Data::CanSend(peer, restriction);
			};
			const auto canSendPhotos = canSend(ChatRestriction::SendPhotos);
			const auto canSendVideos = canSend(ChatRestriction::SendVideos);
			const auto canSendRound = canSend(ChatRestriction::SendVideoMessages);
			const auto canSendVoice = canSend(ChatRestriction::SendVoiceMessages);
			const auto canSendMusic = canSend(ChatRestriction::SendMusic);
			const auto canSendFiles = canSend(ChatRestriction::SendFiles);
			const auto canSendStickers = canSend(ChatRestriction::SendStickers);
			const auto canSendGifs = canSend(ChatRestriction::SendGifs);
			const auto canSendPolls = canSend(ChatRestriction::SendPolls);
			const auto permissions = QJsonObject{
				{"can_send_messages", canSend(ChatRestriction::SendOther)},
				{"can_send_photos", canSendPhotos},
				{"can_send_videos", canSendVideos},
				{"can_send_round_video", canSendRound},
				{"can_send_voice", canSendVoice},
				{"can_send_music", canSendMusic},
				{"can_send_documents", canSendFiles},
				{"can_send_stickers", canSendStickers},
				{"can_send_gifs", canSendGifs},
				{"can_send_polls", canSendPolls},
				{"can_send_embed_links", canSend(ChatRestriction::EmbedLinks)},
				{"can_send_media", canSendPhotos || canSendVideos
					|| canSendRound || canSendVoice || canSendMusic
					|| canSendFiles || canSendStickers || canSendGifs},
			};
			for (auto i = permissions.begin(); i != permissions.end(); ++i) {
				chatContext.insert(i.key(), i.value());
			}
			result.insert(QStringLiteral("chat"), chatContext);
		}
		result.insert(QStringLiteral("dialog_id"), double(dialogId));
		if (const auto history = session.data().histories().find(peer->id)) {
			auto dialog = QJsonObject{
				{QStringLiteral("id"), double(dialogId)},
				{QStringLiteral("peer_id"), double(dialogId)},
				{QStringLiteral("unread_count"), history->unreadCount()},
				{QStringLiteral("unread_mark"), history->unreadMark()},
			};
			if (const auto last = history->lastMessage()) {
				dialog.insert(QStringLiteral("top_message"),
					qint64(last->fullId().msg.bare));
				dialog.insert(QStringLiteral("last_message_date"),
					qint64(last->date()));
			}
			result.insert(QStringLiteral("dialog"), dialog);
		}
	}
	const auto self = session.user();
	result.insert(QStringLiteral("self_user_id"),
		double(peerToUser(self->id).bare));
	auto selfContext = QJsonObject{
		{"id", double(peerToUser(self->id).bare)},
		{"first_name", self->firstName},
		{"last_name", self->lastName},
		{"username", self->username()},
		{"bot", self->isBot()},
		{"about", self->about()},
		{"full_loaded", self->wasFullUpdated()},
		{"self", true},
		{"access_hash", QString::number(self->accessHash())},
	};
	AddUserProfileContext(selfContext, self);
	result.insert(QStringLiteral("self_user"), selfContext);
	return result;
}

QJsonObject BuildAccountContext(Main::Session &session) {
	auto result = BuildPeerContext(session, nullptr);
	result.insert(QStringLiteral("server_time"),
		double(base::unixtime::now()));
	const auto &proxySettings = Core::App().settings().proxy();
	const auto proxyObject = [](const MTP::ProxyData &proxy) {
		const auto type = [&] {
			switch (proxy.type) {
			case MTP::ProxyData::Type::Mtproto: return QStringLiteral("mtproto");
			case MTP::ProxyData::Type::Socks5: return QStringLiteral("socks5");
			case MTP::ProxyData::Type::Http: return QStringLiteral("http");
			case MTP::ProxyData::Type::Web: return QStringLiteral("web");
			case MTP::ProxyData::Type::None: return QStringLiteral("none");
			}
			return QStringLiteral("none");
		}();
		return QJsonObject{
			{"type", type},
			{"host", proxy.type == MTP::ProxyData::Type::Web
				? proxy.webAddress()
				: proxy.host},
			{"port", double(proxy.port)},
			{"user", proxy.user},
			{"password", proxy.password},
		};
	};
	auto proxyList = QJsonArray();
	for (const auto &proxy : proxySettings.list()) {
		proxyList.push_back(proxyObject(proxy));
	}
	result.insert(QStringLiteral("proxy_list"), proxyList);
	result.insert(QStringLiteral("selected_proxy"),
		proxyObject(proxySettings.selected()));
	result.insert(QStringLiteral("proxy_enabled"), proxySettings.isEnabled());
	result.insert(QStringLiteral("proxy_rotation_enabled"),
		proxySettings.proxyRotationEnabled());
	auto contacts = QJsonArray();
	auto contactUsers = QJsonArray();
	for (const auto &row : session.data().contactsList()->all()) {
		const auto history = row->history();
		const auto user = history ? history->peer->asUser() : nullptr;
		if (!user) continue;
		const auto userId = peerToUser(user->id).bare;
		contacts.push_back(QJsonObject{
			{"user_id", double(userId)},
			{"mutual", false},
		});
		auto contactContext = QJsonObject{
			{"id", double(userId)},
			{"first_name", user->firstName},
			{"last_name", user->lastName},
			{"username", user->username()},
			{"bot", user->isBot()},
			{"about", user->about()},
			{"full_loaded", user->wasFullUpdated()},
			{"contact", true},
			{"access_hash", QString::number(user->accessHash())},
		};
		AddUserProfileContext(contactContext, user);
		contactUsers.push_back(contactContext);
	}
	result.insert(QStringLiteral("contacts"), contacts);
	result.insert(QStringLiteral("contact_users"), contactUsers);
	result.insert(QStringLiteral("contacts_loaded"),
		session.data().contactsLoaded().current());
	result.insert(QStringLiteral("contacts_loading"),
		session.api().contactsLoading());
	return result;
}

QJsonObject BuildActivePeerContext() {
	const auto window = Core::App().activeWindow();
	const auto controller = window ? window->sessionController() : nullptr;
	if (!controller) return {};
	const auto active = controller->activeChatCurrent();
	const auto peer = active.peer();
	if (!peer) return {};
	auto result = BuildPeerContext(controller->session(), peer);
	for (const auto &entry : controller->session().account().domain().accounts()) {
		if (entry.account.get() == &controller->session().account()) {
			result.insert(QStringLiteral("account"), entry.index);
			break;
		}
	}
	if (const auto topic = active.topic()) {
		result.insert(QStringLiteral("topic_id"), qint64(topic->rootId().bare));
		result.insert(QStringLiteral("thread_id"), qint64(topic->rootId().bare));
		auto topicContext = QJsonObject{
			{QStringLiteral("id"), qint64(topic->rootId().bare)},
			{QStringLiteral("title"), topic->title()},
			{QStringLiteral("closed"), topic->closed()},
			{QStringLiteral("hidden"), topic->hidden()},
		};
		if (const auto start = controller->session().data().message(
				peer->id,
				topic->rootId())) {
			topicContext.insert(QStringLiteral("start_message"),
				MessageEventData(not_null<HistoryItem*>(start)));
		}
		result.insert(QStringLiteral("topic"), topicContext);
	}
	return result;
}

void UpdateAccountContext(Main::Session &session) {
	auto accountIndex = -1;
	for (const auto &entry : session.account().domain().accounts()) {
		if (entry.account.get() == &session.account()) {
			accountIndex = entry.index;
			break;
		}
	}
	if (accountIndex < 0) return;
	ObserveNewMessages(session, accountIndex);
	ObserveContactsLoaded(session, accountIndex);
	ObserveDialogListChanges(session, accountIndex);
	ObserveMessageSendFailures(session, accountIndex);
	ObserveMessageIdChanges(session, accountIndex);
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->accountContextChanged(accountIndex,
		BuildAccountContext(session), [](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Could not update plugin account context:"
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
		qWarning() << "Could not queue plugin account context" << accountIndex;
	}
}

void DispatchActiveChatTransition(Window::Controller *window) {
	if (!window || Core::App().activeWindow() != window) return;
	const auto manager = Instance();
	if (!manager->active()) return;
	auto context = BuildActivePeerContext();
	if (context.isEmpty()) {
		for (const auto &entry : Core::App().domain().accounts()) {
			if (entry.account.get() == &window->account()) {
				context = QJsonObject {
					{QStringLiteral("account"), entry.index},
					{QStringLiteral("dialog_id"), 0},
				};
				break;
			}
		}
	}
	const auto account = context.value(QStringLiteral("account")).toInt(-1);
	if (account < 0) return;
	if (!manager->chatTransition(account, std::move(context),
			[](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Could not dispatch plugin chat transition:"
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
		qWarning() << "Could not queue plugin chat transition" << account;
	}
}

void TrackMediaPlaybackContext() {
	if (MediaPlaybackObserved()) return;
	MediaPlaybackObserved() = true;
	Media::Player::instance()->updatedNotifier() | rpl::on_next(
		[](const Media::Player::TrackState &) {
			if (MediaPlaybackUpdateQueued()) return;
			MediaPlaybackUpdateQueued() = true;
			QTimer::singleShot(250, QCoreApplication::instance(), [] {
				MediaPlaybackUpdateQueued() = false;
				const auto manager = Instance();
				if (!manager->active()) return;
				const auto playback = BuildMediaPlaybackContext();
				for (const auto &entry : Core::App().domain().accounts()) {
					if (!entry.account->sessionExists()) continue;
					if (!manager->mediaPlaybackContextChanged(
							entry.index, playback, [](QJsonObject response) {
								if (!response.value(QStringLiteral("ok")).toBool()) {
									qWarning() << "Could not update plugin playback context:"
										<< response.value(QStringLiteral("error")).toString();
								}
							})) {
						qWarning() << "Could not queue plugin playback context"
							<< entry.index;
					}
				}
			});
		}, MediaPlaybackLifetime());
}

void ClearAccountContext(int account) {
	if (account < 0) return;
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->accountContextChanged(account, {}, [](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Could not clear plugin account context:"
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
		qWarning() << "Could not queue plugin account context clear" << account;
	}
}

bool EnsureStarted(const QString &workingDirectory, bool *started) {
	if (started) *started = false;
	TrackApplicationLifecycle();
	TrackMediaPlaybackContext();
	const auto manager = Instance();
	if (!manager->active()) {
		const auto python = Python311();
		const auto script = QCoreApplication::applicationDirPath()
			+ QStringLiteral("/modules/plugins/compat/worker.py");
		if (python.isEmpty()) {
			qWarning() << "Could not start plugin service: Python 3.11 was not found."
				" Install Python 3.11 or set AYUGRAM_PYTHON311 to its executable.";
			return false;
		}
		if (!manager->start(python, script, RegistryPath(workingDirectory))) {
			qWarning() << "Could not start plugin service with Python 3.11 at" << python;
			return false;
		}
		if (started) *started = true;
		if (SelectedAccount() >= 0
			&& !manager->setSelectedAccount(SelectedAccount(), [](QJsonObject response) {
				if (!response.value(QStringLiteral("ok")).toBool()) {
					qWarning() << "Could not set plugin account:"
						<< response.value(QStringLiteral("error")).toString();
				}
			})) {
			qWarning() << "Could not queue selected plugin account";
		}
		for (auto i = ConnectionStates().cbegin(); i != ConnectionStates().cend(); ++i) {
			if (!manager->connectionStateChanged(i.key(), i.value(), [](QJsonObject response) {
				if (!response.value(QStringLiteral("ok")).toBool()) {
					qWarning() << "Could not restore plugin connection state:"
						<< response.value(QStringLiteral("error")).toString();
				}
			})) {
				qWarning() << "Could not queue plugin connection state" << i.key();
			}
		}
	}
	for (const auto &entry : Core::App().domain().accounts()) {
		if (entry.account->sessionExists()) {
			UpdateAccountContext(entry.account->session());
		}
	}
	return true;
}

void SetSelectedAccount(int account) {
	if (account < 0) return;
	SelectedAccount() = account;
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->setSelectedAccount(account, [](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Could not update plugin account:"
				<< response.value(QStringLiteral("error")).toString();
		}
	})) {
		qWarning() << "Could not queue selected plugin account update";
	}
}

void NotifySelectedAccountChanged(int account) {
	if (account < 0 || account == LastNotifiedAccount()) return;
	const auto previous = LastNotifiedAccount();
	LastNotifiedAccount() = account;
	if (previous < 0) return;
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->notificationEvent(QStringLiteral("activeAccountChanged"),
		account, {}, true, [](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Could not dispatch active-account notification:"
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
		qWarning() << "Could not queue active-account notification";
	}
}

void DispatchConnectionState(int account, int state) {
	if (account < 0 || state < 1 || state > 5) return;
	const auto i = ConnectionStates().constFind(account);
	if (i != ConnectionStates().cend() && i.value() == state) return;
	ConnectionStates().insert(account, state);
	const auto manager = Instance();
	if (!manager->active()) return;
	if (!manager->connectionStateChanged(account, state, [](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Could not dispatch connection-state notification:"
				<< response.value(QStringLiteral("error")).toString();
		}
	})) {
		qWarning() << "Could not queue connection-state notification" << account;
	}
}

void RestoreAtStartup(const QString &workingDirectory) {
	if (!QFileInfo::exists(RegistryPath(workingDirectory))) return;
	bool started = false;
	if (!EnsureStarted(workingDirectory, &started)) {
		qWarning() << "Could not start plugin service";
		return;
	}
	if (started && !Instance()->restore([](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Plugin restore failed:" << response.value(QStringLiteral("error")).toString();
		} else if (!response.value(QStringLiteral("result")).toObject().isEmpty()) {
			qWarning() << "Some plugins failed to restore:" << response.value(QStringLiteral("result")).toObject();
		}
		NotifyAppStart();
	})) {
		qWarning() << "Could not queue plugin restore";
	}
}

void NotifyAppStart() {
	TrackApplicationLifecycle();
	LifecycleStarted() = true;
	DispatchAppEvent(QStringLiteral("start"));
	if (!LifecycleActive()) {
		DispatchAppEvent(QStringLiteral("pause"));
	}
}

bool HasEnabledPlugins(const QString &workingDirectory) {
	auto file = QFile(RegistryPath(workingDirectory));
	if (!file.exists()) return false;
	if (!file.open(QIODevice::ReadOnly)) return true;
	QJsonParseError error;
	const auto doc = QJsonDocument::fromJson(file.readAll(), &error);
	if (error.error != QJsonParseError::NoError || !doc.isObject()) return true;
	const auto root = doc.object();
	if (root.value(QStringLiteral("version")).toInt(-1) != 1
		|| !root.value(QStringLiteral("plugins")).isObject()) return true;
	const auto entries = root.value(QStringLiteral("plugins")).toObject();
	for (auto it = entries.begin(); it != entries.end(); ++it) {
		if (!it.value().isObject()) return true;
		const auto enabled = it.value().toObject().value(QStringLiteral("enabled"));
		if (!enabled.isBool() || enabled.toBool()) return true;
	}
	return false;
}

MediaHookDispatch PrepareOutgoingMedia(
		const QString &workingDirectory,
		int account,
		Ui::PreparedList &&list,
		int previewWidth,
		bool premium,
		PreparedMediaCallback callback) {
	if (!HasEnabledPlugins(workingDirectory)) {
		return MediaHookDispatch::NotApplicable;
	}
	const auto manager = Instance();
	if (!manager->active() || account < 0 || !callback) {
		return MediaHookDispatch::Failed;
	}
	if (list.pluginMediaHooksApplied
		|| list.error != Ui::PreparedList::Error::None
		|| (list.files.empty() && list.filesToProcess.empty())) {
		return MediaHookDispatch::NotApplicable;
	}

	struct Source {
		Ui::PreparedFile *file = nullptr;
		QString path;
		std::shared_ptr<QTemporaryFile> temporary;
	};
	auto sources = std::vector<Source>();
	sources.reserve(list.files.size() + list.filesToProcess.size());
	const auto addSource = [&](Ui::PreparedFile &file) {
		if (file.archive) {
			return false;
		}
		auto source = Source{ .file = &file, .path = file.path };
		if (source.path.isEmpty()) {
			auto content = std::move(file.content);
			if (content.isEmpty() && file.information) {
				if (const auto image = std::get_if<Ui::PreparedFileInformation::Image>(
						&file.information->media);
					image && !image->animated && !image->data.isNull()) {
					auto buffer = QBuffer(&content);
					if (!buffer.open(QIODevice::WriteOnly)
						|| !image->data.save(&buffer, "PNG")) {
						return false;
					}
				} else {
					return false;
				}
			}
			if (content.isEmpty()) {
				return false;
			}
			const auto suffix = QMimeDatabase()
				.mimeTypeForData(content).preferredSuffix();
			const auto extension = suffix.isEmpty()
				? QStringLiteral("bin")
				: suffix;
			source.temporary = std::make_shared<QTemporaryFile>(
				QDir::tempPath() + QStringLiteral("/ayu_plugin_XXXXXX.") + extension);
			if (!source.temporary->open()
				|| source.temporary->write(content) != content.size()) {
				return false;
			}
			source.path = source.temporary->fileName();
			source.temporary->close();
		}
		sources.push_back(std::move(source));
		return true;
	};
	for (auto &file : list.files) {
		if (!addSource(file)) return MediaHookDispatch::Failed;
	}
	for (auto &file : list.filesToProcess) {
		if (!addSource(file)) return MediaHookDispatch::Failed;
	}

	auto paths = QStringList();
	paths.reserve(int(sources.size()));
	auto keepAlive = std::make_shared<
		std::vector<std::shared_ptr<const QString>>>();
	for (auto &source : sources) {
		paths.push_back(source.path);
		if (source.file->temporaryPath) {
			keepAlive->push_back(source.file->temporaryPath);
		}
		if (source.temporary) {
			const auto temporary = source.temporary;
			keepAlive->push_back(std::shared_ptr<const QString>(
				new QString(source.path), [temporary](const QString *value) {
					delete value;
				}));
		}
	}
	if (paths.isEmpty()) {
		return MediaHookDispatch::NotApplicable;
	}
	for (auto &source : sources) {
		if (source.temporary) {
			source.file->path = source.path;
		}
	}
	const auto overrideWay = list.overrideSendImagesAsPhotos;
	const auto accepted = manager->prepareMediaPaths(account, paths,
		QStringLiteral("prepareSendingMedia"),
		[callback = std::move(callback), keepAlive = std::move(keepAlive),
			previewWidth, premium, overrideWay](QJsonObject response) mutable {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			callback(false, Ui::PreparedList());
			return;
		}
		const auto jsonPaths = response.value(QStringLiteral("result")).toObject()
			.value(QStringLiteral("paths")).toArray();
		if (jsonPaths.isEmpty()) {
			callback(false, Ui::PreparedList());
			return;
		}
		auto paths = QStringList();
		for (const auto &path : jsonPaths) {
			if (!path.isString() || path.toString().isEmpty()) {
				callback(false, Ui::PreparedList());
				return;
			}
			paths.push_back(path.toString());
		}
		auto prepared = Storage::PrepareMediaList(paths, previewWidth, premium);
		if (prepared.error != Ui::PreparedList::Error::None) {
			callback(false, Ui::PreparedList());
			return;
		}
		prepared.overrideSendImagesAsPhotos = overrideWay;
		prepared.pluginMediaHooksApplied = true;
		if (!keepAlive->empty()) {
			const auto lease = std::shared_ptr<const QString>(
				keepAlive, keepAlive->front().get());
			for (auto &file : prepared.files) file.temporaryPath = lease;
			for (auto &file : prepared.filesToProcess) file.temporaryPath = lease;
		}
		callback(true, std::move(prepared));
	});
	return accepted
		? MediaHookDispatch::Queued
		: MediaHookDispatch::Failed;
}

bool HooksActive() {
	return Instance()->active();
}

bool HookMayExist(const QString &kind, const QString &eventName) {
	return Instance()->mayHaveHook(kind, eventName);
}

bool QueryCommandSuggestions(
		Main::Session &session,
		const QString &text,
		std::function<void(QJsonObject)> callback) {
	if (text.size() > 256 || !text.startsWith(QLatin1Char('.'))) {
		return false;
	}
	auto accountIndex = -1;
	for (const auto &entry : session.account().domain().accounts()) {
		if (entry.account.get() == &session.account()) {
			accountIndex = entry.index;
			break;
		}
	}
	if (accountIndex < 0) {
		return false;
	}
	const auto manager = Instance();
	if (!manager->active()
		|| !manager->mayHaveHook(QStringLiteral("ui_transform"),
			QStringLiteral("command_suggestions"))) {
		return false;
	}
	return manager->pluginHook(QStringLiteral("ui_transform"),
		QStringLiteral("command_suggestions"), accountIndex,
		QJsonObject{{QStringLiteral("text"), text}}, QJsonValue(),
		std::move(callback));
}

QString DisplayPeerName(
		int account,
		qint64 peerId,
		const QString &name,
		std::function<void()> changed) {
	return Instance()->displayPeerName(
		account,
		peerId,
		name,
		std::move(changed));
}

int DisplayMessageViews(
		int account,
		qint64 peerId,
		qint64 messageId,
		int views,
		std::function<void()> changed) {
	return Instance()->displayMessageViews(
		account,
		peerId,
		messageId,
		views,
		std::move(changed));
}

QString DisplayUserStatus(
		int account,
		qint64 peerId,
		const QString &status,
		std::function<void()> changed) {
	return Instance()->displayUserStatus(
		account,
		peerId,
		status,
		std::move(changed));
}

QString DisplayShortNumber(
		int account,
		qint64 peerId,
		qint64 messageId,
		int number,
		const QString &formatted,
		std::function<void()> changed) {
	return Instance()->displayShortNumber(
		account,
		peerId,
		messageId,
		number,
		formatted,
		std::move(changed));
}

bool DisplayProfileAction(
		Main::Session &session,
		int actionKey,
		std::function<void()> changed) {
	const auto manager = Instance();
	if (!manager->active() || !manager->mayHaveHook(
			QStringLiteral("ui_transform"), QStringLiteral("profile_action"))) {
		return true;
	}
	for (const auto &[index, account] : Core::App().domain().accounts()) {
		if (account && account->maybeSession() == &session) {
			return manager->displayProfileAction(
				index,
				actionKey,
				std::move(changed));
		}
	}
	return true;
}

bool DisplayProfileTab(
		Main::Session &session,
		const QString &tab,
		std::function<void(bool)> changed) {
	const auto manager = Instance();
	if (!manager->active() || !manager->mayHaveHook(
			QStringLiteral("ui_transform"), QStringLiteral("profile_tab"))) {
		return true;
	}
	for (const auto &[index, account] : Core::App().domain().accounts()) {
		if (account && account->maybeSession() == &session) {
			return manager->displayProfileTab(
				index,
				tab,
				std::move(changed));
		}
	}
	return true;
}

bool DisplayComposeGiftButton(
		Main::Session &session,
		const QString &surface,
		const QObject *owner,
		std::function<void()> changed) {
	if (!owner) {
		return true;
	}
	const auto manager = Instance();
	if (!manager->active() || !manager->mayHaveHook(
			QStringLiteral("ui_transform"), QStringLiteral("compose_gift"))) {
		return true;
	}
	for (const auto &[index, account] : Core::App().domain().accounts()) {
		if (account && account->maybeSession() == &session) {
			return manager->displayComposeGiftButton(
				index,
				surface,
				QString::number(reinterpret_cast<quintptr>(owner)),
				std::move(changed));
		}
	}
	return true;
}

void DispatchHook(
		const QString &kind,
		int account,
		QString eventName,
		QJsonValue payload) {
	const auto manager = Instance();
	if (!manager->active()) return;
	const auto loggedKind = kind;
	const auto loggedEventName = eventName;
	manager->pluginHook(kind, eventName, account, std::move(payload),
		QJsonValue(), [loggedKind, loggedEventName](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Plugin" << loggedKind << "hook" << loggedEventName
				<< "failed:" << response.value(QStringLiteral("error")).toString();
		}
	});
}

bool DispatchOutgoingMessage(
		Main::Session &session,
		PeerData *peer,
		const QString &text,
		std::function<void(bool, QString, qint64)> callback) {
	const auto manager = Instance();
	if (!manager->active() || !callback
		|| !manager->mayHaveHook(QStringLiteral("send_message"),
			QStringLiteral("send_message"))) {
		return false;
	}
	const auto account = [&] {
		for (const auto &[index, candidate] : Core::App().domain().accounts()) {
			if (candidate && candidate->maybeSession() == &session) return index;
		}
		return -1;
	}();
	if (account < 0) return false;
	const auto peerContext = BuildPeerContext(session, peer);
	const auto originalPeer = peerContext.value(
		QStringLiteral("dialog_id")).toInteger();
	return manager->sendMessage(account, peerContext, text,
		[callback = std::move(callback), text, originalPeer](
				QJsonObject response) mutable {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			callback(false, text, originalPeer);
			return;
		}
		const auto result = response.value(QStringLiteral("result")).toObject();
		const auto cancelled = result.value(QStringLiteral("cancelled"));
		const auto message = result.value(QStringLiteral("message"));
		const auto peerValue = result.value(QStringLiteral("peer"));
		const auto peerNumber = peerValue.toDouble(-1);
		if (!cancelled.isBool() || !message.isString()
			|| !peerValue.isDouble() || !std::isfinite(peerNumber)
			|| std::trunc(peerNumber) != peerNumber
			|| std::abs(peerNumber) > 9007199254740991.) {
			callback(false, text, originalPeer);
			return;
		}
		callback(cancelled.toBool(), message.toString(), qint64(peerNumber));
	});
}

bool HasIntentHandlers() {
	return Instance()->hasIntentHandlers();
}

bool DispatchIntent(
		const QString &url,
		std::function<void(QJsonObject)> callback) {
	return Instance()->dispatchIntent(url, std::move(callback));
}

bool QueryPillStack(std::function<void(QJsonObject)> callback) {
	const auto manager = Instance();
	return manager->active() && manager->pillStack(std::move(callback));
}

bool SetPillLayout(QJsonArray active, QJsonArray hidden,
		std::function<void(QJsonObject)> callback) {
	const auto manager = Instance();
	return manager->active() && manager->setPillLayout(
		std::move(active), std::move(hidden), std::move(callback));
}

bool InvokePill(int pillId, const QString &action,
		std::function<void(QJsonObject)> callback) {
	const auto manager = Instance();
	return manager->active() && manager->invokePill(
		pillId, action, std::move(callback));
}

QWidget *CreatePillView(
		const QJsonObject &spec,
		int pillId,
		QWidget *parent) {
	const auto manager = Instance();
	return manager->active()
		? manager->buildPillView(spec, pillId, parent)
		: nullptr;
}

void ObservePillStackUpdates(
		QObject *lifetime,
		std::function<void()> callback) {
	if (lifetime && callback) {
		PillStackObservers().push_back({lifetime, std::move(callback)});
	}
}

void NotifyPillStackUpdated() {
	auto &observers = PillStackObservers();
	for (auto i = observers.begin(); i != observers.end();) {
		if (!i->lifetime) {
			i = observers.erase(i);
		} else {
			QTimer::singleShot(0, i->lifetime, i->callback);
			++i;
		}
	}
}

} // namespace Ayu::Plugins
