#pragma once

#include "sdkconfig.h"

#if CONFIG_LOCAL_HEAP_CHECKS
#if !CONFIG_LOCAL_STANDALONE || !CONFIG_IDF_TARGET_ESP32C3 || CONFIG_LOCAL_USB_TRANSPORT
#error "Local heap checks require the ESP32-C3 standalone Wi-Fi application"
#endif
#include <esp_heap_caps.h>
#include <esp_rom_sys.h>
#include <esp_system.h>
#endif

namespace LocalHeapChecks {

// Stable diagnostic IDs. Keep existing values when adding boundaries.
enum class Stage : unsigned {
    CaptureBeforeDisable = 100,
    CaptureAfterDisable = 101,
    CaptureBeforeRelease = 102,
    CaptureAfterRelease = 103,
    CaptureBeforeReset = 104,
    CaptureAfterReset = 105,
    AudioBeforeReset = 200,
    AudioAfterReset = 201,
    AudioBeforeSend = 202,
    AudioAfterSend = 203,
    AudioBeforeEnable = 204,
    AudioAfterEnable = 205,
    AudioBeforeClear = 206,
    AudioAfterClear = 207,
    AudioBeforeStatus = 208,
    AudioAfterStatus = 209,
    AudioBeforeEmotion = 210,
    AudioAfterEmotion = 211,
    ModelBeforeInit = 300,
    ModelAfterInit = 301,
    WakeNetBeforeCreate = 302,
    WakeNetAfterCreate = 303,
    WakeNetBeforeDestroy = 304,
    WakeNetAfterDestroy = 305,
    ModelBeforeDeinit = 306,
    ModelAfterDeinit = 307,
    MonitorPeriodic = 400,
};

inline void Check(Stage stage) {
#if CONFIG_LOCAL_HEAP_CHECKS
    const char* label = "unknown";
    switch (stage) {
        case Stage::MonitorPeriodic:
            label = "monitor_periodic";
            break;
        case Stage::CaptureBeforeDisable:
            label = "capture_before_disable";
            break;
        case Stage::CaptureAfterDisable:
            label = "capture_after_disable";
            break;
        case Stage::CaptureBeforeRelease:
            label = "capture_before_release";
            break;
        case Stage::CaptureAfterRelease:
            label = "capture_after_release";
            break;
        case Stage::CaptureBeforeReset:
            label = "capture_before_reset";
            break;
        case Stage::CaptureAfterReset:
            label = "capture_after_reset";
            break;
        case Stage::AudioBeforeReset:
            label = "audio_before_reset";
            break;
        case Stage::AudioAfterReset:
            label = "audio_after_reset";
            break;
        case Stage::AudioBeforeSend:
            label = "audio_before_send";
            break;
        case Stage::AudioAfterSend:
            label = "audio_after_send";
            break;
        case Stage::AudioBeforeEnable:
            label = "audio_before_enable";
            break;
        case Stage::AudioAfterEnable:
            label = "audio_after_enable";
            break;
        case Stage::AudioBeforeClear:
            label = "audio_before_clear";
            break;
        case Stage::AudioAfterClear:
            label = "audio_after_clear";
            break;
        case Stage::AudioBeforeStatus:
            label = "audio_before_status";
            break;
        case Stage::AudioAfterStatus:
            label = "audio_after_status";
            break;
        case Stage::AudioBeforeEmotion:
            label = "audio_before_emotion";
            break;
        case Stage::AudioAfterEmotion:
            label = "audio_after_emotion";
            break;
        case Stage::ModelBeforeInit:
            label = "model_before_init";
            break;
        case Stage::ModelAfterInit:
            label = "model_after_init";
            break;
        case Stage::WakeNetBeforeCreate:
            label = "wakenet_before_create";
            break;
        case Stage::WakeNetAfterCreate:
            label = "wakenet_after_create";
            break;
        case Stage::WakeNetBeforeDestroy:
            label = "wakenet_before_destroy";
            break;
        case Stage::WakeNetAfterDestroy:
            label = "wakenet_after_destroy";
            break;
        case Stage::ModelBeforeDeinit:
            label = "model_before_deinit";
            break;
        case Stage::ModelAfterDeinit:
            label = "model_after_deinit";
            break;
    }
    // ROM output avoids constructing a log buffer on the heap under investigation.
    // The marker means the check was entered, not that it passed.
    esp_rom_printf("PassportHeap stage=%u label=%s\n", static_cast<unsigned>(stage), label);
    if (!heap_caps_check_integrity_all(true)) {
        esp_system_abort("Local heap integrity check failed");
    }
#else
    (void)stage;
#endif
}

}  // namespace LocalHeapChecks
