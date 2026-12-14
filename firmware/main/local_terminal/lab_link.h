#pragma once
#include <cerrno>
#include <cstdint>

// No replay of a server request. Only retry before the WebSocket upgrade.
namespace LabLink {
inline bool RetryTcp(unsigned attempt, int native) {
    return attempt == 1 && (native == ETIMEDOUT || native == ECONNRESET || native == ECONNREFUSED ||
                            native == ENETUNREACH || native == EHOSTUNREACH);
}

inline bool Prefill(uint32_t id) { return id == 3 || id == 6; }
inline constexpr unsigned kPackets = 4;
inline constexpr int kWaitMs = 160;
}  // namespace LabLink
