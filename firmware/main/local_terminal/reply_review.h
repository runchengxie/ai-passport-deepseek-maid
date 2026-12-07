#pragma once
#include <cstddef>
#include <string>
#include <string_view>

// Volatile, bounded last-reply text. Pagination uses the caller's real font/layout.
class ReplyReview {
    std::string text_;
    size_t start_ = 0;
    bool truncated_ = false;

    static size_t CharacterBytes(std::string_view s, size_t at) {
        const auto first = static_cast<unsigned char>(s[at]);
        if (first < 0x80)
            return 1;
        const size_t n = first >= 0xc2 && first <= 0xdf   ? 2
                         : first >= 0xe0 && first <= 0xef ? 3
                         : first >= 0xf0 && first <= 0xf4 ? 4
                                                          : 0;
        if (!n || at + n > s.size())
            return 0;
        unsigned cp = first & ((1u << (7 - n)) - 1);
        for (size_t i = 1; i < n; ++i) {
            const auto c = static_cast<unsigned char>(s[at + i]);
            if ((c & 0xc0) != 0x80)
                return 0;
            cp = (cp << 6) | (c & 0x3f);
        }
        if ((n == 2 && cp < 0x80) || (n == 3 && cp < 0x800) || (n == 4 && cp < 0x10000) ||
            cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff))
            return 0;
        return n;
    }
    template <class Fits>
    size_t End(size_t start, Fits fits) const {
        size_t end = start;
        while (end < text_.size()) {
            const size_t next = end + CharacterBytes(text_, end);
            if (!fits(std::string_view(text_).substr(start, next - start)) && end != start)
                break;
            end = next;  // At least one valid codepoint: paging must always progress.
        }
        return end;
    }

public:
    static constexpr size_t kMaxBytes = 1024;
    void Set(std::string_view input) {
        text_.clear();
        start_ = 0;
        size_t at = 0;
        while (at < input.size()) {
            const size_t n = CharacterBytes(input, at);
            const bool control =
                n == 1 && (static_cast<unsigned char>(input[at]) < 0x20 || input[at] == 0x7f) &&
                input[at] != '\n';
            const size_t bytes = n ? n : 1;
            if (text_.size() + bytes > kMaxBytes)
                break;
            if (!n || control)
                text_ += '?';
            else
                text_.append(input.substr(at, n));
            at += n ? n : 1;
        }
        truncated_ = at != input.size();
    }
    const std::string& Text() const { return text_; }
    bool Truncated() const { return truncated_; }
    void First() { start_ = 0; }
    template <class Fits>
    std::string_view Page(Fits fits) const {
        return std::string_view(text_).substr(start_, End(start_, fits) - start_);
    }
    template <class Fits>
    bool Next(Fits fits) {
        const size_t next = End(start_, fits);
        if (next == text_.size())
            return false;
        start_ = next;
        return true;
    }
    template <class Fits>
    bool Previous(Fits fits) {
        if (!start_)
            return false;
        size_t previous = 0, cursor = 0;
        while (cursor < start_) {
            previous = cursor;
            cursor = End(cursor, fits);
        }
        start_ = previous;
        return true;
    }
};
