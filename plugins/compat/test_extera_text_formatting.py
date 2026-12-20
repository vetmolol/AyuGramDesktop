import unittest

from android_telegram import install_modules
install_modules()

from extera_utils.text_formatting import (HTML, Markdown, Parser, RawEntity,
	TLEntityType, add_surrogates, parse_text, remove_surrogates, replace_once,
	BOLD_DELIM, MARKDOWN_RE, ESCAPED_MARKDOWN_RE, MARKDOWN_ESCAPABLE_CHARS)


class ExteraTextFormattingTests(unittest.TestCase):
	def test_sdk_markdown_constants_are_exported(self):
		self.assertEqual(BOLD_DELIM, "*")
		self.assertEqual(MARKDOWN_ESCAPABLE_CHARS, "\\_*[]()~`|>!")
		self.assertTrue(MARKDOWN_RE.search("*bold*"))
		self.assertEqual(ESCAPED_MARKDOWN_RE.search(r"\*bold").group(1), "*")

	def test_html_parse_returns_sdk_raw_entities_with_utf16_offsets(self):
		parsed = HTML.parse("<b>😀x</b>")
		self.assertEqual(parsed["message"], "😀x")
		self.assertEqual(len(parsed["entities"]), 1)
		entity = parsed["entities"][0]
		self.assertEqual((entity.type, entity.offset, entity.length),
			(TLEntityType.BOLD, 0, 3))
		self.assertEqual(TLEntityType.from_(entity.to_tlrpc_object()), TLEntityType.BOLD)

	def test_parse_text_returns_tlrpc_objects_and_caption_key(self):
		parsed = parse_text("**bold**", "Markdown", is_caption=True)
		self.assertEqual(parsed["caption"], "bold")
		self.assertNotIn("message", parsed)
		self.assertEqual(parsed["entities"][0].kind, "bold")

	def test_raw_entity_round_trip_to_html(self):
		entity = RawEntity(TLEntityType.TEXT_LINK, 0, 4, url="https://example.test")
		self.assertEqual(HTML.unparse("site", [entity]),
			'<a href="https://example.test">site</a>')

	def test_markdown_parser_accepts_strict_argument(self):
		self.assertEqual(Markdown.parse("**bold**", strict=True)["message"], "bold")

	def test_markdown_escape_and_quote_helpers_match_sdk_contract(self):
		protected, escaped = Markdown.protect_escaped_chars(r"a\*b \> c")
		self.assertEqual(protected, "a\uE0000\uE001b \uE0001\uE001 c")
		self.assertEqual(Markdown.restore_escaped_chars(protected, escaped),
			"a*b > c")
		self.assertEqual(Markdown.escape_and_create_quotes(
			"> quoted & text\nplain <", strict=True),
			"<blockquote>quoted &amp; text</blockquote>\nplain &lt;")
		self.assertEqual(Markdown.escape_and_create_quotes(
			"**> first\n> last||"),
			"<blockquote expandable>first\nlast</blockquote>")

	def test_sdk_utf16_helpers_and_incremental_parser(self):
		text = "A😀B"
		encoded = add_surrogates(text)
		self.assertEqual(len(encoded), 4)
		self.assertEqual(remove_surrogates(encoded), text)
		self.assertEqual(replace_once("a-b-b", "b", "x", 3), "a-b-x")
		parser = Parser()
		parser.feed(add_surrogates("<b>😀x</b>"))
		parser.close()
		self.assertEqual(remove_surrogates(parser.text), "😀x")
		self.assertEqual((parser.entities[0].offset, parser.entities[0].length),
			(0, 3))


if __name__ == "__main__":
	unittest.main()
