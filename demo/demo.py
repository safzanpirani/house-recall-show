"""The desk without a server: the same Show, with the stand-in's store called directly."""
import json
import sqlite3
from pathlib import Path

from app import handler
from handoff import handoff
from meko import Meko, MekoError
from show import Show
from standin import Store

HERE = Path(__file__).parent


class PageMeko(Meko):
    def __init__(self, store):
        super().__init__('http://127.0.0.1/mcp', 'lantern')
        self.store = store

    def rpc(self, method, params):
        if method != 'tools/call':
            return {'protocolVersion': '2025-06-18'}
        try:
            with self.store.db:
                text = json.dumps(self.store.call(params['name'], params['arguments']))
        except (ValueError, KeyError) as exc:
            raise MekoError(str(exc)) from exc
        return {'content': [{'type': 'text', 'text': text}]}


show = Show(PageMeko(Store(sqlite3.connect(':memory:'))), 'online-demo')


class Desk(handler(show, 'Demo without Meko or live AI. Model answers are recorded.')):
    def __init__(self, path, data):
        self.action(path, data)

    def send(self, value, content_type='application/json', status=200, filename=None):
        body = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.reply = dict(status=status, type=content_type, filename=filename, body=body.decode())

    def send_error(self, code, message=None, explain=None):
        self.send({'error': 'Not found.'}, status=code)


def replay():
    """Store both recorded model answers when the closure sends Nila back to the desk."""
    if next(t for t in show.state()['tickets'] if t['id'] == '01')['status'] == 'Recall':
        for name in ('scout-answer.json', 'desk-answer.json'):
            handoff(show, '01', json.loads((HERE / name).read_text()))


def answer(path, data):
    desk = Desk('read' if path == '/show' else path, json.loads(data))
    if path == '/closure' and desk.reply['status'] == 200:
        replay()
        desk = Desk('read', {})
    return json.dumps(desk.reply)
