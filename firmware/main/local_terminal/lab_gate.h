#pragma once
#include <algorithm>
#include <cstdint>

// Replay bench only. Store power buckets, never microphone samples.
class LabGate {
    uint8_t bins_[31]{};
    unsigned frames_ = 0, hold_ = 0;
    uint32_t threshold_ = 0;

public:
    bool Pass(const int16_t* samples) {
        int64_t sum = 0, squares = 0;
        for (int i = 0; i < 160; ++i) {
            const int32_t x = samples[i];
            sum += x;
            squares += x * x;
        }
        // Subtract the per-frame DC component before estimating the noise floor.
        const uint32_t power = (160 * squares - sum * sum) / (160 * 160);
        unsigned bucket = 0;
        for (auto n = power; n > 1; n >>= 1)
            ++bucket;
        ++bins_[bucket];
        const bool warmup = threshold_ == 0;
        if (!warmup && power >= threshold_)
            hold_ = 61;
        const bool pass = warmup || hold_ != 0;
        if (hold_)
            --hold_;
        if (++frames_ == 100) {
            // Use four times the lower bound of the preceding second's 20th percentile.
            unsigned count = 0;
            for (unsigned i = 0; i < 31; ++i) {
                count += bins_[i];
                if (count >= 20) {
                    threshold_ = std::max<uint32_t>(1024, 4u << i);
                    break;
                }
            }
            std::fill_n(bins_, 31, 0);
            frames_ = 0;
        }
        return pass;
    }
};
