#include "ayu/plugins/plugin_worker.h"
#include "ayu/plugins/plugin_dialog.h"
#include "ayu/plugins/lottie_utils.h"
#include "ayu/plugins/plugin_service.h"
#include "ayu/ui/toasts.h"
#include "ayu/utils/rc_manager.h"

#include "api/api_common.h"
#include "api/api_editing.h"
#include "api/api_sending.h"
#include "api/api_text_entities.h"
#include "apiwrap.h"
#include "chat_helpers/message_field.h"
#include "core/application.h"
#include "core/core_settings_proxy.h"
#include "core/file_utilities.h"
#include "data/data_peer_id.h"
#include "data/data_channel.h"
#include "data/data_chat.h"
#include "data/data_document.h"
#include "data/data_file_origin.h"
#include "data/data_session.h"
#include "data/data_user.h"
#include "data/data_web_page.h"
#include "history/history.h"
#include "history/history_item.h"
#include "main/main_account.h"
#include "main/main_domain.h"
#include "main/main_session.h"
#include "mtproto/details/mtproto_dump_to_text.h"
#include "media/audio/media_audio.h"
#include "media/player/media_player_instance.h"
#include "storage/localimageloader.h"
#include "storage/localstorage.h"
#include "storage/storage_media_prepare.h"
#include "ui/toast/toast.h"
#include "ui/chat/attach/attach_prepare.h"
#include "ui/widgets/fields/input_field.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"
#include "window/window_session_controller_link_info.h"
#include "styles/style_chat.h"
#include "styles/style_boxes.h"

#include <QtCore/QJsonDocument>
#include <QtCore/QJsonArray>
#include <QtCore/QEvent>
#include <QtCore/QJsonParseError>
#include <QtCore/QHash>
#include <QtCore/QPointer>
#include <QtCore/QFileInfo>
#include <QtCore/QRegularExpression>
#include <QtCore/QDir>
#include <QtCore/QCoreApplication>
#include <QtCore/QProcessEnvironment>
#include <QtCore/QTimer>
#include <QtGui/QColor>
#include <QtGui/QClipboard>
#include <QtGui/QGuiApplication>
#include <QtGui/QPainter>
#include <QtGui/QPainterPath>
#include <QtGui/QResizeEvent>
#include <QtGui/QKeyEvent>
#include <QtGui/QRegularExpressionValidator>
#include <QtGui/QPalette>
#include <QtWidgets/QMessageBox>
#include <QtWidgets/QAbstractButton>
#include <QtWidgets/QPushButton>
#include <QtWidgets/QDialog>
#include <QtWidgets/QProgressDialog>
#include <QtWidgets/QProgressBar>
#include <QtWidgets/QVBoxLayout>
#include <QtWidgets/QHBoxLayout>
#include <QtWidgets/QGridLayout>
#include <QtWidgets/QLabel>
#include <QtWidgets/QLineEdit>
#include <QtWidgets/QCheckBox>
#include <QtWidgets/QScrollArea>
#include <QtWidgets/QScrollBar>
#include <QtWidgets/QApplication>
#include <QtGui/QPainter>
#include <QtGui/QTransform>
#include <QtWidgets/QGraphicsOpacityEffect>
#include <QtWidgets/QGraphicsEffect>
#include <QtWidgets/QStyle>
#include <QtWidgets/QWidget>
#include <QtWidgets/QBoxLayout>
#include <QtCore/QSignalBlocker>
#include <QtCore/QBuffer>
#include <QtGui/QImageReader>
#include <QtGui/QPixmap>

#include <tlottie.h>

#include <climits>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <optional>
#include <utility>

#if defined(Q_OS_WIN)
#include <windows.h>
#endif

namespace Ayu::Plugins {
void NotifyPillStackUpdated();
namespace {

constexpr auto kMaxResponseBytes = 8 * 1024 * 1024;
constexpr auto kMaxPendingRequests = 128;
constexpr auto kMaxPluginImageData = 4 * 1024 * 1024;
constexpr auto kMaxPluginImageEdge = 4096;
constexpr auto kMaxPluginImagePixels = 16'777'216;

std::optional<qint64> SafeJsonInteger(const QJsonValue &value);

QString PluginDrawableStyle(const QJsonValue &value, int depth = 0) {
	if (!value.isObject() || depth > 4) return {};
	const auto drawable = value.toObject();
	const auto type = drawable.value(QStringLiteral("type")).toString();
	if (type == QStringLiteral("RippleDrawable")) {
		return PluginDrawableStyle(
			drawable.value(QStringLiteral("content")), depth + 1);
	}
	if (type != QStringLiteral("GradientDrawable")) return {};
	const auto shape = drawable.value(QStringLiteral("shape")).toInt();
	if (shape == 3) return {}; // Android ring geometry has no Qt stylesheet equivalent.
	const auto color = SafeJsonInteger(drawable.value(QStringLiteral("color")));
	const auto colors = drawable.value(QStringLiteral("colors")).toArray();
	auto style = QString();
	if (shape == 2) {
		style += QStringLiteral("background: transparent;");
	} else if (colors.size() >= 2 && colors.size() <= 16) {
		static const auto endpoints = std::array<std::array<double, 4>, 8>{{
			{{0., 0., 0., 1.}}, {{1., 0., 0., 1.}},
			{{1., 0., 0., 0.}}, {{1., 1., 0., 0.}},
			{{0., 1., 0., 0.}}, {{0., 1., 1., 0.}},
			{{0., 0., 1., 0.}}, {{0., 0., 1., 1.}},
		}};
		const auto orientation = SafeJsonInteger(
			drawable.value(QStringLiteral("orientation"))).value_or(0);
		if (orientation < 0 || orientation >= qint64(endpoints.size())) return {};
		const auto &edge = endpoints[std::size_t(orientation)];
		auto stops = QStringList();
		for (auto i = 0; i != colors.size(); ++i) {
			const auto part = SafeJsonInteger(colors.at(i));
			if (!part || *part < 0 || *part > 0xFFFFFFFFLL) return {};
			const auto position = double(i) / (colors.size() - 1);
			stops.push_back(QStringLiteral("stop:%1 %2").arg(position)
				.arg(QColor::fromRgba(static_cast<QRgb>(*part))
					.name(QColor::HexArgb)));
		}
		style += QStringLiteral(
			"background: qlineargradient(x1:%1, y1:%2, x2:%3, y2:%4, %5);")
			.arg(edge[0]).arg(edge[1]).arg(edge[2]).arg(edge[3])
			.arg(stops.join(QStringLiteral(", ")));
	} else if (color && *color >= 0 && *color <= 0xFFFFFFFFLL) {
		style += QStringLiteral("background-color: %1;").arg(
			QColor::fromRgba(static_cast<QRgb>(*color)).name(QColor::HexArgb));
	}
	const auto stroke = drawable.value(QStringLiteral("stroke")).toArray();
	if (stroke.size() == 2) {
		const auto width = SafeJsonInteger(stroke.at(0));
		const auto strokeColor = SafeJsonInteger(stroke.at(1));
		if (width && strokeColor && *width >= 0 && *width <= 64
			&& *strokeColor >= 0 && *strokeColor <= 0xFFFFFFFFLL) {
			style += (shape == 2)
				? QStringLiteral("border-top: %1px solid %2;").arg(*width).arg(
					QColor::fromRgba(static_cast<QRgb>(*strokeColor))
						.name(QColor::HexArgb))
				: QStringLiteral("border: %1px solid %2;").arg(*width).arg(
					QColor::fromRgba(static_cast<QRgb>(*strokeColor))
						.name(QColor::HexArgb));
		}
	}
	if (shape == 1) {
		style += QStringLiteral("border-radius: 9999px;");
	} else {
		auto radius = drawable.value(QStringLiteral("corner_radius")).toDouble();
		const auto radii = drawable.value(QStringLiteral("corner_radii")).toArray();
		if (radius <= 0 && !radii.isEmpty()) {
			auto total = 0.;
			for (const auto &part : radii) {
				if (part.isDouble()) total += qBound(0., part.toDouble(), 512.);
			}
			radius = total / radii.size();
		}
		if (std::isfinite(radius) && radius > 0 && radius <= 512.) {
			style += QStringLiteral("border-radius: %1px;").arg(radius);
		}
	}
	return style;
}

QJsonObject Error(const QString &error) {
	return {{"ok", false}, {"error", error}};
}

std::optional<qint64> SafeJsonInteger(const QJsonValue &value) {
	if (!value.isDouble()) {
		return std::nullopt;
	}
	const auto number = value.toDouble();
	// JSON numbers are doubles. Restrict integers to the exact IEEE-754 range.
	constexpr auto kMaxExactJsonInteger = 9007199254740991.0;
	if (!std::isfinite(number) || std::floor(number) != number
		|| std::abs(number) > kMaxExactJsonInteger) {
		return std::nullopt;
	}
	return static_cast<qint64>(number);
}

std::optional<MTPMessagesFilter> PluginMessagesFilter(
		const QJsonValue &value) {
	if (!value.isObject()) {
		return std::nullopt;
	}
	const auto object = value.toObject();
	const auto kind = object.value(QStringLiteral("kind")).toString();
	if (kind == QStringLiteral("empty")) return MTP_inputMessagesFilterEmpty();
	if (kind == QStringLiteral("photos")) return MTP_inputMessagesFilterPhotos();
	if (kind == QStringLiteral("video")) return MTP_inputMessagesFilterVideo();
	if (kind == QStringLiteral("photo_video")) return MTP_inputMessagesFilterPhotoVideo();
	if (kind == QStringLiteral("document")) return MTP_inputMessagesFilterDocument();
	if (kind == QStringLiteral("url")) return MTP_inputMessagesFilterUrl();
	if (kind == QStringLiteral("gif")) return MTP_inputMessagesFilterGif();
	if (kind == QStringLiteral("voice")) return MTP_inputMessagesFilterVoice();
	if (kind == QStringLiteral("music")) return MTP_inputMessagesFilterMusic();
	if (kind == QStringLiteral("chat_photos")) return MTP_inputMessagesFilterChatPhotos();
	if (kind == QStringLiteral("phone_calls")) {
		const auto missed = object.value(QStringLiteral("missed"));
		if (!missed.isBool()) return std::nullopt;
		using Flag = MTPDinputMessagesFilterPhoneCalls::Flag;
		const auto flags = missed.toBool() ? Flag::f_missed : Flag(0);
		return MTP_inputMessagesFilterPhoneCalls(MTP_flags(flags));
	}
	if (kind == QStringLiteral("round_voice")) return MTP_inputMessagesFilterRoundVoice();
	if (kind == QStringLiteral("round_video")) return MTP_inputMessagesFilterRoundVideo();
	if (kind == QStringLiteral("my_mentions")) return MTP_inputMessagesFilterMyMentions();
	if (kind == QStringLiteral("geo")) return MTP_inputMessagesFilterGeo();
	if (kind == QStringLiteral("contacts")) return MTP_inputMessagesFilterContacts();
	if (kind == QStringLiteral("pinned")) return MTP_inputMessagesFilterPinned();
	return std::nullopt;
}

void ApplyPluginViewStyle(QWidget *widget) {
	auto style = widget->property("ayugramDrawableStyle").toString();
	auto ok = false;
	const auto background = widget->property(
		"ayugramBackgroundColor").toLongLong(&ok);
	if (ok && background >= 0 && background <= 0xFFFFFFFFLL) {
		style += QStringLiteral("background-color: %1;").arg(
			QColor::fromRgba(static_cast<QRgb>(background)).name(QColor::HexArgb));
	}
	const auto textColor = widget->property("ayugramTextColor").toLongLong(&ok);
	if (ok && textColor >= 0 && textColor <= 0xFFFFFFFFLL) {
		style += QStringLiteral("color: %1;").arg(
			QColor::fromRgba(static_cast<QRgb>(textColor)).name(QColor::HexArgb));
	}
	style += widget->property("ayugramExtraStyle").toString();
	widget->setStyleSheet(style);
}

void AppendPluginViewStyle(QWidget *widget, const QString &extra) {
	widget->setProperty("ayugramExtraStyle",
		widget->property("ayugramExtraStyle").toString() + extra);
	ApplyPluginViewStyle(widget);
}

QPixmap PluginImagePixmap(const QJsonValue &value) {
	if (value.isObject()) {
		const auto resource = value.toObject();
		const auto packed = resource.value(QStringLiteral("icon_pack_data"));
		if (packed.isString()) {
			const auto bytes = QByteArray::fromBase64(packed.toString().toLatin1());
			if (!bytes.isEmpty() && bytes.size() <= kMaxPluginImageData) {
				auto buffer = QBuffer();
				buffer.setData(bytes);
				if (buffer.open(QIODevice::ReadOnly)) {
					auto reader = QImageReader(&buffer);
					reader.setDecideFormatFromContent(true);
					const auto size = reader.size();
					if (size.width() >= 1 && size.height() >= 1
						&& size.width() <= kMaxPluginImageEdge
						&& size.height() <= kMaxPluginImageEdge
						&& qint64(size.width()) * size.height() <= kMaxPluginImagePixels) {
						auto image = reader.read();
						if (!image.isNull()) return QPixmap::fromImage(std::move(image));
					}
				}
			}
		}
		const auto resourceId = SafeJsonInteger(
			resource.value(QStringLiteral("resource")));
		if (!resourceId || *resourceId <= 0) {
			return {};
		}
		const auto name = resource.value(QStringLiteral("name"))
			.toString().toLower();
		auto icon = QStyle::SP_FileIcon;
		if (name.contains(QStringLiteral("plugin"))) {
			icon = QStyle::SP_DirIcon;
		} else if (name.contains(QStringLiteral("retry"))
			|| name.contains(QStringLiteral("refresh"))) {
			icon = QStyle::SP_BrowserReload;
		} else if (name.contains(QStringLiteral("download"))) {
			icon = QStyle::SP_ArrowDown;
		} else if (name.contains(QStringLiteral("back"))) {
			icon = QStyle::SP_ArrowBack;
		} else if (name.contains(QStringLiteral("delete"))
			|| name.contains(QStringLiteral("trash"))) {
			icon = QStyle::SP_TrashIcon;
		} else if (name.contains(QStringLiteral("settings"))) {
			icon = QStyle::SP_FileDialogDetailedView;
		}
		const auto style = QApplication::style();
		return style
			? style->standardIcon(icon).pixmap(QSize(32, 32))
			: QPixmap();
	}
	if (!value.isString()
		|| value.toString().size() > (kMaxPluginImageData * 4 / 3 + 8)) {
		return {};
	}
	const auto bytes = QByteArray::fromBase64(value.toString().toLatin1());
	if (bytes.isEmpty() || bytes.size() > kMaxPluginImageData) return {};
	auto buffer = QBuffer();
	buffer.setData(bytes);
	if (!buffer.open(QIODevice::ReadOnly)) return {};
	auto reader = QImageReader(&buffer);
	reader.setDecideFormatFromContent(true);
	const auto size = reader.size();
	if (size.width() < 1 || size.height() < 1
		|| size.width() > kMaxPluginImageEdge
		|| size.height() > kMaxPluginImageEdge
		|| qint64(size.width()) * size.height() > kMaxPluginImagePixels) {
		return {};
	}
	const auto image = reader.read();
	return image.isNull() ? QPixmap() : QPixmap::fromImage(image);
}

std::optional<QPainter::CompositionMode> PluginPorterDuffMode(qint64 mode) {
	switch (mode) {
	case 0: return QPainter::CompositionMode_Clear;
	case 1: return QPainter::CompositionMode_Source;
	case 2: return QPainter::CompositionMode_Destination;
	case 3: return QPainter::CompositionMode_SourceOver;
	case 4: return QPainter::CompositionMode_DestinationOver;
	case 5: return QPainter::CompositionMode_SourceIn;
	case 6: return QPainter::CompositionMode_DestinationIn;
	case 7: return QPainter::CompositionMode_SourceOut;
	case 8: return QPainter::CompositionMode_DestinationOut;
	case 9: return QPainter::CompositionMode_SourceAtop;
	case 10: return QPainter::CompositionMode_DestinationAtop;
	case 11: return QPainter::CompositionMode_Xor;
	case 12: return QPainter::CompositionMode_Darken;
	case 13: return QPainter::CompositionMode_Lighten;
	case 14: return QPainter::CompositionMode_Multiply;
	case 15: return QPainter::CompositionMode_Screen;
	case 16: return QPainter::CompositionMode_Plus;
	case 17: return QPainter::CompositionMode_Overlay;
	default: return std::nullopt;
	}
}

class PluginImageLabel final : public QLabel {
public:
	explicit PluginImageLabel(QWidget *parent = nullptr)
	: QLabel(parent)
	, _lottieTimer() {
		connect(&_lottieTimer, &QTimer::timeout, this, [this] {
			if (!_lottie || !_lottiePlaying || _lottieFrames <= 0) {
				_lottieTimer.stop();
				return;
			}
			if (_lottieFrame + 1 >= _lottieFrames) {
				if (_lottieRepeat) {
					_lottieFrame = 0;
				} else {
					_lottieFrame = _lottieFrames - 1;
					_lottiePlaying = false;
					_lottieTimer.stop();
				}
			} else {
				++_lottieFrame;
			}
			renderLottieFrame();
		});
	}

	~PluginImageLabel() override {
		if (_lottie) tlottie_drop(_lottie);
	}

	void setSourcePixmap(QPixmap pixmap) {
		_lottieTimer.stop();
		if (_lottie) {
			tlottie_drop(_lottie);
			_lottie = nullptr;
		}
		_lottieContent.clear();
		_lottiePlaying = false;
		_source = std::move(pixmap);
		refresh();
	}

	bool setSourceLottie(const QJsonObject &spec) {
		const auto encoded = spec.value(QStringLiteral("lottie"));
		const auto width = SafeJsonInteger(
			spec.value(QStringLiteral("width")));
		const auto height = SafeJsonInteger(
			spec.value(QStringLiteral("height")));
		const auto frame = SafeJsonInteger(
			spec.value(QStringLiteral("frame")));
		const auto frameRevision = SafeJsonInteger(
			spec.value(QStringLiteral("frame_revision")));
		if (!encoded.isString() || !width || !height || !frame
			|| !frameRevision
			|| *width < 1 || *width > kMaxPluginImageEdge
			|| *height < 1 || *height > kMaxPluginImageEdge
			|| *width * *height > kMaxPluginImagePixels
			|| *frame < 0
			|| encoded.toString().size() > (kMaxPluginImageData * 4 / 3 + 8)) {
			return false;
		}
		auto content = QByteArray::fromBase64(
			encoded.toString().toLatin1());
		if (content.isEmpty() || content.size() > 2 * 1024 * 1024) {
			return false;
		}
		content = UnpackPluginLottie(content);
		if (content.isEmpty()) return false;
		if (_lottieContent != content) {
			auto next = tlottie_new_with_options(
				reinterpret_cast<const uint8_t*>(content.constData()),
				size_t(content.size()),
				TLOTTIE_FITZ_NONE,
				nullptr,
				0,
				nullptr,
				0,
				TLOTTIE_CHANNEL_RGBA);
			if (!next) return false;
			const auto frames = tlottie_frame_count(next);
			const auto rate = tlottie_frame_rate(next);
			if (!frames || frames > 18'000 || !std::isfinite(rate)
				|| rate < 1 || rate > 240) {
				tlottie_drop(next);
				return false;
			}
			if (_lottie) tlottie_drop(_lottie);
			_lottie = next;
			_lottieContent = content;
			_lottieFrames = int(frames);
			_lottieRate = int(std::lround(rate));
			_lottieRequestRevision = -1;
		}
		_lottieSize = QSize(int(*width), int(*height));
		const auto playing = spec.value(QStringLiteral("playing")).toBool(false);
		const auto repeat = spec.value(QStringLiteral("repeat")).toBool(false);
		if (playing && !_lottiePlaying && !repeat
			&& _lottieFrame + 1 >= _lottieFrames
			&& _lottieRequestRevision == *frameRevision) {
			_lottieFrame = 0;
		}
		if (_lottieRequestRevision != *frameRevision) {
			_lottieFrame = int(*frame % _lottieFrames);
			_lottieRequestRevision = *frameRevision;
		}
		_lottieRepeat = repeat;
		_lottiePlaying = playing;
		_source = renderLottieFrame();
		if (_lottiePlaying) {
			_lottieTimer.start(qMax(1, 1000 / qMax(1, _lottieRate)));
		} else {
			_lottieTimer.stop();
		}
		refresh();
		return !_source.isNull();
	}

	bool setSourceImage(const QJsonValue &value) {
		if (value.isObject()) {
			const auto object = value.toObject();
			if (object.contains(QStringLiteral("lottie"))) {
				return setSourceLottie(object);
			}
		}
		auto pixmap = PluginImagePixmap(value);
		if (pixmap.isNull()) return false;
		setSourcePixmap(std::move(pixmap));
		return true;
	}

	void setScaleType(int type) {
		if (type < 0 || type > 7) return;
		_scaleType = type;
		refresh();
	}

	void setRoundRadius(int radius) {
		_roundRadius = qMax(0, radius);
		refresh();
	}

	void setColorFilter(std::optional<QRgb> color, qint64 mode) {
		_colorFilter = color;
		_filterMode = PluginPorterDuffMode(mode).value_or(
			QPainter::CompositionMode_SourceIn);
		refresh();
	}

protected:
	void resizeEvent(QResizeEvent *event) override {
		QLabel::resizeEvent(event);
		refresh();
	}

private:
	QPixmap renderLottieFrame() {
		if (!_lottie || _lottieSize.isEmpty() || _lottieFrame < 0) {
			return {};
		}
		auto image = QImage(
			_lottieSize,
			QImage::Format_RGBA8888_Premultiplied);
		if (image.isNull()) return {};
		image.fill(Qt::transparent);
		const auto original = QSize(
			int(tlottie_width(_lottie)),
			int(tlottie_height(_lottie)));
		if (original.isEmpty()) return {};
		const auto scale = qMin(
			image.width() / double(original.width()),
			image.height() / double(original.height()));
		const auto fit = QSize(
			qBound(1, int(std::lround(original.width() * scale)), image.width()),
			qBound(1, int(std::lround(original.height() * scale)), image.height()));
		const auto left = (image.width() - fit.width()) / 2;
		const auto top = (image.height() - fit.height()) / 2;
		auto *pixels = reinterpret_cast<uint32_t*>(image.bits()
			+ top * image.bytesPerLine() + left * 4);
		if (tlottie_render(
				_lottie,
				float(_lottieFrame),
				uint32_t(fit.width()),
				uint32_t(fit.height()),
				pixels,
				size_t(fit.width()) * fit.height(),
				1) != TLOTTIE_OK) {
			return {};
		}
		return QPixmap::fromImage(image);
	}

	QPixmap filtered() const {
		if (_source.isNull() || !_colorFilter) return _source;
		auto image = _source.toImage().convertToFormat(
			QImage::Format_ARGB32_Premultiplied);
		auto painter = QPainter(&image);
		painter.setCompositionMode(_filterMode);
		painter.fillRect(image.rect(), QColor::fromRgba(*_colorFilter));
		painter.end();
		return QPixmap::fromImage(image);
	}

	void refresh() {
		const auto pixmap = filtered();
		if (pixmap.isNull()) {
			QLabel::setPixmap(QPixmap());
			return;
		}
		const auto target = contentsRect().size().boundedTo(QSize(4096, 4096));
		if (target.isEmpty()) return;
		auto displayed = pixmap;
		switch (_scaleType) {
		case 1: // FIT_XY
			displayed = pixmap.scaled(target, Qt::IgnoreAspectRatio,
				Qt::SmoothTransformation);
			setAlignment(Qt::AlignCenter);
			break;
		case 2: // FIT_START
			displayed = pixmap.scaled(target, Qt::KeepAspectRatio,
				Qt::SmoothTransformation);
			setAlignment(Qt::AlignLeft | Qt::AlignTop);
			break;
		case 3: // FIT_CENTER
			displayed = pixmap.scaled(target, Qt::KeepAspectRatio,
				Qt::SmoothTransformation);
			setAlignment(Qt::AlignCenter);
			break;
		case 4: // FIT_END
			displayed = pixmap.scaled(target, Qt::KeepAspectRatio,
				Qt::SmoothTransformation);
			setAlignment(Qt::AlignRight | Qt::AlignBottom);
			break;
		case 6: // CENTER_CROP
			displayed = pixmap.scaled(target, Qt::KeepAspectRatioByExpanding,
				Qt::SmoothTransformation);
			if (displayed.width() >= target.width()
				&& displayed.height() >= target.height()) {
				displayed = displayed.copy(QRect(
					(displayed.width() - target.width()) / 2,
					(displayed.height() - target.height()) / 2,
					target.width(), target.height()));
			}
			setAlignment(Qt::AlignCenter);
			break;
		case 7: // CENTER_INSIDE
			if (pixmap.width() > target.width()
				|| pixmap.height() > target.height()) {
				displayed = pixmap.scaled(target, Qt::KeepAspectRatio,
					Qt::SmoothTransformation);
			}
			setAlignment(Qt::AlignCenter);
			break;
		case 0: // MATRIX
			setAlignment(Qt::AlignLeft | Qt::AlignTop);
			break;
		case 5: // CENTER
		default:
			setAlignment(Qt::AlignCenter);
			break;
		}
		if (_roundRadius > 0) {
			auto image = QImage(displayed.size(),
				QImage::Format_ARGB32_Premultiplied);
			image.fill(Qt::transparent);
			auto painter = QPainter(&image);
			painter.setRenderHint(QPainter::Antialiasing);
			painter.setClipPath([&] {
				auto path = QPainterPath();
				path.addRoundedRect(QRectF(image.rect()),
					qMin(_roundRadius, qMin(image.width(), image.height()) / 2),
					qMin(_roundRadius, qMin(image.width(), image.height()) / 2));
				return path;
			}());
			painter.drawPixmap(0, 0, displayed);
			painter.end();
			displayed = QPixmap::fromImage(image);
		}
		QLabel::setPixmap(displayed);
	}

	QPixmap _source;
	QTimer _lottieTimer;
	TLottieInstance *_lottie = nullptr;
	QByteArray _lottieContent;
	QSize _lottieSize;
	int _lottieFrames = 0;
	int _lottieFrame = 0;
	qint64 _lottieRequestRevision = -1;
	int _lottieRate = 30;
	bool _lottiePlaying = false;
	bool _lottieRepeat = true;
	std::optional<QRgb> _colorFilter;
	QPainter::CompositionMode _filterMode = QPainter::CompositionMode_SourceIn;
	int _scaleType = 3;
	int _roundRadius = 0;
};

bool AppendTextEntities(TextWithTags &text, const QJsonArray &entities) {
	const auto tagFor = [](const QJsonObject &part) {
		const auto type = part.value(QStringLiteral("type")).toString();
		if (type == QStringLiteral("bold")) return ::Ui::InputField::kTagBold;
		if (type == QStringLiteral("italic")) return ::Ui::InputField::kTagItalic;
		if (type == QStringLiteral("underline")) return ::Ui::InputField::kTagUnderline;
		if (type == QStringLiteral("strike")) return ::Ui::InputField::kTagStrikeOut;
		if (type == QStringLiteral("code")) return ::Ui::InputField::kTagCode;
		if (type == QStringLiteral("pre")) {
			return ::Ui::InputField::kTagPre
				+ part.value(QStringLiteral("language")).toString();
		}
		if (type == QStringLiteral("spoiler")) return ::Ui::InputField::kTagSpoiler;
		if (type == QStringLiteral("blockquote")) {
			return part.value(QStringLiteral("collapsed")).toBool()
				? ::Ui::InputField::kTagBlockquoteCollapsed
				: ::Ui::InputField::kTagBlockquote;
		}
		if (type == QStringLiteral("text_link")) {
			return part.value(QStringLiteral("url")).toString();
		}
		if (type == QStringLiteral("custom_emoji")) {
			const auto documentId = SafeJsonInteger(
				part.value(QStringLiteral("document_id")));
			return documentId && *documentId > 0
				? ::Ui::InputField::kCustomEmojiTagStart
					+ QString::number(*documentId)
				: QString();
		}
		return QString();
	};
	for (const auto &entityValue : entities) {
		const auto entity = entityValue.toObject();
		const auto offset = SafeJsonInteger(entity.value(QStringLiteral("offset")));
		const auto length = SafeJsonInteger(entity.value(QStringLiteral("length")));
		if (!offset || !length || *offset < 0 || *length <= 0
			|| *offset > text.text.size()
			|| *length > text.text.size() - *offset) {
			return false;
		}
		auto tag = QString();
		if (entity.value(QStringLiteral("type")).toString()
			== QStringLiteral("tag_set")) {
			for (const auto &part : entity.value(QStringLiteral("tags")).toArray()) {
				const auto value = tagFor(part.toObject());
				if (value.isEmpty()) return false;
				if (!tag.isEmpty()) tag += QChar('\\');
				tag += value;
			}
		} else {
			tag = tagFor(entity);
		}
		if (tag.isEmpty()) return false;
		text.tags.push_back({ int(*offset), int(*length), std::move(tag) });
	}
	return true;
}

std::optional<MTPRichText> ParsePluginRichText(const QJsonObject &value, int depth = 0) {
	if (depth > 32) return std::nullopt;
	const auto kind = value.value(QStringLiteral("kind")).toString();
	if (kind == QStringLiteral("empty")) return MTP_textEmpty();
	if (kind == QStringLiteral("plain")) {
		const auto text = value.value(QStringLiteral("text"));
		return text.isString()
			? std::optional<MTPRichText>(MTP_textPlain(MTP_string(text.toString())))
			: std::nullopt;
	}
	const auto childValue = value.value(QStringLiteral("text")).toObject();
	const auto child = ParsePluginRichText(childValue, depth + 1);
	if (kind == QStringLiteral("concat")) {
		const auto values = value.value(QStringLiteral("texts"));
		if (!values.isArray() || values.toArray().size() > 1000) return std::nullopt;
		auto children = QVector<MTPRichText>();
		for (const auto &item : values.toArray()) {
			if (!item.isObject()) return std::nullopt;
			const auto parsed = ParsePluginRichText(item.toObject(), depth + 1);
			if (!parsed) return std::nullopt;
			children.push_back(*parsed);
		}
		return MTP_textConcat(MTP_vector<MTPRichText>(std::move(children)));
	}
	if (kind == QStringLiteral("custom_emoji")) {
		bool documentIdValid = false;
		const auto documentId = value.value(QStringLiteral("document_id"))
			.toString().toLongLong(&documentIdValid);
		const auto alt = value.value(QStringLiteral("alt"));
		if (!documentIdValid || documentId <= 0 || !alt.isString()) {
			return std::nullopt;
		}
		return MTP_textCustomEmoji(MTP_long(documentId), MTP_string(alt.toString()));
	}
	if (!child) return std::nullopt;
	if (kind == QStringLiteral("bold")) return MTP_textBold(*child);
	if (kind == QStringLiteral("italic")) return MTP_textItalic(*child);
	if (kind == QStringLiteral("underline")) return MTP_textUnderline(*child);
	if (kind == QStringLiteral("strike")) return MTP_textStrike(*child);
	if (kind == QStringLiteral("fixed")) return MTP_textFixed(*child);
	if (kind == QStringLiteral("subscript")) return MTP_textSubscript(*child);
	if (kind == QStringLiteral("superscript")) return MTP_textSuperscript(*child);
	if (kind == QStringLiteral("marked")) return MTP_textMarked(*child);
	if (kind == QStringLiteral("spoiler")) return MTP_textSpoiler(*child);
	if (kind == QStringLiteral("mention")) return MTP_textMention(*child);
	if (kind == QStringLiteral("hashtag")) return MTP_textHashtag(*child);
	if (kind == QStringLiteral("bot_command")) return MTP_textBotCommand(*child);
	if (kind == QStringLiteral("cashtag")) return MTP_textCashtag(*child);
	if (kind == QStringLiteral("auto_url")) return MTP_textAutoUrl(*child);
	if (kind == QStringLiteral("auto_email")) return MTP_textAutoEmail(*child);
	if (kind == QStringLiteral("auto_phone")) return MTP_textAutoPhone(*child);
	if (kind == QStringLiteral("bank_card")) return MTP_textBankCard(*child);
	if (kind == QStringLiteral("ton_address")) return MTP_textTonAddress(*child);
	if (kind == QStringLiteral("phone")) {
		const auto phone = value.value(QStringLiteral("phone"));
		if (!phone.isString()) return std::nullopt;
		return MTP_textPhone(*child, MTP_string(phone.toString()));
	}
	if (kind == QStringLiteral("url")) {
		const auto url = value.value(QStringLiteral("url"));
		bool valid = false;
		const auto webpageId = value.value(QStringLiteral("webpage_id"))
			.toString().toLongLong(&valid);
		if (!url.isString() || !valid) return std::nullopt;
		return MTP_textUrl(*child, MTP_string(url.toString()), MTP_long(webpageId));
	}
	if (kind == QStringLiteral("email")) {
		const auto email = value.value(QStringLiteral("email"));
		if (!email.isString()) return std::nullopt;
		return MTP_textEmail(*child, MTP_string(email.toString()));
	}
	if (kind == QStringLiteral("mention_name")) {
		bool userIdValid = false;
		const auto userId = value.value(QStringLiteral("user_id"))
			.toString().toLongLong(&userIdValid);
		if (!userIdValid || userId <= 0) return std::nullopt;
		return MTP_textMentionName(*child, MTP_long(userId));
	}
	return std::nullopt;
}

std::optional<MTPInlineButtonType> ParsePluginInlineButtonType(
		const QJsonObject &button) {
	const auto kind = button.value(QStringLiteral("kind")).toString();
	if (kind == QStringLiteral("url") || kind == QStringLiteral("webview")) {
		const auto url = button.value(QStringLiteral("url"));
		if (!url.isString() || url.toString().isEmpty()) return std::nullopt;
		return kind == QStringLiteral("url")
			? std::optional<MTPInlineButtonType>(MTP_inlineButtonTypeUrl(
				MTP_string(url.toString())))
			: std::optional<MTPInlineButtonType>(MTP_inlineButtonTypeWebView(
				MTP_string(url.toString())));
	}
	if (kind == QStringLiteral("url_auth")) {
		const auto url = button.value(QStringLiteral("url"));
		const auto fwdText = button.value(QStringLiteral("fwd_text"));
		const auto buttonId = SafeJsonInteger(
			button.value(QStringLiteral("button_id")));
		if (!url.isString() || url.toString().isEmpty()
			|| (!fwdText.isNull() && !fwdText.isString())
			|| !buttonId || *buttonId < INT_MIN || *buttonId > INT_MAX) {
			return std::nullopt;
		}
		auto flags = MTPDinlineButtonTypeUrlAuth::Flags();
		auto forwardText = MTP_string(QString());
		if (fwdText.isString()) {
			flags |= MTPDinlineButtonTypeUrlAuth::Flag::f_fwd_text;
			forwardText = MTP_string(fwdText.toString());
		}
		return MTP_inlineButtonTypeUrlAuth(MTP_flags(flags), forwardText,
			MTP_string(url.toString()), MTP_int(int(*buttonId)));
	}
	if (kind == QStringLiteral("callback")) {
		const auto encoded = button.value(QStringLiteral("data"));
		const auto requiresPassword = button.value(QStringLiteral("requires_password"));
		if (!encoded.isString() || !requiresPassword.isBool()) return std::nullopt;
		const auto base64 = encoded.toString().toLatin1();
		const auto data = QByteArray::fromBase64(base64);
		if (data.isEmpty() || data.size() > 64 || data.toBase64() != base64) {
			return std::nullopt;
		}
		auto flags = MTPDinlineButtonTypeCallback::Flags();
		if (requiresPassword.toBool()) {
			flags |= MTPDinlineButtonTypeCallback::Flag::f_requires_password;
		}
		return MTP_inlineButtonTypeCallback(MTP_flags(flags), MTP_bytes(data));
	}
	if (kind == QStringLiteral("game")) return MTP_inlineButtonTypeGame();
	if (kind == QStringLiteral("buy")) return MTP_inlineButtonTypeBuy();
	if (kind == QStringLiteral("disabled")) return MTP_inlineButtonTypeDisabled();
	if (kind == QStringLiteral("copy")) {
		const auto text = button.value(QStringLiteral("copy_text"));
		return (text.isString() && !text.toString().isEmpty())
			? std::optional<MTPInlineButtonType>(MTP_inlineButtonTypeCopy(
				MTP_string(text.toString())))
			: std::nullopt;
	}
	if (kind == QStringLiteral("user_profile")) {
		bool valid = false;
		const auto userId = button.value(QStringLiteral("user_id"))
			.toString().toLongLong(&valid);
		return (valid && userId > 0)
			? std::optional<MTPInlineButtonType>(MTP_inlineButtonTypeUserProfile(
				MTP_long(userId)))
			: std::nullopt;
	}
	if (kind == QStringLiteral("switch_inline")) {
		const auto query = button.value(QStringLiteral("query"));
		const auto samePeer = button.value(QStringLiteral("same_peer"));
		const auto peerTypesValue = button.value(QStringLiteral("peer_types"));
		if (!query.isString() || !samePeer.isBool()
			|| !peerTypesValue.isArray() || peerTypesValue.toArray().size() > 100) {
			return std::nullopt;
		}
		auto flags = MTPDinlineButtonTypeSwitchInline::Flags();
		if (samePeer.toBool()) {
			flags |= MTPDinlineButtonTypeSwitchInline::Flag::f_same_peer;
		}
		auto peerTypes = QVector<MTPInlineQueryPeerType>();
		for (const auto &item : peerTypesValue.toArray()) {
			if (!item.isString()) return std::nullopt;
			const auto peerType = item.toString();
			if (peerType == QStringLiteral("same_bot_pm")) {
				peerTypes.push_back(MTP_inlineQueryPeerTypeSameBotPM());
			} else if (peerType == QStringLiteral("pm")) {
				peerTypes.push_back(MTP_inlineQueryPeerTypePM());
			} else if (peerType == QStringLiteral("chat")) {
				peerTypes.push_back(MTP_inlineQueryPeerTypeChat());
			} else if (peerType == QStringLiteral("megagroup")) {
				peerTypes.push_back(MTP_inlineQueryPeerTypeMegagroup());
			} else if (peerType == QStringLiteral("broadcast")) {
				peerTypes.push_back(MTP_inlineQueryPeerTypeBroadcast());
			} else if (peerType == QStringLiteral("bot_pm")) {
				peerTypes.push_back(MTP_inlineQueryPeerTypeBotPM());
			} else {
				return std::nullopt;
			}
		}
		if (!peerTypes.isEmpty()) {
			flags |= MTPDinlineButtonTypeSwitchInline::Flag::f_peer_types;
		}
		return MTP_inlineButtonTypeSwitchInline(MTP_flags(flags),
			MTP_string(query.toString()),
			MTP_vector<MTPInlineQueryPeerType>(std::move(peerTypes)));
	}
	return std::nullopt;
}

std::optional<MTPChat> ParsePluginChat(const QJsonObject &value) {
	const auto kind = value.value(QStringLiteral("kind")).toString();
	const auto toInt32 = [](const QJsonValue &item) -> std::optional<int> {
		if (!item.isDouble()) return std::nullopt;
		const auto number = item.toDouble();
		if (!std::isfinite(number)
			|| number < std::numeric_limits<std::int32_t>::min()
			|| number > std::numeric_limits<std::int32_t>::max()
			|| std::floor(number) != number) {
			return std::nullopt;
		}
		return int(number);
	};
	const auto toLong = [](const QJsonValue &item) -> std::optional<qint64> {
		if (!item.isString()) return std::nullopt;
		bool valid = false;
		const auto result = item.toString().toLongLong(&valid);
		return valid ? std::optional<qint64>(result) : std::nullopt;
	};
	const auto id = toLong(value.value(QStringLiteral("id")));
	if (!id || *id <= 0) return std::nullopt;
	if (kind == QStringLiteral("chat_empty")) {
		return MTP_chatEmpty(MTP_long(*id));
	}
	if (kind == QStringLiteral("chat_forbidden")) {
		const auto title = value.value(QStringLiteral("title"));
		return title.isString()
			? std::optional<MTPChat>(MTP_chatForbidden(
				MTP_long(*id), MTP_string(title.toString())))
			: std::nullopt;
	}
	if (kind == QStringLiteral("community_forbidden")) {
		const auto flags = toInt32(value.value(QStringLiteral("flags")));
		const auto title = value.value(QStringLiteral("title"));
		const auto accessHashValue = value.value(QStringLiteral("access_hash"));
		if (!flags || (*flags & ~8192) || !title.isString()
			|| (!accessHashValue.isNull() && !accessHashValue.isString())) {
			return std::nullopt;
		}
		const auto accessHash = accessHashValue.isNull()
			? std::optional<qint64>() : toLong(accessHashValue);
		if ((*flags & 8192) && !accessHash) return std::nullopt;
		return MTP_communityForbidden(MTP_flags(static_cast<MTPDcommunityForbidden::Flag>(*flags)), MTP_long(*id),
			accessHash ? MTP_long(*accessHash) : MTPlong(),
			MTP_string(title.toString()));
	}
	if (kind == QStringLiteral("channel_forbidden")) {
		const auto flags = toInt32(value.value(QStringLiteral("flags")));
		const auto accessHash = toLong(value.value(QStringLiteral("access_hash")));
		const auto title = value.value(QStringLiteral("title"));
		const auto untilDateValue = value.value(QStringLiteral("until_date"));
		if (!flags || (*flags & ~67584) || !accessHash || !title.isString()
			|| (!untilDateValue.isNull() && !untilDateValue.isDouble())) {
			return std::nullopt;
		}
		const auto untilDate = untilDateValue.isNull()
			? std::optional<int>() : toInt32(untilDateValue);
		if (((*flags & 65536) && !untilDate)
			|| (!(*flags & 65536) && untilDate)) {
			return std::nullopt;
		}
		return MTP_channelForbidden(MTP_flags(static_cast<MTPDchannelForbidden::Flag>(*flags)), MTP_long(*id),
			MTP_long(*accessHash), MTP_string(title.toString()),
			untilDate ? MTP_int(*untilDate) : MTPint());
	}
	const auto flagsValue = value.value(QStringLiteral("flags"));
	const auto flags = toInt32(flagsValue);
	const auto title = value.value(QStringLiteral("title"));
	const auto photoValue = value.value(QStringLiteral("photo"));
	if (!flags || !title.isString() || !photoValue.isObject()) {
		return std::nullopt;
	}
	const auto photoObject = photoValue.toObject();
	const auto photoKind = photoObject.value(QStringLiteral("kind")).toString();
	MTPChatPhoto photo;
	if (photoKind == QStringLiteral("empty")) {
		photo = MTP_chatPhotoEmpty();
	} else if (photoKind == QStringLiteral("photo")) {
		const auto hasVideo = photoObject.value(QStringLiteral("has_video"));
		const auto photoId = toLong(photoObject.value(QStringLiteral("photo_id")));
		const auto thumbValue = photoObject.value(QStringLiteral("stripped_thumb"));
		const auto dcId = toInt32(photoObject.value(QStringLiteral("dc_id")));
		if (!hasVideo.isBool() || !photoId || *photoId <= 0
			|| (!thumbValue.isNull() && !thumbValue.isString()) || !dcId) {
			return std::nullopt;
		}
		auto photoFlags = MTPDchatPhoto::Flags();
		if (hasVideo.toBool()) photoFlags |= MTPDchatPhoto::Flag::f_has_video;
		auto thumb = QByteArray();
		if (thumbValue.isString()) {
			const auto encoded = thumbValue.toString().toLatin1();
			thumb = QByteArray::fromBase64(encoded);
			if (thumb.toBase64() != encoded) return std::nullopt;
			photoFlags |= MTPDchatPhoto::Flag::f_stripped_thumb;
		}
		photo = MTP_chatPhoto(MTP_flags(photoFlags), MTP_long(*photoId),
			thumbValue.isString() ? MTP_bytes(thumb) : MTPbytes(), MTP_int(*dcId));
	} else {
		return std::nullopt;
	}
	const auto parseAdminRights = [&](const QJsonValue &item)
		-> std::optional<MTPChatAdminRights> {
		if (!item.isObject()) return std::nullopt;
		const auto flags = toInt32(item.toObject().value(QStringLiteral("flags")));
		constexpr auto allowed = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3)
			| (1 << 4) | (1 << 5) | (1 << 7) | (1 << 9) | (1 << 10)
			| (1 << 11) | (1 << 12) | (1 << 13) | (1 << 14) | (1 << 15)
			| (1 << 16) | (1 << 17) | (1 << 18) | (1 << 19) | (1 << 20);
		if (!flags || (*flags & ~allowed)) return std::nullopt;
		return MTP_chatAdminRights(
			MTP_flags(static_cast<MTPDchatAdminRights::Flag>(*flags)));
	};
	const auto parseBannedRights = [&](const QJsonValue &item)
		-> std::optional<MTPChatBannedRights> {
		if (!item.isObject()) return std::nullopt;
		const auto object = item.toObject();
		const auto flags = toInt32(object.value(QStringLiteral("flags")));
		const auto until = toInt32(object.value(QStringLiteral("until_date")));
		constexpr auto allowed = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3)
			| (1 << 4) | (1 << 5) | (1 << 6) | (1 << 7) | (1 << 8)
			| (1 << 10) | (1 << 15) | (1 << 17) | (1 << 18) | (1 << 19)
			| (1 << 20) | (1 << 21) | (1 << 22) | (1 << 23) | (1 << 24)
			| (1 << 25) | (1 << 26) | (1 << 27) | (1 << 28);
		if (!flags || (*flags & ~allowed) || !until) return std::nullopt;
		return MTP_chatBannedRights(
			MTP_flags(static_cast<MTPDchatBannedRights::Flag>(*flags)),
			MTP_int(*until));
	};
	if (kind == QStringLiteral("chat")) {
		constexpr auto allowed = (1 << 0) | (1 << 2) | (1 << 5) | (1 << 6)
			| (1 << 14) | (1 << 18) | (1 << 23) | (1 << 24) | (1 << 25);
		const auto participants = toInt32(value.value(QStringLiteral("participants_count")));
		const auto date = toInt32(value.value(QStringLiteral("date")));
		const auto version = toInt32(value.value(QStringLiteral("version")));
		const auto migratedValue = value.value(QStringLiteral("migrated_to"));
		const auto adminValue = value.value(QStringLiteral("admin_rights"));
		const auto defaultBannedValue = value.value(QStringLiteral("default_banned_rights"));
		if ((*flags & ~allowed) || !participants || *participants < 0 || !date || !version
			|| ((*flags & (1 << 6)) ? !migratedValue.isObject() : !migratedValue.isNull())
			|| ((*flags & (1 << 14)) ? !adminValue.isObject() : !adminValue.isNull())
			|| ((*flags & (1 << 18)) ? !defaultBannedValue.isObject() : !defaultBannedValue.isNull())) {
			return std::nullopt;
		}
		auto migrated = MTPInputChannel();
		if (migratedValue.isObject()) {
			const auto object = migratedValue.toObject();
			const auto channelId = toLong(object.value(QStringLiteral("channel_id")));
			const auto accessHash = toLong(object.value(QStringLiteral("access_hash")));
			if (!channelId || *channelId <= 0 || !accessHash) return std::nullopt;
			migrated = MTP_inputChannel(MTP_long(*channelId), MTP_long(*accessHash));
		}
		const auto admin = adminValue.isObject() ? parseAdminRights(adminValue) : std::optional<MTPChatAdminRights>();
		const auto defaultBanned = defaultBannedValue.isObject()
			? parseBannedRights(defaultBannedValue) : std::optional<MTPChatBannedRights>();
		if ((adminValue.isObject() && !admin) || (defaultBannedValue.isObject() && !defaultBanned)) {
			return std::nullopt;
		}
		return MTP_chat(MTP_flags(static_cast<MTPDchat::Flag>(*flags)), MTP_long(*id),
			MTP_string(title.toString()), photo, MTP_int(*participants),
			MTP_int(*date), MTP_int(*version), migrated,
			admin ? *admin : MTPChatAdminRights(),
			defaultBanned ? *defaultBanned : MTPChatBannedRights());
	}
	if (kind == QStringLiteral("channel")) {
		const auto flags2 = toInt32(value.value(QStringLiteral("flags2")));
		constexpr auto flags2BooleanMask = (1 << 1) | (1 << 2) | (1 << 3)
			| (1 << 12) | (1 << 15) | (1 << 16) | (1 << 17)
			| (1 << 19) | (1 << 21) | (1 << 23);
		const auto accessHashValue = value.value(QStringLiteral("access_hash"));
		const auto usernameValue = value.value(QStringLiteral("username"));
		const auto usernamesValue = value.value(QStringLiteral("usernames"));
		const auto colorValue = value.value(QStringLiteral("color"));
		const auto profileColorValue = value.value(QStringLiteral("profile_color"));
		const auto emojiStatusValue = value.value(QStringLiteral("emoji_status"));
		const auto restrictionValue = value.value(QStringLiteral("restriction_reason"));
		const auto adminRightsValue = value.value(QStringLiteral("admin_rights"));
		const auto bannedRightsValue = value.value(QStringLiteral("banned_rights"));
		const auto defaultBannedValue = value.value(QStringLiteral("default_banned_rights"));
		const auto optionalIntMatches = [&](int bit, const QString &key) {
			const auto field = value.value(key);
			return (*flags2 & (1 << bit)) ? field.isDouble() : field.isNull();
		};
		const auto optionalLongMatches = [&](int bit, const QString &key) {
			const auto field = value.value(key);
			return (*flags2 & (1 << bit)) ? field.isString() : field.isNull();
		};
		const auto date = toInt32(value.value(QStringLiteral("date")));
		const auto participantsValue = value.value(QStringLiteral("participants_count"));
		constexpr auto payloadMask = 1 | (1 << 4) | (1 << 7) | (1 << 8) | (1 << 9)
			| (1 << 10) | (1 << 11) | (1 << 13) | (1 << 14)
			| (1 << 18) | (1 << 20) | (1 << 22);
		if (!flags2 || (*flags2 & ~(flags2BooleanMask | payloadMask)) || !date
			|| (*flags & ~((1 << 0) | (1 << 2) | (1 << 5) | (1 << 6) | (1 << 7)
				| (1 << 8) | (1 << 9) | (1 << 11) | (1 << 12) | (1 << 13)
				| (1 << 14) | (1 << 15) | (1 << 17) | (1 << 18) | (1 << 19)
				| (1 << 20) | (1 << 21) | (1 << 22) | (1 << 23) | (1 << 24)
				| (1 << 25) | (1 << 26) | (1 << 27) | (1 << 28) | (1 << 29)
				| (1 << 30)))
			|| ((*flags2 & 1)
				? !usernamesValue.isArray()
				: !usernamesValue.isNull())
			|| ((*flags2 & (1 << 4))
				? !value.value(QStringLiteral("stories_max_id")).isObject()
				: !value.value(QStringLiteral("stories_max_id")).isNull())
			|| ((*flags2 & (1 << 7))
				? !colorValue.isObject() : !colorValue.isNull())
			|| ((*flags2 & (1 << 8))
				? !profileColorValue.isObject() : !profileColorValue.isNull())
			|| ((*flags2 & (1 << 9))
				? !emojiStatusValue.isObject() : !emojiStatusValue.isNull())
			|| !optionalIntMatches(10, QStringLiteral("level"))
			|| !optionalIntMatches(11, QStringLiteral("subscription_until_date"))
			|| !optionalLongMatches(13, QStringLiteral("bot_verification_icon"))
			|| !optionalLongMatches(14, QStringLiteral("send_paid_messages_stars"))
			|| !optionalLongMatches(18, QStringLiteral("linked_monoforum_id"))
			|| !optionalLongMatches(20, QStringLiteral("linked_community_id"))
			|| !optionalIntMatches(22, QStringLiteral("pinned_msg_id"))
			|| ((*flags & (1 << 9))
				? !restrictionValue.isArray() : !restrictionValue.isNull())
			|| ((*flags & (1 << 14))
				? !adminRightsValue.isObject() : !adminRightsValue.isNull())
			|| ((*flags & (1 << 15))
				? !bannedRightsValue.isObject() : !bannedRightsValue.isNull())
			|| ((*flags & (1 << 18))
				? !defaultBannedValue.isObject() : !defaultBannedValue.isNull())
			|| ((*flags & (1 << 6))
				? !usernameValue.isString()
				: !usernameValue.isNull())
			|| ((*flags & (1 << 13))
				? !accessHashValue.isString()
				: !accessHashValue.isNull())
			|| ((*flags & (1 << 17))
				? !participantsValue.isDouble()
				: !participantsValue.isNull())) {
			return std::nullopt;
		}
		const auto accessHash = accessHashValue.isString()
			? toLong(accessHashValue) : std::optional<qint64>();
		const auto participants = participantsValue.isDouble()
			? toInt32(participantsValue) : std::optional<int>();
		if ((accessHashValue.isString() && !accessHash)
			|| (participantsValue.isDouble() && (!participants || *participants < 0))) {
			return std::nullopt;
		}
		auto restrictions = QVector<MTPRestrictionReason>();
		if (restrictionValue.isArray()) {
			const auto values = restrictionValue.toArray();
			if (values.size() > 100) return std::nullopt;
			for (const auto &item : values) {
				if (!item.isObject()) return std::nullopt;
				const auto object = item.toObject();
				const auto platform = object.value(QStringLiteral("platform"));
				const auto reason = object.value(QStringLiteral("reason"));
				const auto text = object.value(QStringLiteral("text"));
				if (!platform.isString() || !reason.isString() || !text.isString()) {
					return std::nullopt;
				}
				restrictions.push_back(MTP_restrictionReason(
					MTP_string(platform.toString()), MTP_string(reason.toString()),
					MTP_string(text.toString())));
			}
		}
		const auto adminRights = adminRightsValue.isObject()
			? parseAdminRights(adminRightsValue) : std::optional<MTPChatAdminRights>();
		const auto bannedRights = bannedRightsValue.isObject()
			? parseBannedRights(bannedRightsValue) : std::optional<MTPChatBannedRights>();
		const auto defaultBannedRights = defaultBannedValue.isObject()
			? parseBannedRights(defaultBannedValue) : std::optional<MTPChatBannedRights>();
		if ((adminRightsValue.isObject() && !adminRights)
			|| (bannedRightsValue.isObject() && !bannedRights)
			|| (defaultBannedValue.isObject() && !defaultBannedRights)) {
			return std::nullopt;
		}
		const auto level = (*flags2 & (1 << 10))
			? toInt32(value.value(QStringLiteral("level"))) : std::optional<int>();
		const auto subscriptionUntil = (*flags2 & (1 << 11))
			? toInt32(value.value(QStringLiteral("subscription_until_date"))) : std::optional<int>();
		const auto botVerificationIcon = (*flags2 & (1 << 13))
			? toLong(value.value(QStringLiteral("bot_verification_icon"))) : std::optional<qint64>();
		const auto sendPaidMessagesStars = (*flags2 & (1 << 14))
			? toLong(value.value(QStringLiteral("send_paid_messages_stars"))) : std::optional<qint64>();
		const auto linkedMonoforumId = (*flags2 & (1 << 18))
			? toLong(value.value(QStringLiteral("linked_monoforum_id"))) : std::optional<qint64>();
		const auto linkedCommunityId = (*flags2 & (1 << 20))
			? toLong(value.value(QStringLiteral("linked_community_id"))) : std::optional<qint64>();
		const auto pinnedMessageId = (*flags2 & (1 << 22))
			? toInt32(value.value(QStringLiteral("pinned_msg_id"))) : std::optional<int>();
		if (((*flags2 & (1 << 10)) && !level)
			|| ((*flags2 & (1 << 11)) && !subscriptionUntil)
			|| ((*flags2 & (1 << 13)) && !botVerificationIcon)
			|| ((*flags2 & (1 << 14)) && !sendPaidMessagesStars)
			|| ((*flags2 & (1 << 18)) && !linkedMonoforumId)
			|| ((*flags2 & (1 << 20)) && !linkedCommunityId)
			|| ((*flags2 & (1 << 22)) && !pinnedMessageId)) {
			return std::nullopt;
		}
		auto usernames = QVector<MTPUsername>();
		if (usernamesValue.isArray()) {
			const auto values = usernamesValue.toArray();
			if (values.size() > 100) return std::nullopt;
			for (const auto &item : values) {
				if (!item.isObject()) return std::nullopt;
				const auto object = item.toObject();
				const auto usernameFlags = toInt32(object.value(QStringLiteral("flags")));
				const auto username = object.value(QStringLiteral("username"));
				if (!usernameFlags || (*usernameFlags & ~15)
					|| !username.isString() || username.toString().isEmpty()
					|| username.toString().size() > 256) {
					return std::nullopt;
				}
				usernames.push_back(MTP_username(
					MTP_flags(static_cast<MTPDusername::Flag>(*usernameFlags)),
					MTP_string(username.toString())));
			}
		}
		auto storiesMaxId = MTPRecentStory();
		const auto storiesValue = value.value(QStringLiteral("stories_max_id"));
		if (storiesValue.isObject()) {
			const auto story = storiesValue.toObject();
			const auto storyFlags = toInt32(story.value(QStringLiteral("flags")));
			const auto storyMaxIdValue = story.value(QStringLiteral("max_id"));
			if (!storyFlags || (*storyFlags & ~3)
				|| ((*storyFlags & 2)
					? !storyMaxIdValue.isDouble()
					: !storyMaxIdValue.isNull())) {
				return std::nullopt;
			}
			const auto storyMaxId = storyMaxIdValue.isDouble()
				? toInt32(storyMaxIdValue) : std::optional<int>();
			if (storyMaxIdValue.isDouble() && !storyMaxId) return std::nullopt;
			storiesMaxId = MTP_recentStory(
				MTP_flags(static_cast<MTPDrecentStory::Flag>(*storyFlags)),
				storyMaxId ? MTP_int(*storyMaxId) : MTPint());
		}
		const auto parsePeerColor = [&](const QJsonValue &item)
			-> std::optional<MTPPeerColor> {
			if (!item.isObject()) return std::nullopt;
			const auto object = item.toObject();
			const auto colorKind = object.value(QStringLiteral("kind")).toString();
			const auto colorFlags = toInt32(object.value(QStringLiteral("flags")));
			if (colorKind == QStringLiteral("collectible")) {
				const auto collectibleId = toLong(object.value(QStringLiteral("collectible_id")));
				const auto giftEmojiId = toLong(object.value(QStringLiteral("gift_emoji_id")));
				const auto backgroundEmojiId = toLong(object.value(QStringLiteral("background_emoji_id")));
				const auto accentColor = toInt32(object.value(QStringLiteral("accent_color")));
				const auto colorsValue = object.value(QStringLiteral("colors"));
				const auto darkAccentValue = object.value(QStringLiteral("dark_accent_color"));
				const auto darkColorsValue = object.value(QStringLiteral("dark_colors"));
				if (!colorFlags || (*colorFlags & ~3) || !collectibleId || *collectibleId <= 0
					|| !giftEmojiId || *giftEmojiId <= 0 || !backgroundEmojiId
					|| *backgroundEmojiId <= 0 || !accentColor || !colorsValue.isArray()
					|| ((*colorFlags & 1) ? !darkAccentValue.isDouble() : !darkAccentValue.isNull())
					|| ((*colorFlags & 2) ? !darkColorsValue.isArray() : !darkColorsValue.isNull())) {
					return std::nullopt;
				}
				const auto darkAccent = darkAccentValue.isDouble()
					? toInt32(darkAccentValue) : std::optional<int>();
				if (darkAccentValue.isDouble() && !darkAccent) return std::nullopt;
				const auto parseColors = [&](const QJsonArray &array)
					-> std::optional<QVector<MTPint>> {
					if (array.size() > 256) return std::nullopt;
					auto result = QVector<MTPint>();
					for (const auto &entry : array) {
						const auto number = toInt32(entry);
						if (!number) return std::nullopt;
						result.push_back(MTP_int(*number));
					}
					return result;
				};
				const auto colors = parseColors(colorsValue.toArray());
				const auto darkColors = darkColorsValue.isArray()
					? parseColors(darkColorsValue.toArray()) : std::optional<QVector<MTPint>>();
				if (!colors || (darkColorsValue.isArray() && !darkColors)) return std::nullopt;
				return MTP_peerColorCollectible(
					MTP_flags(static_cast<MTPDpeerColorCollectible::Flag>(*colorFlags)),
					MTP_long(*collectibleId), MTP_long(*giftEmojiId),
					MTP_long(*backgroundEmojiId), MTP_int(*accentColor),
					MTP_vector<MTPint>(std::move(*colors)),
					darkAccent ? MTP_int(*darkAccent) : MTPint(),
					darkColors ? MTP_vector<MTPint>(std::move(*darkColors)) : MTPVector<MTPint>());
			}
		if (colorKind != QStringLiteral("regular")) return std::nullopt;
			const auto color = object.value(QStringLiteral("color"));
			const auto emojiIdValue = object.value(QStringLiteral("background_emoji_id"));
			if (!colorFlags || (*colorFlags & ~3)
				|| ((*colorFlags & 1) ? !color.isDouble() : !color.isNull())
				|| ((*colorFlags & 2) ? !emojiIdValue.isString() : !emojiIdValue.isNull())) {
				return std::nullopt;
			}
			const auto colorNumber = color.isDouble() ? toInt32(color) : std::optional<int>();
			const auto emojiId = emojiIdValue.isString()
				? toLong(emojiIdValue) : std::optional<qint64>();
			if ((color.isDouble() && !colorNumber)
				|| (emojiIdValue.isString() && !emojiId)) {
				return std::nullopt;
			}
			return MTP_peerColor(
				MTP_flags(static_cast<MTPDpeerColor::Flag>(*colorFlags)),
				colorNumber ? MTP_int(*colorNumber) : MTPint(),
				emojiId ? MTP_long(*emojiId) : MTPlong());
		};
		const auto color = colorValue.isObject()
			? parsePeerColor(colorValue) : std::optional<MTPPeerColor>();
		const auto profileColor = profileColorValue.isObject()
			? parsePeerColor(profileColorValue) : std::optional<MTPPeerColor>();
		if ((colorValue.isObject() && !color)
			|| (profileColorValue.isObject() && !profileColor)) {
			return std::nullopt;
		}
		auto emojiStatus = MTPEmojiStatus();
		if (emojiStatusValue.isObject()) {
			const auto object = emojiStatusValue.toObject();
			const auto statusKind = object.value(QStringLiteral("kind")).toString();
			if (statusKind == QStringLiteral("empty")) {
				emojiStatus = MTP_emojiStatusEmpty();
			} else if (statusKind == QStringLiteral("emoji")) {
				const auto statusFlags = toInt32(object.value(QStringLiteral("flags")));
				const auto documentId = toLong(object.value(QStringLiteral("document_id")));
				const auto untilValue = object.value(QStringLiteral("until"));
				if (!statusFlags || (*statusFlags & ~1) || !documentId || *documentId <= 0
					|| ((*statusFlags & 1) ? !untilValue.isDouble() : !untilValue.isNull())) {
					return std::nullopt;
				}
				const auto until = untilValue.isDouble()
					? toInt32(untilValue) : std::optional<int>();
				if (untilValue.isDouble() && !until) return std::nullopt;
				emojiStatus = MTP_emojiStatus(
					MTP_flags(static_cast<MTPDemojiStatus::Flag>(*statusFlags)),
					MTP_long(*documentId), until ? MTP_int(*until) : MTPint());
			} else if (statusKind == QStringLiteral("collectible")) {
				const auto statusFlags = toInt32(object.value(QStringLiteral("flags")));
				const auto collectibleId = toLong(object.value(QStringLiteral("collectible_id")));
				const auto documentId = toLong(object.value(QStringLiteral("document_id")));
				const auto title = object.value(QStringLiteral("title"));
				const auto slug = object.value(QStringLiteral("slug"));
				const auto patternDocumentId = toLong(object.value(QStringLiteral("pattern_document_id")));
				const auto centerColor = toInt32(object.value(QStringLiteral("center_color")));
				const auto edgeColor = toInt32(object.value(QStringLiteral("edge_color")));
				const auto patternColor = toInt32(object.value(QStringLiteral("pattern_color")));
				const auto textColor = toInt32(object.value(QStringLiteral("text_color")));
				const auto untilValue = object.value(QStringLiteral("until"));
				if (!statusFlags || (*statusFlags & ~1) || !collectibleId || *collectibleId <= 0
					|| !documentId || *documentId <= 0 || !title.isString() || !slug.isString()
					|| !patternDocumentId || *patternDocumentId <= 0 || !centerColor
					|| !edgeColor || !patternColor || !textColor
					|| ((*statusFlags & 1) ? !untilValue.isDouble() : !untilValue.isNull())) {
					return std::nullopt;
				}
				const auto until = untilValue.isDouble()
					? toInt32(untilValue) : std::optional<int>();
				if (untilValue.isDouble() && !until) return std::nullopt;
				emojiStatus = MTP_emojiStatusCollectible(
					MTP_flags(static_cast<MTPDemojiStatusCollectible::Flag>(*statusFlags)),
					MTP_long(*collectibleId), MTP_long(*documentId),
					MTP_string(title.toString()), MTP_string(slug.toString()),
					MTP_long(*patternDocumentId), MTP_int(*centerColor), MTP_int(*edgeColor),
					MTP_int(*patternColor), MTP_int(*textColor),
					until ? MTP_int(*until) : MTPint());
			} else {
				return std::nullopt;
			}
		}
		const auto combinedFlags = uint64(*flags)
			| (uint64(*flags2) << 32);
		return MTP_channel(MTP_flags(static_cast<MTPDchannel::Flag>(combinedFlags)),
			MTP_long(*id),
			accessHash ? MTP_long(*accessHash) : MTPlong(),
			MTP_string(title.toString()),
			usernameValue.isString() ? MTP_string(usernameValue.toString()) : MTPstring(),
			photo, MTP_int(*date), MTP_vector<MTPRestrictionReason>(std::move(restrictions)),
			adminRights ? *adminRights : MTPChatAdminRights(),
			bannedRights ? *bannedRights : MTPChatBannedRights(),
			defaultBannedRights ? *defaultBannedRights : MTPChatBannedRights(),
			participants ? MTP_int(*participants) : MTPint(),
			MTP_vector<MTPUsername>(std::move(usernames)), storiesMaxId,
			color ? *color : MTPPeerColor(),
			profileColor ? *profileColor : MTPPeerColor(),
			emojiStatus, level ? MTP_int(*level) : MTPint(),
			subscriptionUntil ? MTP_int(*subscriptionUntil) : MTPint(),
			botVerificationIcon ? MTP_long(*botVerificationIcon) : MTPlong(),
			sendPaidMessagesStars ? MTP_long(*sendPaidMessagesStars) : MTPlong(),
			linkedMonoforumId ? MTP_long(*linkedMonoforumId) : MTPlong(),
			linkedCommunityId ? MTP_long(*linkedCommunityId) : MTPlong(),
			pinnedMessageId ? MTP_int(*pinnedMessageId) : MTPint());
	}
	return std::nullopt;
}

std::optional<MTPPageBlock> ParsePluginPageBlock(
		const QJsonObject &value,
		int depth = 0) {
	if (depth > 32) return std::nullopt;
	const auto toInt32 = [](const QJsonValue &value) -> std::optional<int> {
		if (!value.isDouble()) return std::nullopt;
		const auto number = value.toDouble();
		if (!std::isfinite(number)
			|| number < std::numeric_limits<std::int32_t>::min()
			|| number > std::numeric_limits<std::int32_t>::max()
			|| std::floor(number) != number) {
			return std::nullopt;
		}
		return int(number);
	};
	const auto kind = value.value(QStringLiteral("kind")).toString();
	if (kind == QStringLiteral("channel")) {
		const auto chatValue = value.value(QStringLiteral("channel"));
		if (!chatValue.isObject()) return std::nullopt;
		const auto chat = ParsePluginChat(chatValue.toObject());
		return chat ? std::optional<MTPPageBlock>(MTP_pageBlockChannel(*chat))
			: std::nullopt;
	}
	if (kind == QStringLiteral("unsupported")) {
		return MTP_pageBlockUnsupported();
	}
	if (kind == QStringLiteral("divider")) {
		return MTP_pageBlockDivider();
	}
	if (kind == QStringLiteral("anchor")) {
		const auto name = value.value(QStringLiteral("name"));
		if (!name.isString()) return std::nullopt;
		return MTP_pageBlockAnchor(MTP_string(name.toString()));
	}
	if (kind == QStringLiteral("math")) {
		const auto source = value.value(QStringLiteral("source"));
		if (!source.isString()) return std::nullopt;
		return MTP_pageBlockMath(MTP_string(source.toString()));
	}
	if (kind == QStringLiteral("cover")) {
		const auto cover = value.value(QStringLiteral("cover"));
		if (!cover.isObject()) return std::nullopt;
		const auto parsed = ParsePluginPageBlock(cover.toObject(), depth + 1);
		return parsed ? std::optional<MTPPageBlock>(MTP_pageBlockCover(*parsed))
			: std::nullopt;
	}
	if (kind == QStringLiteral("details")
		|| kind == QStringLiteral("blockquote_blocks")) {
		const auto blocksValue = value.value(QStringLiteral("blocks"));
		const auto titleValue = value.value(kind == QStringLiteral("details")
			? QStringLiteral("title") : QStringLiteral("caption"));
		const auto open = value.value(kind == QStringLiteral("details")
			? QStringLiteral("open") : QStringLiteral("collapsed"));
		if (!blocksValue.isArray() || blocksValue.toArray().size() > 500
			|| !titleValue.isObject() || !open.isBool()) {
			return std::nullopt;
		}
		const auto title = ParsePluginRichText(titleValue.toObject());
		if (!title) return std::nullopt;
		auto blocks = QVector<MTPPageBlock>();
		for (const auto &item : blocksValue.toArray()) {
			if (!item.isObject()) return std::nullopt;
			const auto parsed = ParsePluginPageBlock(item.toObject(), depth + 1);
			if (!parsed) return std::nullopt;
			blocks.push_back(*parsed);
		}
		if (kind == QStringLiteral("details")) {
			auto flags = MTPDpageBlockDetails::Flags();
			if (open.toBool()) flags |= MTPDpageBlockDetails::Flag::f_open;
			return MTP_pageBlockDetails(MTP_flags(flags),
				MTP_vector<MTPPageBlock>(std::move(blocks)), *title);
		}
		auto flags = MTPDpageBlockBlockquoteBlocks::Flags();
		if (open.toBool()) {
			flags |= MTPDpageBlockBlockquoteBlocks::Flag::f_collapsed;
		}
		return MTP_pageBlockBlockquoteBlocks(MTP_flags(flags),
			MTP_vector<MTPPageBlock>(std::move(blocks)), *title);
	}
	if (kind == QStringLiteral("collage")
		|| kind == QStringLiteral("slideshow")) {
		const auto itemsValue = value.value(QStringLiteral("items"));
		const auto captionValue = value.value(QStringLiteral("caption"));
		if (!itemsValue.isArray() || itemsValue.toArray().isEmpty()
			|| itemsValue.toArray().size() > 500 || !captionValue.isObject()) {
			return std::nullopt;
		}
		const auto captionObject = captionValue.toObject();
		const auto captionText = ParsePluginRichText(
			captionObject.value(QStringLiteral("text")).toObject());
		const auto captionCredit = ParsePluginRichText(
			captionObject.value(QStringLiteral("credit")).toObject());
		if (!captionText || !captionCredit) return std::nullopt;
		auto items = QVector<MTPPageBlock>();
		for (const auto &item : itemsValue.toArray()) {
			if (!item.isObject()) return std::nullopt;
			const auto parsed = ParsePluginPageBlock(item.toObject(), depth + 1);
			if (!parsed) return std::nullopt;
			items.push_back(*parsed);
		}
		const auto pageCaption = MTP_pageCaption(*captionText, *captionCredit);
		if (kind == QStringLiteral("collage")) {
			return MTP_pageBlockCollage(
				MTP_vector<MTPPageBlock>(std::move(items)), pageCaption);
		}
		return MTP_pageBlockSlideshow(
			MTP_vector<MTPPageBlock>(std::move(items)), pageCaption);
	}
	if (kind == QStringLiteral("list")
		|| kind == QStringLiteral("ordered_list")) {
		const auto itemsValue = value.value(QStringLiteral("items"));
		const auto ordered = (kind == QStringLiteral("ordered_list"));
		if (!itemsValue.isArray() || itemsValue.toArray().size() > 500) {
			return std::nullopt;
		}
		auto items = QVector<MTPPageListItem>();
		auto orderedItems = QVector<MTPPageListOrderedItem>();
		for (const auto &itemValue : itemsValue.toArray()) {
			if (!itemValue.isObject()) return std::nullopt;
			const auto item = itemValue.toObject();
			const auto itemKind = item.value(QStringLiteral("kind")).toString();
			const auto checkbox = item.value(QStringLiteral("checkbox"));
			const auto checked = item.value(QStringLiteral("checked"));
			if (!checkbox.isBool() || !checked.isBool()) return std::nullopt;
			const auto isBlocks = itemKind.endsWith(QStringLiteral("blocks"));
			if (ordered != itemKind.startsWith(QStringLiteral("ordered_"))) {
				return std::nullopt;
			}
			if (ordered) {
				if (itemKind != QStringLiteral("ordered_text")
					&& itemKind != QStringLiteral("ordered_blocks")) {
					return std::nullopt;
				}
			const auto num = item.value(QStringLiteral("num"));
			const auto itemType = item.value(QStringLiteral("type"));
			const auto itemNumber = item.value(QStringLiteral("value"));
			if ((!num.isNull() && !num.isString())
				|| (!itemType.isNull() && !itemType.isString())) {
				return std::nullopt;
			}
			const auto parsedNumber = itemNumber.isNull()
				? std::optional<int>(0)
				: toInt32(itemNumber);
			if (!parsedNumber) return std::nullopt;
			const auto number = *parsedNumber;
			const auto numberString = num.isNull() ? MTPstring() : MTP_string(num.toString());
			const auto typeString = itemType.isNull() ? MTPstring() : MTP_string(itemType.toString());
			if (isBlocks) {
				const auto nestedValue = item.value(QStringLiteral("blocks"));
				if (!nestedValue.isArray() || nestedValue.toArray().size() > 500) {
					return std::nullopt;
				}
				auto nested = QVector<MTPPageBlock>();
				for (const auto &child : nestedValue.toArray()) {
					if (!child.isObject()) return std::nullopt;
					const auto parsed = ParsePluginPageBlock(child.toObject(), depth + 1);
					if (!parsed) return std::nullopt;
					nested.push_back(*parsed);
				}
				auto flags = MTPDpageListOrderedItemBlocks::Flags();
				if (checkbox.toBool()) flags |= MTPDpageListOrderedItemBlocks::Flag::f_checkbox;
				if (checked.toBool()) flags |= MTPDpageListOrderedItemBlocks::Flag::f_checked;
				if (!num.isNull()) flags |= MTPDpageListOrderedItemBlocks::Flag::f_num;
				if (!itemNumber.isNull()) flags |= MTPDpageListOrderedItemBlocks::Flag::f_value;
				if (!itemType.isNull()) flags |= MTPDpageListOrderedItemBlocks::Flag::f_type;
				orderedItems.push_back(MTP_pageListOrderedItemBlocks(
					MTP_flags(flags), numberString,
					MTP_vector<MTPPageBlock>(std::move(nested)),
					itemNumber.isNull() ? MTPint() : MTP_int(number), typeString));
			} else {
				const auto textValue = item.value(QStringLiteral("text"));
				if (!textValue.isObject()) return std::nullopt;
				const auto text = ParsePluginRichText(textValue.toObject());
				if (!text) return std::nullopt;
				auto flags = MTPDpageListOrderedItemText::Flags();
				if (checkbox.toBool()) flags |= MTPDpageListOrderedItemText::Flag::f_checkbox;
				if (checked.toBool()) flags |= MTPDpageListOrderedItemText::Flag::f_checked;
				if (!num.isNull()) flags |= MTPDpageListOrderedItemText::Flag::f_num;
				if (!itemNumber.isNull()) flags |= MTPDpageListOrderedItemText::Flag::f_value;
				if (!itemType.isNull()) flags |= MTPDpageListOrderedItemText::Flag::f_type;
				orderedItems.push_back(MTP_pageListOrderedItemText(
					MTP_flags(flags), numberString, *text,
					itemNumber.isNull() ? MTPint() : MTP_int(number), typeString));
			}
			} else {
				if (itemKind != QStringLiteral("text")
					&& itemKind != QStringLiteral("blocks")) {
					return std::nullopt;
				}
				if (isBlocks) {
					const auto nestedValue = item.value(QStringLiteral("blocks"));
					if (!nestedValue.isArray() || nestedValue.toArray().size() > 500) {
						return std::nullopt;
					}
					auto nested = QVector<MTPPageBlock>();
					for (const auto &child : nestedValue.toArray()) {
						if (!child.isObject()) return std::nullopt;
						const auto parsed = ParsePluginPageBlock(child.toObject(), depth + 1);
						if (!parsed) return std::nullopt;
						nested.push_back(*parsed);
					}
					auto flags = MTPDpageListItemBlocks::Flags();
					if (checkbox.toBool()) flags |= MTPDpageListItemBlocks::Flag::f_checkbox;
					if (checked.toBool()) flags |= MTPDpageListItemBlocks::Flag::f_checked;
					items.push_back(MTP_pageListItemBlocks(MTP_flags(flags),
						MTP_vector<MTPPageBlock>(std::move(nested))));
				} else {
					const auto textValue = item.value(QStringLiteral("text"));
					if (!textValue.isObject()) return std::nullopt;
					const auto text = ParsePluginRichText(textValue.toObject());
					if (!text) return std::nullopt;
					auto flags = MTPDpageListItemText::Flags();
					if (checkbox.toBool()) flags |= MTPDpageListItemText::Flag::f_checkbox;
					if (checked.toBool()) flags |= MTPDpageListItemText::Flag::f_checked;
					items.push_back(MTP_pageListItemText(MTP_flags(flags), *text));
				}
			}
		}
		if (!ordered) {
			return MTP_pageBlockList(MTP_vector<MTPPageListItem>(std::move(items)));
		}
		const auto reversed = value.value(QStringLiteral("reversed"));
		const auto start = value.value(QStringLiteral("start"));
		const auto listType = value.value(QStringLiteral("type"));
		if (!reversed.isBool() || (!start.isNull() && !start.isDouble())
			|| (!listType.isNull() && !listType.isString())) {
			return std::nullopt;
		}
		const auto startValue = start.isNull()
			? std::optional<int>(0) : toInt32(start);
		if (!startValue) return std::nullopt;
		auto flags = MTPDpageBlockOrderedList::Flags();
		if (reversed.toBool()) flags |= MTPDpageBlockOrderedList::Flag::f_reversed;
		if (!start.isNull()) flags |= MTPDpageBlockOrderedList::Flag::f_start;
		if (!listType.isNull()) flags |= MTPDpageBlockOrderedList::Flag::f_type;
		return MTP_pageBlockOrderedList(MTP_flags(flags),
			MTP_vector<MTPPageListOrderedItem>(std::move(orderedItems)),
			start.isNull() ? MTPint() : MTP_int(*startValue),
			listType.isNull() ? MTPstring() : MTP_string(listType.toString()));
	}
	if (kind == QStringLiteral("table")) {
		const auto rowsValue = value.value(QStringLiteral("rows"));
		const auto titleValue = value.value(QStringLiteral("title"));
		const auto bordered = value.value(QStringLiteral("bordered"));
		const auto striped = value.value(QStringLiteral("striped"));
		const auto compact = value.value(QStringLiteral("compact"));
		if (!rowsValue.isArray() || rowsValue.toArray().size() > 500
			|| !titleValue.isObject() || !bordered.isBool()
			|| !striped.isBool() || !compact.isBool()) {
			return std::nullopt;
		}
		const auto title = ParsePluginRichText(titleValue.toObject());
		if (!title) return std::nullopt;
		auto rows = QVector<MTPPageTableRow>();
		for (const auto &rowValue : rowsValue.toArray()) {
			if (!rowValue.isArray() || rowValue.toArray().size() > 500) {
				return std::nullopt;
			}
			auto cells = QVector<MTPPageTableCell>();
			for (const auto &cellValue : rowValue.toArray()) {
				if (!cellValue.isObject()) return std::nullopt;
				const auto cell = cellValue.toObject();
				const auto header = cell.value(QStringLiteral("header"));
				const auto center = cell.value(QStringLiteral("align_center"));
				const auto right = cell.value(QStringLiteral("align_right"));
				const auto middle = cell.value(QStringLiteral("valign_middle"));
				const auto bottom = cell.value(QStringLiteral("valign_bottom"));
				const auto textValue = cell.value(QStringLiteral("text"));
				const auto colspanValue = cell.value(QStringLiteral("colspan"));
				const auto rowspanValue = cell.value(QStringLiteral("rowspan"));
				if (!header.isBool() || !center.isBool() || !right.isBool()
					|| !middle.isBool() || !bottom.isBool()
					|| !textValue.isObject() || !colspanValue.isDouble()
					|| !rowspanValue.isDouble()) {
					return std::nullopt;
				}
				const auto colspan = toInt32(colspanValue);
				const auto rowspan = toInt32(rowspanValue);
				if (!colspan || !rowspan || *colspan <= 0 || *rowspan <= 0) {
					return std::nullopt;
				}
				const auto text = ParsePluginRichText(textValue.toObject());
				if (!text) return std::nullopt;
				auto flags = MTPDpageTableCell::Flags();
				if (header.toBool()) flags |= MTPDpageTableCell::Flag::f_header;
				if (center.toBool()) flags |= MTPDpageTableCell::Flag::f_align_center;
				if (right.toBool()) flags |= MTPDpageTableCell::Flag::f_align_right;
				if (middle.toBool()) flags |= MTPDpageTableCell::Flag::f_valign_middle;
				if (bottom.toBool()) flags |= MTPDpageTableCell::Flag::f_valign_bottom;
				if (*colspan != 1) flags |= MTPDpageTableCell::Flag::f_colspan;
				if (*rowspan != 1) flags |= MTPDpageTableCell::Flag::f_rowspan;
				const auto plainText = (textValue.toObject().value(QStringLiteral("kind"))
					.toString() != QStringLiteral("empty"));
				if (plainText) flags |= MTPDpageTableCell::Flag::f_text;
				cells.push_back(MTP_pageTableCell(MTP_flags(flags), *text,
					*colspan != 1 ? MTP_int(*colspan) : MTPint(),
					*rowspan != 1 ? MTP_int(*rowspan) : MTPint()));
			}
			rows.push_back(MTP_pageTableRow(MTP_vector<MTPPageTableCell>(std::move(cells))));
		}
		auto flags = MTPDpageBlockTable::Flags();
		if (bordered.toBool()) flags |= MTPDpageBlockTable::Flag::f_bordered;
		if (striped.toBool()) flags |= MTPDpageBlockTable::Flag::f_striped;
		if (compact.toBool()) flags |= MTPDpageBlockTable::Flag::f_compact;
		return MTP_pageBlockTable(MTP_flags(flags), *title,
			MTP_vector<MTPPageTableRow>(std::move(rows)));
	}
	if (kind == QStringLiteral("audio")
		|| kind == QStringLiteral("document")) {
		bool mediaIdValid = false;
		const auto mediaId = value.value(QStringLiteral("media_id"))
			.toString().toLongLong(&mediaIdValid);
		const auto caption = value.value(QStringLiteral("caption"));
		if (!mediaIdValid || mediaId <= 0 || !caption.isObject()) {
			return std::nullopt;
		}
		const auto captionObject = caption.toObject();
		const auto captionText = ParsePluginRichText(
			captionObject.value(QStringLiteral("text")).toObject());
		const auto captionCredit = ParsePluginRichText(
			captionObject.value(QStringLiteral("credit")).toObject());
		if (!captionText || !captionCredit) return std::nullopt;
		const auto pageCaption = MTP_pageCaption(*captionText, *captionCredit);
		return kind == QStringLiteral("audio")
			? std::optional<MTPPageBlock>(MTP_pageBlockAudio(
				MTP_long(mediaId), pageCaption))
			: std::optional<MTPPageBlock>(MTP_pageBlockDocument(
				MTP_long(mediaId), pageCaption));
	}
	if (kind == QStringLiteral("map")) {
		const auto latitude = value.value(QStringLiteral("latitude"));
		const auto longitude = value.value(QStringLiteral("longitude"));
		const auto zoom = toInt32(value.value(QStringLiteral("zoom")));
		const auto width = toInt32(value.value(QStringLiteral("width")));
		const auto height = toInt32(value.value(QStringLiteral("height")));
		const auto caption = value.value(QStringLiteral("caption"));
		if (!latitude.isDouble() || !longitude.isDouble()
			|| !zoom || *zoom <= 0 || !width || *width < 0
			|| !height || *height < 0 || !caption.isObject()
			|| !std::isfinite(latitude.toDouble())
			|| !std::isfinite(longitude.toDouble())
			|| latitude.toDouble() < -90 || latitude.toDouble() > 90
			|| longitude.toDouble() < -180 || longitude.toDouble() > 180) {
			return std::nullopt;
		}
		const auto captionObject = caption.toObject();
		const auto captionText = ParsePluginRichText(
			captionObject.value(QStringLiteral("text")).toObject());
		const auto captionCredit = ParsePluginRichText(
			captionObject.value(QStringLiteral("credit")).toObject());
		if (!captionText || !captionCredit) return std::nullopt;
		const auto point = MTP_inputGeoPoint(MTP_flags(0),
			MTP_double(latitude.toDouble()), MTP_double(longitude.toDouble()), MTPint());
		return MTP_inputPageBlockMap(point, MTP_int(*zoom),
			MTP_int(*width > 0 ? *width : 400),
			MTP_int(*height > 0 ? *height : 200),
			MTP_pageCaption(*captionText, *captionCredit));
	}
	if (kind == QStringLiteral("button_row")) {
		const auto buttonsValue = value.value(QStringLiteral("buttons"));
		const auto alignment = value.value(QStringLiteral("alignment"));
		if (!buttonsValue.isArray() || buttonsValue.toArray().isEmpty()
			|| buttonsValue.toArray().size() > 100 || !alignment.isString()) {
			return std::nullopt;
		}
		auto flags = MTPDpageBlockButtonRow::Flags();
		const auto align = alignment.toString();
		if (align == QStringLiteral("left")) {
			flags |= MTPDpageBlockButtonRow::Flag::f_align_left;
		} else if (align == QStringLiteral("center")) {
			flags |= MTPDpageBlockButtonRow::Flag::f_align_center;
		} else if (align == QStringLiteral("right")) {
			flags |= MTPDpageBlockButtonRow::Flag::f_align_right;
		} else if (align != QStringLiteral("stretch")) {
			return std::nullopt;
		}
		auto buttons = QVector<MTPPageButton>();
		for (const auto &buttonValue : buttonsValue.toArray()) {
			if (!buttonValue.isObject()) return std::nullopt;
			const auto button = buttonValue.toObject();
			const auto textValue = button.value(QStringLiteral("text"));
			const auto styleValue = button.value(QStringLiteral("style"));
			if (!textValue.isObject()
				|| (!styleValue.isNull() && !styleValue.isObject())) {
				return std::nullopt;
			}
			const auto text = ParsePluginRichText(textValue.toObject());
			const auto type = ParsePluginInlineButtonType(button);
			if (!text || !type) return std::nullopt;
			auto buttonFlags = MTPDpageButton::Flags();
			auto style = MTPRichButtonStyle();
			if (styleValue.isObject()) {
				const auto styleObject = styleValue.toObject();
				const auto primary = styleObject.value(QStringLiteral("bg_primary"));
				const auto danger = styleObject.value(QStringLiteral("bg_danger"));
				const auto success = styleObject.value(QStringLiteral("bg_success"));
				const auto link = styleObject.value(QStringLiteral("link"));
				if (!primary.isBool() || !danger.isBool()
					|| !success.isBool() || !link.isBool()) {
					return std::nullopt;
				}
				auto styleFlags = MTPDrichButtonStyle::Flags();
				if (primary.toBool()) styleFlags |= MTPDrichButtonStyle::Flag::f_bg_primary;
				if (danger.toBool()) styleFlags |= MTPDrichButtonStyle::Flag::f_bg_danger;
				if (success.toBool()) styleFlags |= MTPDrichButtonStyle::Flag::f_bg_success;
				if (link.toBool()) styleFlags |= MTPDrichButtonStyle::Flag::f_link;
				style = MTP_richButtonStyle(MTP_flags(styleFlags));
				buttonFlags |= MTPDpageButton::Flag::f_style;
			}
			buttons.push_back(MTP_pageButton(MTP_flags(buttonFlags), *text,
				*type, style));
		}
		return MTP_pageBlockButtonRow(MTP_flags(flags),
			MTP_vector<MTPPageButton>(std::move(buttons)));
	}
	if (kind == QStringLiteral("embed")) {
		const auto fullWidth = value.value(QStringLiteral("full_width"));
		const auto allowScrolling = value.value(QStringLiteral("allow_scrolling"));
		const auto url = value.value(QStringLiteral("url"));
		const auto html = value.value(QStringLiteral("html"));
		const auto poster = value.value(QStringLiteral("poster_photo_id"));
		const auto width = value.value(QStringLiteral("width"));
		const auto height = value.value(QStringLiteral("height"));
		const auto caption = value.value(QStringLiteral("caption"));
		if (!fullWidth.isBool() || !allowScrolling.isBool()
			|| (!url.isNull() && !url.isString())
			|| (!html.isNull() && !html.isString())
			|| (!poster.isNull() && !poster.isString())
			|| (!width.isNull() && !width.isDouble())
			|| (!height.isNull() && !height.isDouble())
			|| !caption.isObject()) {
			return std::nullopt;
		}
		const auto parsedWidth = width.isNull()
			? std::optional<int>() : toInt32(width);
		const auto parsedHeight = height.isNull()
			? std::optional<int>() : toInt32(height);
		if ((!parsedWidth != !parsedHeight)
			|| (parsedWidth && (*parsedWidth <= 0 || *parsedHeight <= 0))) {
			return std::nullopt;
		}
		bool posterValid = poster.isNull();
		qint64 posterId = 0;
		if (!poster.isNull()) posterId = poster.toString().toLongLong(&posterValid);
		if (!posterValid || (!poster.isNull() && posterId <= 0)) {
			return std::nullopt;
		}
		const auto captionObject = caption.toObject();
		const auto captionText = ParsePluginRichText(
			captionObject.value(QStringLiteral("text")).toObject());
		const auto captionCredit = ParsePluginRichText(
			captionObject.value(QStringLiteral("credit")).toObject());
		if (!captionText || !captionCredit) return std::nullopt;
		auto flags = MTPDpageBlockEmbed::Flags();
		if (fullWidth.toBool()) flags |= MTPDpageBlockEmbed::Flag::f_full_width;
		if (allowScrolling.toBool()) flags |= MTPDpageBlockEmbed::Flag::f_allow_scrolling;
		if (url.isString()) flags |= MTPDpageBlockEmbed::Flag::f_url;
		if (html.isString()) flags |= MTPDpageBlockEmbed::Flag::f_html;
		if (!poster.isNull()) flags |= MTPDpageBlockEmbed::Flag::f_poster_photo_id;
		if (parsedWidth) flags |= MTPDpageBlockEmbed::Flag::f_w;
		return MTP_pageBlockEmbed(MTP_flags(flags),
			url.isString() ? MTP_string(url.toString()) : MTPstring(),
			html.isString() ? MTP_string(html.toString()) : MTPstring(),
			poster.isNull() ? MTPlong() : MTP_long(posterId),
			parsedWidth ? MTP_int(*parsedWidth) : MTPint(),
			parsedHeight ? MTP_int(*parsedHeight) : MTPint(),
			MTP_pageCaption(*captionText, *captionCredit));
	}
	if (kind == QStringLiteral("embed_post")) {
		const auto url = value.value(QStringLiteral("url"));
		const auto webpageIdValue = value.value(QStringLiteral("webpage_id"));
		const auto authorPhotoValue = value.value(QStringLiteral("author_photo_id"));
		const auto author = value.value(QStringLiteral("author"));
		const auto date = toInt32(value.value(QStringLiteral("date")));
		const auto nestedValue = value.value(QStringLiteral("blocks"));
		const auto caption = value.value(QStringLiteral("caption"));
		bool webpageIdValid = false, authorPhotoValid = false;
		const auto webpageId = webpageIdValue.toString().toLongLong(&webpageIdValid);
		const auto authorPhotoId = authorPhotoValue.toString().toLongLong(&authorPhotoValid);
		if (!url.isString() || !webpageIdValue.isString()
			|| !authorPhotoValue.isString()
			|| !author.isString() || !date || !nestedValue.isArray()
			|| nestedValue.toArray().size() > 500 || !caption.isObject()) {
			return std::nullopt;
		}
		if (!webpageIdValid || !authorPhotoValid) return std::nullopt;
		const auto captionObject = caption.toObject();
		const auto captionText = ParsePluginRichText(
			captionObject.value(QStringLiteral("text")).toObject());
		const auto captionCredit = ParsePluginRichText(
			captionObject.value(QStringLiteral("credit")).toObject());
		if (!captionText || !captionCredit) return std::nullopt;
		auto nested = QVector<MTPPageBlock>();
		for (const auto &child : nestedValue.toArray()) {
			if (!child.isObject()) return std::nullopt;
			const auto parsed = ParsePluginPageBlock(child.toObject(), depth + 1);
			if (!parsed) return std::nullopt;
			nested.push_back(*parsed);
		}
		return MTP_pageBlockEmbedPost(MTP_string(url.toString()),
			MTP_long(webpageId), MTP_long(authorPhotoId),
			MTP_string(author.toString()), MTP_int(*date),
			MTP_vector<MTPPageBlock>(std::move(nested)),
			MTP_pageCaption(*captionText, *captionCredit));
	}
	if (kind == QStringLiteral("related_articles")) {
		const auto titleValue = value.value(QStringLiteral("title"));
		const auto articlesValue = value.value(QStringLiteral("articles"));
		if (!titleValue.isObject() || !articlesValue.isArray()
			|| articlesValue.toArray().size() > 500) {
			return std::nullopt;
		}
		const auto title = ParsePluginRichText(titleValue.toObject());
		if (!title) return std::nullopt;
		auto articles = QVector<MTPPageRelatedArticle>();
		for (const auto &articleValue : articlesValue.toArray()) {
			if (!articleValue.isObject()) return std::nullopt;
			const auto article = articleValue.toObject();
			const auto url = article.value(QStringLiteral("url"));
			const auto webpageIdValue = article.value(QStringLiteral("webpage_id"));
			const auto articleTitle = article.value(QStringLiteral("title"));
			const auto description = article.value(QStringLiteral("description"));
			const auto photoValue = article.value(QStringLiteral("photo_id"));
			const auto author = article.value(QStringLiteral("author"));
			const auto dateValue = article.value(QStringLiteral("published_date"));
			bool webpageIdValid = false, photoValid = photoValue.isNull();
			const auto webpageId = webpageIdValue.toString().toLongLong(&webpageIdValid);
			qint64 photoId = 0;
			if (!photoValue.isNull()) photoId = photoValue.toString().toLongLong(&photoValid);
			if (!url.isString() || !webpageIdValue.isString() || !webpageIdValid
				|| (!articleTitle.isNull() && !articleTitle.isString())
				|| (!description.isNull() && !description.isString())
				|| (!photoValue.isNull() && (!photoValue.isString()
					|| !photoValid || photoId <= 0))
				|| (!author.isNull() && !author.isString())
				|| (!dateValue.isNull() && !dateValue.isDouble())) {
				return std::nullopt;
			}
			const auto date = dateValue.isNull()
				? std::optional<int>() : toInt32(dateValue);
			if (!dateValue.isNull() && !date) return std::nullopt;
			auto flags = MTPDpageRelatedArticle::Flags();
			if (articleTitle.isString()) flags |= MTPDpageRelatedArticle::Flag::f_title;
			if (description.isString()) flags |= MTPDpageRelatedArticle::Flag::f_description;
			if (!photoValue.isNull()) flags |= MTPDpageRelatedArticle::Flag::f_photo_id;
			if (author.isString()) flags |= MTPDpageRelatedArticle::Flag::f_author;
			if (date) flags |= MTPDpageRelatedArticle::Flag::f_published_date;
			articles.push_back(MTP_pageRelatedArticle(MTP_flags(flags),
				MTP_string(url.toString()), MTP_long(webpageId),
				articleTitle.isString() ? MTP_string(articleTitle.toString()) : MTPstring(),
				description.isString() ? MTP_string(description.toString()) : MTPstring(),
				photoValue.isNull() ? MTPlong() : MTP_long(photoId),
				author.isString() ? MTP_string(author.toString()) : MTPstring(),
				date ? MTP_int(*date) : MTPint()));
		}
		return MTP_pageBlockRelatedArticles(*title,
			MTP_vector<MTPPageRelatedArticle>(std::move(articles)));
	}
	if (kind == QStringLiteral("blockquote")
		|| kind == QStringLiteral("pullquote")) {
		const auto richText = value.value(QStringLiteral("text"));
		const auto caption = value.value(QStringLiteral("caption"));
		const auto text = richText.isObject()
			? ParsePluginRichText(richText.toObject())
			: std::optional<MTPRichText>();
		const auto captionText = caption.isObject()
			? ParsePluginRichText(caption.toObject())
			: std::optional<MTPRichText>();
		if (!text || !captionText) return std::nullopt;
		if (kind == QStringLiteral("pullquote")) {
			return MTP_pageBlockPullquote(*text, *captionText);
		}
		const auto collapsed = value.value(QStringLiteral("collapsed"));
		if (!collapsed.isBool()) return std::nullopt;
		auto flags = MTPDpageBlockBlockquote::Flags();
		if (collapsed.toBool()) {
			flags |= MTPDpageBlockBlockquote::Flag::f_collapsed;
		}
		return MTP_pageBlockBlockquote(MTP_flags(flags), *text, *captionText);
	}
	if (kind == QStringLiteral("video")) {
		bool videoIdValid = false;
		const auto videoId = value.value(QStringLiteral("video_id"))
			.toString().toLongLong(&videoIdValid);
		const auto autoplay = value.value(QStringLiteral("autoplay"));
		const auto loop = value.value(QStringLiteral("loop"));
		const auto spoiler = value.value(QStringLiteral("spoiler"));
		const auto caption = value.value(QStringLiteral("caption")).toObject();
		const auto captionText = ParsePluginRichText(
			caption.value(QStringLiteral("text")).toObject());
		const auto captionCredit = ParsePluginRichText(
			caption.value(QStringLiteral("credit")).toObject());
		if (!videoIdValid || videoId <= 0 || !autoplay.isBool()
			|| !loop.isBool() || !spoiler.isBool()
			|| !captionText || !captionCredit) {
			return std::nullopt;
		}
		auto flags = MTPDpageBlockVideo::Flags();
		if (autoplay.toBool()) {
			flags |= MTPDpageBlockVideo::Flag::f_autoplay;
		}
		if (loop.toBool()) {
			flags |= MTPDpageBlockVideo::Flag::f_loop;
		}
		if (spoiler.toBool()) {
			flags |= MTPDpageBlockVideo::Flag::f_spoiler;
		}
		return MTP_pageBlockVideo(MTP_flags(flags), MTP_long(videoId),
			MTP_pageCaption(*captionText, *captionCredit));
	}
	if (kind == QStringLiteral("photo")) {
		bool photoIdValid = false;
		const auto photoId = value.value(QStringLiteral("photo_id"))
			.toString().toLongLong(&photoIdValid);
		const auto spoiler = value.value(QStringLiteral("spoiler"));
		const auto caption = value.value(QStringLiteral("caption")).toObject();
		const auto captionText = ParsePluginRichText(
			caption.value(QStringLiteral("text")).toObject());
		const auto captionCredit = ParsePluginRichText(
			caption.value(QStringLiteral("credit")).toObject());
		if (!photoIdValid || photoId <= 0 || !spoiler.isBool()
			|| !captionText || !captionCredit) {
			return std::nullopt;
		}
		auto flags = MTPDpageBlockPhoto::Flags();
		if (spoiler.toBool()) {
			flags |= MTPDpageBlockPhoto::Flag::f_spoiler;
		}
		return MTP_pageBlockPhoto(MTP_flags(flags), MTP_long(photoId),
			MTP_pageCaption(*captionText, *captionCredit), MTPstring(), MTPlong());
	}
	const auto richText = value.value(QStringLiteral("text"));
	if (kind == QStringLiteral("author_date")) {
		const auto authorValue = value.value(QStringLiteral("author"));
		const auto dateValue = value.value(QStringLiteral("published_date"));
		if (!authorValue.isObject() || !dateValue.isDouble()) {
			return std::nullopt;
		}
		const auto author = ParsePluginRichText(authorValue.toObject());
		const auto date = dateValue.toDouble();
		if (!author || date < std::numeric_limits<std::int32_t>::min()
			|| date > std::numeric_limits<std::int32_t>::max()
			|| std::floor(date) != date) {
			return std::nullopt;
		}
		return MTP_pageBlockAuthorDate(*author, MTP_int(std::int32_t(date)));
	}
	if (!richText.isObject()) return std::nullopt;
	const auto text = ParsePluginRichText(richText.toObject());
	if (!text) return std::nullopt;
	if (kind == QStringLiteral("paragraph")) return MTP_pageBlockParagraph(*text);
	if (kind == QStringLiteral("title")) return MTP_pageBlockTitle(*text);
	if (kind == QStringLiteral("subtitle")) return MTP_pageBlockSubtitle(*text);
	if (kind == QStringLiteral("header")) return MTP_pageBlockHeader(*text);
	if (kind == QStringLiteral("subheader")) return MTP_pageBlockSubheader(*text);
	if (kind == QStringLiteral("footer")) return MTP_pageBlockFooter(*text);
	if (kind == QStringLiteral("kicker")) return MTP_pageBlockKicker(*text);
	if (kind == QStringLiteral("heading1")) return MTP_pageBlockHeading1(*text);
	if (kind == QStringLiteral("heading2")) return MTP_pageBlockHeading2(*text);
	if (kind == QStringLiteral("heading3")) return MTP_pageBlockHeading3(*text);
	if (kind == QStringLiteral("heading4")) return MTP_pageBlockHeading4(*text);
	if (kind == QStringLiteral("heading5")) return MTP_pageBlockHeading5(*text);
	if (kind == QStringLiteral("heading6")) return MTP_pageBlockHeading6(*text);
	if (kind == QStringLiteral("thinking")) return MTP_pageBlockThinking(*text);
	if (kind == QStringLiteral("preformatted")) {
		const auto language = value.value(QStringLiteral("language"));
		if (!language.isString()) return std::nullopt;
		return MTP_pageBlockPreformatted(*text, MTP_string(language.toString()));
	}
	return std::nullopt;
}

void ApplyBulletinEffect(Worker *worker, const QJsonObject &effect);
void ApplyAlertDialogEffect(Worker *worker, const QJsonObject &effect);
void DismissAlertDialogEffect(const QJsonObject &effect);
void UpdateAlertProgressEffect(const QJsonObject &effect);
void UpdateAlertButtonEffect(const QJsonObject &effect);
void UpdateAlertViewEffect(const QJsonObject &effect);
void ApplyRpcRequestEffect(Worker *worker, const QJsonObject &effect);
void ApplySendMessageEffect(const QJsonObject &effect);
void ApplySendMediaEffect(const QJsonObject &effect);
void ApplySendLocationEffect(const QJsonObject &effect);
void ApplyEditMessageEffect(const QJsonObject &effect);
void ApplyFileLoaderEffect(const QJsonObject &effect);

auto FileLoaderWatches() -> QHash<QString, quint64> & {
	static auto result = QHash<QString, quint64>();
	return result;
}

auto NextFileLoaderGeneration() -> quint64 {
	static auto result = quint64(0);
	return ++result;
}

void CheckFileLoaderCompletion(
		int accountIndex,
		qint64 documentId,
		QString filePath,
		QString fileName,
		QString watchKey,
		quint64 generation,
		qint64 lastProgressOffset = -1,
		int attempts = 0) {
	if (FileLoaderWatches().value(watchKey) != generation) {
		return;
	}
	if (attempts >= 1200) {
		FileLoaderWatches().remove(watchKey);
		DispatchNotificationEvent(QStringLiteral("fileLoadFailed"),
			accountIndex, QJsonArray{ fileName, 0 });
		return;
	}
	QTimer::singleShot(500, QCoreApplication::instance(), [=]() mutable {
		if (FileLoaderWatches().value(watchKey) != generation) {
			return;
		}
		auto session = static_cast<Main::Session*>(nullptr);
		for (const auto &[index, account] : Core::App().domain().accounts()) {
			if (index == accountIndex && account) {
				session = account->maybeSession();
				break;
			}
		}
		if (!session) {
			FileLoaderWatches().remove(watchKey);
			DispatchNotificationEvent(QStringLiteral("fileLoadFailed"),
				accountIndex, QJsonArray{ fileName, 0 });
			return;
		}
		const auto document = session->data().document(DocumentId(documentId));
		if (document->loading()) {
			const auto progressOffset = document->loadOffset();
			if (progressOffset > lastProgressOffset) {
				DispatchNotificationEvent(
					QStringLiteral("fileLoadProgressChanged"),
					accountIndex,
					QJsonArray{ fileName, progressOffset, document->size });
				lastProgressOffset = progressOffset;
			}
			CheckFileLoaderCompletion(accountIndex, documentId,
				filePath, fileName, watchKey, generation,
				lastProgressOffset, attempts + 1);
			return;
		}
		FileLoaderWatches().remove(watchKey);
		const auto info = QFileInfo(filePath);
		if (info.isFile() && info.isReadable()
			&& (document->size <= 0 || info.size() >= document->size)) {
			DispatchNotificationEvent(QStringLiteral("fileLoaded"),
				accountIndex, QJsonArray{ fileName, filePath });
		} else {
			DispatchNotificationEvent(QStringLiteral("fileLoadFailed"),
				accountIndex, QJsonArray{ fileName, 0 });
		}
	});
}
void ApplyOpenUsernameEffect(const QJsonObject &effect);
void ApplyOpenUrlEffect(const QJsonObject &effect);
void ApplyProxySettingsEffect(const QJsonObject &effect);
void ApplyProfileBadgeSetEffect(const QJsonObject &effect);
void ApplyProfileBadgeRemoveEffect(const QJsonObject &effect);
void ApplyProfileBadgeClearPluginEffect(const QJsonObject &effect);

void ApplyMediaControllerEffect(const QJsonObject &effect) {
	const auto operation = effect.value(QStringLiteral("operation")).toString();
	const auto typeValue = SafeJsonInteger(effect.value(QStringLiteral("media_type")));
	if (!typeValue || *typeValue < int(AudioMsgId::Type::Voice)
		|| *typeValue > int(AudioMsgId::Type::Video)) {
		return;
	}
	const auto type = AudioMsgId::Type(*typeValue);
	const auto player = Media::Player::instance();
	if (operation == QStringLiteral("play")) {
		player->play(type);
	} else if (operation == QStringLiteral("pause")) {
		player->pause(type);
	} else if (operation == QStringLiteral("toggle")) {
		player->playPause(type);
	} else if (operation == QStringLiteral("stop")) {
		player->stop(type);
	} else if (operation == QStringLiteral("next")) {
		player->next(type);
	} else if (operation == QStringLiteral("previous")) {
		player->previous(type);
	} else if (operation == QStringLiteral("seek")) {
		const auto progress = effect.value(QStringLiteral("progress"));
		if (progress.isDouble() && std::isfinite(progress.toDouble())
			&& progress.toDouble() >= 0. && progress.toDouble() <= 1.) {
			player->finishSeeking(type, progress.toDouble());
		}
	} else if (operation == QStringLiteral("speed")) {
		const auto speed = effect.value(QStringLiteral("speed"));
		if (speed.isDouble() && std::isfinite(speed.toDouble())
			&& speed.toDouble() >= .25 && speed.toDouble() <= 4.) {
			player->setPlaybackSpeed(speed.toDouble());
		}
	}
}

void ApplyEffects(Worker *worker, const QJsonObject &response) {
	for (const auto &effectValue : response.value(
		QStringLiteral("effects")).toArray()) {
		const auto effect = effectValue.toObject();
		const auto type = effect.value(QStringLiteral("type")).toString();
		if (type == QStringLiteral("clipboard")
			&& effect.value(QStringLiteral("text")).isString()) {
			if (const auto clipboard = QGuiApplication::clipboard()) {
				clipboard->setText(effect.value(QStringLiteral("text")).toString());
			}
		} else if (type == QStringLiteral("open_file")) {
			const auto pathValue = effect.value(QStringLiteral("path"));
			if (!pathValue.isString()) {
				continue;
			}
			const auto path = QDir::cleanPath(pathValue.toString());
			const auto info = QFileInfo(path);
			if (path.isEmpty() || !info.isAbsolute() || !info.isFile()) {
				continue;
			}
			File::OpenUrl(QUrl::fromLocalFile(path).toString());
		} else if (type == QStringLiteral("notification_setting")) {
			const auto key = effect.value(QStringLiteral("key"));
			const auto value = effect.value(QStringLiteral("value"));
			if (key.toString() == QStringLiteral("badgeNumberMuted")
				&& key.isString()
				&& value.isBool()
				&& Core::App().settings().includeMutedCounter() != value.toBool()) {
				Core::App().settings().setIncludeMutedCounter(value.toBool());
				Core::App().saveSettingsDelayed();
			} else if (key.toString() == QStringLiteral("badgeNumberMessages")
				&& key.isString()
				&& value.isBool()
				&& Core::App().settings().countUnreadMessages() != value.toBool()) {
				Core::App().settings().setCountUnreadMessages(value.toBool());
				Core::App().saveSettingsDelayed();
			}
		} else if (type == QStringLiteral("media_controller")) {
			ApplyMediaControllerEffect(effect);
		} else if (type == QStringLiteral("schedule_ui_callback")) {
			const auto callbackId = effect.value(QStringLiteral("callback_id"));
			const auto delay = SafeJsonInteger(effect.value(QStringLiteral("delay_ms")));
			if (callbackId.isString() && !callbackId.toString().isEmpty()
				&& callbackId.toString().size() <= 64 && delay && *delay >= 0
				&& *delay <= INT_MAX
				&& !worker->scheduleUiCallback(callbackId.toString(), int(*delay))) {
				qWarning() << "Could not schedule plugin UI callback" << callbackId;
			}
		} else if (type == QStringLiteral("cancel_ui_callback")) {
			const auto callbackId = effect.value(QStringLiteral("callback_id"));
			if (callbackId.isString()) {
				worker->cancelUiCallback(callbackId.toString());
			}
		} else if (type == QStringLiteral("bulletin")) {
			ApplyBulletinEffect(worker, effect);
		} else if (type == QStringLiteral("alert_dialog")) {
			ApplyAlertDialogEffect(worker, effect);
		} else if (type == QStringLiteral("dismiss_alert_dialog")) {
			DismissAlertDialogEffect(effect);
		} else if (type == QStringLiteral("update_alert_progress")) {
			UpdateAlertProgressEffect(effect);
		} else if (type == QStringLiteral("update_alert_button")) {
			UpdateAlertButtonEffect(effect);
		} else if (type == QStringLiteral("update_alert_view")) {
			UpdateAlertViewEffect(effect);
		} else if (type == QStringLiteral("rpc_request")) {
			ApplyRpcRequestEffect(worker, effect);
		} else if (type == QStringLiteral("send_text")
			|| type == QStringLiteral("send_message")) {
			ApplySendMessageEffect(effect);
		} else if (type == QStringLiteral("send_document")
			|| type == QStringLiteral("send_media")) {
			ApplySendMediaEffect(effect);
		} else if (type == QStringLiteral("send_location")) {
			ApplySendLocationEffect(effect);
		} else if (type == QStringLiteral("edit_message")) {
			ApplyEditMessageEffect(effect);
		} else if (type == QStringLiteral("file_loader")) {
			ApplyFileLoaderEffect(effect);
		} else if (type == QStringLiteral("open_username")) {
			ApplyOpenUsernameEffect(effect);
		} else if (type == QStringLiteral("open_url")) {
			ApplyOpenUrlEffect(effect);
		} else if (type == QStringLiteral("open_plugin_settings")) {
			const auto pluginId = effect.value(QStringLiteral("plugin_id")).toString();
			if (!ShowPluginSettings(pluginId)) {
				qWarning() << "Could not open plugin settings for" << pluginId;
			}
		} else if (type == QStringLiteral("proxy_settings")) {
			ApplyProxySettingsEffect(effect);
		} else if (type == QStringLiteral("profile_badge_set")) {
			ApplyProfileBadgeSetEffect(effect);
		} else if (type == QStringLiteral("profile_badge_remove")) {
			ApplyProfileBadgeRemoveEffect(effect);
		} else if (type == QStringLiteral("profile_badge_clear_plugin")) {
			ApplyProfileBadgeClearPluginEffect(effect);
		} else if (type == QStringLiteral("pill_stack_changed")) {
			NotifyPillStackUpdated();
		}
	}
}

void ApplyProfileBadgeSetEffect(const QJsonObject &effect) {
	const auto pluginId = effect.value(QStringLiteral("plugin_id")).toString();
	const auto peerId = SafeJsonInteger(effect.value(QStringLiteral("peer_id")));
	const auto documentValue = effect.value(QStringLiteral("document_id"));
	const auto textValue = effect.value(QStringLiteral("text"));
	const auto statusValue = effect.value(QStringLiteral("status"));
	auto documentId = qint64(0);
	auto documentOk = false;
	if (documentValue.isString()) {
		documentId = documentValue.toString().toLongLong(&documentOk);
	}
	const auto status = statusValue.toString();
	if (pluginId.isEmpty() || pluginId.size() > 128
		|| !peerId || *peerId <= 0
		|| !documentOk || documentId < 0
		|| !textValue.isString() || textValue.toString().size() > 4096
		|| (status != QStringLiteral("DEFAULT")
			&& status != QStringLiteral("DEVELOPER")
			&& status != QStringLiteral("SUPPORTER"))) {
		return;
	}
	RCManager::getInstance().setPluginBadge(
		pluginId, *peerId, documentId, textValue.toString(), status);
}

void ApplyProfileBadgeRemoveEffect(const QJsonObject &effect) {
	const auto pluginId = effect.value(QStringLiteral("plugin_id")).toString();
	const auto peerId = SafeJsonInteger(effect.value(QStringLiteral("peer_id")));
	if (pluginId.isEmpty() || pluginId.size() > 128 || !peerId || *peerId <= 0) {
		return;
	}
	RCManager::getInstance().clearPluginBadge(pluginId, *peerId);
}

void ApplyProfileBadgeClearPluginEffect(const QJsonObject &effect) {
	const auto pluginId = effect.value(QStringLiteral("plugin_id")).toString();
	if (pluginId.isEmpty() || pluginId.size() > 128) {
		return;
	}
	RCManager::getInstance().clearPluginBadges(pluginId);
}

namespace {

QHash<qint64, QPointer<QDialog>> &AlertDialogs() {
	static auto dialogs = QHash<qint64, QPointer<QDialog>>();
	return dialogs;
}

void ApplyAlertBackdrop(QDialog *dialog, const QJsonValue &value) {
	if (!dialog || !value.isObject()) return;
	const auto settings = value.toObject();
	if (!settings.value(QStringLiteral("enabled")).isBool()) return;
	const auto enabled = settings.value(QStringLiteral("enabled")).toBool();
#if defined(Q_OS_WIN)
	// DWMWA_SYSTEMBACKDROP_TYPE is available on Windows 11. Resolve the
	// function dynamically so older Windows versions and non-Windows builds
	// keep the normal dialog path without a hard link dependency.
	using SetWindowAttribute = HRESULT (WINAPI *)(HWND, DWORD, LPCVOID, DWORD);
	if (const auto module = LoadLibraryW(L"dwmapi.dll")) {
		const auto setAttribute = reinterpret_cast<SetWindowAttribute>(
			GetProcAddress(module, "DwmSetWindowAttribute"));
		if (setAttribute) {
			const auto backdropType = enabled ? DWORD(3) : DWORD(1);
			setAttribute(reinterpret_cast<HWND>(dialog->winId()), DWORD(38),
				&backdropType, sizeof(backdropType));
		}
		FreeLibrary(module);
	}
#else
	Q_UNUSED(enabled);
#endif
}

using AlertViewMap = QHash<qint64, QPointer<QWidget>>;
constexpr qint64 kPillViewDialogMarker = 0x7FFE000000000000LL;

QHash<qint64, AlertViewMap> &AlertDialogViews() {
	static auto views = QHash<qint64, AlertViewMap>();
	return views;
}

void RequestAlertDialogCallback(
		QPointer<Worker> worker,
		qint64 dialogId,
		const QString &operation,
		int which = 0,
		bool cancelled = false,
		bool back = false) {
	if (!worker) return;
	auto request = QJsonObject{
		{QStringLiteral("op"), operation},
		{QStringLiteral("dialog_id"), double(dialogId)},
	};
	if (operation == QStringLiteral("alert_dialog_action")) {
		request.insert(QStringLiteral("which"), which);
	} else {
		request.insert(QStringLiteral("cancelled"), cancelled);
		request.insert(QStringLiteral("back"), back);
	}
	worker->request(std::move(request), [](QJsonObject response) {
		if (!response.value(QStringLiteral("ok")).toBool()) {
			qWarning() << "Plugin alert dialog callback failed:"
				<< response.value(QStringLiteral("error")).toString();
		}
	}, 30000);
}

bool RequestAlertDialogViewAction(
		QPointer<Worker> worker,
		qint64 dialogId,
		qint64 viewId,
		QJsonValue value = {},
		QString action = {},
		Worker::Callback callback = {}) {
	if (!worker) return false;
	if (!callback) {
		callback = [](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Plugin alert view callback failed:"
					<< response.value(QStringLiteral("error")).toString();
			}
		};
	}
	if ((dialogId & 0xFFFF000000000000LL)
		== kPillViewDialogMarker) {
		auto request = QJsonObject{
			{QStringLiteral("op"), QStringLiteral("invoke_pill_view_action")},
			{QStringLiteral("pill_id"), int(quint32(dialogId))},
			{QStringLiteral("view_id"), double(viewId)},
			{QStringLiteral("action"), action.isEmpty()
				? QStringLiteral("click") : action},
		};
		if (action.isEmpty() && value.isBool()) {
			request.insert(QStringLiteral("action"), QStringLiteral("checked"));
			request.insert(QStringLiteral("value"), value);
		} else if (action.isEmpty() && value.isString()) {
			request.insert(QStringLiteral("action"), QStringLiteral("text"));
			request.insert(QStringLiteral("value"), value);
		} else if (!value.isUndefined()) {
			request.insert(QStringLiteral("value"), value);
		}
		return worker->request(std::move(request), std::move(callback), 30000);
	}
	auto request = QJsonObject{
		{QStringLiteral("op"), QStringLiteral("alert_dialog_view_action")},
		{QStringLiteral("dialog_id"), double(dialogId)},
		{QStringLiteral("view_id"), double(viewId)},
	};
	if (!value.isUndefined()) {
		request.insert(QStringLiteral("value"), std::move(value));
	}
	if (!action.isEmpty()) {
		request.insert(QStringLiteral("action"), action);
	}
	return worker->request(std::move(request), std::move(callback), 30000);
}

class PluginViewFocusFilter final : public QObject {
public:
	PluginViewFocusFilter(
			QPointer<Worker> worker,
			qint64 dialogId,
			qint64 viewId,
			QObject *parent)
	: QObject(parent)
	, _worker(std::move(worker))
	, _dialogId(dialogId)
	, _viewId(viewId) {
	}

protected:
	bool eventFilter(QObject *watched, QEvent *event) override {
		if (event->type() == QEvent::FocusIn
			|| event->type() == QEvent::FocusOut) {
			RequestAlertDialogViewAction(_worker, _dialogId, _viewId,
				QJsonValue(event->type() == QEvent::FocusIn),
				QStringLiteral("focus"));
		}
		return QObject::eventFilter(watched, event);
	}

private:
	QPointer<Worker> _worker;
	qint64 _dialogId = 0;
	qint64 _viewId = 0;
};

class PluginViewTouchFilter final : public QObject {
public:
	PluginViewTouchFilter(
			QPointer<Worker> worker,
			qint64 dialogId,
			qint64 viewId,
			QObject *parent)
	: QObject(parent)
	, _worker(std::move(worker))
	, _dialogId(dialogId)
	, _viewId(viewId) {
	}

protected:
	bool eventFilter(QObject *watched, QEvent *event) override {
		const auto mouse = dynamic_cast<QMouseEvent*>(event);
		if (!mouse) return QObject::eventFilter(watched, event);
		auto action = -1;
		if (event->type() == QEvent::MouseButtonPress) {
			action = 0; // MotionEvent.ACTION_DOWN
			_downTime = mouse->timestamp();
		} else if (event->type() == QEvent::MouseMove
			&& mouse->buttons() != Qt::NoButton) {
			action = 2; // MotionEvent.ACTION_MOVE
		} else if (event->type() == QEvent::MouseButtonRelease) {
			action = 1; // MotionEvent.ACTION_UP
		}
		if (action >= 0) {
			const auto local = mouse->position();
			const auto global = mouse->globalPosition();
			const auto value = QJsonObject{
				{QStringLiteral("action"), action},
				{QStringLiteral("x"), local.x()},
				{QStringLiteral("y"), local.y()},
				{QStringLiteral("raw_x"), global.x()},
				{QStringLiteral("raw_y"), global.y()},
				{QStringLiteral("event_time"), double(mouse->timestamp())},
				{QStringLiteral("down_time"), double(_downTime)},
				{QStringLiteral("button_state"), int(mouse->buttons())},
			};
			RequestAlertDialogViewAction(_worker, _dialogId, _viewId,
				value, QStringLiteral("touch"));
			if (action == 1) _downTime = 0;
		}
		return QObject::eventFilter(watched, event);
	}

private:
	QPointer<Worker> _worker;
	qint64 _dialogId = 0;
	qint64 _viewId = 0;
	quint64 _downTime = 0;
};

class PluginReplayKeyEvent final : public QKeyEvent {
public:
	using QKeyEvent::QKeyEvent;
};

class PluginViewKeyFilter final : public QObject {
public:
	PluginViewKeyFilter(QPointer<Worker> worker, qint64 dialogId,
			qint64 viewId, QObject *parent)
	: QObject(parent), _worker(std::move(worker)),
	  _dialogId(dialogId), _viewId(viewId) {
	}

protected:
	bool eventFilter(QObject *watched, QEvent *event) override {
		if (dynamic_cast<PluginReplayKeyEvent*>(event)) {
			return QObject::eventFilter(watched, event);
		}
		if (event->type() != QEvent::KeyPress
			&& event->type() != QEvent::KeyRelease) {
			return QObject::eventFilter(watched, event);
		}
		const auto key = static_cast<QKeyEvent*>(event);
		const auto target = QPointer<QWidget>(qobject_cast<QWidget*>(watched));
		const auto type = event->type();
		const auto keyValue = key->key();
		const auto modifiers = key->modifiers();
		const auto scanCode = key->nativeScanCode();
		const auto virtualKey = key->nativeVirtualKey();
		const auto nativeModifiers = key->nativeModifiers();
		const auto text = key->text();
		const auto repeat = key->isAutoRepeat();
		const auto count = key->count();
		return RequestAlertDialogViewAction(_worker, _dialogId, _viewId,
			QJsonObject{
				{QStringLiteral("action"), type == QEvent::KeyPress ? 0 : 1},
				{QStringLiteral("key"), keyValue},
				{QStringLiteral("text"), text},
				{QStringLiteral("repeat"), repeat},
				{QStringLiteral("repeat_count"), count},
				{QStringLiteral("modifiers"), int(modifiers)},
			}, QStringLiteral("key"),
			[target, type, keyValue, modifiers, scanCode, virtualKey,
				 nativeModifiers, text, repeat, count](QJsonObject response) {
				const auto result = response.value(QStringLiteral("result")).toObject();
				if (response.value(QStringLiteral("ok")).toBool()
					&& result.value(QStringLiteral("handled")).toBool()) {
					return;
				}
				if (!target || !target->isEnabled() || !target->isVisible()
					|| !target->hasFocus()) {
					return;
				}
				QCoreApplication::postEvent(target,
					new PluginReplayKeyEvent(
						static_cast<QEvent::Type>(type), keyValue, modifiers,
						scanCode, virtualKey, nativeModifiers, text, repeat,
						static_cast<quint16>(std::clamp(count, 0, 0xFFFF))),
					Qt::HighEventPriority);
			});
	}

private:
	QPointer<Worker> _worker;
	qint64 _dialogId = 0;
	qint64 _viewId = 0;
};

Qt::Alignment PluginGravityAlignment(qint64 gravity) {
	auto result = Qt::Alignment();
	auto horizontal = int(gravity & 0x7);
	if (gravity & 0x00800000) {
		const auto direction = QGuiApplication::layoutDirection();
		if (horizontal == 3) horizontal = (direction == Qt::RightToLeft) ? 5 : 3;
		else if (horizontal == 5) horizontal = (direction == Qt::RightToLeft) ? 3 : 5;
	}
	if (horizontal == 1) result |= Qt::AlignHCenter;
	else if (horizontal == 3) result |= Qt::AlignLeft;
	else if (horizontal == 5) result |= Qt::AlignRight;
	const auto vertical = int(gravity & 0x70);
	if (vertical == 0x10) result |= Qt::AlignVCenter;
	else if (vertical == 0x50) result |= Qt::AlignBottom;
	else if (vertical == 0x30) result |= Qt::AlignTop;
	return result;
}

void ApplyPluginInputType(QLineEdit *edit, qint64 inputType) {
	const auto inputClass = int(inputType & 0xF);
	const auto variation = int(inputType & 0xFF0);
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

void ApplyPluginTextSize(QWidget *widget, const QJsonObject &spec) {
	const auto value = spec.value(QStringLiteral("text_size"));
	if (!value.isDouble()) return;
	const auto size = value.toDouble();
	if (!std::isfinite(size) || size <= 0. || size > 1024.) return;
	const auto unit = SafeJsonInteger(
		spec.value(QStringLiteral("text_size_unit"))).value_or(2);
	if (unit < 0 || unit > 5) return;
	auto pixels = size;
	const auto dpi = qMax(1, widget->logicalDpiY());
	switch (unit) {
	case 3: pixels = size * dpi / 72.; break;
	case 4: pixels = size * dpi; break;
	case 5: pixels = size * dpi / 25.4; break;
	default: break;
	}
	if (!std::isfinite(pixels) || pixels <= 0. || pixels > 4096.) return;
	auto font = widget->font();
	font.setPointSizeF(pixels * 72. / dpi);
	widget->setFont(font);
}

void ApplyPluginVisibility(QWidget *widget, qint64 visibility) {
	auto policy = widget->sizePolicy();
	policy.setRetainSizeWhenHidden(visibility == 4);
	widget->setSizePolicy(policy);
	widget->setVisible(visibility == 0);
}

class PluginViewTransformEffect final : public QGraphicsEffect {
public:
	explicit PluginViewTransformEffect(QObject *parent)
	: QGraphicsEffect(parent) {
	}

	void setTransform(qreal scaleX, qreal scaleY,
		qreal translationX, qreal translationY) {
		_scaleX = scaleX;
		_scaleY = scaleY;
		_translationX = translationX;
		_translationY = translationY;
		updateBoundingRect();
		update();
	}

	void setOpacity(qreal opacity) {
		_opacity = qBound(0., opacity, 1.);
		update();
	}

protected:
	QRectF boundingRectFor(const QRectF &rect) const override {
		auto result = QTransform().translate(_translationX, _translationY)
			.scale(_scaleX, _scaleY).mapRect(rect);
		return result.united(rect);
	}

	void draw(QPainter *painter) override {
		painter->save();
		painter->setOpacity(painter->opacity() * _opacity);
		painter->translate(_translationX, _translationY);
		const auto bounds = sourceBoundingRect(Qt::LogicalCoordinates);
		painter->translate(bounds.width() * (1. - _scaleX) / 2.,
			bounds.height() * (1. - _scaleY) / 2.);
		painter->scale(_scaleX, _scaleY);
		drawSource(painter);
		painter->restore();
	}

private:
	qreal _scaleX = 1.;
	qreal _scaleY = 1.;
	qreal _translationX = 0.;
	qreal _translationY = 0.;
	qreal _opacity = 1.;
};

PluginViewTransformEffect *EnsurePluginViewEffect(QWidget *widget) {
	if (auto effect = dynamic_cast<PluginViewTransformEffect*>(
			widget->graphicsEffect())) {
		return effect;
	}
	auto effect = new PluginViewTransformEffect(widget);
	widget->setGraphicsEffect(effect);
	return effect;
}

void ApplyAlertViewOpacity(QWidget *widget, const QJsonValue &value) {
	if (!value.isDouble()) return;
	const auto opacity = value.toDouble();
	if (!std::isfinite(opacity)) return;
	EnsurePluginViewEffect(widget)->setOpacity(opacity);
}

void ApplyAlertViewTransform(QWidget *widget, const QJsonObject &values) {
	const auto read = [&](const QString &name, double fallback) {
		const auto value = values.value(name);
		if (!value.isDouble()) return fallback;
		const auto number = value.toDouble();
		return std::isfinite(number) ? number : fallback;
	};
	const auto scaleX = read(QStringLiteral("scale_x"), 1.);
	const auto scaleY = read(QStringLiteral("scale_y"), 1.);
	const auto translationX = read(QStringLiteral("translation_x"), 0.);
	const auto translationY = read(QStringLiteral("translation_y"), 0.);
	widget->setProperty("ayugramScaleX", scaleX);
	widget->setProperty("ayugramScaleY", scaleY);
	widget->setProperty("ayugramTranslationX", translationX);
	widget->setProperty("ayugramTranslationY", translationY);
	EnsurePluginViewEffect(widget)->setTransform(scaleX, scaleY,
		translationX, translationY);
}

QWidget *BuildAlertView(
		const QJsonObject &spec,
		qint64 dialogId,
		QPointer<Worker> worker,
		AlertViewMap &views,
		int depth,
		int &count) {
	if (depth > 32 || ++count > 512) return nullptr;
	const auto type = spec.value(QStringLiteral("type")).toString();
	const auto id = SafeJsonInteger(spec.value(QStringLiteral("id")));
	if (!id || *id <= 0) return nullptr;
	auto widget = static_cast<QWidget*>(nullptr);
	auto childLayout = static_cast<QBoxLayout*>(nullptr);
	if (type == QStringLiteral("linear_layout")
		|| type == QStringLiteral("frame_layout")) {
		widget = new QWidget();
		if (type == QStringLiteral("linear_layout")
			&& spec.value(QStringLiteral("orientation")).toInt() == 0) {
			childLayout = new QHBoxLayout(widget);
		} else {
			childLayout = new QVBoxLayout(widget);
		}
		const auto padding = spec.value(QStringLiteral("padding")).toArray();
		if (padding.size() == 4) {
			childLayout->setContentsMargins(padding.at(0).toInt(),
				padding.at(1).toInt(), padding.at(2).toInt(),
				padding.at(3).toInt());
		}
		childLayout->setSpacing(0);
		const auto gravity = SafeJsonInteger(
			spec.value(QStringLiteral("gravity")));
		if (gravity) {
			childLayout->setAlignment(PluginGravityAlignment(*gravity));
		}
		const auto children = spec.value(QStringLiteral("children")).toArray();
		for (const auto &value : children) {
			const auto childSpec = value.toObject();
			auto child = BuildAlertView(childSpec, dialogId, worker,
				views, depth + 1, count);
			if (!child) continue;
			const auto layoutSpec = childSpec.value(QStringLiteral("layout")).toObject();
			const auto alignment = PluginGravityAlignment(
				SafeJsonInteger(layoutSpec.value(QStringLiteral("gravity")))
					.value_or(0));
			const auto margins = layoutSpec.value(QStringLiteral("margins")).toArray();
			if (margins.size() == 4) {
				const auto left = margins.at(0).toInt();
				const auto top = margins.at(1).toInt();
				const auto right = margins.at(2).toInt();
				const auto bottom = margins.at(3).toInt();
				if (left || top || right || bottom) {
					auto wrapper = new QWidget(widget);
					auto wrapperLayout = new QVBoxLayout(wrapper);
					wrapperLayout->setContentsMargins(left, top, right, bottom);
					wrapperLayout->setSpacing(0);
					wrapperLayout->addWidget(child);
					child = wrapper;
				}
			}
			childLayout->addWidget(child,
				qMax(0, int(layoutSpec.value(QStringLiteral("weight")).toDouble())),
				alignment);
		}
	} else if (type == QStringLiteral("scroll_view")) {
		auto scroll = new QScrollArea();
		scroll->setWidgetResizable(true);
		if (spec.value(QStringLiteral("scroll_listener")).toBool()) {
			const auto workerGuard = worker;
			const auto viewId = *id;
			QObject::connect(scroll->verticalScrollBar(), &QScrollBar::valueChanged,
				scroll, [workerGuard, dialogId, viewId, scroll](int value) {
				RequestAlertDialogViewAction(workerGuard, dialogId, viewId,
					QJsonObject{
						{QStringLiteral("x"), scroll->horizontalScrollBar()->value()},
						{QStringLiteral("y"), value},
						{QStringLiteral("width"), scroll->viewport()->width()},
						{QStringLiteral("height"), scroll->viewport()->height()},
					}, QStringLiteral("scroll"));
			});
		}
		const auto children = spec.value(QStringLiteral("children")).toArray();
		if (!children.isEmpty()) {
			const auto child = BuildAlertView(children.at(0).toObject(),
				dialogId, worker, views, depth + 1, count);
			if (child) scroll->setWidget(child);
		}
		widget = scroll;
	} else if (type == QStringLiteral("horizontal_scroll_view")) {
		auto scroll = new QScrollArea();
		scroll->setWidgetResizable(true);
		if (spec.value(QStringLiteral("scroll_listener")).toBool()) {
			const auto workerGuard = worker;
			const auto viewId = *id;
			QObject::connect(scroll->horizontalScrollBar(), &QScrollBar::valueChanged,
				scroll, [workerGuard, dialogId, viewId, scroll](int value) {
				RequestAlertDialogViewAction(workerGuard, dialogId, viewId,
					QJsonObject{
						{QStringLiteral("x"), value},
						{QStringLiteral("y"), scroll->verticalScrollBar()->value()},
						{QStringLiteral("width"), scroll->viewport()->width()},
						{QStringLiteral("height"), scroll->viewport()->height()},
					}, QStringLiteral("scroll"));
			});
		}
		scroll->setHorizontalScrollBarPolicy(
			spec.value(QStringLiteral("horizontal_scrollbar_enabled")).toBool(true)
				? Qt::ScrollBarAsNeeded : Qt::ScrollBarAlwaysOff);
		scroll->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
		const auto children = spec.value(QStringLiteral("children")).toArray();
		if (!children.isEmpty()) {
			const auto child = BuildAlertView(children.at(0).toObject(),
				dialogId, worker, views, depth + 1, count);
			if (child) {
				scroll->setWidget(child);
				if (!spec.value(QStringLiteral("fill_viewport")).toBool()) {
					scroll->setWidgetResizable(false);
				}
			}
		}
		widget = scroll;
	} else if (type == QStringLiteral("image_view")) {
		auto image = new PluginImageLabel();
		image->setAlignment(Qt::AlignCenter);
		image->setMinimumSize(48, 48);
		image->setScaleType(spec.value(QStringLiteral("scale_type")).toInt(3));
		auto imageValue = spec.value(QStringLiteral("image_data"));
		if (!imageValue.isString()) {
			imageValue = spec.value(QStringLiteral("image_drawable"));
		}
		if (!image->setSourceImage(imageValue)) {
			image->setText(QStringLiteral("□"));
		} else {
			image->setText(QString());
		}
		const auto filter = SafeJsonInteger(
			spec.value(QStringLiteral("color_filter")));
		const auto modeValue = SafeJsonInteger(
			spec.value(QStringLiteral("color_filter_mode")));
		if (filter && *filter >= 0 && *filter <= 0xFFFFFFFFLL) {
			image->setColorFilter(static_cast<QRgb>(*filter),
				modeValue.value_or(5));
		}
		const auto radius = spec.value(QStringLiteral("round_radius")).toInt();
		if (radius > 0) {
			image->setRoundRadius(radius);
			AppendPluginViewStyle(image,
				QStringLiteral("border-radius: %1px;").arg(radius));
		}
		const auto avatarLabel = spec.value(QStringLiteral("avatar_label")).toString();
		if (!avatarLabel.isEmpty()) {
			image->setText(avatarLabel);
			const auto color = spec.value(QStringLiteral("avatar_color")).toString();
			image->setStyleSheet(QStringLiteral(
				"background-color: %1; color: white; font-weight: 600; "
				"border-radius: %2px;").arg(color,
					QString::number(radius > 0 ? radius : 24)));
		}
		widget = image;
	} else if (type == QStringLiteral("progress_bar")) {
		auto bar = new QProgressBar();
		bar->setTextVisible(false);
		const auto maximum = SafeJsonInteger(
			spec.value(QStringLiteral("maximum"))).value_or(100);
		const auto progress = SafeJsonInteger(
			spec.value(QStringLiteral("progress"))).value_or(0);
		if (spec.value(QStringLiteral("indeterminate")).toBool(true)
			|| maximum <= 0 || maximum > INT_MAX) {
			bar->setRange(0, 0);
		} else {
			bar->setRange(0, int(maximum));
			bar->setValue(int(qBound<qint64>(0, progress, maximum)));
		}
		const auto tint = SafeJsonInteger(
			spec.value(QStringLiteral("indeterminate")).toBool(true)
				? spec.value(QStringLiteral("indeterminate_tint"))
				: spec.value(QStringLiteral("progress_tint")));
		if (tint && *tint >= 0 && *tint <= 0xFFFFFFFFLL) {
			auto palette = bar->palette();
			palette.setColor(QPalette::Highlight,
				QColor::fromRgba(static_cast<QRgb>(*tint)));
			bar->setPalette(palette);
		}
		widget = bar;
	} else if (type == QStringLiteral("check_box")) {
		auto checkbox = new QCheckBox(spec.value(QStringLiteral("text")).toString());
		checkbox->setChecked(spec.value(QStringLiteral("checked")).toBool());
		const auto workerGuard = worker;
		QObject::connect(checkbox, &QCheckBox::toggled, checkbox,
			[workerGuard, dialogId, viewId = *id](bool checked) {
			RequestAlertDialogViewAction(workerGuard, dialogId, viewId, checked);
		});
		widget = checkbox;
	} else if (type == QStringLiteral("edit_text")) {
		auto edit = new QLineEdit(spec.value(QStringLiteral("text")).toString());
		edit->setPlaceholderText(spec.value(QStringLiteral("hint")).toString());
		ApplyPluginInputType(edit,
			spec.value(QStringLiteral("input_type")).toInteger());
		const auto workerGuard = worker;
		QObject::connect(edit, &QLineEdit::textEdited, edit,
			[workerGuard, dialogId, viewId = *id](const QString &text) {
			RequestAlertDialogViewAction(workerGuard, dialogId, viewId, text);
		});
		if (spec.value(QStringLiteral("editor_action_listener")).toBool()) {
			QObject::connect(edit, &QLineEdit::returnPressed, edit,
				[workerGuard, dialogId, viewId = *id] {
				RequestAlertDialogViewAction(workerGuard, dialogId, viewId, {},
					QStringLiteral("editor_action"));
			});
		}
		widget = edit;
	} else if (type == QStringLiteral("text_view")
		|| type == QStringLiteral("button")) {
		const auto text = spec.value(QStringLiteral("text")).toString();
		if (spec.value(QStringLiteral("clickable")).toBool()
			|| type == QStringLiteral("button")) {
			auto button = new QPushButton(text);
			button->setFlat(type == QStringLiteral("text_view"));
			const auto workerGuard = worker;
			QObject::connect(button, &QPushButton::clicked, button,
				[workerGuard, dialogId, viewId = *id] {
				RequestAlertDialogViewAction(workerGuard, dialogId, viewId);
			});
			widget = button;
		} else {
			auto label = new QLabel(text);
			label->setWordWrap(true);
			if (spec.value(QStringLiteral("links_enabled")).toBool()) {
				label->setTextInteractionFlags(Qt::LinksAccessibleByMouse
					| Qt::TextSelectableByMouse);
				label->setOpenExternalLinks(true);
				const auto linkColor = SafeJsonInteger(
					spec.value(QStringLiteral("link_text_color")));
				if (linkColor && *linkColor >= 0
					&& *linkColor <= 0xFFFFFFFFLL) {
					const auto cssColor = QColor::fromRgba(
						static_cast<QRgb>(*linkColor)).name(QColor::HexArgb);
					label->setText(QStringLiteral(
						"<style>a { color: %1; }</style>%2").arg(cssColor, text));
				}
			}
			widget = label;
		}
	} else if (type == QStringLiteral("view")) {
		widget = new QWidget();
	} else {
		return nullptr;
	}
	if (spec.value(QStringLiteral("focus_listener")).toBool()
		|| spec.value(QStringLiteral("focusable")).toBool()) {
		widget->installEventFilter(new PluginViewFocusFilter(
			worker, dialogId, *id, widget));
	}
	if (spec.value(QStringLiteral("touch_listener")).toBool()) {
		widget->setMouseTracking(true);
		widget->installEventFilter(new PluginViewTouchFilter(
			worker, dialogId, *id, widget));
	}
	if (spec.value(QStringLiteral("key_listener")).toBool()) {
		widget->setFocusPolicy(Qt::StrongFocus);
		widget->installEventFilter(new PluginViewKeyFilter(
			worker, dialogId, *id, widget));
	}
	const auto focusable = spec.value(QStringLiteral("focusable")).toBool();
	widget->setFocusPolicy(focusable ? Qt::StrongFocus : Qt::NoFocus);
	if (spec.value(QStringLiteral("focus_command")).toString()
		== QStringLiteral("focus")) {
		const auto guard = QPointer<QWidget>(widget);
		QTimer::singleShot(0, widget, [guard] {
			if (guard) guard->setFocus(Qt::OtherFocusReason);
		});
	}
	widget->setProperty("ayugramViewType", type);
	if (spec.contains(QStringLiteral("scale_x"))
		|| spec.contains(QStringLiteral("scale_y"))
		|| spec.contains(QStringLiteral("translation_x"))
		|| spec.contains(QStringLiteral("translation_y"))) {
		ApplyAlertViewTransform(widget, spec);
	} else {
		ApplyAlertViewOpacity(widget, spec.value(QStringLiteral("alpha")));
	}
	widget->setAccessibleName(spec.value(
		QStringLiteral("content_description")).toString());
	views.insert(*id, widget);
	widget->setProperty("ayugramDrawableStyle", PluginDrawableStyle(
		spec.value(QStringLiteral("background"))));
	const auto backgroundColor = SafeJsonInteger(
		spec.value(QStringLiteral("background_color")));
	widget->setProperty("ayugramBackgroundColor", backgroundColor
		? QVariant::fromValue<qint64>(*backgroundColor)
		: QVariant());
	const auto textColor = SafeJsonInteger(spec.value(QStringLiteral("text_color")));
	widget->setProperty("ayugramTextColor", textColor
		? QVariant::fromValue<qint64>(*textColor)
		: QVariant());
	ApplyPluginViewStyle(widget);
	const auto padding = spec.value(QStringLiteral("padding")).toArray();
	if (padding.size() == 4) {
		widget->setContentsMargins(padding.at(0).toInt(),
			padding.at(1).toInt(), padding.at(2).toInt(),
			padding.at(3).toInt());
	}
	const auto enabled = spec.value(QStringLiteral("enabled"));
	if (enabled.isBool()) widget->setEnabled(enabled.toBool());
	const auto visibility = spec.value(QStringLiteral("visibility")).toInt(0);
	ApplyPluginVisibility(widget, visibility);
	const auto layout = spec.value(QStringLiteral("layout")).toObject();
	const auto height = layout.value(QStringLiteral("height")).toInt(-2);
	if (height > 0) widget->setFixedHeight(height);
	const auto width = layout.value(QStringLiteral("width")).toInt(-2);
	if (width > 0) widget->setFixedWidth(width);
	const auto minimumWidth = spec.value(QStringLiteral("minimum_width")).toInt();
	const auto minimumHeight = spec.value(QStringLiteral("minimum_height")).toInt();
	if (minimumWidth > 0) widget->setMinimumWidth(minimumWidth);
	if (minimumHeight > 0) widget->setMinimumHeight(minimumHeight);
	auto sizePolicy = widget->sizePolicy();
	if (width == -1) sizePolicy.setHorizontalPolicy(QSizePolicy::Expanding);
	if (height == -1) sizePolicy.setVerticalPolicy(QSizePolicy::Expanding);
	widget->setSizePolicy(sizePolicy);
	if (auto checkbox = qobject_cast<QCheckBox*>(widget)) {
		const auto tint = spec.value(QStringLiteral("button_tint")).toObject();
		const auto colors = tint.value(QStringLiteral("colors")).toArray();
		if (colors.size() == 2) {
			const auto unchecked = SafeJsonInteger(colors.at(0));
			const auto checked = SafeJsonInteger(colors.at(1));
			if (unchecked && checked
				&& *unchecked >= 0 && *unchecked <= 0xFFFFFFFFLL
				&& *checked >= 0 && *checked <= 0xFFFFFFFFLL) {
				AppendPluginViewStyle(checkbox, QStringLiteral(
						"QCheckBox::indicator:unchecked { background-color: %1; }"
						"QCheckBox::indicator:checked { background-color: %2; }")
						.arg(QColor::fromRgba(static_cast<QRgb>(*unchecked))
							.name(QColor::HexArgb),
							QColor::fromRgba(static_cast<QRgb>(*checked))
							.name(QColor::HexArgb)));
			}
		}
	}
	ApplyPluginTextSize(widget, spec);
	const auto typeface = spec.value(QStringLiteral("typeface")).toString();
	if (typeface.contains(QStringLiteral("medium"), Qt::CaseInsensitive)
		|| typeface.contains(QStringLiteral("bold"), Qt::CaseInsensitive)) {
		auto font = widget->font();
		font.setWeight(typeface.contains(QStringLiteral("extrabold"),
			Qt::CaseInsensitive) ? QFont::ExtraBold : QFont::Medium);
		widget->setFont(font);
	} else if (typeface.contains(QStringLiteral("mono"), Qt::CaseInsensitive)) {
		auto font = widget->font();
		font.setStyleHint(QFont::Monospace);
		widget->setFont(font);
	}
	if (auto label = qobject_cast<QLabel*>(widget)) {
		label->setWordWrap(!spec.value(QStringLiteral("single_line")).toBool());
		const auto multiplier = spec.value(
			QStringLiteral("line_spacing_multiplier")).toDouble(1.0);
		const auto extra = spec.value(
			QStringLiteral("line_spacing_extra")).toDouble();
		if (std::isfinite(multiplier) && std::isfinite(extra)
			&& multiplier > 0 && (multiplier != 1.0 || extra != 0.0)) {
			const auto lineHeight = qMax(1.0,
				label->fontMetrics().lineSpacing() * multiplier + extra);
			const auto linkColor = SafeJsonInteger(
				spec.value(QStringLiteral("link_text_color")));
			auto rules = QStringLiteral("body { line-height: %1px; }")
				.arg(lineHeight);
			if (linkColor && *linkColor >= 0
				&& *linkColor <= 0xFFFFFFFFLL) {
				rules += QStringLiteral(" a { color: %1; }").arg(
					QColor::fromRgba(static_cast<QRgb>(*linkColor))
						.name(QColor::HexArgb));
			}
			label->setText(QStringLiteral("<style>%1</style>%2")
				.arg(rules, label->text()));
		}
	}
	const auto gravity = spec.value(QStringLiteral("gravity"));
	if (gravity.isDouble()) {
		const auto alignment = PluginGravityAlignment(
			SafeJsonInteger(gravity).value_or(0));
		if (auto label = qobject_cast<QLabel*>(widget)) {
			label->setAlignment(alignment);
		} else if (auto button = qobject_cast<QPushButton*>(widget)) {
			const auto horizontal = (alignment & Qt::AlignHorizontal_Mask);
			const auto textAlign = (horizontal & Qt::AlignLeft)
				? QStringLiteral("left")
				: (horizontal & Qt::AlignRight)
				? QStringLiteral("right")
				: QStringLiteral("center");
			AppendPluginViewStyle(button,
				QStringLiteral("\nQPushButton { text-align: %1; }").arg(textAlign));
		} else if (auto edit = qobject_cast<QLineEdit*>(widget)) {
			edit->setAlignment(alignment);
		}
	}
	const auto hintColor = SafeJsonInteger(
		spec.value(QStringLiteral("hint_color")));
	if (hintColor && *hintColor >= 0 && *hintColor <= 0xFFFFFFFFLL) {
		auto palette = widget->palette();
		palette.setColor(QPalette::PlaceholderText,
			QColor::fromRgba(static_cast<QRgb>(*hintColor)));
		widget->setPalette(palette);
	}
	return widget;
}

} // namespace

} // namespace

QWidget *BuildPluginPillView(
		const QJsonObject &spec,
		Worker *worker,
		int pillId,
		QWidget *parent) {
	auto views = AlertViewMap();
	auto count = 0;
	const auto dialogId = kPillViewDialogMarker
		| qint64(quint32(pillId));
	auto root = BuildAlertView(spec, dialogId,
		QPointer<Worker>(worker), views, 0, count);
	if (root) root->setParent(parent);
	return root;
}

namespace {

void ApplyAlertDialogEffect(Worker *worker, const QJsonObject &effect) {
	const auto dialogIdValue = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	const auto title = effect.value(QStringLiteral("title"));
	const auto message = effect.value(QStringLiteral("message"));
	const auto buttons = effect.value(QStringLiteral("buttons")).toArray();
	const auto view = effect.value(QStringLiteral("view"));
	const auto progressStyle = SafeJsonInteger(
		effect.value(QStringLiteral("progress_style")));
	const auto progress = SafeJsonInteger(
		effect.value(QStringLiteral("progress")));
	if (!dialogIdValue || *dialogIdValue <= 0 || !title.isString()
		|| !message.isString() || !progressStyle || *progressStyle < 0
		|| *progressStyle > 2 || !progress || *progress < 0
		|| *progress > 100 || buttons.size() > 100) {
		return;
	}
	const auto dialogId = *dialogIdValue;
	if (AlertDialogs().contains(dialogId) && AlertDialogs().value(dialogId)) {
		return;
	}
	auto parent = Core::App().activeWindow();
	auto parentWidget = parent ? parent->widget().get() : nullptr;
	auto dialog = static_cast<QDialog*>(nullptr);
	auto messageDialog = static_cast<QMessageBox*>(nullptr);
	const auto topImageValue = effect.value(QStringLiteral("top_image_data"));
	const auto topImage = PluginImagePixmap(topImageValue);
	const auto topImageIsLottie = topImageValue.isObject()
		&& topImageValue.toObject().contains(QStringLiteral("lottie"));
	const auto topAnimation = effect.value(QStringLiteral("top_animation")).toObject();
	const auto topAnimationSize = SafeJsonInteger(
		topAnimation.value(QStringLiteral("size")));
	const auto topAnimationIsNew = effect.value(
		QStringLiteral("top_animation_is_new")).toBool()
		&& topAnimationSize && *topAnimationSize > 0
		&& *topAnimationSize <= 4096;
	const auto hasTopImage = !topImage.isNull() || topImageIsLottie;
	const auto topBackground = SafeJsonInteger(
		effect.value(QStringLiteral("top_background_color")));
	const auto addTopImage = [&topImageValue, hasTopImage, topBackground,
			topAnimationIsNew, topAnimationSize](
			QVBoxLayout *layout, QWidget *parent) {
		if (!hasTopImage) return;
		auto header = new QWidget(parent);
		auto headerLayout = topAnimationIsNew
			? static_cast<QBoxLayout*>(new QHBoxLayout(header))
			: static_cast<QBoxLayout*>(new QVBoxLayout(header));
		headerLayout->setContentsMargins(0, 0, 0, 0);
		auto label = new PluginImageLabel(header);
		label->setAlignment(Qt::AlignCenter);
		if (!label->setSourceImage(topImageValue)) {
			delete header;
			return;
		}
		if (topAnimationIsNew) {
			const auto iconSize = int(*topAnimationSize);
			const auto badgeSize = qMin(iconSize + 52, 4096);
			header->setFixedHeight(92);
			headerLayout->setContentsMargins(0, 32, 0, 0);
			auto badge = new QWidget(header);
			badge->setFixedSize(badgeSize, badgeSize);
			if (topBackground && *topBackground >= 0
				&& *topBackground <= 0xFFFFFFFFLL) {
				const auto color = QColor::fromRgba(
					static_cast<QRgb>(*topBackground));
				badge->setStyleSheet(QStringLiteral(
					"background-color: rgba(%1, %2, %3, %4); border-radius: %5px;")
					.arg(color.red()).arg(color.green()).arg(color.blue())
					.arg(color.alpha()).arg(badgeSize / 2));
			}
			label->setParent(badge);
			label->setFixedSize(iconSize, iconSize);
			auto badgeLayout = new QGridLayout(badge);
			badgeLayout->setContentsMargins(0, 0, 0, 0);
			badgeLayout->addWidget(label, 0, 0, Qt::AlignCenter);
			headerLayout->addWidget(badge, 0, Qt::AlignCenter);
		} else {
			headerLayout->addWidget(label);
		}
		if (!topAnimationIsNew && topBackground && *topBackground >= 0
			&& *topBackground <= 0xFFFFFFFFLL) {
			auto palette = header->palette();
			palette.setColor(QPalette::Window,
				QColor::fromRgba(static_cast<QRgb>(*topBackground)));
			header->setPalette(palette);
			header->setAutoFillBackground(true);
		}
		layout->addWidget(header);
	};
	if (*progressStyle == 0 && (view.isObject() || hasTopImage)) {
		auto customDialog = new QDialog(parentWidget);
		customDialog->setWindowTitle(title.toString());
		customDialog->setWindowModality(Qt::WindowModal);
		auto layout = new QVBoxLayout(customDialog);
		addTopImage(layout, customDialog);
		if (!message.toString().isEmpty()) {
			auto label = new QLabel(message.toString(), customDialog);
			label->setWordWrap(true);
			if (effect.value(QStringLiteral("message_text_clickable")).toBool()) {
				label->setTextInteractionFlags(Qt::TextBrowserInteraction);
			}
			layout->addWidget(label);
		}
		AlertDialogViews().insert(dialogId, AlertViewMap());
		auto count = 0;
		const auto root = BuildAlertView(view.toObject(), dialogId,
			QPointer<Worker>(worker), AlertDialogViews()[dialogId], 0, count);
		if (root) {
			const auto requestedHeight = SafeJsonInteger(
				effect.value(QStringLiteral("view_height")));
			const auto maxHeight = requestedHeight && *requestedHeight > 0
				? qMin<qint64>(*requestedHeight, 100000)
				: 600;
			root->setMaximumHeight(int(maxHeight));
			layout->addWidget(root);
		}
		for (const auto &value : buttons) {
			if (!value.isObject()) continue;
			const auto button = value.toObject();
			const auto text = button.value(QStringLiteral("text"));
			const auto which = SafeJsonInteger(button.value(QStringLiteral("which")));
			if (!text.isString() || !which || *which < INT_MIN || *which > INT_MAX) {
				continue;
			}
			auto nativeButton = new QPushButton(text.toString(), customDialog);
			const auto icon = PluginImagePixmap(
				button.value(QStringLiteral("icon")));
			if (!icon.isNull()) nativeButton->setIcon(icon);
			const auto enabled = button.value(QStringLiteral("enabled"));
			if (enabled.isBool()) nativeButton->setEnabled(enabled.toBool());
			layout->addWidget(nativeButton);
			const auto workerGuard = QPointer<Worker>(worker);
			const auto clickedWhich = int(*which);
			QObject::connect(nativeButton, &QPushButton::clicked,
				customDialog, [workerGuard, dialogId, customDialog, clickedWhich] {
				customDialog->setProperty("ayugramButtonClicked", true);
				customDialog->setProperty("ayugramCancelled", clickedWhich == -2);
				RequestAlertDialogCallback(workerGuard, dialogId,
					QStringLiteral("alert_dialog_action"), clickedWhich);
				if (clickedWhich == -2) customDialog->reject();
				else customDialog->accept();
			});
		}
		if (buttons.isEmpty()) {
			auto ok = new QPushButton(QStringLiteral("OK"), customDialog);
			layout->addWidget(ok);
			QObject::connect(ok, &QPushButton::clicked, customDialog,
				[customDialog] { customDialog->accept(); });
		}
		dialog = customDialog;
	} else if (*progressStyle == 0) {
		messageDialog = new QMessageBox(QMessageBox::Information,
			title.toString(), message.toString(), QMessageBox::NoButton,
			parentWidget);
		if (effect.value(QStringLiteral("message_text_clickable")).toBool()) {
			messageDialog->setTextFormat(Qt::RichText);
			messageDialog->setTextInteractionFlags(Qt::TextBrowserInteraction);
		}
		dialog = messageDialog;
	} else {
		const auto spinner = (*progressStyle == 2);
		auto progressDialog = new QDialog(parentWidget);
		progressDialog->setWindowTitle(title.toString());
		progressDialog->setWindowModality(Qt::WindowModal);
		auto layout = new QVBoxLayout(progressDialog);
		addTopImage(layout, progressDialog);
		if (!message.toString().isEmpty()) {
			auto label = new QLabel(message.toString(), progressDialog);
			label->setWordWrap(true);
			layout->addWidget(label);
		}
		auto bar = new QProgressBar(progressDialog);
		bar->setRange(spinner ? 0 : 0, spinner ? 0 : 100);
		if (!spinner) bar->setValue(int(*progress));
		layout->addWidget(bar);
		const auto workerGuard = QPointer<Worker>(worker);
		for (const auto &value : buttons) {
			if (!value.isObject()) continue;
			const auto button = value.toObject();
			const auto text = button.value(QStringLiteral("text"));
			const auto which = SafeJsonInteger(button.value(QStringLiteral("which")));
			if (!text.isString() || !which || *which < INT_MIN || *which > INT_MAX) {
				continue;
			}
			auto nativeButton = new QPushButton(text.toString(), progressDialog);
			const auto enabled = button.value(QStringLiteral("enabled"));
			if (enabled.isBool()) nativeButton->setEnabled(enabled.toBool());
			layout->addWidget(nativeButton);
			const auto clickedWhich = int(*which);
			QObject::connect(nativeButton, &QPushButton::clicked,
				progressDialog, [workerGuard, dialogId, progressDialog, clickedWhich] {
				progressDialog->setProperty("ayugramButtonClicked", true);
				progressDialog->setProperty("ayugramCancelled", clickedWhich == -2);
				RequestAlertDialogCallback(workerGuard, dialogId,
					QStringLiteral("alert_dialog_action"), clickedWhich);
				if (clickedWhich == -2) progressDialog->reject();
				else progressDialog->accept();
			});
		}
		if (buttons.isEmpty()
			&& effect.value(QStringLiteral("cancelable")).toBool(true)) {
			auto cancel = new QPushButton(QStringLiteral("Cancel"), progressDialog);
			layout->addWidget(cancel);
			QObject::connect(cancel, &QPushButton::clicked,
				progressDialog, [progressDialog] {
				progressDialog->setProperty("ayugramCancelled", true);
				progressDialog->reject();
			});
		}
		dialog = progressDialog;
	}
	dialog->setAttribute(Qt::WA_DeleteOnClose);
	const auto cancelable = effect.value(QStringLiteral("cancelable")).toBool(true);
	dialog->setWindowFlag(Qt::WindowCloseButtonHint, cancelable);
	const auto dimEnabled = effect.value(QStringLiteral("dim_enabled"));
	if (dimEnabled.isBool() && !dimEnabled.toBool()) {
		// Android's setDimEnabled(false) keeps the dialog usable without
		// darkening the host window.  Qt's non-modal window gives the same
		// desktop behavior while preserving the normal modal default.
		dialog->setWindowModality(Qt::NonModal);
	}
	ApplyAlertBackdrop(dialog,
		effect.value(QStringLiteral("blurred_background")));
	if (messageDialog && buttons.isEmpty()) {
		messageDialog->addButton(QMessageBox::Ok)->setProperty(
			"ayugramWhich", -1);
	}
	for (const auto &value : (messageDialog ? buttons : QJsonArray())) {
		if (!value.isObject()) continue;
		const auto button = value.toObject();
		const auto text = button.value(QStringLiteral("text"));
		const auto which = SafeJsonInteger(button.value(QStringLiteral("which")));
		const auto roleName = button.value(QStringLiteral("role")).toString();
		if (!text.isString() || !which || *which < INT_MIN || *which > INT_MAX) {
			continue;
		}
		const auto role = roleName == QStringLiteral("negative")
			? QMessageBox::RejectRole
			: QMessageBox::ActionRole;
		auto abstractButton = messageDialog->addButton(text.toString(), role);
		const auto icon = PluginImagePixmap(
			button.value(QStringLiteral("icon")));
		if (!icon.isNull()) abstractButton->setIcon(icon);
		abstractButton->setProperty("ayugramWhich", int(*which));
		const auto enabled = button.value(QStringLiteral("enabled"));
		if (enabled.isBool()) abstractButton->setEnabled(enabled.toBool());
		const auto color = SafeJsonInteger(
			button.value(QStringLiteral("text_color")));
		if (color && *color >= 0 && *color <= 0xFFFFFFFFLL) {
			auto palette = abstractButton->palette();
			palette.setColor(QPalette::ButtonText,
				QColor::fromRgba(static_cast<QRgb>(*color)));
			abstractButton->setPalette(palette);
		}
	}
	AlertDialogs().insert(dialogId, dialog);
	const auto workerGuard = QPointer<Worker>(worker);
	if (messageDialog) QObject::connect(messageDialog, &QMessageBox::buttonClicked, dialog,
		[workerGuard, dialogId, dialog](QAbstractButton *button) {
			if (!button) return;
			const auto which = button->property("ayugramWhich");
			if (!which.isValid()) return;
			dialog->setProperty("ayugramButtonClicked", true);
			dialog->setProperty("ayugramCancelled",
				which.toInt() == -2);
			RequestAlertDialogCallback(workerGuard, dialogId,
				QStringLiteral("alert_dialog_action"), which.toInt());
		});
	QObject::connect(dialog, &QDialog::rejected, dialog,
		[dialog] {
			if (!dialog->property("ayugramButtonClicked").toBool()) {
				dialog->setProperty("ayugramBack", true);
			}
		});
	QObject::connect(dialog, &QDialog::finished, dialog,
		[workerGuard, dialogId, dialog](int) {
			AlertDialogs().remove(dialogId);
			AlertDialogViews().remove(dialogId);
			RequestAlertDialogCallback(workerGuard, dialogId,
				QStringLiteral("alert_dialog_closed"), 0,
				!dialog->property("ayugramButtonClicked").toBool()
					|| dialog->property("ayugramCancelled").toBool(),
				dialog->property("ayugramBack").toBool());
		});
	dialog->open();
}

void DismissAlertDialogEffect(const QJsonObject &effect) {
	const auto dialogId = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	if (!dialogId) return;
	const auto dialog = AlertDialogs().value(*dialogId);
	if (dialog) dialog->close();
}

void UpdateAlertProgressEffect(const QJsonObject &effect) {
	const auto dialogId = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	const auto progress = SafeJsonInteger(
		effect.value(QStringLiteral("progress")));
	if (!dialogId || !progress || *progress < 0 || *progress > 100) return;
	const auto dialog = AlertDialogs().value(*dialogId);
	if (const auto progressDialog = qobject_cast<QProgressDialog*>(dialog.data())) {
		progressDialog->setValue(int(*progress));
	} else if (dialog) {
		if (const auto bar = dialog->findChild<QProgressBar*>()) {
			bar->setValue(int(*progress));
		}
	}
}

void UpdateAlertButtonEffect(const QJsonObject &effect) {
	const auto dialogId = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	const auto which = SafeJsonInteger(effect.value(QStringLiteral("which")));
	if (!dialogId || !which || *which < INT_MIN || *which > INT_MAX) return;
	const auto dialog = qobject_cast<QMessageBox*>(
		AlertDialogs().value(*dialogId).data());
	if (!dialog) return;
	auto button = static_cast<QAbstractButton*>(nullptr);
	for (const auto candidate : dialog->buttons()) {
		if (candidate->property("ayugramWhich").toInt() == int(*which)) {
			button = candidate;
			break;
		}
	}
	if (!button) return;
	const auto text = effect.value(QStringLiteral("text"));
	if (text.isString()) button->setText(text.toString());
	const auto enabled = effect.value(QStringLiteral("enabled"));
	if (enabled.isBool()) button->setEnabled(enabled.toBool());
	const auto color = SafeJsonInteger(effect.value(QStringLiteral("text_color")));
	if (color && *color >= 0 && *color <= 0xFFFFFFFFLL) {
		auto palette = button->palette();
		palette.setColor(QPalette::ButtonText,
			QColor::fromRgba(static_cast<QRgb>(*color)));
		button->setPalette(palette);
	}
}

void UpdateAlertViewEffect(const QJsonObject &effect) {
	const auto dialogId = SafeJsonInteger(
		effect.value(QStringLiteral("dialog_id")));
	const auto viewId = SafeJsonInteger(
		effect.value(QStringLiteral("view_id")));
	if (!dialogId || !viewId) return;
	const auto view = AlertDialogViews().value(*dialogId).value(*viewId);
	if (!view) return;
	if (effect.contains(QStringLiteral("scale_x"))
		|| effect.contains(QStringLiteral("scale_y"))
		|| effect.contains(QStringLiteral("translation_x"))
		|| effect.contains(QStringLiteral("translation_y"))) {
		ApplyAlertViewTransform(view, effect);
	} else {
		ApplyAlertViewOpacity(view, effect.value(QStringLiteral("alpha")));
	}
	if (effect.contains(QStringLiteral("content_description"))) {
		const auto description = effect.value(
			QStringLiteral("content_description"));
		view->setAccessibleName(description.isString()
			? description.toString()
			: QString());
	}
	const auto text = effect.value(QStringLiteral("text"));
	if (text.isString()) {
		if (auto edit = qobject_cast<QLineEdit*>(view.data())) {
			const auto blocker = QSignalBlocker(edit);
			edit->setText(text.toString());
		} else if (auto checkbox = qobject_cast<QCheckBox*>(view.data())) {
			checkbox->setText(text.toString());
		} else if (auto label = qobject_cast<QLabel*>(view.data())) {
			label->setText(text.toString());
		} else if (auto button = qobject_cast<QPushButton*>(view.data())) {
			button->setText(text.toString());
		}
	}
	const auto enabled = effect.value(QStringLiteral("enabled"));
	if (enabled.isBool()) view->setEnabled(enabled.toBool());
	const auto focusable = effect.value(QStringLiteral("focusable"));
	if (focusable.isBool()) {
		view->setFocusPolicy(focusable.toBool()
			? Qt::StrongFocus : Qt::NoFocus);
	}
	const auto focusCommand = effect.value(QStringLiteral("focus_command")).toString();
	if (focusCommand == QStringLiteral("focus")) {
		view->setFocus(Qt::OtherFocusReason);
	} else if (focusCommand == QStringLiteral("clear")) {
		view->clearFocus();
	}
	const auto visibility = SafeJsonInteger(
		effect.value(QStringLiteral("visibility")));
	if (visibility) ApplyPluginVisibility(view, *visibility);
	const auto checked = effect.value(QStringLiteral("checked"));
	if (checked.isBool()) {
		if (auto checkbox = qobject_cast<QCheckBox*>(view.data())) {
			const auto blocker = QSignalBlocker(checkbox);
			checkbox->setChecked(checked.toBool());
		}
	}
	if (auto bar = qobject_cast<QProgressBar*>(view.data())) {
		if (effect.contains(QStringLiteral("indeterminate"))) {
			if (effect.value(QStringLiteral("indeterminate")).toBool()) {
				bar->setRange(0, 0);
			} else {
				const auto maximum = SafeJsonInteger(
					effect.value(QStringLiteral("maximum"))).value_or(
						bar->maximum());
				bar->setRange(0, int(qBound<qint64>(
					qint64(1), maximum, qint64(INT_MAX))));
			}
		}
		const auto maximum = SafeJsonInteger(
			effect.value(QStringLiteral("maximum")));
		if (maximum && *maximum > 0 && *maximum <= INT_MAX) {
			bar->setRange(0, int(*maximum));
		}
		const auto progress = SafeJsonInteger(
			effect.value(QStringLiteral("progress")));
		if (progress) bar->setValue(int(qBound<qint64>(
			qint64(0), *progress, qint64(bar->maximum()))));
	}
	const auto hint = effect.value(QStringLiteral("hint"));
	if (hint.isString()) {
		if (auto edit = qobject_cast<QLineEdit*>(view.data())) {
			edit->setPlaceholderText(hint.toString());
		}
	}
	const auto inputType = SafeJsonInteger(
		effect.value(QStringLiteral("input_type")));
	if (inputType) {
		if (auto edit = qobject_cast<QLineEdit*>(view.data())) {
			ApplyPluginInputType(edit, *inputType);
		}
	}
	if (effect.contains(QStringLiteral("text_size"))) {
		ApplyPluginTextSize(view, effect);
	}
	const auto padding = effect.value(QStringLiteral("padding")).toArray();
	if (padding.size() == 4) {
		view->setContentsMargins(padding.at(0).toInt(), padding.at(1).toInt(),
			padding.at(2).toInt(), padding.at(3).toInt());
	}
	const auto gravity = effect.value(QStringLiteral("gravity"));
	if (gravity.isDouble()) {
		const auto alignment = PluginGravityAlignment(
			SafeJsonInteger(gravity).value_or(0));
		if (auto label = qobject_cast<QLabel*>(view.data())) {
			label->setAlignment(alignment);
		} else if (auto button = qobject_cast<QPushButton*>(view.data())) {
			const auto horizontal = (alignment & Qt::AlignHorizontal_Mask);
			const auto textAlign = (horizontal & Qt::AlignLeft)
				? QStringLiteral("left")
				: (horizontal & Qt::AlignRight)
				? QStringLiteral("right")
				: QStringLiteral("center");
			AppendPluginViewStyle(button,
				QStringLiteral("\nQPushButton { text-align: %1; }").arg(textAlign));
		} else if (auto edit = qobject_cast<QLineEdit*>(view.data())) {
			edit->setAlignment(alignment);
		}
	}
	const auto hintColor = SafeJsonInteger(effect.value(QStringLiteral("hint_color")));
	if (hintColor && *hintColor >= 0 && *hintColor <= 0xFFFFFFFFLL) {
		auto palette = view->palette();
		palette.setColor(QPalette::PlaceholderText,
			QColor::fromRgba(static_cast<QRgb>(*hintColor)));
		view->setPalette(palette);
	}
	const auto color = SafeJsonInteger(effect.value(QStringLiteral("text_color")));
	if (color && *color >= 0 && *color <= 0xFFFFFFFFLL) {
		view->setProperty("ayugramTextColor", QVariant::fromValue<qint64>(*color));
		ApplyPluginViewStyle(view);
	}
	if (effect.contains(QStringLiteral("background"))) {
		view->setProperty("ayugramDrawableStyle", PluginDrawableStyle(
			effect.value(QStringLiteral("background"))));
	}
	if (effect.contains(QStringLiteral("background_color"))) {
		const auto background = SafeJsonInteger(
			effect.value(QStringLiteral("background_color")));
		view->setProperty("ayugramBackgroundColor", background
			? QVariant::fromValue<qint64>(*background)
			: QVariant());
	}
	if (effect.contains(QStringLiteral("background"))
		|| effect.contains(QStringLiteral("background_color"))) {
		ApplyPluginViewStyle(view);
	}
	if (auto image = dynamic_cast<PluginImageLabel*>(view.data())) {
		const auto imageData = effect.value(QStringLiteral("image_data"));
		if (effect.contains(QStringLiteral("image_data"))
			|| effect.contains(QStringLiteral("image_drawable"))) {
			auto imageValue = imageData;
			if (!imageValue.isString()) {
				imageValue = effect.value(QStringLiteral("image_drawable"));
			}
			if (!image->setSourceImage(imageValue)) {
				image->setSourcePixmap(QPixmap());
				image->setText(QStringLiteral("□"));
			} else {
				image->setText(QString());
			}
		}
		const auto scaleType = SafeJsonInteger(
			effect.value(QStringLiteral("scale_type")));
		if (scaleType) image->setScaleType(int(*scaleType));
		const auto roundRadius = SafeJsonInteger(
			effect.value(QStringLiteral("round_radius")));
		if (roundRadius) image->setRoundRadius(int(std::clamp(
			*roundRadius, qint64(0), qint64(2048))));
		if (effect.contains(QStringLiteral("color_filter"))) {
			const auto color = SafeJsonInteger(
				effect.value(QStringLiteral("color_filter")));
			const auto mode = SafeJsonInteger(
				effect.value(QStringLiteral("color_filter_mode")));
			if (color && *color >= 0 && *color <= 0xFFFFFFFFLL) {
				image->setColorFilter(static_cast<QRgb>(*color),
					mode.value_or(5));
			} else {
				image->setColorFilter(std::nullopt, 5);
			}
		}
	}
}

void ApplyBulletinEffect(Worker *worker, const QJsonObject &effect) {
	const auto text = effect.value(QStringLiteral("text"));
	const auto duration = effect.value(QStringLiteral("duration"));
	if (!text.isString() || text.toString().isEmpty()
		|| !duration.isDouble() || !Core::App().domain().started()) {
		return;
	}
	const auto milliseconds = SafeJsonInteger(duration);
	if (!milliseconds || *milliseconds < 0 || *milliseconds > 60000) return;
	const auto buttonText = effect.value(QStringLiteral("button_text"));
	const auto callbackId = effect.value(QStringLiteral("callback_id"));
	if (buttonText.isString() && !buttonText.toString().isEmpty()
		&& callbackId.isString() && !callbackId.toString().isEmpty()
		&& callbackId.toString().size() <= 64 && worker) {
		const auto safeWorker = QPointer<Worker>(worker);
		const auto id = callbackId.toString();
		Ayu::Ui::ShowToastWithAction(
			::Ui::Toast::Config{
				.text = text.toString(),
				.st = &st::historyPremiumToast,
				.duration = crl::time(*milliseconds),
			},
			buttonText.toString(),
			[safeWorker, id] {
				if (safeWorker) {
					safeWorker->request({
						{QStringLiteral("op"), QStringLiteral("ui_callback")},
						{QStringLiteral("callback_id"), id},
					}, [](QJsonObject response) {
						if (!response.value(QStringLiteral("ok")).toBool()) {
							qWarning() << "Plugin bulletin callback failed:"
								<< response.value(QStringLiteral("error")).toString();
						}
					});
				}
			});
		return;
	}
	if (const auto window = Core::App().activeWindow()) {
		window->showToast(text.toString(), crl::time(*milliseconds));
	}
}

QString RequestHookName(const QString &method) {
	auto result = QStringLiteral("TL_") + method;
	result.replace(QChar('.'), QChar('_'));
	return result;
}

void CompleteRpcRequest(
		Worker *worker,
		qint64 requestId,
		QJsonObject response,
		QString error) {
	if (!worker) return;
	auto message = QJsonObject{
		{"op", "request_result"},
		{"rpc_request_id", double(requestId)},
	};
	if (error.isEmpty()) {
		message.insert(QStringLiteral("response"), std::move(response));
	} else {
		message.insert(QStringLiteral("error"), std::move(error));
	}
	worker->request(std::move(message), [](QJsonObject) {}, 30000);
}

void CancelRpcRequest(Worker *worker, qint64 requestId) {
	if (!worker) return;
	worker->request({{"op", "cancel_request"},
		{"request_id", double(requestId)}}, [](QJsonObject) {}, 30000);
}

void ApplyPostRequestHook(
		Worker *worker,
		qint64 requestId,
		int account,
		QString eventName,
		QJsonObject response,
		QString error = QString()) {
	if (!worker) return;
	auto hook = QJsonObject{
		{"op", "plugin_hook"},
		{"kind", "post_request"},
		{"event_name", std::move(eventName)},
		{"account", account},
	};
	const auto responsePayload = response.contains(QStringLiteral("__tl_dump__"))
		? QJsonValue(response)
		: QJsonValue(QJsonObject{{QStringLiteral("__mtp_response__"), response}});
	hook.insert(QStringLiteral("payload"), error.isEmpty()
		? responsePayload
		: QJsonValue(QJsonValue::Null));
	if (!error.isEmpty()) {
		hook.insert(QStringLiteral("error"), error);
	}
	const auto guard = QPointer<Worker>(worker);
	const auto accepted = worker->request(std::move(hook), [guard, requestId,
			response, error](
			QJsonObject result) mutable {
		if (!guard) return;
		if (result.value(QStringLiteral("ok")).toBool()) {
			const auto hookResult = result.value(QStringLiteral("result")).toObject();
			const auto replacement = hookResult.value(QStringLiteral("response"));
			if (replacement.isObject()) response = replacement.toObject();
		}
		CompleteRpcRequest(guard, requestId,
			std::move(response), std::move(error));
	}, 30000);
	if (!accepted) {
		CompleteRpcRequest(guard, requestId,
			std::move(response), std::move(error));
	}
}

std::optional<MTPReplyMarkup> ParsePluginReplyMarkup(const QJsonValue &value) {
	if (value.isUndefined()) return MTPReplyMarkup();
	if (!value.isObject()) return std::nullopt;
	const auto markup = value.toObject();
	const auto rowsValue = markup.value(QStringLiteral("rows")).toArray();
	if (markup.value(QStringLiteral("kind")).toString()
			!= QStringLiteral("inline")
		|| rowsValue.isEmpty() || rowsValue.size() > 100) {
		return std::nullopt;
	}
	auto rows = QVector<MTPKeyboardInlineButtonRow>();
	int buttonCount = 0;
	for (const auto &rowValue : rowsValue) {
		const auto row = rowValue.toArray();
		if (row.isEmpty() || row.size() > 100
			|| buttonCount + row.size() > 100) {
			return std::nullopt;
		}
		auto buttons = QVector<MTPKeyboardInlineButton>();
		for (const auto &buttonValue : row) {
			const auto button = buttonValue.toObject();
			const auto text = button.value(QStringLiteral("text"));
			const auto kind = button.value(QStringLiteral("kind")).toString();
			if (!text.isString() || text.toString().trimmed().isEmpty()
				|| text.toString().size() > 64) {
				return std::nullopt;
			}
			auto type = MTPInlineButtonType();
			if (kind == QStringLiteral("url")) {
				const auto url = button.value(QStringLiteral("url"));
				if (!url.isString() || url.toString().isEmpty()) {
					return std::nullopt;
				}
				type = MTP_inlineButtonTypeUrl(MTP_string(url.toString()));
			} else if (kind == QStringLiteral("url_auth")) {
				const auto url = button.value(QStringLiteral("url"));
				const auto fwdText = button.value(QStringLiteral("fwd_text"));
				const auto buttonId = SafeJsonInteger(
					button.value(QStringLiteral("button_id")));
				if (!url.isString() || url.toString().isEmpty()
					|| (!fwdText.isNull() && !fwdText.isString())
					|| !buttonId || *buttonId < INT_MIN || *buttonId > INT_MAX) {
					return std::nullopt;
				}
			auto flags = MTPDinlineButtonTypeUrlAuth::Flags();
			auto forwardText = MTP_string(QString());
			if (fwdText.isString()) {
				flags |= MTPDinlineButtonTypeUrlAuth::Flag::f_fwd_text;
				forwardText = MTP_string(fwdText.toString());
			}
			type = MTP_inlineButtonTypeUrlAuth(MTP_flags(flags),
				forwardText, MTP_string(url.toString()), MTP_int(int(*buttonId)));
			} else if (kind == QStringLiteral("webview")) {
				const auto url = button.value(QStringLiteral("url"));
				if (!url.isString() || url.toString().isEmpty()) {
					return std::nullopt;
				}
				type = MTP_inlineButtonTypeWebView(MTP_string(url.toString()));
			} else if (kind == QStringLiteral("callback")) {
				const auto encoded = button.value(QStringLiteral("data"));
				const auto requiresPassword = button.value(
					QStringLiteral("requires_password"));
				if (!encoded.isString()) return std::nullopt;
				if (!requiresPassword.isBool()) return std::nullopt;
				const auto base64 = encoded.toString().toLatin1();
				const auto data = QByteArray::fromBase64(base64);
				if (data.isEmpty() || data.size() > 64
					|| data.toBase64() != base64) {
					return std::nullopt;
				}
			auto flags = MTPDinlineButtonTypeCallback::Flags();
			if (requiresPassword.toBool()) {
				flags |= MTPDinlineButtonTypeCallback::Flag::f_requires_password;
			}
				type = MTP_inlineButtonTypeCallback(
					MTP_flags(flags), MTP_bytes(data));
			} else if (kind == QStringLiteral("game")) {
				type = MTP_inlineButtonTypeGame();
			} else if (kind == QStringLiteral("buy")) {
				type = MTP_inlineButtonTypeBuy();
			} else if (kind == QStringLiteral("switch_inline")) {
				const auto query = button.value(QStringLiteral("query"));
				const auto samePeer = button.value(QStringLiteral("same_peer"));
				const auto peerTypesValue = button.value(
					QStringLiteral("peer_types")).toArray();
				if (!query.isString() || !samePeer.isBool()) {
					return std::nullopt;
				}
			auto flags = MTPDinlineButtonTypeSwitchInline::Flags();
			if (samePeer.toBool()) {
				flags |= MTPDinlineButtonTypeSwitchInline::Flag::f_same_peer;
			}
			auto peerTypes = QVector<MTPInlineQueryPeerType>();
			for (const auto &peerTypeValue : peerTypesValue) {
				if (!peerTypeValue.isString()) return std::nullopt;
				const auto peerType = peerTypeValue.toString();
				if (peerType == QStringLiteral("same_bot_pm")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeSameBotPM());
				} else if (peerType == QStringLiteral("pm")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypePM());
				} else if (peerType == QStringLiteral("chat")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeChat());
				} else if (peerType == QStringLiteral("megagroup")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeMegagroup());
				} else if (peerType == QStringLiteral("broadcast")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeBroadcast());
				} else if (peerType == QStringLiteral("bot_pm")) {
					peerTypes.push_back(MTP_inlineQueryPeerTypeBotPM());
				} else {
					return std::nullopt;
				}
			}
			if (!peerTypes.isEmpty()) {
				flags |= MTPDinlineButtonTypeSwitchInline::Flag::f_peer_types;
			}
			type = MTP_inlineButtonTypeSwitchInline(MTP_flags(flags),
				MTP_string(query.toString()),
				MTP_vector<MTPInlineQueryPeerType>(std::move(peerTypes)));
			} else if (kind == QStringLiteral("user_profile")) {
				bool userIdValid = false;
				const auto userId = button.value(QStringLiteral("user_id"))
					.toString().toLongLong(&userIdValid);
				if (!userIdValid || userId <= 0) return std::nullopt;
				type = MTP_inlineButtonTypeUserProfile(MTP_long(userId));
			} else if (kind == QStringLiteral("copy")) {
				const auto copyText = button.value(QStringLiteral("copy_text"));
				if (!copyText.isString() || copyText.toString().isEmpty()) {
					return std::nullopt;
				}
				type = MTP_inlineButtonTypeCopy(
					MTP_string(copyText.toString()));
			} else if (kind == QStringLiteral("disabled")) {
				type = MTP_inlineButtonTypeDisabled();
			} else {
				return std::nullopt;
			}
			auto buttonFlags = MTPDkeyboardInlineButton::Flags();
			auto style = MTPKeyboardButtonStyle();
			if (button.value(QStringLiteral("styled")).toBool()) {
				auto styleFlags = MTPDkeyboardButtonStyle::Flags();
				for (const auto &[name, flag] : {
					std::pair{QStringLiteral("bg_primary"),
						MTPDkeyboardButtonStyle::Flag::f_bg_primary},
					std::pair{QStringLiteral("bg_danger"),
						MTPDkeyboardButtonStyle::Flag::f_bg_danger},
					std::pair{QStringLiteral("bg_success"),
						MTPDkeyboardButtonStyle::Flag::f_bg_success}}) {
					const auto enabled = button.value(name);
					if (!enabled.isBool()) return std::nullopt;
					if (enabled.toBool()) styleFlags |= flag;
				}
				qint64 iconId = 0;
				const auto icon = button.value(QStringLiteral("icon"));
				if (!icon.isUndefined()) {
					bool iconValid = false;
					iconId = icon.toString().toLongLong(&iconValid);
					if (!iconValid) return std::nullopt;
					styleFlags |= MTPDkeyboardButtonStyle::Flag::f_icon;
				}
				style = MTP_keyboardButtonStyle(MTP_flags(styleFlags),
					MTP_long(iconId));
				buttonFlags |= MTPDkeyboardInlineButton::Flag::f_style;
			}
			buttons.push_back(MTP_keyboardInlineButton(
				MTP_flags(buttonFlags), style,
				MTP_string(text.toString()), type));
		}
		buttonCount += row.size();
		rows.push_back(MTP_keyboardInlineButtonRow(
			MTP_vector<MTPKeyboardInlineButton>(std::move(buttons))));
	}
	return MTP_replyInlineMarkup(MTP_flags(0),
		MTP_vector<MTPKeyboardInlineButtonRow>(std::move(rows)));
}

void ApplyRpcRequestEffect(Worker *worker, const QJsonObject &effect) {
	const auto requestId = SafeJsonInteger(
		effect.value(QStringLiteral("request_id")));
	const auto accountIndex = SafeJsonInteger(
		effect.value(QStringLiteral("account")));
	const auto method = effect.value(QStringLiteral("method")).toString();
	const auto params = effect.value(QStringLiteral("params")).toObject();
	if (!requestId || *requestId <= 0) return;
	const auto guard = QPointer<Worker>(worker);
	if (!accountIndex || *accountIndex < 0 || *accountIndex > INT_MAX
		|| !Core::App().domain().started()) {
		CompleteRpcRequest(guard, *requestId, {},
			QStringLiteral("ACCOUNT_NOT_AVAILABLE"));
		return;
	}
	if (!effect.value(QStringLiteral("pre_checked")).toBool()) {
		auto hook = QJsonObject{
			{"op", "plugin_hook"},
			{"kind", "pre_request"},
			{"event_name", RequestHookName(method)},
			{"account", int(*accountIndex)},
			{"payload", QJsonObject{
				{"method", method}, {"params", params}}},
		};
		const auto accepted = worker->request(std::move(hook), [guard, effect](QJsonObject result) {
			if (!guard) return;
			const auto requestId = SafeJsonInteger(
				effect.value(QStringLiteral("request_id")));
			if (!requestId || *requestId <= 0) return;
			if (!result.value(QStringLiteral("ok")).toBool()) {
				CompleteRpcRequest(guard, *requestId, {},
					result.value(QStringLiteral("error")).toString());
				return;
			}
			const auto hookResult = result.value(QStringLiteral("result")).toObject();
			if (hookResult.value(QStringLiteral("cancelled")).toBool()) {
				CancelRpcRequest(guard, *requestId);
				return;
			}
			const auto changed = hookResult.value(QStringLiteral("request")).toObject();
			if (changed.isEmpty()) {
				CompleteRpcRequest(guard, *requestId, {},
					QStringLiteral("REQUEST_INVALID"));
				return;
			}
			auto next = effect;
			next.insert(QStringLiteral("method"), changed.value(QStringLiteral("method")));
			next.insert(QStringLiteral("params"), changed.value(QStringLiteral("params")));
			next.insert(QStringLiteral("pre_checked"), true);
			ApplyRpcRequestEffect(guard, next);
		}, 30000);
		if (!accepted) {
			CompleteRpcRequest(guard, *requestId, {},
				QStringLiteral("PLUGIN_WORKER_BUSY"));
		}
		return;
	}
	auto session = static_cast<Main::Session*>(nullptr);
	for (const auto &[index, account] : Core::App().domain().accounts()) {
		if (index == *accountIndex && account) {
			session = account->maybeSession();
			break;
		}
	}
	if (!session) {
		CompleteRpcRequest(guard, *requestId, {},
			QStringLiteral("ACCOUNT_NOT_AVAILABLE"));
		return;
	}
	const auto complete = [guard, id = *requestId,
			account = int(*accountIndex), hookName = RequestHookName(method)](
			QJsonObject response, QString error = QString()) {
		ApplyPostRequestHook(guard, id, account, hookName,
			std::move(response), std::move(error));
	};
	const auto parseReplyMarkup = ParsePluginReplyMarkup;
	const auto parseSendPeer = [](const QJsonObject &value)
		-> std::optional<MTPInputPeer> {
		const auto id = SafeJsonInteger(value.value(QStringLiteral("id")));
		const auto kind = value.value(QStringLiteral("kind")).toString();
		if (!id || *id <= 0) return std::nullopt;
		if (kind == QStringLiteral("chat")) {
			return MTP_inputPeerChat(MTP_long(*id));
		}
		bool hashValid = false;
		const auto hash = value.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (!hashValid) return std::nullopt;
		if (kind == QStringLiteral("user")) {
			return MTP_inputPeerUser(MTP_long(*id), MTP_long(hash));
		} else if (kind == QStringLiteral("channel")) {
			return MTP_inputPeerChannel(MTP_long(*id), MTP_long(hash));
		}
		return std::nullopt;
	};
	const auto parseQuickReplyShortcut = [](const QJsonValue &value)
		-> std::optional<MTPInputQuickReplyShortcut> {
		if (value.isUndefined()) return MTPInputQuickReplyShortcut();
		if (!value.isObject()) return std::nullopt;
		const auto object = value.toObject();
		const auto kind = object.value(QStringLiteral("kind")).toString();
		if (kind == QStringLiteral("id")) {
			const auto id = SafeJsonInteger(
				object.value(QStringLiteral("shortcut_id")));
			if (!id || *id <= 0 || *id > INT_MAX) return std::nullopt;
			return MTP_inputQuickReplyShortcutId(MTP_int(int(*id)));
		} else if (kind == QStringLiteral("name")) {
			const auto name = object.value(QStringLiteral("shortcut"));
			if (!name.isString() || name.toString().isEmpty()
				|| name.toString().size() > 64) return std::nullopt;
			return MTP_inputQuickReplyShortcut(MTP_string(name.toString()));
		}
		return std::nullopt;
	};
	const auto parseSendLong = [&](const char *name)
		-> std::optional<qint64> {
		const auto value = params.value(QLatin1String(name));
		if (value.isUndefined()) return qint64(0);
		if (!value.isString()) return std::nullopt;
		bool valid = false;
		const auto result = value.toString().toLongLong(&valid);
		if (!valid || result < 0) return std::nullopt;
		return result;
	};
	const auto parseSuggestedPost = [](const QJsonValue &value)
		-> std::optional<MTPSuggestedPost> {
		if (value.isUndefined()) return MTPSuggestedPost();
		if (!value.isObject()) return std::nullopt;
		const auto object = value.toObject();
		const auto accepted = object.value(QStringLiteral("accepted"));
		const auto rejected = object.value(QStringLiteral("rejected"));
		const auto date = SafeJsonInteger(
			object.value(QStringLiteral("schedule_date")));
		if (!accepted.isBool() || !rejected.isBool() || !date
			|| *date < 0 || *date > INT_MAX
			|| (accepted.toBool() && rejected.toBool())) {
			return std::nullopt;
		}
		using Flag = MTPDsuggestedPost::Flag;
		auto flags = MTPDsuggestedPost::Flags();
		if (accepted.toBool()) flags |= Flag::f_accepted;
		if (rejected.toBool()) flags |= Flag::f_rejected;
		if (*date) flags |= Flag::f_schedule_date;
		auto price = MTPStarsAmount();
		bool hasPrice = false;
		const auto priceValue = object.value(QStringLiteral("price"));
		if (!priceValue.isUndefined() && !priceValue.isNull()) {
			if (!priceValue.isObject()) return std::nullopt;
			const auto priceObject = priceValue.toObject();
			bool amountValid = false;
			const auto amount = priceObject.value(QStringLiteral("amount"))
				.toString().toLongLong(&amountValid);
			const auto nanos = SafeJsonInteger(
				priceObject.value(QStringLiteral("nanos")));
			if (!amountValid || amount < 0 || !nanos
				|| *nanos < 0 || *nanos >= 1000000000) {
				return std::nullopt;
			}
			price = MTP_starsAmount(MTP_long(amount), MTP_int(int(*nanos)));
			flags |= Flag::f_price;
			hasPrice = true;
		}
		if (!accepted.toBool() && !rejected.toBool() && !*date && !hasPrice) {
			return std::nullopt;
		}
		return MTP_suggestedPost(MTP_flags(flags), price,
			MTP_int(int(*date)));
	};
	if (method == QStringLiteral("messages.setTyping")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto actionKind = params.value(QStringLiteral("action")).toString();
		const auto progressValue = params.value(QStringLiteral("progress"));
		const auto progress = progressValue.isUndefined()
			? std::optional<qint64>(0)
			: SafeJsonInteger(progressValue);
		const auto topicValue = params.value(QStringLiteral("top_msg_id"));
		const auto topicId = topicValue.isUndefined()
			? std::optional<qint64>(0)
			: SafeJsonInteger(topicValue);
		if (!peerId || *peerId <= 0 || !hashValid || !topicId || !progress
			|| *topicId < 0 || *topicId > INT_MAX
			|| *progress < 0 || *progress > 100
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))
			|| (actionKind != QStringLiteral("typing")
				&& actionKind != QStringLiteral("cancel")
				&& actionKind != QStringLiteral("record_video")
				&& actionKind != QStringLiteral("upload_video")
				&& actionKind != QStringLiteral("record_audio")
				&& actionKind != QStringLiteral("upload_audio")
				&& actionKind != QStringLiteral("upload_photo")
				&& actionKind != QStringLiteral("upload_document")
				&& actionKind != QStringLiteral("geo_location")
				&& actionKind != QStringLiteral("choose_contact")
				&& actionKind != QStringLiteral("game_play")
				&& actionKind != QStringLiteral("speaking_in_group_call")
				&& actionKind != QStringLiteral("record_round")
				&& actionKind != QStringLiteral("upload_round")
				&& actionKind != QStringLiteral("history_import")
				&& actionKind != QStringLiteral("choose_sticker")
				&& actionKind != QStringLiteral("text_draft")
				&& actionKind != QStringLiteral("stop_draft"))) {
			complete({}, QStringLiteral("SET_TYPING_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		auto flags = MTPmessages_SetTyping::Flags();
		if (*topicId) {
			flags |= MTPmessages_SetTyping::Flag::f_top_msg_id;
		}
		const auto progressValueMtp = MTP_int(int(*progress));
		const auto action = [&]() -> std::optional<MTPsendMessageAction> {
			if (actionKind == QStringLiteral("typing")) {
				return MTP_sendMessageTypingAction();
			} else if (actionKind == QStringLiteral("cancel")) {
				return MTP_sendMessageCancelAction();
			} else if (actionKind == QStringLiteral("record_video")) {
				return MTP_sendMessageRecordVideoAction();
			} else if (actionKind == QStringLiteral("upload_video")) {
				return MTP_sendMessageUploadVideoAction(progressValueMtp);
			} else if (actionKind == QStringLiteral("record_audio")) {
				return MTP_sendMessageRecordAudioAction();
			} else if (actionKind == QStringLiteral("upload_audio")) {
				return MTP_sendMessageUploadAudioAction(progressValueMtp);
			} else if (actionKind == QStringLiteral("upload_photo")) {
				return MTP_sendMessageUploadPhotoAction(progressValueMtp);
			} else if (actionKind == QStringLiteral("upload_document")) {
				return MTP_sendMessageUploadDocumentAction(progressValueMtp);
			} else if (actionKind == QStringLiteral("geo_location")) {
				return MTP_sendMessageGeoLocationAction();
			} else if (actionKind == QStringLiteral("choose_contact")) {
				return MTP_sendMessageChooseContactAction();
			} else if (actionKind == QStringLiteral("game_play")) {
				return MTP_sendMessageGamePlayAction();
			} else if (actionKind == QStringLiteral("speaking_in_group_call")) {
				return MTP_speakingInGroupCallAction();
			} else if (actionKind == QStringLiteral("record_round")) {
				return MTP_sendMessageRecordRoundAction();
			} else if (actionKind == QStringLiteral("upload_round")) {
				return MTP_sendMessageUploadRoundAction(progressValueMtp);
			} else if (actionKind == QStringLiteral("history_import")) {
				return MTP_sendMessageHistoryImportAction(progressValueMtp);
			} else if (actionKind == QStringLiteral("text_draft")) {
				const auto textValue = params.value(QStringLiteral("text"));
				const auto entityValues = params.value(QStringLiteral("entities"));
				const auto canStop = params.value(QStringLiteral("can_stop"));
				const auto keepOnStop = params.value(QStringLiteral("keep_on_stop"));
				bool randomIdValid = false;
				const auto randomId = params.value(QStringLiteral("random_id"))
					.toString().toLongLong(&randomIdValid);
				if (!textValue.isString() || !entityValues.isArray()
					|| !canStop.isBool() || !keepOnStop.isBool()
					|| !randomIdValid) {
					return std::nullopt;
				}
				TextWithTags draftText;
				draftText.text = textValue.toString();
				if (!AppendTextEntities(draftText, entityValues.toArray())) {
					return std::nullopt;
				}
				auto flags = MTPDsendMessageTextDraftAction::Flags();
				if (canStop.toBool()) {
					flags |= MTPDsendMessageTextDraftAction::Flag::f_can_stop;
				}
				if (keepOnStop.toBool()) {
					flags |= MTPDsendMessageTextDraftAction::Flag::f_keep_on_stop;
				}
				const auto entities = Api::EntitiesToMTP(session,
					TextUtilities::ConvertTextTagsToEntities(draftText.tags),
					Api::ConvertOption::SkipLocal);
				return MTP_sendMessageTextDraftAction(
					MTP_flags(flags), MTP_long(randomId),
					MTP_textWithEntities(MTP_string(draftText.text), entities));
			} else if (actionKind == QStringLiteral("rich_draft")) {
				const auto richText = params.value(QStringLiteral("rich_text"));
				const auto format = params.value(QStringLiteral("rich_format"));
				const auto richBlocks = params.value(QStringLiteral("rich_blocks"));
			const auto fileValues = params.value(QStringLiteral("files"));
				const auto rtl = params.value(QStringLiteral("rtl"));
				const auto noautolink = params.value(QStringLiteral("noautolink"));
				const auto canStop = params.value(QStringLiteral("can_stop"));
				const auto keepOnStop = params.value(QStringLiteral("keep_on_stop"));
				bool randomIdValid = false;
				const auto randomId = params.value(QStringLiteral("random_id"))
					.toString().toLongLong(&randomIdValid);
				const auto isBlocks = (format.toString() == QStringLiteral("blocks"));
				if (!format.isString() || !fileValues.isArray()
					|| (!isBlocks && !richText.isString())
					|| (!isBlocks && format.toString() != QStringLiteral("html")
						&& format.toString() != QStringLiteral("markdown"))
					|| (isBlocks && !richBlocks.isArray())
					|| !rtl.isBool() || !noautolink.isBool()
					|| !canStop.isBool() || !keepOnStop.isBool()
					|| !randomIdValid) {
					return std::nullopt;
				}
			using DraftFlag = MTPDinputSendMessageRichMessageDraftAction::Flag;
			auto flags = MTPDinputSendMessageRichMessageDraftAction::Flags();
			if (canStop.toBool()) flags |= DraftFlag::f_can_stop;
			if (keepOnStop.toBool()) flags |= DraftFlag::f_keep_on_stop;
			auto files = QVector<MTPInputRichFile>();
			for (const auto &fileValue : fileValues.toArray()) {
				const auto file = fileValue.toObject();
				const auto kind = file.value(QStringLiteral("kind")).toString();
				const auto placeholder = file.value(QStringLiteral("placeholder"));
				const auto id = SafeJsonInteger(file.value(QStringLiteral("id")));
				bool hashValid = false;
				const auto accessHash = file.value(QStringLiteral("access_hash"))
					.toString().toLongLong(&hashValid);
				const auto referenceText = file.value(QStringLiteral("file_reference"));
				if ((kind != QStringLiteral("photo")
						&& kind != QStringLiteral("document"))
					|| !placeholder.isString() || placeholder.toString().isEmpty()
					|| !id || *id <= 0 || !hashValid || !referenceText.isString()) {
					return std::nullopt;
				}
				const auto reference = QByteArray::fromBase64(
					referenceText.toString().toLatin1(),
					QByteArray::AbortOnBase64DecodingErrors);
				if (reference.isNull() && !referenceText.toString().isEmpty()) {
					return std::nullopt;
				}
				const auto inputPhoto = MTP_inputPhoto(
					MTP_long(*id), MTP_long(accessHash), MTP_bytes(reference));
				if (kind == QStringLiteral("photo")) {
					files.push_back(MTP_inputRichFilePhoto(
						MTP_string(placeholder.toString()), inputPhoto));
				} else {
					files.push_back(MTP_inputRichFileDocument(
						MTP_string(placeholder.toString()), MTP_inputDocument(
							MTP_long(*id), MTP_long(accessHash), MTP_bytes(reference))));
				}
			}
			auto richBlocksValid = true;
			const auto richMessage = [&] {
				const auto serializedFiles = MTP_vector<MTPInputRichFile>(files);
				if (isBlocks) {
					if (richBlocks.toArray().size() > 500) {
						richBlocksValid = false;
						return MTPInputRichMessage();
					}
					auto blocks = QVector<MTPPageBlock>();
					for (const auto &blockValue : richBlocks.toArray()) {
						if (!blockValue.isObject()) {
							richBlocksValid = false;
							return MTPInputRichMessage();
						}
						const auto block = ParsePluginPageBlock(blockValue.toObject());
						if (!block) {
							richBlocksValid = false;
							return MTPInputRichMessage();
						}
						blocks.push_back(*block);
					}
					using RichFlag = MTPDinputRichMessage::Flag;
					auto richFlags = MTPDinputRichMessage::Flags();
					if (rtl.toBool()) richFlags |= RichFlag::f_rtl;
					if (noautolink.toBool()) richFlags |= RichFlag::f_noautolink;
					return MTPInputRichMessage(MTP_inputRichMessage(
						MTP_flags(richFlags), MTP_vector<MTPPageBlock>(std::move(blocks)),
						MTP_vector<MTPInputPhoto>(), MTP_vector<MTPInputDocument>(),
						MTP_vector<MTPInputUser>()));
				}
				if (format.toString() == QStringLiteral("html")) {
					using RichFlag = MTPDinputRichMessageHTML::Flag;
					auto richFlags = MTPDinputRichMessageHTML::Flags();
					if (rtl.toBool()) richFlags |= RichFlag::f_rtl;
					if (noautolink.toBool()) richFlags |= RichFlag::f_noautolink;
					if (!files.isEmpty()) richFlags |= RichFlag::f_files;
					return MTPInputRichMessage(MTP_inputRichMessageHTML(
						MTP_flags(richFlags), MTP_string(richText.toString()), serializedFiles));
				}
				using RichFlag = MTPDinputRichMessageMarkdown::Flag;
				auto richFlags = MTPDinputRichMessageMarkdown::Flags();
				if (rtl.toBool()) richFlags |= RichFlag::f_rtl;
				if (noautolink.toBool()) richFlags |= RichFlag::f_noautolink;
				if (!files.isEmpty()) richFlags |= RichFlag::f_files;
				return MTPInputRichMessage(MTP_inputRichMessageMarkdown(
					MTP_flags(richFlags), MTP_string(richText.toString()), serializedFiles));
				}();
			if (!richBlocksValid) return std::nullopt;
			return MTP_inputSendMessageRichMessageDraftAction(
				MTP_flags(flags), MTP_long(randomId), richMessage);
			} else if (actionKind == QStringLiteral("stop_draft")) {
				bool randomIdValid = false;
				const auto randomId = params.value(QStringLiteral("random_id"))
					.toString().toLongLong(&randomIdValid);
				if (!randomIdValid) return std::nullopt;
				return MTP_sendMessageStopDraftAction(MTP_long(randomId));
			}
			return MTP_sendMessageChooseStickerAction();
		}();
		if (!action) {
			complete({}, QStringLiteral("SET_TYPING_ACTION_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_SetTyping(
			MTP_flags(flags), peerInput, MTP_int(int(*topicId)), *action
		)).done([complete](const MTPBool &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.getFullChannel")) {
		const auto id = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		if (!id || *id <= 0) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		bool hashValid = false;
		const auto accessHash = params.value(
			QStringLiteral("access_hash")).toString().toLongLong(&hashValid);
		if (!hashValid) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		session->api().request(MTPchannels_GetFullChannel(
			MTP_inputChannel(MTP_long(*id), MTP_long(accessHash))
		)).done([complete](const MTPmessages_ChatFull &result) {
			auto count = 0;
			result.c_messages_chatFull().vfull_chat().match([&](
					const MTPDchannelFull &data) {
				count = data.vparticipants_count().value_or_empty();
			}, [](const auto &) {
			});
			auto fullChat = QJsonObject();
			fullChat.insert(QStringLiteral("participants_count"), count);
			complete(QJsonObject{{QStringLiteral("full_chat"), fullChat}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.joinChannel")) {
		const auto channelId = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		bool hashValid = false;
		const auto accessHash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (!channelId || *channelId <= 0 || !hashValid) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		using JoinFlag = MTPchannels_JoinChannel::Flag;
		session->api().request(MTPchannels_JoinChannel(
			MTP_flags(JoinFlag(0)),
			MTP_inputChannel(MTP_long(*channelId), MTP_long(accessHash))
		)).done([complete, session](const MTPmessages_ChatInviteJoinResult &result) {
			result.match([session](const MTPDmessages_chatInviteJoinResultOk &data) {
				session->api().applyUpdates(data.vupdates());
			}, [](const MTPDmessages_chatInviteJoinResultWebView &) {
			});
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getFullChat")) {
		const auto id = SafeJsonInteger(params.value(QStringLiteral("chat_id")));
		if (!id || *id <= 0) {
			complete({}, QStringLiteral("CHAT_ID_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetFullChat(
			MTP_long(*id)
		)).done([complete](const MTPmessages_ChatFull &result) {
			auto count = 0;
			auto participantsAvailable = false;
			result.c_messages_chatFull().vfull_chat().match([&](
					const MTPDchatFull &data) {
				data.vparticipants().match([&](const MTPDchatParticipants &participants) {
					count = participants.vparticipants().v.size();
					participantsAvailable = true;
				}, [](const auto &) {
				});
			}, [](const auto &) {
			});
			auto fullChat = QJsonObject();
			fullChat.insert(QStringLiteral("participants_count"), count);
			fullChat.insert(QStringLiteral("participants_available"), participantsAvailable);
			complete(QJsonObject{{QStringLiteral("full_chat"), fullChat}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.checkChatInvite")) {
		const auto hash = params.value(QStringLiteral("hash"));
		auto inviteHash = hash.toString();
		if (inviteHash.startsWith(QChar('+'))) inviteHash.remove(0, 1);
		if (!hash.isString() || inviteHash.isEmpty()
			|| inviteHash.size() > 256) {
			complete({}, QStringLiteral("INVITE_HASH_INVALID"));
			return;
		}
		session->api().request(MTPmessages_CheckChatInvite(
			MTP_string(inviteHash)
		)).done([complete](const MTPChatInvite &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.getContacts")) {
		const auto hash = SafeJsonInteger(params.value(QStringLiteral("hash")));
		if (!hash) {
			complete({}, QStringLiteral("CONTACTS_HASH_INVALID"));
			return;
		}
		session->api().request(MTPcontacts_GetContacts(
			MTP_long(*hash)
		)).done([complete](const MTPcontacts_Contacts &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.search")) {
		const auto query = params.value(QStringLiteral("q"));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		if (!query.isString() || !limit || *limit < 1 || *limit > 100) {
			complete({}, QStringLiteral("CONTACTS_SEARCH_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPcontacts_Search(
			MTP_flags(MTPcontacts_Search::Flag()),
			MTP_string(query.toString()),
			MTP_int(int(*limit))
		)).done([complete](const MTPcontacts_Found &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.resolveUsername")) {
		const auto usernameValue = params.value(QStringLiteral("username"));
		auto username = usernameValue.toString().trimmed();
		if (username.startsWith(QChar('@'))) username.remove(0, 1);
		const auto refererValue = params.value(QStringLiteral("referer"));
		if (!usernameValue.isString() || username.isEmpty()
			|| (!refererValue.isUndefined() && !refererValue.isNull()
				&& !refererValue.isString())) {
			complete({}, QStringLiteral("USERNAME_INVALID"));
			return;
		}
		using Flag = MTPcontacts_ResolveUsername::Flag;
		const auto hasReferer = refererValue.isString();
		const auto flags = hasReferer ? Flag::f_referer : Flag();
		session->api().request(MTPcontacts_ResolveUsername(
			MTP_flags(flags),
			MTP_string(username),
			MTP_string(refererValue.toString())
		)).done([complete](const MTPcontacts_ResolvedPeer &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.resolvePhone")) {
		const auto phoneValue = params.value(QStringLiteral("phone"));
		const auto phone = phoneValue.toString().trimmed();
		if (!phoneValue.isString() || phone.isEmpty()) {
			complete({}, QStringLiteral("PHONE_NUMBER_INVALID"));
			return;
		}
		session->api().request(MTPcontacts_ResolvePhone(
			MTP_string(phone)
		)).done([complete](const MTPcontacts_ResolvedPeer &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.getBlocked")) {
		const auto offset = SafeJsonInteger(params.value(QStringLiteral("offset")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		const auto myStoriesFromValue = params.value(QStringLiteral("my_stories_from"));
		if (!offset || *offset < 0 || *offset > INT_MAX
			|| !limit || *limit < 1 || *limit > 100
			|| !myStoriesFromValue.isBool()) {
			complete({}, QStringLiteral("BLOCKED_PEERS_PARAMS_INVALID"));
			return;
		}
		using Flag = MTPcontacts_GetBlocked::Flag;
		const auto flags = myStoriesFromValue.toBool()
			? Flag::f_my_stories_from
			: Flag();
		session->api().request(MTPcontacts_GetBlocked(
			MTP_flags(flags),
			MTP_int(int(*offset)),
			MTP_int(int(*limit))
		)).done([complete](const MTPcontacts_Blocked &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getDialogFilters")) {
		session->api().request(MTPmessages_GetDialogFilters(
		)).done([complete](const MTPmessages_DialogFilters &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.getContactIDs")) {
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		if (!hashValid) {
			complete({}, QStringLiteral("CONTACT_IDS_HASH_INVALID"));
			return;
		}
		session->api().request(MTPcontacts_GetContactIDs(
			MTP_long(hash)
		)).done([complete](const MTPVector<MTPint> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("contacts.getStatuses")) {
		session->api().request(MTPcontacts_GetStatuses(
		)).done([complete](const MTPVector<MTPContactStatus> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.readMessageContents")) {
		const auto channel = params.value(QStringLiteral("channel")).toObject();
		const auto channelId = SafeJsonInteger(channel.value(QStringLiteral("id")));
		bool hashValid = false;
		const auto accessHash = channel.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (!channelId || *channelId <= 0 || !hashValid
			|| values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("CHANNEL_READ_CONTENTS_PARAMS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("CHANNEL_READ_CONTENTS_PARAMS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		session->api().request(MTPchannels_ReadMessageContents(
			MTP_inputChannel(MTP_long(*channelId), MTP_long(accessHash)),
			MTP_vector<MTPint>(std::move(ids))
		)).done([complete](const MTPBool &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.readMessageContents")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		session->api().request(MTPmessages_ReadMessageContents(
			MTP_vector<MTPint>(std::move(ids))
		)).done([complete](const MTPmessages_AffectedMessages &result) {
			const auto &data = result.c_messages_affectedMessages();
			complete(QJsonObject{
				{QStringLiteral("pts"), data.vpts().v},
				{QStringLiteral("pts_count"), data.vpts_count().v}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessageEditData")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("id")));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("MESSAGE_EDIT_DATA_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		session->api().request(MTPmessages_GetMessageEditData(
			inputPeer,
			MTP_int(int(*messageId))
		)).done([complete](const MTPmessages_MessageEditData &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getPinnedDialogs")) {
		const auto folderId = SafeJsonInteger(params.value(QStringLiteral("folder_id")));
		if (!folderId || *folderId < 0 || *folderId > INT_MAX) {
			complete({}, QStringLiteral("PINNED_DIALOGS_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetPinnedDialogs(
			MTP_int(int(*folderId))
		)).done([complete](const MTPmessages_PeerDialogs &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessageReactionsList")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("id")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		const auto offsetValue = params.value(QStringLiteral("offset"));
		const auto offset = offsetValue.toString();
		const auto reactionValue = params.value(QStringLiteral("reaction"));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !limit
			|| *limit < 1 || *limit > 100 || !offsetValue.isString()
			|| (!reactionValue.isNull() && !reactionValue.isObject())
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("MESSAGE_REACTIONS_LIST_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		using Flag = MTPmessages_getMessageReactionsList::Flag;
		auto reaction = MTPReaction(MTP_reactionEmpty());
		auto hasReaction = false;
		if (reactionValue.isObject()) {
			const auto object = reactionValue.toObject();
			const auto reactionKind = object.value(QStringLiteral("kind")).toString();
			if (reactionKind == QStringLiteral("emoji")) {
				const auto emoticonValue = object.value(QStringLiteral("emoticon"));
				const auto emoticon = emoticonValue.toString();
				if (!emoticonValue.isString() || emoticon.isEmpty()) {
					complete({}, QStringLiteral("MESSAGE_REACTION_INVALID"));
					return;
				}
				hasReaction = true;
				reaction = MTP_reactionEmoji(MTP_string(emoticon));
			} else if (reactionKind == QStringLiteral("custom_emoji")) {
				bool documentIdValid = false;
				const auto documentId = object.value(QStringLiteral("document_id"))
					.toString().toLongLong(&documentIdValid);
				if (!documentIdValid || documentId <= 0) {
					complete({}, QStringLiteral("MESSAGE_REACTION_INVALID"));
					return;
				}
				hasReaction = true;
				reaction = MTP_reactionCustomEmoji(MTP_long(documentId));
			} else if (reactionKind == QStringLiteral("paid")) {
				hasReaction = true;
				reaction = MTP_reactionPaid();
			} else {
				complete({}, QStringLiteral("MESSAGE_REACTION_INVALID"));
				return;
			}
		}
		const auto flags = Flag(0)
			| (hasReaction ? Flag::f_reaction : Flag(0))
			| (!offset.isEmpty() ? Flag::f_offset : Flag(0));
		session->api().request(MTPmessages_GetMessageReactionsList(
			MTP_flags(flags),
			inputPeer,
			MTP_int(int(*messageId)),
			reaction,
			MTP_string(offset),
			MTP_int(int(*limit))
		)).done([complete](const MTPmessages_MessageReactionsList &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getUnreadMentions")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto topMsgId = SafeJsonInteger(params.value(QStringLiteral("top_msg_id")));
		const auto offsetId = SafeJsonInteger(params.value(QStringLiteral("offset_id")));
		const auto addOffset = SafeJsonInteger(params.value(QStringLiteral("add_offset")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		const auto maxId = SafeJsonInteger(params.value(QStringLiteral("max_id")));
		const auto minId = SafeJsonInteger(params.value(QStringLiteral("min_id")));
		if (!peerId || *peerId <= 0 || !peerHashValid
			|| !topMsgId || *topMsgId < 0 || *topMsgId > INT_MAX
			|| !offsetId || *offsetId < 0 || *offsetId > INT_MAX
			|| !addOffset || *addOffset < INT_MIN || *addOffset > INT_MAX
			|| !limit || *limit < 1 || *limit > 100
			|| !maxId || *maxId < 0 || *maxId > INT_MAX
			|| !minId || *minId < 0 || *minId > INT_MAX
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("UNREAD_MENTIONS_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		using Flag = MTPmessages_GetUnreadMentions::Flag;
		const auto flags = *topMsgId ? Flag::f_top_msg_id : Flag(0);
		session->api().request(MTPmessages_GetUnreadMentions(
			MTP_flags(flags), inputPeer, MTP_int(int(*topMsgId)),
			MTP_int(int(*offsetId)), MTP_int(int(*addOffset)),
			MTP_int(int(*limit)), MTP_int(int(*maxId)), MTP_int(int(*minId))
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.readMentions")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto topMsgId = SafeJsonInteger(params.value(QStringLiteral("top_msg_id")));
		if (!peerId || *peerId <= 0 || !peerHashValid || !topMsgId
			|| *topMsgId < 0 || *topMsgId > INT_MAX
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("READ_MENTIONS_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		using Flag = MTPmessages_ReadMentions::Flag;
		const auto flags = *topMsgId ? Flag::f_top_msg_id : Flag(0);
		session->api().request(MTPmessages_ReadMentions(
			MTP_flags(flags), inputPeer, MTP_int(int(*topMsgId))
		)).done([complete](const MTPmessages_AffectedHistory &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.deleteHistory")) {
		const auto peerValue = params.value(QStringLiteral("peer"));
		const auto peerObject = peerValue.toObject();
		const auto peerId = SafeJsonInteger(peerObject.value(QStringLiteral("id")));
		const auto kind = peerObject.value(QStringLiteral("kind")).toString();
		const auto peerInput = parseSendPeer(peerObject);
		const auto maxId = SafeJsonInteger(params.value(QStringLiteral("max_id")));
		const auto justClearValue = params.value(QStringLiteral("just_clear"));
		const auto revokeValue = params.value(QStringLiteral("revoke"));
		if (!peerValue.isObject() || !peerInput || !peerId || *peerId <= 0
			|| !maxId || *maxId < 0 || *maxId > INT_MAX
			|| !justClearValue.isBool() || !revokeValue.isBool()) {
			complete({}, QStringLiteral("DELETE_HISTORY_PARAMS_INVALID"));
			return;
		}
		using DeleteFlag = MTPmessages_DeleteHistory::Flag;
		auto flags = MTPmessages_DeleteHistory::Flags(0);
		if (justClearValue.toBool()) flags |= DeleteFlag::f_just_clear;
		if (revokeValue.toBool()) flags |= DeleteFlag::f_revoke;
		const auto minDateValue = params.value(QStringLiteral("min_date"));
		const auto maxDateValue = params.value(QStringLiteral("max_date"));
		auto minDate = MTPint();
		auto maxDate = MTPint();
		if (!minDateValue.isUndefined()) {
			const auto value = SafeJsonInteger(minDateValue);
			if (!value || *value < 0 || *value > INT_MAX) {
				complete({}, QStringLiteral("DELETE_HISTORY_MIN_DATE_INVALID"));
				return;
			}
			flags |= DeleteFlag::f_min_date;
			minDate = MTP_int(int(*value));
		}
		if (!maxDateValue.isUndefined()) {
			const auto value = SafeJsonInteger(maxDateValue);
			if (!value || *value < 0 || *value > INT_MAX) {
				complete({}, QStringLiteral("DELETE_HISTORY_MAX_DATE_INVALID"));
				return;
			}
			flags |= DeleteFlag::f_max_date;
			maxDate = MTP_int(int(*value));
		}
		session->api().request(MTPmessages_DeleteHistory(
			MTP_flags(flags), *peerInput, MTP_int(int(*maxId)),
			minDate, maxDate
		)).done([complete, session, kind, peerId = *peerId](
				const MTPmessages_AffectedHistory &result) {
			const auto magnitude = quint64(peerId);
			auto peer = (kind == QStringLiteral("user"))
				? peerFromUser(UserId(magnitude))
				: (kind == QStringLiteral("chat"))
				? peerFromChat(ChatId(magnitude))
				: peerFromChannel(ChannelId(magnitude));
			if (const auto loaded = session->data().peerLoaded(peer)) {
				session->api().applyAffectedHistory(loaded, result);
			}
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.readHistory")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto maxId = SafeJsonInteger(params.value(QStringLiteral("max_id")));
		if (!peerId || *peerId <= 0 || !peerHashValid || !maxId
			|| *maxId < 0 || *maxId > INT_MAX
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat"))) {
			complete({}, QStringLiteral("READ_HISTORY_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)));
		session->api().request(MTPmessages_ReadHistory(
			inputPeer,
			MTP_int(int(*maxId))
		)).done([complete](const MTPmessages_AffectedMessages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.readHistory")) {
		const auto channelId = SafeJsonInteger(params.value(QStringLiteral("channel_id")));
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto maxId = SafeJsonInteger(params.value(QStringLiteral("max_id")));
		if (!channelId || *channelId <= 0 || !hashValid || !maxId
			|| *maxId < 0 || *maxId > INT_MAX) {
			complete({}, QStringLiteral("CHANNEL_READ_HISTORY_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPchannels_ReadHistory(
			MTP_inputChannel(MTP_long(*channelId), MTP_long(hash)),
			MTP_int(int(*maxId))
		)).done([complete](const MTPBool &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.deleteTopicHistory")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto topMessageId = SafeJsonInteger(
			params.value(QStringLiteral("top_msg_id")));
		if (!peerId || *peerId <= 0 || kind != QStringLiteral("channel")
			|| !hashValid || !topMessageId || *topMessageId <= 0
			|| *topMessageId > INT_MAX) {
			complete({}, QStringLiteral("DELETE_TOPIC_HISTORY_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_DeleteTopicHistory(
			MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)),
			MTP_int(int(*topMessageId))
		)).done([complete, session, peerId = *peerId](
				const MTPmessages_AffectedHistory &result) {
			if (const auto peer = session->data().peerLoaded(
					peerFromChannel(ChannelId(quint64(peerId))))) {
				session->api().applyAffectedHistory(peer, result);
			}
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.readDiscussion")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		const auto readMaxId = SafeJsonInteger(params.value(QStringLiteral("read_max_id")));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !readMaxId
			|| *readMaxId < 0 || *readMaxId > INT_MAX
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("READ_DISCUSSION_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		session->api().request(MTPmessages_ReadDiscussion(
			inputPeer,
			MTP_int(int(*messageId)),
			MTP_int(int(*readMaxId))
		)).done([complete](const MTPBool &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.readSavedHistory")) {
		const auto peerFromJson = [](const QJsonObject &object,
				MTPInputPeer *result) {
			const auto id = SafeJsonInteger(object.value(QStringLiteral("id")));
			const auto kind = object.value(QStringLiteral("kind")).toString();
			bool hashValid = false;
			const auto hash = object.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (!id || *id <= 0 || !hashValid
				|| (kind != QStringLiteral("user")
					&& kind != QStringLiteral("chat")
					&& kind != QStringLiteral("channel"))) {
				return false;
			}
			*result = (kind == QStringLiteral("user"))
				? MTPInputPeer(MTP_inputPeerUser(MTP_long(*id), MTP_long(hash)))
				: (kind == QStringLiteral("chat"))
				? MTPInputPeer(MTP_inputPeerChat(MTP_long(*id)))
				: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*id), MTP_long(hash)));
			return true;
		};
		MTPInputPeer parentPeer;
		MTPInputPeer inputPeer;
		const auto parent = params.value(QStringLiteral("parent_peer"));
		const auto peer = params.value(QStringLiteral("peer"));
		const auto maxId = SafeJsonInteger(params.value(QStringLiteral("max_id")));
		if (!parent.isObject() || !peer.isObject()
			|| !peerFromJson(parent.toObject(), &parentPeer)
			|| !peerFromJson(peer.toObject(), &inputPeer)
			|| !maxId || *maxId < 0 || *maxId > INT_MAX) {
			complete({}, QStringLiteral("READ_SAVED_HISTORY_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_ReadSavedHistory(
			parentPeer,
			inputPeer,
			MTP_int(int(*maxId))
		)).done([complete](const MTPBool &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getUnreadReactions")) {
		const auto makeInputPeer = [](const QJsonObject &object,
				MTPInputPeer *result) {
			const auto id = SafeJsonInteger(object.value(QStringLiteral("id")));
			const auto kind = object.value(QStringLiteral("kind")).toString();
			bool hashValid = false;
			const auto hash = object.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (!id || *id <= 0 || !hashValid
				|| (kind != QStringLiteral("user")
					&& kind != QStringLiteral("chat")
					&& kind != QStringLiteral("channel"))) {
				return false;
			}
			*result = (kind == QStringLiteral("user"))
				? MTPInputPeer(MTP_inputPeerUser(MTP_long(*id), MTP_long(hash)))
				: (kind == QStringLiteral("chat"))
				? MTPInputPeer(MTP_inputPeerChat(MTP_long(*id)))
				: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*id), MTP_long(hash)));
			return true;
		};
		MTPInputPeer inputPeer;
		MTPInputPeer savedPeer;
		const auto peerValue = params.value(QStringLiteral("peer"));
		const auto savedPeerValue = params.value(QStringLiteral("saved_peer_id"));
		const auto topMsgId = SafeJsonInteger(params.value(QStringLiteral("top_msg_id")));
		const auto offsetId = SafeJsonInteger(params.value(QStringLiteral("offset_id")));
		const auto addOffset = SafeJsonInteger(params.value(QStringLiteral("add_offset")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		const auto maxId = SafeJsonInteger(params.value(QStringLiteral("max_id")));
		const auto minId = SafeJsonInteger(params.value(QStringLiteral("min_id")));
		if (!peerValue.isObject()
			|| !makeInputPeer(peerValue.toObject(), &inputPeer)
			|| (!savedPeerValue.isNull() && !savedPeerValue.isObject())
			|| (savedPeerValue.isObject()
				&& !makeInputPeer(savedPeerValue.toObject(), &savedPeer))
			|| !topMsgId || *topMsgId < 0 || *topMsgId > INT_MAX
			|| !offsetId || *offsetId < 0 || *offsetId > INT_MAX
			|| !addOffset || *addOffset < INT_MIN || *addOffset > INT_MAX
			|| !limit || *limit < 1 || *limit > 100
			|| !maxId || *maxId < 0 || *maxId > INT_MAX
			|| !minId || *minId < 0 || *minId > INT_MAX) {
			complete({}, QStringLiteral("UNREAD_REACTIONS_PARAMS_INVALID"));
			return;
		}
		using Flag = MTPmessages_GetUnreadReactions::Flag;
		const auto flags = (savedPeerValue.isObject() ? Flag::f_saved_peer_id : Flag(0))
			| (*topMsgId ? Flag::f_top_msg_id : Flag(0));
		session->api().request(MTPmessages_GetUnreadReactions(
			MTP_flags(flags), inputPeer, MTP_int(int(*topMsgId)), savedPeer,
			MTP_int(int(*offsetId)), MTP_int(int(*addOffset)),
			MTP_int(int(*limit)), MTP_int(int(*maxId)), MTP_int(int(*minId))
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.readReactions")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto topMsgId = SafeJsonInteger(params.value(QStringLiteral("top_msg_id")));
		const auto savedPeerValue = params.value(QStringLiteral("saved_peer_id"));
		if (!peerId || *peerId <= 0 || !peerHashValid || !topMsgId
			|| *topMsgId < 0 || *topMsgId > INT_MAX
			|| (!savedPeerValue.isNull() && !savedPeerValue.isObject())
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("READ_REACTIONS_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		auto savedPeer = MTPInputPeer();
		if (savedPeerValue.isObject()) {
			const auto object = savedPeerValue.toObject();
			const auto savedId = SafeJsonInteger(object.value(QStringLiteral("id")));
			const auto savedKind = object.value(QStringLiteral("kind")).toString();
			bool savedHashValid = false;
			const auto savedHash = object.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&savedHashValid);
			if (!savedId || *savedId <= 0 || !savedHashValid
				|| (savedKind != QStringLiteral("user")
					&& savedKind != QStringLiteral("chat")
					&& savedKind != QStringLiteral("channel"))) {
				complete({}, QStringLiteral("READ_REACTIONS_PARAMS_INVALID"));
				return;
			}
			savedPeer = (savedKind == QStringLiteral("user"))
				? MTPInputPeer(MTP_inputPeerUser(MTP_long(*savedId), MTP_long(savedHash)))
				: (savedKind == QStringLiteral("chat"))
				? MTPInputPeer(MTP_inputPeerChat(MTP_long(*savedId)))
				: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*savedId), MTP_long(savedHash)));
		}
		using Flag = MTPmessages_ReadReactions::Flag;
		const auto flags = (savedPeerValue.isObject() ? Flag::f_saved_peer_id : Flag(0))
			| (*topMsgId ? Flag::f_top_msg_id : Flag(0));
		session->api().request(MTPmessages_ReadReactions(
			MTP_flags(flags), inputPeer, MTP_int(int(*topMsgId)), savedPeer
		)).done([complete](const MTPmessages_AffectedHistory &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessageReadParticipants")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("READ_PARTICIPANTS_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		session->api().request(MTPmessages_GetMessageReadParticipants(
			inputPeer,
			MTP_int(int(*messageId))
		)).done([complete](const MTPVector<MTPReadParticipantDate> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessagesViews")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto values = params.value(QStringLiteral("id")).toArray();
		const auto increment = params.value(QStringLiteral("increment"));
		if (!peerId || *peerId <= 0 || !peerHashValid
			|| values.isEmpty() || values.size() > 100
			|| !increment.isBool()
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("MESSAGE_VIEWS_PARAMS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_VIEWS_PARAMS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		session->api().request(MTPmessages_GetMessagesViews(
			inputPeer,
			MTP_vector<MTPint>(std::move(ids)),
			MTP_bool(increment.toBool())
		)).done([complete](const MTPmessages_MessageViews &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.clearRecentStickers")) {
		const auto attached = params.value(QStringLiteral("attached"));
		if (!attached.isBool()) {
			complete({}, QStringLiteral("CLEAR_RECENT_STICKERS_PARAMS_INVALID"));
			return;
		}
		auto flags = MTPmessages_ClearRecentStickers::Flags(0);
		if (attached.toBool()) {
			flags |= MTPmessages_ClearRecentStickers::Flag::f_attached;
		}
		session->api().request(MTPmessages_ClearRecentStickers(
			MTP_flags(flags)
		)).done([complete](const MTPBool &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.clearRecentReactions")) {
		session->api().request(MTPmessages_ClearRecentReactions())
		.done([complete](const MTPBool &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getPeerSettings")) {
		const auto peerValue = params.value(QStringLiteral("peer"));
		const auto inputPeer = parseSendPeer(peerValue.toObject());
		if (!peerValue.isObject() || !inputPeer) {
			complete({}, QStringLiteral("GET_PEER_SETTINGS_PEER_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetPeerSettings(*inputPeer))
		.done([complete](const MTPmessages_PeerSettings &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getEmojiURL")) {
		const auto langCode = params.value(QStringLiteral("lang_code"));
		if (!langCode.isString() || langCode.toString().isEmpty()
			|| langCode.toString().size() > 64) {
			complete({}, QStringLiteral("GET_EMOJI_URL_LANG_CODE_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetEmojiURL(
			MTP_string(langCode.toString())
		)).done([complete](const MTPEmojiURL &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.editQuickReplyShortcut")) {
		const auto shortcutId = SafeJsonInteger(params.value(QStringLiteral("shortcut_id")));
		const auto shortcut = params.value(QStringLiteral("shortcut"));
		if (!shortcutId || *shortcutId <= 0 || *shortcutId > INT_MAX
			|| !shortcut.isString() || shortcut.toString().isEmpty()
			|| shortcut.toString().size() > 64) {
			complete({}, QStringLiteral("EDIT_QUICK_REPLY_SHORTCUT_PARAMS_INVALID")); return;
		}
		session->api().request(MTPmessages_EditQuickReplyShortcut(
			MTP_int(int(*shortcutId)), MTP_string(shortcut.toString())))
		.done([complete](const MTPBool &result) { mtpBuffer serialized; result.write(serialized);
			if (serialized.isEmpty()) { complete({}, QStringLiteral("EMPTY_RESPONSE")); return; }
			const auto *from = serialized.constData(); complete(QJsonObject{{QStringLiteral("__tl_dump__"), MTP::details::DumpToText(from, from + serialized.size())}}); })
		.fail([complete](const MTP::Error &error) { complete({}, error.type()); }).send();
	} else if (method == QStringLiteral("messages.deleteQuickReplyShortcut")) {
		const auto shortcutId = SafeJsonInteger(params.value(QStringLiteral("shortcut_id")));
		if (!shortcutId || *shortcutId <= 0 || *shortcutId > INT_MAX) { complete({}, QStringLiteral("DELETE_QUICK_REPLY_SHORTCUT_ID_INVALID")); return; }
		session->api().request(MTPmessages_DeleteQuickReplyShortcut(MTP_int(int(*shortcutId))))
		.done([complete](const MTPBool &result) { mtpBuffer serialized; result.write(serialized);
			if (serialized.isEmpty()) { complete({}, QStringLiteral("EMPTY_RESPONSE")); return; }
			const auto *from = serialized.constData(); complete(QJsonObject{{QStringLiteral("__tl_dump__"), MTP::details::DumpToText(from, from + serialized.size())}}); })
		.fail([complete](const MTP::Error &error) { complete({}, error.type()); }).send();
	} else if (method == QStringLiteral("messages.deleteQuickReplyMessages")) {
		const auto shortcutId = SafeJsonInteger(params.value(QStringLiteral("shortcut_id")));
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (!shortcutId || *shortcutId <= 0 || *shortcutId > INT_MAX || values.isEmpty() || values.size() > 100) { complete({}, QStringLiteral("DELETE_QUICK_REPLY_MESSAGES_PARAMS_INVALID")); return; }
		auto ids = QVector<MTPint>(); ids.reserve(values.size());
		for (const auto &value : values) { const auto id = SafeJsonInteger(value); if (!id || *id <= 0 || *id > INT_MAX) { complete({}, QStringLiteral("DELETE_QUICK_REPLY_MESSAGES_IDS_INVALID")); return; } ids.push_back(MTP_int(int(*id))); }
		session->api().request(MTPmessages_DeleteQuickReplyMessages(MTP_int(int(*shortcutId)), MTP_vector<MTPint>(std::move(ids))))
		.done([complete, session](const MTPUpdates &result) { session->api().applyUpdates(result); mtpBuffer serialized; result.write(serialized);
			if (serialized.isEmpty()) { complete({}, QStringLiteral("EMPTY_RESPONSE")); return; }
			const auto *from = serialized.constData(); complete(QJsonObject{{QStringLiteral("__tl_dump__"), MTP::details::DumpToText(from, from + serialized.size())}}); })
		.fail([complete](const MTP::Error &error) { complete({}, error.type()); }).send();
	} else if (method == QStringLiteral("messages.getQuickReplies")) {
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		if (!hashValid) {
			complete({}, QStringLiteral("GET_QUICK_REPLIES_HASH_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetQuickReplies(MTP_long(hash)))
		.done([complete](const MTPmessages_QuickReplies &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) { complete({}, QStringLiteral("EMPTY_RESPONSE")); return; }
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"), MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) { complete({}, error.type()); }).send();
	} else if (method == QStringLiteral("messages.checkQuickReplyShortcut")) {
		const auto shortcut = params.value(QStringLiteral("shortcut"));
		if (!shortcut.isString() || shortcut.toString().isEmpty() || shortcut.toString().size() > 64) {
			complete({}, QStringLiteral("CHECK_QUICK_REPLY_SHORTCUT_INVALID"));
			return;
		}
		session->api().request(MTPmessages_CheckQuickReplyShortcut(MTP_string(shortcut.toString())))
		.done([complete](const MTPBool &result) {
			mtpBuffer serialized; result.write(serialized);
			if (serialized.isEmpty()) { complete({}, QStringLiteral("EMPTY_RESPONSE")); return; }
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"), MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) { complete({}, error.type()); }).send();
	} else if (method == QStringLiteral("messages.getQuickReplyMessages")) {
		const auto shortcutId = SafeJsonInteger(params.value(QStringLiteral("shortcut_id")));
		const auto hash = params.value(QStringLiteral("hash")).toString().toLongLong();
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (!shortcutId || *shortcutId <= 0 || *shortcutId > INT_MAX || values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("GET_QUICK_REPLY_MESSAGES_PARAMS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>(); ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) { complete({}, QStringLiteral("GET_QUICK_REPLY_MESSAGES_IDS_INVALID")); return; }
			ids.push_back(MTP_int(int(*id)));
		}
		session->api().request(MTPmessages_GetQuickReplyMessages(
			MTP_flags(0), MTP_int(int(*shortcutId)), MTP_vector<MTPint>(std::move(ids)), MTP_long(hash)
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized; result.write(serialized);
			if (serialized.isEmpty()) { complete({}, QStringLiteral("EMPTY_RESPONSE")); return; }
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"), MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) { complete({}, error.type()); }).send();
	} else if (method == QStringLiteral("messages.getMyStickers")) {
		const auto offsetId = SafeJsonInteger(params.value(QStringLiteral("offset_id")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		if (!offsetId || *offsetId < 0 || !limit || *limit < 1 || *limit > 100) {
			complete({}, QStringLiteral("GET_MY_STICKERS_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetMyStickers(
			MTP_long(*offsetId), MTP_int(int(*limit))
		)).done([complete](const MTPmessages_MyStickers &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getEmojiProfilePhotoGroups")
		|| method == QStringLiteral("messages.getEmojiStickerGroups")) {
		const auto hash = SafeJsonInteger(params.value(QStringLiteral("hash")));
		if (!hash || *hash < INT_MIN || *hash > INT_MAX) {
			complete({}, QStringLiteral("GET_EMOJI_GROUPS_HASH_INVALID"));
			return;
		}
		const auto doneGroups = [complete](const MTPmessages_EmojiGroups &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		};
		if (method == QStringLiteral("messages.getEmojiProfilePhotoGroups")) {
			session->api().request(MTPmessages_GetEmojiProfilePhotoGroups(
				MTP_int(int(*hash)))).done(doneGroups).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		} else {
			session->api().request(MTPmessages_GetEmojiStickerGroups(
				MTP_int(int(*hash)))).done(doneGroups).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		}
	} else if (method == QStringLiteral("messages.getAllStickers")
		|| method == QStringLiteral("messages.getFeaturedStickers")
		|| method == QStringLiteral("messages.getMaskStickers")
		|| method == QStringLiteral("messages.getFavedStickers")) {
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		if (!hashValid) {
			complete({}, QStringLiteral("GET_STICKERS_HASH_INVALID"));
			return;
		}
		const auto doneStickers = [complete](const auto &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		};
		if (method == QStringLiteral("messages.getAllStickers")) {
			session->api().request(MTPmessages_GetAllStickers(MTP_long(hash)))
				.done(doneStickers).fail([complete](const MTP::Error &error) {
					complete({}, error.type());
				}).send();
		} else if (method == QStringLiteral("messages.getFeaturedStickers")) {
			session->api().request(MTPmessages_GetFeaturedStickers(MTP_long(hash)))
				.done(doneStickers).fail([complete](const MTP::Error &error) {
					complete({}, error.type());
				}).send();
		} else if (method == QStringLiteral("messages.getMaskStickers")) {
			session->api().request(MTPmessages_GetMaskStickers(MTP_long(hash)))
				.done(doneStickers).fail([complete](const MTP::Error &error) {
					complete({}, error.type());
				}).send();
		} else {
			session->api().request(MTPmessages_GetFavedStickers(MTP_long(hash)))
				.done(doneStickers).fail([complete](const MTP::Error &error) {
					complete({}, error.type());
				}).send();
		}
	} else if (method == QStringLiteral("messages.getRecentReactions")) {
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		if (!limit || *limit < 1 || *limit > 100 || !hashValid) {
			complete({}, QStringLiteral("GET_RECENT_REACTIONS_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetRecentReactions(
			MTP_int(int(*limit)), MTP_long(hash)
		)).done([complete](const MTPmessages_Reactions &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getDefaultHistoryTTL")) {
		session->api().request(MTPmessages_GetDefaultHistoryTTL())
		.done([complete](const MTPDefaultHistoryTTL &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getRecentStickers")) {
		const auto attached = params.value(QStringLiteral("attached"));
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		if (!attached.isBool() || !hashValid) {
			complete({}, QStringLiteral("GET_RECENT_STICKERS_PARAMS_INVALID"));
			return;
		}
		auto flags = MTPmessages_GetRecentStickers::Flags(0);
		if (attached.toBool()) {
			flags |= MTPmessages_GetRecentStickers::Flag::f_attached;
		}
		session->api().request(MTPmessages_GetRecentStickers(
			MTP_flags(flags), MTP_long(hash)
		)).done([complete](const MTPmessages_RecentStickers &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getStickerSet")) {
		const auto stickerSet = params.value(QStringLiteral("stickerset")).toObject();
		const auto kind = stickerSet.value(QStringLiteral("kind")).toString();
		const auto hash = SafeJsonInteger(params.value(QStringLiteral("hash")));
		if (!hash || *hash < INT_MIN || *hash > INT_MAX) {
			complete({}, QStringLiteral("STICKER_SET_HASH_INVALID"));
			return;
		}
		auto inputSet = MTPInputStickerSet();
		if (kind == QStringLiteral("id")) {
			bool idValid = false;
			const auto setId = stickerSet.value(QStringLiteral("id"))
				.toString().toLongLong(&idValid);
			bool accessHashValid = false;
			const auto accessHash = stickerSet.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&accessHashValid);
			if (!idValid || setId <= 0 || !accessHashValid) {
				complete({}, QStringLiteral("STICKER_SET_ID_INVALID"));
				return;
			}
			inputSet = MTP_inputStickerSetID(MTP_long(setId),
				MTP_long(accessHash));
		} else if (kind == QStringLiteral("short_name")) {
			const auto shortName = stickerSet.value(QStringLiteral("short_name"));
			if (!shortName.isString() || shortName.toString().isEmpty()
				|| shortName.toString().size() > 64) {
				complete({}, QStringLiteral("STICKER_SET_NAME_INVALID"));
				return;
			}
			inputSet = MTP_inputStickerSetShortName(
				MTP_string(shortName.toString()));
		} else if (kind == QStringLiteral("empty")) {
			inputSet = MTP_inputStickerSetEmpty();
		} else if (kind == QStringLiteral("animated_emoji")) {
			inputSet = MTP_inputStickerSetAnimatedEmoji();
		} else if (kind == QStringLiteral("dice")) {
			const auto emoticon = stickerSet.value(QStringLiteral("emoticon"));
			if (!emoticon.isString() || emoticon.toString().isEmpty()) {
				complete({}, QStringLiteral("STICKER_SET_DICE_INVALID"));
				return;
			}
			inputSet = MTP_inputStickerSetDice(MTP_string(emoticon.toString()));
		} else if (kind == QStringLiteral("animated_emoji_animations")) {
			inputSet = MTP_inputStickerSetAnimatedEmojiAnimations();
		} else if (kind == QStringLiteral("premium_gifts")) {
			inputSet = MTP_inputStickerSetPremiumGifts();
		} else if (kind == QStringLiteral("emoji_generic_animations")) {
			inputSet = MTP_inputStickerSetEmojiGenericAnimations();
		} else if (kind == QStringLiteral("emoji_default_statuses")) {
			inputSet = MTP_inputStickerSetEmojiDefaultStatuses();
		} else if (kind == QStringLiteral("emoji_default_topic_icons")) {
			inputSet = MTP_inputStickerSetEmojiDefaultTopicIcons();
		} else if (kind == QStringLiteral("emoji_channel_default_statuses")) {
			inputSet = MTP_inputStickerSetEmojiChannelDefaultStatuses();
		} else if (kind == QStringLiteral("ton_gifts")) {
			inputSet = MTP_inputStickerSetTonGifts();
		} else {
			complete({}, QStringLiteral("STICKER_SET_KIND_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetStickerSet(
			inputSet,
			MTP_int(int(*hash))
		)).done([complete](const MTPmessages_StickerSet &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getCustomEmojiDocuments")) {
		const auto values = params.value(QStringLiteral("document_id")).toArray();
		if (values.isEmpty() || values.size() > 200) {
			complete({}, QStringLiteral("CUSTOM_EMOJI_DOCUMENT_IDS_INVALID"));
			return;
		}
		QVector<MTPlong> ids;
		ids.reserve(values.size());
		for (const auto &value : values) {
			bool valid = false;
			const auto id = value.toString().toLongLong(&valid);
			if (!valid || id <= 0) {
				complete({}, QStringLiteral("CUSTOM_EMOJI_DOCUMENT_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_long(id));
		}
		session->api().request(MTPmessages_GetCustomEmojiDocuments(
			MTP_vector<MTPlong>(ids)
		)).done([complete](const MTPVector<MTPDocument> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getEmojiStickers")
		|| method == QStringLiteral("messages.getFeaturedEmojiStickers")) {
		const auto hash = SafeJsonInteger(params.value(QStringLiteral("hash")));
		if (!hash) {
			complete({}, QStringLiteral("EMOJI_STICKERS_HASH_INVALID"));
			return;
		}
		if (method == QStringLiteral("messages.getEmojiStickers")) {
			session->api().request(MTPmessages_GetEmojiStickers(
				MTP_long(*hash)
			)).done([complete](const MTPmessages_AllStickers &result) {
				mtpBuffer serialized;
				result.write(serialized);
				if (serialized.isEmpty()) {
					complete({}, QStringLiteral("EMPTY_RESPONSE"));
					return;
				}
				const auto *from = serialized.constData();
				complete(QJsonObject{{QStringLiteral("__tl_dump__"),
					MTP::details::DumpToText(from, from + serialized.size())}});
			}).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		} else {
			session->api().request(MTPmessages_GetFeaturedEmojiStickers(
				MTP_long(*hash)
			)).done([complete](const MTPmessages_FeaturedStickers &result) {
				mtpBuffer serialized;
				result.write(serialized);
				if (serialized.isEmpty()) {
					complete({}, QStringLiteral("EMPTY_RESPONSE"));
					return;
				}
				const auto *from = serialized.constData();
				complete(QJsonObject{{QStringLiteral("__tl_dump__"),
					MTP::details::DumpToText(from, from + serialized.size())}});
			}).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		}
	} else if (method == QStringLiteral("messages.getSavedReactionTags")) {
		const auto hash = SafeJsonInteger(params.value(QStringLiteral("hash")));
		const auto peerValue = params.value(QStringLiteral("peer"));
		if (!hash || (!peerValue.isNull() && !peerValue.isObject())) {
			complete({}, QStringLiteral("SAVED_REACTION_TAGS_PARAMS_INVALID"));
			return;
		}
		auto flags = MTPmessages_GetSavedReactionTags::Flag(0);
		auto peer = MTP_inputPeerEmpty();
		if (peerValue.isObject()) {
			const auto object = peerValue.toObject();
			const auto id = SafeJsonInteger(object.value(QStringLiteral("id")));
			const auto kind = object.value(QStringLiteral("kind")).toString();
			bool accessHashValid = false;
			const auto accessHash = object.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&accessHashValid);
			if (!id || *id <= 0 || !accessHashValid
				|| (kind != QStringLiteral("user")
					&& kind != QStringLiteral("chat")
					&& kind != QStringLiteral("channel"))) {
				complete({}, QStringLiteral("SAVED_REACTION_TAGS_PEER_INVALID"));
				return;
			}
			peer = (kind == QStringLiteral("user"))
				? MTP_inputPeerUser(MTP_long(*id), MTP_long(accessHash))
				: (kind == QStringLiteral("chat"))
				? MTP_inputPeerChat(MTP_long(*id))
				: MTP_inputPeerChannel(MTP_long(*id), MTP_long(accessHash));
			flags = MTPmessages_GetSavedReactionTags::Flag::f_peer;
		}
		session->api().request(MTPmessages_GetSavedReactionTags(
			MTP_flags(flags), peer, MTP_long(*hash)
		)).done([complete](const MTPmessages_SavedReactionTags &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getEmojiGroups")) {
		const auto hash = SafeJsonInteger(params.value(QStringLiteral("hash")));
		if (!hash || *hash < INT_MIN || *hash > INT_MAX) {
			complete({}, QStringLiteral("EMOJI_GROUPS_HASH_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetEmojiGroups(
			MTP_int(int(*hash))
		)).done([complete](const MTPmessages_EmojiGroups &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getAvailableReactions")) {
		const auto hash = SafeJsonInteger(params.value(QStringLiteral("hash")));
		if (!hash || *hash < INT_MIN || *hash > INT_MAX) {
			complete({}, QStringLiteral("AVAILABLE_REACTIONS_HASH_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetAvailableReactions(
			MTP_int(int(*hash))
		)).done([complete](const MTPmessages_AvailableReactions &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.sendReaction")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		const auto reactionValues = params.value(QStringLiteral("reaction")).toArray();
		const auto bigValue = params.value(QStringLiteral("big"));
		const auto addToRecentValue = params.value(QStringLiteral("add_to_recent"));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !bigValue.isBool()
			|| !addToRecentValue.isBool() || reactionValues.size() > 3
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SEND_REACTION_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		auto reactions = QVector<MTPReaction>();
		reactions.reserve(reactionValues.size());
		for (const auto &value : reactionValues) {
			if (!value.isObject()) {
				complete({}, QStringLiteral("SEND_REACTION_VALUE_INVALID"));
				return;
			}
			const auto object = value.toObject();
			const auto reactionKind = object.value(QStringLiteral("kind")).toString();
			if (reactionKind == QStringLiteral("emoji")) {
				const auto emoticonValue = object.value(QStringLiteral("emoticon"));
				const auto emoticon = emoticonValue.toString();
				if (!emoticonValue.isString() || emoticon.isEmpty()) {
					complete({}, QStringLiteral("SEND_REACTION_VALUE_INVALID"));
					return;
				}
				reactions.push_back(MTP_reactionEmoji(MTP_string(emoticon)));
			} else if (reactionKind == QStringLiteral("custom_emoji")) {
				bool documentIdValid = false;
				const auto documentId = object.value(QStringLiteral("document_id"))
					.toString().toLongLong(&documentIdValid);
				if (!documentIdValid || documentId <= 0) {
					complete({}, QStringLiteral("SEND_REACTION_VALUE_INVALID"));
					return;
				}
				reactions.push_back(MTP_reactionCustomEmoji(MTP_long(documentId)));
			} else if (reactionKind == QStringLiteral("paid")) {
				reactions.push_back(MTP_reactionPaid());
			} else {
				complete({}, QStringLiteral("SEND_REACTION_VALUE_INVALID"));
				return;
			}
		}
		using Flag = MTPmessages_SendReaction::Flag;
		const auto flags = (reactions.isEmpty() ? Flag(0) : Flag::f_reaction)
			| (bigValue.toBool() ? Flag::f_big : Flag(0))
			| (addToRecentValue.toBool() ? Flag::f_add_to_recent : Flag(0));
		session->api().request(MTPmessages_SendReaction(
			MTP_flags(flags),
			inputPeer,
			MTP_int(int(*messageId)),
			MTP_vector<MTPReaction>(std::move(reactions))
		)).done([complete](const MTPUpdates &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.sendPaidReaction")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		const auto count = SafeJsonInteger(params.value(QStringLiteral("count")));
		bool randomIdValid = false;
		const auto randomId = params.value(QStringLiteral("random_id"))
			.toString().toLongLong(&randomIdValid);
		const auto privacyValue = params.value(QStringLiteral("private"));
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !count
			|| *count <= 0 || *count > INT_MAX || !randomIdValid || randomId <= 0
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))
			|| (!privacyValue.isNull() && !privacyValue.isObject())) {
			complete({}, QStringLiteral("SEND_PAID_REACTION_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		auto privacy = MTPPaidReactionPrivacy();
		auto flags = MTPmessages_SendPaidReaction::Flag(0);
		if (privacyValue.isObject()) {
			const auto details = privacyValue.toObject();
			const auto privacyKind = details.value(QStringLiteral("kind")).toString();
			if (privacyKind == QStringLiteral("default")) {
				privacy = MTP_paidReactionPrivacyDefault();
			} else if (privacyKind == QStringLiteral("anonymous")) {
				privacy = MTP_paidReactionPrivacyAnonymous();
			} else if (privacyKind == QStringLiteral("peer")) {
				const auto target = details.value(QStringLiteral("peer")).toObject();
				const auto targetId = SafeJsonInteger(target.value(QStringLiteral("id")));
				const auto targetKind = target.value(QStringLiteral("kind")).toString();
				bool targetHashValid = false;
				const auto targetHash = target.value(QStringLiteral("access_hash"))
					.toString().toLongLong(&targetHashValid);
				if (!targetId || *targetId <= 0 || !targetHashValid
					|| (targetKind != QStringLiteral("user")
						&& targetKind != QStringLiteral("chat")
						&& targetKind != QStringLiteral("channel"))) {
					complete({}, QStringLiteral("SEND_PAID_REACTION_PRIVACY_INVALID"));
					return;
				}
				const auto targetPeer = (targetKind == QStringLiteral("user"))
					? MTPInputPeer(MTP_inputPeerUser(MTP_long(*targetId), MTP_long(targetHash)))
					: (targetKind == QStringLiteral("chat"))
					? MTPInputPeer(MTP_inputPeerChat(MTP_long(*targetId)))
					: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*targetId), MTP_long(targetHash)));
				privacy = MTP_paidReactionPrivacyPeer(targetPeer);
			} else {
				complete({}, QStringLiteral("SEND_PAID_REACTION_PRIVACY_INVALID"));
				return;
			}
			flags = MTPmessages_SendPaidReaction::Flag::f_private;
		}
		session->api().request(MTPmessages_SendPaidReaction(
			MTP_flags(flags),
			inputPeer,
			MTP_int(int(*messageId)),
			MTP_int(int(*count)),
			MTP_long(randomId),
			privacy
		)).done([complete](const MTPUpdates &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getPollResults")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		bool pollHashValid = false;
		const auto pollHash = params.value(QStringLiteral("poll_hash"))
			.toString().toLongLong(&pollHashValid);
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !pollHashValid
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("POLL_RESULTS_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		session->api().request(MTPmessages_GetPollResults(
			inputPeer,
			MTP_int(int(*messageId)),
			MTP_long(pollHash)
		)).done([complete](const MTPUpdates &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.sendVote")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		const auto values = params.value(QStringLiteral("options")).toArray();
		if (!peerId || *peerId <= 0 || !peerHashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX
			|| values.isEmpty() || values.size() > 10
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SEND_VOTE_PARAMS_INVALID"));
			return;
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		auto options = QVector<MTPbytes>();
		options.reserve(values.size());
		for (const auto &item : values) {
			if (!item.isString()) {
				complete({}, QStringLiteral("SEND_VOTE_OPTIONS_INVALID"));
				return;
			}
			const auto encoded = item.toString().toLatin1();
			const auto decoded = QByteArray::fromBase64(encoded);
			if (decoded.isEmpty() || decoded.size() > 64 || decoded.toBase64() != encoded) {
				complete({}, QStringLiteral("SEND_VOTE_OPTIONS_INVALID"));
				return;
			}
			options.push_back(MTP_bytes(decoded));
		}
		session->api().request(MTPmessages_SendVote(
			inputPeer,
			MTP_int(int(*messageId)),
			MTP_vector<MTPbytes>(std::move(options))
		)).done([complete](const MTPUpdates &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.getMessages")) {
		const auto channelId = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		bool hashValid = false;
		const auto accessHash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (!channelId || *channelId <= 0 || !hashValid
			|| values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("CHANNEL_MESSAGES_PARAMS_INVALID"));
			return;
		}
		auto ids = QVector<MTPInputMessage>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("CHANNEL_MESSAGES_PARAMS_INVALID"));
				return;
			}
			ids.push_back(MTP_inputMessageID(MTP_int(int(*id))));
		}
		session->api().request(MTPchannels_GetMessages(
			MTP_inputChannel(MTP_long(*channelId), MTP_long(accessHash)),
			MTP_vector<MTPInputMessage>(std::move(ids))
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getMessages")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPInputMessage>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_inputMessageID(MTP_int(int(*id))));
		}
		session->api().request(MTPmessages_GetMessages(
			MTP_vector<MTPInputMessage>(std::move(ids))
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getChats")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("CHAT_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPlong>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0) {
				complete({}, QStringLiteral("CHAT_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_long(*id));
		}
		session->api().request(MTPmessages_GetChats(
			MTP_vector<MTPlong>(std::move(ids))
		)).done([complete](const MTPmessages_Chats &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("users.getFullUser")) {
		const auto user = params.value(QStringLiteral("id")).toObject();
		const auto kind = user.value(QStringLiteral("kind")).toString();
		MTPInputUser inputUser;
		if (kind == QStringLiteral("self")) {
			inputUser = MTP_inputUserSelf();
		} else {
			const auto userId = SafeJsonInteger(user.value(QStringLiteral("id")));
			bool hashValid = false;
			const auto accessHash = user.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (kind != QStringLiteral("user") || !userId || *userId <= 0
				|| !hashValid) {
				complete({}, QStringLiteral("USER_ID_INVALID"));
				return;
			}
			inputUser = MTP_inputUser(MTP_long(*userId), MTP_long(accessHash));
		}
		session->api().request(MTPusers_GetFullUser(
			std::move(inputUser)
		)).done([complete](const MTPusers_UserFull &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("users.getUsers")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("USER_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPInputUser>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto user = value.toObject();
			const auto kind = user.value(QStringLiteral("kind")).toString();
			if (kind == QStringLiteral("self")) {
				ids.push_back(MTP_inputUserSelf());
				continue;
			}
			const auto userId = SafeJsonInteger(user.value(QStringLiteral("id")));
			bool hashValid = false;
			const auto accessHash = user.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (kind != QStringLiteral("user") || !userId || *userId <= 0
				|| !hashValid) {
				complete({}, QStringLiteral("USER_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_inputUser(MTP_long(*userId), MTP_long(accessHash)));
		}
		session->api().request(MTPusers_GetUsers(
			MTP_vector<MTPInputUser>(std::move(ids))
		)).done([complete](const MTPVector<MTPUser> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getRecentLocations")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		const auto selfPeer = (kind == QStringLiteral("self"));
		if ((!selfPeer && (!peerId || *peerId <= 0 || !hashValid))
			|| (kind != QStringLiteral("self")
				&& kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))
			|| !limit || *limit < 1 || *limit > 100 || !requestHashValid) {
			complete({}, QStringLiteral("RECENT_LOCATIONS_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = selfPeer
			? MTPInputPeer(MTP_inputPeerSelf())
			: (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		session->api().request(MTPmessages_GetRecentLocations(
			peerInput,
			MTP_int(int(*limit)),
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getHistory")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (!peerId || *peerId <= 0 || !hashValid
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("PEER_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		const auto intParam = [&](const char *name, int fallback = 0) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return std::optional<int>(fallback);
			const auto parsed = SafeJsonInteger(value);
			if (!parsed || *parsed < INT_MIN || *parsed > INT_MAX) {
				return std::optional<int>();
			}
			return std::optional<int>(int(*parsed));
		};
		const auto offsetId = intParam("offset_id");
		const auto offsetDate = intParam("offset_date");
		const auto addOffset = intParam("add_offset");
		const auto limit = intParam("limit", 100);
		const auto maxId = intParam("max_id");
		const auto minId = intParam("min_id");
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		if (!offsetId || !offsetDate || !addOffset || !limit || !maxId || !minId
			|| *limit < 1 || *limit > 100 || !requestHashValid) {
			complete({}, QStringLiteral("HISTORY_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetHistory(
			peerInput,
			MTP_int(*offsetId),
			MTP_int(*offsetDate),
			MTP_int(*addOffset),
			MTP_int(*limit),
			MTP_int(*maxId),
			MTP_int(*minId),
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getScheduledMessages")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (!peerId || *peerId <= 0 || !hashValid || values.isEmpty()
			|| values.size() > 100
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SCHEDULED_MESSAGES_PARAMS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		session->api().request(MTPmessages_GetScheduledMessages(
			peerInput, MTP_vector<MTPint>(std::move(ids))
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getScheduledHistory")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		if (!peerId || *peerId <= 0 || !hashValid || !requestHashValid
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SCHEDULED_HISTORY_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		session->api().request(MTPmessages_GetScheduledHistory(
			peerInput,
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("upload.getFile")) {
		const auto location = params.value(QStringLiteral("location")).toObject();
		const auto id = SafeJsonInteger(location.value(QStringLiteral("id")));
		bool hashValid = false;
		const auto accessHash = location.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto encodedReference = location.value(QStringLiteral("file_reference"));
		const auto thumbSize = location.value(QStringLiteral("thumb_size"));
		const auto offset = SafeJsonInteger(params.value(QStringLiteral("offset")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		if (location.value(QStringLiteral("kind")).toString() != QStringLiteral("document")
			|| !id || *id <= 0 || !hashValid || !encodedReference.isString()
			|| !thumbSize.isString() || !offset || *offset < 0 || *offset > INT_MAX
			|| !limit || *limit < 4096 || *limit > 1024 * 1024
			|| *offset % 1024 || *limit % 1024) {
			complete({}, QStringLiteral("FILE_PARAMS_INVALID"));
			return;
		}
		const auto encoded = encodedReference.toString().toLatin1();
		const auto fileReference = QByteArray::fromBase64(encoded);
		if (fileReference.toBase64() != encoded) {
			complete({}, QStringLiteral("FILE_REFERENCE_INVALID"));
			return;
		}
		session->api().request(MTPupload_GetFile(
			MTP_flags(MTPupload_GetFile::Flag()),
			MTP_inputDocumentFileLocation(MTP_long(*id), MTP_long(accessHash),
				MTP_bytes(fileReference), MTP_string(thumbSize.toString())),
			MTP_long(*offset),
			MTP_int(int(*limit))
		)).done([complete](const MTPupload_File &result) {
			result.match([&](const MTPDupload_file &data) {
				complete(QJsonObject{{QStringLiteral("kind"), QStringLiteral("file")},
					{QStringLiteral("bytes"), QJsonObject{
						{QStringLiteral("__bytes__"), QString::fromLatin1(
							data.vbytes().v.toBase64())}}}});
			}, [&](const MTPDupload_fileCdnRedirect &) {
				complete({}, QStringLiteral("FILE_CDN_REDIRECT_UNSUPPORTED"));
			});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.search")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		const auto query = params.value(QStringLiteral("q"));
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (!peerId || *peerId <= 0 || !hashValid || !query.isString()
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SEARCH_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		const auto intParam = [&](const char *name, int fallback = 0) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return std::optional<int>(fallback);
			const auto parsed = SafeJsonInteger(value);
			if (!parsed || *parsed < INT_MIN || *parsed > INT_MAX) {
				return std::optional<int>();
			}
			return std::optional<int>(int(*parsed));
		};
		const auto minDate = intParam("min_date");
		const auto maxDate = intParam("max_date");
		const auto offsetId = intParam("offset_id");
		const auto addOffset = intParam("add_offset");
		const auto limit = intParam("limit", 100);
		const auto maxId = intParam("max_id");
		const auto minId = intParam("min_id");
		const auto filter = PluginMessagesFilter(
			params.value(QStringLiteral("filter")));
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		if (!minDate || !maxDate || !offsetId || !addOffset || !limit
			|| !maxId || !minId || *limit < 1 || *limit > 100
			|| !filter || !requestHashValid) {
			complete({}, QStringLiteral("SEARCH_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_Search(
			MTP_flags(0),
			peerInput,
			MTP_string(query.toString()),
			MTP_inputPeerEmpty(), // from_id
			MTP_inputPeerEmpty(), // saved_peer_id
			MTP_vector<MTPReaction>(), // saved_reaction
			MTP_int(0), // top_msg_id
			*filter,
			MTP_int(*minDate),
			MTP_int(*maxDate),
			MTP_int(*offsetId),
			MTP_int(*addOffset),
			MTP_int(*limit),
			MTP_int(*maxId),
			MTP_int(*minId),
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.searchGlobal")) {
		const auto query = params.value(QStringLiteral("q"));
		const auto filter = PluginMessagesFilter(
			params.value(QStringLiteral("filter")));
		const auto broadcastsOnly = params.value(QStringLiteral("broadcasts_only"));
		const auto groupsOnly = params.value(QStringLiteral("groups_only"));
		const auto usersOnly = params.value(QStringLiteral("users_only"));
		const auto folderValue = params.value(QStringLiteral("folder_id"));
		const auto communityValue = params.value(QStringLiteral("community"));
		const auto minDate = SafeJsonInteger(params.value(QStringLiteral("min_date")));
		const auto maxDate = SafeJsonInteger(params.value(QStringLiteral("max_date")));
		const auto offsetRate = SafeJsonInteger(params.value(QStringLiteral("offset_rate")));
		const auto offsetId = SafeJsonInteger(params.value(QStringLiteral("offset_id")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		const auto offsetPeerValue = params.value(QStringLiteral("offset_peer"));
		const auto offsetPeer = offsetPeerValue.toObject();
		const auto offsetKind = offsetPeer.value(QStringLiteral("kind")).toString();
		const auto offsetPeerId = SafeJsonInteger(offsetPeer.value(QStringLiteral("id")));
		bool offsetHashValid = false;
		const auto offsetHash = offsetPeer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&offsetHashValid);
		const auto folderId = folderValue.isNull()
			? std::optional<qint64>(0)
			: SafeJsonInteger(folderValue);
		auto community = MTP_inputChannelEmpty();
		if (communityValue.isObject()) {
			const auto communityObject = communityValue.toObject();
			const auto communityId = SafeJsonInteger(
				communityObject.value(QStringLiteral("channel_id")));
			bool communityHashValid = false;
			const auto communityHash = communityObject.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&communityHashValid);
			if (!communityId || *communityId <= 0 || !communityHashValid) {
				complete({}, QStringLiteral("SEARCH_GLOBAL_PARAMS_INVALID"));
				return;
			}
			community = MTP_inputChannel(MTP_long(*communityId),
				MTP_long(communityHash));
		} else if (!communityValue.isNull()) {
			complete({}, QStringLiteral("SEARCH_GLOBAL_PARAMS_INVALID"));
			return;
		}
		if (!query.isString() || !filter || !broadcastsOnly.isBool()
			|| !groupsOnly.isBool() || !usersOnly.isBool()
			|| !folderId || *folderId < 0 || *folderId > INT_MAX
			|| !minDate || *minDate < INT_MIN || *minDate > INT_MAX
			|| !maxDate || *maxDate < INT_MIN || *maxDate > INT_MAX
			|| !offsetRate || *offsetRate < INT_MIN || *offsetRate > INT_MAX
			|| !offsetId || *offsetId < 0 || *offsetId > INT_MAX
			|| !limit || *limit < 1 || *limit > 100
			|| (offsetKind != QStringLiteral("empty")
				&& (!offsetPeerId || *offsetPeerId <= 0 || !offsetHashValid
					|| (offsetKind != QStringLiteral("user")
						&& offsetKind != QStringLiteral("chat")
						&& offsetKind != QStringLiteral("channel"))))) {
			complete({}, QStringLiteral("SEARCH_GLOBAL_PARAMS_INVALID"));
			return;
		}
		const auto offsetInputPeer = (offsetKind == QStringLiteral("empty"))
			? MTPInputPeer(MTP_inputPeerEmpty())
			: (offsetKind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*offsetPeerId), MTP_long(offsetHash)))
			: (offsetKind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*offsetPeerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*offsetPeerId), MTP_long(offsetHash)));
		using Flag = MTPmessages_SearchGlobal::Flag;
		const auto flags = (folderValue.isNull() ? Flag(0) : Flag::f_folder_id)
			| (communityValue.isObject() ? Flag::f_community : Flag(0))
			| (broadcastsOnly.toBool() ? Flag::f_broadcasts_only : Flag(0))
			| (groupsOnly.toBool() ? Flag::f_groups_only : Flag(0))
			| (usersOnly.toBool() ? Flag::f_users_only : Flag(0));
		session->api().request(MTPmessages_SearchGlobal(
			MTP_flags(flags), MTP_int(int(*folderId)), community,
			MTP_string(query.toString()),
			*filter, MTP_int(int(*minDate)), MTP_int(int(*maxDate)),
			MTP_int(int(*offsetRate)), offsetInputPeer,
			MTP_int(int(*offsetId)), MTP_int(int(*limit))
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getSearchCounters")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool peerHashValid = false;
		const auto peerHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&peerHashValid);
		const auto savedPeerValue = params.value(QStringLiteral("saved_peer_id"));
		const auto topMsgId = SafeJsonInteger(params.value(QStringLiteral("top_msg_id")));
		const auto filtersValue = params.value(QStringLiteral("filters"));
		if (!peerId || *peerId <= 0 || !peerHashValid || !topMsgId
			|| *topMsgId < 0 || *topMsgId > INT_MAX || !filtersValue.isArray()
			|| filtersValue.toArray().isEmpty() || filtersValue.toArray().size() > 64
			|| (!savedPeerValue.isNull() && !savedPeerValue.isObject())
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SEARCH_COUNTERS_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(peerHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(peerHash)));
		auto savedPeerInput = MTPInputPeer(MTP_inputPeerEmpty());
		if (savedPeerValue.isObject()) {
			const auto savedPeer = savedPeerValue.toObject();
			const auto savedPeerId = SafeJsonInteger(savedPeer.value(QStringLiteral("id")));
			const auto savedKind = savedPeer.value(QStringLiteral("kind")).toString();
			bool savedHashValid = false;
			const auto savedHash = savedPeer.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&savedHashValid);
			if (!savedPeerId || *savedPeerId <= 0 || !savedHashValid
				|| (savedKind != QStringLiteral("user")
					&& savedKind != QStringLiteral("chat")
					&& savedKind != QStringLiteral("channel"))) {
				complete({}, QStringLiteral("SEARCH_COUNTERS_PARAMS_INVALID"));
				return;
			}
			savedPeerInput = (savedKind == QStringLiteral("user"))
				? MTPInputPeer(MTP_inputPeerUser(MTP_long(*savedPeerId), MTP_long(savedHash)))
				: (savedKind == QStringLiteral("chat"))
				? MTPInputPeer(MTP_inputPeerChat(MTP_long(*savedPeerId)))
				: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*savedPeerId), MTP_long(savedHash)));
		}
		auto filters = QList<MTPMessagesFilter>();
		for (const auto &value : filtersValue.toArray()) {
			const auto filter = PluginMessagesFilter(value);
			if (!filter) {
				complete({}, QStringLiteral("SEARCH_COUNTERS_FILTER_INVALID"));
				return;
			}
			filters.push_back(*filter);
		}
		using Flag = MTPmessages_GetSearchCounters::Flag;
		const auto flags = (savedPeerValue.isObject() ? Flag::f_saved_peer_id : Flag(0))
			| (*topMsgId ? Flag::f_top_msg_id : Flag(0));
		session->api().request(MTPmessages_GetSearchCounters(
			MTP_flags(flags), peerInput, savedPeerInput,
			MTP_int(int(*topMsgId)), MTP_vector<MTPMessagesFilter>(std::move(filters))
		)).done([complete](const MTPVector<MTPmessages_SearchCounter> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getWebPagePreview")) {
		const auto message = params.value(QStringLiteral("message"));
		const auto entitiesValue = params.value(QStringLiteral("entities"));
		if (!message.isString() || message.toString().isEmpty()
			|| !entitiesValue.isArray()) {
			complete({}, QStringLiteral("WEB_PAGE_PREVIEW_PARAMS_INVALID"));
			return;
		}
		auto entities = QVector<MTPMessageEntity>();
		for (const auto &entityValue : entitiesValue.toArray()) {
			const auto entity = entityValue.toObject();
			const auto offset = SafeJsonInteger(entity.value(QStringLiteral("offset")));
			const auto length = SafeJsonInteger(entity.value(QStringLiteral("length")));
			const auto type = entity.value(QStringLiteral("type")).toString();
			if (!offset || !length || *offset < 0 || *length <= 0
				|| *offset > message.toString().size()
				|| *length > message.toString().size() - *offset) {
				complete({}, QStringLiteral("WEB_PAGE_PREVIEW_ENTITIES_INVALID"));
				return;
			}
			const auto off = MTP_int(int(*offset));
			const auto len = MTP_int(int(*length));
			if (type == QStringLiteral("bold")) entities.push_back(MTP_messageEntityBold(off, len));
			else if (type == QStringLiteral("italic")) entities.push_back(MTP_messageEntityItalic(off, len));
			else if (type == QStringLiteral("underline")) entities.push_back(MTP_messageEntityUnderline(off, len));
			else if (type == QStringLiteral("strike")) entities.push_back(MTP_messageEntityStrike(off, len));
			else if (type == QStringLiteral("code")) entities.push_back(MTP_messageEntityCode(off, len));
			else if (type == QStringLiteral("spoiler")) entities.push_back(MTP_messageEntitySpoiler(off, len));
			else if (type == QStringLiteral("url")) entities.push_back(MTP_messageEntityUrl(off, len));
			else if (type == QStringLiteral("email")) entities.push_back(MTP_messageEntityEmail(off, len));
			else if (type == QStringLiteral("mention")) entities.push_back(MTP_messageEntityMention(off, len));
			else if (type == QStringLiteral("hashtag")) entities.push_back(MTP_messageEntityHashtag(off, len));
			else if (type == QStringLiteral("bot_command")) entities.push_back(MTP_messageEntityBotCommand(off, len));
			else if (type == QStringLiteral("phone")) entities.push_back(MTP_messageEntityPhone(off, len));
			else if (type == QStringLiteral("cashtag")) entities.push_back(MTP_messageEntityCashtag(off, len));
			else if (type == QStringLiteral("text_link")) {
				const auto url = entity.value(QStringLiteral("url"));
				if (!url.isString() || url.toString().isEmpty()) {
					complete({}, QStringLiteral("WEB_PAGE_PREVIEW_ENTITIES_INVALID"));
					return;
				}
				entities.push_back(MTP_messageEntityTextUrl(off, len, MTP_string(url.toString())));
			} else if (type == QStringLiteral("custom_emoji")) {
				const auto id = SafeJsonInteger(entity.value(QStringLiteral("document_id")));
				if (!id || *id <= 0) {
					complete({}, QStringLiteral("WEB_PAGE_PREVIEW_ENTITIES_INVALID"));
					return;
				}
				entities.push_back(MTP_messageEntityCustomEmoji(off, len, MTP_long(*id)));
			} else {
				complete({}, QStringLiteral("WEB_PAGE_PREVIEW_ENTITIES_INVALID"));
				return;
			}
		}
		using Flag = MTPmessages_getWebPagePreview::Flag;
		const auto flags = entities.isEmpty() ? MTPmessages_getWebPagePreview::Flags()
			: MTPmessages_getWebPagePreview::Flags(Flag::f_entities);
		session->api().request(MTPmessages_GetWebPagePreview(
			MTP_flags(flags), MTP_string(message.toString()),
			MTP_vector<MTPMessageEntity>(std::move(entities))
		)).done([complete](const MTPmessages_WebPagePreview &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getBotCallbackAnswer")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		const auto game = params.value(QStringLiteral("game"));
		const auto dataValue = params.value(QStringLiteral("data"));
		if (!peerId || *peerId <= 0 || !hashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !game.isBool()
			|| (!dataValue.isNull() && !dataValue.isString())
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("BOT_CALLBACK_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		auto data = QByteArray();
		if (dataValue.isString()) {
			const auto encoded = dataValue.toString().toLatin1();
			data = QByteArray::fromBase64(encoded);
			if (data.isEmpty() || data.size() > 4096 || data.toBase64() != encoded) {
				complete({}, QStringLiteral("BOT_CALLBACK_DATA_INVALID"));
				return;
			}
		}
		using Flag = MTPmessages_getBotCallbackAnswer::Flag;
		const auto flags = (game.toBool() ? Flag::f_game : Flag(0))
			| (dataValue.isString() ? Flag::f_data : Flag(0));
		session->api().request(MTPmessages_GetBotCallbackAnswer(
			MTP_flags(flags), peerInput, MTP_int(int(*messageId)),
			dataValue.isString() ? MTP_bytes(data) : MTPbytes(),
			MTPInputCheckPasswordSRP()
		)).done([complete](const MTPmessages_BotCallbackAnswer &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getDialogUnreadMarks")) {
		using UnreadMarksFlag = MTPmessages_GetDialogUnreadMarks::Flag;
		auto flags = MTPmessages_GetDialogUnreadMarks::Flags(0);
		auto parentPeer = MTPInputPeer();
		const auto parentValue = params.value(QStringLiteral("parent_peer"));
		if (!parentValue.isUndefined()) {
			const auto parsed = parseSendPeer(parentValue.toObject());
			if (!parentValue.isObject() || !parsed) {
				complete({}, QStringLiteral("GET_DIALOG_UNREAD_MARKS_PEER_INVALID"));
				return;
			}
			flags |= UnreadMarksFlag::f_parent_peer;
			parentPeer = *parsed;
		}
		session->api().request(MTPmessages_GetDialogUnreadMarks(
			MTP_flags(flags), parentPeer
		)).done([complete](const MTPVector<MTPDialogPeer> &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getForumTopics")
		|| method == QStringLiteral("messages.getForumTopicsByID")) {
		const auto peerValue = params.value(QStringLiteral("peer"));
		const auto peer = peerValue.toObject();
		const auto inputPeer = parseSendPeer(peer);
		if (!peerValue.isObject() || !inputPeer) {
			complete({}, QStringLiteral("GET_FORUM_TOPICS_PEER_INVALID"));
			return;
		}
		if (method == QStringLiteral("messages.getForumTopics")) {
			using TopicsFlag = MTPmessages_GetForumTopics::Flag;
			auto flags = MTPmessages_GetForumTopics::Flags(0);
			auto query = MTPstring();
			const auto queryValue = params.value(QStringLiteral("q"));
			if (!queryValue.isUndefined()) {
				if (!queryValue.isString() || queryValue.toString().size() > 255) {
					complete({}, QStringLiteral("GET_FORUM_TOPICS_QUERY_INVALID"));
					return;
				}
				flags |= TopicsFlag::f_q;
				query = MTP_string(queryValue.toString());
			}
			auto iconEmojiId = MTPlong();
			const auto iconValue = params.value(QStringLiteral("icon_emoji_id"));
			if (!iconValue.isUndefined()) {
				if (!iconValue.isString()) {
					complete({}, QStringLiteral("GET_FORUM_TOPICS_ICON_INVALID"));
					return;
				}
				bool valid = false;
				const auto value = iconValue.toString().toLongLong(&valid);
				if (!valid) {
					complete({}, QStringLiteral("GET_FORUM_TOPICS_ICON_INVALID"));
					return;
				}
				flags |= TopicsFlag::f_icon_emoji_id;
				iconEmojiId = MTP_long(value);
			}
			auto closed = MTPBool();
			const auto closedValue = params.value(QStringLiteral("closed"));
			if (!closedValue.isUndefined()) {
				if (!closedValue.isBool()) {
					complete({}, QStringLiteral("GET_FORUM_TOPICS_CLOSED_INVALID"));
					return;
				}
				flags |= TopicsFlag::f_closed;
				closed = MTP_bool(closedValue.toBool());
			}
			const auto offsetDate = SafeJsonInteger(
				params.value(QStringLiteral("offset_date")));
			const auto offsetId = SafeJsonInteger(
				params.value(QStringLiteral("offset_id")));
			const auto offsetTopic = SafeJsonInteger(
				params.value(QStringLiteral("offset_topic")));
			const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
			if (!offsetDate || *offsetDate < 0 || *offsetDate > INT_MAX
				|| !offsetId || *offsetId < 0 || *offsetId > INT_MAX
				|| !offsetTopic || *offsetTopic < 0 || *offsetTopic > INT_MAX
				|| !limit || *limit <= 0 || *limit > 100) {
				complete({}, QStringLiteral("GET_FORUM_TOPICS_PAGINATION_INVALID"));
				return;
			}
			session->api().request(MTPmessages_GetForumTopics(
				MTP_flags(flags), *inputPeer, query, iconEmojiId, closed,
				MTP_int(int(*offsetDate)), MTP_int(int(*offsetId)),
				MTP_int(int(*offsetTopic)), MTP_int(int(*limit))
			)).done([complete](const MTPmessages_ForumTopics &result) {
				mtpBuffer serialized;
				result.write(serialized);
				if (serialized.isEmpty()) {
					complete({}, QStringLiteral("EMPTY_RESPONSE"));
					return;
				}
				const auto *from = serialized.constData();
				complete(QJsonObject{{QStringLiteral("__tl_dump__"),
					MTP::details::DumpToText(from, from + serialized.size())}});
			}).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		} else {
			const auto values = params.value(QStringLiteral("topics")).toArray();
			if (values.isEmpty() || values.size() > 100) {
				complete({}, QStringLiteral("GET_FORUM_TOPICS_IDS_INVALID"));
				return;
			}
			auto ids = QVector<MTPint>();
			ids.reserve(values.size());
			for (const auto &value : values) {
				const auto id = SafeJsonInteger(value);
				if (!id || *id <= 0 || *id > INT_MAX) {
					complete({}, QStringLiteral("GET_FORUM_TOPICS_IDS_INVALID"));
					return;
				}
				ids.push_back(MTP_int(int(*id)));
			}
			session->api().request(MTPmessages_GetForumTopicsByID(
				*inputPeer, MTP_vector<MTPint>(std::move(ids))
			)).done([complete](const MTPmessages_ForumTopics &result) {
				mtpBuffer serialized;
				result.write(serialized);
				if (serialized.isEmpty()) {
					complete({}, QStringLiteral("EMPTY_RESPONSE"));
					return;
				}
				const auto *from = serialized.constData();
				complete(QJsonObject{{QStringLiteral("__tl_dump__"),
					MTP::details::DumpToText(from, from + serialized.size())}});
			}).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		}
	} else if (method == QStringLiteral("messages.getOnlines")) {
		const auto peerValue = params.value(QStringLiteral("peer"));
		const auto peer = peerValue.toObject();
		const auto inputPeer = parseSendPeer(peer);
		if (!peerValue.isObject() || !inputPeer) {
			complete({}, QStringLiteral("GET_ONLINES_PEER_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetOnlines(*inputPeer))
		.done([complete](const MTPChatOnlines &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getBotApp")) {
		const auto app = params.value(QStringLiteral("app")).toObject();
		const auto kind = app.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		if (!hashValid) {
			complete({}, QStringLiteral("GET_BOT_APP_HASH_INVALID"));
			return;
		}
		auto inputApp = MTPInputBotApp();
		if (kind == QStringLiteral("id")) {
			const auto id = SafeJsonInteger(app.value(QStringLiteral("id")));
			bool accessHashValid = false;
			const auto accessHash = app.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&accessHashValid);
			if (!id || *id <= 0 || !accessHashValid) {
				complete({}, QStringLiteral("GET_BOT_APP_ID_INVALID"));
				return;
			}
			inputApp = MTP_inputBotAppID(MTP_long(*id), MTP_long(accessHash));
		} else if (kind == QStringLiteral("short_name")) {
			const auto botId = SafeJsonInteger(app.value(QStringLiteral("bot_id")));
			bool botHashValid = false;
			const auto botHash = app.value(QStringLiteral("bot_access_hash"))
				.toString().toLongLong(&botHashValid);
			const auto shortName = app.value(QStringLiteral("short_name"));
			if (!botId || *botId <= 0 || !botHashValid
				|| !shortName.isString() || shortName.toString().isEmpty()
				|| shortName.toString().size() > 64) {
				complete({}, QStringLiteral("GET_BOT_APP_SHORT_NAME_INVALID"));
				return;
			}
			inputApp = MTP_inputBotAppShortName(
				MTP_inputUser(MTP_long(*botId), MTP_long(botHash)),
				MTP_string(shortName.toString()));
		} else {
			complete({}, QStringLiteral("GET_BOT_APP_KIND_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetBotApp(
			inputApp, MTP_long(hash)
		)).done([complete](const MTPmessages_BotApp &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getDiscussionMessage")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("msg_id")));
		if (!peerId || *peerId <= 0 || !hashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("DISCUSSION_MESSAGE_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		session->api().request(MTPmessages_GetDiscussionMessage(
			peerInput, MTP_int(int(*messageId))
		)).done([complete](const MTPmessages_DiscussionMessage &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getReplies")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (!peerId || *peerId <= 0 || !hashValid
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("PEER_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		const auto intParam = [&](const char *name, int fallback = 0) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return std::optional<int>(fallback);
			const auto parsed = SafeJsonInteger(value);
			if (!parsed || *parsed < INT_MIN || *parsed > INT_MAX) {
				return std::optional<int>();
			}
			return std::optional<int>(int(*parsed));
		};
		const auto rootId = intParam("msg_id");
		const auto offsetId = intParam("offset_id");
		const auto offsetDate = intParam("offset_date");
		const auto addOffset = intParam("add_offset");
		const auto limit = intParam("limit", 100);
		const auto maxId = intParam("max_id");
		const auto minId = intParam("min_id");
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		if (!rootId || *rootId <= 0 || !offsetId || !offsetDate || !addOffset
			|| !limit || !maxId || !minId || *limit < 1 || *limit > 100
			|| !requestHashValid) {
			complete({}, QStringLiteral("REPLIES_PARAMS_INVALID"));
			return;
		}
		session->api().request(MTPmessages_GetReplies(
			peerInput,
			MTP_int(*rootId),
			MTP_int(*offsetId),
			MTP_int(*offsetDate),
			MTP_int(*addOffset),
			MTP_int(*limit),
			MTP_int(*maxId),
			MTP_int(*minId),
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Messages &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getDialogs")) {
		const auto peer = params.value(QStringLiteral("offset_peer")).toObject();
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		auto offsetPeer = MTP_inputPeerEmpty();
		if (kind == QStringLiteral("user") && peerId && *peerId > 0 && hashValid) {
			offsetPeer = MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash));
		} else if (kind == QStringLiteral("chat") && peerId && *peerId > 0) {
			offsetPeer = MTP_inputPeerChat(MTP_long(*peerId));
		} else if (kind == QStringLiteral("channel") && peerId && *peerId > 0 && hashValid) {
			offsetPeer = MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash));
		} else if (kind != QStringLiteral("empty")) {
			complete({}, QStringLiteral("OFFSET_PEER_INVALID"));
			return;
		}
		const auto intParam = [&](const char *name, int fallback = 0) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return std::optional<int>(fallback);
			const auto parsed = SafeJsonInteger(value);
			if (!parsed || *parsed < INT_MIN || *parsed > INT_MAX) {
				return std::optional<int>();
			}
			return std::optional<int>(int(*parsed));
		};
		const auto folderId = intParam("folder_id");
		const auto offsetDate = intParam("offset_date");
		const auto offsetId = intParam("offset_id");
		const auto limit = intParam("limit", 100);
		bool requestHashValid = false;
		const auto requestHash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&requestHashValid);
		if (!folderId || !offsetDate || !offsetId || !limit
			|| *folderId < 0 || *limit < 1 || *limit > 100
			|| !requestHashValid) {
			complete({}, QStringLiteral("DIALOGS_PARAMS_INVALID"));
			return;
		}
		using Flag = MTPmessages_GetDialogs::Flag;
		session->api().request(MTPmessages_GetDialogs(
			MTP_flags(Flag::f_folder_id),
			MTP_int(*folderId),
			MTP_int(*offsetDate),
			MTP_int(*offsetId),
			offsetPeer,
			MTP_int(*limit),
			MTP_long(requestHash)
		)).done([complete](const MTPmessages_Dialogs &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getSavedDialogs")) {
		const auto peer = params.value(QStringLiteral("offset_peer")).toObject();
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		auto offsetPeer = MTP_inputPeerEmpty();
		if (kind == QStringLiteral("user") && peerId && *peerId > 0) {
			bool hashValid = false;
			const auto accessHash = peer.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (!hashValid) {
				complete({}, QStringLiteral("SAVED_DIALOGS_OFFSET_PEER_INVALID"));
				return;
			}
			offsetPeer = MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash));
		} else if (kind == QStringLiteral("chat") && peerId && *peerId > 0) {
			offsetPeer = MTP_inputPeerChat(MTP_long(*peerId));
		} else if (kind == QStringLiteral("channel") && peerId && *peerId > 0) {
			bool hashValid = false;
			const auto accessHash = peer.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (!hashValid) {
				complete({}, QStringLiteral("SAVED_DIALOGS_OFFSET_PEER_INVALID"));
				return;
			}
			offsetPeer = MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash));
		} else if (kind != QStringLiteral("empty")) {
			complete({}, QStringLiteral("SAVED_DIALOGS_OFFSET_PEER_INVALID"));
			return;
		}
		const auto intParam = [&](const char *name, int fallback = 0) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return std::optional<int>(fallback);
			const auto parsed = SafeJsonInteger(value);
			if (!parsed || *parsed < INT_MIN || *parsed > INT_MAX) {
				return std::optional<int>();
			}
			return std::optional<int>(int(*parsed));
		};
		const auto offsetDate = intParam("offset_date");
		const auto offsetId = intParam("offset_id");
		const auto limit = intParam("limit", 100);
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		const auto excludePinnedValue = params.value(QStringLiteral("exclude_pinned"));
		if (!offsetDate || !offsetId || !limit || *limit < 1 || *limit > 100
			|| !hashValid || (!excludePinnedValue.isUndefined()
				&& !excludePinnedValue.isBool())) {
			complete({}, QStringLiteral("SAVED_DIALOGS_PARAMS_INVALID"));
			return;
		}
		using Flag = MTPmessages_GetSavedDialogs::Flag;
		auto flags = MTPmessages_GetSavedDialogs::Flags(0);
		if (excludePinnedValue.toBool()) {
			flags |= Flag::f_exclude_pinned;
		}
		auto parentPeer = MTPInputPeer();
		const auto parentValue = params.value(QStringLiteral("parent_peer"));
		if (!parentValue.isUndefined()) {
			const auto parsed = parentValue.isObject()
				? parseSendPeer(parentValue.toObject())
				: std::optional<MTPInputPeer>();
			if (!parsed) {
				complete({}, QStringLiteral("SAVED_DIALOGS_PARENT_PEER_INVALID"));
				return;
			}
			flags |= Flag::f_parent_peer;
			parentPeer = *parsed;
		}
		session->api().request(MTPmessages_GetSavedDialogs(
			MTP_flags(flags),
			parentPeer,
			MTP_int(*offsetDate),
			MTP_int(*offsetId),
			offsetPeer,
			MTP_int(*limit),
			MTP_long(hash)
		)).done([complete](const MTPmessages_SavedDialogs &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.getPeerDialogs")) {
		const auto values = params.value(QStringLiteral("peers")).toArray();
		if (values.isEmpty() || values.size() > 100) {
			complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
			return;
		}
		auto peers = QVector<MTPInputDialogPeer>();
		peers.reserve(values.size());
		for (const auto &value : values) {
			const auto dialogPeer = value.toObject();
			const auto kind = dialogPeer.value(QStringLiteral("kind")).toString();
			if (kind == QStringLiteral("folder")) {
				const auto folderId = SafeJsonInteger(
					dialogPeer.value(QStringLiteral("folder_id")));
				if (!folderId || *folderId < 0 || *folderId > INT_MAX) {
					complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
					return;
				}
				peers.push_back(MTP_inputDialogPeerFolder(MTP_int(int(*folderId))));
			} else if (kind == QStringLiteral("community")) {
				const auto community = dialogPeer;
				const auto channelId = SafeJsonInteger(
					community.value(QStringLiteral("channel_id")));
				bool hashValid = false;
				const auto accessHash = community.value(QStringLiteral("access_hash"))
					.toString().toLongLong(&hashValid);
				if (!channelId || *channelId <= 0 || !hashValid) {
					complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
					return;
				}
				peers.push_back(MTP_inputDialogPeerCommunity(
					MTP_inputChannel(MTP_long(*channelId), MTP_long(accessHash))));
			} else if (kind == QStringLiteral("peer")) {
				const auto peer = dialogPeer.value(QStringLiteral("peer")).toObject();
				const auto peerKind = peer.value(QStringLiteral("kind")).toString();
				if (peerKind == QStringLiteral("self")) {
					peers.push_back(MTP_inputDialogPeer(MTP_inputPeerSelf()));
					continue;
				}
				const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
				bool hashValid = false;
				const auto accessHash = peer.value(QStringLiteral("access_hash"))
					.toString().toLongLong(&hashValid);
				if (!peerId || *peerId <= 0
					|| (peerKind != QStringLiteral("chat") && !hashValid)
					|| (peerKind != QStringLiteral("user")
						&& peerKind != QStringLiteral("chat")
						&& peerKind != QStringLiteral("channel"))) {
					complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
					return;
				}
				if (peerKind == QStringLiteral("user")) {
					peers.push_back(MTP_inputDialogPeer(MTP_inputPeerUser(
						MTP_long(*peerId), MTP_long(accessHash))));
				} else if (peerKind == QStringLiteral("chat")) {
					peers.push_back(MTP_inputDialogPeer(
						MTP_inputPeerChat(MTP_long(*peerId))));
				} else {
					peers.push_back(MTP_inputDialogPeer(MTP_inputPeerChannel(
						MTP_long(*peerId), MTP_long(accessHash))));
				}
		} else {
			complete({}, QStringLiteral("PEER_DIALOGS_PARAMS_INVALID"));
			return;
		}
		}
		session->api().request(MTPmessages_GetPeerDialogs(
			MTP_vector(std::move(peers))
		)).done([complete](const MTPmessages_PeerDialogs &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.sendMessage")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		const auto message = params.value(QStringLiteral("message"));
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		bool randomIdValid = false;
		const auto randomId = params.value(QStringLiteral("random_id"))
			.toString().toLongLong(&randomIdValid);
		if (!peerId || *peerId <= 0 || !hashValid || !message.isString()
			|| (message.toString().isEmpty()
				&& params.value(QStringLiteral("rich_message")).isUndefined())
			|| !randomIdValid || !randomId
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SEND_MESSAGE_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		auto replyTo = MTPInputReplyTo();
		auto sendFlags = MTPmessages_sendMessage::Flags();
		const auto setSendFlag = [&](const char *name,
				MTPmessages_sendMessage::Flag flag) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return true;
			if (!value.isBool()) return false;
			if (value.toBool()) sendFlags |= flag;
			return true;
		};
		using SendFlag = MTPmessages_sendMessage::Flag;
		if (!setSendFlag("no_webpage", SendFlag::f_no_webpage)
			|| !setSendFlag("silent", SendFlag::f_silent)
			|| !setSendFlag("background", SendFlag::f_background)
			|| !setSendFlag("clear_draft", SendFlag::f_clear_draft)
			|| !setSendFlag("noforwards", SendFlag::f_noforwards)
			|| !setSendFlag("update_stickersets_order", SendFlag::f_update_stickersets_order)
			|| !setSendFlag("invert_media", SendFlag::f_invert_media)
			|| !setSendFlag("allow_paid_floodskip", SendFlag::f_allow_paid_floodskip)) {
			complete({}, QStringLiteral("SEND_MESSAGE_FLAGS_INVALID"));
			return;
		}
		auto sendAs = MTP_inputPeerEmpty();
		const auto sendAsValue = params.value(QStringLiteral("send_as"));
		if (!sendAsValue.isUndefined()) {
			const auto parsed = parseSendPeer(sendAsValue.toObject());
			if (!sendAsValue.isObject() || !parsed) {
				complete({}, QStringLiteral("SEND_MESSAGE_SEND_AS_INVALID"));
				return;
			}
			sendAs = *parsed;
			sendFlags |= SendFlag::f_send_as;
		}
		const auto quickReply = parseQuickReplyShortcut(
			params.value(QStringLiteral("quick_reply_shortcut")));
		const auto effectId = parseSendLong("effect");
		const auto paidStars = parseSendLong("allow_paid_stars");
		const auto scheduleDateValue = params.value(QStringLiteral("schedule_date"));
		const auto scheduleRepeatValue = params.value(QStringLiteral("schedule_repeat_period"));
		const auto scheduleDate = scheduleDateValue.isUndefined()
			? std::optional<qint64>(0) : SafeJsonInteger(scheduleDateValue);
		const auto scheduleRepeat = scheduleRepeatValue.isUndefined()
			? std::optional<qint64>(0) : SafeJsonInteger(scheduleRepeatValue);
		const auto suggestedPost = parseSuggestedPost(
			params.value(QStringLiteral("suggested_post")));
		if (!quickReply || !effectId || !paidStars || !suggestedPost) {
			complete({}, QStringLiteral("SEND_MESSAGE_OPTIONAL_FIELDS_INVALID"));
			return;
		}
		if (!scheduleDate || !scheduleRepeat || *scheduleDate < 0
			|| *scheduleDate > INT_MAX || *scheduleRepeat < 0
			|| *scheduleRepeat > INT_MAX || (*scheduleRepeat && !*scheduleDate)) {
			complete({}, QStringLiteral("SEND_MESSAGE_SCHEDULE_INVALID"));
			return;
		}
		if (*scheduleDate) sendFlags |= SendFlag::f_schedule_date;
		if (*scheduleRepeat) sendFlags |= SendFlag::f_schedule_repeat_period;
		if (!params.value(QStringLiteral("quick_reply_shortcut")).isUndefined()) {
			sendFlags |= SendFlag::f_quick_reply_shortcut;
		}
		if (*effectId) sendFlags |= SendFlag::f_effect;
		if (*paidStars) sendFlags |= SendFlag::f_allow_paid_stars;
		auto textWithTags = TextWithTags();
		textWithTags.text = message.toString();
		const auto entityValues = params.value(QStringLiteral("entities"));
		if (!entityValues.isUndefined() && !entityValues.isArray()) {
			complete({}, QStringLiteral("MESSAGE_ENTITIES_INVALID"));
			return;
		}
		if (!AppendTextEntities(textWithTags, entityValues.toArray())) {
			complete({}, QStringLiteral("MESSAGE_ENTITIES_INVALID"));
			return;
		}
		const auto entities = Api::EntitiesToMTP(session,
			TextUtilities::ConvertTextTagsToEntities(textWithTags.tags),
			Api::ConvertOption::SkipLocal);
		if (!entities.v.isEmpty()) {
			sendFlags |= MTPmessages_sendMessage::Flag::f_entities;
		}
		auto richMessage = MTPInputRichMessage();
		const auto richValue = params.value(QStringLiteral("rich_message"));
		if (!richValue.isUndefined()) {
			const auto rich = richValue.toObject();
			const auto richFormat = rich.value(QStringLiteral("format")).toString();
			const auto richText = rich.value(QStringLiteral("text"));
			const auto richBlocks = rich.value(QStringLiteral("blocks"));
			const auto richPhotos = rich.value(QStringLiteral("photos"));
			const auto richDocuments = rich.value(QStringLiteral("documents"));
			const auto richUsers = rich.value(QStringLiteral("users"));
			const auto rtl = rich.value(QStringLiteral("rtl"));
			const auto noautolink = rich.value(QStringLiteral("noautolink"));
			const auto richFiles = rich.value(QStringLiteral("files"));
			const auto isBlocks = (richFormat == QStringLiteral("blocks"));
			if ((!isBlocks && richFormat != QStringLiteral("html")
					&& richFormat != QStringLiteral("markdown"))
				|| (isBlocks ? !richBlocks.isArray() : !richText.isString())
				|| !rtl.isBool() || !noautolink.isBool()
				|| !richFiles.isArray()
				|| (isBlocks && (!richPhotos.isArray() || !richDocuments.isArray()
					|| !richUsers.isArray()))) {
				complete({}, QStringLiteral("RICH_MESSAGE_PARAMS_INVALID"));
				return;
			}
		auto files = QVector<MTPInputRichFile>();
			for (const auto &fileValue : richFiles.toArray()) {
				const auto file = fileValue.toObject();
				const auto fileKind = file.value(QStringLiteral("kind")).toString();
				const auto placeholder = file.value(QStringLiteral("placeholder"));
				const auto fileId = SafeJsonInteger(file.value(QStringLiteral("id")));
				bool fileHashValid = false;
				const auto fileHash = file.value(QStringLiteral("access_hash"))
					.toString().toLongLong(&fileHashValid);
				const auto referenceValue = file.value(QStringLiteral("file_reference"));
				if ((fileKind != QStringLiteral("photo")
						&& fileKind != QStringLiteral("document"))
					|| !placeholder.isString() || placeholder.toString().isEmpty()
					|| !fileId || *fileId <= 0 || !fileHashValid
					|| !referenceValue.isString()) {
					complete({}, QStringLiteral("RICH_MESSAGE_FILE_INVALID"));
					return;
				}
				const auto reference = QByteArray::fromBase64(
					referenceValue.toString().toLatin1(),
					QByteArray::AbortOnBase64DecodingErrors);
				if (reference.isNull() && !referenceValue.toString().isEmpty()) {
					complete({}, QStringLiteral("RICH_MESSAGE_FILE_INVALID"));
					return;
				}
				if (fileKind == QStringLiteral("photo")) {
					files.push_back(MTP_inputRichFilePhoto(
						MTP_string(placeholder.toString()), MTP_inputPhoto(
							MTP_long(*fileId), MTP_long(fileHash), MTP_bytes(reference))));
				} else {
					files.push_back(MTP_inputRichFileDocument(
						MTP_string(placeholder.toString()), MTP_inputDocument(
							MTP_long(*fileId), MTP_long(fileHash), MTP_bytes(reference))));
				}
			}
			if (isBlocks) {
				if (richBlocks.toArray().size() > 500) {
					complete({}, QStringLiteral("RICH_MESSAGE_BLOCKS_INVALID"));
					return;
				}
				auto blocks = QVector<MTPPageBlock>();
				for (const auto &blockValue : richBlocks.toArray()) {
					if (!blockValue.isObject()) {
						complete({}, QStringLiteral("RICH_MESSAGE_BLOCKS_INVALID"));
						return;
					}
					const auto block = ParsePluginPageBlock(blockValue.toObject());
					if (!block) {
						complete({}, QStringLiteral("RICH_MESSAGE_BLOCKS_INVALID"));
						return;
					}
					blocks.push_back(*block);
				}
				using RichFlag = MTPDinputRichMessage::Flag;
				auto richFlags = MTPDinputRichMessage::Flags();
				auto photos = QVector<MTPInputPhoto>();
				for (const auto &photoValue : richPhotos.toArray()) {
					const auto photo = photoValue.toObject();
					const auto photoId = SafeJsonInteger(photo.value(QStringLiteral("id")));
					bool accessHashValid = false;
					const auto accessHash = photo.value(QStringLiteral("access_hash"))
						.toString().toLongLong(&accessHashValid);
					const auto referenceValue = photo.value(QStringLiteral("file_reference"));
					if (!photoId || *photoId <= 0 || !accessHashValid
						|| !referenceValue.isString()) {
						complete({}, QStringLiteral("RICH_MESSAGE_PHOTO_INVALID"));
						return;
					}
					const auto reference = QByteArray::fromBase64(
						referenceValue.toString().toLatin1(),
						QByteArray::AbortOnBase64DecodingErrors);
					if (reference.isNull() && !referenceValue.toString().isEmpty()) {
						complete({}, QStringLiteral("RICH_MESSAGE_PHOTO_INVALID"));
						return;
					}
					photos.push_back(MTP_inputPhoto(MTP_long(*photoId),
						MTP_long(accessHash), MTP_bytes(reference)));
				}
				auto documents = QVector<MTPInputDocument>();
				for (const auto &documentValue : richDocuments.toArray()) {
					const auto document = documentValue.toObject();
					const auto documentId = SafeJsonInteger(document.value(QStringLiteral("id")));
					bool accessHashValid = false;
					const auto accessHash = document.value(QStringLiteral("access_hash"))
						.toString().toLongLong(&accessHashValid);
					const auto referenceValue = document.value(QStringLiteral("file_reference"));
					if (!documentId || *documentId <= 0 || !accessHashValid
						|| !referenceValue.isString()) {
						complete({}, QStringLiteral("RICH_MESSAGE_DOCUMENT_INVALID"));
						return;
					}
					const auto reference = QByteArray::fromBase64(
						referenceValue.toString().toLatin1(),
						QByteArray::AbortOnBase64DecodingErrors);
					if (reference.isNull() && !referenceValue.toString().isEmpty()) {
						complete({}, QStringLiteral("RICH_MESSAGE_DOCUMENT_INVALID"));
						return;
					}
					documents.push_back(MTP_inputDocument(MTP_long(*documentId),
						MTP_long(accessHash), MTP_bytes(reference)));
				}
				auto users = QVector<MTPInputUser>();
				if (richUsers.toArray().size() > 100) {
					complete({}, QStringLiteral("RICH_MESSAGE_USERS_INVALID"));
					return;
				}
				for (const auto &userValue : richUsers.toArray()) {
					const auto user = userValue.toObject();
					const auto userId = SafeJsonInteger(user.value(QStringLiteral("id")));
					bool accessHashValid = false;
					const auto accessHash = user.value(QStringLiteral("access_hash"))
						.toString().toLongLong(&accessHashValid);
					if (!userId || *userId <= 0 || !accessHashValid) {
						complete({}, QStringLiteral("RICH_MESSAGE_USERS_INVALID"));
						return;
					}
					users.push_back(MTP_inputUser(MTP_long(*userId), MTP_long(accessHash)));
				}
				if (rtl.toBool()) richFlags |= RichFlag::f_rtl;
				if (noautolink.toBool()) richFlags |= RichFlag::f_noautolink;
				if (!photos.isEmpty()) richFlags |= RichFlag::f_photos;
				if (!documents.isEmpty()) richFlags |= RichFlag::f_documents;
				if (!users.isEmpty()) richFlags |= RichFlag::f_users;
				richMessage = MTP_inputRichMessage(MTP_flags(richFlags),
					MTP_vector<MTPPageBlock>(std::move(blocks)),
					MTP_vector<MTPInputPhoto>(std::move(photos)),
					MTP_vector<MTPInputDocument>(std::move(documents)),
					MTP_vector<MTPInputUser>(std::move(users)));
			} else if (richFormat == QStringLiteral("html")) {
				using RichFlag = MTPDinputRichMessageHTML::Flag;
				auto richFlags = MTPDinputRichMessageHTML::Flags();
				if (rtl.toBool()) richFlags |= RichFlag::f_rtl;
				if (noautolink.toBool()) richFlags |= RichFlag::f_noautolink;
				if (!files.isEmpty()) richFlags |= RichFlag::f_files;
				richMessage = MTP_inputRichMessageHTML(MTP_flags(richFlags),
					MTP_string(richText.toString()), MTP_vector<MTPInputRichFile>(files));
			} else {
				using RichFlag = MTPDinputRichMessageMarkdown::Flag;
				auto richFlags = MTPDinputRichMessageMarkdown::Flags();
				if (rtl.toBool()) richFlags |= RichFlag::f_rtl;
				if (noautolink.toBool()) richFlags |= RichFlag::f_noautolink;
				if (!files.isEmpty()) richFlags |= RichFlag::f_files;
				richMessage = MTP_inputRichMessageMarkdown(MTP_flags(richFlags),
					MTP_string(richText.toString()), MTP_vector<MTPInputRichFile>(files));
			}
			sendFlags |= MTPmessages_sendMessage::Flag::f_rich_message;
		}
		const auto markupValue = params.value(QStringLiteral("reply_markup"));
		auto replyMarkup = parseReplyMarkup(markupValue);
		if (!replyMarkup) {
			complete({}, QStringLiteral("REPLY_MARKUP_INVALID"));
			return;
		}
		if (!markupValue.isUndefined()) {
			sendFlags |= MTPmessages_sendMessage::Flag::f_reply_markup;
		}
		const auto replyValue = params.value(QStringLiteral("reply_to_msg_id"));
		if (!replyValue.isUndefined()) {
			const auto replyId = SafeJsonInteger(replyValue);
			const auto topId = SafeJsonInteger(params.value(QStringLiteral("top_msg_id")));
			if (!replyId || *replyId <= 0 || !topId || *topId < 0
				|| *replyId > INT_MAX || *topId > INT_MAX) {
				complete({}, QStringLiteral("REPLY_PARAMS_INVALID"));
				return;
			}
			replyTo = MTP_inputReplyToMessage(
				MTP_flags(0), MTP_int(int(*replyId)), MTP_int(int(*topId)),
				MTPInputPeer(), MTP_string(QString()),
				MTPVector<MTPMessageEntity>(), MTP_int(0), MTPInputPeer(),
				MTP_int(0), MTP_bytes(QByteArray()), MTPVector<MTPRichText>());
			sendFlags |= MTPmessages_sendMessage::Flag::f_reply_to;
		}
		session->api().request(MTPmessages_SendMessage(
			MTP_flags(sendFlags),
			peerInput,
			replyTo,
			MTP_string(message.toString()),
			MTP_long(randomId),
			*replyMarkup,
			entities,
			MTP_int(int(*scheduleDate)), MTP_int(int(*scheduleRepeat)), sendAs,
			*quickReply, MTP_long(*effectId), MTP_long(*paidStars),
			*suggestedPost, richMessage
		)).done([complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.sendInlineBotResult")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		bool randomIdValid = false;
		const auto randomId = params.value(QStringLiteral("random_id"))
			.toString().toLongLong(&randomIdValid);
		bool queryIdValid = false;
		const auto queryId = params.value(QStringLiteral("query_id"))
			.toString().toLongLong(&queryIdValid);
		const auto resultId = params.value(QStringLiteral("id"));
		if (!peerId || *peerId <= 0 || !hashValid || !randomIdValid
			|| !randomId || !queryIdValid || !resultId.isString()
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("SEND_INLINE_BOT_RESULT_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		auto flags = MTPmessages_SendInlineBotResult::Flags(0);
		using SendFlag = MTPmessages_SendInlineBotResult::Flag;
		const auto setFlag = [&](const char *name, SendFlag flag) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return true;
			if (!value.isBool()) return false;
			if (value.toBool()) flags |= flag;
			return true;
		};
		if (!setFlag("silent", SendFlag::f_silent)
			|| !setFlag("background", SendFlag::f_background)
			|| !setFlag("clear_draft", SendFlag::f_clear_draft)
			|| !setFlag("hide_via", SendFlag::f_hide_via)) {
			complete({}, QStringLiteral("SEND_INLINE_BOT_RESULT_FLAGS_INVALID"));
			return;
		}
		auto replyTo = MTPInputReplyTo();
		const auto replyValue = params.value(QStringLiteral("reply_to"));
		if (!replyValue.isUndefined()) {
			if (!replyValue.isObject()) {
				complete({}, QStringLiteral("SEND_INLINE_BOT_RESULT_REPLY_INVALID"));
				return;
			}
			const auto reply = replyValue.toObject();
			const auto replyId = SafeJsonInteger(reply.value(QStringLiteral("message_id")));
			const auto topId = SafeJsonInteger(reply.value(QStringLiteral("top_id")));
			if (!replyId || *replyId <= 0 || *replyId > INT_MAX
				|| !topId || *topId < 0 || *topId > INT_MAX) {
				complete({}, QStringLiteral("SEND_INLINE_BOT_RESULT_REPLY_INVALID"));
				return;
			}
		replyTo = MTP_inputReplyToMessage(MTP_flags(0), MTP_int(int(*replyId)),
				MTP_int(int(*topId)), MTPInputPeer(), MTP_string(QString()),
				MTPVector<MTPMessageEntity>(), MTP_int(0), MTPInputPeer(),
				MTP_int(0), MTP_bytes(QByteArray()), MTPVector<MTPRichText>());
			flags |= SendFlag::f_reply_to;
		}
		const auto sendAsValue = params.value(QStringLiteral("send_as"));
		auto sendAs = MTP_inputPeerEmpty();
		if (!sendAsValue.isUndefined()) {
			const auto parsed = parseSendPeer(sendAsValue.toObject());
			if (!sendAsValue.isObject() || !parsed) {
				complete({}, QStringLiteral("SEND_INLINE_BOT_RESULT_SEND_AS_INVALID"));
				return;
			}
			sendAs = *parsed;
			flags |= SendFlag::f_send_as;
		}
		const auto quickReply = parseQuickReplyShortcut(
			params.value(QStringLiteral("quick_reply_shortcut")));
		const auto paidStars = parseSendLong("allow_paid_stars");
		const auto scheduleValue = params.value(QStringLiteral("schedule_date"));
		const auto scheduleDate = scheduleValue.isUndefined()
			? std::optional<qint64>(0) : SafeJsonInteger(scheduleValue);
		if (!quickReply || !paidStars || !scheduleDate || *scheduleDate < 0
			|| *scheduleDate > INT_MAX) {
			complete({}, QStringLiteral("SEND_INLINE_BOT_RESULT_OPTIONAL_FIELDS_INVALID"));
			return;
		}
		if (!params.value(QStringLiteral("quick_reply_shortcut")).isUndefined()) {
			flags |= SendFlag::f_quick_reply_shortcut;
		}
		if (*paidStars) flags |= SendFlag::f_allow_paid_stars;
		if (*scheduleDate) flags |= SendFlag::f_schedule_date;
		session->api().request(MTPmessages_SendInlineBotResult(
			MTP_flags(flags), peerInput, replyTo, MTP_long(randomId),
			MTP_long(queryId), MTP_string(resultId.toString()),
			MTP_int(int(*scheduleDate)), sendAs, *quickReply, MTP_long(*paidStars)
		)).done([complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.editMessage")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		const auto messageId = SafeJsonInteger(params.value(QStringLiteral("id")));
		const auto message = params.value(QStringLiteral("message"));
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (!peerId || *peerId <= 0 || !hashValid || !messageId
			|| *messageId <= 0 || *messageId > INT_MAX || !message.isString()
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))) {
			complete({}, QStringLiteral("EDIT_MESSAGE_PARAMS_INVALID"));
			return;
		}
		const auto peerInput = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		TextWithTags textWithTags;
		textWithTags.text = message.toString();
		const auto entityValues = params.value(QStringLiteral("entities"));
		if (!entityValues.isArray()
			|| !AppendTextEntities(textWithTags, entityValues.toArray())) {
			complete({}, QStringLiteral("MESSAGE_ENTITIES_INVALID"));
			return;
		}
		const auto entities = Api::EntitiesToMTP(session,
			TextUtilities::ConvertTextTagsToEntities(textWithTags.tags),
			Api::ConvertOption::SkipLocal);
		const auto markupValue = params.value(QStringLiteral("reply_markup"));
		auto replyMarkup = parseReplyMarkup(markupValue);
		if (!replyMarkup) {
			complete({}, QStringLiteral("REPLY_MARKUP_INVALID"));
			return;
		}
		auto flags = MTPmessages_EditMessage::Flags();
		flags |= MTPmessages_EditMessage::Flag::f_message;
		if (!entities.v.isEmpty()) {
			flags |= MTPmessages_EditMessage::Flag::f_entities;
		}
		if (!markupValue.isUndefined()) {
			flags |= MTPmessages_EditMessage::Flag::f_reply_markup;
		}
		session->api().request(MTPmessages_EditMessage(
			MTP_flags(flags), peerInput, MTP_int(int(*messageId)),
			MTP_string(message.toString()), MTPInputMedia(), *replyMarkup,
			entities, MTP_int(0), MTP_int(0), MTPint(), MTPInputRichMessage()
		)).done([complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.sendMedia")
		|| method == QStringLiteral("messages.sendMultiMedia")) {
		const auto parsePeer = [session](const QJsonObject &peer)
			-> std::optional<MTPInputPeer> {
			const auto id = SafeJsonInteger(peer.value(QStringLiteral("id")));
			const auto kind = peer.value(QStringLiteral("kind")).toString();
			if (kind == QStringLiteral("dialog")) {
				if (!id || !*id || *id == std::numeric_limits<qint64>::min()) {
					return std::nullopt;
				}
			const auto magnitude = quint64(*id < 0 ? -*id : *id);
			if (*id > 0) {
				const auto user = peerFromUser(UserId(magnitude));
				const auto loaded = session->data().peerLoaded(user);
				return loaded ? std::optional<MTPInputPeer>(loaded->input()) : std::nullopt;
			}
			const auto chat = session->data().chatLoaded(ChatId(magnitude));
			const auto channel = session->data().channelLoaded(ChannelId(magnitude));
			if (bool(chat) == bool(channel)) return std::nullopt;
			const auto loaded = session->data().peerLoaded(chat
				? peerFromChat(ChatId(magnitude))
				: peerFromChannel(ChannelId(magnitude)));
			return loaded ? std::optional<MTPInputPeer>(loaded->input()) : std::nullopt;
			}
			bool hashValid = false;
			const auto hash = peer.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (!id || *id <= 0) return std::nullopt;
			if (kind == QStringLiteral("user") && hashValid) {
				return MTP_inputPeerUser(MTP_long(*id), MTP_long(hash));
			} else if (kind == QStringLiteral("chat")) {
				return MTP_inputPeerChat(MTP_long(*id));
			} else if (kind == QStringLiteral("channel") && hashValid) {
				return MTP_inputPeerChannel(MTP_long(*id), MTP_long(hash));
			}
			return std::nullopt;
		};
		const auto parseMedia = [session](const QJsonObject &media)
			-> std::optional<MTPInputMedia> {
			const auto kind = media.value(QStringLiteral("kind")).toString();
			if (kind == QStringLiteral("story")) {
				const auto peer = media.value(QStringLiteral("peer")).toObject();
				const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
				const auto peerKind = peer.value(QStringLiteral("kind")).toString();
				const auto storyId = SafeJsonInteger(media.value(QStringLiteral("id")));
				bool hashValid = false;
				const auto hash = peer.value(QStringLiteral("access_hash"))
					.toString().toLongLong(&hashValid);
				if (!peerId || *peerId <= 0 || !storyId || *storyId <= 0
					|| *storyId > INT_MAX) return std::nullopt;
				auto inputPeer = MTPInputPeer();
				if (peerKind == QStringLiteral("user") && hashValid) {
					inputPeer = MTP_inputPeerUser(MTP_long(*peerId), MTP_long(hash));
				} else if (peerKind == QStringLiteral("chat")) {
					inputPeer = MTP_inputPeerChat(MTP_long(*peerId));
				} else if (peerKind == QStringLiteral("channel") && hashValid) {
					inputPeer = MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(hash));
				} else {
					return std::nullopt;
				}
				return MTP_inputMediaStory(inputPeer, MTP_int(int(*storyId)));
			}
			if (kind == QStringLiteral("dice")) {
				const auto emoticon = media.value(QStringLiteral("emoticon"));
				if (!emoticon.isString() || emoticon.toString().isEmpty()) {
					return std::nullopt;
				}
				return MTP_inputMediaDice(MTP_string(emoticon.toString()));
			}
			if (kind == QStringLiteral("stake_dice")) {
				const auto decode = [](const QJsonValue &value)
					-> std::optional<QByteArray> {
					if (!value.isString()) return std::nullopt;
					const auto encoded = value.toString().toLatin1();
					const auto bytes = QByteArray::fromBase64(encoded);
					if (encoded.isEmpty() || bytes.isEmpty()
						|| bytes.toBase64() != encoded) return std::nullopt;
					return bytes;
				};
				const auto gameHash = decode(media.value(QStringLiteral("game_hash")));
				const auto seedValue = media.value(QStringLiteral("client_seed"));
				const auto seed = seedValue.isString()
					? std::optional<QByteArray>(QByteArray::fromBase64(
						seedValue.toString().toLatin1()))
					: std::nullopt;
				bool amountValid = false;
				const auto amount = media.value(QStringLiteral("ton_amount"))
					.toString().toLongLong(&amountValid);
				if (!gameHash || !seed || !amountValid || amount <= 0) {
					return std::nullopt;
				}
				return MTP_inputMediaStakeDice(MTP_bytes(*gameHash),
					MTP_long(amount), MTP_bytes(*seed));
			}
			if (kind == QStringLiteral("contact")) {
				const auto phone = media.value(QStringLiteral("phone_number"));
				const auto first = media.value(QStringLiteral("first_name"));
				const auto last = media.value(QStringLiteral("last_name"));
				const auto vcard = media.value(QStringLiteral("vcard"));
				if (!phone.isString() || !first.isString() || !last.isString()
					|| !vcard.isString()) {
					return std::nullopt;
				}
				return MTP_inputMediaContact(
					MTP_string(phone.toString()),
					MTP_string(first.toString()),
					MTP_string(last.toString()),
					MTP_string(vcard.toString()));
			}
			if (kind == QStringLiteral("webpage")) {
				const auto url = media.value(QStringLiteral("url"));
				const auto large = media.value(QStringLiteral("force_large_media"));
				const auto small = media.value(QStringLiteral("force_small_media"));
				const auto optional = media.value(QStringLiteral("optional"));
				if (!url.isString() || url.toString().isEmpty()
					|| !large.isBool() || !small.isBool() || !optional.isBool()
					|| (large.toBool() && small.toBool())) {
					return std::nullopt;
				}
				auto flags = MTPDinputMediaWebPage::Flags();
				if (large.toBool()) {
					flags |= MTPDinputMediaWebPage::Flag::f_force_large_media;
				}
				if (small.toBool()) {
					flags |= MTPDinputMediaWebPage::Flag::f_force_small_media;
				}
				if (optional.toBool()) {
					flags |= MTPDinputMediaWebPage::Flag::f_optional;
				}
				return MTP_inputMediaWebPage(
					MTP_flags(flags), MTP_string(url.toString()));
			}
			if (kind == QStringLiteral("poll")) {
				const auto pollValue = media.value(QStringLiteral("poll")).toObject();
				const auto idValue = pollValue.value(QStringLiteral("id")).toString();
				const auto hashValue = pollValue.value(QStringLiteral("hash")).toString();
				bool idValid = false, hashValid = false;
				const auto id = idValue.toLongLong(&idValid);
				const auto hash = hashValue.toLongLong(&hashValid);
				const auto flagsValue = pollValue.value(QStringLiteral("flags")).toObject();
				const auto questionValue = pollValue.value(QStringLiteral("question")).toObject();
				const auto answersValue = pollValue.value(QStringLiteral("answers")).toArray();
				const auto closePeriod = SafeJsonInteger(
					pollValue.value(QStringLiteral("close_period")));
				const auto closeDate = SafeJsonInteger(
					pollValue.value(QStringLiteral("close_date")));
				const auto countriesValue = pollValue.value(QStringLiteral("countries_iso2")).toArray();
				if (!idValid || !hashValid || !closePeriod || !closeDate
					|| *closePeriod < 0 || *closePeriod > INT_MAX
					|| *closeDate < 0 || *closeDate > INT_MAX
					|| !questionValue.value(QStringLiteral("text")).isString()
					|| answersValue.size() < 2 || answersValue.size() > 10
					|| countriesValue.size() > 250) {
					return std::nullopt;
				}
				struct PollText {
					QString text;
					MTPVector<MTPMessageEntity> entities;
				};
				const auto makePollText = [session](const QJsonObject &value)
					-> std::optional<PollText> {
					const auto text = value.value(QStringLiteral("text"));
					if (!text.isString()) return std::nullopt;
					auto tagged = TextWithTags();
					tagged.text = text.toString();
					const auto entitiesValue = value.value(QStringLiteral("entities"));
					if (!entitiesValue.isUndefined()
							&& !entitiesValue.isArray()) return std::nullopt;
					if (!AppendTextEntities(tagged, entitiesValue.toArray())) {
						return std::nullopt;
					}
					const auto entities = Api::EntitiesToMTP(session,
						TextUtilities::ConvertTextTagsToEntities(tagged.tags),
						Api::ConvertOption::SkipLocal);
					return PollText{tagged.text, entities};
				};
				const auto question = makePollText(questionValue);
				if (!question || question->text.isEmpty()) return std::nullopt;
				using PollFlag = MTPDpoll::Flag;
				auto pollFlags = MTPDpoll::Flags();
				const auto setPollFlag = [&](const char *name, PollFlag flag) {
					const auto value = flagsValue.value(QLatin1String(name));
					if (!value.isBool()) return false;
					if (value.toBool()) pollFlags |= flag;
					return true;
				};
				if (!setPollFlag("closed", PollFlag::f_closed)
					|| !setPollFlag("public_voters", PollFlag::f_public_voters)
					|| !setPollFlag("multiple_choice", PollFlag::f_multiple_choice)
					|| !setPollFlag("quiz", PollFlag::f_quiz)
					|| !setPollFlag("open_answers", PollFlag::f_open_answers)
					|| !setPollFlag("revoting_disabled", PollFlag::f_revoting_disabled)
					|| !setPollFlag("shuffle_answers", PollFlag::f_shuffle_answers)
					|| !setPollFlag("hide_results_until_close", PollFlag::f_hide_results_until_close)
					|| !setPollFlag("subscribers_only", PollFlag::f_subscribers_only)) {
					return std::nullopt;
				}
				if (*closePeriod) pollFlags |= PollFlag::f_close_period;
				if (*closeDate) pollFlags |= PollFlag::f_close_date;
				auto answers = QVector<MTPPollAnswer>();
				auto seenOptions = QList<QByteArray>();
				for (const auto &answerValue : answersValue) {
					const auto answer = answerValue.toObject();
					const auto optionValue = answer.value(QStringLiteral("option"));
					const auto text = makePollText(answer.value(QStringLiteral("text")).toObject());
					if (!optionValue.isString() || !text || text->text.isEmpty()) {
						return std::nullopt;
					}
					const auto encoded = optionValue.toString().toLatin1();
					const auto option = QByteArray::fromBase64(encoded);
					if (encoded.isEmpty() || option.toBase64() != encoded
						|| option.isEmpty() || seenOptions.contains(option)) {
						return std::nullopt;
					}
					seenOptions.push_back(option);
					answers.push_back(MTP_pollAnswer(MTP_flags(0),
						MTP_textWithEntities(MTP_string(text->text), text->entities),
						MTP_bytes(option), MTPMessageMedia(), MTPPeer(), MTPint()));
				}
				auto countries = QVector<MTPstring>();
				for (const auto &country : countriesValue) {
					if (!country.isString()) return std::nullopt;
					countries.push_back(MTP_string(country.toString()));
				}
				auto poll = MTP_poll(MTP_long(id), MTP_flags(pollFlags),
					MTP_textWithEntities(MTP_string(question->text), question->entities),
					MTP_vector<MTPPollAnswer>(answers),
					MTP_int(int(*closePeriod)), MTP_int(int(*closeDate)),
					MTP_vector<MTPstring>(countries), MTP_long(hash));
				const auto correctValues = media.value(QStringLiteral("correct_answers")).toArray();
				auto correct = QVector<MTPint>();
				auto seenCorrect = QList<int>();
				for (const auto &value : correctValues) {
					const auto index = SafeJsonInteger(value);
					if (!index || *index < 0 || *index >= answers.size()
						|| seenCorrect.contains(int(*index))) return std::nullopt;
					seenCorrect.push_back(int(*index));
					correct.push_back(MTP_int(int(*index)));
				}
				const auto solutionValue = media.value(QStringLiteral("solution"));
				if (!solutionValue.isString()) return std::nullopt;
				const auto solutionEntities = makePollText(QJsonObject{
					{QStringLiteral("text"), solutionValue},
					{QStringLiteral("entities"), media.value(QStringLiteral("solution_entities"))}});
				if (!solutionEntities) return std::nullopt;
				auto inputFlags = MTPDinputMediaPoll::Flags();
				if (!correct.isEmpty()) inputFlags |= MTPDinputMediaPoll::Flag::f_correct_answers;
				if (!solutionValue.toString().isEmpty()
					|| !solutionEntities->entities.v.isEmpty()) {
					inputFlags |= MTPDinputMediaPoll::Flag::f_solution;
				}
				return MTP_inputMediaPoll(MTP_flags(inputFlags), poll,
					MTP_vector<MTPint>(correct), MTPInputMedia(),
					MTP_string(solutionValue.toString()),
					solutionEntities->entities,
					MTPInputMedia());
			}
			if (kind == QStringLiteral("geo")
				|| kind == QStringLiteral("venue")) {
				const auto latitude = media.value(QStringLiteral("latitude"));
				const auto longitude = media.value(QStringLiteral("longitude"));
				if (!latitude.isDouble() || !longitude.isDouble()
						|| !std::isfinite(latitude.toDouble())
						|| !std::isfinite(longitude.toDouble())
						|| latitude.toDouble() < -90. || latitude.toDouble() > 90.
						|| longitude.toDouble() < -180. || longitude.toDouble() > 180.) {
					return std::nullopt;
				}
				auto point = MTP_inputGeoPoint(
					MTP_flags(0),
					MTP_double(latitude.toDouble()),
					MTP_double(longitude.toDouble()), MTPint());
				if (kind == QStringLiteral("geo")) {
					return MTP_inputMediaGeoPoint(point);
				}
				const auto title = media.value(QStringLiteral("title"));
				const auto address = media.value(QStringLiteral("address"));
				const auto provider = media.value(QStringLiteral("provider"));
				const auto venueId = media.value(QStringLiteral("venue_id"));
				const auto venueType = media.value(QStringLiteral("venue_type"));
				if (!title.isString() || !address.isString()
					|| !provider.isString() || !venueId.isString()
					|| !venueType.isString()) {
					return std::nullopt;
				}
				return MTP_inputMediaVenue(point,
					MTP_string(title.toString()),
					MTP_string(address.toString()),
					MTP_string(provider.toString()),
					MTP_string(venueId.toString()),
					MTP_string(venueType.toString()));
			}
			const auto id = SafeJsonInteger(media.value(QStringLiteral("id")));
			bool hashValid = false;
			const auto hash = media.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			const auto reference = media.value(QStringLiteral("file_reference"));
			const auto spoiler = media.value(QStringLiteral("spoiler"));
			if (!id || *id <= 0 || !hashValid || !reference.isString()
				|| !spoiler.isBool()) {
				return std::nullopt;
			}
			const auto encoded = reference.toString().toLatin1();
			const auto decoded = QByteArray::fromBase64(encoded);
			if (decoded.toBase64() != encoded) return std::nullopt;
			if (kind == QStringLiteral("photo")) {
				auto flags = MTPDinputMediaPhoto::Flags();
				if (spoiler.toBool()) {
					flags |= MTPDinputMediaPhoto::Flag::f_spoiler;
				}
				return MTP_inputMediaPhoto(
					MTP_flags(flags),
					MTP_inputPhoto(MTP_long(*id), MTP_long(hash),
						MTP_bytes(decoded)),
					MTPint(),
					MTPInputDocument());
			} else if (kind == QStringLiteral("document")) {
				auto flags = MTPDinputMediaDocument::Flags();
				if (spoiler.toBool()) {
					flags |= MTPDinputMediaDocument::Flag::f_spoiler;
				}
				return MTP_inputMediaDocument(
					MTP_flags(flags),
					MTP_inputDocument(MTP_long(*id), MTP_long(hash),
						MTP_bytes(decoded)),
					MTPInputPhoto(), MTPint(), MTPint(), MTPstring());
			}
			return std::nullopt;
		};
		const auto peer = parsePeer(params.value(QStringLiteral("peer")).toObject());
		const auto replyValue = params.value(QStringLiteral("reply_to"));
		const auto reply = replyValue.toObject();
		const auto replyId = SafeJsonInteger(reply.value(QStringLiteral("message_id")));
		const auto topId = SafeJsonInteger(reply.value(QStringLiteral("top_id")));
		if (!peer || (!replyValue.isUndefined()
				&& (!replyValue.isObject() || !replyId || *replyId <= 0
					|| !topId || *topId < 0 || *topId > INT_MAX))) {
			complete({}, QStringLiteral("MEDIA_REQUEST_PARAMS_INVALID"));
			return;
		}
		auto replyTo = MTPInputReplyTo();
		auto sendFlags = MTPmessages_sendMedia::Flags();
		const auto setMediaFlag = [&](const char *name,
				MTPmessages_sendMedia::Flag flag) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return true;
			if (!value.isBool()) return false;
			if (value.toBool()) sendFlags |= flag;
			return true;
		};
		using MediaFlag = MTPmessages_sendMedia::Flag;
		if (!setMediaFlag("silent", MediaFlag::f_silent)
			|| !setMediaFlag("background", MediaFlag::f_background)
			|| !setMediaFlag("clear_draft", MediaFlag::f_clear_draft)
			|| !setMediaFlag("noforwards", MediaFlag::f_noforwards)
			|| !setMediaFlag("update_stickersets_order", MediaFlag::f_update_stickersets_order)
			|| !setMediaFlag("invert_media", MediaFlag::f_invert_media)
			|| !setMediaFlag("allow_paid_floodskip", MediaFlag::f_allow_paid_floodskip)) {
			complete({}, QStringLiteral("SEND_MEDIA_FLAGS_INVALID"));
			return;
		}
		auto sendAs = MTP_inputPeerEmpty();
		const auto sendAsValue = params.value(QStringLiteral("send_as"));
		if (!sendAsValue.isUndefined()) {
			const auto parsed = parseSendPeer(sendAsValue.toObject());
			if (!sendAsValue.isObject() || !parsed) {
				complete({}, QStringLiteral("SEND_MEDIA_SEND_AS_INVALID"));
				return;
			}
			sendAs = *parsed;
			sendFlags |= MediaFlag::f_send_as;
		}
		const auto quickReply = parseQuickReplyShortcut(
			params.value(QStringLiteral("quick_reply_shortcut")));
		const auto effectId = parseSendLong("effect");
		const auto paidStars = parseSendLong("allow_paid_stars");
		const auto suggestedPost = parseSuggestedPost(
			params.value(QStringLiteral("suggested_post")));
		if (!quickReply || !effectId || !paidStars || !suggestedPost) {
			complete({}, QStringLiteral("SEND_MEDIA_OPTIONAL_FIELDS_INVALID"));
			return;
		}
		if (!params.value(QStringLiteral("quick_reply_shortcut")).isUndefined()) {
			sendFlags |= MediaFlag::f_quick_reply_shortcut;
		}
		if (*effectId) sendFlags |= MediaFlag::f_effect;
		if (*paidStars) sendFlags |= MediaFlag::f_allow_paid_stars;
		if (!replyValue.isUndefined()) {
			auto replyFlags = MTPDinputReplyToMessage::Flags();
			if (*topId) replyFlags |= MTPDinputReplyToMessage::Flag::f_top_msg_id;
			replyTo = MTP_inputReplyToMessage(
				MTP_flags(replyFlags), MTP_int(int(*replyId)), MTP_int(int(*topId)),
				MTPInputPeer(), MTPstring(), MTPVector<MTPMessageEntity>(),
				MTPint(), MTPInputPeer(), MTPint(), MTP_bytes(QByteArray()),
				MTPVector<MTPRichText>());
			sendFlags |= MTPmessages_sendMedia::Flag::f_reply_to;
		}
		const auto makeEntities = [session](
				const QJsonValue &value,
				const QString &message)
			-> std::optional<MTPVector<MTPMessageEntity>> {
			if (!value.isUndefined() && !value.isArray()) return std::nullopt;
			auto text = TextWithTags();
			text.text = message;
			if (!AppendTextEntities(text, value.toArray())) return std::nullopt;
			return Api::EntitiesToMTP(session,
				TextUtilities::ConvertTextTagsToEntities(text.tags),
				Api::ConvertOption::SkipLocal);
		};
		const auto encodeResult = [complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		};
		if (method == QStringLiteral("messages.sendMedia")) {
			const auto media = parseMedia(
				params.value(QStringLiteral("media")).toObject());
			const auto message = params.value(QStringLiteral("message"));
			bool randomValid = false;
			const auto randomId = params.value(QStringLiteral("random_id"))
				.toString().toLongLong(&randomValid);
			const auto entities = makeEntities(
				params.value(QStringLiteral("entities")), message.toString());
			if (!media || !message.isString() || !randomValid || !randomId
				|| !entities) {
				complete({}, QStringLiteral("SEND_MEDIA_PARAMS_INVALID"));
				return;
			}
			const auto notifyValue = params.value(QStringLiteral("notify"));
			const auto scheduleDate = SafeJsonInteger(
				params.value(QStringLiteral("schedule_date")));
			const auto scheduleRepeat = SafeJsonInteger(
				params.value(QStringLiteral("schedule_repeat_period")));
			if ((!notifyValue.isUndefined() && !notifyValue.isBool())
				|| (scheduleDate && (*scheduleDate < 0 || *scheduleDate > INT_MAX))
				|| (scheduleRepeat && (*scheduleRepeat < 0 || *scheduleRepeat > INT_MAX))
				|| (scheduleRepeat && *scheduleRepeat && (!scheduleDate || !*scheduleDate))) {
				complete({}, QStringLiteral("SEND_MEDIA_PARAMS_INVALID"));
				return;
			}
			if (!notifyValue.isUndefined() && !notifyValue.toBool()) {
				sendFlags |= MTPmessages_sendMedia::Flag::f_silent;
			}
			if (scheduleDate && *scheduleDate) {
				sendFlags |= MTPmessages_sendMedia::Flag::f_schedule_date;
			}
			if (scheduleRepeat && *scheduleRepeat) {
				sendFlags |= MTPmessages_sendMedia::Flag::f_schedule_repeat_period;
			}
			if (!entities->v.isEmpty()) {
				sendFlags |= MTPmessages_sendMedia::Flag::f_entities;
			}
			const auto markupValue = params.value(QStringLiteral("reply_markup"));
			const auto replyMarkup = parseReplyMarkup(markupValue);
			if (!replyMarkup) {
				complete({}, QStringLiteral("REPLY_MARKUP_INVALID"));
				return;
			}
			if (!markupValue.isUndefined()) {
				sendFlags |= MTPmessages_sendMedia::Flag::f_reply_markup;
			}
			session->api().request(MTPmessages_SendMedia(
				MTP_flags(sendFlags), *peer, replyTo, *media,
				MTP_string(message.toString()), MTP_long(randomId), *replyMarkup,
				*entities, MTP_int(int(scheduleDate.value_or(0))),
				MTP_int(int(scheduleRepeat.value_or(0))), sendAs,
				*quickReply, MTP_long(*effectId), MTP_long(*paidStars), *suggestedPost
			)).done(encodeResult).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		} else {
			if (!params.value(QStringLiteral("reply_markup")).isUndefined()) {
				complete({}, QStringLiteral("MULTI_MEDIA_REPLY_MARKUP_UNSUPPORTED"));
				return;
			}
			const auto values = params.value(QStringLiteral("multi_media")).toArray();
			if (values.isEmpty() || values.size() > 10) {
				complete({}, QStringLiteral("MULTI_MEDIA_PARAMS_INVALID"));
				return;
			}
			auto items = QVector<MTPInputSingleMedia>();
			for (const auto &value : values) {
				const auto item = value.toObject();
				const auto media = parseMedia(
					item.value(QStringLiteral("media")).toObject());
				const auto message = item.value(QStringLiteral("message"));
				bool randomValid = false;
				const auto randomId = item.value(QStringLiteral("random_id"))
					.toString().toLongLong(&randomValid);
				const auto entities = makeEntities(
					item.value(QStringLiteral("entities")), message.toString());
				if (!media || !message.isString() || !randomValid || !randomId
					|| !entities) {
					complete({}, QStringLiteral("MULTI_MEDIA_ITEM_INVALID"));
					return;
				}
				auto flags = MTPDinputSingleMedia::Flags();
				if (!entities->v.isEmpty()) {
					flags |= MTPDinputSingleMedia::Flag::f_entities;
				}
				items.push_back(MTP_inputSingleMedia(MTP_flags(flags), *media,
					MTP_long(randomId), MTP_string(message.toString()), *entities));
			}
			auto flags = MTPmessages_sendMultiMedia::Flags();
			const auto setMultiMediaFlag = [&](const char *name,
					MTPmessages_sendMultiMedia::Flag flag) {
				const auto value = params.value(QLatin1String(name));
				if (value.isUndefined()) return true;
				if (!value.isBool()) return false;
				if (value.toBool()) flags |= flag;
				return true;
			};
			using MultiMediaFlag = MTPmessages_sendMultiMedia::Flag;
			if (!setMultiMediaFlag("silent", MultiMediaFlag::f_silent)
				|| !setMultiMediaFlag("background", MultiMediaFlag::f_background)
				|| !setMultiMediaFlag("clear_draft", MultiMediaFlag::f_clear_draft)
				|| !setMultiMediaFlag("noforwards", MultiMediaFlag::f_noforwards)
				|| !setMultiMediaFlag("update_stickersets_order", MultiMediaFlag::f_update_stickersets_order)
				|| !setMultiMediaFlag("invert_media", MultiMediaFlag::f_invert_media)
				|| !setMultiMediaFlag("allow_paid_floodskip", MultiMediaFlag::f_allow_paid_floodskip)) {
				complete({}, QStringLiteral("MULTI_MEDIA_FLAGS_INVALID"));
				return;
			}
			auto sendAs = MTP_inputPeerEmpty();
			const auto sendAsValue = params.value(QStringLiteral("send_as"));
			if (!sendAsValue.isUndefined()) {
				const auto parsed = parseSendPeer(sendAsValue.toObject());
				if (!sendAsValue.isObject() || !parsed) {
					complete({}, QStringLiteral("MULTI_MEDIA_SEND_AS_INVALID"));
					return;
				}
				sendAs = *parsed;
				flags |= MultiMediaFlag::f_send_as;
			}
			const auto quickReply = parseQuickReplyShortcut(
				params.value(QStringLiteral("quick_reply_shortcut")));
			const auto effectId = parseSendLong("effect");
			const auto paidStars = parseSendLong("allow_paid_stars");
			const auto scheduleDateValue = params.value(QStringLiteral("schedule_date"));
			const auto scheduleDate = scheduleDateValue.isUndefined()
				? std::optional<qint64>(0) : SafeJsonInteger(scheduleDateValue);
			if (!quickReply || !effectId || !paidStars) {
				complete({}, QStringLiteral("MULTI_MEDIA_OPTIONAL_FIELDS_INVALID"));
				return;
			}
			if (!scheduleDate || *scheduleDate < 0 || *scheduleDate > INT_MAX) {
				complete({}, QStringLiteral("MULTI_MEDIA_SCHEDULE_INVALID"));
				return;
			}
			if (*scheduleDate) flags |= MultiMediaFlag::f_schedule_date;
			if (!params.value(QStringLiteral("quick_reply_shortcut")).isUndefined()) {
				flags |= MultiMediaFlag::f_quick_reply_shortcut;
			}
			if (*effectId) flags |= MultiMediaFlag::f_effect;
			if (*paidStars) flags |= MultiMediaFlag::f_allow_paid_stars;
			if (!replyValue.isUndefined()) {
				flags |= MTPmessages_sendMultiMedia::Flag::f_reply_to;
			}
			session->api().request(MTPmessages_SendMultiMedia(
				MTP_flags(flags), *peer, replyTo,
				MTP_vector(std::move(items)), MTP_int(int(*scheduleDate)), sendAs,
				*quickReply, MTP_long(*effectId), MTP_long(*paidStars)
			)).done(encodeResult).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		}
	} else if (method == QStringLiteral("messages.forwardMessages")) {
		const auto parsePeer = [](const QJsonObject &peer)
			-> std::optional<MTPInputPeer> {
			const auto id = SafeJsonInteger(peer.value(QStringLiteral("id")));
			const auto kind = peer.value(QStringLiteral("kind")).toString();
			bool hashValid = false;
			const auto hash = peer.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&hashValid);
			if (!id || *id <= 0) return std::nullopt;
			if (kind == QStringLiteral("user") && hashValid) {
				return MTP_inputPeerUser(MTP_long(*id), MTP_long(hash));
			} else if (kind == QStringLiteral("chat")) {
				return MTP_inputPeerChat(MTP_long(*id));
			} else if (kind == QStringLiteral("channel") && hashValid) {
				return MTP_inputPeerChannel(MTP_long(*id), MTP_long(hash));
			}
			return std::nullopt;
		};
		const auto fromPeer = parsePeer(
			params.value(QStringLiteral("from_peer")).toObject());
		const auto toPeer = parsePeer(
			params.value(QStringLiteral("to_peer")).toObject());
		const auto idValues = params.value(QStringLiteral("id")).toArray();
		const auto randomValues = params.value(QStringLiteral("random_id")).toArray();
		const auto topId = SafeJsonInteger(params.value(QStringLiteral("top_msg_id")));
		const auto dropAuthor = params.value(QStringLiteral("drop_author"));
		const auto dropCaptions = params.value(QStringLiteral("drop_media_captions"));
		const auto replyValue = params.value(QStringLiteral("reply_to"));
		const auto replyObject = replyValue.toObject();
		const auto replyId = SafeJsonInteger(
			replyObject.value(QStringLiteral("message_id")));
		const auto replyTopId = SafeJsonInteger(
			replyObject.value(QStringLiteral("top_id")));
		if (!fromPeer || !toPeer || idValues.isEmpty() || idValues.size() > 100
			|| randomValues.size() != idValues.size() || !topId || *topId < 0
			|| *topId > INT_MAX || !dropAuthor.isBool() || !dropCaptions.isBool()
			|| (!replyValue.isUndefined()
				&& (!replyValue.isObject() || !replyId || *replyId <= 0
					|| *replyId > INT_MAX || !replyTopId || *replyTopId < 0
					|| *replyTopId > INT_MAX))) {
			complete({}, QStringLiteral("FORWARD_PARAMS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		auto randomIds = QVector<MTPlong>();
		ids.reserve(idValues.size());
		randomIds.reserve(randomValues.size());
		for (const auto &value : idValues) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		for (const auto &value : randomValues) {
			bool valid = false;
			const auto id = value.toString().toLongLong(&valid);
			if (!valid || !id) {
				complete({}, QStringLiteral("RANDOM_IDS_INVALID"));
				return;
			}
			randomIds.push_back(MTP_long(id));
		}
		using Flag = MTPmessages_forwardMessages::Flag;
		auto flags = MTPmessages_forwardMessages::Flags();
		const auto setForwardFlag = [&](const char *name, Flag flag) {
			const auto value = params.value(QLatin1String(name));
			if (value.isUndefined()) return true;
			if (!value.isBool()) return false;
			if (value.toBool()) flags |= flag;
			return true;
		};
		if (!setForwardFlag("silent", Flag::f_silent)
			|| !setForwardFlag("background", Flag::f_background)
			|| !setForwardFlag("with_my_score", Flag::f_with_my_score)
			|| !setForwardFlag("noforwards", Flag::f_noforwards)
			|| !setForwardFlag("allow_paid_floodskip", Flag::f_allow_paid_floodskip)
			|| !setForwardFlag("from_ephemeral", Flag::f_from_ephemeral)) {
			complete({}, QStringLiteral("FORWARD_FLAGS_INVALID"));
			return;
		}
		if (*topId) flags |= Flag::f_top_msg_id;
		if (dropAuthor.toBool()) flags |= Flag::f_drop_author;
		if (dropCaptions.toBool()) flags |= Flag::f_drop_media_captions;
		auto replyTo = MTPInputReplyTo();
		if (!replyValue.isUndefined()) {
			auto replyFlags = MTPDinputReplyToMessage::Flags();
			if (*replyTopId) replyFlags |= MTPDinputReplyToMessage::Flag::f_top_msg_id;
			replyTo = MTP_inputReplyToMessage(MTP_flags(replyFlags),
				MTP_int(int(*replyId)), MTP_int(int(*replyTopId)), MTPInputPeer(),
				MTPstring(), MTPVector<MTPMessageEntity>(), MTPint(),
				MTPInputPeer(), MTPint(), MTP_bytes(QByteArray()),
				MTPVector<MTPRichText>());
			flags |= Flag::f_reply_to;
		}
		auto sendAs = MTP_inputPeerEmpty();
		const auto sendAsValue = params.value(QStringLiteral("send_as"));
		if (!sendAsValue.isUndefined()) {
			const auto parsed = parseSendPeer(sendAsValue.toObject());
			if (!sendAsValue.isObject() || !parsed) {
				complete({}, QStringLiteral("FORWARD_SEND_AS_INVALID"));
				return;
			}
			sendAs = *parsed;
			flags |= Flag::f_send_as;
		}
		const auto quickReply = parseQuickReplyShortcut(
			params.value(QStringLiteral("quick_reply_shortcut")));
		const auto effectId = parseSendLong("effect");
		const auto paidStars = parseSendLong("allow_paid_stars");
		const auto suggestedPost = parseSuggestedPost(
			params.value(QStringLiteral("suggested_post")));
		const auto scheduleDateValue = params.value(QStringLiteral("schedule_date"));
		const auto scheduleRepeatValue = params.value(QStringLiteral("schedule_repeat_period"));
		const auto scheduleDate = scheduleDateValue.isUndefined()
			? std::optional<qint64>(0) : SafeJsonInteger(scheduleDateValue);
		const auto scheduleRepeat = scheduleRepeatValue.isUndefined()
			? std::optional<qint64>(0) : SafeJsonInteger(scheduleRepeatValue);
		const auto videoTimestampValue = params.value(QStringLiteral("video_timestamp"));
		const auto videoTimestamp = videoTimestampValue.isUndefined()
			? std::optional<qint64>(0) : SafeJsonInteger(videoTimestampValue);
		if (!quickReply || !effectId || !paidStars || !suggestedPost
			|| !scheduleDate || !scheduleRepeat || !videoTimestamp
			|| *scheduleDate < 0 || *scheduleDate > INT_MAX
			|| *scheduleRepeat < 0 || *scheduleRepeat > INT_MAX
			|| (*scheduleRepeat && !*scheduleDate)
			|| *videoTimestamp < 0 || *videoTimestamp > INT_MAX) {
			complete({}, QStringLiteral("FORWARD_OPTIONAL_FIELDS_INVALID"));
			return;
		}
		if (*scheduleDate) flags |= Flag::f_schedule_date;
		if (*scheduleRepeat) flags |= Flag::f_schedule_repeat_period;
		if (!params.value(QStringLiteral("quick_reply_shortcut")).isUndefined()) {
			flags |= Flag::f_quick_reply_shortcut;
		}
		if (*effectId) flags |= Flag::f_effect;
		if (*videoTimestamp) flags |= Flag::f_video_timestamp;
		if (*paidStars) flags |= Flag::f_allow_paid_stars;
		if (!params.value(QStringLiteral("suggested_post")).isUndefined()) {
			flags |= Flag::f_suggested_post;
		}
		session->api().request(MTPmessages_ForwardMessages(
			MTP_flags(flags),
			*fromPeer,
			MTP_vector<MTPint>(std::move(ids)),
			MTP_vector<MTPlong>(std::move(randomIds)),
			*toPeer,
			MTP_int(int(*topId)),
			replyTo,
			MTP_int(int(*scheduleDate)), MTP_int(int(*scheduleRepeat)), sendAs,
			*quickReply, MTP_long(*effectId), MTP_int(int(*videoTimestamp)),
			MTP_long(*paidStars), *suggestedPost
		)).done([complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.deleteScheduledMessages")) {
		const auto peer = params.value(QStringLiteral("peer")).toObject();
		const auto peerId = SafeJsonInteger(peer.value(QStringLiteral("id")));
		const auto kind = peer.value(QStringLiteral("kind")).toString();
		bool hashValid = false;
		const auto accessHash = peer.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (!peerId || *peerId <= 0 || values.isEmpty() || values.size() > 100
			|| (kind != QStringLiteral("user")
				&& kind != QStringLiteral("chat")
				&& kind != QStringLiteral("channel"))
			|| (kind != QStringLiteral("chat") && !hashValid)) {
			complete({}, QStringLiteral("PEER_ID_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		const auto inputPeer = (kind == QStringLiteral("user"))
			? MTPInputPeer(MTP_inputPeerUser(MTP_long(*peerId), MTP_long(accessHash)))
			: (kind == QStringLiteral("chat"))
			? MTPInputPeer(MTP_inputPeerChat(MTP_long(*peerId)))
			: MTPInputPeer(MTP_inputPeerChannel(MTP_long(*peerId), MTP_long(accessHash)));
		session->api().request(MTPmessages_DeleteScheduledMessages(
			inputPeer, MTP_vector<MTPint>(std::move(ids))
		)).done([complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.editChatAdmin")) {
		const auto chatId = SafeJsonInteger(params.value(QStringLiteral("chat_id")));
		const auto userValue = params.value(QStringLiteral("user_id"));
		const auto user = userValue.toObject();
		const auto kind = user.value(QStringLiteral("kind")).toString();
		const auto isAdmin = params.value(QStringLiteral("is_admin"));
		if (!chatId || *chatId <= 0 || !userValue.isObject()
			|| !isAdmin.isBool()) {
			complete({}, QStringLiteral("EDIT_CHAT_ADMIN_PARAMS_INVALID"));
			return;
		}
		auto inputUser = MTPInputUser();
		if (kind == QStringLiteral("self")) {
			inputUser = MTP_inputUserSelf();
		} else if (kind == QStringLiteral("user")) {
			const auto userId = SafeJsonInteger(user.value(QStringLiteral("id")));
			bool accessHashValid = false;
			const auto accessHash = user.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&accessHashValid);
			if (!userId || *userId <= 0 || !accessHashValid) {
				complete({}, QStringLiteral("EDIT_CHAT_ADMIN_USER_INVALID"));
				return;
			}
			inputUser = MTP_inputUser(MTP_long(*userId), MTP_long(accessHash));
		} else {
			complete({}, QStringLiteral("EDIT_CHAT_ADMIN_USER_KIND_INVALID"));
			return;
		}
		session->api().request(MTPmessages_EditChatAdmin(
			MTP_long(*chatId), inputUser, MTP_bool(isAdmin.toBool())
		)).done([complete](const MTPBool &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.deleteChatUser")) {
		const auto chatId = SafeJsonInteger(params.value(QStringLiteral("chat_id")));
		const auto userValue = params.value(QStringLiteral("user_id"));
		const auto user = userValue.toObject();
		const auto kind = user.value(QStringLiteral("kind")).toString();
		const auto revokeValue = params.value(QStringLiteral("revoke_history"));
		if (!chatId || *chatId <= 0 || !userValue.isObject()
			|| !revokeValue.isBool()) {
			complete({}, QStringLiteral("DELETE_CHAT_USER_PARAMS_INVALID"));
			return;
		}
		auto inputUser = MTPInputUser();
		if (kind == QStringLiteral("self")) {
			inputUser = MTP_inputUserSelf();
		} else if (kind == QStringLiteral("user")) {
			const auto userId = SafeJsonInteger(user.value(QStringLiteral("id")));
			bool accessHashValid = false;
			const auto accessHash = user.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&accessHashValid);
			if (!userId || *userId <= 0 || !accessHashValid) {
				complete({}, QStringLiteral("DELETE_CHAT_USER_ID_INVALID"));
				return;
			}
			inputUser = MTP_inputUser(MTP_long(*userId), MTP_long(accessHash));
		} else {
			complete({}, QStringLiteral("DELETE_CHAT_USER_KIND_INVALID"));
			return;
		}
		using DeleteFlag = MTPmessages_DeleteChatUser::Flag;
		const auto flags = revokeValue.toBool()
			? MTP_flags(DeleteFlag::f_revoke_history)
			: MTP_flags(DeleteFlag(0));
		session->api().request(MTPmessages_DeleteChatUser(
			flags, MTP_long(*chatId), inputUser
		)).done([complete, session](const MTPUpdates &result) {
			session->api().applyUpdates(result);
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("messages.deleteMessages")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		if (values.isEmpty() || values.size() > 100
			|| !params.value(QStringLiteral("revoke")).isBool()) {
			complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		using Flag = MTPmessages_DeleteMessages::Flag;
		const auto flags = params.value(QStringLiteral("revoke")).toBool()
			? MTP_flags(Flag::f_revoke)
			: MTP_flags(Flag(0));
		session->api().request(MTPmessages_DeleteMessages(
			flags, MTP_vector<MTPint>(std::move(ids))
		)).done([complete](const MTPmessages_AffectedMessages &result) {
			const auto &data = result.c_messages_affectedMessages();
			complete(QJsonObject{
				{QStringLiteral("pts"), data.vpts().v},
				{QStringLiteral("pts_count"), data.vpts_count().v}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.deleteMessages")) {
		const auto values = params.value(QStringLiteral("id")).toArray();
		const auto channelId = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		bool hashValid = false;
		const auto accessHash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&hashValid);
		if (values.isEmpty() || values.size() > 100
			|| !channelId || *channelId <= 0 || !hashValid) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		auto ids = QVector<MTPint>();
		ids.reserve(values.size());
		for (const auto &value : values) {
			const auto id = SafeJsonInteger(value);
			if (!id || *id <= 0 || *id > INT_MAX) {
				complete({}, QStringLiteral("MESSAGE_IDS_INVALID"));
				return;
			}
			ids.push_back(MTP_int(int(*id)));
		}
		session->api().request(MTPchannels_DeleteMessages(
			MTP_inputChannel(MTP_long(*channelId), MTP_long(accessHash)),
			MTP_vector<MTPint>(std::move(ids))
		)).done([complete](const MTPmessages_AffectedMessages &result) {
			const auto &data = result.c_messages_affectedMessages();
			complete(QJsonObject{
				{QStringLiteral("pts"), data.vpts().v},
				{QStringLiteral("pts_count"), data.vpts_count().v}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.getParticipant")) {
		const auto channelId = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		bool channelHashValid = false;
		const auto channelHash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&channelHashValid);
		const auto participant = params.value(QStringLiteral("participant")).toObject();
		const auto participantKind = participant.value(QStringLiteral("kind")).toString();
		auto participantInput = MTPInputPeer();
		if (participantKind == QStringLiteral("self")) {
			participantInput = MTP_inputPeerSelf();
		} else if (participantKind == QStringLiteral("user")) {
			const auto participantId = SafeJsonInteger(
				participant.value(QStringLiteral("id")));
			bool participantHashValid = false;
			const auto participantHash = participant.value(QStringLiteral("access_hash"))
				.toString().toLongLong(&participantHashValid);
			if (!participantId || *participantId <= 0 || !participantHashValid) {
				complete({}, QStringLiteral("PARTICIPANT_INVALID"));
				return;
			}
			participantInput = MTP_inputPeerUser(
				MTP_long(*participantId), MTP_long(participantHash));
		} else {
			complete({}, QStringLiteral("PARTICIPANT_INVALID"));
			return;
		}
		if (!channelId || *channelId <= 0 || !channelHashValid) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		session->api().request(MTPchannels_GetParticipant(
			MTP_inputChannel(MTP_long(*channelId), MTP_long(channelHash)),
			participantInput
		)).done([complete](const MTPchannels_ChannelParticipant &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		}).fail([complete](const MTP::Error &error) {
			complete({}, error.type());
		}).send();
	} else if (method == QStringLiteral("channels.getParticipants")) {
		const auto channelId = SafeJsonInteger(
			params.value(QStringLiteral("channel_id")));
		bool channelHashValid = false;
		const auto channelHash = params.value(QStringLiteral("access_hash"))
			.toString().toLongLong(&channelHashValid);
		const auto offset = SafeJsonInteger(params.value(QStringLiteral("offset")));
		const auto limit = SafeJsonInteger(params.value(QStringLiteral("limit")));
		bool hashValid = false;
		const auto hash = params.value(QStringLiteral("hash"))
			.toString().toLongLong(&hashValid);
		if (!channelId || *channelId <= 0 || !channelHashValid) {
			complete({}, QStringLiteral("CHANNEL_INVALID"));
			return;
		}
		if (!offset || *offset < 0 || *offset > INT_MAX
			|| !limit || *limit < 1 || *limit > 200 || !hashValid) {
			complete({}, QStringLiteral("PARTICIPANTS_PARAMS_INVALID"));
			return;
		}
		const auto filter = params.value(QStringLiteral("filter")).toObject();
		const auto filterKind = filter.value(QStringLiteral("kind")).toString();
		const auto query = filter.value(QStringLiteral("q"));
		const auto completeParticipants = [complete](
				const MTPchannels_ChannelParticipants &result) {
			mtpBuffer serialized;
			result.write(serialized);
			if (serialized.isEmpty()) {
				complete({}, QStringLiteral("EMPTY_RESPONSE"));
				return;
			}
			const auto *from = serialized.constData();
			complete(QJsonObject{{QStringLiteral("__tl_dump__"),
				MTP::details::DumpToText(from, from + serialized.size())}});
		};
		const auto send = [&](auto participantsFilter) {
			session->api().request(MTPchannels_GetParticipants(
				MTP_inputChannel(MTP_long(*channelId), MTP_long(channelHash)),
				participantsFilter,
				MTP_int(int(*offset)),
				MTP_int(int(*limit)),
				MTP_long(hash)
			)).done(completeParticipants).fail([complete](const MTP::Error &error) {
				complete({}, error.type());
			}).send();
		};
		if (filterKind == QStringLiteral("recent")) {
			send(MTP_channelParticipantsRecent());
		} else if (filterKind == QStringLiteral("admins")) {
			send(MTP_channelParticipantsAdmins());
		} else if (filterKind == QStringLiteral("bots")) {
			send(MTP_channelParticipantsBots());
		} else if (filterKind == QStringLiteral("contacts")) {
			if (!query.isString()) {
				complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
				return;
			}
			send(MTP_channelParticipantsContacts(MTP_string(query.toString())));
		} else if (filterKind == QStringLiteral("mentions")) {
			auto flags = MTPDchannelParticipantsMentions::Flags();
			auto queryText = QString();
			if (!query.isUndefined()) {
				if (!query.isString()) {
					complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
					return;
				}
				flags |= MTPDchannelParticipantsMentions::Flag::f_q;
				queryText = query.toString();
			}
			auto topMessageId = 0;
			const auto topMessageIdValue = filter.value(QStringLiteral("top_msg_id"));
			if (!topMessageIdValue.isUndefined()) {
				const auto parsed = SafeJsonInteger(topMessageIdValue);
				if (!parsed || *parsed < 0 || *parsed > INT_MAX) {
					complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
					return;
				}
				flags |= MTPDchannelParticipantsMentions::Flag::f_top_msg_id;
				topMessageId = int(*parsed);
			}
			send(MTP_channelParticipantsMentions(
				MTP_flags(flags),
				MTP_string(queryText),
				MTP_int(topMessageId)));
		} else if (!query.isString()) {
			complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
		} else if (filterKind == QStringLiteral("search")) {
			send(MTP_channelParticipantsSearch(MTP_string(query.toString())));
		} else if (filterKind == QStringLiteral("banned")) {
			send(MTP_channelParticipantsBanned(MTP_string(query.toString())));
		} else if (filterKind == QStringLiteral("kicked")) {
			send(MTP_channelParticipantsKicked(MTP_string(query.toString())));
		} else {
			complete({}, QStringLiteral("PARTICIPANTS_FILTER_INVALID"));
		}
	} else {
		complete({}, QStringLiteral("REQUEST_UNSUPPORTED"));
	}
}

void ApplyOpenUsernameEffect(const QJsonObject &effect) {
	const auto usernameValue = effect.value(QStringLiteral("username"));
	const auto openType = SafeJsonInteger(
		effect.value(QStringLiteral("open_type")));
	if (!usernameValue.isString() || usernameValue.toString().trimmed().isEmpty()
		|| !openType || *openType < 0 || *openType > 3) {
		return;
	}
	const auto window = Core::App().activeWindow();
	const auto navigation = window ? window->sessionController() : nullptr;
	if (!navigation) {
		return;
	}
	const auto username = usernameValue.toString().trimmed();
	const auto resolveType = (*openType == 0)
		? Window::ResolveType::Profile
		: Window::ResolveType::Default;
	navigation->showPeerByLink(Window::PeerByLinkInfo{
		.usernameOrId = username.startsWith(QChar('@'))
			? username.mid(1)
			: username,
		.resolveType = resolveType,
	});
}

void ApplyOpenUrlEffect(const QJsonObject &effect) {
	const auto value = effect.value(QStringLiteral("url"));
	if (!value.isString() || value.toString().isEmpty()
		|| value.toString().size() > 8192) {
		return;
	}
	const auto url = QUrl(value.toString(), QUrl::StrictMode);
	const auto scheme = url.scheme().toLower();
	if (!url.isValid() || url.host().isEmpty()
		|| (scheme != QStringLiteral("http")
			&& scheme != QStringLiteral("https")
			&& scheme != QStringLiteral("tg"))) {
		return;
	}
	File::OpenUrl(value.toString());
}

void ApplyProxySettingsEffect(const QJsonObject &effect) {
	const auto parseProxy = [](const QJsonValue &value)
		-> std::optional<MTP::ProxyData> {
		if (!value.isObject()) return std::nullopt;
		const auto object = value.toObject();
		const auto type = object.value(QStringLiteral("type"));
		const auto host = object.value(QStringLiteral("host"));
		const auto port = SafeJsonInteger(object.value(QStringLiteral("port")));
		const auto user = object.value(QStringLiteral("user"));
		const auto password = object.value(QStringLiteral("password"));
		if (!type.isString() || !host.isString() || host.toString().isEmpty()
			|| host.toString().size() > 2048 || !port || *port < 1
			|| *port > 65535
			|| (!user.isUndefined() && !user.isString())
			|| (!password.isUndefined() && !password.isString())) {
			return std::nullopt;
		}
		auto proxy = MTP::ProxyData();
		const auto name = type.toString();
		if (name == QStringLiteral("mtproto")) {
			proxy.type = MTP::ProxyData::Type::Mtproto;
		} else if (name == QStringLiteral("socks5")) {
			proxy.type = MTP::ProxyData::Type::Socks5;
		} else if (name == QStringLiteral("http")) {
			proxy.type = MTP::ProxyData::Type::Http;
		} else if (name == QStringLiteral("web")) {
			proxy.type = MTP::ProxyData::Type::Web;
		} else {
			return std::nullopt;
		}
		if (proxy.type == MTP::ProxyData::Type::Web) {
			proxy.setWebAddress(host.toString());
		} else {
			proxy.host = host.toString();
			proxy.user = user.toString();
			proxy.password = password.toString();
		}
		proxy.port = uint32(*port);
		return proxy;
	};
	const auto completeProxy = [](MTP::ProxyData proxy,
			const std::vector<MTP::ProxyData> &previous)
		-> std::optional<MTP::ProxyData> {
		const auto found = std::find_if(previous.begin(), previous.end(),
			[&](const auto &item) {
				const auto sameAddress = (item.type == MTP::ProxyData::Type::Web)
					? item.webAddress() == proxy.webAddress()
					: item.host == proxy.host;
				return item.type == proxy.type && sameAddress
					&& item.port == proxy.port;
			});
		if (found != previous.end()) {
			if (proxy.user.isEmpty()) proxy.user = found->user;
			if (proxy.password.isEmpty()) proxy.password = found->password;
		}
		return proxy.valid()
			? std::optional<MTP::ProxyData>(std::move(proxy))
			: std::nullopt;
	};

	auto &settings = Core::App().settings().proxy();
	const auto previous = settings.list();
	auto parsedList = std::optional<std::vector<MTP::ProxyData>>();
	if (effect.contains(QStringLiteral("proxy_list"))) {
		const auto values = effect.value(QStringLiteral("proxy_list"));
		if (!values.isArray() || values.toArray().size() > 500) return;
		auto list = std::vector<MTP::ProxyData>();
		for (const auto &value : values.toArray()) {
			const auto parsed = parseProxy(value);
			if (!parsed) return;
			const auto complete = completeProxy(*parsed, previous);
			if (!complete) return;
			if (std::find(list.begin(), list.end(), *complete) == list.end()) {
				list.push_back(*complete);
			}
		}
		parsedList = std::move(list);
	}
	auto rotation = std::optional<bool>();
	if (effect.contains(QStringLiteral("rotation_enabled"))) {
		const auto value = effect.value(QStringLiteral("rotation_enabled"));
		if (!value.isBool()) return;
		rotation = value.toBool();
	}
	auto selected = std::optional<MTP::ProxyData>();
	auto mode = settings.settings();
	if (effect.contains(QStringLiteral("selected"))) {
		const auto value = effect.value(QStringLiteral("selected"));
		auto proxy = MTP::ProxyData();
		if (!value.isNull()) {
			const auto parsed = parseProxy(value);
			if (!parsed) return;
			const auto complete = completeProxy(*parsed, previous);
			if (!complete) return;
			proxy = *complete;
		}
		if (effect.contains(QStringLiteral("enabled"))) {
			const auto enabled = effect.value(QStringLiteral("enabled"));
			if (!enabled.isBool() || (enabled.toBool()
					&& proxy.type == MTP::ProxyData::Type::None)) {
				return;
			}
			mode = enabled.toBool()
				? MTP::ProxyData::Settings::Enabled
				: MTP::ProxyData::Settings::Disabled;
		}
		selected = proxy;
	} else if (effect.contains(QStringLiteral("enabled"))) {
		const auto enabled = effect.value(QStringLiteral("enabled"));
		if (!enabled.isBool() || (enabled.toBool()
				&& settings.selected().type == MTP::ProxyData::Type::None)) {
			return;
		}
		mode = enabled.toBool()
			? MTP::ProxyData::Settings::Enabled
			: MTP::ProxyData::Settings::Disabled;
	}
	if (parsedList) {
		settings.setList(std::move(*parsedList));
		const auto current = settings.selected();
		if (!selected && current.type != MTP::ProxyData::Type::None
			&& std::find(settings.list().begin(), settings.list().end(), current)
				== settings.list().end()) {
			if (settings.isEnabled()) {
				Core::App().setCurrentProxy(
					MTP::ProxyData(), MTP::ProxyData::Settings::System);
			} else {
				settings.setSelected(MTP::ProxyData());
			}
		}
	}
	if (rotation) settings.setProxyRotationEnabled(*rotation);
	if (selected) Core::App().setCurrentProxy(*selected, mode);
	else if (effect.contains(QStringLiteral("enabled"))) {
		Core::App().setCurrentProxy(settings.selected(), mode);
	}
	Local::writeSettings();
}

void ApplySendLocationEffect(const QJsonObject &effect) {
	const auto peerValue = SafeJsonInteger(effect.value(QStringLiteral("peer")));
	const auto latitudeValue = effect.value(QStringLiteral("latitude"));
	const auto longitudeValue = effect.value(QStringLiteral("longitude"));
	const auto textValue = effect.value(QStringLiteral("text"));
	if (!peerValue || !*peerValue || !latitudeValue.isDouble()
		|| !longitudeValue.isDouble()
		|| (!textValue.isUndefined() && !textValue.isString())
		|| !Core::App().domain().started()) {
		return;
	}
	const auto latitude = latitudeValue.toDouble();
	const auto longitude = longitudeValue.toDouble();
	if (!std::isfinite(latitude) || latitude < -90. || latitude > 90.
		|| !std::isfinite(longitude) || longitude < -180. || longitude > 180.) {
		return;
	}

	auto session = static_cast<Main::Session*>(nullptr);
	const auto accountValue = effect.value(QStringLiteral("account"));
	if (accountValue.isNull() || accountValue.isUndefined()) {
		session = Core::App().domain().active().maybeSession();
	} else if (const auto index = SafeJsonInteger(accountValue);
			index && *index >= 0 && *index <= INT_MAX) {
		for (const auto &[accountIndex, account] : Core::App().domain().accounts()) {
			if (accountIndex == *index && account) {
				session = account->maybeSession();
				break;
			}
		}
	} else {
		return;
	}
	if (!session) return;

	const auto rawPeer = *peerValue;
	const auto magnitude = static_cast<quint64>(rawPeer < 0 ? -rawPeer : rawPeer);
	auto peer = PeerId();
	if (rawPeer > 0) {
		peer = peerFromUser(UserId(magnitude));
		if (!session->data().peerLoaded(peer)) return;
	} else {
		const auto chat = session->data().chatLoaded(ChatId(magnitude));
		const auto channel = session->data().channelLoaded(ChannelId(magnitude));
		if (bool(chat) == bool(channel)) return;
		peer = chat
			? peerFromChat(ChatId(magnitude))
			: peerFromChannel(ChannelId(magnitude));
	}

	const auto history = session->data().history(peer);
	TextWithTags caption;
	caption.text = textValue.toString();
	const auto entitiesValue = effect.value(QStringLiteral("entities"));
	if (!entitiesValue.isUndefined() && !entitiesValue.isArray()) return;
	if (!AppendTextEntities(caption, entitiesValue.toArray())) return;
	auto action = Api::SendAction(
		not_null<Data::Thread*>(static_cast<Data::Thread*>(history.operator->())));
	const auto notify = effect.value(QStringLiteral("notify"));
	if (!notify.isUndefined()) {
		if (!notify.isBool()) return;
		action.options.silent = !notify.toBool();
	}
	const auto markupValue = effect.value(QStringLiteral("reply_markup"));
	if (!markupValue.isUndefined()) {
		auto markup = ParsePluginReplyMarkup(markupValue);
		if (!markup) return;
		action.options.replyMarkup = std::make_shared<MTPReplyMarkup>(
			std::move(*markup));
	}
	const auto replyTo = effect.value(QStringLiteral("replyToMsg"));
	if (!replyTo.isUndefined() && !replyTo.isNull()) {
		const auto id = SafeJsonInteger(replyTo);
		if (!id || *id <= 0 || *id > INT_MAX) return;
		action.replyTo.messageId = FullMsgId(peer, MsgId(*id));
	}
	const auto replyToTop = effect.value(QStringLiteral("replyToTopMsg"));
	if (!replyToTop.isUndefined() && !replyToTop.isNull()) {
		const auto id = SafeJsonInteger(replyToTop);
		if (!id || *id <= 0 || *id > INT_MAX || !action.replyTo.messageId) return;
		action.replyTo.topicRootId = MsgId(*id);
	}
	const auto scheduled = effect.value(QStringLiteral("scheduleDate"));
	if (!scheduled.isUndefined() && !scheduled.isNull()) {
		const auto date = SafeJsonInteger(scheduled);
		if (!date || *date < 0 || *date > INT_MAX) return;
		action.options.scheduled = TimeId(*date);
	}
	const auto repeat = effect.value(QStringLiteral("scheduleRepeatPeriod"));
	if (!repeat.isUndefined() && !repeat.isNull()) {
		const auto period = SafeJsonInteger(repeat);
		if (!period || *period < 0 || *period > INT_MAX
			|| !action.options.scheduled) return;
		action.options.scheduleRepeatPeriod = crl::time(*period);
	}
	Api::SendLocation(std::move(action), latitude, longitude,
		TextWithEntities{caption.text,
			TextUtilities::ConvertTextTagsToEntities(caption.tags)});
}

void ApplySendMessageEffect(const QJsonObject &effect) {
	const auto peerValue = SafeJsonInteger(effect.value(QStringLiteral("peer")));
	const auto textValue = effect.value(QStringLiteral("text"));
	if (!peerValue || !*peerValue || !textValue.isString()
		|| textValue.toString().isEmpty() || !Core::App().domain().started()) {
		return;
	}

	auto session = static_cast<Main::Session*>(nullptr);
	const auto accountValue = effect.value(QStringLiteral("account"));
	if (accountValue.isNull() || accountValue.isUndefined()) {
		session = Core::App().domain().active().maybeSession();
	} else if (const auto index = SafeJsonInteger(accountValue);
			index && *index >= 0 && *index <= INT_MAX) {
		for (const auto &[accountIndex, account] : Core::App().domain().accounts()) {
			if (accountIndex == *index && account) {
				session = account->maybeSession();
				break;
			}
		}
	} else {
		return;
	}
	if (!session) {
		return;
	}

	const auto rawPeer = *peerValue;
	const auto magnitude = static_cast<quint64>(rawPeer < 0 ? -rawPeer : rawPeer);
	auto peer = PeerId();
	if (rawPeer > 0) {
		peer = peerFromUser(UserId(magnitude));
		if (!session->data().peerLoaded(peer)) {
			return;
		}
	} else {
		const auto chat = session->data().chatLoaded(ChatId(magnitude));
		const auto channel = session->data().channelLoaded(ChannelId(magnitude));
		// Android dialog IDs encode both group kinds as a negative raw ID. If
		// this account has both kinds loaded with the same ID, never guess.
		if (bool(chat) == bool(channel)) {
			return;
		}
		peer = chat
			? peerFromChat(ChatId(magnitude))
			: peerFromChannel(ChannelId(magnitude));
	}

	const auto history = session->data().history(peer);
	const auto thread = not_null<Data::Thread*>(
		static_cast<Data::Thread*>(history.operator->()));
	auto message = Api::MessageToSend(Api::SendAction(thread));
	message.textWithTags.text = textValue.toString();
	if (!AppendTextEntities(message.textWithTags,
		effect.value(QStringLiteral("entities")).toArray())) {
		return;
	}
	const auto searchLinks = effect.value(QStringLiteral("searchLinks"));
	if (!searchLinks.isUndefined()) {
		if (!searchLinks.isBool()) return;
		message.webPage.removed = !searchLinks.toBool();
	}

	const auto replyTo = effect.value(QStringLiteral("replyToMsg"));
	if (!replyTo.isUndefined() && !replyTo.isNull()) {
		const auto id = SafeJsonInteger(replyTo);
		if (!id || *id <= 0 || *id > INT_MAX) return;
		message.action.replyTo.messageId = FullMsgId(peer, MsgId(*id));
	}
	const auto replyToTop = effect.value(QStringLiteral("replyToTopMsg"));
	if (!replyToTop.isUndefined() && !replyToTop.isNull()) {
		const auto id = SafeJsonInteger(replyToTop);
		if (!id || *id <= 0 || *id > INT_MAX || !message.action.replyTo.messageId) return;
		message.action.replyTo.topicRootId = MsgId(*id);
	}
	const auto notify = effect.value(QStringLiteral("notify"));
	if (!notify.isUndefined()) {
		if (!notify.isBool()) return;
		message.action.options.silent = !notify.toBool();
	}
	const auto scheduled = effect.value(QStringLiteral("scheduleDate"));
	if (!scheduled.isUndefined() && !scheduled.isNull()) {
		const auto date = SafeJsonInteger(scheduled);
		if (!date || *date < 0 || *date > INT_MAX) return;
		message.action.options.scheduled = TimeId(*date);
	}
	const auto stars = effect.value(QStringLiteral("stars"));
	if (!stars.isUndefined() && !stars.isNull()) {
		const auto value = SafeJsonInteger(stars);
		if (!value || *value < 0 || *value > INT_MAX) return;
		message.action.options.starsApproved = int(*value);
	}
	const auto shortcut = effect.value(QStringLiteral("quick_reply_shortcut_id"));
	if (!shortcut.isUndefined() && !shortcut.isNull()) {
		const auto value = SafeJsonInteger(shortcut);
		if (!value || *value < 0 || *value > INT_MAX) return;
		message.action.options.shortcutId = BusinessShortcutId(*value);
	}
	const auto invertMedia = effect.value(QStringLiteral("invert_media"));
	if (!invertMedia.isUndefined()) {
		if (!invertMedia.isBool()) return;
		message.action.options.invertCaption = invertMedia.toBool();
	}
	const auto repeat = effect.value(QStringLiteral("scheduleRepeatPeriod"));
	if (!repeat.isUndefined() && !repeat.isNull()) {
		const auto period = SafeJsonInteger(repeat);
		if (!period || *period < 0 || *period > INT_MAX
			|| !message.action.options.scheduled) return;
		message.action.options.scheduleRepeatPeriod = crl::time(*period);
	}
	const auto effectId = effect.value(QStringLiteral("effect_id"));
	if (!effectId.isUndefined() && !effectId.isNull()) {
		const auto id = SafeJsonInteger(effectId);
		if (!id || *id < 0) return;
		message.action.options.effectId = EffectId(*id);
	}
	const auto markupValue = effect.value(QStringLiteral("reply_markup"));
	if (!markupValue.isUndefined()) {
		auto markup = ParsePluginReplyMarkup(markupValue);
		if (!markup) return;
		message.action.options.replyMarkup = std::make_shared<MTPReplyMarkup>(
			std::move(*markup));
	}
	session->api().sendMessage(std::move(message));
}

void ApplySendMediaEffect(const QJsonObject &effect) {
	const auto peerValue = SafeJsonInteger(effect.value(QStringLiteral("peer")));
	const auto pathValue = effect.value(QStringLiteral("path"));
	const auto captionValue = effect.value(QStringLiteral("caption"));
	auto mediaType = effect.value(QStringLiteral("media_type")).toString();
	if (mediaType.isEmpty()) mediaType = QStringLiteral("document");
	if (!peerValue || !*peerValue || !pathValue.isString()
		|| pathValue.toString().isEmpty()
		|| (!captionValue.isUndefined() && !captionValue.isString())
		|| (mediaType != QStringLiteral("document")
			&& mediaType != QStringLiteral("photo")
			&& mediaType != QStringLiteral("video")
			&& mediaType != QStringLiteral("audio"))
		|| !Core::App().domain().started()) {
		return;
	}
	const auto path = pathValue.toString();
	const auto info = QFileInfo(path);
	if (!info.exists() || !info.isFile() || !info.isReadable()) {
		return;
	}

	auto session = static_cast<Main::Session*>(nullptr);
	const auto accountValue = effect.value(QStringLiteral("account"));
	if (accountValue.isNull() || accountValue.isUndefined()) {
		session = Core::App().domain().active().maybeSession();
	} else if (const auto index = SafeJsonInteger(accountValue);
			index && *index >= 0 && *index <= INT_MAX) {
		for (const auto &[accountIndex, account] : Core::App().domain().accounts()) {
			if (accountIndex == *index && account) {
				session = account->maybeSession();
				break;
			}
		}
	} else {
		return;
	}
	if (!session) return;

	const auto rawPeer = *peerValue;
	const auto magnitude = static_cast<quint64>(rawPeer < 0 ? -rawPeer : rawPeer);
	auto peer = PeerId();
	if (rawPeer > 0) {
		peer = peerFromUser(UserId(magnitude));
		if (!session->data().peerLoaded(peer)) return;
	} else {
		const auto chat = session->data().chatLoaded(ChatId(magnitude));
		const auto channel = session->data().channelLoaded(ChannelId(magnitude));
		if (bool(chat) == bool(channel)) return;
		peer = chat
			? peerFromChat(ChatId(magnitude))
			: peerFromChannel(ChannelId(magnitude));
	}

	const auto history = session->data().history(peer);
	const auto thread = not_null<Data::Thread*>(
		static_cast<Data::Thread*>(history.operator->()));
	auto action = Api::SendAction(thread);
	const auto markupValue = effect.value(QStringLiteral("reply_markup"));
	if (!markupValue.isUndefined()) {
		auto markup = ParsePluginReplyMarkup(markupValue);
		if (!markup) return;
		action.options.replyMarkup = std::make_shared<MTPReplyMarkup>(
			std::move(*markup));
	}
	const auto replyTo = effect.value(QStringLiteral("replyToMsg"));
	if (!replyTo.isUndefined() && !replyTo.isNull()) {
		const auto id = SafeJsonInteger(replyTo);
		if (!id || *id <= 0 || *id > INT_MAX) return;
		action.replyTo.messageId = FullMsgId(peer, MsgId(*id));
	}
	const auto replyToTop = effect.value(QStringLiteral("replyToTopMsg"));
	if (!replyToTop.isUndefined() && !replyToTop.isNull()) {
		const auto id = SafeJsonInteger(replyToTop);
		if (!id || *id <= 0 || *id > INT_MAX || !action.replyTo.messageId) return;
		action.replyTo.topicRootId = MsgId(*id);
	}
	if (const auto notify = effect.value(QStringLiteral("notify")); !notify.isUndefined()) {
		if (!notify.isBool()) return;
		action.options.silent = !notify.toBool();
	}
	const auto scheduled = effect.value(QStringLiteral("scheduleDate"));
	if (!scheduled.isUndefined() && !scheduled.isNull()) {
		const auto date = SafeJsonInteger(scheduled);
		if (!date || *date < 0 || *date > INT_MAX) return;
		action.options.scheduled = TimeId(*date);
	}
	const auto stars = effect.value(QStringLiteral("stars"));
	if (!stars.isUndefined() && !stars.isNull()) {
		const auto value = SafeJsonInteger(stars);
		if (!value || *value < 0 || *value > INT_MAX) return;
		action.options.starsApproved = int(*value);
	}
	const auto shortcut = effect.value(QStringLiteral("quick_reply_shortcut_id"));
	if (!shortcut.isUndefined() && !shortcut.isNull()) {
		const auto value = SafeJsonInteger(shortcut);
		if (!value || *value < 0 || *value > INT_MAX) return;
		action.options.shortcutId = BusinessShortcutId(*value);
	}
	const auto invertMedia = effect.value(QStringLiteral("invert_media"));
	if (!invertMedia.isUndefined()) {
		if (!invertMedia.isBool()) return;
		action.options.invertCaption = invertMedia.toBool();
	}
	const auto repeat = effect.value(QStringLiteral("scheduleRepeatPeriod"));
	if (!repeat.isUndefined() && !repeat.isNull()) {
		const auto period = SafeJsonInteger(repeat);
		if (!period || *period < 0 || *period > INT_MAX
			|| !action.options.scheduled) return;
		action.options.scheduleRepeatPeriod = crl::time(*period);
	}
	const auto effectId = effect.value(QStringLiteral("effect_id"));
	if (!effectId.isUndefined() && !effectId.isNull()) {
		const auto id = SafeJsonInteger(effectId);
		if (!id || *id < 0) return;
		action.options.effectId = EffectId(*id);
	}
	auto list = Storage::PrepareMediaList(QStringList{ path },
		st::sendMediaPreviewSize, session->user()->isPremium());
	if (list.error != ::Ui::PreparedList::Error::None || list.files.empty()) {
		return;
	}
	auto &file = list.files.front();
	if (mediaType == QStringLiteral("document")) {
		file.type = ::Ui::PreparedFile::Type::File;
	}
	if (mediaType == QStringLiteral("photo")) {
		const auto highQuality = effect.value(QStringLiteral("high_quality"));
		if (!highQuality.isUndefined() && !highQuality.isBool()) return;
		file.sendLargePhotos = highQuality.toBool();
	}
	const auto spoilers = effect.value(QStringLiteral("hasMediaSpoilers"));
	if (!spoilers.isUndefined() && !spoilers.isBool()) return;
	file.spoiler = spoilers.toBool();
	const auto ttl = effect.value(QStringLiteral("ttl"));
	if (!ttl.isUndefined() && !ttl.isNull()) {
		const auto seconds = SafeJsonInteger(ttl);
		if (!seconds || *seconds <= 0 || *seconds > INT_MAX
			|| action.options.scheduled) return;
		file.ttlSeconds = crl::time(*seconds);
	}
	file.caption.text = captionValue.toString();
	const auto entitiesValue = effect.value(QStringLiteral("entities"));
	if (!entitiesValue.isUndefined() && !entitiesValue.isArray()) return;
	if (!AppendTextEntities(file.caption, entitiesValue.toArray())) return;
	const auto nativeType = (mediaType == QStringLiteral("document"))
		? SendMediaType::File
		: (mediaType == QStringLiteral("audio"))
		? SendMediaType::Audio
		: SendMediaType::Photo;
	session->api().sendFiles(std::move(list), nativeType, nullptr,
		std::move(action));
}

void ApplyEditMessageEffect(const QJsonObject &effect) {
	const auto peerValue = SafeJsonInteger(effect.value(QStringLiteral("peer")));
	const auto messageValue = SafeJsonInteger(effect.value(QStringLiteral("message_id")));
	const auto textValue = effect.value(QStringLiteral("text"));
	const auto pathValue = effect.value(QStringLiteral("file_path"));
	const auto withSpoiler = effect.value(QStringLiteral("with_spoiler"));
	const auto hasText = textValue.isString();
	const auto hasPath = pathValue.isString() && !pathValue.toString().isEmpty();
	if (!peerValue || !*peerValue || !messageValue || *messageValue <= 0
		|| (!hasText && !hasPath)
		|| (!textValue.isUndefined() && !textValue.isNull() && !hasText)
		|| (!pathValue.isUndefined() && !pathValue.isNull()
			&& !pathValue.isString())
		|| (!withSpoiler.isUndefined() && !withSpoiler.isBool())
		|| !Core::App().domain().started()) {
		return;
	}
	const auto path = hasPath ? pathValue.toString() : QString();
	if (hasPath) {
		const auto info = QFileInfo(path);
		if (!info.exists() || !info.isFile() || !info.isReadable()) return;
	}

	auto session = static_cast<Main::Session*>(nullptr);
	const auto accountValue = effect.value(QStringLiteral("account"));
	if (accountValue.isNull() || accountValue.isUndefined()) {
		session = Core::App().domain().active().maybeSession();
	} else if (const auto index = SafeJsonInteger(accountValue);
			index && *index >= 0 && *index <= INT_MAX) {
		for (const auto &[accountIndex, account] : Core::App().domain().accounts()) {
			if (accountIndex == *index && account) {
				session = account->maybeSession();
				break;
			}
		}
	} else {
		return;
	}
	if (!session) return;

	const auto rawPeer = *peerValue;
	const auto magnitude = static_cast<quint64>(rawPeer < 0 ? -rawPeer : rawPeer);
	auto peer = PeerId();
	if (rawPeer > 0) {
		peer = peerFromUser(UserId(magnitude));
		if (!session->data().peerLoaded(peer)) return;
	} else {
		const auto chat = session->data().chatLoaded(ChatId(magnitude));
		const auto channel = session->data().channelLoaded(ChannelId(magnitude));
		if (bool(chat) == bool(channel)) return;
		peer = chat
			? peerFromChat(ChatId(magnitude))
			: peerFromChannel(ChannelId(magnitude));
	}
	const auto item = session->data().message(peer, MsgId(*messageValue));
	if (!item) return;

	auto caption = TextWithTags();
	if (hasText) {
		caption.text = textValue.toString();
		const auto entities = effect.value(QStringLiteral("entities"));
		if (!entities.isUndefined() && !entities.isArray()) return;
		if (!AppendTextEntities(caption, entities.toArray())) return;
	} else {
		const auto current = item->originalText();
		caption.text = current.text;
		caption.tags = TextUtilities::ConvertEntitiesToTextTags(current.entities);
	}
	const auto spoilered = withSpoiler.toBool();
	if (hasPath) {
		auto list = Storage::PrepareMediaList(QStringList{ path },
			st::sendMediaPreviewSize, session->user()->isPremium());
		if (list.error != ::Ui::PreparedList::Error::None || list.files.empty()) return;
		auto &file = list.files.front();
		const auto type = (file.type == ::Ui::PreparedFile::Type::Photo
			|| file.type == ::Ui::PreparedFile::Type::Video)
			? SendMediaType::Photo
			: SendMediaType::File;
		if (type == SendMediaType::File) {
			file.type = ::Ui::PreparedFile::Type::File;
		}
		file.spoiler = spoilered;
		const auto accountIndex = [&] {
			for (const auto &[index, account] : Core::App().domain().accounts()) {
				if (account && account->maybeSession() == session) {
					return index;
				}
			}
			return -1;
		}();
		if (accountIndex < 0) return;
		const auto preparedType = file.type;
		auto preparedCaption = std::move(caption);
		const auto preparedSpoiler = file.spoiler;
		const auto preparedTtl = file.ttlSeconds;
		const auto messageId = MsgId(*messageValue);
		const auto workingDirectory = cWorkingDir();
		auto submit = [accountIndex, peer, messageId, type, preparedType,
			preparedCaption, preparedSpoiler, preparedTtl](
				::Ui::PreparedList &&prepared) mutable {
			auto currentSession = static_cast<Main::Session*>(nullptr);
			for (const auto &[index, account] : Core::App().domain().accounts()) {
				if (index == accountIndex && account) {
					currentSession = account->maybeSession();
					break;
				}
			}
			if (!currentSession || prepared.files.empty()) return;
			const auto item = currentSession->data().message(peer, messageId);
			if (!item) return;
			auto &preparedFile = prepared.files.front();
			preparedFile.type = preparedType;
			preparedFile.caption = preparedCaption;
			preparedFile.spoiler = preparedSpoiler;
			preparedFile.ttlSeconds = preparedTtl;
			const auto thread = not_null<Data::Thread*>(
				static_cast<Data::Thread*>(item->history().operator->()));
			auto editAction = Api::SendAction(thread);
			editAction.replaceMediaOf = messageId;
			currentSession->api().editMedia(std::move(prepared), type,
				std::move(preparedCaption), editAction);
		};
		const auto dispatch = Ayu::Plugins::PrepareOutgoingMedia(
			workingDirectory,
			accountIndex,
			std::move(list),
			st::sendMediaPreviewSize,
			session->user()->isPremium(),
			[submit](bool ok, ::Ui::PreparedList &&prepared) mutable {
				if (!ok) {
					qWarning() << "Plugin media hook failed while replacing message media";
					return;
				}
				submit(std::move(prepared));
			});
		if (dispatch == Ayu::Plugins::MediaHookDispatch::Queued) {
			return;
		} else if (dispatch == Ayu::Plugins::MediaHookDispatch::Failed) {
			qWarning() << "Could not dispatch plugin media hook while replacing message media";
			return;
		}
		submit(std::move(list));
	} else {
		auto entities = TextWithEntities{
			caption.text,
			TextUtilities::ConvertTextTagsToEntities(caption.tags)
		};
		Api::EditTextMessage(
			not_null<HistoryItem*>(item),
			entities,
			Data::WebPageDraft(),
			Api::SendOptions(),
			nullptr,
			nullptr,
			spoilered);
	}
}

void ApplyFileLoaderEffect(const QJsonObject &effect) {
	const auto action = effect.value(QStringLiteral("action")).toString();
	const auto accountValue = SafeJsonInteger(
		effect.value(QStringLiteral("account")));
	const auto documentValue = effect.value(QStringLiteral("document_id"));
	const auto pathValue = effect.value(QStringLiteral("file_path"));
	auto documentId = qint64(0);
	auto documentOk = false;
	if (documentValue.isString()) {
		documentId = documentValue.toString().toLongLong(&documentOk);
	}
	if ((action != QStringLiteral("load")
			&& action != QStringLiteral("cancel"))
		|| !accountValue || *accountValue < 0 || *accountValue > INT_MAX
		|| !documentOk || documentId <= 0
		|| !Core::App().domain().started()) {
		return;
	}
	auto session = static_cast<Main::Session*>(nullptr);
	for (const auto &[accountIndex, account] : Core::App().domain().accounts()) {
		if (accountIndex == int(*accountValue) && account) {
			session = account->maybeSession();
			break;
		}
	}
	if (!session) return;
	const auto document = session->data().document(DocumentId(documentId));
	if (action == QStringLiteral("cancel")) {
		FileLoaderWatches().remove(QStringLiteral("%1:%2").arg(*accountValue)
			.arg(documentId));
		document->cancel();
		return;
	}
	if (!pathValue.isString()) return;
	const auto path = QDir::cleanPath(pathValue.toString());
	const auto info = QFileInfo(path);
	if (path.isEmpty() || !info.isAbsolute() || info.fileName().isEmpty()
		|| !info.dir().mkpath(QStringLiteral("."))) {
		return;
	}
	const auto watchKey = QStringLiteral("%1:%2").arg(*accountValue)
		.arg(documentId);
	if (FileLoaderWatches().contains(watchKey)) return;
	const auto generation = NextFileLoaderGeneration();
	FileLoaderWatches().insert(watchKey, generation);
	const auto fileName = info.fileName();
	document->save(Data::FileOrigin(), path, LoadFromCloudOrLocal, true);
	CheckFileLoaderCompletion(int(*accountValue), documentId,
		path, fileName, watchKey, generation);
}

} // namespace

Worker::Worker(QObject *parent) : QObject(parent) {
	_process.setProcessChannelMode(QProcess::SeparateChannels);
	QObject::connect(&_process, &QProcess::readyReadStandardOutput, this, [this] {
		readOutput();
	});
	// Consume stderr so logging from a plugin cannot fill the pipe and stall it.
	QObject::connect(&_process, &QProcess::readyReadStandardError, this, [this] {
		_process.readAllStandardError();
	});
	QObject::connect(&_process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError) {
		abort(_process.errorString());
	});
	QObject::connect(&_process, qOverload<int, QProcess::ExitStatus>(&QProcess::finished),
		this, [this](int, QProcess::ExitStatus) {
			failAll(QStringLiteral("Plugin worker exited"));
		});
}

Worker::~Worker() {
	QObject::disconnect(&_process, nullptr, this, nullptr);
	stop();
}

bool Worker::start(const QString &python, const QString &script, const QString &registry) {
	if (_process.state() != QProcess::NotRunning || python.isEmpty() || script.isEmpty() || registry.isEmpty()) {
		return false;
	}
	_buffer.clear();
	_process.setProgram(python);
	_process.setArguments({QStringLiteral("-u"), script, QStringLiteral("--registry"), registry});
	auto environment = QProcessEnvironment::systemEnvironment();
	environment.insert(QStringLiteral("AYUGRAM_DESKTOP_HOST_PID"),
		QString::number(QCoreApplication::applicationPid()));
	_process.setProcessEnvironment(environment);
	_process.start();
	return true;
}

bool Worker::running() const {
	return _process.state() == QProcess::Running;
}

bool Worker::active() const {
	return _process.state() != QProcess::NotRunning;
}

bool Worker::request(QJsonObject message, Callback callback, int timeoutMs) {
	if (_process.state() == QProcess::NotRunning || !callback || timeoutMs <= 0
		|| _pending.size() >= kMaxPendingRequests || _nextRequest == INT_MAX) {
		return false;
	}
	const auto id = ++_nextRequest;
	message.insert(QStringLiteral("request_id"), id);
	auto bytes = QJsonDocument(message).toJson(QJsonDocument::Compact);
	bytes.append('\n');
	_pending.emplace(id, std::move(callback));
	if (_process.write(bytes) != bytes.size()) {
		abort(QStringLiteral("Could not write to plugin worker"));
		// abort() delivered the callback; a true return means it was consumed.
		return true;
	}
	QTimer::singleShot(timeoutMs, this, [this, id] {
		if (_pending.find(id) != _pending.end()) {
			abort(QStringLiteral("Plugin worker timed out"));
		}
	});
	return true;
}

bool Worker::scheduleUiCallback(const QString &callbackId, int delayMs) {
	if (callbackId.isEmpty() || delayMs < 0 || _uiCallbacks.contains(callbackId)) {
		return false;
	}
	const auto timer = new QTimer(this);
	timer->setSingleShot(true);
	_uiCallbacks.insert(callbackId, timer);
	QObject::connect(timer, &QTimer::timeout, this, [this, callbackId, timer] {
		if (_uiCallbacks.value(callbackId) != timer) {
			return;
		}
		_uiCallbacks.remove(callbackId);
		timer->deleteLater();
		if (!request({
			{QStringLiteral("op"), QStringLiteral("ui_callback")},
			{QStringLiteral("callback_id"), callbackId},
		}, [](QJsonObject response) {
			if (!response.value(QStringLiteral("ok")).toBool()) {
				qWarning() << "Plugin UI callback failed:"
					<< response.value(QStringLiteral("error")).toString();
			}
		})) {
			qWarning() << "Could not dispatch plugin UI callback" << callbackId;
		}
	});
	timer->start(delayMs);
	return true;
}

void Worker::cancelUiCallback(const QString &callbackId) {
	const auto timer = _uiCallbacks.take(callbackId);
	if (!timer) return;
	timer->stop();
	timer->deleteLater();
}

void Worker::readOutput() {
	_buffer += _process.readAllStandardOutput();
	while (true) {
		const auto end = _buffer.indexOf('\n');
		if (end < 0) {
			if (_buffer.size() > kMaxResponseBytes) {
				abort(QStringLiteral("Plugin worker response too large"));
			}
			return;
		}
		if (end > kMaxResponseBytes) {
			abort(QStringLiteral("Plugin worker response too large"));
			return;
		}
		const auto line = _buffer.left(end);
		_buffer.remove(0, end + 1);
		auto error = QJsonParseError();
		const auto parsed = QJsonDocument::fromJson(line, &error);
		if (error.error != QJsonParseError::NoError || !parsed.isObject()) {
			abort(QStringLiteral("Invalid response from plugin worker"));
			return;
		}
		const auto response = parsed.object();
		if (response.contains(QStringLiteral("event"))) {
			if (response.value(QStringLiteral("event")).toString()
					!= QStringLiteral("effects")
				|| !response.value(QStringLiteral("effects")).isArray()) {
				abort(QStringLiteral("Invalid asynchronous event from plugin worker"));
				return;
			}
			ApplyEffects(this, response);
			continue;
		}
		const auto id = response.value(QStringLiteral("request_id")).toInt(-1);
		const auto found = _pending.find(id);
		if (found == _pending.end()) {
			abort(QStringLiteral("Unexpected plugin worker response"));
			return;
		}
		auto callback = std::move(found->second);
		_pending.erase(found);
		ApplyEffects(this, response);
		const auto guard = QPointer<Worker>(this);
		callback(response);
		if (!guard) {
			return;
		}
	}
}

void Worker::failAll(const QString &error) {
	const auto callbackIds = _uiCallbacks.keys();
	for (const auto &callbackId : callbackIds) {
		cancelUiCallback(callbackId);
	}
	auto pending = std::move(_pending);
	_pending.clear();
	for (auto &[id, callback] : pending) {
		callback(Error(error));
	}
}

void Worker::abort(const QString &error) {
	if (_process.state() != QProcess::NotRunning) {
		_process.kill();
	}
	_buffer.clear();
	failAll(error);
}

void Worker::stop() {
	const auto callbackIds = _uiCallbacks.keys();
	for (const auto &callbackId : callbackIds) {
		cancelUiCallback(callbackId);
	}
	if (_process.state() == QProcess::NotRunning) {
		failAll(QStringLiteral("Plugin worker stopped"));
		return;
	}
	if (_process.state() == QProcess::Starting && !_process.waitForStarted(1000)) {
		abort(QStringLiteral("Plugin worker did not start before shutdown"));
		return;
	}
	auto bytes = QJsonDocument(QJsonObject{{QStringLiteral("op"), QStringLiteral("shutdown")}})
		.toJson(QJsonDocument::Compact);
	bytes.append('\n');
	if (_process.write(bytes) != bytes.size()) {
		abort(QStringLiteral("Could not request plugin shutdown"));
		return;
	}
	_process.closeWriteChannel();
	if (!_process.waitForFinished(3000)) {
		_process.kill();
		_process.waitForFinished(1000);
	}
	_buffer.clear();
	failAll(QStringLiteral("Plugin worker stopped"));
}

} // namespace Ayu::Plugins
