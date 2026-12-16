// This file is part of AyuGram Desktop.
//
// Copyright (C) 2019-2026 The AyuGram Authors.
// Licensed under GPL-3.0-or-later.

#pragma once

#include <QtCore/QByteArray>

#include <zlib.h>

namespace Ayu::Plugins {

inline constexpr auto kMaxPluginLottieBytes = 2 * 1024 * 1024;

[[nodiscard]] inline QByteArray UnpackPluginLottie(const QByteArray &content) {
	if (content.size() < 2
		|| uint8_t(content[0]) != 0x1F
		|| uint8_t(content[1]) != 0x8B) {
		return content;
	}
	if (content.size() > kMaxPluginLottieBytes) return {};
	auto stream = z_stream();
	if (inflateInit2(&stream, MAX_WBITS + 16) != Z_OK) return {};
	auto unpacked = QByteArray(
		kMaxPluginLottieBytes + 1,
		Qt::Uninitialized);
	stream.next_in = reinterpret_cast<Bytef*>(
		const_cast<char*>(content.constData()));
	stream.avail_in = uInt(content.size());
	stream.next_out = reinterpret_cast<Bytef*>(unpacked.data());
	stream.avail_out = uInt(unpacked.size());
	const auto status = inflate(&stream, Z_FINISH);
	const auto size = stream.total_out;
	const auto ended = (status == Z_STREAM_END);
	inflateEnd(&stream);
	if (!ended || size > kMaxPluginLottieBytes) return {};
	unpacked.resize(qsizetype(size));
	return unpacked;
}

} // namespace Ayu::Plugins
