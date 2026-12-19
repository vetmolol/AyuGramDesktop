#include "ayu/plugins/plugin_dialog.h"

#include "ayu/plugins/plugin_manager.h"
#include "ayu/plugins/plugin_service.h"
#include "api/api_common.h"
#include "apiwrap.h"
#include "core/application.h"
#include "main/main_account.h"
#include "main/main_domain.h"
#include "main/main_session.h"
#include "storage/download_manager_mtproto.h"
#include "ui/image/image_location.h"

#include <QtCore/QJsonObject>
#include <QtCore/QJsonArray>
#include <QtCore/QCryptographicHash>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QMap>
#include <QtCore/QSaveFile>
#include <QtCore/QRegularExpression>
#include <QtCore/QPointer>
#include <QtCore/QSet>
#include <QtCore/QSignalBlocker>
#include <QtCore/QUrl>
#include <QtCore/QUrlQuery>
#include <QtCore/QStringList>
#include <QtCore/QVector>
#include <QtCore/QUuid>
#include <QtCore/QEvent>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>
#include <QtGui/QRegularExpressionValidator>
#include <QtGui/QColor>
#include <QtGui/QKeyEvent>
#include <QtGui/QMoveEvent>
#include <QtGui/QResizeEvent>
#include <QtWidgets/QDialog>
#include <QtWidgets/QCheckBox>
#include <QtWidgets/QComboBox>
#include <QtWidgets/QFileDialog>
#include <QtWidgets/QFrame>
#include <QtWidgets/QHBoxLayout>
#include <QtWidgets/QLineEdit>
#include <QtWidgets/QLabel>
#include <QtWidgets/QListWidget>
#include <QtWidgets/QMessageBox>
#include <QtWidgets/QInputDialog>
#include <QtWidgets/QPushButton>
#include <QtWidgets/QPlainTextEdit>
#include <QtWidgets/QProgressBar>
#include <QtWidgets/QScrollArea>
#include <QtWidgets/QScrollBar>
#include <QtWidgets/QSlider>
#include <QtWidgets/QVBoxLayout>
#include <QtWidgets/QBoxLayout>
#include <QtWidgets/QWidget>

#include <memory>
#include <functional>
#include <utility>
#include <cmath>

namespace Ayu::Plugins {
namespace {

void ApplyPluginEditInputType(QLineEdit *edit, int inputType) {
	const auto inputClass = inputType & 0xF;
	const auto variation = inputType & 0xFF0;
	const auto password = (inputClass == 1
		&& (variation == 0x80 || variation == 0x90 || variation == 0xE0))
		|| (inputClass == 2 && variation == 0x10);
	edit->setEchoMode(password ? QLineEdit::Password : QLineEdit::Normal);
	if (inputClass != 2 || variation == 0x10) {
		edit->setValidator(nullptr);
		return;
	}
	const auto signedNumber = (inputType & 0x1000) != 0;
	const auto decimal = (inputType & 0x2000) != 0;
	const auto pattern = decimal
		? (signedNumber
			? QStringLiteral("-?[0-9]*(\\.[0-9]*)?")
			: QStringLiteral("[0-9]*(\\.[0-9]*)?"))
		: (signedNumber
			? QStringLiteral("-?[0-9]*")
			: QStringLiteral("[0-9]*"));
	edit->setValidator(new QRegularExpressionValidator(
		QRegularExpression(pattern), edit));
}

class PluginBackKeyFilter final : public QObject {
public:
	PluginBackKeyFilter(const QString &pluginId, QDialog *dialog)
	: QObject(dialog)
	, _pluginId(pluginId)
	, _dialog(dialog) {
	}

protected:
	bool eventFilter(QObject *watched, QEvent *event) override {
		if (event->type() != QEvent::KeyPress) {
			return QObject::eventFilter(watched, event);
		}
		const auto keyEvent = static_cast<QKeyEvent*>(event);
		if (keyEvent->key() != Qt::Key_Escape || keyEvent->isAutoRepeat()) {
			return QObject::eventFilter(watched, event);
		}
		if (_pending) {
			keyEvent->accept();
			return true;
		}
		_pending = true;
		const auto self = QPointer<PluginBackKeyFilter>(this);
		const auto dialog = _dialog;
		const auto manager = Instance();
		const auto started = manager && manager->dispatchBackPressed(_pluginId,
			[self, dialog](QJsonObject response) {
				if (!self || !dialog) return;
				self->_pending = false;
				if (!response.value(QStringLiteral("ok")).toBool()
					|| !response.value(QStringLiteral("result")).toBool()) {
					dialog->close();
				}
			});
		if (!started) {
			_pending = false;
			if (_dialog) _dialog->close();
		}
		keyEvent->accept();
		return true;
	}

private:
	QString _pluginId;
	QPointer<QDialog> _dialog;
	bool _pending = false;
};

void InstallPluginBackKeyFilter(QObject *object, PluginBackKeyFilter *filter) {
	if (object != filter) object->installEventFilter(filter);
	for (auto child : object->children()) {
		if (child != filter) InstallPluginBackKeyFilter(child, filter);
	}
}

QString NormalizeRepositoryUrl(const QString &input, QUrl *indexUrl) {
	auto url = QUrl(input.trimmed());
	if (!url.isValid() || url.scheme() != QStringLiteral("https")
		|| url.host().isEmpty() || !url.userInfo().isEmpty()) return {};
	if ((url.host().compare(QStringLiteral("t.me"), Qt::CaseInsensitive) == 0
			|| url.host().compare(QStringLiteral("telegram.me"), Qt::CaseInsensitive) == 0)
		&& url.path() == QStringLiteral("/exteraPluginRepo")) {
		const auto sharedGitUrl = QUrlQuery(url).queryItemValue(
			QStringLiteral("git"), QUrl::FullyDecoded);
		const auto channel = QUrlQuery(url).queryItemValue(
			QStringLiteral("c"), QUrl::FullyDecoded).trimmed();
		if (sharedGitUrl.isEmpty() && !channel.isEmpty()
			&& QRegularExpression(QStringLiteral("^[A-Za-z0-9_]{5,32}$"))
				.match(channel).hasMatch()) {
			*indexUrl = QUrl(QStringLiteral("https://t.me/") + channel);
			return indexUrl->toString();
		}
		const auto target = QUrl(sharedGitUrl);
		if (sharedGitUrl.isEmpty()
			|| target.host().compare(QStringLiteral("t.me"), Qt::CaseInsensitive) == 0
			|| target.host().compare(QStringLiteral("telegram.me"), Qt::CaseInsensitive) == 0) {
			return {};
		}
		return NormalizeRepositoryUrl(sharedGitUrl, indexUrl);
	}
	if (url.host().compare(QStringLiteral("t.me"), Qt::CaseInsensitive) == 0
		|| url.host().compare(QStringLiteral("telegram.me"), Qt::CaseInsensitive) == 0) {
		const auto parts = url.path().split('/', Qt::SkipEmptyParts);
		if (parts.size() != 1 || !QRegularExpression(
				QStringLiteral("^[A-Za-z0-9_]{5,32}$")).match(parts.front()).hasMatch()) {
			return {};
		}
		*indexUrl = QUrl(QStringLiteral("https://t.me/") + parts.front());
		return indexUrl->toString();
	}
	if (url.host().compare(QStringLiteral("github.com"), Qt::CaseInsensitive) == 0) {
		const auto parts = url.path().split('/', Qt::SkipEmptyParts);
		if (parts.size() < 2) return {};
		const auto owner = parts.at(0);
		const auto repo = parts.at(1).endsWith(QStringLiteral(".git"))
			? parts.at(1).left(parts.at(1).size() - 4) : parts.at(1);
		if (!QRegularExpression(QStringLiteral("^[A-Za-z0-9_.-]+$")).match(owner).hasMatch()
			|| !QRegularExpression(QStringLiteral("^[A-Za-z0-9_.-]+$")).match(repo).hasMatch()) return {};
		QString ref = QStringLiteral("HEAD");
		QStringList directory;
		if (parts.size() > 2) {
			if (parts.at(2) != QStringLiteral("tree") || parts.size() < 4) return {};
			ref = parts.at(3);
			if (ref.contains('/')) return {};
			directory = parts.mid(4);
		}
		for (const auto &part : directory) {
			if (part == QStringLiteral(".") || part == QStringLiteral("..") || part.contains('%')) return {};
		}
		const auto path = QStringLiteral("/%1/%2/%3/").arg(owner, repo, ref)
			+ (directory.isEmpty() ? QString() : directory.join('/') + QLatin1Char('/'))
			+ QStringLiteral("extera-plugins.json");
		*indexUrl = QUrl(QStringLiteral("https://raw.githubusercontent.com") + path);
		return QStringLiteral("https://github.com/%1/%2").arg(owner, repo)
			+ (ref == QStringLiteral("HEAD") && directory.isEmpty()
				? QString() : QStringLiteral("/tree/%1%2").arg(ref,
					directory.isEmpty() ? QString() : QStringLiteral("/") + directory.join('/')));
	}
	if (!url.path().endsWith(QStringLiteral("/extera-plugins.json"), Qt::CaseInsensitive)) return {};
	url.setFragment(QString());
	*indexUrl = url;
	return url.toString(QUrl::FullyEncoded);
}

QUrl GitHubMirrorIndexUrl(const QUrl &indexUrl) {
	if (indexUrl.host().compare(QStringLiteral("raw.githubusercontent.com"),
			Qt::CaseInsensitive) != 0) {
		return {};
	}
	const auto parts = indexUrl.path(QUrl::FullyDecoded).split('/', Qt::SkipEmptyParts);
	if (parts.size() < 4 || parts.back() != QStringLiteral("extera-plugins.json")) {
		return {};
	}
	const auto safePart = [](const QString &part) {
		return QRegularExpression(QStringLiteral("^[A-Za-z0-9_.-]+$")).match(part).hasMatch();
	};
	if (!safePart(parts.at(0)) || !safePart(parts.at(1)) || !safePart(parts.at(2))) {
		return {};
	}
	for (auto i = 3; i != parts.size(); ++i) {
		if (!safePart(parts.at(i))) return {};
	}
	const auto path = QStringLiteral("/gh/%1/%2@%3/%4")
		.arg(parts.at(0), parts.at(1), parts.at(2), parts.mid(3).join('/'));
	return QUrl(QStringLiteral("https://cdn.jsdelivr.net") + path);
}

struct TelegramPluginFile {
	QString name;
	qint64 size = 0;
	StorageFileLocation location;
};

class TelegramFileDownloadTask final : public Storage::DownloadMtprotoTask {
public:
	using Callback = std::function<void(QByteArray, QString)>;

	TelegramFileDownloadTask(
		not_null<Storage::DownloadManagerMtproto*> owner,
		StorageFileLocation location,
		qint64 size,
		Callback callback)
	: DownloadMtprotoTask(owner, location, Data::FileOrigin())
	, _size(size)
	, _callback(std::move(callback)) {
	}

	void start() {
		addToQueue();
	}

private:
	static constexpr auto kPartSize = Storage::kDownloadPartSize;

	bool readyToRequest() const override {
		return !_finished && _nextOffset < _size;
	}

	int64 takeNextRequestOffset() override {
		const auto result = _nextOffset;
		_nextOffset += kPartSize;
		return result;
	}

	bool feedPart(int64 offset, const QByteArray &part) override {
		if (_finished || offset < 0 || offset >= _size || part.isEmpty()
			|| part.size() != std::min<int64>(kPartSize, _size - offset)
			|| _parts.contains(offset)) {
			finish({}, QStringLiteral("PLUGIN_FILE_PART_INVALID"));
			return false;
		}
		_parts.insert(offset, part);
		_received += part.size();
		if (_received != _size) return true;
		auto result = QByteArray();
		result.reserve(int(_size));
		for (auto offset = int64(0); offset < _size; offset += kPartSize) {
			const auto i = _parts.constFind(offset);
			if (i == _parts.cend()) {
				finish({}, QStringLiteral("PLUGIN_FILE_PART_MISSING"));
				return false;
			}
			result.append(i.value());
		}
		if (result.size() != _size) {
			finish({}, QStringLiteral("PLUGIN_FILE_SIZE_MISMATCH"));
			return false;
		}
		finish(std::move(result), {});
		return true;
	}

	void cancelOnFail() override {
		finish({}, QStringLiteral("TELEGRAM_FILE_DOWNLOAD_FAILED"));
	}

	void finish(QByteArray bytes, QString error) {
		if (_finished) return;
		_finished = true;
		removeFromQueue();
		if (_callback) {
			auto callback = std::move(_callback);
			callback(std::move(bytes), std::move(error));
		}
	}

	const qint64 _size = 0;
	qint64 _nextOffset = 0;
	qint64 _received = 0;
	QMap<qint64, QByteArray> _parts;
	Callback _callback;
	bool _finished = false;
};

QString PluginSuffix(const QString &name) {
	const auto lowerName = QFileInfo(name).fileName().toLower();
	if (lowerName.endsWith(QStringLiteral(".elyx.zip"))) {
		return QStringLiteral("elyx.zip");
	}
	if (lowerName.endsWith(QStringLiteral(".eaf.zip"))) {
		return QStringLiteral("eaf.zip");
	}
	const auto suffix = QFileInfo(lowerName).suffix();
	return (suffix == QStringLiteral("plugin") || suffix == QStringLiteral("py")
		|| suffix == QStringLiteral("elyx") || suffix == QStringLiteral("eaf"))
		? suffix : QString();
}

QString TelegramPluginSuffix(const QString &name) {
	return PluginSuffix(name);
}

void ApplyPluginManagerStyle(QWidget *widget) {
	const auto palette = widget->palette();
	const auto window = palette.color(QPalette::Window).name();
	const auto base = palette.color(QPalette::Base).name();
	const auto text = palette.color(QPalette::Text).name();
	const auto muted = palette.color(QPalette::PlaceholderText).name();
	const auto border = palette.color(QPalette::Mid).name();
	const auto accent = palette.color(QPalette::Highlight).name();
	const auto onAccent = palette.color(QPalette::HighlightedText).name();
	widget->setStyleSheet(QStringLiteral(
		"QDialog { background: %1; color: %2; }"
		"QLabel#pluginTitle { font-size: 20px; font-weight: 600; }"
		"QLabel#pluginSubtitle, QLabel#pluginStatus { color: %3; }"
		"QLineEdit#pluginSearch { background: %4; color: %2; border: 1px solid %5;"
		" border-radius: 9px; padding: 9px 12px; }"
		"QListWidget#pluginList { background: transparent; border: none; }"
		"QFrame#pluginCard { background: %4; border: 1px solid %5; border-radius: 10px; }"
		"QPushButton { padding: 7px 12px; border-radius: 7px; }"
		"QPushButton#primaryButton { background: %6; color: %7; border: none;"
		" font-weight: 600; padding: 8px 14px; }"
		).arg(window, text, muted, base, border, accent, onAccent));
}

QWidget *CreatePluginCatalogCard(QWidget *parent, const QString &name,
		const QString &version, const QString &author, const QString &description) {
	auto card = new QFrame(parent);
	card->setObjectName(QStringLiteral("pluginCard"));
	card->setAttribute(Qt::WA_TransparentForMouseEvents);
	auto row = new QHBoxLayout(card);
	row->setContentsMargins(14, 12, 14, 12);
	row->setSpacing(12);
	auto avatar = new QLabel(name.left(1).toUpper(), card);
	avatar->setAlignment(Qt::AlignCenter);
	avatar->setFixedSize(42, 42);
	const auto palette = parent->palette();
	avatar->setStyleSheet(QStringLiteral(
		"border-radius: 21px; font-size: 17px; font-weight: 600;"
		" background: %1; color: %2;").arg(
		palette.color(QPalette::Highlight).name(),
		palette.color(QPalette::HighlightedText).name()));
	row->addWidget(avatar);
	auto textColumn = new QVBoxLayout();
	textColumn->setSpacing(3);
	auto title = new QLabel(name, card);
	title->setStyleSheet(QStringLiteral("font-weight: 600; font-size: 14px;"));
	textColumn->addWidget(title);
	auto details = new QLabel(author
		+ (version.isEmpty() ? QString() : QStringLiteral("  ·  v") + version), card);
	details->setStyleSheet(QStringLiteral("color: %1;").arg(
		palette.color(QPalette::PlaceholderText).name()));
	textColumn->addWidget(details);
	if (!description.isEmpty()) {
		auto summary = new QLabel(description.left(180), card);
		summary->setWordWrap(true);
		summary->setStyleSheet(QStringLiteral("color: %1;").arg(
			palette.color(QPalette::PlaceholderText).name()));
		textColumn->addWidget(summary);
	}
	row->addLayout(textColumn, 1);
	return card;
}

bool IsPluginVersionNewer(const QString &candidate, const QString &installed) {
	const auto numbers = [](const QString &version) {
		QVector<qulonglong> result;
		const auto match = QRegularExpression(
			QStringLiteral("^[0-9]+(?:\\.[0-9]+)*")).match(version);
		if (!match.hasMatch()) return result;
		for (const auto &part : match.captured().split(QLatin1Char('.'))) {
			bool ok = false;
			const auto value = part.toULongLong(&ok);
			if (!ok) return QVector<qulonglong>();
			result.push_back(value);
		}
		return result;
	};
	const auto newer = numbers(candidate);
	const auto older = numbers(installed);
	if (newer.isEmpty() || older.isEmpty()) return false;
	const auto count = newer.size() > older.size() ? newer.size() : older.size();
	for (auto i = 0; i != count; ++i) {
		const auto left = i < newer.size() ? newer[i] : 0;
		const auto right = i < older.size() ? older[i] : 0;
		if (left != right) return left > right;
	}
	return false;
}

class CatalogDialog final : public QDialog {
public:
	CatalogDialog(Manager *manager, QString workingDirectory, std::function<void()> installed)
	: _manager(manager)
	, _workingDirectory(std::move(workingDirectory))
	, _installed(std::move(installed)) {
		setAttribute(Qt::WA_DeleteOnClose);
		setWindowTitle(QStringLiteral("Каталог плагинов exteraGram"));
		setMinimumSize(680, 500);
		resize(780, 620);
		auto layout = new QVBoxLayout(this);
		layout->setContentsMargins(22, 20, 22, 18);
		layout->setSpacing(12);
		auto title = new QLabel(QStringLiteral("Каталог плагинов"), this);
		title->setObjectName(QStringLiteral("pluginTitle"));
		auto subtitle = new QLabel(
			QStringLiteral("Репозитории exteraGram и публичные Telegram-каналы"), this);
		subtitle->setObjectName(QStringLiteral("pluginSubtitle"));
		layout->addWidget(title);
		layout->addWidget(subtitle);
		auto repositoryRow = new QHBoxLayout();
		_repositories = new QComboBox(this);
		auto add = new QPushButton(QStringLiteral("Добавить репозиторий"), this);
		auto remove = new QPushButton(QStringLiteral("Удалить"), this);
		auto refresh = new QPushButton(QStringLiteral("Обновить"), this);
		repositoryRow->addWidget(_repositories, 1);
		repositoryRow->addWidget(add);
		repositoryRow->addWidget(remove);
		repositoryRow->addWidget(refresh);
		layout->addLayout(repositoryRow);
		_status = new QLabel(QStringLiteral("Добавьте репозиторий, чтобы загрузить каталог."), this);
		_status->setObjectName(QStringLiteral("pluginStatus"));
		_status->setWordWrap(true);
		layout->addWidget(_status);
		_plugins = new QListWidget(this);
		_plugins->setObjectName(QStringLiteral("pluginList"));
		_plugins->setFrameShape(QFrame::NoFrame);
		_plugins->setSpacing(8);
		layout->addWidget(_plugins, 1);
		auto install = new QPushButton(QStringLiteral("Установить выбранный плагин"), this);
		install->setObjectName(QStringLiteral("primaryButton"));
		layout->addWidget(install);
		ApplyPluginManagerStyle(this);
		connect(add, &QPushButton::clicked, this, [this] { addRepository(); });
		connect(remove, &QPushButton::clicked, this, [this] { removeRepository(); });
		connect(refresh, &QPushButton::clicked, this, [this] { loadRepository(); });
		connect(_repositories, qOverload<int>(&QComboBox::currentIndexChanged), this,
			[this](int) { loadRepository(); });
		connect(install, &QPushButton::clicked, this, [this] { installSelected(); });
		loadRepositories();
	}

private:
	QString repositoriesPath() const {
		return QDir(_workingDirectory).filePath(QStringLiteral("tdata/ayu/plugins/repositories.json"));
	}

	void loadRepositories() {
		_repositories->clear();
		QFile file(repositoriesPath());
		if (file.open(QIODevice::ReadOnly)) {
			QJsonParseError error;
			const auto document = QJsonDocument::fromJson(file.readAll(), &error);
			if (error.error == QJsonParseError::NoError && document.isObject()) {
				for (const auto &value : document.object().value(QStringLiteral("repositories")).toArray()) {
					const auto url = value.toString();
					QUrl index;
					const auto normalized = NormalizeRepositoryUrl(url, &index);
					if (!normalized.isEmpty()) {
						_repositories->addItem(normalized, url);
						_repositoryUrls.push_back(url);
					}
				}
			}
		}
		if (_repositories->count()) loadRepository();
	}

	void saveRepositories() {
		QJsonArray urls;
		for (const auto &url : _repositoryUrls) urls.push_back(url);
		const auto path = repositoriesPath();
		QDir().mkpath(QFileInfo(path).absolutePath());
		QSaveFile file(path);
		if (!file.open(QIODevice::WriteOnly)) {
			showError(QStringLiteral("Не удалось сохранить список репозиториев: ") + file.errorString());
			return;
		}
		file.write(QJsonDocument(QJsonObject{{QStringLiteral("schema"), 1},
			{QStringLiteral("repositories"), urls}}).toJson(QJsonDocument::Indented));
		if (!file.commit()) showError(QStringLiteral("Не удалось сохранить список репозиториев: ") + file.errorString());
	}

	void addRepository() {
		bool accepted = false;
		const auto text = QInputDialog::getText(this, QStringLiteral("Добавить репозиторий"),
			QStringLiteral("GitHub URL, HTTPS URL extera-plugins.json, публичный Telegram-канал или ссылка exteraGram на Git/канал:"),
			QLineEdit::Normal, {}, &accepted).trimmed();
		if (!accepted || text.isEmpty()) return;
		QUrl index;
		const auto normalized = NormalizeRepositoryUrl(text, &index);
		if (normalized.isEmpty()) {
			showError(QStringLiteral("Нужен HTTPS URL Git-репозитория, публичного Telegram-канала или ссылка exteraGram на каталог."));
			return;
		}
		for (const auto &existing : _repositoryUrls) {
			QUrl existingIndex;
			if (NormalizeRepositoryUrl(existing, &existingIndex) == normalized) {
				_repositories->setCurrentIndex(_repositoryUrls.indexOf(existing));
				return;
			}
		}
		_repositoryUrls.push_back(text);
		_repositories->addItem(normalized, text);
		_repositories->setCurrentIndex(_repositories->count() - 1);
		saveRepositories();
	}

	void removeRepository() {
		++_requestGeneration;
		const auto index = _repositories->currentIndex();
		if (index < 0) return;
		_repositoryUrls.removeAt(index);
		_repositories->removeItem(index);
		saveRepositories();
		_plugins->clear();
		if (_repositories->count()) loadRepository();
	}

	void loadRepository() {
		const auto generation = ++_requestGeneration;
		_plugins->clear();
		_channelFiles.clear();
		_channelPluginIds.clear();
		const auto value = _repositories->currentData().toString();
		QUrl indexUrl;
		if (value.isEmpty() || NormalizeRepositoryUrl(value, &indexUrl).isEmpty()) return;
		if (indexUrl.host().compare(QStringLiteral("t.me"), Qt::CaseInsensitive) == 0) {
			const auto channel = indexUrl.path().mid(1);
			_selectedTelegramUsername = channel;
			loadChannelRepository(channel, generation);
			return;
		}
		_selectedTelegramUsername.clear();
		_status->setText(QStringLiteral("Загружаю индекс…"));
		const auto guard = QPointer<CatalogDialog>(this);
		if (!_manager->list([guard, indexUrl, generation](QJsonObject response) {
			if (!guard || generation != guard->_requestGeneration) return;
			if (!response.value(QStringLiteral("ok")).toBool()) {
				guard->_status->setText(QStringLiteral("Не удалось прочитать список установленных плагинов."));
				return;
			}
			guard->_installedPlugins = response.value(QStringLiteral("result")).toObject();
			guard->fetchIndex(indexUrl, generation, true);
		})) {
			_status->setText(QStringLiteral("Процесс плагинов не запущен."));
		}
	}

	void loadChannelRepository(const QString &username, quint64 generation) {
		if (!Core::App().domain().started()) {
			_status->setText(QStringLiteral("Для Telegram-каталога сначала войдите в аккаунт."));
			return;
		}
		const auto session = Core::App().activeAccount().maybeSession();
		if (!session) {
			_status->setText(QStringLiteral("Активная Telegram-сессия недоступна."));
			return;
		}
		_status->setText(QStringLiteral("Ищу публичный канал @%1…").arg(username));
		const auto guard = QPointer<CatalogDialog>(this);
		session->api().request(MTPcontacts_ResolveUsername(
			MTP_flags(MTPcontacts_ResolveUsername::Flag()),
			MTP_string(username),
			MTP_string())
		).done([guard, session, username, generation](
				const MTPcontacts_ResolvedPeer &result) {
			if (!guard || generation != guard->_requestGeneration) return;
			const auto &resolved = result.c_contacts_resolvedPeer();
			for (const auto &chat : resolved.vchats().v) {
				if (chat.type() != mtpc_channel) continue;
				const auto &channel = chat.c_channel();
				const auto id = channel.vid().v;
				const auto accessHash = channel.vaccess_hash().value_or_empty();
				const auto peer = MTP_inputPeerChannel(MTP_long(id),
					MTP_long(accessHash));
				guard->_status->setText(QStringLiteral("Читаю последние файлы канала @%1…")
					.arg(username));
				guard->fetchChannelHistory(session, username, peer, generation,
					0, 0);
				return;
			}
			guard->_status->setText(QStringLiteral("Ссылка не ведёт на публичный канал Telegram."));
		}).fail([guard, generation](const MTP::Error &error) {
			if (!guard || generation != guard->_requestGeneration) return;
			guard->_status->setText(QStringLiteral("Не удалось открыть Telegram-канал: ")
				+ error.type());
		}).send();
	}

	void fetchChannelHistory(Main::Session *session, const QString &username,
		MTPInputPeer peer, quint64 generation, int offsetId, int pages) {
		constexpr auto kPageSize = 100;
		constexpr auto kMaxPages = 2000;
		constexpr auto kMaxPluginFiles = 2000;
		if (generation != _requestGeneration) return;
		const auto guard = QPointer<CatalogDialog>(this);
		session->api().request(MTPmessages_GetHistory(peer,
			MTP_int(offsetId), MTP_int(0), MTP_int(0), MTP_int(kPageSize),
			MTP_int(0), MTP_int(0), MTP_long(0))
		).done([guard, session, username, peer, generation, offsetId, pages](
				const MTPmessages_Messages &result) {
			if (!guard || generation != guard->_requestGeneration) return;
			const QVector<MTPMessage> *messages = nullptr;
			switch (result.type()) {
			case mtpc_messages_messages:
				messages = &result.c_messages_messages().vmessages().v;
				break;
			case mtpc_messages_messagesSlice:
				messages = &result.c_messages_messagesSlice().vmessages().v;
				break;
			case mtpc_messages_channelMessages:
				messages = &result.c_messages_channelMessages().vmessages().v;
				break;
			case mtpc_messages_messagesNotModified:
				break;
			default:
				Unexpected("messages.Messages in plugin channel catalog");
			}
			if (!messages || messages->isEmpty()) {
				guard->inspectChannelFiles(session, username, generation, 0);
				return;
			}
			auto oldestId = offsetId;
			for (const auto &message : *messages) {
				if (message.type() == mtpc_messageService) {
					oldestId = message.c_messageService().vid().v;
					continue;
				}
				if (message.type() != mtpc_message) continue;
				const auto &messageData = message.c_message();
				oldestId = messageData.vid().v;
				const auto media = messageData.vmedia();
				if (!media || media->type() != mtpc_messageMediaDocument) continue;
				const auto document = media->c_messageMediaDocument().vdocument();
				if (!document || document->type() != mtpc_document) continue;
				const auto &fields = document->c_document();
				const auto name = [&] {
					for (const auto &attribute : fields.vattributes().v) {
						if (attribute.type() == mtpc_documentAttributeFilename) {
							return qs(attribute.c_documentAttributeFilename().vfile_name());
						}
					}
					return QString();
				}();
				const auto suffix = TelegramPluginSuffix(name);
				const auto size = qint64(fields.vsize().v);
				const auto maxSize = (suffix == QStringLiteral("plugin")
					|| suffix == QStringLiteral("py"))
					? 2 * 1024 * 1024 : 10 * 1024 * 1024;
				if (suffix.isEmpty() || size < 1 || size > maxSize) continue;
				guard->_channelFiles.push_back({name, size, StorageFileLocation(
					fields.vdc_id().v, session->userId(),
					MTP_inputDocumentFileLocation(fields.vid(), fields.vaccess_hash(),
						fields.vfile_reference(), MTP_string()))});
				if (guard->_channelFiles.size() >= kMaxPluginFiles) break;
			}
			const auto reachedLimit = guard->_channelFiles.size() >= kMaxPluginFiles
				|| pages + 1 >= kMaxPages;
			if (reachedLimit || messages->size() < kPageSize
				|| oldestId <= 0 || oldestId == offsetId) {
				guard->inspectChannelFiles(session, username, generation, 0);
				return;
			}
			guard->_status->setText(QStringLiteral("Найдено файлов: %1. Просматриваю историю…")
				.arg(guard->_channelFiles.size()));
			QTimer::singleShot(100, guard, [guard, session, username, peer,
					generation, oldestId, pages] {
				if (guard) guard->fetchChannelHistory(session, username, peer,
					generation, oldestId, pages + 1);
			});
		}).fail([guard, generation](const MTP::Error &error) {
			if (!guard || generation != guard->_requestGeneration) return;
			guard->_status->setText(QStringLiteral("Ошибка чтения истории канала: ")
				+ error.type());
		}).send();
	}

	using TelegramDownloadCallback = std::function<void(QByteArray, QString)>;

	void downloadTelegramFile(Main::Session *session, int index,
		TelegramDownloadCallback callback) {
		if (index < 0 || index >= _channelFiles.size()) {
			callback({}, QStringLiteral("PLUGIN_FILE_NOT_FOUND"));
			return;
		}
		if (!session) {
			callback({}, QStringLiteral("ACCOUNT_NOT_AVAILABLE"));
			return;
		}
		const auto guard = QPointer<CatalogDialog>(this);
		const auto download = std::make_shared<TelegramFileDownloadTask>(
			&session->downloader(), _channelFiles[index].location,
			_channelFiles[index].size,
			[guard, callback = std::move(callback)](QByteArray bytes,
					QString error) mutable {
			if (!guard) return;
			auto task = guard->_activeTelegramDownload;
			QTimer::singleShot(0, guard, [guard, task] {
				if (guard && guard->_activeTelegramDownload == task) {
					guard->_activeTelegramDownload.reset();
				}
			});
			callback(std::move(bytes), std::move(error));
		});
		_activeTelegramDownload = download;
		download->start();
	}

	void inspectChannelFiles(Main::Session *session, const QString &username,
		quint64 generation, int index) {
		if (generation != _requestGeneration) return;
		if (index >= _channelFiles.size()) {
			_status->setText(QStringLiteral("@%1: найдено плагинов — %2")
				.arg(username).arg(_plugins->count()));
			return;
		}
		_status->setText(QStringLiteral("Проверяю файл %1 из %2…")
			.arg(index + 1).arg(_channelFiles.size()));
		const auto guard = QPointer<CatalogDialog>(this);
		downloadTelegramFile(session, index,
			[guard, session, username, generation, index](QByteArray bytes,
					QString error) mutable {
			if (!guard || generation != guard->_requestGeneration) return;
			if (!error.isEmpty()) {
				guard->inspectChannelFiles(session, username, generation, index + 1);
				return;
			}
			const auto suffix = TelegramPluginSuffix(guard->_channelFiles[index].name);
			const auto directory = QDir(guard->_workingDirectory).filePath(
				QStringLiteral("tdata/ayu/plugins/.review"));
			QDir().mkpath(directory);
			const auto path = QDir(directory).filePath(QStringLiteral("channel-scan-%1.%2")
				.arg(QUuid::createUuid().toString(QUuid::WithoutBraces), suffix));
			QSaveFile file(path);
			if (!file.open(QIODevice::WriteOnly) || file.write(bytes) != bytes.size()
				|| !file.commit()) {
				guard->inspectChannelFiles(session, username, generation, index + 1);
				return;
			}
			if (!guard->_manager->inspect(path,
					[guard, session, username, generation, index, path](QJsonObject response) {
					QFile::remove(path);
					if (!guard || generation != guard->_requestGeneration) return;
					if (response.value(QStringLiteral("ok")).toBool()) {
						const auto inspection = response.value(QStringLiteral("result")).toObject();
						const auto metadata = inspection.value(QStringLiteral("metadata")).toObject();
						const auto id = metadata.value(QStringLiteral("id")).toString();
						const auto version = metadata.value(QStringLiteral("version")).toString();
						if (!id.isEmpty() && !version.isEmpty()
							&& !guard->_channelPluginIds.contains(id)) {
							guard->_channelPluginIds.insert(id);
							auto item = new QListWidgetItem(QStringLiteral("%1  ·  %2  ·  %3")
								.arg(metadata.value(QStringLiteral("name")).toString(id), version,
									metadata.value(QStringLiteral("author")).toString(
										QStringLiteral("автор не указан"))), guard->_plugins);
							item->setToolTip(metadata.value(QStringLiteral("description")).toString());
							item->setData(Qt::UserRole, metadata);
							item->setData(Qt::UserRole + 1, index);
							item->setData(Qt::UserRole + 2, true);
							item->setSizeHint(QSize(0,
								metadata.value(QStringLiteral("description")).toString().isEmpty()
									? 72 : 98));
							guard->_plugins->setItemWidget(item, CreatePluginCatalogCard(
								guard->_plugins,
								metadata.value(QStringLiteral("name")).toString(id),
								version,
								metadata.value(QStringLiteral("author")).toString(
									QStringLiteral("Автор не указан")),
								metadata.value(QStringLiteral("description")).toString()));
						}
					}
					guard->inspectChannelFiles(session, username, generation, index + 1);
				})) {
				QFile::remove(path);
				guard->inspectChannelFiles(session, username, generation, index + 1);
			}
		});
	}

	void fetchIndex(const QUrl &indexUrl, quint64 generation, bool allowMirror) {
		QNetworkRequest request(indexUrl);
		request.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::NoLessSafeRedirectPolicy);
		auto reply = _network.get(request);
		reply->setReadBufferSize(64 * 1024);
		auto bytes = std::make_shared<QByteArray>();
		connect(reply, &QNetworkReply::readyRead, this, [reply, bytes] {
			bytes->append(reply->readAll());
			if (bytes->size() > 1024 * 1024) reply->abort();
		});
		connect(reply, &QNetworkReply::finished, this, [this, reply, indexUrl, generation, bytes, allowMirror] {
			bytes->append(reply->readAll());
			const auto networkError = reply->error();
			const auto errorText = reply->errorString();
			reply->deleteLater();
			if (generation != _requestGeneration) return;
			if (bytes->size() > 1024 * 1024) {
				_status->setText(QStringLiteral("Индекс больше 1 МиБ."));
				return;
			}
			if (networkError != QNetworkReply::NoError) {
				const auto mirror = allowMirror ? GitHubMirrorIndexUrl(indexUrl) : QUrl();
				if (mirror.isValid() && !mirror.isEmpty()) {
					_status->setText(QStringLiteral("raw.githubusercontent.com недоступен, пробую jsDelivr…"));
					fetchIndex(mirror, generation, false);
					return;
				}
				_status->setText(QStringLiteral("Ошибка загрузки: ") + errorText);
				return;
			}
			QJsonParseError error;
			const auto document = QJsonDocument::fromJson(*bytes, &error);
			if (error.error != QJsonParseError::NoError || !document.isObject()) {
				_status->setText(QStringLiteral("Некорректный JSON индекса: ") + error.errorString());
				return;
			}
			const auto root = document.object();
			if (root.value(QStringLiteral("schema")).toInt(-1) != 1
				|| root.value(QStringLiteral("name")).toString().isEmpty()
				|| !root.value(QStringLiteral("plugins")).isArray()) {
				_status->setText(QStringLiteral("Неподдерживаемая версия схемы индекса."));
				return;
			}
			const auto entries = root.value(QStringLiteral("plugins")).toArray();
			if (entries.size() > 2000) {
				_status->setText(QStringLiteral("В индексе слишком много плагинов."));
				return;
			}
			_status->setText(root.value(QStringLiteral("name")).toString(QStringLiteral("Репозиторий"))
				+ (root.value(QStringLiteral("description")).toString().isEmpty() ? QString()
					: QStringLiteral(" — ") + root.value(QStringLiteral("description")).toString()));
			QSet<QString> ids;
			for (const auto &entryValue : entries) {
				const auto entry = entryValue.toObject();
				const auto id = entry.value(QStringLiteral("id")).toString();
				const auto name = entry.value(QStringLiteral("name")).toString();
				const auto file = entry.value(QStringLiteral("file")).toString();
				const auto hash = entry.value(QStringLiteral("sha256")).toString();
				const auto sizeValue = entry.value(QStringLiteral("size"));
				if (!sizeValue.isDouble()) continue;
				const auto rawSize = sizeValue.toDouble();
			if (rawSize < 1 || rawSize > 10 * 1024 * 1024
				|| rawSize != std::floor(rawSize)) continue;
				const auto size = qint64(rawSize);
				if (!QRegularExpression(QStringLiteral("^[A-Za-z0-9_.-]{1,128}$")).match(id).hasMatch()
					|| ids.contains(id)
					|| name.isEmpty() || entry.value(QStringLiteral("version")).toString().isEmpty()
					|| file.isEmpty() || !QRegularExpression(QStringLiteral("^[0-9a-f]{64}$")).match(hash).hasMatch()
					|| size <= 0 || size > 10 * 1024 * 1024) continue;
				QUrl fileUrl;
				if (QUrl(file).isRelative()) {
					fileUrl = indexUrl.resolved(QUrl(file));
				} else {
					fileUrl = QUrl(file);
				}
				if (!fileUrl.isValid() || fileUrl.scheme() != QStringLiteral("https")
					|| fileUrl.host().isEmpty() || !fileUrl.userInfo().isEmpty()) continue;
				const auto suffix = PluginSuffix(fileUrl.path());
				if (suffix.isEmpty()) continue;
				if ((suffix == QStringLiteral("plugin") || suffix == QStringLiteral("py"))
					&& size > 2 * 1024 * 1024) continue;
				ids.insert(id);
				auto item = new QListWidgetItem(QStringLiteral("%1  ·  %2  ·  %3")
					.arg(name, entry.value(QStringLiteral("version")).toString(),
						entry.value(QStringLiteral("author")).toString(QStringLiteral("автор не указан"))), _plugins);
				const auto description = entry.value(QStringLiteral("description")).toString();
				const auto version = entry.value(QStringLiteral("version")).toString();
				const auto author = entry.value(QStringLiteral("author")).toString(
					QStringLiteral("Автор не указан"));
				const auto installed = _installedPlugins.value(id).toObject();
				const auto installedVersion = installed.value(QStringLiteral("metadata"))
					.toObject().value(QStringLiteral("version")).toString();
				const auto updateAvailable = !installed.isEmpty()
					&& IsPluginVersionNewer(version, installedVersion);
				if (updateAvailable) {
					item->setText(QStringLiteral("Обновить  ·  %1  ·  %2 → %3")
						.arg(name, installedVersion, version));
					item->setData(Qt::UserRole + 3, true);
				}
				item->setData(Qt::UserRole + 4, installed);
				item->setToolTip(description);
				item->setData(Qt::UserRole, entry);
				item->setData(Qt::UserRole + 1, fileUrl.toString(QUrl::FullyEncoded));
				item->setSizeHint(QSize(0, description.isEmpty() ? 72 : 98));
				_plugins->setItemWidget(item, CreatePluginCatalogCard(
					_plugins, name, version, author, description));
			}
		});
	}

	void installTelegramSelected(QListWidgetItem *item) {
		bool indexValid = false;
		const auto index = item->data(Qt::UserRole + 1).toInt(&indexValid);
		const auto expectedMetadata = item->data(Qt::UserRole).toJsonObject();
		if (!indexValid || index < 0 || index >= _channelFiles.size()) {
			showError(QStringLiteral("Файл плагина больше не доступен в каталоге."));
			return;
		}
		if (!Core::App().domain().started()) {
			showError(QStringLiteral("Telegram-сессия недоступна."));
			return;
		}
		const auto session = Core::App().activeAccount().maybeSession();
		if (!session) {
			showError(QStringLiteral("Активная Telegram-сессия недоступна."));
			return;
		}
		_status->setText(QStringLiteral("Загружаю %1…")
			.arg(_channelFiles[index].name));
		const auto guard = QPointer<CatalogDialog>(this);
		downloadTelegramFile(session, index,
			[guard, expectedMetadata, index](QByteArray bytes, QString error) {
			if (!guard) return;
			if (!error.isEmpty()) {
				guard->showError(QStringLiteral("Не удалось загрузить файл из Telegram: ") + error);
				return;
			}
			const auto suffix = TelegramPluginSuffix(guard->_channelFiles[index].name);
			const auto id = expectedMetadata.value(QStringLiteral("id")).toString();
			const auto version = expectedMetadata.value(QStringLiteral("version")).toString();
			const auto hash = QString::fromLatin1(
				QCryptographicHash::hash(bytes, QCryptographicHash::Sha256).toHex());
			const auto directory = QDir(guard->_workingDirectory).filePath(
				QStringLiteral("tdata/ayu/plugins/.review"));
			QDir().mkpath(directory);
			const auto reviewPath = QDir(directory).filePath(QStringLiteral("%1-%2.%3")
				.arg(id, QUuid::createUuid().toString(QUuid::WithoutBraces), suffix));
			QSaveFile file(reviewPath);
			if (!file.open(QIODevice::WriteOnly) || file.write(bytes) != bytes.size()
				|| !file.commit()) {
				guard->showError(QStringLiteral("Не удалось подготовить файл плагина: ")
					+ file.errorString());
				return;
			}
			if (!guard->_manager->inspect(reviewPath,
					[guard, expectedMetadata, reviewPath, bytes, suffix, hash](QJsonObject response) {
					QFile::remove(reviewPath);
					if (!guard) return;
					if (!response.value(QStringLiteral("ok")).toBool()) {
						guard->showError(response.value(QStringLiteral("error")).toString(
							QStringLiteral("Не удалось проверить плагин.")));
						return;
					}
					const auto inspection = response.value(QStringLiteral("result")).toObject();
					const auto metadata = inspection.value(QStringLiteral("metadata")).toObject();
					if (metadata.value(QStringLiteral("id")).toString()
							!= expectedMetadata.value(QStringLiteral("id")).toString()
						|| metadata.value(QStringLiteral("version")).toString()
							!= expectedMetadata.value(QStringLiteral("version")).toString()) {
						guard->showError(QStringLiteral("Файл канала изменился после загрузки в каталог."));
						return;
					}
					auto prompt = QStringLiteral("Установить «%1» версии %2 из Telegram-канала @%3?\n\nПлагин — исполняемый код. Устанавливайте только плагины, которым доверяете.\nSHA-256: %4")
						.arg(metadata.value(QStringLiteral("name")).toString(
							metadata.value(QStringLiteral("id")).toString()),
							metadata.value(QStringLiteral("version")).toString(),
							guard->_selectedTelegramUsername, hash);
					QStringList warnings;
					for (const auto &warning : inspection.value(QStringLiteral("warnings")).toArray()) {
						warnings.push_back(warning.toString());
					}
					for (const auto &warning : inspection.value(
							QStringLiteral("compatibility_warnings")).toArray()) {
						warnings.push_back(warning.toString());
					}
					if (warnings.isEmpty()) {
						prompt += QStringLiteral("\n\nПроверка метаданных не нашла предупреждений. Это не является аудитом безопасности кода.");
					} else {
						prompt += QStringLiteral("\n\nЗамечания анализа:\n• ")
							+ warnings.join(QStringLiteral("\n• "));
					}
					if (QMessageBox::warning(guard, QStringLiteral("Проверка плагина"), prompt,
						QMessageBox::Yes | QMessageBox::Cancel,
						QMessageBox::Cancel) != QMessageBox::Yes) return;
					const auto path = QDir(guard->_workingDirectory).filePath(
						QStringLiteral("tdata/ayu/plugins/downloaded/%1.%2").arg(
							metadata.value(QStringLiteral("id")).toString(), suffix));
					QDir().mkpath(QFileInfo(path).absolutePath());
					QSaveFile installed(path);
					if (!installed.open(QIODevice::WriteOnly)
						|| installed.write(bytes) != bytes.size() || !installed.commit()) {
						guard->showError(QStringLiteral("Не удалось сохранить плагин: ")
							+ installed.errorString());
						return;
					}
					if (!guard->_manager->registerPlugin(path, [guard](QJsonObject registered) {
						if (!guard || !guard->check(registered)) return;
						QMessageBox::information(guard, QStringLiteral("Плагины"),
							QStringLiteral("Плагин установлен. Включите его в списке плагинов; при необходимости runtime загрузит совместимые Python-зависимости."));
						if (guard->_installed) guard->_installed();
					})) guard->showError(QStringLiteral("Процесс плагинов не запущен."));
				})) {
				QFile::remove(reviewPath);
				guard->showError(QStringLiteral("Процесс плагинов не запущен."));
			}
		});
	}

	void installSelected() {
		const auto item = _plugins->currentItem();
		if (!item) return;
		if (item->data(Qt::UserRole + 2).toBool()) {
			installTelegramSelected(item);
			return;
		}
		const auto entry = item->data(Qt::UserRole).toJsonObject();
		const auto name = entry.value(QStringLiteral("name")).toString();
		const auto update = item->data(Qt::UserRole + 3).toBool();
		const auto installedPlugin = item->data(Qt::UserRole + 4).toJsonObject();
		const auto installedVersion = installedPlugin.value(QStringLiteral("metadata"))
			.toObject().value(QStringLiteral("version")).toString();
		auto prompt = update
			? QStringLiteral("Обновить «%1» с %2 до %3?\n\nПлагин — исполняемый код. Устанавливайте только плагины, которым доверяете.\nSHA-256: %4")
				.arg(name, installedVersion, entry.value(QStringLiteral("version")).toString(),
					entry.value(QStringLiteral("sha256")).toString())
			: QStringLiteral("Установить «%1» от %2?\n\nПлагин — исполняемый код. Устанавливайте только плагины, которым доверяете.\nSHA-256: %3")
				.arg(name, entry.value(QStringLiteral("author")).toString(QStringLiteral("неизвестный автор")),
					entry.value(QStringLiteral("sha256")).toString());
		QStringList requirements;
		const auto requirementValue = entry.value(QStringLiteral("requirements"));
		if (requirementValue.isArray()) {
			for (const auto &requirement : requirementValue.toArray()) {
				if (requirement.isString()) requirements.push_back(requirement.toString());
			}
		} else if (requirementValue.isString()) {
			requirements = requirementValue.toString().split(',', Qt::SkipEmptyParts);
			for (auto &requirement : requirements) requirement = requirement.trimmed();
		}
		if (!requirements.isEmpty()) {
			prompt += QStringLiteral("\n\nСовместимые wheels-зависимости PyPI, которые runtime загрузит при включении:\n• ")
				+ requirements.join(QStringLiteral("\n• "));
		}
		const auto url = QUrl(item->data(Qt::UserRole + 1).toString());
		const auto expectedSize = entry.value(QStringLiteral("size")).toVariant().toLongLong();
		const auto suffix = PluginSuffix(url.path());
		const auto maxSize = (suffix == QStringLiteral("plugin") || suffix == QStringLiteral("py"))
			? 2 * 1024 * 1024 : 10 * 1024 * 1024;
		if (expectedSize <= 0 || expectedSize > maxSize) { showError(QStringLiteral("Размер превышает лимит формата плагина.")); return; }
		QNetworkRequest request(url);
		request.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::NoLessSafeRedirectPolicy);
		auto reply = _network.get(request);
		reply->setReadBufferSize(64 * 1024);
		auto bytes = std::make_shared<QByteArray>();
		connect(reply, &QNetworkReply::readyRead, this, [reply, bytes, expectedSize] {
			bytes->append(reply->readAll());
			if (bytes->size() > expectedSize) reply->abort();
		});
		connect(reply, &QNetworkReply::finished, this, [this, reply, entry, suffix,
				expectedSize, prompt, bytes, update, installedPlugin] {
			bytes->append(reply->readAll());
			const auto networkError = reply->error();
			const auto errorText = reply->errorString();
			reply->deleteLater();
			if (networkError != QNetworkReply::NoError) { showError(QStringLiteral("Ошибка загрузки: ") + errorText); return; }
			if (bytes->size() != expectedSize) { showError(QStringLiteral("Размер файла не совпадает с индексом.")); return; }
			const auto actualHash = QCryptographicHash::hash(*bytes, QCryptographicHash::Sha256).toHex();
			if (QString::fromLatin1(actualHash) != entry.value(QStringLiteral("sha256")).toString()) {
				showError(QStringLiteral("SHA-256 файла не совпадает с индексом.")); return;
			}
			const auto id = entry.value(QStringLiteral("id")).toString();
			const auto directory = QDir(_workingDirectory).filePath(
				QStringLiteral("tdata/ayu/plugins/.review"));
			QDir().mkpath(directory);
			const auto reviewPath = QDir(directory).filePath(QStringLiteral("%1-%2.%3")
				.arg(id, QUuid::createUuid().toString(QUuid::WithoutBraces), suffix));
			QSaveFile file(reviewPath);
			if (!file.open(QIODevice::WriteOnly) || file.write(*bytes) != bytes->size() || !file.commit()) {
				showError(QStringLiteral("Не удалось сохранить плагин: ") + file.errorString()); return;
			}
			const auto guard = QPointer<CatalogDialog>(this);
			if (!_manager->inspect(reviewPath, [guard, entry, suffix, reviewPath,
					prompt, update, installedPlugin](QJsonObject response) {
				if (!guard) { QFile::remove(reviewPath); return; }
				if (!response.value(QStringLiteral("ok")).toBool()) {
					QFile::remove(reviewPath);
					guard->showError(response.value(QStringLiteral("error")).toString(QStringLiteral("Не удалось проверить плагин.")));
					return;
				}
				const auto inspection = response.value(QStringLiteral("result")).toObject();
				const auto metadata = inspection
					.value(QStringLiteral("metadata")).toObject();
				if (metadata.value(QStringLiteral("id")).toString() != entry.value(QStringLiteral("id")).toString()
					|| metadata.value(QStringLiteral("version")).toString() != entry.value(QStringLiteral("version")).toString()) {
					QFile::remove(reviewPath);
					guard->showError(QStringLiteral("ID или версия в файле не совпадает с индексом.")); return;
				}
				QString review = prompt + QStringLiteral("\n\nИмпорты: ");
				QStringList imports;
				for (const auto &module : inspection.value(QStringLiteral("imports")).toArray()) {
					imports.push_back(module.toString());
				}
				review += imports.isEmpty() ? QStringLiteral("нет") : imports.join(QStringLiteral(", "));
				QStringList warnings;
				for (const auto &warning : inspection.value(QStringLiteral("warnings")).toArray()) {
					warnings.push_back(warning.toString());
				}
				for (const auto &warning : inspection.value(
						QStringLiteral("compatibility_warnings")).toArray()) {
					warnings.push_back(warning.toString());
				}
				if (warnings.isEmpty()) {
					review += QStringLiteral("\n\nПроверка метаданных не нашла предупреждений. Это не является аудитом безопасности кода.");
				} else {
					review += QStringLiteral("\n\nЗамечания анализа:\n• ")
						+ warnings.join(QStringLiteral("\n• "));
				}
				if (QMessageBox::warning(guard, QStringLiteral("Проверка плагина"), review,
					QMessageBox::Yes | QMessageBox::Cancel, QMessageBox::Cancel) != QMessageBox::Yes) {
					QFile::remove(reviewPath);
					return;
				}
				const auto path = QDir(guard->_workingDirectory).filePath(
					update
						? QStringLiteral("tdata/ayu/plugins/downloaded/%1-%2.%3").arg(
							entry.value(QStringLiteral("id")).toString(),
							QUuid::createUuid().toString(QUuid::WithoutBraces), suffix)
						: QStringLiteral("tdata/ayu/plugins/downloaded/%1.%2").arg(
							entry.value(QStringLiteral("id")).toString(), suffix));
				QDir().mkpath(QFileInfo(path).absolutePath());
				QFile reviewed(reviewPath);
				if (!reviewed.open(QIODevice::ReadOnly)) {
					QFile::remove(reviewPath);
					guard->showError(QStringLiteral("Не удалось открыть проверенный файл.")); return;
				}
				const auto reviewedBytes = reviewed.readAll();
				reviewed.close();
				QFile::remove(reviewPath);
				QSaveFile installedFile(path);
				if (!installedFile.open(QIODevice::WriteOnly) || installedFile.write(reviewedBytes) != reviewedBytes.size()
					|| !installedFile.commit()) {
					guard->showError(QStringLiteral("Не удалось сохранить плагин: ") + installedFile.errorString()); return;
				}
				auto callback = [guard, update, installedPlugin, path](QJsonObject registered) {
					if (!guard) {
						QFile::remove(path);
						return;
					}
					if (!guard->check(registered)) {
						QFile::remove(path);
						return;
					}
					if (update) {
						const auto oldPath = QFileInfo(installedPlugin.value(
							QStringLiteral("path")).toString()).absoluteFilePath();
						const auto managedPath = QDir(guard->_workingDirectory).filePath(
							QStringLiteral("tdata/ayu/plugins/downloaded"));
						const auto managedPrefix = QDir::cleanPath(managedPath)
							+ QDir::separator();
						if (oldPath.startsWith(managedPrefix, Qt::CaseInsensitive)) {
							QFile::remove(oldPath);
						}
					}
					QMessageBox::information(guard, QStringLiteral("Плагины"),
						update
							? QStringLiteral("Обновление установлено. Включите новую версию в списке плагинов.")
							: QStringLiteral("Плагин установлен. Включите его в списке плагинов; при необходимости runtime загрузит совместимые Python-зависимости."));
					if (guard->_installed) guard->_installed();
				};
				const auto queued = update
					? (installedPlugin.value(QStringLiteral("enabled")).toBool()
						? guard->_manager->disable(entry.value(QStringLiteral("id")).toString(),
							[guard, path, callback = std::move(callback)](
									QJsonObject disabled) mutable {
								if (!guard || !guard->check(disabled)) {
									QFile::remove(path);
									return;
								}
								if (!guard->_manager->updatePlugin(path,
										std::move(callback))) {
									QFile::remove(path);
									guard->showError(QStringLiteral("Процесс плагинов не запущен."));
								}
							})
						: guard->_manager->updatePlugin(path, std::move(callback)))
					: guard->_manager->registerPlugin(path, std::move(callback));
				if (!queued) {
					QFile::remove(path);
					guard->showError(QStringLiteral("Процесс плагинов не запущен."));
				}
			})) {
				QFile::remove(reviewPath);
				showError(QStringLiteral("Процесс плагинов не запущен."));
			}
		});
	}

	bool check(const QJsonObject &response) {
		if (response.value(QStringLiteral("ok")).toBool()) return true;
		showError(response.value(QStringLiteral("error")).toString(QStringLiteral("Неизвестная ошибка")));
		return false;
	}

	void showError(const QString &error) {
		QMessageBox::warning(this, QStringLiteral("Каталог плагинов"), error);
	}

	Manager *_manager = nullptr;
	QString _workingDirectory;
	std::function<void()> _installed;
	QNetworkAccessManager _network;
	QComboBox *_repositories = nullptr;
	QListWidget *_plugins = nullptr;
	QLabel *_status = nullptr;
	QJsonObject _installedPlugins;
	QStringList _repositoryUrls;
	QString _selectedTelegramUsername;
	QVector<TelegramPluginFile> _channelFiles;
	QSet<QString> _channelPluginIds;
	std::shared_ptr<TelegramFileDownloadTask> _activeTelegramDownload;
	int _requestGeneration = 0;
};

class PluginLayoutChangeFilter final : public QObject {
public:
	using Callback = std::function<void(QJsonArray)>;
	explicit PluginLayoutChangeFilter(QWidget *widget, Callback callback)
	: QObject(widget), _widget(widget), _callback(std::move(callback)),
		_previous(widget->pos(), QSize(0, 0)) {
	}

	bool eventFilter(QObject *watched, QEvent *event) override {
		if (watched != _widget) return false;
		auto current = _previous;
		if (event->type() == QEvent::Resize) {
			current.setSize(static_cast<QResizeEvent*>(event)->size());
		} else if (event->type() == QEvent::Move) {
			current.moveTo(static_cast<QMoveEvent*>(event)->pos());
		} else {
			return false;
		}
		if (current == _previous) return false;
		const auto old = _previous;
		_previous = current;
		const auto right = [](const QRect &rect) {
			return rect.left() + rect.width();
		};
		const auto bottom = [](const QRect &rect) {
			return rect.top() + rect.height();
		};
		auto values = QJsonArray();
		values.push_back(current.left());
		values.push_back(current.top());
		values.push_back(right(current));
		values.push_back(bottom(current));
		values.push_back(old.left());
		values.push_back(old.top());
		values.push_back(right(old));
		values.push_back(bottom(old));
		_callback(std::move(values));
		return false;
	}

private:
	QPointer<QWidget> _widget;
	Callback _callback;
	QRect _previous;
};

class Dialog final : public QDialog {
public:
	explicit Dialog(Manager *manager, QString workingDirectory)
	: _manager(manager), _workingDirectory(std::move(workingDirectory)) {
		setAttribute(Qt::WA_DeleteOnClose);
		setWindowTitle(QStringLiteral("Плагины"));
		setMinimumSize(640, 480);
		resize(760, 600);
		auto layout = new QVBoxLayout(this);
		layout->setContentsMargins(22, 20, 22, 18);
		layout->setSpacing(12);
		auto header = new QHBoxLayout();
		auto heading = new QVBoxLayout();
		auto title = new QLabel(QStringLiteral("Плагины"), this);
		title->setObjectName(QStringLiteral("pluginTitle"));
		auto subtitle = new QLabel(
			QStringLiteral("Совместимые плагины exteraGram"), this);
		subtitle->setObjectName(QStringLiteral("pluginSubtitle"));
		heading->setSpacing(2);
		heading->addWidget(title);
		heading->addWidget(subtitle);
		header->addLayout(heading, 1);
		auto add = new QPushButton(QStringLiteral("Установить"), this);
		add->setObjectName(QStringLiteral("primaryButton"));
		auto catalog = new QPushButton(QStringLiteral("Каталог"), this);
		header->addWidget(add);
		header->addWidget(catalog);
		layout->addLayout(header);
		_search = new QLineEdit(this);
		_search->setObjectName(QStringLiteral("pluginSearch"));
		_search->setClearButtonEnabled(true);
		_search->setPlaceholderText(QStringLiteral("Поиск по названию, автору или ID"));
		layout->addWidget(_search);
		_status = new QLabel(QStringLiteral("Загрузка списка плагинов…"), this);
		_status->setObjectName(QStringLiteral("pluginStatus"));
		_status->setWordWrap(true);
		layout->addWidget(_status);
		_list = new QListWidget(this);
		_list->setObjectName(QStringLiteral("pluginList"));
		_list->setFrameShape(QFrame::NoFrame);
		_list->setSpacing(8);
		_list->setUniformItemSizes(false);
		layout->addWidget(_list);
		auto buttons = new QHBoxLayout();
		auto actions = new QPushButton(QStringLiteral("Действия"), this);
		buttons->addStretch(1);
		buttons->addWidget(actions);
		layout->addLayout(buttons);
		ApplyPluginManagerStyle(this);
		connect(add, &QPushButton::clicked, this, [this] { addPlugin(); });
		connect(actions, &QPushButton::clicked, this, [this] { showActions(); });
		connect(catalog, &QPushButton::clicked, this, [this] {
			auto window = new CatalogDialog(_manager, _workingDirectory, [guard = QPointer<Dialog>(this)] {
				if (guard) guard->refresh();
			});
			window->show();
		});
		connect(_search, &QLineEdit::textChanged, this, [this](const QString &query) {
			const auto needle = query.trimmed();
			for (auto i = 0; i != _list->count(); ++i) {
				auto item = _list->item(i);
				item->setHidden(!item->data(Qt::UserRole + 1).toString()
					.contains(needle, Qt::CaseInsensitive));
			}
		});
	}

	void refresh() {
		auto guard = QPointer<Dialog>(this);
		if (!_manager->list([guard](QJsonObject response) {
			if (!guard || !guard->check(response)) return;
			guard->_list->clear();
			const auto entries = response.value(QStringLiteral("result")).toObject();
			auto enabledCount = 0;
			for (auto it = entries.begin(); it != entries.end(); ++it) {
				const auto entry = it.value().toObject();
				const auto metadata = entry.value(QStringLiteral("metadata")).toObject();
				const auto name = metadata.value(QStringLiteral("name")).toString(it.key());
				const auto enabled = entry.value(QStringLiteral("enabled")).toBool();
				if (enabled) ++enabledCount;
				const auto compatibilityWarnings = entry.value(
					QStringLiteral("compatibility_warnings")).toArray();
				auto item = new QListWidgetItem(guard->_list);
				item->setData(Qt::UserRole, it.key());
				const auto author = metadata.value(QStringLiteral("author")).toString(
					QStringLiteral("Автор не указан"));
				const auto version = metadata.value(QStringLiteral("version")).toString();
				const auto searchText = name + QLatin1Char(' ') + author
					+ QLatin1Char(' ') + it.key();
				item->setData(Qt::UserRole + 1, searchText);
				auto card = new QFrame(guard->_list);
				card->setObjectName(QStringLiteral("pluginCard"));
				auto row = new QHBoxLayout(card);
				row->setContentsMargins(14, 12, 14, 12);
				row->setSpacing(12);
				auto avatar = new QLabel(name.left(1).toUpper(), card);
				avatar->setAlignment(Qt::AlignCenter);
				avatar->setFixedSize(42, 42);
				avatar->setStyleSheet(QStringLiteral(
					"border-radius: 21px; font-size: 17px; font-weight: 600;"
					" background: %1; color: %2;").arg(
					guard->palette().color(QPalette::Highlight).name(),
					guard->palette().color(QPalette::HighlightedText).name()));
				row->addWidget(avatar);
				auto textColumn = new QVBoxLayout();
				textColumn->setSpacing(3);
				auto nameLabel = new QLabel(name, card);
				nameLabel->setStyleSheet(QStringLiteral("font-weight: 600; font-size: 14px;"));
				auto details = new QLabel(author
					+ (version.isEmpty() ? QString() : QStringLiteral("  ·  v") + version)
					+ QStringLiteral("  ·  ") + it.key(), card);
				details->setStyleSheet(QStringLiteral("color: %1;").arg(
					guard->palette().color(QPalette::PlaceholderText).name()));
				textColumn->addWidget(nameLabel);
				textColumn->addWidget(details);
				if (!compatibilityWarnings.isEmpty()) {
					auto warning = new QLabel(QStringLiteral("⚠ %1 предупреждений совместимости")
						.arg(compatibilityWarnings.size()), card);
					warning->setStyleSheet(QStringLiteral("color: #c47b00;"));
					textColumn->addWidget(warning);
				}
				row->addLayout(textColumn, 1);
				auto settings = new QPushButton(QStringLiteral("Настройки"), card);
				settings->setEnabled(enabled);
				row->addWidget(settings);
				auto toggle = new QCheckBox(
					enabled ? QStringLiteral("Включён") : QStringLiteral("Выключен"), card);
				toggle->setChecked(enabled);
				row->addWidget(toggle);
				connect(settings, &QPushButton::clicked, guard, [guard, id = it.key()] {
					if (guard) guard->showSettingsForId(id);
				});
				auto toggleGuard = QPointer<QCheckBox>(toggle);
				auto settingsGuard = QPointer<QPushButton>(settings);
				connect(toggle, &QCheckBox::toggled, guard,
					[guard, id = it.key(), toggleGuard, settingsGuard](bool checked) {
						if (!guard || !toggleGuard || !settingsGuard) return;
						toggleGuard->setText(checked
							? QStringLiteral("Включён") : QStringLiteral("Выключен"));
						const auto settingsWasEnabled = settingsGuard->isEnabled();
						auto restoreState = [toggleGuard, settingsGuard, checked,
								settingsWasEnabled] {
							if (!toggleGuard || !settingsGuard) return;
							QSignalBlocker blocker(toggleGuard);
							toggleGuard->setChecked(!checked);
							toggleGuard->setText(checked
								? QStringLiteral("Выключен") : QStringLiteral("Включён"));
							toggleGuard->setEnabled(true);
							settingsGuard->setEnabled(settingsWasEnabled);
						};
						toggleGuard->setEnabled(false);
						settingsGuard->setEnabled(false);
						auto finished = [guard, restoreState](QJsonObject result) {
							if (!guard) return;
							if (!guard->check(result)) {
								restoreState();
								return;
							}
							guard->refresh();
						};
						const auto accepted = checked
							? guard->_manager->enable(id, finished)
							: guard->_manager->disable(id, finished);
						if (!accepted) {
							restoreState();
							QMessageBox::warning(guard, QStringLiteral("Плагины"),
								QStringLiteral("Процесс плагинов не запущен."));
						}
					});
				auto tooltip = entry.value(QStringLiteral("path")).toString();
				for (const auto &warning : compatibilityWarnings) {
					tooltip += QStringLiteral("\n• ") + warning.toString();
				}
				item->setToolTip(tooltip);
				item->setSizeHint(QSize(0, compatibilityWarnings.isEmpty() ? 74 : 94));
				guard->_list->setItemWidget(item, card);
			}
			guard->_status->setText(QStringLiteral("%1 плагинов  ·  %2 включено")
				.arg(entries.size()).arg(enabledCount));
			if (entries.isEmpty()) {
				auto item = new QListWidgetItem(
					QStringLiteral("Плагинов пока нет. Установите файл или откройте каталог."),
					guard->_list);
				item->setFlags(Qt::NoItemFlags);
				item->setData(Qt::UserRole + 1, QString());
			}
			const auto needle = guard->_search->text().trimmed();
			for (auto i = 0; i != guard->_list->count(); ++i) {
				auto item = guard->_list->item(i);
				item->setHidden(!item->data(Qt::UserRole + 1).toString()
					.contains(needle, Qt::CaseInsensitive));
			}
		})) {
			showError(QStringLiteral("Процесс плагинов не запущен."));
		}
	}

	void showPluginSettings(const QString &id) {
		showSettingsForId(id);
	}

private:
	bool check(const QJsonObject &response) {
		if (response.value(QStringLiteral("ok")).toBool()) return true;
		showError(response.value(QStringLiteral("error")).toString(QStringLiteral("Неизвестная ошибка")));
		return false;
	}

	void showError(const QString &error) {
		QMessageBox::warning(this, QStringLiteral("Плагины"), error);
	}

	void addPlugin() {
		const auto choice = QMessageBox::question(this,
			QStringLiteral("Добавить плагин"),
			QStringLiteral("Выберите файл плагина или распакованную папку Elyx."),
			QMessageBox::Yes | QMessageBox::No | QMessageBox::Cancel,
			QMessageBox::Yes);
		if (choice == QMessageBox::Cancel) return;
		const auto path = (choice == QMessageBox::Yes)
			? QFileDialog::getOpenFileName(this, QStringLiteral("Выберите плагин"), {},
				QStringLiteral("Плагины exteraGram (*.plugin *.py *.elyx *.eaf *.elyx.zip *.eaf.zip)"))
			: QFileDialog::getExistingDirectory(this,
				QStringLiteral("Выберите распакованную папку Elyx"));
		if (path.isEmpty()) return;
		auto guard = QPointer<Dialog>(this);
		if (!_manager->registerPlugin(path, [guard](QJsonObject response) {
			if (!guard || !guard->check(response)) return;
			const auto inspection = response.value(QStringLiteral("result")).toObject()
				.value(QStringLiteral("inspection")).toObject();
			const auto warnings = inspection.value(
				QStringLiteral("compatibility_warnings")).toArray();
			if (!warnings.isEmpty()) {
				auto lines = QStringList();
				for (const auto &warning : warnings) lines.push_back(warning.toString());
				QMessageBox::warning(guard, QStringLiteral("Ограничения совместимости"),
					QStringLiteral("Статический анализ нашёл Android API, для которых нет host bridge:\n• ")
						+ lines.join(QStringLiteral("\n• ")));
			}
			guard->refresh();
		})) showError(QStringLiteral("Процесс плагинов не запущен."));
	}

	void showSettingsForId(const QString &id,
			QList<int> subFragmentPath = {}, QWidget *parent = nullptr) {
		auto guard = QPointer<Dialog>(this);
		auto parentGuard = QPointer<QWidget>(parent);
		const auto renderSettings = [guard, id, subFragmentPath, parentGuard](QJsonObject response) {
			if (!guard || !guard->check(response)) return;
			auto window = new QDialog(parentGuard
				? parentGuard.data()
				: static_cast<QWidget*>(guard.data()));
			window->setAttribute(Qt::WA_DeleteOnClose);
			window->setWindowTitle(QStringLiteral("Настройки плагина"));
			window->resize(480, 520);
			auto outer = new QVBoxLayout(window);
			auto scroll = new QScrollArea(window);
			scroll->setWidgetResizable(true);
			auto content = new QWidget(scroll);
			auto layout = new QVBoxLayout(content);
			const auto rows = response.value(QStringLiteral("result")).toArray();
			auto invokeCustomView = [guard, id, subFragmentPath](int rowIndex,
				QList<int> path, const QString &action, QJsonValue value = {}) {
				if (!guard) return;
				Instance()->invokeCustomSettingViewAction(id, rowIndex,
					std::move(path), action, std::move(value),
					[guard](QJsonObject result) {
						if (guard) guard->check(result);
					}, subFragmentPath);
			};
			auto installSettingLongClick = [guard, id, subFragmentPath](QWidget *widget,
					int rowIndex) {
				if (!widget) return;
				widget->setContextMenuPolicy(Qt::CustomContextMenu);
				QObject::connect(widget, &QWidget::customContextMenuRequested,
					widget, [guard, id, rowIndex, subFragmentPath](const QPoint&) {
						if (!guard) return;
						Instance()->invokeSettingAction(id, rowIndex, true,
							[guard](QJsonObject result) {
								if (guard) guard->check(result);
							}, subFragmentPath);
					});
			};
			std::function<QWidget*(const QJsonObject&, QList<int>, int&, int, int)> buildCustomView;
			buildCustomView = [content, invokeCustomView, &buildCustomView](
					const QJsonObject &spec, QList<int> path, int &count, int depth,
					int rowIndex) -> QWidget* {
				if (depth > 32 || ++count > 512) return nullptr;
				const auto type = spec.value(QStringLiteral("type")).toString();
				auto widget = static_cast<QWidget*>(nullptr);
				auto childLayout = static_cast<QBoxLayout*>(nullptr);
				if (type == QStringLiteral("linear_layout")
					|| type == QStringLiteral("frame_layout")) {
					widget = new QWidget(content);
					childLayout = type == QStringLiteral("linear_layout")
						&& spec.value(QStringLiteral("orientation")).toInt() == 0
						? static_cast<QBoxLayout*>(new QHBoxLayout(widget))
						: static_cast<QBoxLayout*>(new QVBoxLayout(widget));
					const auto padding = spec.value(QStringLiteral("padding")).toArray();
					if (padding.size() == 4) {
						childLayout->setContentsMargins(padding.at(0).toInt(),
							padding.at(1).toInt(), padding.at(2).toInt(),
							padding.at(3).toInt());
					}
					childLayout->setSpacing(0);
					const auto children = spec.value(QStringLiteral("children")).toArray();
					for (auto i = 0; i != children.size(); ++i) {
						auto childPath = path;
						childPath.push_back(i);
						const auto childSpec = children.at(i).toObject();
						auto child = buildCustomView(childSpec,
							std::move(childPath), count, depth + 1, rowIndex);
						if (child) {
							const auto layoutSpec = childSpec.value(QStringLiteral("layout")).toObject();
							const auto margins = layoutSpec.value(QStringLiteral("margins")).toArray();
							if (margins.size() == 4 && (margins.at(0).toInt()
								|| margins.at(1).toInt() || margins.at(2).toInt()
								|| margins.at(3).toInt())) {
								auto wrapper = new QWidget(widget);
								auto wrapperLayout = new QVBoxLayout(wrapper);
								wrapperLayout->setContentsMargins(margins.at(0).toInt(),
									margins.at(1).toInt(), margins.at(2).toInt(),
									margins.at(3).toInt());
								wrapperLayout->setSpacing(0);
								wrapperLayout->addWidget(child);
								child = wrapper;
							}
							const auto gravity = layoutSpec.value(QStringLiteral("gravity")).toInt();
							auto alignment = Qt::Alignment();
							if ((gravity & 0x7) == 1) alignment |= Qt::AlignHCenter;
							else if ((gravity & 0x7) == 3) alignment |= Qt::AlignLeft;
							else if ((gravity & 0x7) == 5) alignment |= Qt::AlignRight;
							if ((gravity & 0x70) == 0x10) alignment |= Qt::AlignVCenter;
							else if ((gravity & 0x70) == 0x50) alignment |= Qt::AlignBottom;
							else if ((gravity & 0x70) == 0x30) alignment |= Qt::AlignTop;
							const auto weight = qMax(0,
								int(layoutSpec.value(QStringLiteral("weight")).toDouble()));
							childLayout->addWidget(child, weight, alignment);
						}
					}
				} else if (type == QStringLiteral("scroll_view")
					|| type == QStringLiteral("horizontal_scroll_view")) {
					auto scroll = new QScrollArea(content);
					scroll->setWidgetResizable(true);
					scroll->setHorizontalScrollBarPolicy(
						type == QStringLiteral("horizontal_scroll_view")
							? Qt::ScrollBarAsNeeded
							: Qt::ScrollBarAlwaysOff);
					if (spec.value(QStringLiteral("scroll_listener")).toBool()) {
						auto previousX = std::make_shared<int>(0);
						auto previousY = std::make_shared<int>(0);
						const auto reportScroll = [path, invokeCustomView, rowIndex,
							scroll, previousX, previousY] {
							const auto x = scroll->horizontalScrollBar()->value();
							const auto y = scroll->verticalScrollBar()->value();
							const auto oldX = *previousX;
							const auto oldY = *previousY;
							*previousX = x;
							*previousY = y;
							if (x == oldX && y == oldY) return;
							auto values = QJsonArray();
							values.push_back(x);
							values.push_back(y);
							values.push_back(oldX);
							values.push_back(oldY);
							values.push_back(scroll->viewport()->width());
							values.push_back(scroll->viewport()->height());
							invokeCustomView(rowIndex, path,
								QStringLiteral("scroll"), values);
						};
						QObject::connect(scroll->horizontalScrollBar(),
							&QScrollBar::valueChanged, scroll,
							[reportScroll](int) { reportScroll(); });
						QObject::connect(scroll->verticalScrollBar(),
							&QScrollBar::valueChanged, scroll,
							[reportScroll](int) { reportScroll(); });
					}
					const auto children = spec.value(QStringLiteral("children")).toArray();
					if (!children.isEmpty()) {
						auto childPath = path;
						childPath.push_back(0);
						if (auto child = buildCustomView(children.at(0).toObject(),
								std::move(childPath), count, depth + 1, rowIndex)) {
							scroll->setWidget(child);
						}
					}
					widget = scroll;
				} else if (type == QStringLiteral("progress_bar")) {
					auto progress = new QProgressBar(content);
					const auto maximum = qMax(0,
						spec.value(QStringLiteral("maximum")).toInt(100));
					if (spec.value(QStringLiteral("indeterminate")).toBool()) {
						progress->setRange(0, 0);
					} else {
						progress->setRange(0, qMax(1, maximum));
						progress->setValue(qBound(0,
							spec.value(QStringLiteral("progress")).toInt(),
							maximum));
					}
					widget = progress;
				} else if (type == QStringLiteral("seek_bar")) {
					auto seekBar = new QSlider(Qt::Horizontal, content);
					const auto maximum = qMax(0,
						spec.value(QStringLiteral("maximum")).toInt(100));
					seekBar->setRange(0, maximum);
					seekBar->setValue(qBound(0,
						spec.value(QStringLiteral("progress")).toInt(), maximum));
					if (spec.value(QStringLiteral("progress_listener")).toBool()) {
						QObject::connect(seekBar, &QSlider::valueChanged, seekBar,
							[path, invokeCustomView, rowIndex](int progress) {
								invokeCustomView(rowIndex, path,
									QStringLiteral("progress"), progress);
							});
						QObject::connect(seekBar, &QSlider::sliderPressed, seekBar,
							[path, invokeCustomView, rowIndex] {
								invokeCustomView(rowIndex, path,
									QStringLiteral("tracking_start"));
							});
						QObject::connect(seekBar, &QSlider::sliderReleased, seekBar,
							[path, invokeCustomView, rowIndex] {
								invokeCustomView(rowIndex, path,
									QStringLiteral("tracking_stop"));
							});
					}
					widget = seekBar;
				} else if (type == QStringLiteral("image_view")) {
					auto image = new QLabel(content);
					image->setAlignment(Qt::AlignCenter);
					image->setMinimumSize(48, 48);
					const auto radius = spec.value(QStringLiteral("round_radius")).toInt();
					const auto avatarLabel = spec.value(QStringLiteral("avatar_label")).toString();
					image->setText(avatarLabel.isEmpty()
						? QStringLiteral("□") : avatarLabel);
					if (!avatarLabel.isEmpty()) {
						image->setStyleSheet(QStringLiteral(
							"background-color: %1; color: white; font-weight: 600; "
							"border-radius: %2px;").arg(
								spec.value(QStringLiteral("avatar_color")).toString(),
								QString::number(radius > 0 ? radius : 24)));
					}
					if (radius > 0) {
						if (avatarLabel.isEmpty()) {
							image->setStyleSheet(QStringLiteral("border-radius: %1px;").arg(radius));
						}
					}
					widget = image;
				} else if (type == QStringLiteral("check_box")) {
					auto checkbox = new QCheckBox(
						spec.value(QStringLiteral("text")).toString(), content);
					checkbox->setChecked(spec.value(QStringLiteral("checked")).toBool());
					QObject::connect(checkbox, &QCheckBox::clicked, checkbox,
						[path, invokeCustomView, rowIndex](bool checked) {
							invokeCustomView(rowIndex, path,
								QStringLiteral("checked"), checked);
						});
					widget = checkbox;
				} else if (type == QStringLiteral("edit_text")) {
					auto edit = new QLineEdit(
						spec.value(QStringLiteral("text")).toString(), content);
					edit->setPlaceholderText(spec.value(QStringLiteral("hint")).toString());
					ApplyPluginEditInputType(edit,
						spec.value(QStringLiteral("input_type")).toInt());
					QObject::connect(edit, &QLineEdit::editingFinished, edit,
						[path, invokeCustomView, rowIndex, edit] {
							invokeCustomView(rowIndex, path,
								QStringLiteral("text"), edit->text());
						});
					if (spec.value(QStringLiteral("editor_action_listener")).toBool()) {
						QObject::connect(edit, &QLineEdit::returnPressed, edit,
							[path, invokeCustomView, rowIndex] {
								invokeCustomView(rowIndex, path,
									QStringLiteral("editor_action"));
							});
					}
					widget = edit;
				} else if (type == QStringLiteral("text_view")
					|| type == QStringLiteral("button")) {
					const auto text = spec.value(QStringLiteral("text")).toString();
					if (type == QStringLiteral("button")
						|| spec.value(QStringLiteral("clickable")).toBool()) {
						auto button = new QPushButton(text, content);
						QObject::connect(button, &QPushButton::clicked, button,
							[path, invokeCustomView, rowIndex] {
								invokeCustomView(rowIndex, path, QStringLiteral("click"));
							});
						widget = button;
					} else {
						auto label = new QLabel(text, content);
						label->setWordWrap(true);
						widget = label;
					}
				} else if (type == QStringLiteral("view")) {
					widget = new QWidget(content);
				} else {
					return nullptr;
				}
				if (spec.value(QStringLiteral("layout_listener")).toBool()) {
					auto filter = new PluginLayoutChangeFilter(widget,
						[path, invokeCustomView, rowIndex](QJsonArray values) {
							invokeCustomView(rowIndex, path,
								QStringLiteral("layout"), values);
						});
					widget->installEventFilter(filter);
				}
			widget->setEnabled(spec.value(QStringLiteral("enabled")).toBool(true));
			widget->setVisible(spec.value(QStringLiteral("visibility")).toInt() == 0);
			const auto padding = spec.value(QStringLiteral("padding")).toArray();
			if (padding.size() == 4) {
				widget->setContentsMargins(padding.at(0).toInt(), padding.at(1).toInt(),
					padding.at(2).toInt(), padding.at(3).toInt());
			}
			const auto layoutSpec = spec.value(QStringLiteral("layout")).toObject();
			const auto height = layoutSpec.value(QStringLiteral("height")).toInt(-2);
			if (height > 0) widget->setFixedHeight(height);
			const auto width = layoutSpec.value(QStringLiteral("width")).toInt(-2);
			if (width > 0) widget->setFixedWidth(width);
				if (spec.value(QStringLiteral("background_set")).toBool()) {
					const auto color = spec.value(QStringLiteral("background_color"));
					if (color.isDouble() && color.toDouble() >= 0
						&& color.toDouble() <= 4294967295.0) {
						widget->setStyleSheet(QStringLiteral("background-color: %1;").arg(
							QColor::fromRgba(static_cast<QRgb>(color.toDouble()))
								.name(QColor::HexArgb)));
					}
				}
			return widget;
			};
			for (auto i = 0; i != rows.size(); ++i) {
				const auto value = rows.at(i);
				const auto row = value.toObject();
				const auto type = row.value(QStringLiteral("type")).toString();
				const auto title = row.value(QStringLiteral("text")).toString(
					row.value(QStringLiteral("hint")).toString());
				const auto subtext = row.value(QStringLiteral("subtext")).toString();
				if (type == QStringLiteral("header")) {
					auto label = new QLabel(title, content);
					auto font = label->font();
					font.setBold(true);
					label->setFont(font);
					layout->addWidget(label);
				} else if (type == QStringLiteral("divider")) {
					auto line = new QFrame(content); line->setFrameShape(QFrame::HLine); layout->addWidget(line);
				} else if (type == QStringLiteral("switch")) {
					auto control = new QCheckBox(title, content);
					control->setChecked(row.value(QStringLiteral("value")).toBool(
						row.value(QStringLiteral("default")).toBool()));
					layout->addWidget(control);
					const auto key = row.value(QStringLiteral("key")).toString();
					connect(control, &QCheckBox::toggled, window, [guard, id, key, subFragmentPath](bool enabled) {
						if (!guard) return;
						auto *manager = Instance();
						manager->setSetting(id, key, enabled, [guard](QJsonObject result) {
							if (guard) guard->check(result);
						}, subFragmentPath);
					});
					if (row.value(QStringLiteral("has_on_long_click")).toBool()) {
						installSettingLongClick(control, int(i));
					}
				} else if (type == QStringLiteral("input") || type == QStringLiteral("edit_text")) {
					auto label = new QLabel(title + (subtext.isEmpty() ? QString() : "\n" + subtext), content);
					layout->addWidget(label);
					if (row.value(QStringLiteral("has_on_long_click")).toBool()) {
						installSettingLongClick(label, int(i));
					}
					const auto key = row.value(QStringLiteral("key")).toString();
					auto initial = row.value(QStringLiteral("value")).toString(
						row.value(QStringLiteral("default")).toString());
					const auto mask = row.value(QStringLiteral("mask")).toString();
					const auto expression = QRegularExpression(mask);
					if (type == QStringLiteral("edit_text") && !mask.isEmpty()
						&& !expression.isValid()) {
						layout->addWidget(new QLabel(
							QStringLiteral("Некорректная маска поля: ") + expression.errorString(),
							content));
						continue;
					}
					if (type == QStringLiteral("edit_text")
						&& row.value(QStringLiteral("multiline")).toBool()) {
						auto control = new QPlainTextEdit(content);
						control->setPlaceholderText(row.value(QStringLiteral("hint")).toString());
						const auto maxLength = row.value(QStringLiteral("max_length")).toInt(256);
						if (maxLength >= 0) {
							const auto codepoints = initial.toUcs4();
							if (codepoints.size() > maxLength) {
								initial = QString::fromUcs4(codepoints.constData(), maxLength);
							}
						}
						const auto validator = mask.isEmpty()
							? nullptr
							: new QRegularExpressionValidator(expression, control);
						const auto accepted = std::make_shared<QString>(initial);
						control->setPlainText(initial);
						connect(control, &QPlainTextEdit::textChanged, control,
							[control, maxLength, validator, accepted] {
								const auto original = control->toPlainText();
								auto candidate = original;
								if (maxLength >= 0) {
									const auto codepoints = candidate.toUcs4();
									if (codepoints.size() > maxLength) {
										candidate = QString::fromUcs4(
											codepoints.constData(), maxLength);
									}
								}
								if (validator) {
									auto checked = candidate;
									auto position = int(checked.size());
									if (validator->validate(checked, position) == QValidator::Invalid) {
										candidate = *accepted;
									}
								}
								if (candidate != original) {
									const auto blocker = QSignalBlocker(control);
									control->setPlainText(candidate);
								}
								*accepted = candidate;
							});
						layout->addWidget(control);
						auto save = new QPushButton(QStringLiteral("Сохранить"), content);
						layout->addWidget(save);
						connect(save, &QPushButton::clicked, window, [guard, id, key, control, subFragmentPath] {
							if (!guard) return;
							Instance()->setSetting(id, key, control->toPlainText(), [guard](QJsonObject result) {
								if (guard) guard->check(result);
							}, subFragmentPath);
						});
					} else {
						auto control = new QLineEdit(content);
						control->setMaxLength(row.value(QStringLiteral("max_length")).toInt(4096));
						control->setPlaceholderText(row.value(QStringLiteral("hint")).toString());
						if (type == QStringLiteral("edit_text") && !mask.isEmpty()) {
							control->setValidator(new QRegularExpressionValidator(expression, control));
						}
						control->setText(initial);
						layout->addWidget(control);
						connect(control, &QLineEdit::editingFinished, window, [guard, id, key, control, subFragmentPath] {
							if (!guard) return;
							Instance()->setSetting(id, key, control->text(), [guard](QJsonObject result) {
								if (guard) guard->check(result);
							}, subFragmentPath);
						});
					}
				} else if (type == QStringLiteral("selector")) {
					layout->addWidget(new QLabel(title, content));
					auto control = new QComboBox(content);
					for (const auto &option : row.value(QStringLiteral("items")).toArray()) {
						control->addItem(option.toString());
					}
					control->setCurrentIndex(row.value(QStringLiteral("value")).toInt(
						row.value(QStringLiteral("default")).toInt()));
					layout->addWidget(control);
					const auto key = row.value(QStringLiteral("key")).toString();
					connect(control, qOverload<int>(&QComboBox::currentIndexChanged), window, [guard, id, key, subFragmentPath](int index) {
						if (!guard || index < 0) return;
						Instance()->setSetting(id, key, index, [guard](QJsonObject result) {
							if (guard) guard->check(result);
						}, subFragmentPath);
					});
					if (row.value(QStringLiteral("has_on_long_click")).toBool()) {
						installSettingLongClick(control, int(i));
					}
				} else if (type == QStringLiteral("text")) {
					const auto hasClick = row.value(QStringLiteral("has_on_click")).toBool();
					const auto hasSubFragment = row.value(
						QStringLiteral("has_create_sub_fragment")).toBool();
					const auto hasLongClick = row.value(
						QStringLiteral("has_on_long_click")).toBool();
					if (hasClick || hasSubFragment) {
						auto button = new QPushButton(title
							+ (hasSubFragment ? QStringLiteral("  ›") : QString()), content);
						layout->addWidget(button);
						if (!subtext.isEmpty()) layout->addWidget(new QLabel(subtext, content));
						auto pageGuard = QPointer<QDialog>(window);
						connect(button, &QPushButton::clicked, window,
							[guard, id, i, hasSubFragment, subFragmentPath, pageGuard] {
							if (!guard) return;
							if (hasSubFragment) {
								auto path = subFragmentPath;
								path.push_back(int(i));
								guard->showSettingsForId(id, std::move(path),
									pageGuard.data());
								return;
							}
							Instance()->invokeSettingAction(id, int(i), false, [guard](QJsonObject result) {
								if (guard) guard->check(result);
							}, subFragmentPath);
						});
						if (hasLongClick) installSettingLongClick(button, int(i));
					} else if (hasLongClick) {
						auto label = new QLabel(title, content);
						layout->addWidget(label);
						if (!subtext.isEmpty()) layout->addWidget(new QLabel(subtext, content));
						installSettingLongClick(label, int(i));
					} else {
						layout->addWidget(new QLabel(title + (subtext.isEmpty() ? QString() : "\n" + subtext), content));
					}
				} else if (type == QStringLiteral("custom")) {
					const auto customView = row.value(QStringLiteral("view")).toObject();
					const auto customKind = row.value(QStringLiteral("custom_kind")).toString();
					if (!customView.isEmpty()) {
						auto count = 0;
						if (auto customWidget = buildCustomView(customView, {}, count, 0, int(i))) {
							if (row.value(QStringLiteral("has_on_long_click")).toBool()) {
								installSettingLongClick(customWidget, int(i));
							}
							if (customKind == QStringLiteral("factory")
								&& row.value(QStringLiteral("factory_shadow")).toBool()) {
								auto shadow = new QFrame(content);
								shadow->setFrameShape(QFrame::StyledPanel);
								auto shadowLayout = new QVBoxLayout(shadow);
								shadowLayout->setContentsMargins(8, 8, 8, 8);
								shadowLayout->addWidget(customWidget);
								customWidget = shadow;
							}
							if (customKind == QStringLiteral("factory")
								&& row.value(QStringLiteral("factory_clickable")).toBool()) {
								auto button = new QPushButton(content);
								button->setFlat(true);
								button->setContextMenuPolicy(Qt::CustomContextMenu);
								auto buttonLayout = new QVBoxLayout(button);
								buttonLayout->setContentsMargins(0, 0, 0, 0);
								buttonLayout->addWidget(customWidget);
								connect(button, &QPushButton::clicked, button, [invokeCustomView, i] {
									invokeCustomView(int(i), {}, QStringLiteral("factory_click"));
								});
								connect(button, &QWidget::customContextMenuRequested,
									button, [invokeCustomView, i](const QPoint&) {
										invokeCustomView(int(i), {}, QStringLiteral("factory_long_click"));
									});
								layout->addWidget(button);
							} else {
								layout->addWidget(customWidget);
							}
						} else {
							layout->addWidget(new QLabel(
								QStringLiteral("Custom view содержит неподдерживаемые Android-виджеты."),
								content));
						}
					} else if (customKind == QStringLiteral("item")
						&& row.value(QStringLiteral("item")).toObject()
							.value(QStringLiteral("kind")).toString() == QStringLiteral("shadow")) {
						auto shadow = new QLabel(row.value(QStringLiteral("item")).toObject()
							.value(QStringLiteral("text")).toString(), content);
						shadow->setFrameShape(QFrame::StyledPanel);
						shadow->setMargin(8);
						layout->addWidget(shadow);
					} else {
						layout->addWidget(new QLabel(
							QStringLiteral("Этот тип Custom setting пока не поддерживается."),
							content));
					}
					if (row.value(QStringLiteral("has_create_sub_fragment")).toBool()) {
						auto button = new QPushButton(
							QStringLiteral("Открыть настройки…"), content);
						layout->addWidget(button);
						auto pageGuard = QPointer<QDialog>(window);
						connect(button, &QPushButton::clicked, window,
							[guard, id, i, subFragmentPath, pageGuard] {
								if (!guard) return;
								auto path = subFragmentPath;
								path.push_back(int(i));
								guard->showSettingsForId(id, std::move(path),
									pageGuard.data());
							});
					}
				} else {
					layout->addWidget(new QLabel(QStringLiteral("Неподдерживаемый тип настройки: ") + type, content));
				}
			}
			layout->addStretch(1);
			scroll->setWidget(content);
			outer->addWidget(scroll);
			auto backKeyFilter = new PluginBackKeyFilter(id, window);
			InstallPluginBackKeyFilter(window, backKeyFilter);
			window->show();
		};
		const auto started = subFragmentPath.isEmpty()
			? _manager->settings(id, renderSettings)
			: _manager->settingsSubFragment(id, subFragmentPath, renderSettings);
		if (!started) {
			showError(QStringLiteral("Процесс плагинов не запущен."));
		}
	}

	void showActions() {
		auto guard = QPointer<Dialog>(this);
		const auto menuContext = BuildActivePeerContext();
		if (!_manager->menuItems({}, [guard](QJsonObject response) {
			if (!guard || !guard->check(response)) return;
			auto window = new QDialog(guard);
			window->setAttribute(Qt::WA_DeleteOnClose);
			window->setWindowTitle(QStringLiteral("Действия плагинов"));
			window->resize(480, 360);
			auto layout = new QVBoxLayout(window);
			layout->addWidget(new QLabel(QStringLiteral("Действия плагинов для приложения и активного чата"), window));
			auto list = new QListWidget(window);
			layout->addWidget(list);
			auto run = new QPushButton(QStringLiteral("Выполнить"), window);
			layout->addWidget(run);
			for (const auto &value : response.value(QStringLiteral("result")).toArray()) {
				const auto itemData = value.toObject();
				const auto type = itemData.value(QStringLiteral("menu_type")).toString();
				if (type != QStringLiteral("main_menu")
					&& type != QStringLiteral("drawer_menu")
					&& type != QStringLiteral("chat_action_menu")
					&& type != QStringLiteral("profile_action_menu")) continue;
				auto item = new QListWidgetItem(
					itemData.value(QStringLiteral("text")).toString()
						+ QStringLiteral(" [") + type + QStringLiteral("] — ")
						+ itemData.value(QStringLiteral("plugin_id")).toString(), list);
				item->setData(Qt::UserRole, itemData.value(QStringLiteral("plugin_id")).toString());
				item->setData(Qt::UserRole + 1, itemData.value(QStringLiteral("item_id")).toString());
				item->setData(Qt::UserRole + 2, type);
			}
			if (!list->count()) {
				list->addItem(QStringLiteral("Нет доступных действий плагинов"));
				run->setEnabled(false);
			}
			connect(run, &QPushButton::clicked, window, [guard, window, list] {
				const auto item = list->currentItem();
				if (!guard || !item || !item->data(Qt::UserRole).isValid()) return;
				auto actionGuard = QPointer<QDialog>(window);
				auto context = BuildActivePeerContext();
				context.insert(QStringLiteral("menu_type"),
					item->data(Qt::UserRole + 2).toString());
				if (!guard->_manager->invokeMenuItem(
					item->data(Qt::UserRole).toString(),
					item->data(Qt::UserRole + 1).toString(),
					std::move(context), false, [actionGuard](QJsonObject result) {
						if (!actionGuard) return;
						if (!result.value(QStringLiteral("ok")).toBool()) {
							QMessageBox::warning(actionGuard, QStringLiteral("Действие плагина"),
								result.value(QStringLiteral("error")).toString());
						} else if (!result.value(QStringLiteral("result")).toObject()
							.value(QStringLiteral("invoked")).toBool()) {
							QMessageBox::information(actionGuard, QStringLiteral("Действие плагина"),
								QStringLiteral("Для этого пункта не задан обработчик нажатия."));
						}
					})) {
					QMessageBox::warning(window, QStringLiteral("Действие плагина"),
						QStringLiteral("Процесс плагинов не запущен."));
				}
			});
			window->show();
		}, menuContext)) {
			showError(QStringLiteral("Процесс плагинов не запущен."));
		}
	}

	Manager *_manager = nullptr;
	QString _workingDirectory;
	QLineEdit *_search = nullptr;
	QListWidget *_list = nullptr;
	QLabel *_status = nullptr;
};

} // namespace

void ShowManager(const QString &workingDirectory) {
	bool started = false;
	if (!EnsureStarted(workingDirectory, &started)) {
		QMessageBox::warning(nullptr, QStringLiteral("Плагины"),
			QStringLiteral("Не найден Python 3.11 или файлы системы плагинов. "
				"Установите Python 3.11 или задайте AYUGRAM_PYTHON311."));
		return;
	}
	const auto manager = Instance();
	auto dialog = new Dialog(manager, workingDirectory);
	dialog->show();
	if (!started) {
		dialog->refresh();
	} else {
		auto guard = QPointer<Dialog>(dialog);
		if (!manager->restore([guard](QJsonObject response) {
			if (!guard) return;
			if (!response.value(QStringLiteral("ok")).toBool()) {
				QMessageBox::warning(guard, QStringLiteral("Плагины"),
					response.value(QStringLiteral("error")).toString());
			} else {
				const auto errors = response.value(QStringLiteral("result")).toObject();
				if (!errors.isEmpty()) {
					QStringList details;
					for (auto it = errors.begin(); it != errors.end(); ++it) {
						details.push_back(it.key() + QStringLiteral(": ") + it.value().toString());
					}
					QMessageBox::warning(guard, QStringLiteral("Не удалось загрузить плагины"),
						details.join('\n'));
				}
			}
			NotifyAppStart();
			guard->refresh();
		})) {
			QMessageBox::warning(dialog, QStringLiteral("Плагины"), QStringLiteral("Не удалось запустить процесс плагинов."));
		}
	}
}


bool ShowPluginSettings(const QString &pluginId) {
	if (pluginId.isEmpty() || pluginId.size() > 64) return false;
	auto manager = Instance();
	if (!manager || !manager->active()) return false;
	auto dialog = new Dialog(manager, cWorkingDir());
	dialog->show();
	dialog->refresh();
	dialog->showPluginSettings(pluginId);
	return true;
}

} // namespace Ayu::Plugins
