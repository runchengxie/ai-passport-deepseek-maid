#pragma once
#include <string_view>
#include "catalog.h"

// Stable protocol codes only. Unknown/older alerts use a localized generic message.
inline LocalKey RequestErrorKey(std::string_view code) {
    if (code == "no_speech")
        return LocalKey::NoSpeech;
    if (code == "recording_too_short")
        return LocalKey::NoRecording;
    if (code == "invalid_opus")
        return LocalKey::CaptureInvalid;
    if (code == "recording_timeout")
        return LocalKey::CaptureTimeout;
    if (code == "recording_too_long")
        return LocalKey::RecordLimit;
    if (code == "provider_timeout")
        return LocalKey::ProviderTimeout;
    if (code == "provider_unavailable")
        return LocalKey::ProviderUnavailable;
    if (code == "provider_rejected")
        return LocalKey::ProviderRejected;
    return LocalKey::RequestFailed;
}

inline LocalKey TransportErrorKey(bool network_connected) {
#if CONFIG_LOCAL_USB_TRANSPORT
    (void)network_connected;
    return LocalKey::BackendLost;
#else
    return network_connected ? LocalKey::BackendLost : LocalKey::WifiLost;
#endif
}
