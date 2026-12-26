"""Streamable HTTP client for the small set of Meko tools House Recall uses."""
import json
import uuid
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener, urlopen


class MekoError(Exception):
    pass


def event_reply(stream, request_id):
    data = []
    for line in stream:
        line = line.decode().rstrip('\r\n')
        if line.startswith('data:'):
            data.append(line[5:].lstrip())
        elif not line and data:
            event = json.loads('\n'.join(data))
            if event.get('id') == request_id:
                return event
            data.clear()
    raise MekoError('MCP stream ended without a result.')


class Meko:
    def __init__(self, endpoint, datapack, key=None):
        self.endpoint = endpoint
        self.open = build_opener(ProxyHandler({})).open if urlsplit(endpoint).hostname == '127.0.0.1' else urlopen
        self.datapack = datapack
        self.headers = {'Accept': 'application/json, text/event-stream',
                        'Content-Type': 'application/json', 'User-Agent': 'house-recall/1.0'}
        if key:
            self.headers['Authorization'] = 'Bearer ' + key
        self.ready = False

    def rpc(self, method, params):
        payload = {'jsonrpc': '2.0', 'method': method, 'params': params}
        if not method.startswith('notifications/'):
            payload['id'] = str(uuid.uuid4())
        request = Request(self.endpoint, json.dumps(payload).encode(), self.headers)
        try:
            with self.open(request, timeout=20) as response:
                if method == 'initialize' and response.headers.get('Mcp-Session-Id'):
                    self.headers['Mcp-Session-Id'] = response.headers['Mcp-Session-Id']
                if 'id' not in payload:
                    return
                if response.headers.get_content_type() == 'text/event-stream':
                    reply = event_reply(response, payload['id'])
                else:
                    reply = json.load(response)
        except HTTPError as exc:
            if exc.code == 404 and 'Mcp-Session-Id' in self.headers:
                del self.headers['Mcp-Session-Id']
                self.headers.pop('MCP-Protocol-Version', None)
                self.ready = False
                raise MekoError('The Meko session expired. Reload the show to reconnect.') from exc
            raise MekoError(f'Meko returned HTTP {exc.code}. Check the connection and key.') from exc
        if reply.get('id') != payload['id'] or 'error' in reply:
            raise MekoError('MCP request failed: ' + method)
        return reply['result']

    def call(self, tool, agent, **arguments):
        if not self.ready:
            info = self.rpc('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                          'clientInfo': {'name': 'house-recall', 'version': '1.0'}})
            self.headers['MCP-Protocol-Version'] = info['protocolVersion']
            self.rpc('notifications/initialized', {})
            self.ready = True
        arguments['datapack_id'] = self.datapack
        if tool != 'track_token_usage':
            arguments['agent_id'] = agent
        result = self.rpc('tools/call', {'name': tool, 'arguments': arguments})
        if result.get('isError'):
            raise MekoError(f'{tool} failed. Check the datapack and permissions.')
        data = json.loads(result['content'][0]['text'])
        if not isinstance(data, dict) or data.get('error') or data.get('detail'):
            raise MekoError(f'Unexpected {tool} result.')
        return data
