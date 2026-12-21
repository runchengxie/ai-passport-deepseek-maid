#include "runtime.h"
#include <esp_log.h>
#include <esp_system.h>
#include <algorithm>
#include <cstring>
#include <new>
#include "assets.h"
#include "assets/lang_config.h"
#include "audio_task_priorities.h"
#include "board.h"
#include "catalog.h"
#include "display.h"
#include "endpoint.h"
#include "heap_checks.h"
#if CONFIG_LOCAL_REPLAY_LAB
#include "lab_link.h"
#endif
#include "power_policy.h"
#include "request_error.h"
#include "settings.h"
#include "system_info.h"
#include "text_glyph_payload.h"
#include "turn_protocol.h"
#include "wake_policy.h"
#include "websocket_protocol.h"

namespace {
constexpr char kTag[] = "PassportRuntime";
constexpr EventBits_t kWork = 1 << 0, kSend = 1 << 1, kDrained = 1 << 3, kConnected = 1 << 4,
                      kDisconnected = 1 << 5, kState = 1 << 6, kTick = 1 << 10, kOverflow = 1 << 11;
constexpr EventBits_t kAll = (1 << 12) - 1;
}  // namespace

struct Application::ConnectJob {
    Application* app;
    std::shared_ptr<Protocol> client;
    uint64_t connection, turn;
};

Application::Application() {
    events_ = xEventGroupCreate();
    ESP_ERROR_CHECK(events_ ? ESP_OK : ESP_ERR_NO_MEM);
    esp_timer_create_args_t args{};
    args.callback = [](void* arg) {
        auto* app = static_cast<Application*>(arg);
        xEventGroupSetBits(app->events_, kTick);
    };
    args.arg = this;
    args.name = "passport_clock";
    args.skip_unhandled_events = true;
    ESP_ERROR_CHECK(esp_timer_create(&args, &clock_));
}

Application::~Application() {
    if (clock_) {
        esp_timer_stop(clock_);
        esp_timer_delete(clock_);
    }
    if (events_)
        vEventGroupDelete(events_);
}

bool Application::SetDeviceState(DeviceState state) { return state_machine_.TransitionTo(state); }

void Application::Initialize() {
    last_interaction_ = esp_timer_get_time();
    trace_boot_ = esp_random();
    SetDeviceState(kDeviceStateStarting);
    state_machine_.AddStateChangeListener(
        [this](DeviceState, DeviceState) { xEventGroupSetBits(events_, kState); });
    auto& board = Board::GetInstance();
    board.GetDisplay()->SetupUI();
    audio_service_.Initialize(board.GetAudioCodec());
    AudioServiceCallbacks callbacks;
    callbacks.on_send_queue_available = [this]() { xEventGroupSetBits(events_, kSend); };
    callbacks.on_wake_word_detected = [this](const std::string&) {
        const uint64_t token = armed_wake_token_.load();
        if (token) {
            const auto timestamp = esp_timer_get_time();
            Schedule([this, token, timestamp]() {
                wake_detected_ = timestamp;
                HandleWake(token);
                wake_detected_ = 0;
            });
        }
    };
    callbacks.on_playback_progress = [this](uint32_t id, uint32_t) {
#if CONFIG_LOCAL_REPLAY_LAB
        // Only the output task touches these counters. Network work runs on main.
        static uint32_t previous = 0, frames = 0;
        if (previous != id) {
            frames = 0;
            previous = id;
        }
        if (++frames % 4 == 0) {
            Schedule([this, id, count = frames]() {
                if (id == request_id_ && protocol_ && turn_.CanPlay())
                    protocol_->SendLabProgress(count);
            });
        }
#endif
        if (first_write_id_.exchange(id) == id)
            return;
        const auto timestamp = esp_timer_get_time();
        Schedule([this, id, timestamp]() {
            if (id == request_id_ && (turn_.CanPlay() || turn_.phase() == TurnPhase::Draining))
                Trace("audio_write", timestamp);  // Before driver write, not acoustic output.
        });
    };
    callbacks.on_playback_drained = [this]() { xEventGroupSetBits(events_, kDrained); };
    audio_service_.SetCallbacks(callbacks);
    audio_service_.Start();
    // This legal boot state is used only for local assets, never vendor activation.
    SetDeviceState(kDeviceStateActivating);
    if (!Assets::GetInstance().Apply())
        ESP_LOGW(kTag, "Optional assets unavailable; button audio remains available");
    SetDeviceState(kDeviceStateIdle);
    board.SetNetworkEventCallback([this](NetworkEvent event, const std::string&) {
        if (event == NetworkEvent::Connected || event == NetworkEvent::Disconnected) {
            network_latest_ = event == NetworkEvent::Connected;
            xEventGroupSetBits(events_, kConnected | kDisconnected);
        }
    });
    ESP_ERROR_CHECK(esp_timer_start_periodic(clock_, 1000000));
#if CONFIG_LOCAL_USB_TRANSPORT
    network_ready_ = true;  // USB mode, not a claim that a bridge is open.
#else
    board.StartNetwork();
#endif
    SystemInfo::PrintHeapStats();
}

void Application::Schedule(std::function<void()>&& callback) {
    ScheduleSized(0, std::move(callback));
}

void Application::ScheduleSized(size_t bytes, std::function<void()>&& callback) {
    bool accepted = false;
    {
        std::lock_guard<std::mutex> lock(work_mutex_);
        if (!work_.Full() && bytes <= 16384 && bytes <= 16384 - work_bytes_) {
            accepted = work_.Push(WorkItem{std::move(callback), bytes});
            if (accepted)
                work_bytes_ += bytes;
        }
    }
    xEventGroupSetBits(events_, accepted ? kWork : kOverflow);
}

std::optional<Application::WorkItem> Application::TakeWork() {
    std::lock_guard<std::mutex> lock(work_mutex_);
    auto item = work_.Pop();
    if (item)
        work_bytes_ -= item->bytes;
    return item;
}

void Application::Dispatch(std::function<void()>&& callback) {
    if (xTaskGetCurrentTaskHandle() == main_task_.load())
        callback();
    else
        Schedule(std::move(callback));
}

void Application::Run() {
    main_task_ = xTaskGetCurrentTaskHandle();
    vTaskPrioritySet(nullptr, AudioTaskPriorities::kMain);
    for (;;) {
        auto bits = xEventGroupWaitBits(events_, kAll, pdTRUE, pdFALSE, portMAX_DELAY);
        if (bits & kOverflow) {
            TraceFault("work_overflow");
            // Destroy payloads outside the mutex: closing an owned old client can
            // synchronously enqueue its disconnected callback.
            for (unsigned i = 0; i < 16; ++i) {
                auto discarded = TakeWork();
                if (!discarded)
                    break;
            }
            Fail(LocalText(LocalKey::DeviceBusy, Settings("terminal").GetBool("zh", false)));
        }
        if (bits & (kDisconnected | kConnected))
            NetworkChanged(network_latest_.load());
        if (bits & kState)
            StateChanged();
        if (bits & kWork) {
            // A bounded batch lets buttons, clock and cancellation run under sustained traffic.
            for (unsigned i = 0; i < 16; ++i) {
                auto callback = TakeWork();
                if (!callback)
                    break;
                callback->callback();
            }
        }
        if (bits & kSend)
            DrainCapture();
        if (bits & kDrained)
            PlaybackDrained();
        if (bits & kTick)
            Tick();
        UpdateWake();
    }
}

void Application::StartListening() {
    Dispatch([this]() { StartCapture(); });
}
void Application::StopListening() {
    Dispatch([this]() { SubmitCapture(); });
}
void Application::ToggleChatState() {
    Dispatch([this]() { HandleToggle(); });
}
void Application::AbortSpeaking(AbortReason) {
    Dispatch([this]() { CancelCurrentTurn(); });
}

void Application::HandleToggle() {
    if (turn_.phase() == TurnPhase::Recording)
        SubmitCapture();
    else if (LocalResponsePending())
        CancelCurrentTurn();
    else
        StartCapture();
}

void Application::StartCapture() {
#if CONFIG_LOCAL_REPLAY_LAB
    if (!lab_start_)
        return;
#endif
    NotifyInteraction();
    if (!turn_.CanStart() || connecting_worker_.load() || menu_active_ ||
        !audio_service_.IsPlaybackIdle())
        return;
    if (!network_ready_) {
        Fail(Lang::Strings::SERVER_NOT_CONNECTED);
        return;
    }
#if !CONFIG_LOCAL_USB_TRANSPORT
    Settings websocket("websocket");
    if (!ValidLocalEndpoint(websocket.GetString("url")) ||
        websocket.GetString("token").size() < 24) {
        Fail(LocalText(LocalKey::Missing, Settings("terminal").GetBool("zh", false)));
        return;
    }
#endif
    DismissAlert();
    armed_wake_token_ = 0;
    LocalHeapChecks::Check(LocalHeapChecks::Stage::CaptureBeforeDisable);
    audio_service_.EnableWakeWordDetection(false);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::CaptureAfterDisable);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::CaptureBeforeRelease);
    audio_service_.ReleaseWakeWordResources();
    LocalHeapChecks::Check(LocalHeapChecks::Stage::CaptureAfterRelease);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::CaptureBeforeReset);
    audio_service_.ResetCapture();
    LocalHeapChecks::Check(LocalHeapChecks::Stage::CaptureAfterReset);
    // Request IDs never wrap on a live connection.
    if (++request_id_ == 0) {
        CancelTurn();
        request_id_ = 1;
    }
    automatic_stop_ = false;
    endpoint_requested_ = false;
    const bool opened = protocol_ && protocol_->IsAudioChannelOpened();
    auto token = turn_.Start(opened);
    if (opened) {
        Trace("request_start");
        if (wake_detected_)
            Trace("wake_detected", wake_detected_);
        StartAudio();
        return;
    }
    ++connection_;
    Trace("request_start");
    if (wake_detected_)
        Trace("wake_detected", wake_detected_);
    protocol_ = std::make_shared<WebsocketProtocol>();
    protocol_->SetTraceBoot(trace_boot_);
    ConfigureProtocol(connection_);
    protocol_->Start();
    SetDeviceState(kDeviceStateConnecting);
    Board::GetInstance().GetDisplay()->SetStatus(Lang::Strings::CONNECTING);
    Board::GetInstance().SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);
    auto job = std::unique_ptr<ConnectJob>(new (std::nothrow)
                                               ConnectJob{this, protocol_, connection_, token});
    connecting_worker_ = true;
    if (!job ||
        xTaskCreate(ConnectTask, "passport_connect", 8192, job.get(), 2, nullptr) != pdPASS) {
        connecting_worker_ = false;
        Fail(Lang::Strings::SERVER_ERROR);
        return;
    }
    job.release();
}

void Application::ConnectTask(void* arg) {
    auto job = std::unique_ptr<ConnectJob>(static_cast<ConnectJob*>(arg));
    bool opened = job->client->OpenAudioChannel();
    auto* app = job->app;
    app->Schedule(
        [app, client = job->client, connection = job->connection, turn = job->turn, opened]() {
            // Retain the connecting client through completion even after main-task cancellation.
            app->FinishConnection(connection, turn, opened);
        });
    app->connecting_worker_ = false;
    job.reset();  // Free C++ ownership before FreeRTOS self-deletion.
    vTaskDelete(nullptr);
}

void Application::FinishConnection(uint64_t connection, uint64_t turn, bool opened) {
    if (connection != connection_ || !network_ready_ || menu_active_)
        return;
    if (!opened) {
        Fail(Lang::Strings::SERVER_NOT_CONNECTED);
        return;
    }
    if (turn_.Connected(turn))
        StartAudio();
}

void Application::StartAudio() {
    if (turn_.phase() != TurnPhase::Recording || !protocol_)
        return;
    if (!SetDeviceState(kDeviceStateListening)) {
        Fail(Lang::Strings::SERVER_ERROR);
        return;
    }
    Board::GetInstance().SetPowerSaveLevel(PowerSaveLevel::PERFORMANCE);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioBeforeReset);
    audio_service_.ResetCapture();
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioAfterReset);
    first_audio_ = true;
    protocol_->SetRequestId(request_id_);
    endpoint_requested_ =
        protocol_->SupportsEndpointing() && Settings("terminal").GetBool("auto_stop", false);
    Trace("record_start");
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioBeforeSend);
#if CONFIG_LOCAL_REPLAY_LAB
    if (!turn_.Submit() || !turn_.Commit() || !protocol_->SendLabProgress(0)) {
        Fail(Lang::Strings::SERVER_ERROR);
        return;
    }
    SetDeviceState(kDeviceStateIdle);
    turn_started_ = esp_timer_get_time();
    Trace("lab_pending");
    return;
#else
    protocol_->SendStartListening(kListeningModeManualStop);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioAfterSend);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioBeforeEnable);
    audio_service_.EnableVoiceProcessing(true);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioAfterEnable);
    turn_started_ = esp_timer_get_time();
    auto* display = Board::GetInstance().GetDisplay();
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioBeforeClear);
    display->ClearChatMessages();
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioAfterClear);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioBeforeStatus);
    display->SetStatus(Lang::Strings::LISTENING);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioAfterStatus);
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioBeforeEmotion);
    display->SetEmotion("neutral");
    LocalHeapChecks::Check(LocalHeapChecks::Stage::AudioAfterEmotion);
#endif
}

void Application::SubmitCapture() {
    NotifyInteraction();
    if (!turn_.Submit())
        return;
    Trace("record_stop");
    audio_service_.EnableVoiceProcessing(false);
    DrainCapture();
}

void Application::DrainCapture() {
    while (auto packet = audio_service_.PopPacketFromSendQueue()) {
        packet->request_id = request_id_;
        if (turn_.CanUpload() && protocol_ && !protocol_->SendAudio(std::move(packet))) {
            Fail(Lang::Strings::SERVER_ERROR);
            return;
        }
    }
    if (turn_.phase() == TurnPhase::Submitting && audio_service_.IsCaptureIdle() &&
        turn_.Commit()) {
        Trace("upload_done");
        if (protocol_ && !automatic_stop_)
            protocol_->SendStopListening();
        SetDeviceState(kDeviceStateIdle);
        Board::GetInstance().GetDisplay()->SetStatus(
            LocalText(LocalKey::Thinking, Settings("terminal").GetBool("zh", false)));
        turn_started_ = esp_timer_get_time();
    }
}

void Application::Trace(const char* event, int64_t timestamp) {
#if CONFIG_LOCAL_PERFORMANCE_MONITOR
    ESP_LOGI("PassportTrace", "boot=%lu link=%llu rid=%lu event=%s t_us=%lld",
             static_cast<unsigned long>(trace_boot_), static_cast<unsigned long long>(connection_),
             static_cast<unsigned long>(request_id_), event,
             static_cast<long long>(timestamp ? timestamp : esp_timer_get_time()));
#else
    (void)event;
    (void)timestamp;
#endif
}

void Application::TraceFault(const char* reason) {
    ESP_LOGW("PassportFault", "reason=%s boot=%lu link=%llu rid=%lu phase=%u", reason,
             static_cast<unsigned long>(trace_boot_), static_cast<unsigned long long>(connection_),
             static_cast<unsigned long>(request_id_), static_cast<unsigned>(turn_.phase()));
}

bool Application::MatchesReply(uint64_t connection, uint32_t request) {
    if (connection != connection_)
        return false;
    if (!protocol_ || !protocol_->SupportsTurnIds())
        return true;
    if (!request || request > request_id_) {
        TraceFault("invalid_reply_id");
        Fail(Lang::Strings::SERVER_ERROR);
        return false;
    }
    return request == request_id_;
}

void Application::CancelCurrentTurn() {
    NotifyInteraction();
    if (turn_.phase() == TurnPhase::Cancelling)
        return;
    if (!protocol_ || !protocol_->SupportsTurnIds() || !protocol_->IsAudioChannelOpened() ||
        !turn_.RequestCancel()) {
        CancelTurn();
        return;
    }
    armed_wake_token_ = 0;
    audio_service_.EnableWakeWordDetection(false);
    audio_service_.EnableVoiceProcessing(false);
    audio_service_.ResetCapture();
    audio_service_.ResetDecoder();
    turn_started_ = esp_timer_get_time();
    Trace("cancel_sent");
    protocol_->SendAbortSpeaking(kAbortReasonNone);
    SetDeviceState(kDeviceStateIdle);
    Board::GetInstance().GetDisplay()->SetStatus(
        LocalText(LocalKey::Cancelling, Settings("terminal").GetBool("zh", false)));
}

void Application::HandleCancelAcknowledged() {
    if (!turn_.CancelAcknowledged())
        return;
    Trace("cancel_done");
#if CONFIG_LOCAL_REPLAY_LAB
    lab_next_ = esp_timer_get_time() + 4000000;
#endif
    Board::GetInstance().SetPowerSaveLevel(PowerSaveLevel::LOW_POWER);
    Board::GetInstance().GetDisplay()->SetStatus(Lang::Strings::STANDBY);
}

void Application::HandleAutomaticStop() {
    if (!endpoint_requested_ ||
        (turn_.phase() != TurnPhase::Recording && turn_.phase() != TurnPhase::Submitting))
        return;
    turn_.Submit();
    automatic_stop_ = true;
    Trace("record_stop");
    audio_service_.EnableVoiceProcessing(false);
    // The server has already committed its endpoint. Discard local trailing
    // frames so a queued reply start cannot overtake an asynchronous encoder.
    audio_service_.ResetCapture();
    if (turn_.Commit()) {
        SetDeviceState(kDeviceStateIdle);
        Board::GetInstance().GetDisplay()->SetStatus(
            LocalText(LocalKey::Thinking, Settings("terminal").GetBool("zh", false)));
        turn_started_ = esp_timer_get_time();
        Trace("upload_done");
    }
}

void Application::CancelTurn() {
#if CONFIG_LOCAL_REPLAY_LAB
    if (protocol_)
        protocol_->lab_cancelled = true;
#endif
    ++connection_;  // Reject queued callbacks before closing any transport.
    turn_.Cancel();
    armed_wake_token_ = 0;
    audio_service_.EnableWakeWordDetection(false);
    audio_service_.EnableVoiceProcessing(false);
    audio_service_.ResetCapture();
    audio_service_.ResetDecoder();
    if (protocol_ && !connecting_worker_.load()) {
        if (protocol_->IsAudioChannelOpened())
            protocol_->SendAbortSpeaking(kAbortReasonNone);
        protocol_->CloseAudioChannel();
    }
    protocol_.reset();  // An in-flight worker retains its own client until it finishes.
    auto state = GetDeviceState();
    if (state == kDeviceStateConnecting || state == kDeviceStateListening ||
        state == kDeviceStateSpeaking || state == kDeviceStateIdle)
        SetDeviceState(kDeviceStateIdle);
    Board::GetInstance().SetPowerSaveLevel(PowerSaveLevel::LOW_POWER);
    if (error_.empty() && GetDeviceState() == kDeviceStateIdle)
        Board::GetInstance().GetDisplay()->SetStatus(Lang::Strings::STANDBY);
}

void Application::ConfigureProtocol(uint64_t connection) {
    protocol_->OnNetworkError([this, connection](const std::string&) {
        Schedule([this, connection]() {
            if (connection == connection_) {
                TraceFault("transport_error");
                Fail(LocalText(TransportErrorKey(network_latest_.load()),
                               Settings("terminal").GetBool("zh", false)));
            }
        });
    });
    protocol_->OnAudioChannelClosed([this, connection]() {
        Schedule([this, connection]() {
            if (connection == connection_) {
                TraceFault("transport_closed");
                Fail(LocalText(TransportErrorKey(network_latest_.load()),
                               Settings("terminal").GetBool("zh", false)));
            }
        });
    });
    protocol_->OnIncomingAudio([this, connection](std::unique_ptr<AudioStreamPacket> packet) {
#if CONFIG_LOCAL_REPLAY_LAB
        packet->lab_received_us = esp_timer_get_time();
#endif
        auto owned = std::make_shared<std::unique_ptr<AudioStreamPacket>>(std::move(packet));
        const size_t bytes = (*owned)->payload.size() + 128;
        ScheduleSized(bytes, [this, connection, owned]() {
            if (!MatchesReply(connection, (*owned)->request_id) || !turn_.CanPlay())
                return;
#if CONFIG_LOCAL_REPLAY_LAB
            if (ExpireLabPlayback(esp_timer_get_time()))
                return;
            lab_last_media_ = esp_timer_get_time();
#endif
            if (first_audio_) {
                first_audio_ = false;
                Trace("audio_received");
            }
#if CONFIG_LOCAL_REPLAY_LAB
            // Only the main task updates this per-reply sample. Both clocks are local.
            static uint32_t previous_id = 0, frames = 0;
            static int64_t previous_rx = 0, gap = 0, dispatch = 0;
            const auto rx = (*owned)->lab_received_us;
            if (previous_id != request_id_) {
                previous_id = request_id_;
                previous_rx = rx;
                gap = dispatch = frames = 0;
            }
            gap = std::max(gap, rx - previous_rx);
            dispatch = std::max(dispatch, esp_timer_get_time() - rx);
            previous_rx = rx;
            if (++frames % 64 == 0)
                ESP_LOGI("PassportLab",
                         "event=receive id=%lu frames=%lu gap_us=%lld dispatch_us=%lld",
                         (unsigned long)request_id_, (unsigned long)frames, (long long)gap,
                         (long long)dispatch);
#endif
            (*owned)->playback_id = request_id_;
            if (!audio_service_.PushPacketToDecodeQueue(std::move(*owned))) {
                TraceFault("decode_rejected");
                Fail(LocalText(LocalKey::PlaybackBusy, Settings("terminal").GetBool("zh", false)));
            }
        });
    });
    protocol_->OnIncomingJson(
        [this, connection](const cJSON* root) { QueueJson(connection, root); });
}

void Application::QueueJson(uint64_t connection, const cJSON* root) {
    // Decode only supported fields while the transport owns the JSON tree. Do not
    // retain a second cJSON tree (its node overhead is large on a C3).
    auto type = cJSON_GetObjectItem(root, "type");
    if (!cJSON_IsString(type))
        return;
    auto id = cJSON_GetObjectItem(root, "request_id");
    const uint32_t request = cJSON_IsNumber(id) && TurnAudio::ValidId(id->valuedouble)
                                 ? static_cast<uint32_t>(id->valuedouble)
                                 : 0;
    const bool tts = std::strcmp(type->valuestring, "tts") == 0;
    if (tts) {
        auto state = cJSON_GetObjectItem(root, "state");
        if (!cJSON_IsString(state))
            return;
        if (std::strcmp(state->valuestring, "start") == 0) {
            Schedule([this, connection, request]() {
                if (MatchesReply(connection, request))
                    HandleReplyStart();
            });
            return;
        }
        if (std::strcmp(state->valuestring, "stop") == 0) {
            const bool cancelled = cJSON_IsTrue(cJSON_GetObjectItem(root, "cancelled"));
            Schedule([this, connection, request, cancelled]() {
                if (!MatchesReply(connection, request))
                    return;
                if (cancelled)
                    HandleCancelAcknowledged();
                else
                    HandleReplyEnd();
            });
            return;
        }
        if (std::strcmp(state->valuestring, "sentence_start") != 0)
            return;
    }
    if (std::strcmp(type->valuestring, "listen") == 0) {
        auto state = cJSON_GetObjectItem(root, "state");
        if (cJSON_IsString(state) && std::strcmp(state->valuestring, "stop") == 0 &&
            cJSON_IsTrue(cJSON_GetObjectItem(root, "automatic")))
            Schedule([this, connection, request]() {
                if (MatchesReply(connection, request))
                    HandleAutomaticStop();
            });
        return;
    }
    if (tts || std::strcmp(type->valuestring, "stt") == 0) {
        auto text = cJSON_GetObjectItem(root, "text");
        if (!cJSON_IsString(text))
            return;
        std::string message(text->valuestring);
        if (message.size() > 4096)
            return;
        std::vector<TextGlyph> glyphs;
        uint8_t bpp = 0;
        if (!TextGlyphPayload::Parse(root, glyphs, bpp))
            glyphs.clear();
        size_t bytes = message.size() + glyphs.size() * sizeof(TextGlyph) + 128;
        for (const auto& glyph : glyphs)
            bytes += glyph.bitmap.size();
        ScheduleSized(bytes, [this, connection, request, tts, message = std::move(message),
                              glyphs = std::move(glyphs), bpp]() {
            if (!MatchesReply(connection, request) ||
                (tts ? !turn_.CanPlay()
                     : !(turn_.phase() == TurnPhase::Pending || turn_.CanPlay())))
                return;
            auto* display = Board::GetInstance().GetDisplay();
            display->AddTextGlyphs(glyphs, bpp);
            display->SetChatMessage(tts ? "assistant" : "user", message.c_str());
        });
    } else if (std::strcmp(type->valuestring, "llm") == 0) {
        auto emotion = cJSON_GetObjectItem(root, "emotion");
        if (cJSON_IsString(emotion)) {
            std::string value(emotion->valuestring,
                              std::min<size_t>(64, std::strlen(emotion->valuestring)));
            const size_t bytes = value.size() + 128;
            ScheduleSized(bytes, [this, connection, request, value = std::move(value)]() {
                if (MatchesReply(connection, request) && !turn_.CanStart() &&
                    turn_.phase() != TurnPhase::Cancelling)
                    Board::GetInstance().GetDisplay()->SetEmotion(value.c_str());
            });
        }
    } else if (std::strcmp(type->valuestring, "alert") == 0) {
        auto code = cJSON_GetObjectItem(root, "code");
        const auto key = RequestErrorKey(cJSON_IsString(code) ? code->valuestring : "");
        Schedule([this, connection, request, key]() {
            if (MatchesReply(connection, request) && !turn_.CanStart() &&
                turn_.phase() != TurnPhase::Cancelling) {
                TraceFault("remote_alert");
                Fail(LocalText(key, Settings("terminal").GetBool("zh", false)));
            }
        });
    }
}

void Application::HandleReplyStart() {
    if (!turn_.BeginReply())
        return;
    Trace("reply_start");
#if CONFIG_LOCAL_REPLAY_LAB
    lab_reply_us_ = lab_last_media_ = esp_timer_get_time();
    if (lab_round_ == 5)
        lab_cancel_ = esp_timer_get_time() + 3000000;
#endif
    audio_service_.ResetDecoder();
    SetDeviceState(kDeviceStateSpeaking);
    Board::GetInstance().GetDisplay()->SetStatus(Lang::Strings::SPEAKING);
}

void Application::HandleReplyEnd() {
    if (turn_.EndReply())
        PlaybackDrained();
}

void Application::PlaybackDrained() {
    if (audio_service_.IsPlaybackIdle() && turn_.Drained()) {
        Trace("reply_done");
#if CONFIG_LOCAL_REPLAY_LAB
        const auto result = audio_service_.ReadLabResult(request_id_);
        if (protocol_ && result.frames && result.first_us >= lab_reply_us_)
            protocol_->SendLabResult(result.frames, result.first_us - lab_reply_us_, result.gap_us,
                                     result.wait_us, result.target, result.packets);
        lab_next_ = esp_timer_get_time() + 4000000;
#endif
        NotifyInteraction();
        SetDeviceState(kDeviceStateIdle);
        Board::GetInstance().SetPowerSaveLevel(PowerSaveLevel::LOW_POWER);
        Board::GetInstance().GetDisplay()->SetStatus(Lang::Strings::STANDBY);
    }
}

void Application::NetworkChanged(bool connected) {
    network_ready_ = connected;
    if (!connected)
        CancelTurn();
    else {
        const auto state = GetDeviceState();
        if (state == kDeviceStateStarting || state == kDeviceStateWifiConfiguring) {
            SetDeviceState(kDeviceStateActivating);
            SetDeviceState(kDeviceStateIdle);
        }
        DismissAlert();
    }
    Board::GetInstance().GetDisplay()->UpdateStatusBar(true);
}

void Application::StateChanged() {
    if (GetDeviceState() == kDeviceStateWifiConfiguring) {
        CancelTurn();
        menu_active_ = false;
        network_ready_ = false;
    }
    Board::GetInstance().GetLed()->OnStateChanged();
}

#if CONFIG_LOCAL_REPLAY_LAB
bool Application::ExpireLabPlayback(int64_t now) {
    if (!turn_.CanPlay() || !LabLink::Expired(lab_last_media_, now))
        return false;
    TraceFault("media_timeout");
    Fail(Lang::Strings::SERVER_TIMEOUT);
    return true;
}

void Application::RunReplayLab() {
    const auto now = esp_timer_get_time();
    if (ExpireLabPlayback(now))
        return;
    if (lab_cancel_ && now >= lab_cancel_ && turn_.CanPlay()) {
        lab_cancel_ = 0;
        CancelCurrentTurn();
        return;
    }
    if (!lab_next_ || lab_round_ >= 6 || now < lab_next_ || !network_ready_ || menu_active_ ||
        !turn_.CanStart() || !audio_service_.IsPlaybackIdle() || connecting_worker_.load() ||
        !error_.empty() || GetDeviceState() != kDeviceStateIdle)
        return;
    lab_next_ = 0;
    lab_cancel_ = 0;
    ++lab_round_;
    lab_start_ = true;
    StartCapture();
    lab_start_ = false;
}
#endif

void Application::Tick() {
#if CONFIG_LOCAL_REPLAY_LAB
    RunReplayLab();
#endif
    UpdatePower();
    Board::GetInstance().GetDisplay()->UpdateStatusBar();
    if (turn_.phase() == TurnPhase::Cancelling && esp_timer_get_time() - turn_started_ >= 3000000)
        CancelTurn();  // No confirmed server cancellation: reconnect before accepting a new turn.
    else if (turn_.phase() == TurnPhase::Recording &&
             esp_timer_get_time() - turn_started_ >= 60000000)
        Fail(LocalText(LocalKey::RecordLimit, Settings("terminal").GetBool("zh", false)));
    else if (turn_.phase() == TurnPhase::Pending &&
             esp_timer_get_time() - turn_started_ >= 120000000)
        Fail(Lang::Strings::SERVER_TIMEOUT);
    DrainCapture();
    PlaybackDrained();
}

bool Application::CanUseLocalWake() {
#if CONFIG_USE_ESP_WAKE_WORD
    if (!turn_.CanStart() || connecting_worker_.load() || !network_ready_ || menu_active_ ||
        !error_.empty() || GetDeviceState() != kDeviceStateIdle ||
        !audio_service_.IsPlaybackIdle() || !audio_service_.IsCaptureIdle())
        return false;
    Settings terminal("terminal"), websocket("websocket");
    const auto mode =
        ReadWakeMode(terminal.GetInt("wake_mode", -1), terminal.GetBool("wake", false));
    return CanArmLocalWake({WakeAllowed(mode, charging_known_, charging_), network_ready_,
#if CONFIG_LOCAL_USB_TRANSPORT
                            true,
#else
                            ValidLocalEndpoint(websocket.GetString("url")) &&
                                websocket.GetString("token").size() >= 24,
#endif
                            true, true, true, true, true});
#else
    return false;
#endif
}

void Application::HandleWake(uint64_t token) {
    if (token && token == armed_wake_token_.load() && CanUseLocalWake())
        StartCapture();
}

void Application::UpdateWake() {
    const bool enabled = CanUseLocalWake()
#if CONFIG_LOCAL_REPLAY_LAB
                         && esp_timer_get_time() < 31000000
#endif
        ;
    if (!enabled) {
        armed_wake_token_ = 0;
        if (audio_service_.IsWakeWordRunning())
            audio_service_.EnableWakeWordDetection(false);
        if (!audio_service_.IsAudioProcessorRunning())
            audio_service_.ReleaseWakeWordResources();
    } else if (!audio_service_.IsWakeWordRunning() && !armed_wake_token_.load()) {
        // Let the codec worker release unused handles before allocating WakeNet.
        // Its completion posts normal work; main never waits for the SDK closes.
        if (!audio_service_.PrepareWakeResources())
            return;
        if (++next_wake_token_ == 0)
            ++next_wake_token_;
        armed_wake_token_ = next_wake_token_;
        audio_service_.EnableWakeWordDetection(true);
        if (!audio_service_.IsWakeWordRunning())
            armed_wake_token_ = 0;
    }
    // A nonzero token with detection stopped means its ordered wake callback is
    // pending. Do not replace its token by re-arming before that callback runs.
}

void Application::SetLocalMenuActive(bool active) {
    NotifyInteraction();
    menu_active_ = active;
    UpdateWake();
}

void Application::ToggleLocalWake() {
#if CONFIG_USE_ESP_WAKE_WORD
    {
        Settings settings("terminal", true);
        auto mode = NextWakeMode(
            ReadWakeMode(settings.GetInt("wake_mode", -1), settings.GetBool("wake", false)),
            Board::GetInstance().SupportsChargingStatus());
        settings.SetInt("wake_mode", static_cast<int>(mode));
        settings.SetBool("wake", mode == WakeMode::Always);
    }
    UpdateWake();
#endif
}

void Application::ToggleAutoStop() {
    Settings settings("terminal", true);
    settings.SetBool("auto_stop", !settings.GetBool("auto_stop", false));
}

void Application::CycleScreenTimeout() {
    Settings settings("terminal", true);
    settings.SetInt("screen_idle", NextScreenTimeout(settings.GetInt("screen_idle", 0)));
}

void Application::NotifyInteraction() {
    last_interaction_ = esp_timer_get_time();
    if (!dimmed_)
        return;
    dimmed_ = false;
    auto& board = Board::GetInstance();
    if (auto* backlight = board.GetBacklight())
        backlight->SetBrightness(saved_brightness_, false);
    board.GetDisplay()->SetPowerSaveMode(false);
}

void Application::UpdatePower() {
    auto& board = Board::GetInstance();
    int battery = 0;
    bool discharging = false;
    charging_known_ =
        board.SupportsChargingStatus() && board.GetBatteryLevel(battery, charging_, discharging);
    const bool eligible = turn_.CanStart() && !connecting_worker_.load() && !menu_active_ &&
                          error_.empty() && GetDeviceState() == kDeviceStateIdle &&
                          audio_service_.IsPlaybackIdle();
    if (!eligible) {
        NotifyInteraction();
        return;
    }
    if (!dimmed_ && ShouldDim(Settings("terminal").GetInt("screen_idle", 0),
                              (esp_timer_get_time() - last_interaction_) / 1000, eligible)) {
        if (auto* backlight = board.GetBacklight()) {
            saved_brightness_ = backlight->brightness();
            backlight->SetBrightness(0, false);
        }
        dimmed_ = true;
        board.GetDisplay()->SetPowerSaveMode(true);
    }
}

void Application::Alert(const char* status, const char* message, const char* emotion,
                        const std::string_view& sound) {
    auto* display = Board::GetInstance().GetDisplay();
    display->SetStatus(status);
    display->SetChatMessage("system", message);
    display->SetEmotion(emotion);
    if (!sound.empty())
        audio_service_.PlaySound(sound);
}

void Application::DismissAlert() {
    error_.clear();
    if (GetDeviceState() == kDeviceStateIdle)
        Board::GetInstance().GetDisplay()->SetStatus(Lang::Strings::STANDBY);
}

void Application::Fail(const std::string& message) {
    error_ = message.substr(0, 512);
    CancelTurn();
    Alert(Lang::Strings::ERROR, error_.c_str(), "sad");
}

void Application::ResetProtocol() {
    Schedule([this]() { CancelTurn(); });
}

void Application::Reboot() { esp_restart(); }

bool Application::CanEnterSleepMode() {
    return turn_.CanStart() && !connecting_worker_.load() && !audio_service_.IsWakeWordRunning() &&
           audio_service_.IsIdle() && (!protocol_ || !protocol_->IsAudioChannelOpened());
}
