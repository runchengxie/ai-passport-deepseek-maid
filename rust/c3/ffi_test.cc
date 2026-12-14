// Host-only ABI checks for the same C++ wrapper used by the C3 USB worker.
#include <cassert>
#include "local_terminal/usb_link_envelope.h"

int main() {
    std::array<uint8_t, UsbWire::kOverhead + UsbWire::kMaxPayload> wire{};
    std::array<uint8_t, UsbLinkEnvelope::kMaxPayload> data{};
    data.fill(0xff);
    assert(!UsbLinkEnvelope::Encode(7, false, data.data(), 1, wire.data(), wire.size()));
    assert(
        !UsbLinkEnvelope::Encode(7, true, data.data(), data.size(), wire.data(), wire.size() - 1));
    assert(UsbLinkEnvelope::Encode(7, true, data.data(), data.size(), wire.data(), wire.size()) ==
           wire.size());
    UsbWire::Decoder decoder;
    int count = 0;
    for (auto byte : wire) {
        decoder.Byte(byte, 0, [&](uint8_t kind, const uint8_t* payload, size_t size) {
            bool binary = false;
            assert(!UsbLinkEnvelope::Decode(8, kind, payload, size, binary));
            assert(UsbLinkEnvelope::Decode(7, kind, payload, size, binary));
            assert(binary && size == data.size() && !std::memcmp(payload, data.data(), size));
            ++count;
        });
    }
    assert(count == 1);
}
