#include "websocket_protocol.h"
#include "local_terminal/turn_protocol.h"
#ifdef CONFIG_LOCAL_VOICE_TERMINAL
#include "local_terminal/server_policy.h"
#endif
#include "application.h"
#include "board.h"
#include "settings.h"
#include "system_info.h"

#if CONFIG_LOCAL_REPLAY_LAB
#include "local_terminal/lab_link.h"
#include <esp_timer.h>
#include <freertos/task.h>
#endif
#include <esp_log.h>
#include <arpa/inet.h>
#include <cJSON.h>
#include <cstring>
#include "assets/lang_config.h"

#define TAG "WS"

WebsocketProtocol::WebsocketProtocol() { event_group_handle_ = xEventGroupCreate(); }

WebsocketProtocol::~WebsocketProtocol() {
    websocket_.reset();  // Detach transport callbacks before destroying the hello event.
    vEventGroupDelete(event_group_handle_);
}

bool WebsocketProtocol::Start() {
    // Only connect to server when audio channel is needed
    return true;
}

bool WebsocketProtocol::SendAudio(std::unique_ptr<AudioStreamPacket> packet) {
    if (websocket_ == nullptr || !websocket_->IsConnected()) {
        return false;
    }

    if (SupportsTurnIds()) {
        std::vector<uint8_t> wire;
        if (packet->request_id != request_id_ ||
            !TurnAudio::Encode(packet->request_id, packet->payload, wire))
            return false;
        return websocket_->Send(wire.data(), wire.size(), true);
    }

    if (version_ == 2) {
        std::string serialized;
        serialized.resize(sizeof(BinaryProtocol2) + packet->payload.size());
        auto bp2 = (BinaryProtocol2*)serialized.data();
        bp2->version = htons(version_);
        bp2->type = 0;
        bp2->reserved = 0;
        bp2->timestamp = htonl(packet->timestamp);
        bp2->payload_size = htonl(packet->payload.size());
        memcpy(bp2->payload, packet->payload.data(), packet->payload.size());

        return websocket_->Send(serialized.data(), serialized.size(), true);
    } else if (version_ == 3) {
        std::string serialized;
        serialized.resize(sizeof(BinaryProtocol3) + packet->payload.size());
        auto bp3 = (BinaryProtocol3*)serialized.data();
        bp3->type = 0;
        bp3->reserved = 0;
        bp3->payload_size = htons(packet->payload.size());
        memcpy(bp3->payload, packet->payload.data(), packet->payload.size());

        return websocket_->Send(serialized.data(), serialized.size(), true);
    } else {
        return websocket_->Send(packet->payload.data(), packet->payload.size(), true);
    }
}

bool WebsocketProtocol::SendText(const std::string& text) {
    if (websocket_ == nullptr || !websocket_->IsConnected()) {
        return false;
    }

    if (!websocket_->Send(text)) {
        ESP_LOGE(TAG, "Failed to send text: %s", text.c_str());
        SetError(Lang::Strings::SERVER_ERROR);
        return false;
    }

    return true;
}

bool WebsocketProtocol::IsAudioChannelOpened() const {
    return websocket_ != nullptr && websocket_->IsConnected() && !error_occurred_ && !IsTimeout();
}

void WebsocketProtocol::CloseAudioChannel(bool send_goodbye) {
    (void)send_goodbye;  // Websocket doesn't need to send goodbye message
    websocket_.reset();
}

bool WebsocketProtocol::OpenAudioChannel() {
    Settings settings("websocket", false);
    std::string url = settings.GetString("url");
    std::string token = settings.GetString("token");
    int version = settings.GetInt("version");
    if (version != 0) {
        version_ = version;
    }

#ifdef CONFIG_LOCAL_VOICE_TERMINAL
    version_ = 1;
    hello_valid_ = false;
    turn_ids_ = false;
    endpointing_ = false;
    xEventGroupClearBits(event_group_handle_, WEBSOCKET_PROTOCOL_SERVER_HELLO_EVENT);
#endif
    error_occurred_ = false;

#if CONFIG_LOCAL_USB_TRANSPORT
    websocket_ = std::make_unique<UsbSerialLink>();
#else
    auto network = Board::GetInstance().GetNetwork();
    websocket_ = network->CreateWebSocket(1);
    if (websocket_ == nullptr) {
        ESP_LOGE(TAG, "Failed to create websocket");
        return false;
    }

    if (!token.empty()) {
        // If token not has a space, add "Bearer " prefix
        if (token.find(" ") == std::string::npos) {
            token = "Bearer " + token;
        }
        websocket_->SetHeader("Authorization", token.c_str());
    }
    websocket_->SetHeader("Protocol-Version", std::to_string(version_).c_str());
    websocket_->SetHeader("Device-Id", SystemInfo::GetMacAddress().c_str());
    websocket_->SetHeader("Client-Id", Board::GetInstance().GetUuid().c_str());

#ifdef CONFIG_LOCAL_VOICE_TERMINAL
    websocket_->SetReceiveBufferSize(2048);
    websocket_->SetMaxMessageSize(4096);
#endif
#endif
    websocket_->OnData([this](const char* data, size_t len, bool binary) {
        uint32_t incoming_request = 0;
        size_t payload_offset = 0;
#ifdef CONFIG_LOCAL_VOICE_TERMINAL
        if (binary && SupportsTurnIds() &&
            !TurnAudio::Decode(data, len, incoming_request, payload_offset)) {
            SetError(Lang::Strings::SERVER_ERROR);
            return;
        }
        if ((binary &&
             (len == 0 || len > (SupportsTurnIds() ? 1283 : 1275) || !hello_valid_.load())) ||
            (!binary && len > 4096)) {
            SetError(Lang::Strings::SERVER_ERROR);
            return;
        }
#endif
        if (binary) {
            if (on_incoming_audio_ != nullptr) {
                if (version_ == 2) {
                    BinaryProtocol2* bp2 = (BinaryProtocol2*)data;
                    bp2->version = ntohs(bp2->version);
                    bp2->type = ntohs(bp2->type);
                    bp2->timestamp = ntohl(bp2->timestamp);
                    bp2->payload_size = ntohl(bp2->payload_size);
                    auto payload = (uint8_t*)bp2->payload;
                    on_incoming_audio_(std::make_unique<AudioStreamPacket>(AudioStreamPacket{
                        .sample_rate = server_sample_rate_,
                        .frame_duration = server_frame_duration_,
                        .timestamp = bp2->timestamp,
                        .payload = std::vector<uint8_t>(payload, payload + bp2->payload_size)}));
                } else if (version_ == 3) {
                    BinaryProtocol3* bp3 = (BinaryProtocol3*)data;
                    bp3->type = bp3->type;
                    bp3->payload_size = ntohs(bp3->payload_size);
                    auto payload = (uint8_t*)bp3->payload;
                    on_incoming_audio_(std::make_unique<AudioStreamPacket>(AudioStreamPacket{
                        .sample_rate = server_sample_rate_,
                        .frame_duration = server_frame_duration_,
                        .timestamp = 0,
                        .payload = std::vector<uint8_t>(payload, payload + bp3->payload_size)}));
                } else {
                    on_incoming_audio_(std::make_unique<AudioStreamPacket>(AudioStreamPacket{
                        .sample_rate = server_sample_rate_,
                        .frame_duration = server_frame_duration_,
                        .timestamp = 0,
                        .payload = std::vector<uint8_t>((uint8_t*)data + payload_offset,
                                                        (uint8_t*)data + len),
                        .request_id = incoming_request}));
                }
            }
        } else {
            // Parse JSON data
            auto root = cJSON_ParseWithLength(data, len);
            auto type = cJSON_GetObjectItem(root, "type");
            if (cJSON_IsString(type)) {
                if (strcmp(type->valuestring, "hello") == 0) {
                    ParseServerHello(root);
                } else {
                    if (on_incoming_json_ != nullptr) {
                        on_incoming_json_(root);
                    }
                }
            } else {
                ESP_LOGE(TAG, "Missing message type, data: %s", std::string(data, len).c_str());
            }
            cJSON_Delete(root);
        }
        last_incoming_time_ = std::chrono::steady_clock::now();
    });

    websocket_->OnDisconnected([this]() {
        ESP_LOGI(TAG, "Websocket disconnected");
        if (on_audio_channel_closed_ != nullptr) {
            on_audio_channel_closed_();
        }
    });

#if CONFIG_LOCAL_USB_TRANSPORT
    if (!websocket_->Connect()) {
        SetError(Lang::Strings::SERVER_NOT_CONNECTED);
        return false;
    }
#else
    ESP_LOGI(TAG, "Connecting to websocket server: %s with version: %d", url.c_str(), version_);
#if CONFIG_LOCAL_REPLAY_LAB
    for (unsigned attempt = 1;; ++attempt) {
        if (lab_cancelled.load())
            return false;
        const auto start = esp_timer_get_time();
        auto result = websocket_->Connect(url.c_str());
        const auto ms = (esp_timer_get_time() - start) / 1000;
        if (result) {
            ESP_LOGI("PassportLab", "event=upgrade_ok attempt=%u ms=%lld", attempt, (long long)ms);
            break;
        }
        const auto e = result.error();
        const bool tcp = e.code == NetworkErrc::Timeout || e.code == NetworkErrc::ConnectFailed;
        ESP_LOGI("PassportLab", "event=link_failed attempt=%u ms=%lld error=%s native=%d", attempt,
                 (long long)ms, e.Name(), e.native);
        if (!tcp || !LabLink::RetryTcp(attempt, e.native)) {
            SetError(Lang::Strings::SERVER_NOT_CONNECTED);
            return false;
        }
        // The connection worker owns this socket. No audio or command has been sent.
        vTaskDelay(pdMS_TO_TICKS(1200));
    }
    if (lab_cancelled.load())
        return false;
    const auto hello_started = esp_timer_get_time();
#else
    if (auto connected = websocket_->Connect(url.c_str()); !connected) {
        ESP_LOGE(TAG, "Failed to connect to websocket server: %s",
                 connected.error().ToString().c_str());
        SetError(Lang::Strings::SERVER_NOT_CONNECTED, url);
        return false;
    }

#endif

#endif
    // Send hello message to describe the client
    auto message = GetHelloMessage();
    if (!SendText(message)) {
#if CONFIG_LOCAL_REPLAY_LAB
        ESP_LOGI("PassportLab", "event=hello_send_failed");
#endif
        return false;
    }

    // Wait for server hello
    EventBits_t bits =
        xEventGroupWaitBits(event_group_handle_, WEBSOCKET_PROTOCOL_SERVER_HELLO_EVENT, pdTRUE,
                            pdFALSE, pdMS_TO_TICKS(10000));
#if CONFIG_LOCAL_REPLAY_LAB && !CONFIG_LOCAL_USB_TRANSPORT
    ESP_LOGI("PassportLab", "event=hello_done valid=%u ms=%lld",
             unsigned(bool(bits & WEBSOCKET_PROTOCOL_SERVER_HELLO_EVENT) && !error_occurred_),
             (long long)((esp_timer_get_time() - hello_started) / 1000));
#endif
    if (!(bits & WEBSOCKET_PROTOCOL_SERVER_HELLO_EVENT) || error_occurred_) {
        ESP_LOGE(TAG, "Failed to receive server hello");
        SetError(Lang::Strings::SERVER_TIMEOUT);
        return false;
    }

    if (on_audio_channel_opened_ != nullptr) {
        on_audio_channel_opened_();
    }

    return true;
}

std::string WebsocketProtocol::GetHelloMessage() {
    // keys: message type, version, audio_params (format, sample_rate, channels)
    cJSON* root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "hello");
    cJSON_AddNumberToObject(root, "version", version_);
    cJSON* features = cJSON_CreateObject();
#if CONFIG_USE_SERVER_AEC
    cJSON_AddBoolToObject(features, "aec", true);
#endif
#ifdef CONFIG_LOCAL_VOICE_TERMINAL
    cJSON_AddBoolToObject(features, "mcp", false);
#else
    cJSON_AddBoolToObject(features, "mcp", true);
#endif
#if CONFIG_LOCAL_STANDALONE
    cJSON_AddBoolToObject(features, "turn_ids", true);
    cJSON_AddNumberToObject(root, "trace_boot", trace_boot_);
#endif
    cJSON_AddItemToObject(root, "features", features);
    AddTextFontCapabilities(root);
    cJSON_AddStringToObject(root, "transport", "websocket");
    cJSON* audio_params = cJSON_CreateObject();
    cJSON_AddStringToObject(audio_params, "format", "opus");
    cJSON_AddNumberToObject(audio_params, "sample_rate", 16000);
    cJSON_AddNumberToObject(audio_params, "channels", 1);
    cJSON_AddNumberToObject(audio_params, "frame_duration", OPUS_FRAME_DURATION_MS);
    cJSON_AddItemToObject(root, "audio_params", audio_params);
    auto json_str = cJSON_PrintUnformatted(root);
    std::string message(json_str);
    cJSON_free(json_str);
    cJSON_Delete(root);
    return message;
}

void WebsocketProtocol::ParseServerHello(const cJSON* root) {
    auto transport = cJSON_GetObjectItem(root, "transport");
    if (!cJSON_IsString(transport) || strcmp(transport->valuestring, "websocket") != 0) {
        ESP_LOGE(TAG, "Unsupported server transport");
        SetError(Lang::Strings::SERVER_ERROR);
        return;
    }

#ifdef CONFIG_LOCAL_VOICE_TERMINAL
    auto params = cJSON_GetObjectItem(root, "audio_params");
    auto format = cJSON_GetObjectItem(params, "format");
    auto rate = cJSON_GetObjectItem(params, "sample_rate");
    auto channels = cJSON_GetObjectItem(params, "channels");
    auto duration = cJSON_GetObjectItem(params, "frame_duration");
    if (!cJSON_IsString(format) || !cJSON_IsNumber(rate) || !cJSON_IsNumber(channels) ||
        !cJSON_IsNumber(duration) ||
        !ValidServerAudio(transport->valuestring, format->valuestring, rate->valueint,
                          channels->valueint, duration->valueint)) {
        SetError(Lang::Strings::SERVER_ERROR);
        return;
    }
#if CONFIG_LOCAL_STANDALONE
    auto features = cJSON_GetObjectItem(root, "features");
    auto ids = cJSON_GetObjectItem(features, "turn_ids");
    if (ids && !cJSON_IsBool(ids)) {
        SetError(Lang::Strings::SERVER_ERROR);
        return;
    }
    turn_ids_ = cJSON_IsTrue(ids);
    auto endpoint = cJSON_GetObjectItem(features, "endpointing");
    endpointing_ = turn_ids_.load() && cJSON_IsString(endpoint) &&
                   std::strcmp(endpoint->valuestring, "energy-v1") == 0;
#endif
    hello_valid_ = true;
#endif
    auto session_id = cJSON_GetObjectItem(root, "session_id");
    if (cJSON_IsString(session_id)) {
        session_id_ = session_id->valuestring;
        ESP_LOGD(TAG, "Server session negotiated");
    }

    auto audio_params = cJSON_GetObjectItem(root, "audio_params");
    if (cJSON_IsObject(audio_params)) {
        auto sample_rate = cJSON_GetObjectItem(audio_params, "sample_rate");
        if (cJSON_IsNumber(sample_rate)) {
            server_sample_rate_ = sample_rate->valueint;
        }
        auto frame_duration = cJSON_GetObjectItem(audio_params, "frame_duration");
        if (cJSON_IsNumber(frame_duration)) {
            server_frame_duration_ = frame_duration->valueint;
        }
    }

    xEventGroupSetBits(event_group_handle_, WEBSOCKET_PROTOCOL_SERVER_HELLO_EVENT);
}
