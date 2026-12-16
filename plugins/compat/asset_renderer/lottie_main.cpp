// This file is part of AyuGram Desktop.
//
// Copyright (C) 2019-2026 The AyuGram Authors.
// Licensed under GPL-3.0-or-later.

#include <QtCore/QFile>

#include "ayu/plugins/lottie_utils.h"
#include <tlottie.h>

#include <cstdio>
#include <cstdlib>
#include <memory>
#include <string>
#include <vector>

#ifdef Q_OS_WIN
#include <fcntl.h>
#include <io.h>
#endif

namespace {

constexpr auto kMaxInputBytes = 2 * 1024 * 1024;
constexpr auto kMaxEdge = 4096;
constexpr auto kMaxPixels = 16'777'216;

bool Fail(const char *message) {
	fprintf(stderr, "%s\n", message);
	return false;
}

bool WriteUint32(uint32_t value) {
	const char bytes[4] = {
		char((value >> 24) & 0xFF),
		char((value >> 16) & 0xFF),
		char((value >> 8) & 0xFF),
		char(value & 0xFF),
	};
	return fwrite(bytes, 1, sizeof(bytes), stdout) == sizeof(bytes);
}

} // namespace

int main(int argc, char **argv) {
#ifdef Q_OS_WIN
	_setmode(_fileno(stdout), _O_BINARY);
#endif
	if (argc != 5) {
		return Fail("usage: lottie_renderer <path> <width> <height> <frame>"), 2;
	}
	const auto width = strtol(argv[2], nullptr, 10);
	const auto height = strtol(argv[3], nullptr, 10);
	const auto frame = strtol(argv[4], nullptr, 10);
	if (width < 1 || width > kMaxEdge || height < 1 || height > kMaxEdge
		|| width * height > kMaxPixels || frame < 0) {
		return Fail("requested Lottie frame dimensions or index are out of range"), 2;
	}
	auto file = QFile(QString::fromLocal8Bit(argv[1]));
	if (!file.open(QIODevice::ReadOnly)) {
		return Fail("could not read Lottie asset"), 1;
	} else if (file.size() <= 0 || file.size() > kMaxInputBytes) {
		return Fail("Lottie asset exceeds the 2 MiB input limit"), 1;
	}
	const auto content = Ayu::Plugins::UnpackPluginLottie(file.readAll());
	if (content.isEmpty()) {
		return Fail("invalid or oversized compressed Lottie asset"), 1;
	}
	const auto text = content.toStdString();
	auto instance = std::unique_ptr<TLottieInstance, decltype(&tlottie_drop)>(
		tlottie_new_with_options(
			reinterpret_cast<const uint8_t*>(text.data()),
			text.size(),
			TLOTTIE_FITZ_NONE,
			nullptr,
			0,
			nullptr,
			0,
			TLOTTIE_CHANNEL_RGBA),
		tlottie_drop);
	if (!instance || tlottie_frame_count(instance.get()) <= 0) {
		return Fail("invalid or unsupported Lottie asset"), 1;
	}
	const auto frames = tlottie_frame_count(instance.get());
	const auto frame_rate = tlottie_frame_rate(instance.get());
	auto pixels = std::vector<uint32_t>(size_t(width * height));
	if (tlottie_render(
			instance.get(),
			float(frame % long(frames)),
			uint32_t(width),
			uint32_t(height),
			pixels.data(),
			pixels.size(),
			1) != TLOTTIE_OK) {
		return Fail("tlottie failed to render this frame"), 1;
	}
	if (fwrite("AYLTT1", 1, 6, stdout) != 6
		|| !WriteUint32(uint32_t(width))
		|| !WriteUint32(uint32_t(height))
		|| !WriteUint32(frames)
		|| !WriteUint32(uint32_t(frame_rate))
		|| fwrite(pixels.data(), sizeof(uint32_t), pixels.size(), stdout)
			!= pixels.size()) {
		return Fail("could not write rendered Lottie frame"), 1;
	}
	return 0;
}
