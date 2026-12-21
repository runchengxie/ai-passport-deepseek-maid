import asyncio
import time
import json
import hmac
import ssl
from contextlib import aclosing
from http import HTTPStatus
from itertools import count
from websockets.asyncio.server import serve as websocket_serve
from websockets.exceptions import ConnectionClosed
from .session import Session, ProtocolError
from .error_catalog import request_message, request_code, provider_error_code
from .endpointing import EndpointConfig
from .turn_protocol import encode_audio
from .diagnostics import StageTrace


def serve(config, provider, *, session_factory=Session, on_transport=None):
    links = count(1)

    async def authorize(connection, request):
        try:
            authorized = hmac.compare_digest(request.headers.get('Authorization',''), f'Bearer {config.token}')
        except Exception:
            authorized = False
        if not authorized:
            return connection.respond(HTTPStatus.UNAUTHORIZED, 'Authentication required\n')
        if request.path != '/xiaozhi/v1/':
            return connection.respond(HTTPStatus.NOT_FOUND, 'Not found\n')

    async def handle(ws):
        endpoint = EndpointConfig(config.endpoint_rms, config.endpoint_min_speech_ms,
                                  config.endpoint_silence_ms, config.endpoint_no_speech_ms) if config.auto_submit_enabled else None
        session = session_factory(config.recording_timeout, endpointing=endpoint)
        if on_transport is not None:
            on_transport(session, ws.transport)
        pending = None
        link = next(links)

        async def failure(code=None):
            session.mark_stage('failure')
            code = request_code(code)
            session.abort()
            for event in ({'type':'alert','code':code,'status':'Audio error','message':request_message(code,session.locale),'emotion':'sad'},
                          {'type':'tts','state':'stop'}):
                await ws.send(json.dumps({'session_id':session.id, **session.tagged(event)},ensure_ascii=False))

        async def respond():
            generation, request_id = session.generation, session.request_id
            first_audio = True
            session.mark_stage('provider_started')
            try:
                async with asyncio.timeout(config.response_timeout):
                    if provider is None:
                        raise ProtocolError('Voice provider not configured')
                    async with aclosing(provider.respond(session)) as response_events:
                        async for event in response_events:
                            if generation != session.generation or session.state != 'processing':
                                break
                            final = False
                            if isinstance(event, dict):
                                event = {'session_id':session.id, **event}
                                if session.turn_ids:
                                    event['request_id'] = request_id
                                kind, state = event.get('type'), event.get('state')
                                if kind == 'stt':session.mark_stage('stt_sent')
                                if kind == 'tts' and state == 'start':session.mark_stage('tts_started')
                                final = kind == 'tts' and state == 'stop'
                                if final:
                                    session.mark_stage('reply_done')
                                    session.abort()
                                event = json.dumps(event,ensure_ascii=False)
                            elif isinstance(event, bytes):
                                if first_audio:
                                    session.mark_stage('audio_first_sent');first_audio = False
                                if session.turn_ids:
                                    event = encode_audio(request_id,event)
                            else:
                                raise ProtocolError('Unsupported provider event')
                            await ws.send(event)
                            if final:
                                break
            except asyncio.CancelledError:
                raise
            except ConnectionClosed:
                pass
            except Exception as error:
                if generation == session.generation and session.state == 'processing':
                    try:await failure(provider_error_code(error))
                    except ConnectionClosed:pass
            finally:
                if generation == session.generation:
                    session.abort()

        async def stop_pending():
            nonlocal pending
            if pending:
                pending.cancel()
                await asyncio.gather(pending,return_exceptions=True)
                pending = None

        try:
            while True:
                timeout = None
                no_speech_timeout = False
                if session.state == 'listening':
                    timeout = max(0, session.started + config.recording_timeout - time.monotonic())
                    if session.endpoint and not session.endpoint.has_speech:
                        speech_wait = max(0,session.started + config.endpoint_no_speech_ms/1000 - time.monotonic())
                        no_speech_timeout = speech_wait <= timeout
                        timeout = min(timeout,speech_wait)
                try:
                    async with asyncio.timeout(timeout):
                        raw = await ws.recv()
                except TimeoutError:
                    if no_speech_timeout:session.mark_stage('no_speech')
                    await failure('no_speech' if no_speech_timeout else 'recording_timeout')
                    continue
                # A previous final stop may already be on the wire while its send
                # is still unwinding. Join that work before a new start mutates Session.
                if isinstance(raw,str) and session.state == 'idle' and pending:
                    try:control = json.loads(raw)
                    except (ValueError,TypeError):control = None
                    if isinstance(control,dict) and control.get('type') == 'listen' and control.get('state') == 'start':
                        await stop_pending()
                try:
                    events = session.accept(raw)
                except ProtocolError:
                    await ws.close(code=1008,reason='Invalid protocol or recording limit')
                    break
                if session.trace is None and config.diagnostics_enabled and session.state != 'new':
                    session.trace = StageTrace(session.trace_boot,link).mark
                if any(e.get('type') == 'tts' and e.get('state') == 'stop' for e in events):
                    await stop_pending()
                    session.mark_stage('cancel_done')
                for event in events:
                    if event['type'] == '_respond':
                        await stop_pending()
                        pending = asyncio.create_task(respond())
                    elif event['type'] == '_no_speech':
                        await failure('no_speech')
                    else:
                        await ws.send(json.dumps(event,ensure_ascii=False))
        except ConnectionClosed:
            pass
        finally:
            await stop_pending()
            session.abort()
            session.history.clear()

    tls = None
    if config.tls_cert:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(config.tls_cert,config.tls_key)
    return websocket_serve(handle,config.host,config.port,process_request=authorize,ssl=tls,
                           max_size=65536,max_queue=16,write_limit=32768,ping_interval=20,
                           ping_timeout=20,close_timeout=3)
