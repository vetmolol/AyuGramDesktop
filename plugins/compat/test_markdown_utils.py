import unittest

from android_telegram import install_modules
install_modules()

from markdown_utils import TLEntityType, parse_markdown


class MarkdownUtilsTests(unittest.TestCase):
	def test_exteragram_markers_and_utf16_offsets(self):
		parsed = parse_markdown("😀 *bold* _italic_ __underline__ ~strike~ ||spoiler||")
		self.assertEqual(parsed.text, "😀 bold italic underline strike spoiler")
		self.assertEqual(
			[(entity.type, entity.offset, entity.length) for entity in parsed.entities],
			[
				(TLEntityType.BOLD, 3, 4),
				(TLEntityType.ITALIC, 8, 6),
				(TLEntityType.UNDERLINE, 15, 9),
				(TLEntityType.STRIKETHROUGH, 25, 6),
				(TLEntityType.SPOILER, 32, 7),
			],
		)

	def test_links_custom_emoji_and_code_language(self):
		parsed = parse_markdown("[docs](https://example.test) [🙂](42) ```py\nprint(1)\n```")
		self.assertEqual(parsed.text, "docs 🙂 print(1)\n")
		self.assertEqual(
			[(entity.type, entity.offset, entity.length) for entity in parsed.entities],
			[
				(TLEntityType.TEXT_LINK, 0, 4),
				(TLEntityType.CUSTOM_EMOJI, 5, 2),
				(TLEntityType.PRE, 8, 8),
			],
		)
		self.assertEqual(parsed.entities[0].url, "https://example.test")
		self.assertEqual(parsed.entities[1].document_id, 42)
		self.assertEqual(parsed.entities[2].language, "py")
		self.assertEqual(parsed.entities[1].to_tlrpc_object().kind, "custom_emoji")


if __name__ == "__main__":
	unittest.main()
