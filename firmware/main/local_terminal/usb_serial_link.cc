#include "usb_serial_link.h"
#include <driver/usb_serial_jtag.h>
#include <esp_random.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <algorithm>
#include <atomic>
#include <mutex>
#include <new>
#include "usb_link_envelope.h"
#include "usb_tx_queue.h"
#include "usb_wire.h"

namespace {
std::atomic<bool> driver_owned{false};
}
struct UsbSerialLink::State {
    std::atomic<bool> running{true}, connected{true};
    std::mutex callbacks_mutex, queue_mutex;
    DataCallback data;
    std::function<void()> closed;
    UsbTxQueue queue;
    const uint32_t link_id = [] {
        auto id = esp_random();
        return id ? id : 1U;
    }();
    UsbWire::Decoder decoder;
    std::array<uint8_t, UsbWire::kMaxPayload + UsbWire::kOverhead> tx{};
};

UsbSerialLink::~UsbSerialLink() {
    if (state_) {
        std::lock_guard<std::mutex> lock(state_->callbacks_mutex);
        state_->data = nullptr;
        state_->closed = nullptr;
        state_->connected = false;
        state_->running = false;
    }
    // Worker retains State and uninstalls its driver; main never joins a USB write.
}
bool UsbSerialLink::Connect() {
    bool expected = false;
    if (state_ || !driver_owned.compare_exchange_strong(expected, true))
        return false;
    if (usb_serial_jtag_is_driver_installed() || !usb_serial_jtag_is_connected()) {
        driver_owned = false;
        return false;
    }
    // Only the replay bench budgets additional RX space for bursts during display work.
#if CONFIG_LOCAL_REPLAY_LAB
    usb_serial_jtag_driver_config_t config{512, 2048};
#else
    usb_serial_jtag_driver_config_t config{512, 512};
#endif
    if (usb_serial_jtag_driver_install(&config) != ESP_OK) {
        driver_owned = false;
        return false;
    }
    state_ = std::make_shared<State>();
    state_->data = data_;
    state_->closed = closed_;
    auto job = new (std::nothrow) std::shared_ptr<State>(state_);
    if (!job || xTaskCreate(Worker, "passport_usb", 6144, job, 2, nullptr) != pdPASS) {
        delete job;
        state_.reset();
        usb_serial_jtag_driver_uninstall();
        driver_owned = false;
        return false;
    }
    return true;
}
bool UsbSerialLink::IsConnected() const { return state_ && state_->connected.load(); }
bool UsbSerialLink::Send(const void* data, size_t size, bool binary) {
    if (!IsConnected() || size > UsbLinkEnvelope::kMaxPayload || (size && !data))
        return false;
    std::lock_guard<std::mutex> lock(state_->queue_mutex);
    return state_->connected &&
           state_->queue.Push(size ? std::string(static_cast<const char*>(data), size) : "",
                              binary);
}
void UsbSerialLink::Worker(void* arg) {
    auto job = std::unique_ptr<std::shared_ptr<State>>(static_cast<std::shared_ptr<State>*>(arg));
    auto state = std::move(*job);
    job.reset();
    uint8_t input[256];
    while (state->running && usb_serial_jtag_is_connected()) {
        std::optional<UsbTxQueue::Message> message;
        {
            std::lock_guard<std::mutex> lock(state->queue_mutex);
            message = state->queue.Pop();
        }
        if (message) {
            const auto size = UsbLinkEnvelope::Encode(
                state->link_id, message->binary,
                reinterpret_cast<const uint8_t*>(message->payload.data()), message->payload.size(),
                state->tx.data(), state->tx.size());
            size_t sent = 0;
            const auto deadline = esp_timer_get_time() + 500000;
            while (sent < size && state->running && esp_timer_get_time() < deadline) {
                const int count = usb_serial_jtag_write_bytes(
                    state->tx.data() + sent, std::min<size_t>(256, size - sent), pdMS_TO_TICKS(10));
                if (count < 0 || size_t(count) > size - sent)
                    break;
                sent += count;
            }
            if (!size || sent != size)
                break;
        }
        const int count = usb_serial_jtag_read_bytes(input, sizeof(input), pdMS_TO_TICKS(10));
        if (count < 0 || count > int(sizeof(input)))
            break;
        const auto now_ms = static_cast<uint64_t>(esp_timer_get_time() / 1000);
        state->decoder.Expire(now_ms);
        for (int i = 0; i < count && state->running; ++i) {
            state->decoder.Byte(
                input[i], now_ms, [&](uint8_t kind, const uint8_t* payload, size_t size) {
                    std::lock_guard<std::mutex> lock(state->callbacks_mutex);
                    bool binary = false;
                    if (state->running && state->data &&
                        UsbLinkEnvelope::Decode(state->link_id, kind, payload, size, binary))
                        state->data(reinterpret_cast<const char*>(payload), size, binary);
                });
        }
    }
    state->connected = false;
    {
        std::lock_guard<std::mutex> lock(state->queue_mutex);
        state->queue.Clear();
    }
    {
        std::lock_guard<std::mutex> lock(state->callbacks_mutex);
        if (state->running && state->closed)
            state->closed();
        state->data = nullptr;
        state->closed = nullptr;
        state->running = false;
    }
    usb_serial_jtag_driver_uninstall();
    driver_owned = false;
    state.reset();
    vTaskDelete(nullptr);
}
