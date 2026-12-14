#pragma once
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/event_groups.h>
#include <freertos/task.h>
#include <atomic>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include "audio_service.h"
#include "bounded_queue.h"
#include "device_state_machine.h"
#include "protocol.h"
#include "turn_controller.h"

// Narrow hardware compatibility facade; the implementation is the local product runtime.
class Application {
public:
    static Application& GetInstance() {
        static Application instance;
        return instance;
    }
    Application(const Application&) = delete;
    Application& operator=(const Application&) = delete;
    void Initialize();
    void Run();
    DeviceState GetDeviceState() const { return state_machine_.GetState(); }
    bool SetDeviceState(DeviceState state);
    void Schedule(std::function<void()>&& work);
    void Alert(const char* status, const char* message, const char* emotion = "",
               const std::string_view& sound = "");
    void DismissAlert();
    void StartListening();
    void StopListening();
    void ToggleChatState();
    void AbortSpeaking(AbortReason reason);
    void SetLocalMenuActive(bool active);
    void ToggleLocalWake();
    void ToggleAutoStop();
    void CycleScreenTimeout();
    void NotifyInteraction();
    bool LocalResponsePending() const { return !turn_.CanStart() || connecting_worker_.load(); }
    bool IsVoiceDetected() const { return audio_service_.IsVoiceDetected(); }
    AudioService& GetAudioService() { return audio_service_; }
    void ResetProtocol();
    void Reboot();
    bool CanEnterSleepMode();
    void PlaySound(const std::string_view& sound) { audio_service_.PlaySound(sound); }

private:
    Application();
    ~Application();
    struct ConnectJob;
    static void ConnectTask(void* arg);
    EventGroupHandle_t events_ = nullptr;
    std::atomic<TaskHandle_t> main_task_{nullptr};
    std::atomic<bool> network_latest_{false};
    esp_timer_handle_t clock_ = nullptr;
    DeviceStateMachine state_machine_;
    AudioService audio_service_;
    TurnController turn_;
    std::shared_ptr<Protocol> protocol_;
    uint64_t connection_ = 0;
    uint32_t next_wake_token_ = 0;
    uint32_t request_id_ = 0, trace_boot_ = 0;
    bool automatic_stop_ = false, endpoint_requested_ = false, first_audio_ = true;
    std::atomic<uint32_t> first_write_id_{0};
    std::atomic<uint32_t> armed_wake_token_{0};
    std::atomic<bool> connecting_worker_{false};
    bool network_ready_ = false, menu_active_ = false;
    int64_t turn_started_ = 0, last_interaction_ = 0, wake_detected_ = 0;
    bool dimmed_ = false, charging_known_ = false, charging_ = false;
    uint8_t saved_brightness_ = 100;
#if CONFIG_LOCAL_REPLAY_LAB
    unsigned lab_round_ = 0;
    int64_t lab_next_ = 45000000, lab_cancel_ = 0;
    bool lab_start_ = false;
    int64_t lab_last_media_ = 0, lab_reply_us_ = 0;
    bool ExpireLabPlayback(int64_t now);
    void RunReplayLab();
#endif
    void UpdatePower();
    std::string error_;
    std::mutex work_mutex_;
    struct WorkItem {
        std::function<void()> callback;
        size_t bytes;
    };
    BoundedQueue<WorkItem, 16> work_;
    size_t work_bytes_ = 0;
    void ScheduleSized(size_t bytes, std::function<void()>&& callback);
    std::optional<WorkItem> TakeWork();
    void Dispatch(std::function<void()>&& callback);
    void HandleToggle();
    void StartCapture();
    void StartAudio();
    void SubmitCapture();
    void DrainCapture();
    void CancelTurn();
    void CancelCurrentTurn();
    void HandleCancelAcknowledged();
    void HandleAutomaticStop();
    bool MatchesReply(uint64_t connection, uint32_t request);
    void Trace(const char* event, int64_t timestamp = 0);
    void TraceFault(const char* reason);
    void FinishConnection(uint64_t connection, uint64_t turn, bool opened);
    void ConfigureProtocol(uint64_t connection);
    void QueueJson(uint64_t connection, const cJSON* root);
    void HandleReplyStart();
    void HandleReplyEnd();
    void PlaybackDrained();
    void NetworkChanged(bool connected);
    void StateChanged();
    void Tick();
    void Fail(const std::string& message);
    bool CanUseLocalWake();
    void HandleWake(uint64_t token);
    void UpdateWake();
};
