"""Local-only MCP subset. SQLite records the show, not a second copy in the app."""
import base64
import hashlib
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from meko import Meko


class Store:
    def __init__(self, db):
        self.db = db
        db.executescript('''
            CREATE TABLE IF NOT EXISTS objects (id TEXT PRIMARY KEY, data TEXT);
            CREATE TABLE IF NOT EXISTS turns (
                conversation TEXT, seed TEXT, body TEXT, UNIQUE(conversation, seed));
        ''')

    def put(self, key, value):
        self.db.execute('INSERT OR IGNORE INTO objects VALUES (?,?)', (key, json.dumps(value)))
        return self.get(key)

    def get(self, key):
        row = self.db.execute('SELECT data FROM objects WHERE id=?', (key,)).fetchone()
        if not row:
            raise ValueError('missing object')
        return json.loads(row[0])

    def call(self, name, a):
        if a['datapack_id'] != 'lantern':
            raise ValueError('wrong datapack')
        agent = a.get('agent_id')
        if name == 'conversation_create':
            cid = str(uuid.uuid5(uuid.NAMESPACE_URL, a['session_id']))
            return self.put(cid, {'id': cid, 'agent_id': agent, 'title': a['title']})
        cid = a['conversation_id']
        conversation = self.get(cid)
        if name != 'track_token_usage' and conversation['agent_id'] != agent:
            raise ValueError('wrong agent')
        if name == 'track_token_usage':
            return self.put('usage:' + a['message_id'], a)
        if name == 'conversation_get':
            rows = self.db.execute('SELECT body FROM turns WHERE conversation=? ORDER BY rowid LIMIT ? OFFSET ?',
                                   (cid, a['limit'], a['offset']))
            return {**conversation, 'messages': [json.loads(r[0]) for r in rows] if a['include_messages'] else []}
        if name == 'conversation_add_message':
            mid = str(uuid.uuid5(uuid.UUID(cid), a['seed']))
            msg = {k: a[k] for k in ('input', 'output', 'reasoning', 'metadata', 'conversation_id')}
            msg['metadata'] = json.loads(a['metadata'])
            for field in ('input', 'output'):
                if msg[field].startswith('{'):
                    msg[field] = json.loads(msg[field])
            msg['message_id'] = mid
            self.db.execute('INSERT OR IGNORE INTO turns VALUES (?,?,?)', (cid, a['seed'], json.dumps(msg)))
            return {'message_id': mid}
        if name == 'knowledgebase_search':
            text = Path(__file__).with_name('venue.txt').read_text()
            hits = [{'document_id': 'lantern-42', 'chunk_text': text}] if a['query'] in text else []
            return {'results': hits, 'count': len(hits)}
        if name == 'memory_add':
            key = str(uuid.uuid4())
            self.put(key, {'id': key, 'memory': a['text'], 'agent_id': agent})
            return {'results': [{'id': key, 'memory': a['text'], 'event': 'ADD'}]}
        if name == 'memory_get_by_id':
            return self.get(a['memory_id'])
        if name == 'artifact_put':
            digest = hashlib.sha256(base64.b64decode(a['content_base64'], validate=True)).hexdigest()
            self.put(digest, {'content_hash': digest, 'content_base64': a['content_base64']})
            return {'content_hash': digest}
        if name == 'artifact_get':
            return self.get(a['content_hash'])
        raise ValueError('unknown tool')


@contextmanager
def local_meko(path):
    db = sqlite3.connect(path, check_same_thread=False)
    store = Store(db)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != '/mcp':
                return self.send_error(404)
            request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            method = request['method']
            if method == 'notifications/initialized':
                self.send_response(202)
                self.end_headers()
                return
            if method == 'initialize':
                result = {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}},
                          'serverInfo': {'name': 'local-fixture', 'version': '1.0'}}
            elif method == 'tools/call':
                p = request['params']
                try:
                    with db:
                        text = json.dumps(store.call(p['name'], p['arguments']))
                    result = {'content': [{'type': 'text', 'text': text}], 'structuredContent': {'result': text}}
                except (ValueError, KeyError) as exc:
                    result = {'isError': True, 'content': [{'type': 'text', 'text': str(exc)}]}
            else:
                return self.send_error(400)
            body = json.dumps({'jsonrpc': '2.0', 'id': request['id'], 'result': result}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.05,))
        thread.start()
        try:
            yield Meko(f'http://127.0.0.1:{server.server_port}/mcp', 'lantern')
        finally:
            server.shutdown()
            thread.join()
            db.close()
