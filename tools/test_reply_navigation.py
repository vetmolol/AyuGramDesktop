"""Exercise the actual reply-navigation method with MSVC checked iterators.

Run from a Visual Studio Native Tools prompt. Only a small standalone harness
is compiled; Qt and the application build are not required.
"""

import pathlib
import subprocess
import tempfile


ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Telegram/SourceFiles/history/view/history_view_list_widget.cpp"
text = SOURCE.read_text(encoding="utf-8")
start = text.index("void ListWidget::replyNextMessage(")
finish = text.index("\nvoid ListWidget::setEmptyInfoWidget", start)
method = text[start:finish]

prefix = r'''
#include <algorithm>
#include <cassert>
#include <crtdbg.h>
#include <initializer_list>
#include <iostream>
#include <memory>
#include <ranges>
#include <vector>

template <typename T> using not_null = T;
using FullMsgId = int;
namespace ranges {
namespace views = std::views;
using std::ranges::find_if;
}
struct Item {
    int id;
    bool regular = true;
    bool ephemeral = false;
    int fullId() const { return id; }
    bool isRegular() const { return regular; }
};
struct Element {
    Item item;
    Item *data() { return &item; }
};
bool CanReplyToEphemeral(Item *item) { return item->ephemeral; }
struct ElementPtr {
    std::unique_ptr<Element> value;
    ElementPtr(std::unique_ptr<Element> element) : value(std::move(element)) {}
    operator Element *() const { return value.get(); }
    Element *get() const { return value.get(); }
    Element *operator->() const { return get(); }
};
struct ListWidget {
    std::vector<ElementPtr> _items;
    struct {
        std::vector<int> values;
        void fire_copy(int id) { values.push_back(id); }
    } _requestedToShowMessage;
    struct {
        bool cleared = false;
        void clear() { cleared = true; }
    } _highlighter;
    std::vector<int> replies;
    void replyToMessageRequestNotify(std::initializer_list<int> ids) {
        replies.push_back(ids.size() ? *ids.begin() : 0);
    }
    void replyNextMessage(FullMsgId fullId, bool next);
    void reset() {
        replies.clear();
        _requestedToShowMessage.values.clear();
        _highlighter.cleared = false;
    }
    void expect(std::initializer_list<int> ids) {
        assert(replies == std::vector<int>(ids));
        if (replies.size() && replies.back() == 0) {
            assert(_highlighter.cleared);
            assert(_requestedToShowMessage.values.empty());
        } else {
            assert(_requestedToShowMessage.values == replies);
        }
        reset();
    }
};
'''

suffix = r'''
int main() {
    _CrtSetReportMode(_CRT_ASSERT, _CRTDBG_MODE_FILE);
    _CrtSetReportFile(_CRT_ASSERT, _CRTDBG_FILE_STDERR);
    ListWidget list;
    list._items.push_back(std::make_unique<Element>(Element{{1}}));
    // Regression: Ctrl+Down while replying to the newest (and only) item.
    list.replyNextMessage(1, true);
    list.expect({0});
    list.replyNextMessage(1, false);
    list.expect({});
    list._items.clear();
    list.replyNextMessage(0, false);
    list.expect({});
    list.replyNextMessage(0, true);
    list.expect({0});
    for (int id = 1; id <= 3; ++id) {
        list._items.push_back(std::make_unique<Element>(Element{{id}}));
    }
    list.replyNextMessage(3, true);
    list.expect({0});
    list.replyNextMessage(1, false);
    list.expect({});
    list.replyNextMessage(2, true);
    list.expect({3});
    list.replyNextMessage(2, false);
    list.expect({1});
    list.replyNextMessage(0, false);
    list.expect({3});
    list.replyNextMessage(99, false);
    list.expect({3});
    list.replyNextMessage(99, true);
    list.expect({0});
    list._items[1]->item.regular = false;
    list.replyNextMessage(1, true);
    list.expect({3});
    list.replyNextMessage(3, false);
    list.expect({1});
    list._items[1]->item.ephemeral = true;
    list.replyNextMessage(1, true);
    list.expect({2});
    list._items[2]->item.regular = false;
    list.replyNextMessage(2, true);
    list.expect({0});
    std::cout << "Reply navigation: 15 checked-iterator boundary cases passed\n";
}
'''

with tempfile.TemporaryDirectory(prefix="ayu-reply-navigation-") as temporary:
    directory = pathlib.Path(temporary)
    source = directory / "reply_navigation.cpp"
    executable = directory / "reply_navigation.exe"
    source.write_text(prefix + method + suffix, encoding="utf-8")
    subprocess.run(
        ["cl", "/nologo", "/std:c++20", "/EHsc", "/MDd", "/W4", "/WX",
         str(source), f"/Fe:{executable}"],
        cwd=directory,
        check=True,
    )
    subprocess.run([str(executable)], cwd=directory, check=True)
