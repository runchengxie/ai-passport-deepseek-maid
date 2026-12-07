"""Human-facing request errors, separated from stable protocol/error codes."""

CATALOGS = {
    'en': {
        'provider_timeout': 'The model service timed out. Press OK to try again.',
        'provider_unavailable': 'The model service is unavailable or busy. Try again shortly.',
        'provider_rejected': 'The model service rejected the request. Check API settings and quota on the computer.',
        'no_speech': 'No speech detected. Press OK to try again.',
        'request_failed': 'The audio request ended. Press OK to try again.',
        'recording_too_long': 'Recording is too long. Finish within 60 seconds and press OK to submit.',
        'recording_too_short': 'No recording received. Press OK, speak, then press OK again.',
        'invalid_opus': 'The microphone audio could not be decoded. Press OK to record again.',
        'recording_timeout': 'Recording timed out. Press OK to start again; submit within 60 seconds.',
    },
    'zh-CN': {
        'provider_timeout': '模型服务响应超时，请按 OK 重试。',
        'provider_unavailable': '模型服务暂不可用或繁忙，请稍后重试。',
        'provider_rejected': '模型服务拒绝请求，请在电脑检查 API 配置和额度。',
        'no_speech': '没有检测到说话，请按 OK 重试。',
        'request_failed': '语音请求已结束，请按 OK 重试。',
        'recording_too_long': '录音过长，请在 60 秒内说完并按 OK 提交。',
        'recording_too_short': '没有收到录音，请按 OK 后说话，再按 OK 提交。',
        'invalid_opus': '无法解码麦克风音频，请按 OK 重新录音。',
        'recording_timeout': '录音已超时，请按 OK 重录，并在 60 秒内提交。',
    },
}


def request_message(code, locale='en'):
    catalog = CATALOGS.get(locale, CATALOGS['en'])
    return catalog.get(code, CATALOGS['en']['request_failed'])


def request_code(code):
    return code if isinstance(code, str) and code in CATALOGS['en'] else 'request_failed'


def provider_error_code(error):
    """Map trusted structured failures to fixed codes; never use exception text."""
    if isinstance(error, TimeoutError):
        return 'provider_timeout'
    code = getattr(error, 'code', None)
    if not isinstance(code, str):
        return 'request_failed'
    if code in {'timeout', 'http_408', 'http_504'}:
        return 'provider_timeout'
    if code in {'connection_failed', 'rate_limit_exceeded', 'http_429'} or code in {
        'http_' + str(status) for status in range(500, 600)
    }:
        return 'provider_unavailable'
    if code in {'invalid_api_key', 'model_not_found', 'insufficient_quota',
                'permission_denied', 'unsupported_country_region_territory',
                'invalid_request_error', 'service_rejected', 'http_400', 'http_401', 'http_403', 'http_404'}:
        return 'provider_rejected'
    return request_code(code)
