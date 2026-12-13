// This file is part of AyuGram Desktop.
//
// Copyright (C) 2019-2026 The AyuGram Authors.
// Licensed under GPL-3.0-or-later.

#include <QtCore/QByteArray>
#include <QtCore/QFile>
#include <QtCore/QRegularExpression>
#include <QtCore/QXmlStreamReader>
#include <QtGui/QColor>
#include <QtGui/QGuiApplication>
#include <QtGui/QImage>
#include <QtGui/QPainter>
#include <QtSvg/QSvgRenderer>

#include <cstdio>
#include <cstdlib>
#include <string>

#ifdef Q_OS_WIN
#include <fcntl.h>
#include <io.h>
#endif

namespace {

constexpr auto kMaxInputBytes = 8 * 1024 * 1024;
constexpr auto kMaxEdge = 4096;
constexpr auto kMaxPixels = 16'777'216;
constexpr auto kMaxXmlNodes = 100'000;
constexpr auto kMaxXmlDepth = 128;

bool Fail(const char *message) {
	fprintf(stderr, "%s\n", message);
	return false;
}

bool SafeSvg(const QByteArray &data) {
	auto xml = QXmlStreamReader(data);
	auto nodes = 0;
	auto depth = 0;
	auto sawRoot = false;
	const auto externalUrl = QRegularExpression(
		R"re(url\(\s*['\"]?([^'\")\s]+))re",
		QRegularExpression::CaseInsensitiveOption);
	while (!xml.atEnd()) {
		const auto token = xml.readNext();
		if (token == QXmlStreamReader::DTD
			|| token == QXmlStreamReader::EntityReference) {
			return Fail("SVG document types and entities are not supported");
		} else if (token == QXmlStreamReader::StartElement) {
			if (++nodes > kMaxXmlNodes || ++depth > kMaxXmlDepth) {
				return Fail("SVG document exceeds the complexity limit");
			}
			if (!sawRoot) {
				sawRoot = true;
				if (xml.name() != u"svg") {
					return Fail("Asset is not an SVG document");
				}
			}
			for (const auto &attribute : xml.attributes()) {
				const auto name = attribute.name().toString().toLower();
				const auto value = attribute.value().toString().trimmed();
				if (name == u"href" && !value.isEmpty()
					&& !value.startsWith(u"data:image/", Qt::CaseInsensitive)) {
					return Fail("External SVG resources are not supported");
				}
				auto matches = externalUrl.globalMatch(value);
				while (matches.hasNext()) {
					const auto target = matches.next().captured(1);
					if (!target.startsWith(u"#")
						&& !target.startsWith(u"data:image/", Qt::CaseInsensitive)) {
						return Fail("External SVG resources are not supported");
					}
				}
			}
		} else if (token == QXmlStreamReader::Characters
			&& xml.isCharacters()) {
			const auto text = xml.text().toString();
			if (text.contains(u"@import", Qt::CaseInsensitive)) {
				return Fail("External SVG resources are not supported");
			}
			auto matches = externalUrl.globalMatch(text);
			while (matches.hasNext()) {
				const auto target = matches.next().captured(1);
				if (!target.startsWith(u"#")
					&& !target.startsWith(u"data:image/", Qt::CaseInsensitive)) {
					return Fail("External SVG resources are not supported");
				}
			}
		} else if (token == QXmlStreamReader::EndElement) {
			--depth;
		}
	}
	if (xml.hasError() || !sawRoot || depth != 0) {
		return Fail("SVG document is malformed");
	}
	return true;
}

bool ParseDimension(const char *text, int *value) {
	if (!text || !*text) return false;
	char *end = nullptr;
	const auto parsed = std::strtol(text, &end, 10);
	if (!end || *end != '\0' || parsed < 0 || parsed > kMaxEdge) return false;
	*value = int(parsed);
	return true;
}

bool ParseTint(const char *text, QColor *color, bool *enabled) {
	if (!text || std::string(text) == "none") {
		*enabled = false;
		return true;
	}
	const auto bytes = QByteArray::fromHex(text);
	if (bytes.size() != 4) return false;
	const auto value = (quint32(quint8(bytes[0])) << 24)
		| (quint32(quint8(bytes[1])) << 16)
		| (quint32(quint8(bytes[2])) << 8)
		| quint32(quint8(bytes[3]));
	*color = QColor::fromRgba(value);
	*enabled = true;
	return true;
}

void Tint(QImage *image, const QColor &color) {
	for (auto y = 0; y != image->height(); ++y) {
		auto row = reinterpret_cast<QRgb*>(image->scanLine(y));
		for (auto x = 0; x != image->width(); ++x) {
			const auto alpha = (qAlpha(row[x]) * color.alpha() + 127) / 255;
			row[x] = qPremultiply(qRgba(
				color.red(), color.green(), color.blue(), alpha));
		}
	}
}

} // namespace

int main(int argc, char **argv) {
#ifdef Q_OS_WIN
	_setmode(_fileno(stdout), _O_BINARY);
#endif
	qputenv("QT_QPA_PLATFORM", QByteArray("offscreen"));
	const auto application = QGuiApplication(argc, argv);
	Q_UNUSED(application);
	if (argc != 6) {
		Fail("Usage: ayu_plugin_asset_renderer INPUT.svg WIDTH HEIGHT TINT|none SCALE");
		return 2;
	}
	int width = 0, height = 0;
	QColor tint;
	auto tintEnabled = false;
	char *scaleEnd = nullptr;
	const auto scale = std::strtod(argv[5], &scaleEnd);
	if (!ParseDimension(argv[2], &width)
		|| !ParseDimension(argv[3], &height)
		|| (!width && !height && scale == 0)
		|| !scaleEnd || *scaleEnd != '\0'
		|| !(scale > 0.0 && scale <= 16.0)
		|| !ParseTint(argv[4], &tint, &tintEnabled)) {
		Fail("Invalid SVG rendering options");
		return 2;
	}
	auto file = QFile(QString::fromLocal8Bit(argv[1]));
	if (!file.open(QIODevice::ReadOnly)
		|| file.size() <= 0 || file.size() > kMaxInputBytes) {
		Fail("SVG file is missing or exceeds the 8 MiB limit");
		return 2;
	}
	const auto data = file.readAll();
	if (data.size() != file.size() || !SafeSvg(data)) return 2;
	auto renderer = QSvgRenderer(data);
	if (!renderer.isValid()) {
		Fail("QtSvg could not load the SVG document");
		return 2;
	}
	auto size = renderer.defaultSize();
	if (size.isEmpty()) size = renderer.viewBoxF().size().toSize();
	if (size.isEmpty()) size = QSize(128, 128);
	if (!width && !height) {
		width = qRound(size.width() * scale);
		height = qRound(size.height() * scale);
	} else if (!width) {
		width = qRound(qreal(size.width()) * height / size.height());
	} else if (!height) {
		height = qRound(qreal(size.height()) * width / size.width());
	}
	if (width < 1 || height < 1 || width > kMaxEdge || height > kMaxEdge
		|| qint64(width) * height > kMaxPixels) {
		Fail("Requested SVG bitmap exceeds the Desktop pixel limit");
		return 2;
	}
	auto image = QImage(width, height, QImage::Format_ARGB32_Premultiplied);
	image.fill(Qt::transparent);
	{
		auto painter = QPainter(&image);
		painter.setRenderHint(QPainter::Antialiasing);
		painter.setRenderHint(QPainter::SmoothPixmapTransform);
		renderer.render(&painter, QRectF(0, 0, width, height));
	}
	if (tintEnabled) Tint(&image, tint);
	image = image.convertToFormat(QImage::Format_RGBA8888);
	auto header = QByteArray("AYSVG1", 6);
	for (const auto dimension : { width, height }) {
		header.append(char((dimension >> 24) & 0xFF));
		header.append(char((dimension >> 16) & 0xFF));
		header.append(char((dimension >> 8) & 0xFF));
		header.append(char(dimension & 0xFF));
	}
	if (fwrite(header.constData(), 1, size_t(header.size()), stdout)
		!= size_t(header.size())
		|| fwrite(image.constBits(), 1, size_t(image.sizeInBytes()), stdout)
			!= size_t(image.sizeInBytes())) {
		return 3;
	}
	return fflush(stdout) == 0 ? 0 : 3;
}
