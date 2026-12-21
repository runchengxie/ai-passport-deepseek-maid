#pragma once
#include <cerrno>
#include <cstdint>

// No replay of a server request. Only retry before the WebSocket upgrade.
namespace LabLink {
inline bool RetryTcp(unsigned attempt, int native) {
    return attempt == 1 && (native == ETIMEDOUT || native == ECONNRESET || native == ECONNREFUSED ||
                            native == ENETUNREACH || native == EHOSTUNREACH);
}

// Allow the 5 s server credit timeout plus 3 s for its error to arrive.
inline bool Expired(int64_t last, int64_t now) { return last > 0 && now - last >= 8000000; }

inline bool Prefill(uint32_t id) { return id == 3 || id == 6; }
// Round 6 uses the previous completed fixed-prefill round as its reference.
inline unsigned Target(int64_t previous_gap_us) {
    return previous_gap_us < 0 ? 4 : previous_gap_us >= 60000 ? 6 : 2;
}
inline constexpr int kWaitMs = 160;
}  // namespace LabLink
