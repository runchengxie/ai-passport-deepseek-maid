#include "audio_service.h"
#if CONFIG_LOCAL_REPLAY_LAB
#include "local_terminal/lab_gate.h"
#include "local_terminal/lab_link.h"
#endif
#include <esp_log.h>
#include <cstring>
#include "local_terminal/audio_task_priorities.h"
#if CONFIG_LOCAL_PERFORMANCE_MONITOR
#include <esp_heap_caps.h>
#endif

#define RATE_CVT_CFG(_src_rate, _dest_rate, _channel)                                        \
    (esp_ae_rate_cvt_cfg_t) {                                                                \
        .src_rate = (uint32_t)(_src_rate), .dest_rate = (uint32_t)(_dest_rate),              \
        .channel = (uint8_t)(_channel), .bits_per_sample = ESP_AUDIO_BIT16, .complexity = 2, \
        .perf_type = ESP_AE_RATE_CVT_PERF_TYPE_SPEED,                                        \
    }

#define OPUS_DEC_CFG(_sample_rate, _frame_duration_ms)                                     \
    (esp_opus_dec_cfg_t) {                                                                 \
        .sample_rate = (uint32_t)(_sample_rate), .channel = ESP_AUDIO_MONO,                \
        .frame_duration =                                                                  \
            (esp_opus_dec_frame_duration_t)AS_OPUS_GET_FRAME_DRU_ENUM(_frame_duration_ms), \
        .self_delimited = false,                                                           \
    }

#if CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32P4 || CONFIG_IDF_TARGET_ESP32S31
#include "engines/afe_audio_engine.h"
#else
#include "engines/lite_audio_engine.h"
#endif

#define TAG "AudioService"

AudioService::AudioService() { event_group_ = xEventGroupCreate(); }

AudioService::~AudioService() {
    if (event_group_ != nullptr) {
        vEventGroupDelete(event_group_);
    }
    if (opus_encoder_ != nullptr) {
        esp_opus_enc_close(opus_encoder_);
    }
    {
        std::lock_guard<std::mutex> decoder_lock(decoder_mutex_);
        if (opus_decoder_ != nullptr) {
            esp_opus_dec_close(opus_decoder_);
        }
    }
    if (input_resampler_ != nullptr) {
        esp_ae_rate_cvt_close(input_resampler_);
    }
    if (output_resampler_ != nullptr) {
        esp_ae_rate_cvt_close(output_resampler_);
    }
}

void AudioService::Initialize(AudioCodec* codec) {
    codec_ = codec;
    codec_->Start();

#if !CONFIG_LOCAL_STANDALONE
    SetDecodeSampleRate(codec->output_sample_rate(), OPUS_FRAME_DURATION_MS);
    EnsureEncoder();
#endif

    if (codec->input_sample_rate() != 16000) {
        esp_ae_rate_cvt_cfg_t input_resampler_cfg = RATE_CVT_CFG(
            codec->input_sample_rate(), ESP_AUDIO_SAMPLE_RATE_16K, codec->input_channels());
        auto resampler_ret = esp_ae_rate_cvt_open(&input_resampler_cfg, &input_resampler_);
        if (input_resampler_ == nullptr) {
            ESP_LOGE(TAG, "Failed to create input resampler, error code: %d", resampler_ret);
        }
    }

#if CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32P4 || CONFIG_IDF_TARGET_ESP32S31
    audio_engine_ = std::make_unique<AfeAudioEngine>();
#else
    audio_engine_ = std::make_unique<LiteAudioEngine>();
#endif
    audio_engine_->OnOutput([this](std::vector<int16_t>&& data) {
        PushTaskToEncodeQueue(kAudioTaskTypeEncodeToSendQueue, std::move(data));
    });
    audio_engine_->OnVadStateChange([this](bool speaking) {
        voice_detected_ = speaking;
        if (callbacks_.on_vad_change) {
            callbacks_.on_vad_change(speaking);
        }
    });
    audio_engine_->OnWakeWordDetected([this](const std::string& wake_word) {
        xEventGroupClearBits(event_group_, AS_EVENT_WAKE_WORD_RUNNING);
        if (callbacks_.on_wake_word_detected) {
            callbacks_.on_wake_word_detected(wake_word);
        }
    });

    esp_timer_create_args_t audio_power_timer_args = {
        .callback =
            [](void* arg) {
                AudioService* audio_service = (AudioService*)arg;
                audio_service->CheckAndUpdateAudioPowerState();
            },
        .arg = this,
        .dispatch_method = ESP_TIMER_TASK,
        .name = "audio_power_timer",
        .skip_unhandled_events = true,
    };
    esp_timer_create(&audio_power_timer_args, &audio_power_timer_);
}

void AudioService::Start() {
    service_stopped_.store(false);
    xEventGroupClearBits(event_group_, AS_EVENT_AUDIO_TESTING_RUNNING | AS_EVENT_WAKE_WORD_RUNNING |
                                           AS_EVENT_AUDIO_PROCESSOR_RUNNING |
                                           AS_EVENT_AUDIO_INPUT_STOP_REQUEST);

    esp_timer_start_periodic(audio_power_timer_, 1000000);

#if CONFIG_USE_AUDIO_PROCESSOR
    /* Start the audio input task */
    xTaskCreatePinnedToCore(
        [](void* arg) {
            AudioService* audio_service = (AudioService*)arg;
            audio_service->AudioInputTask();
            vTaskDelete(NULL);
        },
        "audio_input", 2048 * 3, this, 8, &audio_input_task_handle_, 0);

    /* Start the audio output task */
    xTaskCreate(
        [](void* arg) {
            AudioService* audio_service = (AudioService*)arg;
            audio_service->AudioOutputTask();
            vTaskDelete(NULL);
        },
        "audio_output", 2048 * 2, this, AudioTaskPriorities::kOutput, &audio_output_task_handle_);
#else
    /* Start the audio input task */
    xTaskCreate(
        [](void* arg) {
            AudioService* audio_service = (AudioService*)arg;
            audio_service->AudioInputTask();
            vTaskDelete(NULL);
        },
        "audio_input", 2048 * 2, this, 8, &audio_input_task_handle_);

    /* Start the audio output task */
    xTaskCreate(
        [](void* arg) {
            AudioService* audio_service = (AudioService*)arg;
            audio_service->AudioOutputTask();
            vTaskDelete(NULL);
        },
        "audio_output", 2048, this, AudioTaskPriorities::kOutput, &audio_output_task_handle_);
#endif

    /* Start the opus codec task */
    xTaskCreate(
        [](void* arg) {
            AudioService* audio_service = (AudioService*)arg;
            audio_service->OpusCodecTask();
            vTaskDelete(NULL);
        },
        "opus_codec", 2048 * 12, this, AudioTaskPriorities::kCodec, &opus_codec_task_handle_);
}

void AudioService::Stop() {
    esp_timer_stop(audio_power_timer_);
    service_stopped_.store(true);
    xEventGroupSetBits(event_group_, AS_EVENT_AUDIO_TESTING_RUNNING | AS_EVENT_WAKE_WORD_RUNNING |
                                         AS_EVENT_AUDIO_PROCESSOR_RUNNING);

    bool notify_drained = false;
    {
        std::lock_guard<std::mutex> lock(audio_queue_mutex_);
        ++playback_generation_;
        audio_encode_queue_.clear();
        audio_decode_queue_.clear();
        audio_playback_queue_.clear();
        audio_testing_queue_.clear();
        notify_drained = MarkPlaybackDrainedLocked();
        audio_queue_cv_.notify_all();
    }
    if (notify_drained && callbacks_.on_playback_drained) {
        callbacks_.on_playback_drained();
    }
}

bool AudioService::ReadAudioData(std::vector<int16_t>& data, int sample_rate, int samples) {
    if (!codec_->input_enabled()) {
        esp_timer_stop(audio_power_timer_);
        esp_timer_start_periodic(audio_power_timer_, AUDIO_POWER_CHECK_INTERVAL_MS * 1000);
        codec_->EnableInput(true);
    }

    if (codec_->input_sample_rate() != sample_rate) {
        data.resize(samples * codec_->input_sample_rate() / sample_rate * codec_->input_channels());
        if (!codec_->InputData(data)) {
            return false;
        }
        if (input_resampler_ != nullptr) {
            std::lock_guard<std::mutex> lock(input_resampler_mutex_);
            uint32_t in_sample_num = data.size() / codec_->input_channels();
            uint32_t output_samples = 0;
            esp_ae_rate_cvt_get_max_out_sample_num(input_resampler_, in_sample_num,
                                                   &output_samples);
            auto resampled = std::vector<int16_t>(output_samples * codec_->input_channels());
            uint32_t actual_output = output_samples;
            esp_ae_rate_cvt_process(input_resampler_, (esp_ae_sample_t)data.data(), in_sample_num,
                                    (esp_ae_sample_t)resampled.data(), &actual_output);
            resampled.resize(actual_output * codec_->input_channels());
            data = std::move(resampled);
        }
    } else {
        data.resize(samples * codec_->input_channels());
        if (!codec_->InputData(data)) {
            return false;
        }
    }

    /* Update the last input time */
    last_input_time_ = std::chrono::steady_clock::now();
    debug_statistics_.input_count++;

#if CONFIG_USE_AUDIO_DEBUGGER
    // 音频调试：发送原始音频数据
    if (audio_debugger_ == nullptr) {
        audio_debugger_ = std::make_unique<AudioDebugger>();
    }
    audio_debugger_->Feed(data);
#endif

    return true;
}

void AudioService::AudioInputTask() {
    constexpr EventBits_t kAudioInputActiveBits = AS_EVENT_AUDIO_TESTING_RUNNING |
                                                  AS_EVENT_WAKE_WORD_RUNNING |
                                                  AS_EVENT_AUDIO_PROCESSOR_RUNNING;

#if CONFIG_LOCAL_STANDALONE
    // Both engines currently borrow Feed() input. Keep only this task's scratch;
    // a future consuming engine can still take it through the existing rvalue API.
    std::vector<int16_t> engine_input;
#endif

    while (true) {
#if CONFIG_LOCAL_STANDALONE
        if ((xEventGroupGetBits(event_group_) &
             (AS_EVENT_WAKE_WORD_RUNNING | AS_EVENT_AUDIO_PROCESSOR_RUNNING)) == 0) {
            std::vector<int16_t>().swap(engine_input);
        }
#endif
        EventBits_t bits = xEventGroupWaitBits(
            event_group_, kAudioInputActiveBits | AS_EVENT_AUDIO_INPUT_STOP_REQUEST, pdFALSE,
            pdFALSE, portMAX_DELAY);

        if (service_stopped_.load()) {
            // ADC continuous mode keeps its hardware mutex from start until stop,
            // so the input task that started it must also stop it before exiting.
            if (codec_->input_enabled()) {
                codec_->EnableInput(false);
            }
            break;
        }

        if (bits & AS_EVENT_AUDIO_INPUT_STOP_REQUEST) {
            xEventGroupClearBits(event_group_, AS_EVENT_AUDIO_INPUT_STOP_REQUEST);

            // Recheck the active state in this task. Audio capture may have been
            // enabled after the timer posted the stop request.
            bits = xEventGroupGetBits(event_group_);
            if ((bits & kAudioInputActiveBits) == 0) {
                if (codec_->input_enabled()) {
                    codec_->EnableInput(false);
                }
                // Do not process the stale active bits returned by waitBits().
                continue;
            }
        }

        if (audio_input_need_warmup_.exchange(false)) {
            vTaskDelay(pdMS_TO_TICKS(120));
            continue;
        }

        /* Used for audio testing in NetworkConfiguring mode by clicking the BOOT button */
        if (bits & AS_EVENT_AUDIO_TESTING_RUNNING) {
            bool testing_queue_full = false;
            {
                std::lock_guard<std::mutex> lock(audio_queue_mutex_);
                testing_queue_full = audio_testing_queue_.full();
            }
            if (testing_queue_full) {
                ESP_LOGW(TAG, "Audio testing queue is full, stopping audio testing");
                EnableAudioTesting(false);
                continue;
            }
            std::vector<int16_t> data;
            int samples = OPUS_FRAME_DURATION_MS * 16000 / 1000;
            if (ReadAudioData(data, 16000, samples)) {
                // If input channels is 2, we need to fetch the left channel data
                if (codec_->input_channels() == 2) {
                    auto mono_data = std::vector<int16_t>(data.size() / 2);
                    for (size_t i = 0, j = 0; i < mono_data.size(); ++i, j += 2) {
                        mono_data[i] = data[j];
                    }
                    data = std::move(mono_data);
                }
                PushTaskToEncodeQueue(kAudioTaskTypeEncodeToTestingQueue, std::move(data));
                continue;
            }
        }

        /* Feed the selected audio engine */
        if (bits & (AS_EVENT_WAKE_WORD_RUNNING | AS_EVENT_AUDIO_PROCESSOR_RUNNING)) {
            int samples = 160;  // 10ms
#if CONFIG_LOCAL_VOICE_TERMINAL
            const auto capture_generation = capture_boundary_.BeginRead();
#endif
#if CONFIG_LOCAL_STANDALONE
            auto& data = engine_input;
            data.clear();  // Rejected generations and failed reads never reuse sample contents.
#else
            std::vector<int16_t> data;
#endif
            if (ReadAudioData(data, 16000, samples)) {
#if CONFIG_LOCAL_VOICE_TERMINAL
                auto frame = capture_boundary_.Accept(capture_generation);
                if (!frame.owns_lock())
                    continue;  // Never feed idle/previous-turn samples into a new recording.
#endif
#if CONFIG_LOCAL_REPLAY_LAB
                // Measure only the inference cost. Never gate recording or store microphone data.
                const auto now = esp_timer_get_time();
                if (now >= 16000000 && now < 31000000 && (bits & AS_EVENT_WAKE_WORD_RUNNING) &&
                    !(bits & AS_EVENT_AUDIO_PROCESSOR_RUNNING) && data.size() == 160) {
                    static LabGate gate;
                    static unsigned seen = 0, skipped = 0;
                    const bool quiet = !gate.Pass(data.data());
                    skipped += quiet;
                    if (++seen % 250 == 0)
                        ESP_LOGI("PassportLab", "event=gate frames=%u skipped=%u", seen, skipped);
                    if (quiet)
                        continue;
                }
#endif
                audio_engine_->Feed(std::move(data));
#if CONFIG_LOCAL_STANDALONE
                if ((xEventGroupGetBits(event_group_) &
                     (AS_EVENT_WAKE_WORD_RUNNING | AS_EVENT_AUDIO_PROCESSOR_RUNNING)) == 0) {
                    std::vector<int16_t>().swap(engine_input);
                }
#endif
                continue;
            }
        }

        // Read timeout/error should not terminate the input task.
        vTaskDelay(pdMS_TO_TICKS(10));
    }

    ESP_LOGW(TAG, "Audio input task stopped");
}

#if CONFIG_LOCAL_PERFORMANCE_MONITOR
void AudioService::ObserveOutputWrite(uint32_t playback_id, size_t samples, int64_t started,
                                      int64_t completed) {
    if (!output_observation_started_ || playback_id != output_observation_id_) {
        output_observation_started_ = true;
        output_observation_logged_ = false;
        output_observation_id_ = playback_id;
        output_observation_frames_ = 0;
        output_observation_samples_ = 0;
        output_observation_completed_ = 0;
        output_observation_last_log_ = 0;
        output_observation_max_write_ = 0;
        output_observation_max_gap_ = 0;
    }
    const auto write_us = completed - started;
    const auto gap_us =
        output_observation_frames_ > 0 ? started - output_observation_completed_ : 0;
    ++output_observation_frames_;
    output_observation_samples_ += samples;
    output_observation_completed_ = completed;
    if (write_us > output_observation_max_write_)
        output_observation_max_write_ = write_us;
    if (gap_us > output_observation_max_gap_)
        output_observation_max_gap_ = gap_us;
    const bool periodic = output_observation_frames_ % 64 == 0;
    const bool slow =
        (write_us > 120000 || gap_us > 120000) &&
        (!output_observation_logged_ || completed - output_observation_last_log_ >= 1000000);
    if (periodic || slow) {
        output_observation_logged_ = true;
        output_observation_last_log_ = completed;
        ESP_LOGI("PassportAudio",
                 "event=write_return playback_id=%lu frames=%lu samples=%llu "
                 "max_write_us=%lld max_gap_us=%lld",
                 static_cast<unsigned long>(playback_id),
                 static_cast<unsigned long>(output_observation_frames_),
                 static_cast<unsigned long long>(output_observation_samples_),
                 static_cast<long long>(output_observation_max_write_),
                 static_cast<long long>(output_observation_max_gap_));
    }
}
#endif

#if CONFIG_LOCAL_REPLAY_LAB
AudioService::LabResult AudioService::ReadLabResult(uint32_t id) {
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    // Output observations are stable only after the final write releases this mutex.
    if (!IsPlaybackDrainedLocked() || output_observation_id_ != id)
        return {};
    lab_result_.frames = output_observation_frames_;
    lab_result_.gap_us = output_observation_max_gap_;
    if (id == 3 && lab_result_.frames == 192)
        lab_fixed_gap_us_ = lab_result_.gap_us;
    return lab_result_;
}
#endif

void AudioService::AudioOutputTask() {
#if CONFIG_LOCAL_REPLAY_LAB
    uint32_t primed_id = 0;
#endif
    while (true) {
        std::unique_lock<std::mutex> lock(audio_queue_mutex_);
        audio_queue_cv_.wait(
            lock, [this]() { return !audio_playback_queue_.empty() || service_stopped_.load(); });
        if (service_stopped_.load()) {
            break;
        }

#if CONFIG_LOCAL_REPLAY_LAB
        const auto id = audio_playback_queue_.front().playback_id;
        unsigned buffered = 0;
        int64_t waited = 0;
        if (id != primed_id)
            lab_result_ = {};
        if (id != primed_id && LabLink::Prefill(id)) {
            lab_result_.target = LabLink::Target(id == 6 ? lab_fixed_gap_us_ : -1);
            const auto generation = playback_generation_;
            const auto started = esp_timer_get_time();
            // Extend the initial condition wait only. The mutex is released while waiting.
            audio_queue_cv_.wait_for(lock, std::chrono::milliseconds(LabLink::kWaitMs), [&]() {
                return service_stopped_.load() || generation != playback_generation_ ||
                       audio_playback_queue_.size() + audio_decode_queue_.size() >=
                           lab_result_.target;
            });
            if (service_stopped_.load() || generation != playback_generation_ ||
                audio_playback_queue_.empty())
                continue;

            buffered = audio_playback_queue_.size() + audio_decode_queue_.size();
            waited = esp_timer_get_time() - started;
            lab_result_.wait_us = waited;
            lab_result_.packets = buffered;
        }
        primed_id = id;
#endif
        auto task = std::move(audio_playback_queue_.front());
        audio_playback_queue_.pop_front();
        output_in_flight_ = true;
        audio_queue_cv_.notify_all();
        lock.unlock();

#if CONFIG_LOCAL_REPLAY_LAB
        if (buffered)
            ESP_LOGI("PassportLab", "event=prefill id=%lu packets=%u wait_us=%lld",
                     (unsigned long)id, buffered, (long long)waited);
#endif
        if (!codec_->output_enabled()) {
            esp_timer_stop(audio_power_timer_);
            esp_timer_start_periodic(audio_power_timer_, AUDIO_POWER_CHECK_INTERVAL_MS * 1000);
            codec_->EnableOutput(true);
        }

        if (task.playback_id != 0 && callbacks_.on_playback_progress) {
            callbacks_.on_playback_progress(task.playback_id, task.media_position_ms);
        }

#if CONFIG_LOCAL_PERFORMANCE_MONITOR
        const auto write_started = esp_timer_get_time();
#endif
#if CONFIG_LOCAL_REPLAY_LAB
        if (!lab_result_.first_us)
            lab_result_.first_us = write_started;
#endif
        codec_->OutputData(task.pcm);
#if CONFIG_LOCAL_PERFORMANCE_MONITOR
        ObserveOutputWrite(task.playback_id, task.pcm.size(), write_started, esp_timer_get_time());
#endif

        /* Update the last output time */
        last_output_time_ = std::chrono::steady_clock::now();
        debug_statistics_.playback_count++;

        bool notify_drained = false;
        lock.lock();
#if CONFIG_USE_SERVER_AEC
        /* Record the timestamp for server AEC */
        if (task.timestamp > 0) {
            if (timestamp_queue_.full()) {
                timestamp_queue_.pop_front();
            }
            timestamp_queue_.push_back(task.timestamp);
        }
#endif
        output_in_flight_ = false;
        notify_drained = MarkPlaybackDrainedLocked();
        audio_queue_cv_.notify_all();
        lock.unlock();

        if (notify_drained && callbacks_.on_playback_drained) {
            callbacks_.on_playback_drained();
        }
    }

    ESP_LOGW(TAG, "Audio output task stopped");
}

bool AudioService::EnsureEncoder() {
    if (opus_encoder_ != nullptr) {
        return true;
    }
#if CONFIG_LOCAL_PERFORMANCE_MONITOR
    constexpr auto memory_caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    const auto heap_before = heap_caps_get_free_size(memory_caps);
    const auto largest_before = heap_caps_get_largest_free_block(memory_caps);
#endif
    esp_opus_enc_config_t config = AS_OPUS_ENC_CONFIG();
    auto ret = esp_opus_enc_open(&config, sizeof(config), &opus_encoder_);
    if (ret != ESP_AUDIO_ERR_OK || opus_encoder_ == nullptr) {
        if (opus_encoder_ != nullptr) {
            esp_opus_enc_close(opus_encoder_);
            opus_encoder_ = nullptr;
        }
        ESP_LOGE(TAG, "Failed to create audio encoder, error code: %d", ret);
        return false;
    }
    ret = esp_opus_enc_get_frame_size(opus_encoder_, &encoder_frame_size_, &encoder_outbuf_size_);
    if (ret != ESP_AUDIO_ERR_OK || encoder_frame_size_ <= 0 || encoder_outbuf_size_ <= 0) {
        esp_opus_enc_close(opus_encoder_);
        opus_encoder_ = nullptr;
        ESP_LOGE(TAG, "Invalid encoder frame sizes, error code: %d", ret);
        return false;
    }
#if CONFIG_LOCAL_PERFORMANCE_MONITOR
    ESP_LOGI("PassportCodec",
             "action=encoder_open heap_before=%u heap_after=%u largest_before=%u largest_after=%u",
             static_cast<unsigned>(heap_before),
             static_cast<unsigned>(heap_caps_get_free_size(memory_caps)),
             static_cast<unsigned>(largest_before),
             static_cast<unsigned>(heap_caps_get_largest_free_block(memory_caps)));
#endif
    encoder_frame_size_ /= sizeof(int16_t);
    return true;
}

bool AudioService::CanReleaseCodecResourcesLocked() const {
    return audio_encode_queue_.empty() && audio_decode_queue_.empty() && !encode_in_flight_ &&
           !decode_in_flight_ && !codec_resources_releasing_;
}

void AudioService::ReleaseCodecResources() {
#if CONFIG_LOCAL_PERFORMANCE_MONITOR
    constexpr auto memory_caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    const auto heap_before = heap_caps_get_free_size(memory_caps);
    const auto largest_before = heap_caps_get_largest_free_block(memory_caps);
#endif
    // Worker ownership prevents new opens until release finishes. Never hold
    // audio_queue_mutex_ across SDK closes or logging.
    if (opus_encoder_ != nullptr) {
        esp_opus_enc_close(opus_encoder_);
        opus_encoder_ = nullptr;
    }
    std::lock_guard<std::mutex> decoder_lock(decoder_mutex_);
    if (opus_decoder_ != nullptr) {
        esp_opus_dec_close(opus_decoder_);
        opus_decoder_ = nullptr;
    }
#if CONFIG_LOCAL_PERFORMANCE_MONITOR
    ESP_LOGI("PassportCodec",
             "action=release heap_before=%u heap_after=%u largest_before=%u largest_after=%u",
             static_cast<unsigned>(heap_before),
             static_cast<unsigned>(heap_caps_get_free_size(memory_caps)),
             static_cast<unsigned>(largest_before),
             static_cast<unsigned>(heap_caps_get_largest_free_block(memory_caps)));
#endif
}

bool AudioService::PrepareWakeResources() {
#if CONFIG_LOCAL_STANDALONE
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    if (codec_resources_released_ && CanReleaseCodecResourcesLocked()) {
        return true;
    }
    codec_release_requested_ = true;
    audio_queue_cv_.notify_all();
    return false;
#else
    return true;
#endif
}

void AudioService::OpusCodecTask() {
    while (true) {
        std::unique_lock<std::mutex> lock(audio_queue_mutex_);
        audio_queue_cv_.wait(lock, [this]() {
            return service_stopped_.load() ||
                   (codec_release_requested_ && CanReleaseCodecResourcesLocked()) ||
                   !audio_encode_queue_.empty() ||
                   (!audio_decode_queue_.empty() &&
                    audio_playback_queue_.size() < MAX_PLAYBACK_TASKS_IN_QUEUE);
        });
        if (service_stopped_.load()) {
            break;
        }

#if CONFIG_LOCAL_STANDALONE
        if (codec_release_requested_ && CanReleaseCodecResourcesLocked()) {
            codec_resources_releasing_ = true;
            codec_release_requested_ = false;
            lock.unlock();
            ReleaseCodecResources();
            lock.lock();
            codec_resources_released_ = true;
            codec_resources_releasing_ = false;
            // Requests posted during close refer to these same released handles.
            codec_release_requested_ = false;
            lock.unlock();
            if (callbacks_.on_send_queue_available) {
                callbacks_.on_send_queue_available();
            }
            continue;
        }
#endif
        /* Decode the audio from decode queue */
        if (!audio_decode_queue_.empty() &&
            audio_playback_queue_.size() < MAX_PLAYBACK_TASKS_IN_QUEUE) {
            auto packet = std::move(audio_decode_queue_.front());
            audio_decode_queue_.pop_front();
            decode_in_flight_ = true;
            codec_resources_released_ = false;
            const uint32_t generation = playback_generation_;
            audio_queue_cv_.notify_all();
            lock.unlock();

            AudioTask task;
            task.type = kAudioTaskTypeDecodeToPlaybackQueue;
            task.timestamp = packet->timestamp;
            task.playback_id = packet->playback_id;
            task.media_position_ms = packet->media_position_ms;

            SetDecodeSampleRate(packet->sample_rate, packet->frame_duration);
            bool decoded = false;
            if (opus_decoder_ != nullptr) {
                task.pcm.resize(decoder_frame_size_);
                esp_audio_dec_in_raw_t raw = {
                    .buffer = (uint8_t*)(packet->payload.data()),
                    .len = (uint32_t)(packet->payload.size()),
                    .consumed = 0,
                    .frame_recover = ESP_AUDIO_DEC_RECOVERY_NONE,
                };
                esp_audio_dec_out_frame_t out_frame = {
                    .buffer = (uint8_t*)(task.pcm.data()),
                    .len = (uint32_t)(task.pcm.size() * sizeof(int16_t)),
                    .decoded_size = 0,
                };
                esp_audio_dec_info_t dec_info = {};
                std::unique_lock<std::mutex> decoder_lock(decoder_mutex_);
#if CONFIG_LOCAL_REPLAY_LAB
                const auto decode_start = esp_timer_get_time();
#endif
                auto ret = esp_opus_dec_decode(opus_decoder_, &raw, &out_frame, &dec_info);
#if CONFIG_LOCAL_REPLAY_LAB
                static uint32_t last_id = 0, decoded_count = 0;
                static int64_t longest = 0;
                if (last_id != task.playback_id) {
                    last_id = task.playback_id;
                    decoded_count = 0;
                    longest = 0;
                }
                longest = std::max(longest, esp_timer_get_time() - decode_start);
                if (++decoded_count % 64 == 0)
                    ESP_LOGI("PassportLab", "event=decode id=%lu frames=%lu max_us=%lld",
                             (unsigned long)last_id, (unsigned long)decoded_count,
                             (long long)longest);
#endif
                decoder_lock.unlock();
                if (ret == ESP_AUDIO_ERR_OK) {
                    task.pcm.resize(out_frame.decoded_size / sizeof(int16_t));
                    if (decoder_sample_rate_ != codec_->output_sample_rate() &&
                        output_resampler_ != nullptr) {
                        uint32_t target_size = 0;
                        esp_ae_rate_cvt_get_max_out_sample_num(output_resampler_, task.pcm.size(),
                                                               &target_size);
                        std::vector<int16_t> resampled(target_size);
                        uint32_t actual_output = target_size;
                        esp_ae_rate_cvt_process(output_resampler_, (esp_ae_sample_t)task.pcm.data(),
                                                task.pcm.size(), (esp_ae_sample_t)resampled.data(),
                                                &actual_output);
                        resampled.resize(actual_output);
                        task.pcm = std::move(resampled);
                    }
                    decoded = true;
                } else {
                    ESP_LOGE(TAG, "Failed to decode audio after resize, error code: %d", ret);
                }
            } else {
                ESP_LOGE(TAG, "Audio decoder is not configured");
            }

            lock.lock();
            if (decoded && generation == playback_generation_ && !service_stopped_.load()) {
                audio_playback_queue_.push_back(std::move(task));
            }
            decode_in_flight_ = false;
            debug_statistics_.decode_count++;
            const bool notify_drained = MarkPlaybackDrainedLocked();
            audio_queue_cv_.notify_all();
            lock.unlock();
            if (notify_drained && callbacks_.on_playback_drained) {
                callbacks_.on_playback_drained();
            }
            lock.lock();
        }
        /* Encode the audio to send queue */
        if (!audio_encode_queue_.empty()) {
            auto task = std::move(audio_encode_queue_.front());
            audio_encode_queue_.pop_front();
            encode_in_flight_ = true;
            codec_resources_released_ = false;
            const auto generation = capture_generation_;
            audio_queue_cv_.notify_all();
            lock.unlock();

            auto packet = std::make_unique<AudioStreamPacket>();
            packet->frame_duration = OPUS_FRAME_DURATION_MS;
            packet->sample_rate = 16000;
            packet->timestamp = task.timestamp;

            if (EnsureEncoder() && task.pcm.size() == encoder_frame_size_) {
                packet->payload.resize(encoder_outbuf_size_);
                esp_audio_enc_in_frame_t in = {
                    .buffer = (uint8_t*)(task.pcm.data()),
                    .len = (uint32_t)(encoder_frame_size_ * sizeof(int16_t)),
                };
                esp_audio_enc_out_frame_t out = {
                    .buffer = packet->payload.data(),
                    .len = (uint32_t)encoder_outbuf_size_,
                    .encoded_bytes = 0,
                };
                auto ret = esp_opus_enc_process(opus_encoder_, &in, &out);
                if (ret == ESP_AUDIO_ERR_OK) {
                    packet->payload.resize(out.encoded_bytes);

                    if (task.type == kAudioTaskTypeEncodeToSendQueue) {
                        {
                            std::lock_guard<std::mutex> lock2(audio_queue_mutex_);
                            /* Never let a full send queue stall encoding: stale realtime
                             * audio is useless to the server, so drop the oldest packet. */
                            if (generation == capture_generation_) {
                                if (audio_send_queue_.size() >= MAX_SEND_PACKETS_IN_QUEUE)
                                    audio_send_queue_.pop_front();
                                audio_send_queue_.push_back(std::move(packet));
                            }
                        }
                        if (callbacks_.on_send_queue_available) {
                            callbacks_.on_send_queue_available();
                        }
                    } else if (task.type == kAudioTaskTypeEncodeToTestingQueue) {
                        bool testing_queue_full = false;
                        {
                            std::lock_guard<std::mutex> lock2(audio_queue_mutex_);
                            testing_queue_full = !audio_testing_queue_.push_back(std::move(packet));
                        }
                        if (testing_queue_full && callbacks_.on_audio_testing_queue_full) {
                            callbacks_.on_audio_testing_queue_full();
                        }
                    }
                    debug_statistics_.encode_count++;
                } else {
                    ESP_LOGE(TAG, "Failed to encode audio, error code: %d", ret);
                }
            } else {
                ESP_LOGE(TAG,
                         "Failed to encode audio: encoder not configured or invalid frame size "
                         "(got %u, expected %u)",
                         task.pcm.size(), encoder_frame_size_);
            }
            lock.lock();
            encode_in_flight_ = false;
            lock.unlock();
            // Also notify after the last encode completes, including failed/stale encodes.
            if (callbacks_.on_send_queue_available)
                callbacks_.on_send_queue_available();
            lock.lock();
        }
    }

    ESP_LOGW(TAG, "Opus codec task stopped");
}

void AudioService::SetDecodeSampleRate(int sample_rate, int frame_duration) {
    std::unique_lock<std::mutex> decoder_lock(decoder_mutex_);
    if (opus_decoder_ != nullptr && decoder_sample_rate_ == sample_rate &&
        decoder_duration_ms_ == frame_duration) {
        return;
    }
    if (opus_decoder_ != nullptr) {
        esp_opus_dec_close(opus_decoder_);
        opus_decoder_ = nullptr;
    }
#if CONFIG_LOCAL_PERFORMANCE_MONITOR
    constexpr auto memory_caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    const auto heap_before = heap_caps_get_free_size(memory_caps);
    const auto largest_before = heap_caps_get_largest_free_block(memory_caps);
#endif
    esp_opus_dec_cfg_t opus_dec_cfg = OPUS_DEC_CFG(sample_rate, frame_duration);
    auto ret = esp_opus_dec_open(&opus_dec_cfg, sizeof(esp_opus_dec_cfg_t), &opus_decoder_);
    if (ret != ESP_AUDIO_ERR_OK || opus_decoder_ == nullptr) {
        if (opus_decoder_ != nullptr) {
            esp_opus_dec_close(opus_decoder_);
            opus_decoder_ = nullptr;
        }
        ESP_LOGE(TAG, "Failed to create audio decoder, error code: %d", ret);
        return;
    }
#if CONFIG_LOCAL_PERFORMANCE_MONITOR
    ESP_LOGI("PassportCodec",
             "action=decoder_open heap_before=%u heap_after=%u largest_before=%u largest_after=%u",
             static_cast<unsigned>(heap_before),
             static_cast<unsigned>(heap_caps_get_free_size(memory_caps)),
             static_cast<unsigned>(largest_before),
             static_cast<unsigned>(heap_caps_get_largest_free_block(memory_caps)));
#endif
    decoder_sample_rate_ = sample_rate;
    decoder_duration_ms_ = frame_duration;
    decoder_frame_size_ = decoder_sample_rate_ / 1000 * frame_duration;

    auto codec = Board::GetInstance().GetAudioCodec();
    if (decoder_sample_rate_ != codec->output_sample_rate()) {
        ESP_LOGI(TAG, "Resampling audio from %d to %d", decoder_sample_rate_,
                 codec->output_sample_rate());
        if (output_resampler_ != nullptr) {
            esp_ae_rate_cvt_close(output_resampler_);
            output_resampler_ = nullptr;
        }
        esp_ae_rate_cvt_cfg_t output_resampler_cfg =
            RATE_CVT_CFG(decoder_sample_rate_, codec->output_sample_rate(), ESP_AUDIO_MONO);
        auto resampler_ret = esp_ae_rate_cvt_open(&output_resampler_cfg, &output_resampler_);
        if (output_resampler_ == nullptr) {
            ESP_LOGE(TAG, "Failed to create output resampler, error code: %d", resampler_ret);
        }
    }
}

void AudioService::PushTaskToEncodeQueue(AudioTaskType type, std::vector<int16_t>&& pcm) {
    AudioTask task;
    task.type = type;
    task.pcm = std::move(pcm);

    uint32_t dropped_total = 0;
    {
        /* Push the task to the encode queue */
        std::unique_lock<std::mutex> lock(audio_queue_mutex_);

        /* If the task is to send queue, we need to set the timestamp */
        if (type == kAudioTaskTypeEncodeToSendQueue && !timestamp_queue_.empty()) {
            task.timestamp = timestamp_queue_.front();
            timestamp_queue_.pop_front();
        }

        /* Microphone audio is realtime, so drop the oldest frame instead of blocking.
         * Blocking here would stall the audio engine task (AFE fetch) and deadlock the
         * whole input pipeline when the send queue stops being drained (e.g. network
         * congestion or a failed UDP send). */
        if (audio_encode_queue_.size() >= MAX_ENCODE_TASKS_IN_QUEUE) {
            audio_encode_queue_.pop_front();
            dropped_total = ++debug_statistics_.encode_drop_count;
        }
        audio_encode_queue_.push_back(std::move(task));
        audio_queue_cv_.notify_all();
    }

    /* Log outside the lock (UART writes are slow and would starve the codec task),
     * at most once per second. */
    if (dropped_total > 0) {
        int64_t now = esp_timer_get_time();
        if (now - last_encode_drop_log_time_ >= 1000000) {
            last_encode_drop_log_time_ = now;
            ESP_LOGW(TAG, "Encode queue is full, dropping oldest frame (dropped %lu so far)",
                     (unsigned long)dropped_total);
        }
    }
}

bool AudioService::PushPacketToDecodeQueue(std::unique_ptr<AudioStreamPacket> packet, bool wait) {
    std::unique_lock<std::mutex> lock(audio_queue_mutex_);
    const uint32_t generation = playback_generation_;
    if (audio_decode_queue_.size() >= MAX_DECODE_PACKETS_IN_QUEUE) {
        if (wait) {
            audio_queue_cv_.wait(lock, [this, generation]() {
                return service_stopped_.load() || generation != playback_generation_ ||
                       audio_decode_queue_.size() < MAX_DECODE_PACKETS_IN_QUEUE;
            });
        } else {
            const auto now = esp_timer_get_time();
            if (last_decode_full_log_time_ == 0 || now - last_decode_full_log_time_ >= 1000000) {
                last_decode_full_log_time_ = now;
                const auto decode_depth = audio_decode_queue_.size();
                const auto playback_depth = audio_playback_queue_.size();
                const bool encode_inflight = encode_in_flight_;
                const bool decode_inflight = decode_in_flight_;
                const bool output_inflight = output_in_flight_;
                lock.unlock();
                ESP_LOGW(
                    "PassportAudio",
                    "event=decode_full decode_depth=%u limit=%u playback_depth=%u "
                    "encode_inflight=%u decode_inflight=%u output_inflight=%u",
                    static_cast<unsigned>(decode_depth), MAX_DECODE_PACKETS_IN_QUEUE,
                    static_cast<unsigned>(playback_depth), static_cast<unsigned>(encode_inflight),
                    static_cast<unsigned>(decode_inflight), static_cast<unsigned>(output_inflight));
            }
            return false;
        }
    }
    if (service_stopped_.load() || generation != playback_generation_) {
        return false;
    }
#if CONFIG_LOCAL_REPLAY_LAB
    static uint32_t id = 0, count = 0, peak = 0;
    static int64_t previous = 0, gap = 0;
    auto now = esp_timer_get_time();
    if (id != packet->playback_id) {
        id = packet->playback_id;
        count = peak = 0;
        previous = now;
        gap = 0;
    }
    gap = std::max(gap, now - previous);
    previous = now;
    peak = std::max(peak, uint32_t(audio_decode_queue_.size() + 1));
    const bool report = ++count % 64 == 0;
    const auto playback_depth = audio_playback_queue_.size();
#endif
    playback_drained_notified_ = false;
    audio_decode_queue_.push_back(std::move(packet));
    audio_queue_cv_.notify_all();
#if CONFIG_LOCAL_REPLAY_LAB
    if (report) {
        const auto rid = id, n = count, depth = peak;
        const auto delay = gap;
        lock.unlock();
        ESP_LOGI("PassportLab", "event=enqueue id=%lu frames=%lu peak=%lu pcm=%u max_us=%lld",
                 (unsigned long)rid, (unsigned long)n, (unsigned long)depth,
                 unsigned(playback_depth), (long long)delay);
    }
#endif
    return true;
}

std::unique_ptr<AudioStreamPacket> AudioService::PopPacketFromSendQueue() {
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    if (audio_send_queue_.empty()) {
        return nullptr;
    }
    auto packet = std::move(audio_send_queue_.front());
    audio_send_queue_.pop_front();
    audio_queue_cv_.notify_all();
    return packet;
}

void AudioService::EncodeWakeWord() {
    if (audio_engine_) {
        audio_engine_->EncodeWakeWordData();
    }
}

const std::string& AudioService::GetLastWakeWord() const {
    static const std::string empty;
    return audio_engine_ ? audio_engine_->GetLastDetectedWakeWord() : empty;
}

std::unique_ptr<AudioStreamPacket> AudioService::PopWakeWordPacket() {
    auto packet = std::make_unique<AudioStreamPacket>();
    if (audio_engine_ && audio_engine_->GetWakeWordOpus(packet->payload)) {
        return packet;
    }
    return nullptr;
}

void AudioService::EnableWakeWordDetection(bool enable) {
    ESP_LOGD(TAG, "%s wake word detection", enable ? "Enabling" : "Disabling");
    if (enable) {
        if (!InitializeAudioEngine()) {
            xEventGroupClearBits(event_group_, AS_EVENT_WAKE_WORD_RUNNING);
            return;
        }
#if !(CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32P4 || CONFIG_IDF_TARGET_ESP32S31)
        auto* lite_engine = static_cast<LiteAudioEngine*>(audio_engine_.get());
        if (!lite_engine->RestoreWakeWordResources()) {
            xEventGroupClearBits(event_group_, AS_EVENT_WAKE_WORD_RUNNING);
            return;
        }
#endif
        if (!audio_engine_->HasWakeWord()) {
            xEventGroupClearBits(event_group_, AS_EVENT_WAKE_WORD_RUNNING);
            return;
        }
        {
            std::lock_guard<std::mutex> lock(input_resampler_mutex_);
            if (input_resampler_ != nullptr) {
                esp_ae_rate_cvt_reset(input_resampler_);
            }
        }
        audio_engine_->EnableWakeWordDetection(true);
        xEventGroupSetBits(event_group_, AS_EVENT_WAKE_WORD_RUNNING);
    } else {
        if (audio_engine_initialized_) {
            audio_engine_->EnableWakeWordDetection(false);
        }
        xEventGroupClearBits(event_group_, AS_EVENT_WAKE_WORD_RUNNING);
    }
}

void AudioService::ReleaseWakeWordResources() {
#if !(CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32P4 || CONFIG_IDF_TARGET_ESP32S31)
    if (!audio_engine_initialized_) {
        return;
    }
    if (xEventGroupGetBits(event_group_) &
        (AS_EVENT_WAKE_WORD_RUNNING | AS_EVENT_AUDIO_PROCESSOR_RUNNING)) {
        ESP_LOGW(TAG, "Cannot release WakeNet while the audio engine is active");
        return;
    }
    static_cast<LiteAudioEngine*>(audio_engine_.get())->ReleaseWakeWordResources();
#endif
}

void AudioService::EnableVoiceProcessing(bool enable) {
#if CONFIG_LOCAL_VOICE_TERMINAL
    auto capture_change = capture_boundary_.Transition();
#endif
    ESP_LOGD(TAG, "%s voice processing", enable ? "Enabling" : "Disabling");

    if (enable) {
        if (!InitializeAudioEngine()) {
            return;
        }
        ResetDecoder();
        audio_input_need_warmup_ = true;
        {
            std::lock_guard<std::mutex> lock(input_resampler_mutex_);
            if (input_resampler_ != nullptr) {
                esp_ae_rate_cvt_reset(input_resampler_);
            }
        }
        audio_engine_->EnableVoiceProcessing(true);
        xEventGroupSetBits(event_group_, AS_EVENT_AUDIO_PROCESSOR_RUNNING);
    } else {
        if (audio_engine_initialized_) {
            audio_engine_->EnableVoiceProcessing(false);
        }
        xEventGroupClearBits(event_group_, AS_EVENT_AUDIO_PROCESSOR_RUNNING);
    }
}

void AudioService::EnableAudioTesting(bool enable) {
    ESP_LOGI(TAG, "%s audio testing", enable ? "Enabling" : "Disabling");
    if (enable) {
        xEventGroupSetBits(event_group_, AS_EVENT_AUDIO_TESTING_RUNNING);
    } else {
        xEventGroupClearBits(event_group_, AS_EVENT_AUDIO_TESTING_RUNNING);
        /* Copy audio_testing_queue_ to audio_decode_queue_ */
        std::lock_guard<std::mutex> lock(audio_queue_mutex_);
        audio_decode_queue_.clear();
        audio_decode_queue_.swap(audio_testing_queue_);
        if (!audio_decode_queue_.empty()) {
            playback_drained_notified_ = false;
        }
        audio_queue_cv_.notify_all();
    }
}

void AudioService::EnableDeviceAec(bool enable) {
    ESP_LOGI(TAG, "%s device AEC", enable ? "Enabling" : "Disabling");
    device_aec_enabled_ = enable;

    if (audio_engine_initialized_) {
        audio_engine_->EnableDeviceAec(enable);
    } else {
        ESP_LOGI(TAG, "Deferring AEC change until the audio engine is initialized");
    }
}

void AudioService::SetCallbacks(AudioServiceCallbacks& callbacks) { callbacks_ = callbacks; }

void AudioService::PlaySound(const std::string_view& ogg) {
    if (!codec_->output_enabled()) {
        esp_timer_stop(audio_power_timer_);
        esp_timer_start_periodic(audio_power_timer_, AUDIO_POWER_CHECK_INTERVAL_MS * 1000);
        codec_->EnableOutput(true);
    }

    const auto* buf = reinterpret_cast<const uint8_t*>(ogg.data());
    size_t size = ogg.size();

    auto demuxer = std::make_unique<OggDemuxer>();
    demuxer->OnPacket(
        [this](const uint8_t* data, int sample_rate, int frame_duration_ms, size_t size) {
            auto packet = std::make_unique<AudioStreamPacket>();
            packet->sample_rate = sample_rate;
            packet->frame_duration = frame_duration_ms;
            packet->payload.resize(size);
            std::memcpy(packet->payload.data(), data, size);
            PushPacketToDecodeQueue(std::move(packet), true);
        });
    demuxer->Reset();
    demuxer->Process(buf, size);
}

bool AudioService::IsIdle() {
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    return audio_encode_queue_.empty() && IsPlaybackDrainedLocked() && audio_testing_queue_.empty();
}

bool AudioService::IsPlaybackIdle() {
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    return IsPlaybackDrainedLocked();
}

bool AudioService::IsCaptureIdle() {
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    return audio_encode_queue_.empty() && audio_send_queue_.empty() && !encode_in_flight_;
}

void AudioService::ResetCapture() {
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    ++capture_generation_;
    audio_encode_queue_.clear();
    audio_send_queue_.clear();
}

void AudioService::ResetDecoder() {
    bool notify_drained = false;
    {
        std::lock_guard<std::mutex> lock(audio_queue_mutex_);
        ++playback_generation_;
        std::unique_lock<std::mutex> decoder_lock(decoder_mutex_);
        if (opus_decoder_ != nullptr) {
            esp_opus_dec_reset(opus_decoder_);
        }
        decoder_lock.unlock();
        timestamp_queue_.clear();
        audio_decode_queue_.clear();
        audio_playback_queue_.clear();
        audio_testing_queue_.clear();
        notify_drained = MarkPlaybackDrainedLocked();
        audio_queue_cv_.notify_all();
    }
    if (notify_drained && callbacks_.on_playback_drained) {
        callbacks_.on_playback_drained();
    }
}

bool AudioService::IsPlaybackDrainedLocked() const {
    return audio_decode_queue_.empty() && audio_playback_queue_.empty() && !decode_in_flight_ &&
           !output_in_flight_;
}

bool AudioService::MarkPlaybackDrainedLocked() {
    if (!IsPlaybackDrainedLocked() || playback_drained_notified_) {
        return false;
    }
    playback_drained_notified_ = true;
    return true;
}

void AudioService::CheckAndUpdateAudioPowerState() {
    auto now = std::chrono::steady_clock::now();
    auto input_elapsed =
        std::chrono::duration_cast<std::chrono::milliseconds>(now - last_input_time_).count();
    auto output_elapsed =
        std::chrono::duration_cast<std::chrono::milliseconds>(now - last_output_time_).count();
    if (input_elapsed > AUDIO_POWER_TIMEOUT_MS && codec_->input_enabled()) {
        // ADC continuous start/stop must run in the same task. Wake the audio
        // input task instead of closing the codec from the esp_timer task.
        xEventGroupSetBits(event_group_, AS_EVENT_AUDIO_INPUT_STOP_REQUEST);
    }
    if (output_elapsed > AUDIO_POWER_TIMEOUT_MS && codec_->output_enabled()) {
        // Keep TX clock when duplex RX is active; otherwise RX may stall on some boards.
        if (!(codec_->duplex() && codec_->input_enabled())) {
            codec_->EnableOutput(false);
        }
    }
    if (!codec_->input_enabled() && !codec_->output_enabled()) {
        esp_timer_stop(audio_power_timer_);
    }
}

void AudioService::SetModelsList(srmodel_list_t* models_list) {
    if (audio_engine_initialized_ && models_list_ != models_list) {
        ESP_LOGW(TAG, "Ignoring speech model replacement after audio engine initialization");
        return;
    }
    models_list_ = models_list;
}

bool AudioService::IsAfeWakeWord() {
    return audio_engine_initialized_ && audio_engine_->IsAfeWakeWord();
}

bool AudioService::InitializeAudioEngine() {
    if (!audio_engine_) {
        return false;
    }
    if (audio_engine_initialized_) {
        return true;
    }
    if (!audio_engine_->Initialize(codec_, OPUS_FRAME_DURATION_MS, models_list_)) {
        ESP_LOGE(TAG, "Failed to initialize audio engine");
        return false;
    }
    audio_engine_initialized_ = true;
    audio_engine_->EnableDeviceAec(device_aec_enabled_);
    return true;
}
