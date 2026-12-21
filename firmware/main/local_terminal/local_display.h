#pragma once
#include <algorithm>
#include <cstring>
#include "assets/lang_config.h"
#include "catalog.h"
#include "companion_layout.h"
#include "companion_scene.h"
#include "display/lcd_display.h"
#include "power_policy.h"
#include "reply_review.h"
#include "settings.h"
#include "voices.h"

class LocalDisplay : public SpiLcdDisplay {
    bool zh_ = false, menu_ = false, has_reply_ = false, transient_hint_ = false;
    bool power_save_ = false, reviewing_ = false;
    ReplyReview reply_;
    int selection_ = 0;
    std::string last_status_;
    CompanionPhase phase_ = CompanionPhase::Idle;
    std::unique_ptr<CompanionScene> scene_;

#if CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT
    bool paging_ = false;
    uint32_t page_started_ = 0;
    void ShowSpeechPage() {
        auto page = reply_.Page([this](std::string_view t) { return ReviewFits(t, 54); });
        // A newline alone can exceed the two-line box with the production font.
        // Flatten it for speech only. Manual review retains the original text.
        std::string line(page);
        std::replace(line.begin(), line.end(), '\n', ' ');
        lv_label_set_text(chat_message_label_, line.c_str());
        page_started_ = lv_tick_get();
#if CONFIG_LOCAL_REPLAY_LAB
        ESP_LOGI("PassportLab", "event=page bytes=%u", unsigned(page.size()));
#endif
        paging_ = !page.empty() &&
                  page.data() + page.size() != reply_.Text().data() + reply_.Text().size();
    }
#endif
    bool ReviewFits(std::string_view text, int height = 0) const {
        const auto* font = lv_obj_get_style_text_font(chat_message_label_, LV_PART_MAIN);
        if (!font)
            return false;
        const auto letter_space =
            lv_obj_get_style_text_letter_space(chat_message_label_, LV_PART_MAIN);
        const auto line_space = lv_obj_get_style_text_line_space(chat_message_label_, LV_PART_MAIN);
        char buffer[ReplyReview::kMaxBytes + 1];
        std::memcpy(buffer, text.data(), text.size());
        if (height)
            std::replace(buffer, buffer + text.size(), '\n', ' ');
        buffer[text.size()] = 0;
        lv_point_t measured;
        lv_text_get_size(&measured, buffer, font, letter_space, line_space, 206, LV_TEXT_FLAG_NONE);
        if (height)
            return measured.y <= height;
        return measured.y <= 148 - 2 * (font->line_height + std::max<int>(0, line_space));
    }
    void RenderReview() {
        SpiLcdDisplay::SetStatus(LocalText(LocalKey::ReviewReply, zh_));
        DisplayLockGuard lock(this);
        std::string text(reply_.Page([this](std::string_view value) { return ReviewFits(value); }));
        if (text.empty())
            text = LocalText(LocalKey::NoReply, zh_);
        text += "\n";
        text += LocalText(LocalKey::ReviewHint, zh_);
        if (reply_.Truncated()) {
            text += "\n";
            text += LocalText(LocalKey::ReplyTruncated, zh_);
        }
        lv_label_set_text(chat_message_label_, text.c_str());
        PlaceSubtitle();
    }

    void PlaceSubtitle() {
        if (!bottom_bar_ || !chat_message_label_)
            return;
        lv_obj_set_size(bottom_bar_, 224,
                        menu_ ? CompanionLayout::kMenuHeight : CompanionLayout::kDialogHeight);
        lv_obj_align(bottom_bar_, LV_ALIGN_BOTTOM_MID, 0,
                     menu_ ? -CompanionLayout::kMenuBottom : -CompanionLayout::kDialogBottom);
        lv_obj_set_style_pad_all(bottom_bar_, 8, 0);
        lv_obj_set_style_radius(bottom_bar_, 9, 0);
        lv_obj_set_style_bg_color(bottom_bar_, lv_color_hex(0xffffff), 0);
        lv_obj_set_style_border_width(bottom_bar_, 1, 0);
        lv_obj_set_style_border_color(bottom_bar_, lv_color_hex(0xcfdfed), 0);
        lv_obj_set_size(chat_message_label_, 206, menu_ ? 148 : 54);
        bool clip_idle = false;
#if defined(CONFIG_LOCAL_IDLE_SUBTITLE_CLIP_EXPERIMENT) && \
    CONFIG_LOCAL_IDLE_SUBTITLE_CLIP_EXPERIMENT
        clip_idle = phase_ == CompanionPhase::Idle;
#endif
#if CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT
        clip_idle = phase_ == CompanionPhase::Idle || has_reply_;
#endif
        lv_label_set_long_mode(chat_message_label_, (menu_ || power_save_ || clip_idle)
                                                        ? LV_LABEL_LONG_CLIP
                                                        : LV_LABEL_LONG_SCROLL_CIRCULAR);
        lv_obj_align(chat_message_label_, LV_ALIGN_TOP_LEFT, 0, 0);
        lv_obj_set_style_text_align(chat_message_label_, LV_TEXT_ALIGN_LEFT, 0);
        lv_obj_set_style_text_color(chat_message_label_, lv_color_hex(0x294461), 0);
    }
    void ApplyLayout() {
        lv_obj_set_style_bg_color(lv_screen_active(), lv_color_hex(0xf3f6f8), 0);
        if (container_)
            lv_obj_set_style_bg_color(container_, lv_color_hex(0xf3f6f8), 0);
        if (top_bar_)
            lv_obj_set_style_bg_color(top_bar_, lv_color_hex(0xf3f6f8), 0);
        for (auto* label :
             {network_label_, battery_label_, mute_label_, status_label_, notification_label_})
            if (label)
                lv_obj_set_style_text_color(label, lv_color_hex(0x294461), 0);
        if (status_bar_)
            lv_obj_align(status_bar_, LV_ALIGN_TOP_MID, 0, 24);
        if (emoji_box_) {
            lv_obj_set_size(emoji_box_, 240, CompanionLayout::kSceneHeight);
            lv_obj_align(emoji_box_, LV_ALIGN_TOP_MID, 0, CompanionLayout::kSceneY);
        }
        PlaceSubtitle();
    }

public:
    using SpiLcdDisplay::SpiLcdDisplay;
    ~LocalDisplay() {
        DisplayLockGuard lock(this);
        scene_.reset();
    }
    void InitializeCompanion() {
        DisplayLockGuard lock(this);
        if (scene_ || !IsSetupUICalled() || emoji_box_ == nullptr)
            return;
        zh_ = Settings("terminal").GetBool("zh", false);
        gif_controller_.reset();
        if (emoji_label_)
            lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
        if (emoji_image_)
            lv_obj_add_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
        scene_ =
            std::make_unique<CompanionScene>(emoji_box_, status_label_, !power_save_ && !menu_);
        ApplyLayout();
        scene_->Set(phase_, zh_);
        ESP_LOGI("Companion", "Attached to initialized main display");
    }
    void SetupUI() override {
        if (!IsSetupUICalled())
            SpiLcdDisplay::SetupUI();
        InitializeCompanion();
    }
    bool MenuActive() const { return menu_; }
#if CONFIG_LOCAL_USB_TRANSPORT || CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT
    void UpdateStatusBar(bool update_all = false) override {
        SpiLcdDisplay::UpdateStatusBar(update_all);
        DisplayLockGuard lock(this);
#if CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT
        if (paging_ && has_reply_ && !menu_ && !power_save_ &&
            (phase_ == CompanionPhase::Speaking || phase_ == CompanionPhase::Idle) &&
            lv_tick_elaps(page_started_) >= 1900) {
            if (reply_.Next([this](std::string_view t) { return ReviewFits(t, 54); }))
                ShowSpeechPage();
            else
                paging_ = false;
        }
#endif
#if CONFIG_LOCAL_USB_TRANSPORT
        if (network_label_ && status_label_) {
            lv_obj_set_style_text_font(network_label_,
                                       lv_obj_get_style_text_font(status_label_, LV_PART_MAIN), 0);
            lv_label_set_text(network_label_, LocalText(LocalKey::UsbMode, zh_));
        }
#endif
    }
#endif
#if CONFIG_USE_ESP_WAKE_WORD
    static constexpr int kHasWake = 1;
#else
    static constexpr int kHasWake = 0;
#endif
#if CONFIG_LOCAL_STANDALONE
    static constexpr int kAutoStopSelection = 3 + kHasWake;
    static constexpr int kScreenSelection = 4 + kHasWake;
    static constexpr int kWifiSelection = 5 + kHasWake;
#else
    static constexpr int kWifiSelection = 3 + kHasWake;
#endif
#if CONFIG_LOCAL_USB_TRANSPORT
    static constexpr int kReviewSelection = kWifiSelection;
#else
    static constexpr int kReviewSelection = kWifiSelection + 1;
#endif
    static constexpr int kMenuItems = kReviewSelection + 2;
#if CONFIG_LOCAL_STANDALONE
    void SetPowerSaveMode(bool enabled) override {
        DisplayLockGuard lock(this);
        power_save_ = enabled;
        PlaceSubtitle();
        if (scene_)
            scene_->Visible(!enabled && !menu_);
    }
#endif
    void SetTheme(Theme* theme) override {
        SpiLcdDisplay::SetTheme(theme);
        if (scene_) {
            DisplayLockGuard lock(this);
            ApplyLayout();
        }
    }
    void SetStatus(const char* status) override {
        // Review is scoped to this turn. Later STT batches replace C3 glyph storage.
        if (status && std::strcmp(status, Lang::Strings::LISTENING) == 0) {
#if CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT
            paging_ = false;
            has_reply_ = false;
#endif
            reply_.Set("");
        }
        last_status_ = status ? status : "";
        if (menu_)
            return;
        zh_ = Settings("terminal").GetBool("zh", false);
        const auto previous_phase = phase_;
        auto text = status;
        if (std::strcmp(status, Lang::Strings::STANDBY) == 0) {
            text = LocalText(LocalKey::Idle, zh_);
            phase_ = CompanionPhase::Idle;
        } else if (std::strcmp(status, Lang::Strings::CONNECTING) == 0) {
            text = LocalText(LocalKey::Connecting, zh_);
            phase_ = CompanionPhase::Connecting;
        } else if (std::strcmp(status, Lang::Strings::LISTENING) == 0) {
            text = LocalText(LocalKey::Listening, zh_);
            phase_ = CompanionPhase::Listening;
        } else if (std::strcmp(status, Lang::Strings::ERROR) == 0) {
            text = LocalText(LocalKey::Error, zh_);
            phase_ = CompanionPhase::Error;
        } else if (std::strcmp(status, Lang::Strings::SPEAKING) == 0) {
            text = LocalText(LocalKey::Speaking, zh_);
            phase_ = CompanionPhase::Speaking;
        } else if (std::strcmp(status, LocalText(LocalKey::Cancelling, false)) == 0 ||
                   std::strcmp(status, LocalText(LocalKey::Cancelling, true)) == 0) {
            phase_ = CompanionPhase::Connecting;
        } else if (std::strcmp(status, LocalText(LocalKey::Thinking, false)) == 0 ||
                   std::strcmp(status, LocalText(LocalKey::Thinking, true)) == 0) {
            phase_ = CompanionPhase::Thinking;
            text = LocalText(LocalKey::ThinkingShort, zh_);
        }
#if CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT
        // A cancel switches to Connecting before Standby. Keep manual review available.
        if (phase_ != CompanionPhase::Speaking && phase_ != CompanionPhase::Idle)
            paging_ = false;
#endif
        SpiLcdDisplay::SetStatus(text);
        // Update only on entry: never refresh subtitle text from the animation timer.
        if (phase_ == CompanionPhase::Listening && previous_phase != phase_) {
            SetChatMessage("system", LocalText(LocalKey::HintRecord, zh_));
            transient_hint_ = true;
        } else if (phase_ == CompanionPhase::Thinking && previous_phase != phase_) {
            SetChatMessage("system", LocalText(LocalKey::HintCancel, zh_));
            transient_hint_ = true;
        } else if (transient_hint_ && phase_ != CompanionPhase::Listening &&
                   phase_ != CompanionPhase::Thinking) {
            SetChatMessage("system", "");
        }
        if (scene_) {
            DisplayLockGuard lock(this);
            scene_->Set(phase_, zh_);
#if defined(CONFIG_LOCAL_IDLE_SUBTITLE_CLIP_EXPERIMENT) && \
    CONFIG_LOCAL_IDLE_SUBTITLE_CLIP_EXPERIMENT
            if (previous_phase != phase_)
                PlaceSubtitle();
#endif
        }
    }
    void SetEmotion(const char* emotion) override {
        if (!scene_) {
            SpiLcdDisplay::SetEmotion(emotion);
            return;
        }
        if (emotion && (std::strcmp(emotion, "sad") == 0 || std::strcmp(emotion, "angry") == 0))
            phase_ = CompanionPhase::Error;
        DisplayLockGuard lock(this);
        scene_->Set(phase_, zh_);
    }
    void SetChatMessage(const char* role, const char* content) override {
#if CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT
        paging_ = false;
#endif
        if (role && std::strcmp(role, "user") == 0)
            reply_.Set("");
        if (role && std::strcmp(role, "assistant") == 0 && content && *content)
            reply_.Set(content);
        if (menu_)
            return;
        // Real content supersedes any temporary status guidance, including errors.
        transient_hint_ = false;
        if (std::strcmp(role, "assistant") == 0 && content && *content)
            has_reply_ = true;
        SpiLcdDisplay::SetChatMessage(role, content);
        if (scene_) {
            DisplayLockGuard lock(this);
            PlaceSubtitle();
#if CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT
            if (chat_message_label_ && std::strcmp(role, "assistant") == 0 && content && *content)
                ShowSpeechPage();
#endif
        }
    }
    void ClearChatMessages() override {
        if (!menu_ && !has_reply_) {
            transient_hint_ = false;
            SpiLcdDisplay::ClearChatMessages();
        }
    }
    void OpenMenu() {
#if CONFIG_LOCAL_PAGED_SPEECH_EXPERIMENT
        paging_ = false;
#endif
        reviewing_ = false;
        menu_ = true;
        selection_ = 0;
        if (scene_) {
            DisplayLockGuard lock(this);
            scene_->Visible(false);
        }
        Render();
    }
    bool ReviewActive() const { return reviewing_; }
    void OpenReview() {
        reviewing_ = true;
        reply_.First();
        RenderReview();
    }
    void EndReview() {
        reviewing_ = false;
        Render();
    }
    void MoveMenu(int d) {
        if (reviewing_) {
            {
                DisplayLockGuard lock(this);
                auto fits = [this](std::string_view value) { return ReviewFits(value); };
                if (d > 0)
                    reply_.Next(fits);
                else
                    reply_.Previous(fits);
            }
            RenderReview();
            return;
        }
        selection_ = (selection_ + d + kMenuItems) % kMenuItems;
        Render();
    }
    int Selection() const { return selection_; }
    void ToggleLocale() {
        zh_ = !zh_;
        Settings("terminal", true).SetBool("zh", zh_);
        Render();
    }
    void CycleVoice() {
        {
            Settings settings("terminal", true);
            settings.SetString(
                "voice",
                LocalVoices::Next(settings.GetString("voice", LocalVoices::kDefaultVoice).c_str()));
        }
        Render();
    }
    void CycleStyle() {
        {
            Settings settings("terminal", true);
            const auto current = settings.GetString("voice_style", LocalVoices::kDefaultStyle);
            settings.SetString("voice_style", current == "natural"  ? "bright"
                                              : current == "bright" ? "soft"
                                                                    : "natural");
        }
        Render();
    }
    void CloseMenu() {
        reviewing_ = false;
        menu_ = false;
        has_reply_ = false;
        transient_hint_ = false;
        SpiLcdDisplay::ClearChatMessages();
        if (scene_) {
            DisplayLockGuard lock(this);
            scene_->Visible(!power_save_);
        }
        SetStatus(last_status_.c_str());
    }
    void Render() {
        SpiLcdDisplay::SetStatus(LocalText(LocalKey::Settings, zh_));
        Settings settings("terminal");
        const auto voice = LocalVoices::ValidOrDefault(
            settings.GetString("voice", LocalVoices::kDefaultVoice).c_str());
        const auto style = settings.GetString("voice_style", LocalVoices::kDefaultStyle);
        const LocalKey keys[] = {LocalKey::Language,    LocalKey::Voice,      LocalKey::Style,
#if CONFIG_USE_ESP_WAKE_WORD
                                 LocalKey::Wake,
#endif
#if CONFIG_LOCAL_STANDALONE
                                 LocalKey::AutoStop,    LocalKey::ScreenIdle,
#endif
#if !CONFIG_LOCAL_USB_TRANSPORT
                                 LocalKey::Wifi,
#endif
                                 LocalKey::ReviewReply, LocalKey::Back};
        std::string text;
        // Static pages keep the selected setting visible without timed scrolling.
        constexpr int kPageRows = 4;
        const int first = selection_ / kPageRows * kPageRows;
        for (int i = first; i < std::min(first + kPageRows, kMenuItems); ++i) {
            text += selection_ == i ? "> " : "  ";
            text += LocalText(keys[i], zh_);
            if (i == 1)
                text += voice;
            if (i == 2)
                text += LocalText(style == "bright" ? LocalKey::Bright
                                  : style == "soft" ? LocalKey::Soft
                                                    : LocalKey::Natural,
                                  zh_);
#if CONFIG_USE_ESP_WAKE_WORD
            if (i == 3)
                text += LocalText(
#if CONFIG_LOCAL_STANDALONE
                    ReadWakeMode(settings.GetInt("wake_mode", -1),
                                 settings.GetBool("wake", false)) == WakeMode::Charging
                        ? LocalKey::Charging
                    :
#endif
                    settings.GetBool("wake", false) ? LocalKey::On
                                                    : LocalKey::Off,
                    zh_);
#endif
#if CONFIG_LOCAL_STANDALONE
            if (i == kAutoStopSelection)
                text += LocalText(
                    settings.GetBool("auto_stop", false) ? LocalKey::On : LocalKey::Off, zh_);
            if (i == kScreenSelection) {
                const auto seconds = settings.GetInt("screen_idle", 0);
                text += seconds ? std::to_string(seconds) + " s" : LocalText(LocalKey::Never, zh_);
            }
#endif
            text += '\n';
        }
        SpiLcdDisplay::SetChatMessage("system", text.c_str());
        if (scene_) {
            DisplayLockGuard lock(this);
            PlaceSubtitle();
        }
    }
};
