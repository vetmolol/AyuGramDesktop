import unittest
import tempfile
import os
from concurrent.futures import CancelledError

from client_utils import RequestCallback, account_scope, edit_message, get_account_instance, get_client, get_hook_account, get_queue_by_name, get_send_messages_helper, run_on_queue, send_audio, send_document, send_message, send_photo, send_text, send_video
from desktop_effects import collect_effects
from text_formatting import parse_text


class ClientUtilsTests(unittest.TestCase):
    def test_quick_reply_mutation_requests_serialize(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        requests = []
        request = TLRPC.TL_messages_editQuickReplyShortcut()
        request.shortcut_id = 4; request.shortcut = "hello"
        requests.append((request, "messages.editQuickReplyShortcut",
            {"shortcut_id": 4, "shortcut": "hello"}))
        request = TLRPC.TL_messages_deleteQuickReplyShortcut()
        request.shortcut_id = 4
        requests.append((request, "messages.deleteQuickReplyShortcut",
            {"shortcut_id": 4}))
        request = TLRPC.TL_messages_deleteQuickReplyMessages()
        request.shortcut_id = 4; request.id.add(11); request.id.add(22)
        requests.append((request, "messages.deleteQuickReplyMessages",
            {"shortcut_id": 4, "id": [11, 22]}))
        for request, method, params in requests:
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            self.assertEqual(effects[0]["method"], method)
            self.assertEqual(effects[0]["params"], params)

    def test_quick_reply_requests_serialize(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        requests = []
        request = TLRPC.TL_messages_getQuickReplies()
        request.hash = -8
        requests.append((request, "messages.getQuickReplies", {"hash": "-8"}))
        request = TLRPC.TL_messages_checkQuickReplyShortcut()
        request.shortcut = "hello"
        requests.append((request, "messages.checkQuickReplyShortcut", {"shortcut": "hello"}))
        request = TLRPC.TL_messages_getQuickReplyMessages()
        request.shortcut_id = 4
        request.id.add(11)
        request.id.add(22)
        request.hash = 99
        requests.append((request, "messages.getQuickReplyMessages",
            {"shortcut_id": 4, "id": [11, 22], "hash": "99"}))
        for request, method, params in requests:
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            self.assertEqual(effects[0]["method"], method)
            self.assertEqual(effects[0]["params"], params)

    def test_my_stickers_and_emoji_group_requests_serialize(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        requests = [
            (TLRPC.TL_messages_getMyStickers(),
                "messages.getMyStickers", {"offset_id": "123", "limit": 20}),
            (TLRPC.TL_messages_getEmojiProfilePhotoGroups(),
                "messages.getEmojiProfilePhotoGroups", {"hash": -42}),
            (TLRPC.TL_messages_getEmojiStickerGroups(),
                "messages.getEmojiStickerGroups", {"hash": 77}),
        ]
        requests[0][0].offset_id = 123
        requests[0][0].limit = 20
        requests[1][0].hash = -42
        requests[2][0].hash = 77
        for request, method, params in requests:
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            self.assertEqual(effects[0]["method"], method)
            self.assertEqual(effects[0]["params"], params)

    def test_sticker_collection_requests_serialize_signed_hash(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        for request_class, method in (
                (TLRPC.TL_messages_getAllStickers, "messages.getAllStickers"),
                (TLRPC.TL_messages_getFeaturedStickers, "messages.getFeaturedStickers"),
                (TLRPC.TL_messages_getMaskStickers, "messages.getMaskStickers"),
                (TLRPC.TL_messages_getFavedStickers, "messages.getFavedStickers")):
            request = request_class()
            request.hash = -1234567890123
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            self.assertEqual(effects[0]["method"], method)
            self.assertEqual(effects[0]["params"], {"hash": "-1234567890123"})

    def test_peer_settings_and_emoji_url_requests_serialize(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getPeerSettings()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"], "messages.getPeerSettings")
        self.assertEqual(effects[0]["params"], {"peer": {
            "kind": "user", "id": 55, "access_hash": "987654"}})

        request = TLRPC.TL_messages_getEmojiURL()
        request.lang_code = "ru"
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"], "messages.getEmojiURL")
        self.assertEqual(effects[0]["params"], {"lang_code": "ru"})

    def test_recent_reactions_and_default_history_ttl_request_serialize(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getRecentReactions()
        request.limit = 42
        request.hash = -123456789012345
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"], "messages.getRecentReactions")
        self.assertEqual(effects[0]["params"], {
            "limit": 42, "hash": "-123456789012345"})

        request = TLRPC.TL_messages_getDefaultHistoryTTL()
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"],
            "messages.getDefaultHistoryTTL")
        self.assertEqual(effects[0]["params"], {})

    def test_clear_recent_sticker_and_reaction_requests_serialize(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        for request, method, params in (
                (TLRPC.TL_messages_clearRecentStickers(),
                    "messages.clearRecentStickers", {"attached": True}),
                (TLRPC.TL_messages_clearRecentReactions(),
                    "messages.clearRecentReactions", {})):
            if method == "messages.clearRecentStickers":
                request.attached = True
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            self.assertEqual(effects[0]["method"], method)
            self.assertEqual(effects[0]["params"], params)

    def test_recent_stickers_request_serializes_flags_and_signed_hash(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getRecentStickers()
        request.attached = True
        request.hash = -1234567890123
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"], "messages.getRecentStickers")
        self.assertEqual(effects[0]["params"], {
            "attached": True, "hash": "-1234567890123"})

    def test_dialog_unread_marks_request_serializes_optional_parent(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        def capture(request):
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            self.assertEqual(effects[0]["method"],
                "messages.getDialogUnreadMarks")
            return effects[0]["params"]

        request = TLRPC.TL_messages_getDialogUnreadMarks()
        self.assertEqual(capture(request), {})
        request.parent_peer = TLRPC.TL_inputPeerChannel(77, 123456)
        self.assertEqual(capture(request), {"parent_peer": {
            "kind": "channel", "id": 77, "access_hash": "123456"}})

    def test_saved_dialogs_request_serializes_pagination_and_flags(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getSavedDialogs()
        request.exclude_pinned = True
        request.parent_peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.offset_date = 1700000000
        request.offset_id = 123
        request.offset_peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.limit = 40
        request.hash = -1234567890123
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"], "messages.getSavedDialogs")
        self.assertEqual(effects[0]["params"], {
            "exclude_pinned": True,
            "parent_peer": {"kind": "user", "id": 55,
                "access_hash": "987654"},
            "offset_date": 1700000000,
            "offset_id": 123,
            "limit": 40,
            "hash": "-1234567890123",
            "offset_peer": {"kind": "channel", "id": 77,
                "access_hash": "123456"}})

    def test_saved_dialogs_request_rejects_invalid_page_size(self):
        from android_telegram import install_modules
        from client_utils import send_request
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getSavedDialogs()
        request.limit = 101
        with self.assertRaisesRegex(ValueError, "limit"):
            send_request(request, lambda _response, _error: None, account=2)

    def test_forum_topic_requests_serialize_filters_and_ids(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        def capture(request):
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            return effects[0]

        request = TLRPC.TL_messages_getForumTopics()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.q = "support"
        request.icon_emoji_id = -998877
        request.closed = False
        request.offset_date = 100
        request.offset_id = 200
        request.offset_topic = 300
        request.limit = 50
        effect = capture(request)
        self.assertEqual(effect["method"], "messages.getForumTopics")
        self.assertEqual(effect["params"], {"peer": {
            "kind": "channel", "id": 77, "access_hash": "123456"},
            "q": "support", "icon_emoji_id": "-998877", "closed": False,
            "offset_date": 100, "offset_id": 200, "offset_topic": 300,
            "limit": 50})

        request = TLRPC.TL_messages_getForumTopicsByID()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.topics.add(11)
        request.topics.add(22)
        effect = capture(request)
        self.assertEqual(effect["method"], "messages.getForumTopicsByID")
        self.assertEqual(effect["params"], {"peer": {
            "kind": "channel", "id": 77, "access_hash": "123456"},
            "topics": [11, 22]})

    def test_get_onlines_serializes_peer(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getOnlines()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"], "messages.getOnlines")
        self.assertEqual(effects[0]["params"], {"peer": {
            "kind": "channel", "id": 77, "access_hash": "123456"}})

    def test_edit_chat_admin_serializes_input_user_and_boolean(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_editChatAdmin()
        request.chat_id = 123
        request.user_id = TLRPC.TL_inputUser(55, -987654)
        request.is_admin = True
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"], "messages.editChatAdmin")
        self.assertEqual(effects[0]["params"], {
            "chat_id": 123,
            "user_id": {"kind": "user", "id": 55,
                "access_hash": "-987654"},
            "is_admin": True})

    def test_delete_chat_user_serializes_user_and_revoke_flag(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_deleteChatUser()
        request.chat_id = 123
        request.user_id = TLRPC.TL_inputUser(55, -987654)
        request.revoke_history = True
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"], "messages.deleteChatUser")
        self.assertEqual(effects[0]["params"], {
            "chat_id": 123,
            "user_id": {"kind": "user", "id": 55,
                "access_hash": "-987654"},
            "revoke_history": True})

    def test_get_bot_app_request_serializes_both_input_app_variants(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        def capture(app):
            request = TLRPC.TL_messages_getBotApp()
            request.app = app
            request.hash = -123
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            self.assertEqual(effects[0]["method"], "messages.getBotApp")
            return effects[0]["params"]

        self.assertEqual(capture(TLRPC.TL_inputBotAppID(12, -34)), {
            "app": {"kind": "id", "id": 12, "access_hash": "-34"},
            "hash": "-123"})
        bot = TLRPC.TL_inputUser(55, 987654)
        self.assertEqual(capture(TLRPC.TL_inputBotAppShortName(bot, "weather")), {
            "app": {"kind": "short_name", "bot_id": 55,
                "bot_access_hash": "987654", "short_name": "weather"},
            "hash": "-123"})

    def test_send_inline_bot_result_request_serializes_schema_fields(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendInlineBotResult()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.random_id = 123456
        request.query_id = -777
        request.id = "inline-result"
        request.silent = True
        request.background = True
        request.clear_draft = True
        request.hide_via = True
        request.reply_to = TLRPC.TL_inputReplyToMessage()
        request.reply_to.reply_to_msg_id = 61
        request.reply_to.top_msg_id = 71
        request.schedule_date = 1700000100
        request.send_as = TLRPC.TL_inputPeerChannel(30, 31)
        request.quick_reply_shortcut = TLRPC.TL_inputQuickReplyShortcutId()
        request.quick_reply_shortcut.shortcut_id = 6
        request.allow_paid_stars = 99
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["method"], "messages.sendInlineBotResult")
        params = effects[0]["params"]
        self.assertEqual(params["peer"], {
            "kind": "user", "id": 55, "access_hash": "987654"})
        self.assertEqual(params["query_id"], "-777")
        self.assertEqual(params["random_id"], "123456")
        self.assertEqual(params["id"], "inline-result")
        self.assertEqual(params["reply_to"], {"message_id": 61, "top_id": 71})
        self.assertEqual(params["silent"], True)
        self.assertEqual(params["background"], True)
        self.assertEqual(params["clear_draft"], True)
        self.assertEqual(params["hide_via"], True)
        self.assertEqual(params["schedule_date"], 1700000100)
        self.assertEqual(params["send_as"], {
            "kind": "channel", "id": 30, "access_hash": "31"})
        self.assertEqual(params["quick_reply_shortcut"], {
            "kind": "id", "shortcut_id": 6})
        self.assertEqual(params["allow_paid_stars"], "99")

    def test_send_message_request_preserves_mtproto_send_flags(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = "flagged"
        request.random_id = 123456
        request.no_webpage = True
        request.silent = True
        request.background = True
        request.clear_draft = True
        request.noforwards = True
        request.update_stickersets_order = True
        request.invert_media = True
        request.allow_paid_floodskip = True
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual({key: value for key, value in effects[0]["params"].items()
            if key in {"no_webpage", "silent", "background", "clear_draft",
                "noforwards", "update_stickersets_order", "invert_media",
                "allow_paid_floodskip"}}, {
            "no_webpage": True, "silent": True, "background": True,
            "clear_draft": True, "noforwards": True,
            "update_stickersets_order": True, "invert_media": True,
            "allow_paid_floodskip": True})

    def test_send_media_request_preserves_mtproto_send_flags(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMedia()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.media = TLRPC.TL_inputMediaDocument()
        request.media.id = TLRPC.TL_inputDocument()
        request.media.id.id = 333
        request.media.id.access_hash = -44
        request.media.id.file_reference = b"ref"
        request.message = "flagged media"
        request.random_id = 123456
        request.background = True
        request.clear_draft = True
        request.noforwards = True
        request.update_stickersets_order = True
        request.invert_media = True
        request.allow_paid_floodskip = True
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual({key: value for key, value in effects[0]["params"].items()
            if key in {"silent", "background", "clear_draft", "noforwards",
                "update_stickersets_order", "invert_media",
                "allow_paid_floodskip"}}, {
            "background": True, "clear_draft": True, "noforwards": True,
            "update_stickersets_order": True, "invert_media": True,
            "allow_paid_floodskip": True})

    def test_send_multi_media_request_preserves_mtproto_send_flags(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMultiMedia()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        item = TLRPC.TL_inputSingleMedia()
        item.media = TLRPC.TL_inputMediaDocument()
        item.media.id = TLRPC.TL_inputDocument()
        item.media.id.id = 333
        item.media.id.access_hash = -44
        item.media.id.file_reference = b"ref"
        item.random_id = 456
        item.message = "album"
        request.multi_media.add(item)
        request.silent = True
        request.background = True
        request.clear_draft = True
        request.noforwards = True
        request.update_stickersets_order = True
        request.invert_media = True
        request.allow_paid_floodskip = True
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual({key: value for key, value in effects[0]["params"].items()
            if key in {"silent", "background", "clear_draft", "noforwards",
                "update_stickersets_order", "invert_media",
                "allow_paid_floodskip"}}, {
            "silent": True, "background": True, "clear_draft": True,
            "noforwards": True, "update_stickersets_order": True,
            "invert_media": True, "allow_paid_floodskip": True})

    def test_send_requests_preserve_send_as_quick_reply_and_paid_fields(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        requests = []
        message = TLRPC.TL_messages_sendMessage()
        message.peer = TLRPC.TL_inputPeerUser(55, 987654)
        message.message = "message"
        message.random_id = 123
        message.send_as = TLRPC.TL_inputPeerChannel(66, -1234)
        message.quick_reply_shortcut = TLRPC.TL_inputQuickReplyShortcutId()
        message.quick_reply_shortcut.shortcut_id = 8
        message.effect = 777
        message.allow_paid_stars = 99
        message.schedule_date = 1700000000
        message.schedule_repeat_period = 3600
        message.suggested_post = TLRPC.TL_suggestedPost()
        message.suggested_post.accepted = True
        message.suggested_post.schedule_date = 1700000030
        message.suggested_post.price = TLRPC.TL_starsAmount()
        message.suggested_post.price.amount = 12
        message.suggested_post.price.nanos = 34
        requests.append(message)

        media = TLRPC.TL_messages_sendMedia()
        media.peer = TLRPC.TL_inputPeerUser(55, 987654)
        media.media = TLRPC.TL_inputMediaDocument()
        media.media.id = TLRPC.TL_inputDocument()
        media.media.id.id = 333
        media.media.id.access_hash = -44
        media.media.id.file_reference = b"ref"
        media.message = "media"
        media.random_id = 124
        media.send_as = TLRPC.TL_inputPeerChannel(66, -1234)
        media.quick_reply_shortcut = TLRPC.TL_inputQuickReplyShortcut()
        media.quick_reply_shortcut.shortcut = "saved"
        media.effect = 778
        media.allow_paid_stars = 100
        media.schedule_date = 1700000001
        media.schedule_repeat_period = 1800
        media.suggested_post = TLRPC.TL_suggestedPost()
        media.suggested_post.rejected = True
        media.suggested_post.schedule_date = 1700000031
        requests.append(media)

        album = TLRPC.TL_messages_sendMultiMedia()
        album.peer = TLRPC.TL_inputPeerUser(55, 987654)
        item = TLRPC.TL_inputSingleMedia()
        item.media = media.media
        item.random_id = 125
        album.multi_media.add(item)
        album.send_as = TLRPC.TL_inputPeerChannel(66, -1234)
        album.quick_reply_shortcut = TLRPC.TL_inputQuickReplyShortcutId()
        album.quick_reply_shortcut.shortcut_id = 9
        album.effect = 779
        album.allow_paid_stars = 101
        album.schedule_date = 1700000002
        requests.append(album)

        with patch("plugin_settings._plugin", return_value=None):
            for account, request in enumerate(requests):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=account)
                params = effects[0]["params"]
                self.assertEqual(params["send_as"], {
                    "kind": "channel", "id": 66, "access_hash": "-1234"})
                self.assertEqual(params["effect"], str(777 + account))
                self.assertEqual(params["allow_paid_stars"], str(99 + account))
                expected_shortcut = ({"kind": "id", "shortcut_id": 8}
                    if account == 0 else {"kind": "name", "shortcut": "saved"}
                    if account == 1 else {"kind": "id", "shortcut_id": 9})
                self.assertEqual(params["quick_reply_shortcut"], expected_shortcut)
                self.assertEqual(params["schedule_date"], 1700000000 + account)
                if account < 2:
                    self.assertEqual(params["schedule_repeat_period"],
                        3600 if account == 0 else 1800)
                    self.assertEqual(params["suggested_post"], {
                        "accepted": account == 0,
                        "rejected": account == 1,
                        "schedule_date": 1700000030 + account,
                        "price": ({"amount": "12", "nanos": 34}
                            if account == 0 else None)})

    def test_forward_messages_preserves_tl_optional_fields(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_forwardMessages()
        request.from_peer = TLRPC.TL_inputPeerChannel(10, -11)
        request.to_peer = TLRPC.TL_inputPeerChannel(20, 21)
        request.id.add(31)
        request.random_id.add(41)
        request.top_msg_id = 51
        request.reply_to = TLRPC.TL_inputReplyToMessage(61, 71)
        for field in ("drop_author", "drop_media_captions", "silent",
                "background", "with_my_score", "noforwards",
                "allow_paid_floodskip", "from_ephemeral"):
            setattr(request, field, True)
        request.schedule_date = 1700000100
        request.schedule_repeat_period = 3600
        request.send_as = TLRPC.TL_inputPeerChannel(30, 31)
        request.quick_reply_shortcut = TLRPC.TL_inputQuickReplyShortcutId()
        request.quick_reply_shortcut.shortcut_id = 6
        request.effect = 777
        request.video_timestamp = 42
        request.allow_paid_stars = 99
        request.suggested_post = TLRPC.TL_suggestedPost()
        request.suggested_post.accepted = True
        request.suggested_post.schedule_date = 1700000200
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        params = effects[0]["params"]
        self.assertEqual(params["silent"], True)
        self.assertEqual(params["background"], True)
        self.assertEqual(params["with_my_score"], True)
        self.assertEqual(params["noforwards"], True)
        self.assertEqual(params["allow_paid_floodskip"], True)
        self.assertEqual(params["from_ephemeral"], True)
        self.assertEqual(params["reply_to"], {"message_id": 61, "top_id": 71})
        self.assertEqual(params["send_as"], {
            "kind": "channel", "id": 30, "access_hash": "31"})
        self.assertEqual(params["quick_reply_shortcut"], {
            "kind": "id", "shortcut_id": 6})
        self.assertEqual(params["effect"], "777")
        self.assertEqual(params["video_timestamp"], 42)
        self.assertEqual(params["allow_paid_stars"], "99")
        self.assertEqual(params["schedule_date"], 1700000100)
        self.assertEqual(params["schedule_repeat_period"], 3600)
        self.assertEqual(params["suggested_post"], {
            "accepted": True, "rejected": False,
            "schedule_date": 1700000200, "price": None})

    def test_send_message_request_serializes_rich_html_payload(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessageHTML()
        request.rich_message.text = "<b>rich body</b>"
        request.rich_message.noautolink = True
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request=request,
                    fn=lambda _response, _error: None, account=2)
        self.assertEqual(effects[0]["method"], "messages.sendMessage")
        self.assertEqual(effects[0]["params"]["message"], "")
        self.assertEqual(effects[0]["params"]["rich_message"], {
            "format": "html", "text": "<b>rich body</b>",
            "rtl": False, "noautolink": True, "files": []})

    def test_send_message_request_serializes_rich_page_blocks(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        plain = TLRPC.TL_textPlain()
        plain.text = "block text"
        bold = TLRPC.TL_textBold()
        bold.text = plain
        paragraph = TLRPC.TL_pageBlockParagraph()
        paragraph.text = bold
        request.rich_message.blocks.add(paragraph)
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["params"]["rich_message"], {
            "format": "blocks", "rtl": False, "noautolink": False,
            "files": [], "photos": [], "documents": [], "users": [], "blocks": [{"kind": "paragraph", "text": {
                "kind": "bold", "text": {"kind": "plain",
                    "text": "block text"}}}]})

    def test_send_message_request_serializes_rich_photo_block(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        request.rich_message.photos.add(TLRPC.TL_inputPhoto())
        request.rich_message.photos[0].id = 909
        request.rich_message.photos[0].access_hash = -11
        request.rich_message.photos[0].file_reference = b"photo-ref"
        photo = TLRPC.TL_pageBlockPhoto()
        photo.photo_id = 909
        photo.spoiler = True
        request.rich_message.blocks.add(photo)
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        rich = effects[0]["params"]["rich_message"]
        self.assertEqual(rich["photos"], [{"id": 909,
            "access_hash": "-11", "file_reference": "cGhvdG8tcmVm"}])
        self.assertEqual(rich["blocks"], [{"kind": "photo", "photo_id": "909",
            "spoiler": True, "caption": {"text": {"kind": "empty"},
                "credit": {"kind": "empty"}}}])

    def test_send_message_request_serializes_rich_video_block(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        document = TLRPC.TL_inputDocument()
        document.id = 910
        document.access_hash = 12
        document.file_reference = b"video-ref"
        request.rich_message.documents.add(document)
        video = TLRPC.TL_pageBlockVideo()
        video.video_id = 910
        video.autoplay = True
        video.loop = True
        video.spoiler = True
        request.rich_message.blocks.add(video)
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        rich = effects[0]["params"]["rich_message"]
        self.assertEqual(rich["documents"], [{"id": 910,
            "access_hash": "12", "file_reference": "dmlkZW8tcmVm"}])
        self.assertEqual(rich["blocks"], [{"kind": "video", "video_id": "910",
            "autoplay": True, "loop": True, "spoiler": True,
            "caption": {"text": {"kind": "empty"},
                "credit": {"kind": "empty"}}}])

    def test_rich_text_serializes_telegram_inline_markers(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        concat = TLRPC.TL_textConcat()
        for constructor, marker in (
                (TLRPC.TL_textMention, "mention"),
                (TLRPC.TL_textHashtag, "hashtag"),
                (TLRPC.TL_textBotCommand, "bot_command"),
                (TLRPC.TL_textCashtag, "cashtag"),
                (TLRPC.TL_textAutoUrl, "auto_url"),
                (TLRPC.TL_textAutoEmail, "auto_email"),
                (TLRPC.TL_textAutoPhone, "auto_phone"),
                (TLRPC.TL_textBankCard, "bank_card"),
                (TLRPC.TL_textTonAddress, "ton_address")):
            constructor_value = constructor()
            plain = TLRPC.TL_textPlain()
            plain.text = marker
            constructor_value.text = plain
            concat.texts.add(constructor_value)
        phone = TLRPC.TL_textPhone()
        phone_plain = TLRPC.TL_textPlain()
        phone_plain.text = "call"
        phone.text = phone_plain
        phone.phone = "+15551234567"
        concat.texts.add(phone)
        emoji = TLRPC.TL_textCustomEmoji()
        emoji.document_id = 777
        emoji.alt = "✨"
        concat.texts.add(emoji)
        paragraph = TLRPC.TL_pageBlockParagraph()
        paragraph.text = concat
        request.rich_message.blocks.add(paragraph)

        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        text_nodes = effects[0]["params"]["rich_message"]["blocks"][0]["text"]["texts"]
        self.assertEqual([node["kind"] for node in text_nodes], [
            "mention", "hashtag", "bot_command", "cashtag", "auto_url",
            "auto_email", "auto_phone", "bank_card", "ton_address", "phone",
            "custom_emoji"])
        self.assertEqual(text_nodes[-2]["phone"], "+15551234567")
        self.assertEqual(text_nodes[-1]["document_id"], "777")

    def test_rich_text_mention_name_requires_and_serializes_input_user(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        rich = TLRPC.TL_inputRichMessage()
        input_user = TLRPC.TL_inputUser(42, -101)
        rich.users.add(input_user)
        mention = TLRPC.TL_textMentionName()
        mention.user_id = 42
        plain = TLRPC.TL_textPlain()
        plain.text = "Alice"
        mention.text = plain
        paragraph = TLRPC.TL_pageBlockParagraph()
        paragraph.text = mention
        rich.blocks.add(paragraph)
        request.rich_message = rich
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        payload = effects[0]["params"]["rich_message"]
        self.assertEqual(payload["users"], [{"id": 42, "access_hash": "-101"}])
        self.assertEqual(payload["blocks"][0]["text"], {
            "kind": "mention_name", "user_id": "42",
            "text": {"kind": "plain", "text": "Alice"}})

        rich.users = []
        with self.assertRaisesRegex(ValueError, "matching InputUser"):
            with patch("plugin_settings._plugin", return_value=None):
                send_request(request, lambda _response, _error: None,
                    account=2)

    def test_rich_page_blocks_serialize_blockquotes_and_captions(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        text = TLRPC.TL_textPlain()
        text.text = "quoted"
        caption = TLRPC.TL_textItalic()
        caption_plain = TLRPC.TL_textPlain()
        caption_plain.text = "source"
        caption.text = caption_plain
        quote = TLRPC.TL_pageBlockBlockquote()
        quote.text = text
        quote.caption = caption
        quote.collapsed = True
        request.rich_message.blocks.add(quote)
        pullquote = TLRPC.TL_pageBlockPullquote()
        pullquote.text = text
        pullquote.caption = caption
        request.rich_message.blocks.add(pullquote)
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["params"]["rich_message"]["blocks"], [
            {"kind": "blockquote", "text": {"kind": "plain", "text": "quoted"},
                "caption": {"kind": "italic", "text": {
                    "kind": "plain", "text": "source"}}, "collapsed": True},
            {"kind": "pullquote", "text": {"kind": "plain", "text": "quoted"},
                "caption": {"kind": "italic", "text": {
                    "kind": "plain", "text": "source"}}}])

    def test_rich_page_blocks_serialize_extended_text_block_types(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        plain = TLRPC.TL_textPlain()
        plain.text = "sample"
        for name in ("Kicker", "Heading1", "Heading2", "Heading3",
                "Heading4", "Heading5", "Heading6", "Thinking"):
            block = getattr(TLRPC, "TL_pageBlock" + name)()
            block.text = plain
            request.rich_message.blocks.add(block)
        author_date = TLRPC.TL_pageBlockAuthorDate()
        author_date.author = plain
        author_date.published_date = 123
        request.rich_message.blocks.add(author_date)

        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        blocks = effects[0]["params"]["rich_message"]["blocks"]
        self.assertEqual([block["kind"] for block in blocks], [
            "kicker", "heading1", "heading2", "heading3", "heading4",
            "heading5", "heading6", "thinking", "author_date"])
        for block in blocks[:-1]:
            self.assertEqual(block["text"], {"kind": "plain", "text": "sample"})
        self.assertEqual(blocks[-1], {
            "kind": "author_date",
            "author": {"kind": "plain", "text": "sample"},
            "published_date": 123})

    def test_rich_page_blocks_serialize_structural_and_nested_blocks(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        for name in ("Unsupported", "Divider"):
            request.rich_message.blocks.add(
                getattr(TLRPC, "TL_pageBlock" + name)())
        anchor = TLRPC.TL_pageBlockAnchor()
        anchor.name = "section-1"
        request.rich_message.blocks.add(anchor)
        math = TLRPC.TL_pageBlockMath()
        math.source = "x^2"
        request.rich_message.blocks.add(math)

        text = TLRPC.TL_textPlain()
        text.text = "nested"
        child = TLRPC.TL_pageBlockParagraph()
        child.text = text
        details = TLRPC.TL_pageBlockDetails()
        details.title = text
        details.open = True
        details.blocks.add(child)
        request.rich_message.blocks.add(details)
        quote_blocks = TLRPC.TL_pageBlockBlockquoteBlocks()
        quote_blocks.caption = text
        quote_blocks.collapsed = True
        quote_blocks.blocks.add(child)
        request.rich_message.blocks.add(quote_blocks)
        cover = TLRPC.TL_pageBlockCover()
        cover.cover = child
        request.rich_message.blocks.add(cover)
        collage = TLRPC.TL_pageBlockCollage()
        collage.items.add(child)
        collage.caption = TLRPC.TL_pageCaption()
        request.rich_message.blocks.add(collage)
        slideshow = TLRPC.TL_pageBlockSlideshow()
        slideshow.items.add(child)
        slideshow.caption = TLRPC.TL_pageCaption()
        request.rich_message.blocks.add(slideshow)

        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        blocks = effects[0]["params"]["rich_message"]["blocks"]
        self.assertEqual([block["kind"] for block in blocks], [
            "unsupported", "divider", "anchor", "math", "details",
            "blockquote_blocks", "cover", "collage", "slideshow"])
        self.assertEqual(blocks[2]["name"], "section-1")
        self.assertEqual(blocks[3]["source"], "x^2")
        self.assertTrue(blocks[4]["open"])
        self.assertTrue(blocks[5]["collapsed"])
        self.assertEqual(blocks[4]["blocks"][0]["kind"], "paragraph")
        self.assertEqual(blocks[6]["cover"]["kind"], "paragraph")
        self.assertEqual(blocks[7]["items"][0]["text"]["text"], "nested")
        self.assertEqual(blocks[8]["items"][0]["text"]["text"], "nested")

    def test_rich_page_blocks_serialize_lists_and_tables(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        plain = TLRPC.TL_textPlain()
        plain.text = "cell"

        unordered = TLRPC.TL_pageBlockList()
        item = TLRPC.TL_pageListItemText()
        item.text = plain
        item.checkbox = True
        item.checked = True
        unordered.items.add(item)
        nested_item = TLRPC.TL_pageListItemBlocks()
        paragraph = TLRPC.TL_pageBlockParagraph()
        paragraph.text = plain
        nested_item.blocks.add(paragraph)
        unordered.items.add(nested_item)
        request.rich_message.blocks.add(unordered)

        ordered = TLRPC.TL_pageBlockOrderedList()
        ordered.reversed = True
        ordered.start = 7
        ordered.type = "lower-alpha"
        ordered_item = TLRPC.TL_pageListOrderedItemText()
        ordered_item.text = plain
        ordered_item.num = "a"
        ordered_item.value = 7
        ordered_item.type = "lower-alpha"
        ordered.items.add(ordered_item)
        ordered_blocks = TLRPC.TL_pageListOrderedItemBlocks()
        ordered_blocks.blocks.add(paragraph)
        ordered.items.add(ordered_blocks)
        request.rich_message.blocks.add(ordered)

        table = TLRPC.TL_pageBlockTable()
        table.title = plain
        table.bordered = True
        table.striped = True
        row = TLRPC.TL_pageTableRow()
        cell = TLRPC.TL_pageTableCell()
        cell.header = True
        cell.align_center = True
        cell.valign_middle = True
        cell.text = plain
        cell.colspan = 2
        row.cells.add(cell)
        table.rows.add(row)
        request.rich_message.blocks.add(table)

        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        blocks = effects[0]["params"]["rich_message"]["blocks"]
        self.assertEqual([block["kind"] for block in blocks], [
            "list", "ordered_list", "table"])
        self.assertTrue(blocks[0]["items"][0]["checkbox"])
        self.assertEqual(blocks[0]["items"][1]["blocks"][0]["kind"], "paragraph")
        self.assertEqual(blocks[1]["items"][0]["num"], "a")
        self.assertEqual(blocks[1]["start"], 7)
        self.assertEqual(blocks[1]["type"], "lower-alpha")
        self.assertTrue(blocks[2]["bordered"])
        self.assertEqual(blocks[2]["rows"][0][0]["colspan"], 2)

    def test_rich_page_blocks_serialize_audio_document_and_map(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        document = TLRPC.TL_inputDocument()
        document.id = 911
        document.access_hash = 42
        document.file_reference = b"media-ref"
        request.rich_message.documents.add(document)

        audio = TLRPC.TL_pageBlockAudio()
        audio.audio_id = 911
        request.rich_message.blocks.add(audio)
        file_block = TLRPC.TL_pageBlockDocument()
        file_block.document_id = 911
        request.rich_message.blocks.add(file_block)
        map_block = TLRPC.TL_inputPageBlockMap()
        map_block.latitude = 55.75
        map_block.longitude = 37.61
        map_block.zoom = 13
        map_block.width = 400
        map_block.height = 200
        request.rich_message.blocks.add(map_block)

        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        rich = effects[0]["params"]["rich_message"]
        self.assertEqual(rich["blocks"][0]["kind"], "audio")
        self.assertEqual(rich["blocks"][0]["media_id"], "911")
        self.assertEqual(rich["blocks"][1]["kind"], "document")
        self.assertEqual(rich["blocks"][2], {
            "kind": "map", "latitude": 55.75, "longitude": 37.61,
            "zoom": 13, "width": 400, "height": 200,
            "caption": {"text": {"kind": "empty"},
                "credit": {"kind": "empty"}}})

    def test_rich_page_blocks_serialize_button_rows(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        row = TLRPC.TL_pageBlockButtonRow()
        row.alignment = "center"

        label = TLRPC.TL_textBold()
        plain = TLRPC.TL_textPlain()
        plain.text = "Open"
        label.text = plain
        url = TLRPC.TL_pageButton()
        url.text = label
        url.type = TLRPC.TL_inlineButtonTypeUrl("https://example.test")
        style = TLRPC.TL_richButtonStyle()
        style.bg_primary = True
        style.link = True
        url.style = style
        row.buttons.add(url)

        callback = TLRPC.TL_pageButton()
        callback.text = plain
        callback.type = TLRPC.TL_inlineButtonTypeCallback(b"callback")
        row.buttons.add(callback)
        request.rich_message.blocks.add(row)

        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        block = effects[0]["params"]["rich_message"]["blocks"][0]
        self.assertEqual(block["kind"], "button_row")
        self.assertEqual(block["alignment"], "center")
        self.assertEqual(block["buttons"][0]["text"], {
            "kind": "bold", "text": {"kind": "plain", "text": "Open"}})
        self.assertEqual(block["buttons"][0]["kind"], "url")
        self.assertTrue(block["buttons"][0]["style"]["bg_primary"])
        self.assertTrue(block["buttons"][0]["style"]["link"])
        self.assertEqual(block["buttons"][1]["kind"], "callback")

    def test_rich_page_blocks_serialize_embed_and_embed_post(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        photo = TLRPC.TL_inputPhoto()
        photo.id = 912
        photo.access_hash = 43
        request.rich_message.photos.add(photo)

        embed = TLRPC.TL_pageBlockEmbed()
        embed.full_width = True
        embed.allow_scrolling = True
        embed.url = "https://example.test/embed"
        embed.html = "<iframe></iframe>"
        embed.poster_photo_id = 912
        embed.width = 640
        embed.height = 360
        request.rich_message.blocks.add(embed)

        embed_post = TLRPC.TL_pageBlockEmbedPost()
        embed_post.url = "https://example.test/post"
        embed_post.webpage_id = 123
        embed_post.author_photo_id = 912
        embed_post.author = "Author"
        embed_post.date = 456
        nested = TLRPC.TL_pageBlockParagraph()
        plain = TLRPC.TL_textPlain()
        plain.text = "embedded content"
        nested.text = plain
        embed_post.blocks.add(nested)
        request.rich_message.blocks.add(embed_post)

        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        rich = effects[0]["params"]["rich_message"]
        self.assertEqual(rich["blocks"][0]["kind"], "embed")
        self.assertTrue(rich["blocks"][0]["full_width"])
        self.assertEqual(rich["blocks"][0]["poster_photo_id"], "912")
        self.assertEqual(rich["blocks"][0]["width"], 640)
        self.assertEqual(rich["blocks"][1]["kind"], "embed_post")
        self.assertEqual(rich["blocks"][1]["author"], "Author")
        self.assertEqual(rich["blocks"][1]["blocks"][0]["kind"], "paragraph")

    def test_rich_page_blocks_serialize_related_articles(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()
        photo = TLRPC.TL_inputPhoto()
        photo.id = 913
        photo.access_hash = 44
        request.rich_message.photos.add(photo)

        related = TLRPC.TL_pageBlockRelatedArticles()
        title = TLRPC.TL_textPlain()
        title.text = "More"
        related.title = title
        article = TLRPC.TL_pageRelatedArticle()
        article.url = "https://example.test/article"
        article.webpage_id = 321
        article.title = "Article"
        article.description = "Summary"
        article.photo_id = 913
        article.author = "Writer"
        article.published_date = 654
        related.articles.add(article)
        request.rich_message.blocks.add(related)

        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        block = effects[0]["params"]["rich_message"]["blocks"][0]
        self.assertEqual(block["kind"], "related_articles")
        self.assertEqual(block["title"], {"kind": "plain", "text": "More"})
        self.assertEqual(block["articles"][0], {
            "url": "https://example.test/article", "webpage_id": "321",
            "title": "Article", "description": "Summary",
            "photo_id": "913", "author": "Writer", "published_date": 654})

    def test_rich_page_blocks_serialize_chat_and_channel_references(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.message = ""
        request.random_id = 123456
        request.rich_message = TLRPC.TL_inputRichMessage()

        group_block = TLRPC.TL_pageBlockChannel()
        group = TLRPC.TL_chatForbidden()
        group.id = 77
        group.title = "Private group"
        group_block.channel = group
        request.rich_message.blocks.add(group_block)

        full_group_block = TLRPC.TL_pageBlockChannel()
        full_group = TLRPC.TL_chat()
        full_group.flags = (1 << 6) | (1 << 14) | (1 << 18)
        full_group.id = 78
        full_group.title = "Migrated group"
        full_group.photo = TLRPC.TL_chatPhotoEmpty()
        full_group.participants_count = 12
        full_group.date = 456
        full_group.version = 3
        full_group.migrated_to = TLRPC.TL_inputChannel(99, 999)
        full_group.admin_rights = TLRPC.TL_chatAdminRights()
        full_group.admin_rights.flags = (1 << 1) | (1 << 4)
        full_group.default_banned_rights = TLRPC.TL_chatBannedRights()
        full_group.default_banned_rights.flags = (1 << 1) | (1 << 2)
        full_group.default_banned_rights.until_date = 1700000000
        full_group_block.channel = full_group
        request.rich_message.blocks.add(full_group_block)

        channel_block = TLRPC.TL_pageBlockChannel()
        channel = TLRPC.TL_channel()
        channel.flags = ((1 << 5) | (1 << 9) | (1 << 13) | (1 << 14)
            | (1 << 15) | (1 << 17) | (1 << 18))
        channel.flags2 = ((1 << 0) | (1 << 1) | (1 << 4)
            | (1 << 7) | (1 << 8) | (1 << 9) | (1 << 10)
            | (1 << 11) | (1 << 13) | (1 << 14) | (1 << 18)
            | (1 << 20) | (1 << 22))
        channel.usernames = [TLRPC.TL_username()]
        channel.usernames[0].flags = (1 << 0) | (1 << 1)  # editable, active
        channel.usernames[0].username = "broadcast_alias"
        channel.stories_max_id = TLRPC.TL_recentStory()
        channel.stories_max_id.flags = 3
        channel.stories_max_id.live = True
        channel.stories_max_id.max_id = 55
        channel.color = TLRPC.TL_peerColor()
        channel.color.flags = 3
        channel.color.color = 0x123456
        channel.color.background_emoji_id = 777
        channel.profile_color = TLRPC.TL_peerColorCollectible()
        channel.profile_color.flags = 1
        channel.profile_color.collectible_id = 880
        channel.profile_color.gift_emoji_id = 881
        channel.profile_color.background_emoji_id = 882
        channel.profile_color.accent_color = 0x654321
        channel.profile_color.colors = [0x111111, 0x222222]
        channel.profile_color.dark_accent_color = 0x333333
        channel.emoji_status = TLRPC.TL_emojiStatus()
        channel.emoji_status.document_id = 888
        channel.level = 4
        channel.subscription_until_date = 1700000000
        channel.bot_verification_icon = 999
        channel.send_paid_messages_stars = 500
        channel.linked_monoforum_id = 700
        channel.linked_community_id = 701
        channel.pinned_msg_id = 66
        channel.id = 88
        channel.access_hash = -123
        channel.title = "Broadcast"
        channel.photo = TLRPC.TL_chatPhotoEmpty()
        channel.date = 456
        channel.participants_count = 901
        channel.restriction_reason = [TLRPC.TL_restrictionReason()]
        channel.restriction_reason[0].platform = "all"
        channel.restriction_reason[0].reason = "test"
        channel.restriction_reason[0].text = "Unavailable"
        channel.admin_rights = TLRPC.TL_chatAdminRights()
        channel.admin_rights.flags = (1 << 1) | (1 << 11)
        channel.banned_rights = TLRPC.TL_chatBannedRights()
        channel.banned_rights.flags = (1 << 1) | (1 << 3)
        channel.banned_rights.until_date = 1700000100
        channel.default_banned_rights = TLRPC.TL_chatBannedRights()
        channel.default_banned_rights.flags = 1 << 1
        channel.default_banned_rights.until_date = 1700000200
        channel_block.channel = channel
        request.rich_message.blocks.add(channel_block)

        collectible_block = TLRPC.TL_pageBlockChannel()
        collectible_channel = TLRPC.TL_channel()
        collectible_channel.flags = 1 << 13
        collectible_channel.id = 89
        collectible_channel.access_hash = 789
        collectible_channel.title = "Collectible status"
        collectible_channel.photo = TLRPC.TL_chatPhotoEmpty()
        collectible_channel.date = 456
        collectible_channel.flags2 = 1 << 9
        collectible_channel.emoji_status = TLRPC.TL_emojiStatusCollectible()
        collectible_channel.emoji_status.collectible_id = 890
        collectible_channel.emoji_status.document_id = 891
        collectible_channel.emoji_status.title = "Collectible"
        collectible_channel.emoji_status.slug = "collectible-status"
        collectible_channel.emoji_status.pattern_document_id = 892
        collectible_channel.emoji_status.center_color = 0x101010
        collectible_channel.emoji_status.edge_color = 0x202020
        collectible_channel.emoji_status.pattern_color = 0x303030
        collectible_channel.emoji_status.text_color = 0x404040
        collectible_block.channel = collectible_channel
        request.rich_message.blocks.add(collectible_block)

        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        blocks = effects[0]["params"]["rich_message"]["blocks"]
        self.assertEqual(blocks[0], {"kind": "channel", "channel": {
            "kind": "chat_forbidden", "id": "77", "title": "Private group"}})
        self.assertEqual(blocks[1]["channel"], {
            "kind": "chat", "flags": full_group.flags, "id": "78",
            "title": "Migrated group", "photo": {"kind": "empty"},
            "participants_count": 12, "date": 456, "version": 3,
            "migrated_to": {"channel_id": "99", "access_hash": "999"},
            "admin_rights": {"flags": full_group.admin_rights.flags},
            "default_banned_rights": {
                "flags": full_group.default_banned_rights.flags,
                "until_date": 1700000000}})
        self.assertEqual(blocks[2]["channel"], {
            "kind": "channel", "flags": channel.flags,
            "flags2": ((1 << 0) | (1 << 1) | (1 << 4)
                | (1 << 7) | (1 << 8) | (1 << 9) | (1 << 10)
                | (1 << 11) | (1 << 13) | (1 << 14) | (1 << 18)
                | (1 << 20) | (1 << 22)),
            "id": "88", "access_hash": "-123", "title": "Broadcast",
            "username": None, "photo": {"kind": "empty"}, "date": 456,
            "participants_count": 901, "usernames": [{
                "flags": 3, "username": "broadcast_alias"}],
            "stories_max_id": {"flags": 3, "max_id": 55},
            "color": {"kind": "regular", "flags": 3, "color": 0x123456,
                "background_emoji_id": "777"},
            "profile_color": {"kind": "collectible", "flags": 1,
                "collectible_id": "880", "gift_emoji_id": "881",
                "background_emoji_id": "882", "accent_color": 0x654321,
                "colors": [0x111111, 0x222222], "dark_accent_color": 0x333333,
                "dark_colors": None},
            "emoji_status": {"kind": "emoji", "flags": 0,
                "document_id": "888", "until": None},
            "level": 4, "subscription_until_date": 1700000000,
            "bot_verification_icon": "999", "send_paid_messages_stars": "500",
            "linked_monoforum_id": "700", "linked_community_id": "701",
            "pinned_msg_id": 66,
            "restriction_reason": [{"platform": "all", "reason": "test",
                "text": "Unavailable"}],
            "admin_rights": {"flags": channel.admin_rights.flags},
            "banned_rights": {"flags": channel.banned_rights.flags,
                "until_date": 1700000100},
            "default_banned_rights": {
                "flags": channel.default_banned_rights.flags,
                "until_date": 1700000200}})
        self.assertEqual(blocks[3]["channel"]["emoji_status"], {
            "kind": "collectible", "flags": 0,
            "collectible_id": "890", "document_id": "891",
            "title": "Collectible", "slug": "collectible-status",
            "pattern_document_id": "892", "center_color": 0x101010,
            "edge_color": 0x202020, "pattern_color": 0x303030,
            "text_color": 0x404040, "until": None})

    def test_set_typing_request_serializes_action_and_topic(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        for action_factory, action_name in (
                (TLRPC.TL_sendMessageTypingAction, "typing"),
                (TLRPC.TL_sendMessageCancelAction, "cancel")):
            request = TLRPC.TL_messages_setTyping()
            request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
            request.action = action_factory()
            request.top_msg_id = 45
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=3)
            self.assertEqual(effects[0]["method"], "messages.setTyping")
            self.assertEqual(effects[0]["account"], 3)
            self.assertEqual(effects[0]["params"], {
                "peer": {"kind": "channel", "id": 77,
                    "access_hash": "123456"},
                "action": action_name, "top_msg_id": 45})

    def test_set_typing_request_serializes_all_supported_progress_actions(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        factories = (
            (TLRPC.TL_sendMessageUploadVideoAction, "upload_video"),
            (TLRPC.TL_sendMessageUploadAudioAction, "upload_audio"),
            (TLRPC.TL_sendMessageUploadPhotoAction, "upload_photo"),
            (TLRPC.TL_sendMessageUploadDocumentAction, "upload_document"),
            (TLRPC.TL_sendMessageUploadRoundAction, "upload_round"),
            (TLRPC.TL_sendMessageHistoryImportAction, "history_import"),
        )
        for action_factory, action_name in factories:
            request = TLRPC.TL_messages_setTyping()
            request.peer = TLRPC.TL_inputPeerUser(55, 987654)
            request.action = action_factory(63)
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            self.assertEqual(effects[0]["params"]["action"], action_name)
            self.assertEqual(effects[0]["params"]["progress"], 63)

    def test_set_typing_request_serializes_other_standard_actions(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        factories = (
            (TLRPC.TL_sendMessageRecordVideoAction, "record_video"),
            (TLRPC.TL_sendMessageRecordAudioAction, "record_audio"),
            (TLRPC.TL_sendMessageGeoLocationAction, "geo_location"),
            (TLRPC.TL_sendMessageChooseContactAction, "choose_contact"),
            (TLRPC.TL_sendMessageGamePlayAction, "game_play"),
            (TLRPC.TL_speakingInGroupCallAction, "speaking_in_group_call"),
            (TLRPC.TL_sendMessageRecordRoundAction, "record_round"),
            (TLRPC.TL_sendMessageChooseStickerAction, "choose_sticker"),
        )
        for action_factory, action_name in factories:
            request = TLRPC.TL_messages_setTyping()
            request.peer = TLRPC.TL_inputPeerUser(55, 987654)
            request.action = action_factory()
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=2)
            self.assertEqual(effects[0]["params"]["action"], action_name)
            self.assertNotIn("progress", effects[0]["params"])

    def test_set_typing_request_rejects_invalid_progress(self):
        from android_telegram import install_modules
        from client_utils import send_request
        install_modules()
        from org.telegram.tgnet import TLRPC
        request = TLRPC.TL_messages_setTyping()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.action = TLRPC.TL_sendMessageUploadPhotoAction(101)
        with self.assertRaisesRegex(ValueError, "progress"):
            send_request(request, lambda _response, _error: None, account=2)

    def test_set_typing_request_serializes_text_draft_action(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_setTyping()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        action = TLRPC.TL_sendMessageTextDraftAction()
        action.can_stop = True
        action.keep_on_stop = False
        action.random_id = 987654321
        action.text = TLRPC.TL_textWithEntities()
        action.text.text = "draft"
        action.text.entities.add(TLRPC.TL_messageEntityItalic(0, 5))
        request.action = action
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["params"]["action"], "text_draft")
        self.assertEqual(effects[0]["params"]["random_id"], "987654321")
        self.assertEqual(effects[0]["params"]["text"], "draft")
        self.assertEqual(effects[0]["params"]["entities"], [{
            "type": "italic", "offset": 0, "length": 5}])
        self.assertTrue(effects[0]["params"]["can_stop"])
        self.assertFalse(effects[0]["params"]["keep_on_stop"])

    def test_set_typing_request_serializes_stop_draft_action(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_setTyping()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        action = TLRPC.TL_sendMessageStopDraftAction()
        action.random_id = 123456
        request.action = action
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["params"]["action"], "stop_draft")
        self.assertEqual(effects[0]["params"]["random_id"], "123456")

    def test_set_typing_request_serializes_rich_html_draft_action(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_setTyping()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        action = TLRPC.TL_inputSendMessageRichMessageDraftAction()
        action.can_stop = True
        action.keep_on_stop = True
        action.random_id = -900
        action.rich_message = TLRPC.TL_inputRichMessageHTML()
        action.rich_message.text = "<b>draft</b>"
        action.rich_message.rtl = True
        action.rich_message.noautolink = False
        rich_file = TLRPC.TL_inputRichFileDocument()
        rich_file.id = "asset-1"
        rich_file.document = TLRPC.TL_inputDocument()
        rich_file.document.id = 2345
        rich_file.document.access_hash = -6789
        rich_file.document.file_reference = b"ref"
        action.rich_message.files.add(rich_file)
        request.action = action
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None,
                    account=2)
        self.assertEqual(effects[0]["params"]["action"], "rich_draft")
        self.assertEqual(effects[0]["params"]["rich_format"], "html")
        self.assertEqual(effects[0]["params"]["rich_text"], "<b>draft</b>")
        self.assertEqual(effects[0]["params"]["random_id"], "-900")
        self.assertTrue(effects[0]["params"]["rtl"])
        self.assertFalse(effects[0]["params"]["noautolink"])
        self.assertEqual(effects[0]["params"]["files"], [{
            "kind": "document", "placeholder": "asset-1", "id": 2345,
            "access_hash": "-6789", "file_reference": "cmVm"}])

    def test_edit_message_request_serializes_peer_text_and_entities(self):
        from android_telegram import install_modules
        from client_utils import send_request
        install_modules()
        from org.telegram.tgnet import TLRPC
        request = TLRPC.TL_messages_editMessage()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.id = 42
        request.message = "edited"
        request.entities.add(TLRPC.TL_messageEntityBold(0, 6))
        markup = TLRPC.TL_replyInlineMarkup()
        row = TLRPC.TL_keyboardInlineButtonRow()
        row.buttons.add(TLRPC.TL_keyboardInlineButton(
            "Open", TLRPC.TL_inlineButtonTypeUrl("https://example.test")))
        markup.rows.add(row)
        request.reply_markup = markup
        from unittest.mock import patch
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0], {
            "type": "rpc_request", "request_id": effects[0]["request_id"],
            "account": 3, "method": "messages.editMessage",
            "params": {"peer": {"kind": "channel", "id": 77,
                "access_hash": "123456"}, "id": 42, "message": "edited",
                "entities": [{"type": "bold", "offset": 0, "length": 6}],
                "reply_markup": {"kind": "inline", "rows": [[{
                    "text": "Open", "kind": "url",
                    "url": "https://example.test"}]]}}})

    def test_unread_reaction_requests_serialize_peer_and_topic_fields(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getUnreadReactions()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.top_msg_id = 9
        request.saved_peer_id = TLRPC.TL_inputPeerUser(55, 987654)
        request.offset_id = 10
        request.add_offset = -2
        request.limit = 25
        request.max_id = 30
        request.min_id = 4
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"], "messages.getUnreadReactions")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "top_msg_id": 9,
            "saved_peer_id": {"kind": "user", "id": 55,
                "access_hash": "987654"},
            "offset_id": 10, "add_offset": -2, "limit": 25,
            "max_id": 30, "min_id": 4})

        request = TLRPC.TL_messages_readReactions()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.top_msg_id = 9
        request.saved_peer_id = None
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"], "messages.readReactions")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "top_msg_id": 9, "saved_peer_id": None})

    def test_send_reaction_rejects_paid_reaction_on_non_paid_method(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendReaction()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.msg_id = 42
        request.reaction.add(TLRPC.TL_reactionPaid())
        with patch("plugin_settings._plugin", return_value=None):
            with self.assertRaisesRegex(ValueError, "unsupported reaction"):
                send_request(request, lambda _response, _error: None, account=3)

    def test_paid_reaction_request_bridges_count_random_id_and_privacy(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_sendPaidReaction()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.msg_id = 42
        request.count = 5
        request.random_id = 987654321
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"], "messages.sendPaidReaction")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "msg_id": 42, "count": 5, "random_id": "987654321",
            "private": None})

        request.private = TLRPC.TL_paidReactionPrivacyPeer(
            TLRPC.TL_inputPeerUser(55, 987654))
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["params"]["private"], {
            "kind": "peer", "peer": {
                "kind": "user", "id": 55, "access_hash": "987654"}})

    def test_get_sticker_set_bridges_id_and_short_name_inputs(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getStickerSet()
        request.stickerset = TLRPC.TL_inputStickerSetID(
            1234567890123, 9007199254741999)
        request.hash = -7
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"], "messages.getStickerSet")
        self.assertEqual(effects[0]["params"], {
            "stickerset": {"kind": "id", "id": "1234567890123",
                "access_hash": "9007199254741999"}, "hash": -7})

        request.stickerset = TLRPC.TL_inputStickerSetShortName("animated_emoji")
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["params"]["stickerset"], {
            "kind": "short_name", "short_name": "animated_emoji"})

        special_sets = [
            (TLRPC.TL_inputStickerSetEmpty(), {"kind": "empty"}),
            (TLRPC.TL_inputStickerSetAnimatedEmoji(),
                {"kind": "animated_emoji"}),
            (TLRPC.TL_inputStickerSetDice("🎲"),
                {"kind": "dice", "emoticon": "🎲"}),
            (TLRPC.TL_inputStickerSetAnimatedEmojiAnimations(),
                {"kind": "animated_emoji_animations"}),
            (TLRPC.TL_inputStickerSetPremiumGifts(),
                {"kind": "premium_gifts"}),
            (TLRPC.TL_inputStickerSetEmojiGenericAnimations(),
                {"kind": "emoji_generic_animations"}),
            (TLRPC.TL_inputStickerSetEmojiDefaultStatuses(),
                {"kind": "emoji_default_statuses"}),
            (TLRPC.TL_inputStickerSetEmojiDefaultTopicIcons(),
                {"kind": "emoji_default_topic_icons"}),
            (TLRPC.TL_inputStickerSetEmojiChannelDefaultStatuses(),
                {"kind": "emoji_channel_default_statuses"}),
            (TLRPC.TL_inputStickerSetTonGifts(), {"kind": "ton_gifts"}),
        ]
        for sticker_set, expected in special_sets:
            request.stickerset = sticker_set
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request,
                        lambda _response, _error: None, account=3)
            self.assertEqual(effects[0]["params"]["stickerset"], expected)

    def test_get_custom_emoji_documents_bridges_64_bit_ids(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getCustomEmojiDocuments()
        request.document_id.extend([123, 9007199254741999])
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"],
            "messages.getCustomEmojiDocuments")
        self.assertEqual(effects[0]["params"], {
            "document_id": ["123", "9007199254741999"]})

    def test_emoji_sticker_requests_bridge_signed_64_bit_hashes(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        for constructor, method in (
                (TLRPC.TL_messages_getEmojiStickers,
                    "messages.getEmojiStickers"),
                (TLRPC.TL_messages_getFeaturedEmojiStickers,
                    "messages.getFeaturedEmojiStickers")):
            request = constructor()
            request.hash = 9007199254741999
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request,
                        lambda _response, _error: None, account=3)
            self.assertEqual(effects[0]["method"], method)
            self.assertEqual(effects[0]["params"],
                {"hash": "9007199254741999"})

    def test_get_emoji_groups_bridges_int_hash(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getEmojiGroups()
        request.hash = -123
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request,
                    lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"], "messages.getEmojiGroups")
        self.assertEqual(effects[0]["params"], {"hash": -123})

    def test_saved_reaction_tags_bridges_optional_peer_and_long_hash(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getSavedReactionTags()
        request.hash = 9007199254741999
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request,
                    lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"],
            "messages.getSavedReactionTags")
        self.assertEqual(effects[0]["params"], {
            "peer": None, "hash": "9007199254741999"})

        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request,
                    lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77,
                "access_hash": "123456"},
            "hash": "9007199254741999"})

    def test_unread_mention_requests_serialize_peer_and_topic_fields(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_getUnreadMentions()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.top_msg_id = 9
        request.offset_id = 10
        request.add_offset = -2
        request.limit = 25
        request.max_id = 30
        request.min_id = 4
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"], "messages.getUnreadMentions")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "top_msg_id": 9, "offset_id": 10, "add_offset": -2,
            "limit": 25, "max_id": 30, "min_id": 4})

        request = TLRPC.TL_messages_readMentions()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.top_msg_id = 9
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"], "messages.readMentions")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "top_msg_id": 9})

    def test_read_state_requests_serialize_native_peer_fields(self):
        from android_telegram import install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        def capture(request):
            with patch("plugin_settings._plugin", return_value=None):
                with collect_effects() as effects:
                    send_request(request, lambda _response, _error: None,
                        account=3)
            return effects[0]

        request = TLRPC.TL_messages_readHistory()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.max_id = 42
        effect = capture(request)
        self.assertEqual(effect["method"], "messages.readHistory")
        self.assertEqual(effect["params"], {"peer": {
            "kind": "user", "id": 55, "access_hash": "987654"},
            "max_id": 42})

        request = TLRPC.TL_messages_deleteHistory()
        request.peer = TLRPC.TL_inputPeerUser(55, 987654)
        request.max_id = 321
        request.just_clear = True
        request.revoke = True
        request.min_date = 1700000000
        request.max_date = 1700000100
        effect = capture(request)
        self.assertEqual(effect["method"], "messages.deleteHistory")
        self.assertEqual(effect["params"], {"peer": {
            "kind": "user", "id": 55, "access_hash": "987654"},
            "max_id": 321, "just_clear": True, "revoke": True,
            "min_date": 1700000000, "max_date": 1700000100})

        request = TLRPC.TL_channels_readHistory()
        request.channel = TLRPC.TL_inputChannel(77, 123456)
        request.max_id = 43
        effect = capture(request)
        self.assertEqual(effect["method"], "channels.readHistory")
        self.assertEqual(effect["params"], {"channel_id": 77,
            "access_hash": "123456", "max_id": 43})

        request = TLRPC.TL_messages_readDiscussion()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.msg_id = 44
        request.read_max_id = 45
        effect = capture(request)
        self.assertEqual(effect["method"], "messages.readDiscussion")
        self.assertEqual(effect["params"], {"peer": {
            "kind": "channel", "id": 77, "access_hash": "123456"},
            "msg_id": 44, "read_max_id": 45})

        request = TLRPC.TL_messages_deleteTopicHistory()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.top_msg_id = 47
        effect = capture(request)
        self.assertEqual(effect["method"], "messages.deleteTopicHistory")
        self.assertEqual(effect["params"], {"peer": {
            "kind": "channel", "id": 77, "access_hash": "123456"},
            "top_msg_id": 47})

        request = TLRPC.TL_messages_readSavedHistory()
        request.parent_peer = TLRPC.TL_inputPeerChannel(88, 1234567)
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.max_id = 46
        effect = capture(request)
        self.assertEqual(effect["method"], "messages.readSavedHistory")
        self.assertEqual(effect["params"], {
            "parent_peer": {"kind": "channel", "id": 88,
                "access_hash": "1234567"},
            "peer": {"kind": "channel", "id": 77,
                "access_hash": "123456"}, "max_id": 46})

    def test_global_search_and_search_counters_serialize_filters(self):
        from android_telegram import InputChannel, install_modules
        from client_utils import send_request
        from unittest.mock import patch
        install_modules()
        from org.telegram.tgnet import TLRPC

        request = TLRPC.TL_messages_searchGlobal()
        request.q = "sample"
        request.filter = TLRPC.TL_inputMessagesFilterPhotoVideo()
        request.broadcasts_only = True
        request.groups_only = False
        request.users_only = False
        request.folder_id = 2
        request.offset_rate = 7
        request.offset_peer = TLRPC.TL_inputPeerEmpty()
        request.offset_id = 8
        request.limit = 20
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"], "messages.searchGlobal")
        self.assertEqual(effects[0]["params"], {
            "q": "sample", "filter": {"kind": "photo_video"},
            "broadcasts_only": True, "groups_only": False,
            "users_only": False, "folder_id": 2, "min_date": 0,
            "community": None, "max_date": 0, "offset_rate": 7,
            "offset_peer": {"kind": "empty", "id": 0,
                "access_hash": "0"}, "offset_id": 8, "limit": 20})

        request.community = InputChannel(90, 123456)
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["params"]["community"], {
            "channel_id": 90, "access_hash": "123456"})

        request = TLRPC.TL_messages_getSearchCounters()
        request.peer = TLRPC.TL_inputPeerChannel(77, 123456)
        request.saved_peer_id = TLRPC.TL_inputPeerUser(55, 987654)
        request.top_msg_id = 9
        calls = TLRPC.TL_inputMessagesFilterPhoneCalls()
        calls.missed = True
        request.filters.add(calls)
        request.filters.add(TLRPC.TL_inputMessagesFilterPinned())
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["method"], "messages.getSearchCounters")
        self.assertEqual(effects[0]["params"], {
            "peer": {"kind": "channel", "id": 77, "access_hash": "123456"},
            "saved_peer_id": {"kind": "user", "id": 55,
                "access_hash": "987654"},
            "top_msg_id": 9,
            "filters": [{"kind": "phone_calls", "missed": True},
                {"kind": "pinned"}]})

        request = TLRPC.TL_messages_search()
        request.peer = TLRPC.TL_inputPeerChat(99)
        request.q = "topic"
        request.filter = TLRPC.TL_inputMessagesFilterMyMentions()
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_request(request, lambda _response, _error: None, account=3)
        self.assertEqual(effects[0]["params"]["filter"], {
            "kind": "my_mentions"})

    def test_account_client_identity(self):
        first = get_client(6)
        same = get_client(6)
        other = get_client(7)
        self.assertEqual(first, same)
        self.assertNotEqual(first, other)
        self.assertEqual(hash(first), hash(same))
        self.assertEqual(repr(first), "AccountClient(account=6)")

    class MessageProxy:
        _data = {"account": 4}

        def getId(self):
            return 91

        def getDialogId(self):
            return -42

    def test_request_callback_is_one_shot_account_scoped_and_cancellable(self):
        calls = []
        callback = RequestCallback(lambda response, error: calls.append(
            (response, error, get_hook_account())), account=7)
        with account_scope(3):
            callback.run("response", None)
            callback.run("duplicate", None)
        self.assertEqual(calls, [("response", None, 7)])
        self.assertFalse(callback.cancel())
        self.assertFalse(callback.cancel())

    def test_send_messages_helper_uses_account_bound_desktop_bridge(self):
        helper = get_send_messages_helper(4)
        self.assertIs(helper, get_send_messages_helper(4))
        self.assertIs(helper, get_account_instance(4).getSendMessagesHelper())
        self.assertEqual(helper.account, 4)
        with collect_effects() as effects:
            helper.sendMessage({"peer": -42, "message": "from helper"})
        self.assertEqual(effects, [{"type": "send_message", "account": 4,
            "peer": -42, "text": "from helper", "entities": [],
            "notify": True}])

        with collect_effects() as client_effects:
            get_client(7).get_send_messages_helper().sendMessage(
                {"peer": 55, "message": "bound client"})
        self.assertEqual(client_effects[0]["account"], 7)

    def test_account_client_exposes_account_bound_media_data_controller(self):
        from client_utils import get_media_data_controller
        from client_utils import get_account_instance

        client = get_client(6)
        controller = client.get_media_data_controller()
        self.assertIs(controller, get_media_data_controller(6))
        self.assertIs(controller,
            get_account_instance(6).getMediaDataController())
        self.assertEqual(controller.account, 6)

    def test_location_controller_loads_and_marks_cached_live_locations(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from android_telegram import install_modules
        from client_utils import (get_account_instance, get_location_controller,
            set_account_context)

        install_modules()
        from org.telegram.tgnet import TLRPC
        set_account_context(31, {"self_user_id": 42, "server_time": 1000,
            "chat": {"id": 77, "is_channel": True,
                "access_hash": 123456}})
        controller = get_client(31).get_location_controller()
        self.assertIs(controller, get_location_controller(31))
        self.assertIs(controller,
            get_account_instance(31).getLocationController())
        live = SimpleNamespace(id=89,
            date=1000,
            from_id=SimpleNamespace(user_id=42),
            media=SimpleNamespace(__tl_type__="messageMediaGeoLive", period=900))
        static = SimpleNamespace(id=88,
            media=SimpleNamespace(__tl_type__="messageMediaGeo"))
        with patch("client_utils.send_request",
                side_effect=lambda request, callback, account=None:
                    callback(SimpleNamespace(messages=[live, static]), None)) as send:
            controller.loadLiveLocations(-77)
        request = send.call_args.args[0]
        self.assertIsInstance(request, TLRPC.TL_messages_getRecentLocations)
        self.assertEqual(request.peer.kind, "channel")
        self.assertEqual(request.peer.channel_id, 77)
        self.assertEqual(request.peer.access_hash, 123456)
        self.assertEqual(request.limit, 100)
        self.assertEqual(controller.locationsCache.get(-77), [live])
        self.assertTrue(controller.isSharingLocation(-77))
        set_account_context(31, {"self_user_id": 42, "server_time": 1900,
            "chat": {"id": 77, "is_channel": True,
                "access_hash": 123456}})
        self.assertFalse(controller.isSharingLocation(-77))
        set_account_context(31, {"self_user_id": 42, "server_time": 1000,
            "chat": {"id": 77, "is_channel": True,
                "access_hash": 123456}})

        with patch("client_utils.send_request", return_value=17) as send_read:
            self.assertEqual(controller.markLiveLoactionsAsRead(-77), 17)
        read_request = send_read.call_args.args[0]
        self.assertIsInstance(read_request, TLRPC.TL_channels_readMessageContents)
        self.assertEqual(read_request.channel.channel_id, 77)
        self.assertEqual(read_request.channel.access_hash, 123456)
        self.assertEqual(list(read_request.id), [89])

    def test_global_media_controller_maps_active_desktop_track(self):
        from unittest.mock import patch
        from android_telegram import _DesktopPlayingMessage
        from client_utils import get_media_controller

        controller = get_media_controller()
        self.assertIs(controller, get_media_controller())
        with patch("android_telegram.get_peer_context", return_value={
                "media_playback": {"peer_id": -42, "message_id": 91,
                    "type": 2, "playing": False, "paused": True,
                    "position_ms": 4500, "duration_ms": 9000}}):
            message = controller.getPlayingMessageObject()
            self.assertIsInstance(message, _DesktopPlayingMessage)
            self.assertTrue(message.isMusic())
            self.assertTrue(controller.isPlayingMessage(message))
            self.assertTrue(controller.isMessagePaused(message))
            with collect_effects() as effects:
                self.assertTrue(controller.playMessage(message))
                self.assertTrue(controller.seekToProgress(message, .5))
                self.assertTrue(controller.setPlaybackSpeed(1.5))
            self.assertEqual(effects, [
                {"type": "media_controller", "operation": "play",
                    "media_type": 2},
                {"type": "media_controller", "operation": "seek",
                    "media_type": 2, "progress": .5},
                {"type": "media_controller", "operation": "speed",
                    "media_type": 2, "speed": 1.5}])

    def test_global_media_controller_rejects_other_message_and_bad_seek(self):
        from unittest.mock import patch
        from android_telegram import _DesktopMediaController

        controller = _DesktopMediaController.getInstance()
        with patch("android_telegram.get_peer_context", return_value={
                "media_playback": {"peer_id": -42, "message_id": 91,
                    "type": 1, "playing": True, "paused": False}}):
            other = self.MessageProxy()
            other.getId = lambda: 92
            self.assertFalse(controller.pauseMessage(other))
            with self.assertRaises(ValueError):
                controller.seekToProgress(other, 1.1)

    def test_notifications_controller_maps_supported_badge_flags(self):
        from client_utils import (get_account_instance,
            get_notifications_controller, set_account_context)
        set_account_context(18, {"notification_settings": {
            "badgeNumberMuted": False, "badgeNumberMessages": False}})
        controller = get_client(18).get_notifications_controller()
        self.assertIs(controller, get_notifications_controller(18))
        self.assertIs(controller,
            get_account_instance(18).getNotificationsController())
        self.assertEqual(controller.account, 18)
        self.assertFalse(controller.showBadgeMuted)
        self.assertFalse(controller.showBadgeMessages)
        self.assertFalse(controller.showBadgeNumber)
        self.assertTrue(controller.inChatSoundEnabled)

    def test_download_controller_uses_account_peer_autodownload_limits(self):
        from client_utils import (get_account_instance,
            get_download_controller, set_account_context)
        set_account_context(23, {"auto_download_source": 2,
            "auto_download_settings": [
                {"photo": 1024, "video": 2048, "audio": 0,
                    "document": 0},
                {"photo": 4096, "video": 8192, "audio": 1024,
                    "document": 2048},
                {"photo": 100, "video": 200, "audio": 300,
                    "document": 400},
            ]})
        controller = get_client(23).get_download_controller()
        self.assertIs(controller, get_download_controller(23))
        self.assertIs(controller,
            get_account_instance(23).getDownloadController())
        self.assertEqual(controller.account, 23)
        self.assertEqual(controller.getCurrentDownloadMask(), 15)
        self.assertTrue(controller.canDownloadMedia(
            controller.AUTODOWNLOAD_TYPE_PHOTO, 100))
        self.assertFalse(controller.canDownloadMedia(
            controller.AUTODOWNLOAD_TYPE_PHOTO, 101))
        self.assertFalse(controller.canDownloadMedia(
            controller.AUTODOWNLOAD_TYPE_VIDEO, 201))
        with self.assertRaises(TypeError):
            controller.canDownloadMedia(True, 10)

        set_account_context(24, {"auto_download_source": 1,
            "auto_download_peer_override": 1,
            "auto_download_settings": [{},
                {"photo": 0, "video": 0, "audio": 1024, "document": 0},
                {}]})
        override_controller = get_download_controller(24)
        self.assertEqual(override_controller.getCurrentDownloadMask(), 13)
        self.assertTrue(override_controller.canDownloadMedia(
            override_controller.AUTODOWNLOAD_TYPE_PHOTO, 12 * 1024 * 1024))
        self.assertFalse(override_controller.canDownloadMedia(
            override_controller.AUTODOWNLOAD_TYPE_PHOTO,
            12 * 1024 * 1024 + 1))
        set_account_context(24, {"auto_download_source": 1,
            "auto_download_peer_override": 2,
            "auto_download_settings": [{},
                {"photo": 100, "video": 200, "audio": 300,
                    "document": 400}, {}]})
        self.assertEqual(override_controller.getCurrentDownloadMask(), 0)
        self.assertFalse(override_controller.canDownloadMedia(
            override_controller.AUTODOWNLOAD_TYPE_PHOTO, 10))

    def test_download_controller_exposes_message_object_overload(self):
        from client_utils import get_download_controller, set_account_context
        from hook_utils import find_class, get_method
        from runtime import PluginRuntime

        runtime = PluginRuntime()
        self.addCleanup(runtime.close)
        runtime.set_selected_account(25)
        from org.telegram.messenger import MessageObject

        set_account_context(25, {"auto_download_source": 0,
            "auto_download_settings": [{"photo": 500, "video": 200,
                "audio": 100, "document": 50}]})
        controller = get_download_controller(25)
        photo = MessageObject({"id": 1, "media": {"kind": "photo",
            "photo": {"id": 11, "size": 500}}})
        document = MessageObject({"id": 2, "media": {"kind": "document",
            "document": {"id": 12, "size": 51, "mime_type": "application/zip"}}})

        self.assertTrue(controller.canDownloadMedia(photo))
        self.assertFalse(controller.canDownloadMedia(document))
        target = find_class("org.telegram.messenger.DownloadController").getClass()
        overload = target.getDeclaredMethod("canDownloadMedia",
            "org.telegram.messenger.MessageObject")
        self.assertEqual(overload.getReturnType().getName(), "boolean")
        self.assertEqual(overload.invoke(controller, photo), True)
        methods = [method for method in target.getDeclaredMethods()
            if method.getName() == "canDownloadMedia"]
        self.assertEqual({tuple(arg.getName() for arg in method.getParameterTypes())
            for method in methods}, {
                ("org.telegram.messenger.MessageObject",), ("int", "long")})
        self.assertIsNotNone(get_method(
            "org.telegram.messenger.DownloadController",
            "canDownloadMedia", "int", "long"))

    def test_notifications_settings_reads_current_desktop_muted_badge_setting(self):
        from client_utils import get_notifications_settings, set_account_context

        set_account_context(19, {"notification_settings": {
            "badgeNumberMuted": False}})
        preferences = get_client(19).get_notifications_settings()
        self.assertIs(preferences, get_notifications_settings(19))
        self.assertIs(preferences,
            get_account_instance(19).getNotificationsSettings())
        self.assertTrue(preferences.contains("badgeNumberMuted"))
        self.assertFalse(preferences.getBoolean("badgeNumberMuted", True))
        self.assertTrue(preferences.getBoolean("not-supported", True))
        self.assertEqual(preferences.getAll(), {"badgeNumberMuted": False})
        changed = []

        class Listener:
            def onSharedPreferenceChanged(self, source, key):
                changed.append((source, key))

        listener = Listener()
        preferences.registerOnSharedPreferenceChangeListener(listener)
        with collect_effects() as effects:
            self.assertTrue(preferences.edit().putBoolean(
                "badgeNumberMuted", True).commit())
            self.assertTrue(preferences.edit().clear().putBoolean(
                "badgeNumberMuted", False).commit())
            self.assertTrue(preferences.edit().clear().commit())
        self.assertFalse(preferences.getBoolean("badgeNumberMuted"))
        self.assertEqual(effects, [
            {"type": "notification_setting", "key": "badgeNumberMuted",
                "value": True},
            {"type": "notification_setting", "key": "badgeNumberMuted",
                "value": False},
        ])
        self.assertEqual(changed, [(preferences, "badgeNumberMuted")] * 2)
        with collect_effects() as message_effects:
            self.assertTrue(preferences.edit().putBoolean(
                "badgeNumberMessages", False).commit())
        self.assertEqual(message_effects, [{
            "type": "notification_setting", "key": "badgeNumberMessages",
            "value": False,
        }])
        preferences.unregisterOnSharedPreferenceChangeListener(listener)
        set_account_context(19, {"notification_settings": {
            "badgeNumberMuted": True}})
        self.assertTrue(preferences.getBoolean("badgeNumberMuted", False))
        set_account_context(19, {"notification_settings": {
            "badgeNumberMuted": False}})
        self.assertFalse(preferences.getBoolean("badgeNumberMuted", True))
        with self.assertRaises(NotImplementedError):
            preferences.edit().putBoolean("unknown", True).commit()

    def test_account_client_file_loader_exposes_local_file_helpers(self):
        from types import SimpleNamespace
        from client_utils import get_file_loader

        loader = get_client(8).get_file_loader()
        self.assertIs(loader, get_file_loader(8))
        self.assertEqual(loader.account, 8)
        message = SimpleNamespace(messageOwner=SimpleNamespace(
            attachPath=r"C:\media\message.mp4"))
        self.assertEqual(loader.getPathToMessage(message).getPath(),
            r"C:\media\message.mp4")
        sizes = [SimpleNamespace(w=90, h=90, type="s"),
            SimpleNamespace(w=400, h=300, type="m"),
            SimpleNamespace(w=1000, h=800, type="x")]
        self.assertIs(loader.getClosestPhotoSizeWithSize(sizes, 500), sizes[1])
        self.assertEqual(loader.getAttachFileName(SimpleNamespace(
            file_name="clip.mp4", id=41)), "clip.mp4")
        self.assertEqual(loader.getFileExtension(SimpleNamespace(
            file_name="clip.mp4", id=41)), "mp4")
        self.assertEqual(loader.getAttachFileName(SimpleNamespace(
            file_name="..\\outside.txt", id=42)), "outside.txt")
        photo = SimpleNamespace(id=73, sizes=sizes)
        self.assertEqual(loader.getAttachFileName(photo), "73_x.jpg")

    def test_account_file_loader_singleton_does_not_duplicate_observers(self):
        from android_telegram import FileLoader, NotificationCenter

        account = 9731
        center = NotificationCenter.getInstance(account)
        loader = FileLoader.getInstance(account)
        self.assertIs(loader, FileLoader.getInstance(account))
        self.assertIs(center, NotificationCenter.getInstance(account))
        for event in ("fileLoaded", "fileLoadFailed"):
            observers = center._observers[NotificationCenter._id(event)]
            self.assertEqual(len(observers), 1)

    def test_account_client_file_loader_uses_native_download_bridge(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from android_telegram import FileLoader

        loader = FileLoader.getInstance(31)
        attachment = SimpleNamespace(id=41, file_name="clip.mp4", size=24)
        with tempfile.TemporaryDirectory() as cache, patch(
                "file_utils.get_cache_dir", return_value=cache):
            with collect_effects() as effects:
                loader.loadFile(attachment)
            self.assertEqual(len(effects), 1)
            self.assertEqual({key: value for key, value in effects[0].items()
                if key != "file_path"}, {
                    "type": "file_loader", "action": "load",
                    "account": 31, "document_id": "41"})
            self.assertTrue(effects[0]["file_path"].endswith(
                os.path.join("downloads", "clip.mp4")))
            self.assertTrue(loader.isLoadingFile(attachment))
            with collect_effects() as cancel_effects:
                loader.cancelLoadFile(attachment)
            self.assertEqual(cancel_effects, [{
                "type": "file_loader", "action": "cancel",
                "account": 31, "document_id": "41"}])
            self.assertFalse(loader.isLoadingFile(attachment))

    def test_file_loader_progress_notification_keeps_load_active_until_finish(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from android_telegram import FileLoader, NotificationCenter

        loader = FileLoader.getInstance(31)
        center = NotificationCenter.getInstance(31)
        attachment = SimpleNamespace(id=551122,
            file_name="progress-551122.mp4", size=24)
        received = []

        class Delegate:
            def didReceivedNotification(self, notification_id, account, *args):
                received.append((notification_id, account, args))

        delegate = Delegate()
        center.addObserver(delegate, NotificationCenter.fileLoadProgressChanged)
        try:
            with tempfile.TemporaryDirectory() as cache, patch(
                    "file_utils.get_cache_dir", return_value=cache):
                with collect_effects():
                    loader.loadFile(attachment)
                path = loader.getPathToAttach(attachment).getAbsolutePath()
                center.postNotificationName(
                    NotificationCenter.fileLoadProgressChanged,
                    "progress-551122.mp4", 12, 24)
                self.assertEqual(received, [(
                    NotificationCenter.fileLoadProgressChanged, 31,
                    ("progress-551122.mp4", 12, 24))])
                self.assertTrue(loader.isLoadingFile(attachment))
                center.postNotificationName(NotificationCenter.fileLoaded,
                    "progress-551122.mp4", path)
                self.assertFalse(loader.isLoadingFile(attachment))
        finally:
            center.removeObserver(delegate)

    def test_request_callback_logs_plugin_exceptions_without_escaping(self):
        from unittest.mock import patch
        def fail(_response, _error):
            raise RuntimeError("callback failure")
        callback = RequestCallback(fail)
        with patch("log_utils.get_logger") as logger:
            callback.run(None, None)
        logger.return_value.exception.assert_called_once()

    def test_edit_message_formats_text_and_uses_message_account(self):
        with collect_effects() as effects:
            edit_message(message_obj=self.MessageProxy(),
                text="<b>edited</b>", parse_mode="HTML")
        self.assertEqual(effects[0], {
            "type": "edit_message", "account": 4, "peer": -42,
            "message_id": 91, "text": "edited",
            "entities": [{"type": "tag_set", "offset": 0, "length": 6,
                "tags": [{"type": "bold"}]}],
            "file_path": None, "with_spoiler": False})

    def test_edit_message_can_replace_media_without_changing_caption(self):
        with collect_effects() as effects:
            edit_message(self.MessageProxy(), file_path="/tmp/new.jpg",
                with_spoiler=True, account=7)
        self.assertEqual(effects[0]["account"], 7)
        self.assertIsNone(effects[0]["text"])
        self.assertEqual(effects[0]["file_path"], "/tmp/new.jpg")
        self.assertTrue(effects[0]["with_spoiler"])

    def test_edit_message_rejects_non_desktop_objects(self):
        with self.assertRaises(TypeError):
            edit_message(object(), text="edited")

    def test_edit_message_matches_sdk_kwargs_and_reports_unimplemented_options(self):
        with self.assertRaisesRegex(NotImplementedError,
                "Android helper options.*masks"):
            edit_message(message_obj=self.MessageProxy(), text="edited",
                masks="sticker-data")
        with self.assertRaisesRegex(NotImplementedError,
                "Android helper options.*masks"):
            get_client(2).edit_message(message_obj=self.MessageProxy(),
                text="edited", masks="sticker-data")

    def test_send_document_uses_native_file_effect(self):
        with collect_effects() as effects:
            self.assertIsNone(send_document(-42, file_path=r"C:\\tmp\\file.bin",
                caption="file", account=2))
        self.assertEqual(effects, [{"type": "send_media", "media_type": "document",
            "account": 2, "peer": -42, "path": r"C:\\tmp\\file.bin",
            "caption": "file", "entities": [], "hasMediaSpoilers": False,
            "notify": True}])

    def test_bound_client_sends_document_with_its_account(self):
        with collect_effects() as effects:
            get_client(3).send_document(42, file_path="/tmp/file",
                caption="<b>x</b>", parse_mode="HTML")
        self.assertEqual(effects[0]["account"], 3)
        self.assertEqual(effects[0]["caption"], "x")
        self.assertTrue(effects[0]["entities"])

    def test_send_photo_supports_html_high_quality_and_reply_options(self):
        with collect_effects() as effects:
            send_photo(42, "/tmp/photo.jpg", caption="<b>hi</b>",
                high_quality=True, parse_mode="HTML", replyToMsg=8,
                notify=False)
        self.assertEqual(effects, [{"type": "send_media", "media_type": "photo",
            "account": None, "peer": 42, "path": "/tmp/photo.jpg",
            "caption": "hi", "entities": [{"type": "tag_set", "offset": 0,
                "length": 2, "tags": [{"type": "bold"}]}],
            "high_quality": True, "hasMediaSpoilers": False,
            "replyToMsg": 8, "notify": False}])

    def test_send_video_and_audio_choose_media_types(self):
        with collect_effects() as effects:
            send_video(42, "/tmp/video.mp4", caption="v")
            send_audio(42, "/tmp/audio.mp3", caption="a")
        self.assertEqual([effect["media_type"] for effect in effects],
            ["video", "audio"])

    def test_send_document_validates_input_and_rejects_unknown_options(self):
        with collect_effects():
            with self.assertRaises(TypeError):
                send_document(True, "/tmp/file")
            with self.assertRaises(NotImplementedError):
                send_document(1, "/tmp/file", thumbnail="/tmp/thumb.jpg")

    def test_send_text_emits_account_bound_native_effect(self):
        with collect_effects() as effects, account_scope(7):
            self.assertIsNone(send_text(-42, "hello"))
        self.assertEqual(effects, [{
            "type": "send_message", "account": 7, "peer": -42,
            "text": "hello", "entities": [], "notify": True}])

    def test_send_text_can_disable_web_page_preview(self):
        with collect_effects() as effects:
            send_text(42, "https://example.test", searchLinks=False)
        self.assertEqual(effects, [{
            "type": "send_message", "account": None, "peer": 42,
            "text": "https://example.test", "entities": [], "notify": True,
            "searchLinks": False}])
        with collect_effects():
            with self.assertRaises(TypeError):
                send_text(42, "text", searchLinks=0)

    def test_account_client_uses_its_bound_account(self):
        with collect_effects() as effects:
            get_client(3).send_text(12, "hello")
        self.assertEqual(effects[0]["account"], 3)

    def test_base_plugin_client_binds_account_for_sdk_helpers(self):
        import tempfile
        from pathlib import Path
        from runtime import PluginRuntime

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bound_client.plugin"
            path.write_text('''
__id__ = "bound_client"
__name__ = "Bound Client"
from base_plugin import BasePlugin, HookResult
class Plugin(BasePlugin):
    def on_plugin_load(self): self.add_on_send_message_hook()
    def on_send_message_hook(self, account, params):
        self.client(account).send_text(params.peer, "from bound client")
        return HookResult()
''', encoding="utf-8")
            runtime = PluginRuntime()
            try:
                runtime.load(path)
                with collect_effects() as effects:
                    runtime.send_message(7, "trigger", {"dialog_id": 123})
                self.assertEqual(effects, [{"type": "send_message",
                    "account": 7, "peer": 123, "text": "from bound client",
                    "entities": [], "notify": True}])
            finally:
                runtime.close()

    def test_send_message_dictionary_maps_text_and_options(self):
        with collect_effects() as effects:
            send_message({"peer": -42, "message": "hello", "replyToMsg": 9,
                "notify": False, "scheduleDate": 1800000000,
                "stars": 15, "quick_reply_shortcut_id": 4}, account=2)
        self.assertEqual(effects, [{
            "type": "send_message", "account": 2, "peer": -42,
            "text": "hello", "entities": [], "replyToMsg": 9,
            "notify": False, "scheduleDate": 1800000000,
            "stars": 15, "quick_reply_shortcut_id": 4}])

    def test_send_message_maps_exteragram_geo_media_to_desktop_location(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC

        location = TLRPC.TL_messageMediaGeo()
        location.geo.lat = 55.7558
        location.geo._long = 37.6173
        markup = TLRPC.TL_replyInlineMarkup()
        row = TLRPC.TL_keyboardInlineButtonRow()
        row.buttons.add(TLRPC.TL_keyboardInlineButton(
            "Map", TLRPC.TL_inlineButtonTypeUrl("https://example.test/map")))
        markup.rows.add(row)
        with collect_effects() as effects:
            send_message({"peer": -42, "location": location,
                "message": "<b>Meet</b>", "notify": False,
                "replyToMsg": 17, "replyToTopMsg": 12,
                "replyMarkup": markup},
                parse_mode="HTML", account=3)
        self.assertEqual(effects, [{"type": "send_location", "account": 3,
            "peer": -42, "latitude": 55.7558, "longitude": 37.6173,
            "text": "Meet", "entities": [{"type": "tag_set",
                "offset": 0, "length": 4,
                "tags": [{"type": "bold"}]}],
            "reply_markup": {"kind": "inline", "rows": [[{
                "text": "Map", "kind": "url",
                "url": "https://example.test/map"}]]},
            "notify": False, "replyToMsg": 17, "replyToTopMsg": 12}])

    def test_send_message_maps_exteragram_poll_to_native_send_media(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC

        poll = TLRPC.TL_poll()
        poll.quiz = True
        poll.question.text = "Pick one"
        first = TLRPC.TL_pollAnswer()
        first.text.text = "A"
        first.option = b"a"
        second = TLRPC.TL_pollAnswer()
        second.text.text = "B"
        second.option = b"b"
        poll.answers.add(first)
        poll.answers.add(second)
        media = TLRPC.TL_messageMediaPoll()
        media.poll = poll
        result = TLRPC.TL_pollAnswerVoters()
        result.option = b"b"
        result.correct = True
        media.results.results.add(result)
        media.results.solution = "Because B"
        markup = TLRPC.TL_replyInlineMarkup()
        row = TLRPC.TL_keyboardInlineButtonRow()
        row.buttons.add(TLRPC.TL_keyboardInlineButton(
            "Details", TLRPC.TL_inlineButtonTypeUrl("https://example.test")))
        markup.rows.add(row)

        from unittest.mock import patch
        with patch("plugin_settings._plugin", return_value=None):
            with collect_effects() as effects:
                send_message({"peer": -42, "poll": media, "message": "Caption",
                    "notify": False, "scheduleDate": 1800000000,
                    "scheduleRepeatPeriod": 60, "replyToMsg": 17,
                    "replyToTopMsg": 12, "replyMarkup": markup}, account=3)

        self.assertEqual(len(effects), 1)
        effect = effects[0]
        self.assertEqual(effect["type"], "rpc_request")
        self.assertEqual(effect["account"], 3)
        self.assertEqual(effect["method"], "messages.sendMedia")
        self.assertEqual(effect["params"]["peer"], {
            "kind": "dialog", "id": -42, "access_hash": "0"})
        poll_data = effect["params"]["media"]
        self.assertEqual(poll_data["kind"], "poll")
        self.assertTrue(poll_data["poll"]["flags"]["quiz"])
        self.assertEqual(poll_data["poll"]["question"]["text"], "Pick one")
        self.assertEqual(poll_data["correct_answers"], [1])
        self.assertEqual(poll_data["solution"], "Because B")
        self.assertEqual(effect["params"]["message"], "Caption")
        self.assertEqual(effect["params"]["reply_to"], {
            "message_id": 17, "top_id": 12})
        self.assertEqual(effect["params"]["notify"], False)
        self.assertEqual(effect["params"]["schedule_date"], 1800000000)
        self.assertEqual(effect["params"]["schedule_repeat_period"], 60)
        self.assertEqual(effect["params"]["reply_markup"]["kind"], "inline")

    def test_send_message_rejects_poll_combined_with_other_media(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC

        with self.assertRaisesRegex(ValueError, "combine poll"):
            send_message({"peer": 42, "poll": TLRPC.TL_messageMediaPoll(),
                "location": TLRPC.TL_messageMediaGeo()})

    def test_send_message_rejects_out_of_range_location(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC

        location = TLRPC.TL_messageMediaGeo()
        location.geo.lat = 91
        location.geo._long = 37
        with self.assertRaisesRegex(ValueError, "latitude"):
            send_message({"peer": -42, "location": location})

    def test_send_message_rejects_media_and_unknown_desktop_params(self):
        with collect_effects():
            with self.assertRaises(NotImplementedError):
                send_message({"peer": -42, "message": "hello", "unknown": object()})

    def test_send_message_maps_local_photo_media_fields(self):
        with collect_effects() as effects:
            send_message({"peer": 42, "message": "<b>cap</b>",
                "photo": True, "path": "/tmp/photo.jpg",
                "sendingHighQuality": True, "hasMediaSpoilers": True,
                "ttl": 10, "replyToMsg": 7, "stars": 15,
                "quick_reply_shortcut_id": 4, "invert_media": True},
                parse_mode="HTML")
        self.assertEqual(effects[0], {
            "type": "send_media", "media_type": "photo", "account": None,
            "peer": 42, "path": "/tmp/photo.jpg", "caption": "cap",
            "entities": [{"type": "tag_set", "offset": 0, "length": 3,
                "tags": [{"type": "bold"}]}], "high_quality": True,
            "hasMediaSpoilers": True, "replyToMsg": 7, "notify": True,
            "ttl": 10, "stars": 15, "quick_reply_shortcut_id": 4,
            "invert_media": True})

    def test_send_media_supports_inline_reply_markup(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC
        markup = TLRPC.TL_replyInlineMarkup()
        row = TLRPC.TL_keyboardInlineButtonRow()
        button = TLRPC.TL_keyboardInlineButton(
            "Open", TLRPC.TL_inlineButtonTypeUrl("https://example.test"))
        row.buttons.add(button)
        markup.rows.add(row)

        with collect_effects() as effects:
            send_photo(42, "/tmp/photo.jpg", caption="photo",
                replyMarkup=markup)

        self.assertEqual(effects[0]["reply_markup"], {
            "kind": "inline", "rows": [[{
                "text": "Open", "kind": "url",
                "url": "https://example.test"}]]})

    def test_send_option_values_are_validated(self):
        with collect_effects():
            with self.assertRaises(TypeError):
                send_message({"peer": 1, "message": "x", "stars": True})
            with self.assertRaises(TypeError):
                send_message({"peer": 1, "message": "x",
                    "quick_reply_shortcut_id": -1})
            with self.assertRaises(TypeError):
                send_photo(1, "/tmp/photo.jpg", invert_media=1)

    def test_send_message_rejects_media_objects_without_local_path(self):
        with collect_effects():
            with self.assertRaises(TypeError):
                send_message({"peer": 42, "photo": object(), "caption": "x"})
            with self.assertRaises(TypeError):
                send_message({"peer": 42, "message": "x", "replyMarkup": object()})

    def test_send_message_serializes_inline_keyboard_markup(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC
        markup = TLRPC.TL_replyInlineMarkup()
        row = TLRPC.TL_keyboardInlineButtonRow()
        url = TLRPC.TL_keyboardInlineButton()
        url.text = "Open"
        url.type = TLRPC.TL_inlineButtonTypeUrl("https://example.test")
        callback = TLRPC.TL_keyboardInlineButton()
        callback.text = "Ping"
        callback.type = TLRPC.TL_inlineButtonTypeCallback(b"ping")
        row.buttons.add(url)
        row.buttons.add(callback)
        markup.rows.add(row)
        with collect_effects() as effects:
            send_message({"peer": 42, "message": "Choose", "replyMarkup": markup})
        self.assertEqual(effects[0]["reply_markup"], {
            "kind": "inline", "rows": [[
                {"text": "Open", "kind": "url", "url": "https://example.test"},
                {"text": "Ping", "kind": "callback", "data": "cGluZw==",
                    "requires_password": False}]]})

    def test_send_message_serializes_all_supported_inline_button_types(self):
        from android_telegram import install_modules
        install_modules()
        from org.telegram.tgnet import TLRPC
        types = [
            TLRPC.TL_inlineButtonTypeUrlAuth(
                "https://auth.example", "Continue", 7),
            TLRPC.TL_inlineButtonTypeWebView("https://web.example"),
            TLRPC.TL_inlineButtonTypeCallback(b"secret", True),
            TLRPC.TL_inlineButtonTypeGame(),
            TLRPC.TL_inlineButtonTypeBuy(),
            TLRPC.TL_inlineButtonTypeSwitchInline("find", True),
            TLRPC.TL_inlineButtonTypeUserProfile(12345),
            TLRPC.TL_inlineButtonTypeCopy("copy me"),
            TLRPC.TL_inlineButtonTypeDisabled(),
        ]
        types[5].peer_types.add(TLRPC.TL_inlineQueryPeerTypeChat())
        markup = TLRPC.TL_replyInlineMarkup()
        for index, button_type in enumerate(types):
            row = TLRPC.TL_keyboardInlineButtonRow()
            button = TLRPC.TL_keyboardInlineButton(f"Button {index}", button_type)
            if index == 2:
                button.style = TLRPC.TL_keyboardButtonStyle()
                button.style.bg_success = True
                button.style.icon = 987654
            row.buttons.add(button)
            markup.rows.add(row)
        with collect_effects() as effects:
            send_message({"peer": 42, "message": "Choose", "replyMarkup": markup})
        self.assertEqual(effects[0]["reply_markup"]["rows"], [
            [{"text": "Button 0", "kind": "url_auth", "url": "https://auth.example",
                "fwd_text": "Continue", "button_id": 7}],
            [{"text": "Button 1", "kind": "webview", "url": "https://web.example"}],
            [{"text": "Button 2", "kind": "callback", "data": "c2VjcmV0",
                "requires_password": True, "bg_primary": False, "bg_danger": False,
                "bg_success": True, "icon": "987654", "styled": True}],
            [{"text": "Button 3", "kind": "game"}],
            [{"text": "Button 4", "kind": "buy"}],
            [{"text": "Button 5", "kind": "switch_inline", "query": "find",
                "same_peer": True, "peer_types": ["chat"]}],
            [{"text": "Button 6", "kind": "user_profile", "user_id": "12345"}],
            [{"text": "Button 7", "kind": "copy", "copy_text": "copy me"}],
            [{"text": "Button 8", "kind": "disabled"}],
        ])

    def test_send_text_rejects_unsupported_or_invalid_arguments(self):
        with collect_effects():
            with self.assertRaises(TypeError):
                send_text(True, "hello")
            with self.assertRaises(TypeError):
                send_text(1, 123)
            with self.assertRaises(ValueError):
                send_text(1, "")
            with self.assertRaises(ValueError):
                send_text(1, "hello", parse_mode="invalid")
            with self.assertRaises(TypeError):
                send_text(1, "hello", disable_web_page_preview="yes")

    def test_send_text_disables_web_page_preview(self):
        with collect_effects() as effects:
            send_text(1, "https://example.test", disable_web_page_preview=True)
        self.assertFalse(effects[0]["searchLinks"])

    def test_send_text_markdown_and_reply_options_are_translated(self):
        with collect_effects() as effects, account_scope(7):
            send_text(-42, "**Hi** _you_", parse_mode="Markdown",
                account=7, replyToMsg=99, notify=False)
        self.assertEqual(effects[0], {
            "type": "send_message", "account": 7, "peer": -42,
            "text": "Hi you",
            "entities": [
                {"type": "tag_set", "offset": 0, "length": 2,
                    "tags": [{"type": "bold"}]},
                {"type": "tag_set", "offset": 3, "length": 3,
                    "tags": [{"type": "italic"}]}],
            "replyToMsg": 99, "notify": False})

    def test_html_formatter_uses_telegram_utf16_offsets(self):
        self.assertEqual(parse_text("<b>A &amp; 😀</b>", "HTML"), {
            "message": "A & 😀",
            "entities": [{"type": "tag_set", "offset": 0, "length": 6,
                "tags": [{"type": "bold"}]}]})

    def test_nested_html_styles_are_segmented_without_losing_outer_format(self):
        self.assertEqual(parse_text("<b>ab<i>cd</i>e</b>", "HTML"), {
            "message": "abcde",
            "entities": [
                {"type": "tag_set", "offset": 0, "length": 2,
                    "tags": [{"type": "bold"}]},
                {"type": "tag_set", "offset": 2, "length": 2,
                    "tags": [{"type": "bold"}, {"type": "italic"}]},
                {"type": "tag_set", "offset": 4, "length": 1,
                    "tags": [{"type": "bold"}]}]})

    def test_markdown_links_and_custom_emoji_keep_their_payloads(self):
        self.assertEqual(parse_text(
            "[site](https://example.test) ![x](tg://emoji?id=42)", "Markdown"), {
                "message": "site x",
                "entities": [
                    {"type": "tag_set", "offset": 0, "length": 4,
                        "tags": [{"type": "text_link", "url": "https://example.test"}]},
                    {"type": "custom_emoji", "offset": 5, "length": 1,
                        "document_id": 42}]})

    def test_queue_captures_plugin_account_context(self):
        with account_scope(7):
            future = run_on_queue(get_hook_account)
        self.assertEqual(future.result(timeout=2), 7)

    def test_delayed_queue_captures_plugin_account_context(self):
        with account_scope(12):
            future = run_on_queue(get_hook_account, delay=10)
        self.assertEqual(future.result(timeout=2), 12)

    def test_queue_context_does_not_leak_between_callbacks(self):
        with account_scope(19):
            captured = run_on_queue(get_hook_account)
        self.assertEqual(captured.result(timeout=2), 19)
        self.assertIsNone(run_on_queue(get_hook_account).result(timeout=2))

    def test_delayed_queue_future_can_be_cancelled_before_dispatch(self):
        called = []
        future = run_on_queue(lambda: called.append(True), delay=100)
        self.assertTrue(future.cancel())
        with self.assertRaises(CancelledError):
            future.result(timeout=2)
        self.assertEqual(called, [])

    def test_queue_validates_callback_queue_and_delay(self):
        with self.assertRaises(TypeError):
            run_on_queue(None)
        with self.assertRaises(ValueError):
            run_on_queue(lambda: None, queue_name="")
        with self.assertRaises(TypeError):
            run_on_queue(lambda: None, delay=True)
        with self.assertRaises(ValueError):
            run_on_queue(lambda: None, delay=float("inf"))

    def test_dispatch_queue_posts_runnables_serially_with_account_context(self):
        queue = get_queue_by_name("dispatchQueueTest")
        observed = []

        class Runnable:
            def run(self):
                observed.append((get_hook_account(), queue.isDispatchThread()))

        runnable = Runnable()
        with account_scope(31):
            future = queue.postRunnable(runnable)
        future.result(timeout=2)
        self.assertEqual(observed, [(31, True)])
        self.assertFalse(queue.isDispatchThread())

    def test_dispatch_queue_delayed_post_can_be_cancelled(self):
        queue = get_queue_by_name("dispatchQueueCancelTest")
        called = []
        runnable = lambda: called.append(True)
        future = queue.postRunnableDelayed(runnable, 100)
        self.assertTrue(queue.cancelRunnable(runnable))
        self.assertTrue(future.cancelled())
        self.assertEqual(called, [])

    def test_contacts_controller_reports_membership_and_loading_state(self):
        from unittest.mock import patch
        from android_telegram import ContactsController
        contexts = {22: {"contacts": [{"user_id": 101}, {"user_id": 202}],
            "contacts_loaded": False, "contacts_loading": True}}
        with patch("client_utils._account_contexts", contexts):
            controller = ContactsController.getInstance(22)
            self.assertTrue(controller.isContact(101))
            self.assertTrue(controller.isContact(202.0))
            self.assertFalse(controller.isContact(303))
            self.assertFalse(controller.isContact(True))
            self.assertTrue(controller.isLoadingContacts())
            contexts[22]["contacts_loading"] = False
            self.assertFalse(controller.isLoadingContacts())


if __name__ == "__main__":
    unittest.main()
