#pragma once
#include <esp_partition.h>
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include "bounded_whale_draw.h"
#include "frame_rle.h"

class CompanionFrames {
    static constexpr size_t kLegacyOffset = 0x200000;
    uint32_t pack_offset_ = kLegacyOffset;
    const esp_partition_t* partition_ = nullptr;
    uint32_t size_ = 0;
    uint16_t frames_ = 0;
    static uint32_t U32(const uint8_t* p) {
        return p[0] | uint32_t(p[1]) << 8 | uint32_t(p[2]) << 16 | uint32_t(p[3]) << 24;
    }
    static uint16_t U16(const uint8_t* p) { return p[0] | uint16_t(p[1]) << 8; }
    class Reader {
        const esp_partition_t* partition_;
        uint32_t offset_, remaining_;
        std::array<uint8_t, 256> buffer_{};
        size_t used_ = 0, filled_ = 0;

    public:
        bool failed = false;
        Reader(const esp_partition_t* p, uint32_t off, uint32_t size)
            : partition_(p), offset_(off), remaining_(size) {}
        bool Byte(uint8_t& value) {
            if (!remaining_ || failed)
                return false;
            if (used_ == filled_) {
                filled_ = std::min<size_t>(remaining_, buffer_.size());
                if (esp_partition_read(partition_, offset_, buffer_.data(), filled_) != ESP_OK) {
                    failed = true;
                    return false;
                }
                offset_ += filled_;
                used_ = 0;
            }
            value = buffer_[used_++];
            --remaining_;
            return true;
        }
    };

public:
    static constexpr int kWidth = 96, kHeight = 112;
    bool Initialize() {
        // A failed reinitialization must not leave an earlier pack usable.
        frames_ = 0;
        size_ = 0;
        pack_offset_ = kLegacyOffset;
        partition_ =
            esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "assets");
        if (!partition_ || partition_->size < 32)
            return false;
        uint32_t declared_size = 0;
        uint8_t base_header[12]{};
        if (esp_partition_read(partition_, 0, base_header, sizeof(base_header)) == ESP_OK) {
            const uint32_t base_length = U32(base_header + 8);
            if (base_length > 0 && base_length <= partition_->size - 12) {
                const uint32_t base_end = 12 + base_length;
                uint8_t locator[16]{};
                if (sizeof(locator) <= partition_->size - base_end &&
                    esp_partition_read(partition_, base_end, locator, sizeof(locator)) == ESP_OK &&
                    std::memcmp(locator, "WLOC01\0", 8) == 0) {
                    pack_offset_ = U32(locator + 8);
                    declared_size = U32(locator + 12);
                    if (pack_offset_ % 4096 || pack_offset_ < base_end + sizeof(locator) ||
                        pack_offset_ > partition_->size || declared_size < 32 ||
                        declared_size > partition_->size - pack_offset_)
                        return false;
                }
            }
        }
        std::array<uint8_t, 32> header{};
        if (pack_offset_ > partition_->size || header.size() > partition_->size - pack_offset_ ||
            esp_partition_read(partition_, pack_offset_, header.data(), header.size()) != ESP_OK ||
            std::memcmp(header.data(), "WHALE02\0", 8) || U16(header.data() + 8) != kWidth ||
            U16(header.data() + 10) != kHeight || header[12] != 5 || header[13] != 4)
            return false;
        const auto frames = U16(header.data() + 14);
        const auto size = U32(header.data() + 16);
        const auto table_size = U32(header.data() + 20);
        if (!frames || frames > 100 || table_size != uint32_t(frames) * 4 * 8 ||
            size < 32 + table_size || size > partition_->size - pack_offset_ ||
            (declared_size && size != declared_size))
            return false;
        frames_ = frames;
        size_ = size;
        return true;
    }
#if defined(CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT) && \
    CONFIG_AI_PASSPORT_BOUNDED_RENDER_EXPERIMENT
    bool View(unsigned mode, unsigned frame, bounded_whale::FrameView& view) const {
        view = {};
        if (!partition_ || !frames_ || mode >= 4)
            return false;
        uint8_t entry[8]{}, length[4]{};
        const auto index = mode * frames_ + frame % frames_;
        if (esp_partition_read(partition_, pack_offset_ + 32 + index * 8, entry, sizeof(entry)) !=
            ESP_OK)
            return false;
        const auto offset = U32(entry), bytes = U32(entry + 4);
        if (offset < 32 + uint32_t(frames_) * 4 * 8 || offset > size_ || bytes < 6 ||
            bytes > kWidth * kHeight * 4 || bytes > size_ - offset)
            return false;
        const size_t begin = pack_offset_ + offset;
        if (esp_partition_read(partition_, begin, length, sizeof(length)) != ESP_OK)
            return false;
        const auto colors = U32(length);
        if (!colors || colors >= bytes - 4)
            return false;
        view = {partition_,
                [](const void* context, size_t at, void* output, size_t size) {
                    const auto* p = static_cast<const esp_partition_t*>(context);
                    return at <= p->size && size <= p->size - at &&
                           esp_partition_read(p, at, output, size) == ESP_OK;
                },
                partition_->size,
                begin + 4,
                colors,
                begin + 4 + colors,
                bytes - 4 - colors,
                true};
        return true;
    }
#endif
    bool Load(unsigned mode, unsigned frame, uint16_t* pixels, uint8_t* alpha) {
        if (!partition_ || !frames_ || mode >= 4)
            return false;
        uint8_t entry[8]{};
        const auto index = mode * frames_ + frame % frames_;
        if (esp_partition_read(partition_, pack_offset_ + 32 + index * 8, entry, sizeof(entry)) !=
            ESP_OK)
            return false;
        const auto offset = U32(entry), bytes = U32(entry + 4);
        if (offset < 32 + uint32_t(frames_) * 4 * 8 || offset > size_ || bytes == 0 ||
            bytes > kWidth * kHeight * 4 || bytes > size_ - offset)
            return false;
        Reader reader(partition_, pack_offset_ + offset, bytes);
        return DecodeAlphaFrame(reader, pixels, alpha, kWidth * kHeight) && !reader.failed;
    }
};
