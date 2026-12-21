#include "performance_monitor.h"

#include <esp_heap_caps.h>
#include <esp_log.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <array>
#include <cstring>
#include <memory>
#include <new>

#include "application.h"
#include "heap_checks.h"
#include "performance_sample.h"

namespace {
constexpr char kTag[] = "PassportPerf";
constexpr size_t kMaxTasks = 32;
struct Snapshot {
    std::array<TaskStatus_t, kMaxTasks> tasks;
    std::array<std::array<char, configMAX_TASK_NAME_LEN>, kMaxTasks> names;
    TaskStatus_t& operator[](size_t i) { return tasks[i]; }
};

UBaseType_t Capture(Snapshot& snapshot, configRUN_TIME_COUNTER_TYPE& total) {
    // On this C3-only diagnostic task, keep TCB names alive while copying them.
    vTaskSuspendAll();
    auto count = uxTaskGetSystemState(snapshot.tasks.data(), kMaxTasks, &total);
    for (UBaseType_t i = 0; i < count; ++i) {
        auto& name = snapshot.names[i];
        std::strncpy(name.data(), snapshot[i].pcTaskName, name.size() - 1);
        name.back() = 0;
        snapshot[i].pcTaskName = name.data();
    }
    xTaskResumeAll();
    return count;
}

void Monitor(void*) {
    auto before = std::unique_ptr<Snapshot>(new (std::nothrow) Snapshot);
    auto after = std::unique_ptr<Snapshot>(new (std::nothrow) Snapshot);
    if (!before || !after) {
        ESP_LOGW(kTag, "No diagnostic snapshot memory; monitor disabled");
    } else {
        configRUN_TIME_COUNTER_TYPE previous_total = 0;
        UBaseType_t previous_count = Capture(*before, previous_total);
        for (;;) {
            const int start_state = Application::GetInstance().GetDeviceState();
            vTaskDelay(pdMS_TO_TICKS(5000));
            // Diagnostic builds also check idle periods without user interactions.
            // Run here, outside the scheduler-suspended snapshot and audio/UI tasks.
            LocalHeapChecks::Check(LocalHeapChecks::Stage::MonitorPeriodic);
            configRUN_TIME_COUNTER_TYPE current_total = 0;
            const auto count = Capture(*after, current_total);
            const uint32_t total = RuntimeDelta(current_total, previous_total);
            uint32_t idle = 0;
            bool idle_matched = false;
            if (count && previous_count && total) {
                for (UBaseType_t i = 0; i < count; ++i) {
                    const auto& task = (*after)[i];
                    for (UBaseType_t j = 0; j < previous_count; ++j) {
                        const auto& previous = (*before)[j];
                        // Task numbers distinguish a reused handle after task deletion.
                        if (task.xHandle != previous.xHandle ||
                            task.xTaskNumber != previous.xTaskNumber)
                            continue;
                        const auto delta =
                            RuntimeDelta(task.ulRunTimeCounter, previous.ulRunTimeCounter);
                        if (std::strncmp(task.pcTaskName, "IDLE", 4) == 0) {
                            idle += delta;
                            idle_matched = true;
                        }
                        if (std::strcmp(task.pcTaskName, "lvgl") == 0 ||
                            std::strcmp(task.pcTaskName, "opus_codec") == 0 ||
                            std::strcmp(task.pcTaskName, "audio_output") == 0) {
                            ESP_LOGI("PassportSchedule", "task=%s priority=%u base=%u state=%u",
                                     task.pcTaskName, unsigned(task.uxCurrentPriority),
                                     unsigned(task.uxBasePriority), unsigned(task.eCurrentState));
                        }
                        ESP_LOGI(kTag, "task=%s cpu_pct=%u stack_min_bytes=%u", task.pcTaskName,
                                 RuntimeShare(delta, total), unsigned(task.usStackHighWaterMark));
                        break;
                    }
                }
                if (idle_matched)
                    ESP_LOGI(kTag, "state_start=%d state_end=%d cpu_pct=%u idle_pct=%u",
                             start_state, int(Application::GetInstance().GetDeviceState()),
                             100 - RuntimeShare(idle, total), RuntimeShare(idle, total));
            } else {
                ESP_LOGW(kTag, "Snapshot unavailable (task limit %u); skipping CPU interval",
                         unsigned(kMaxTasks));
            }
            ESP_LOGI(
                kTag, "heap_internal=%u heap_min=%u heap_largest=%u",
                unsigned(heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT)),
                unsigned(heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT)),
                unsigned(heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT)));
            before.swap(after);
            previous_count = count;
            previous_total = current_total;
        }
    }
    // Free snapshots before self-deletion (FreeRTOS does not unwind C++ stacks).
    before.reset();
    after.reset();
    vTaskDelete(nullptr);
}
}  // namespace

void StartLocalPerformanceMonitor() {
    if (xTaskCreate(Monitor, "passport_perf", 4096, nullptr, tskIDLE_PRIORITY + 1, nullptr) !=
        pdPASS)
        ESP_LOGW(kTag, "Cannot start diagnostic task; continuing without diagnostics");
}
