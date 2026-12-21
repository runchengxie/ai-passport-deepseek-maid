#pragma once
#include <cstddef>
#include <cstdint>
#include <type_traits>

// Experimental host-verifiable foundation; not connected to the production renderer.
// Reader.Byte must be bounded to exactly one WHALE02 color or alpha stream.
// A false result is sticky, including premature Finish and requests beyond count.
// Whole-stream validation must call Finish to reject missing/trailing output.
// Partial sampling may stop early only after a separate cursor has completely
// validated the same explicitly immutable backing snapshot.
// Callers must also reject reader I/O errors: Byte(false) alone cannot distinguish EOF.
template <class Reader, class Value>
class FrameRleCursor {
    static_assert(std::is_same<Value, uint8_t>::value || std::is_same<Value, uint16_t>::value,
                  "Only WHALE02 A8 and RGB565 values are supported");
    Reader& reader_;
    size_t remaining_, pending_ = 0;
    Value repeated_ = 0;
    bool repeat_ = false, failed_ = false, finished_ = false;

    bool ValueByte(Value& value) {
        uint8_t lo = 0;
        if (!reader_.Byte(lo))
            return false;
        value = lo;
        if constexpr (sizeof(Value) == 2) {
            uint8_t hi = 0;
            if (!reader_.Byte(hi))
                return false;
            value = static_cast<Value>(value | (uint16_t(hi) << 8));
        }
        return true;
    }
    bool Consume(Value* output, size_t count) {
        if (failed_ || finished_ || count > remaining_)
            return Fail();
        while (count) {
            if (!pending_) {
                uint8_t command = 0;
                if (!reader_.Byte(command))
                    return Fail();
                pending_ = (command & 0x7f) + 1;
                repeat_ = (command & 0x80) != 0;
                if (pending_ > remaining_)
                    return Fail();
                if (repeat_ && !ValueByte(repeated_))
                    return Fail();
            }
            Value value = repeated_;
            if (!repeat_ && !ValueByte(value))
                return Fail();
            if (output)
                *output++ = value;
            --pending_;
            --remaining_;
            --count;
        }
        return true;
    }
    bool Fail() {
        failed_ = true;
        return false;
    }

public:
    FrameRleCursor(Reader& reader, size_t count) : reader_(reader), remaining_(count) {
        if (!count)
            failed_ = true;
    }
    bool Read(Value* output, size_t count) {
        if (!output && count)
            return Fail();
        return Consume(output, count);
    }
    bool Skip(size_t count) { return Consume(nullptr, count); }
    bool Finish() {
        if (failed_)
            return false;
        if (finished_)
            return true;
        uint8_t extra = 0;
        if (remaining_ || pending_ || reader_.Byte(extra))
            return Fail();
        finished_ = true;
        return true;
    }
};
