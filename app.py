"""Run one private performance per process. Never serves on a public interface."""
import argparse
import json
import os
import re
import sys
import uuid
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from meko import Meko, MekoError
from show import HERE, Show
from standin import local_meko


def show_name(value):
    if not re.fullmatch('[A-Za-z0-9_-]{1,48}', value):
        raise argparse.ArgumentTypeError('Use a short show name with letters, numbers, dash or underscore.')
    return value


def show_argument(parser):
    parser.add_argument('--show', type=show_name, default=os.getenv('HOUSE_SHOW') or 'friday',
                        help='Performance name (default: HOUSE_SHOW or friday)')


def connection(config):
    if not config:
        print('Using the local Meko stand-in. No key is needed.', file=sys.stderr)
        return local_meko('lantern.sqlite')
    try:
        settings = json.loads(Path(config).read_text())
        pack = str(uuid.UUID(str(settings['datapack'])))
        key = settings['key']
        if not isinstance(key, str) or not key.strip():
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit('Cannot load Meko Cloud credentials. Check MEKO_CONFIG or run '
                         'unset MEKO_CONFIG to use the local stand-in without a key.') from exc
    return nullcontext(Meko('https://mcp.mekodata.ai/mcp', pack, key))


def handler(show, mode):
    class Page(BaseHTTPRequestHandler):
        # Keep mutations serialized but release speculative browser connections.
        timeout = 2

        def send(self, value, content_type='application/json', status=200, filename=None):
            if not isinstance(value, bytes):
                value = json.dumps(value).encode()
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            if filename:
                self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(value)

        def do_GET(self):
            if self.path in ('/', '/style.css', '/desk.js'):
                file, mime = {'/': ('index.html', 'text/html'), '/style.css': ('style.css', 'text/css'),
                              '/desk.js': ('desk.js', 'text/javascript')}[self.path]
                self.send((HERE / file).read_bytes(), mime + '; charset=utf-8')
            elif self.path == '/show':
                self.action('read', {})
            else:
                self.send_error(404)

        def do_POST(self):
            if (self.headers.get('Content-Type') != 'application/json' or
                    self.headers.get('X-House') != 'desk' or
                    self.headers.get('Sec-Fetch-Site', 'same-origin') != 'same-origin'):
                return self.send_error(403)
            size = int(self.headers.get('Content-Length', 0))
            if size <= 0 or size > 2048:
                return self.send_error(400)
            try:
                data = json.loads(self.rfile.read(size))
            except ValueError:
                return self.send_error(400)
            self.action(self.path, data)

        def action(self, path, data):
            try:
                if path == '/closure':
                    show.close(data['route'], data['start'], data['end'])
                elif path == '/repair':
                    show.reroute(data['id'], data['parent'])
                elif path == '/late':
                    show.late_booking(data['route'], data['time'], data['guest'], data['count'])
                elif path == '/audit':
                    raw, digest = show.report()
                    return self.send(raw, filename=f'lantern-{digest[:12]}.json')
                elif path != 'read':
                    return self.send_error(404)
                self.send(dict(show.state(), mode=mode))
            except (ValueError, MekoError) as exc:
                self.send({'error': str(exc)}, status=409)
            except (KeyError, TypeError, OSError):
                self.send({'error': 'Could not verify the request or Meko response. Reload the show.'}, status=502)

    return Page


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    show_argument(parser)
    parser.add_argument('--port', default=8431, type=int)
    args = parser.parse_args()
    config = os.getenv('MEKO_CONFIG')
    with connection(config) as client:
        try:
            theatre = Show(client, args.show)
        except (MekoError, OSError) as exc:
            parser.exit(1, f'Cannot open the show: {exc}\n')
        mode = 'Meko Cloud' if config else 'Local Meko stand-in'
        with HTTPServer(('127.0.0.1', args.port), handler(theatre, mode)) as server:
            print(f'{mode}: http://127.0.0.1:{server.server_port}', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
