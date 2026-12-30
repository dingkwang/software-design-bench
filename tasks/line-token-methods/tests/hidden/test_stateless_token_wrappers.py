import asyncio
from urllib.parse import parse_qs

import pytest
from pytest_httpserver import HTTPServer

from linebot.v3.oauth import (
    ApiClient,
    AsyncApiClient,
    AsyncChannelAccessToken,
    ChannelAccessToken,
    Configuration,
)

JWT_BEARER = 'urn:ietf:params:oauth:client-assertion-type:jwt-bearer'
TOKEN = {'access_token': 'token-1', 'expires_in': 900, 'token_type': 'Bearer'}

JWT = {'client_assertion': 'eyJhbGciOiJSUzI.q'}
SECRET = {'client_id': 'id-1', 'client_secret': 'secret-1'}
JWT_BODY = {
    'grant_type': ['client_credentials'],
    'client_assertion_type': [JWT_BEARER],
    'client_assertion': ['eyJhbGciOiJSUzI.q'],
}
SECRET_BODY = {
    'grant_type': ['client_credentials'],
    'client_id': ['id-1'],
    'client_secret': ['secret-1'],
}

CASES = [
    pytest.param('by_jwt_assertion', JWT, JWT_BODY, id='jwt'),
    pytest.param('by_client_secret', SECRET, SECRET_BODY, id='secret'),
]


@pytest.fixture
def server():
    with HTTPServer() as httpserver:
        httpserver.expect_request('/oauth2/v3/token', method='POST').respond_with_json(TOKEN)
        yield httpserver


def call_sync(server, method, *args, **kwargs):
    with ApiClient(Configuration(host=server.url_for(''))) as client:
        api = ChannelAccessToken(client)
        api.line_base_path = server.url_for('')
        return getattr(api, method)(*args, **kwargs)


def call_async(server, method, *args, **kwargs):
    async def run():
        async with AsyncApiClient(Configuration(host=server.url_for(''))) as client:
            api = AsyncChannelAccessToken(client)
            api.line_base_path = server.url_for('')
            return await getattr(api, method)(*args, **kwargs)

    return asyncio.run(run())


CLIENTS = [pytest.param(call_sync, id='sync'), pytest.param(call_async, id='async')]


def sent_body(server):
    assert len(server.log) == 1
    return parse_qs(server.log[0][0].get_data(as_text=True), keep_blank_values=False)


@pytest.mark.parametrize('call', CLIENTS)
@pytest.mark.parametrize('by_name', [False, True])
@pytest.mark.parametrize('suffix, arguments, body', CASES)
def test_token(server, call, by_name, suffix, arguments, body):
    args, kwargs = ((), arguments) if by_name else (arguments.values(), {})
    token = call(server, f'issue_stateless_channel_token_{suffix}', *args, **kwargs)
    assert (token.access_token, token.expires_in, token.token_type) == ('token-1', 900, 'Bearer')
    assert sent_body(server) == body


@pytest.mark.parametrize('call', CLIENTS)
@pytest.mark.parametrize('by_name', [False, True])
@pytest.mark.parametrize('suffix, arguments, body', CASES)
def test_with_http_info(server, call, by_name, suffix, arguments, body):
    args, kwargs = ((), arguments) if by_name else (arguments.values(), {})
    response = call(server, f'issue_stateless_channel_token_with_http_info_{suffix}', *args, **kwargs)
    assert response.status_code == 200
    assert response.data.access_token == 'token-1'
    assert sent_body(server) == body


@pytest.mark.parametrize('call', CLIENTS)
@pytest.mark.parametrize('suffix, arguments, body', CASES)
def test_request_timeout(server, call, suffix, arguments, body):
    token = call(server, f'issue_stateless_channel_token_{suffix}', **arguments, _request_timeout=5)
    assert token.access_token == 'token-1'
    assert sent_body(server) == body


@pytest.mark.parametrize('suffix, arguments, body', CASES)
def test_raw_response(server, suffix, arguments, body):
    response = call_sync(
        server, f'issue_stateless_channel_token_with_http_info_{suffix}', **arguments, _preload_content=False)
    assert response.data is None
    assert b'token-1' in response.raw_data


@pytest.mark.parametrize('call', CLIENTS)
def test_existing_method(server, call):
    token = call(server, 'issue_stateless_channel_token', 'client_credentials', '', '', 'id-1', 'secret-1')
    assert token.access_token == 'token-1'
    assert sent_body(server) == SECRET_BODY
