"""Two agents and one operator share a single performance's evidence."""
import base64
import hashlib
import json
import re
from datetime import datetime, timezone
from time import perf_counter
from pathlib import Path

from meko import MekoError

HERE = Path(__file__).parent
BOOKING, MANAGER, DESK = 'box-office', 'house-manager', 'access-desk'


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def validate_window(rule, routes):
    if rule['route'] not in routes or not all(re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', rule[k])
                                              for k in ('start', 'end')) or rule['start'] >= rule['end']:
        raise ValueError('Choose a route and a closing time before reopening on the same day.')


def affected(ticket, incident):
    return (ticket['route'] == incident['route'] and
            incident['start'] <= ticket['time'] < incident['end'])


class Thread:
    def __init__(self, client, show, agent):
        self.client = client
        self.agent = agent
        self.calls = {}
        self.acknowledged = set()
        self.id = client.call('conversation_create', agent, session_id=f'house:v1:{show}:{agent}',
                              title=f'Lantern {show} / {agent}')['id']

    def tool(self, name, /, **args):
        started = perf_counter()
        result = self.client.call(name, self.agent, conversation_id=self.id, **args)
        self.calls[name] = round((perf_counter() - started) * 1000, 2)
        return result

    def read(self):
        # A cloud read immediately after an accepted write can still show the prior revision.
        # Read again only for missing acknowledged IDs. Never repeat a write.
        for _ in range(4):
            events = self._read_pages()
            ids = {event['message'] for event in events}
            if self.acknowledged <= ids:
                self.acknowledged.update(ids)
                return events
        raise MekoError('The latest turn is not visible yet. Reload before acting.')

    def _read_pages(self):
        events = []
        while True:
            page = self.tool('conversation_get', include_messages=True, limit=50, offset=len(events))
            for msg in page.get('messages', []):
                # Cloud decodes JSON turns. The local server can return the original string.
                output = msg['output']
                if isinstance(output, str):
                    output = json.loads(output)
                request = msg['input']
                events.append({**output, 'message': msg['message_id'],
                               'input': request if isinstance(request, str) else encode(request),
                               'why': msg['reasoning'], 'agent': self.agent,
                               'conversation': self.id})
            if len(page.get('messages', [])) < 50:
                return events

    def record(self, seed, request, decision, why):
        dependencies = {
            'booking': ('knowledgebase_search',), 'outage': ('memory_add',),
            'repair': ('memory_get_by_id', 'conversation_get', 'knowledgebase_search'),
            'late': ('memory_get_by_id', 'knowledgebase_search'),
            'scout': ('knowledgebase_search', 'memory_add'),
            'advice': ('memory_get_by_id', 'conversation_get'),
        }
        decision['recordedAt'] = datetime.now(timezone.utc).isoformat()
        decision['sourceReadMs'] = {k: self.calls[k] for k in dependencies[decision['kind']]}
        result = self.tool('conversation_add_message', seed=self.id + ':' + seed, input=request,
                           output=encode(decision), reasoning=why, metadata=encode({'kind': decision['kind']}))
        self.acknowledged.add(result['message_id'])
        return result


class Show:
    def __init__(self, client, name):
        self.name = name
        self.booking = Thread(client, name, BOOKING)
        self.manager = Thread(client, name, MANAGER)
        self.desk = Thread(client, name, DESK)
        self.routes, self.source = self.sheet(self.booking)
        self.open_doors()

    @staticmethod
    def sheet(thread):
        text = (HERE / 'venue.txt').read_text().strip()
        hits = thread.tool('knowledgebase_search', query='Lantern Theatre access sheet LTN-42', limit=5)
        for hit in hits['results']:
            # Pin the reviewed edition even when the index has an older, similar sheet.
            chunk = ' '.join(hit['chunk_text'].split())
            if ' '.join(text.split()) not in chunk:
                continue
            rows = re.findall(r'([A-Z]{2}) \| ([A-Za-z ]+) \| (step-free|stairs) \| ([A-Z]{2})', chunk)
            routes = {code: dict(label=label, stepFree=access == 'step-free', backup=backup)
                      for code, label, access, backup in rows}
            if len(rows) == len(routes) == 4:
                return routes, hit['document_id']
        raise MekoError('Upload venue.txt to this datapack and wait for LTN-42 to finish indexing.')

    def open_doors(self):
        saved = {event['seq']: event for event in self.booking.read() if event['kind'] == 'booking'}
        notes = json.loads((HERE / 'bookings.json').read_text())['notes']
        intake = json.loads((HERE / 'intake.json').read_text())
        self.usage = intake['usage']
        self.expected = len(notes)
        revisions = {}
        for seq, ((key, guest, time, note), choice) in enumerate(zip(notes, intake['answer'], strict=True)):
            route = self.routes[choice['route']]
            if choice['id'] != key or choice['stepFree'] != route['stepFree']:
                raise ValueError('Review the route extraction for ' + key)
            if seq not in saved:
                decision = dict(choice, kind='booking', guest=guest, time=time, seq=seq,
                                rev=revisions.get(key, 0) + 1, source=self.source,
                                model=intake['model'], inference='recorded intake')
                self.booking.record(str(seq), note, decision,
                                    f"LTN-42 lists {route['label']} as " +
                                    ('step-free.' if route['stepFree'] else 'a stair route.'))
            revisions[key] = revisions.get(key, 0) + 1

    def closure(self, reader):
        history = self.manager.read()
        if not history:
            return None
        if len(history) != 1:
            raise MekoError('Conflicting closure records. Review the show.')
        event = history[0]
        memory = reader.tool('memory_get_by_id', memory_id=event['memory'])
        if memory['memory'] != event['input']:
            raise MekoError('The approved closure changed. Review the show before replaying.')
        rule = json.loads(memory['memory'])
        validate_window(rule, self.routes)
        return {**rule, **event}

    def close(self, route, start, end):
        if self.manager.read():
            raise ValueError('This performance already has a closure. Reload its trace.')
        rule = dict(route=route, start=start, end=end, show=self.name)
        validate_window(rule, self.routes)
        text = encode(rule)
        result = self.manager.tool('memory_add', text=text)
        self.manager.record('outage', text, dict(kind='outage', memory=result['results'][0]['id']),
                            'Mira confirmed a temporary closure for this performance.')

    def state(self):
        incident = self.closure(self.desk)
        entries = sorted(self.booking.read(), key=lambda e: e['seq'])
        if (len(entries) < self.expected or
                any(event['seq'] != index for index, event in enumerate(entries))):
            raise MekoError('Incomplete booking trace. Reopen this performance.')
        desk = self.desk.read()
        advice = {e['parent']: e for e in desk if e['kind'] == 'advice'}
        repairs = [e for e in desk if e['kind'] == 'repair']
        history = {}
        for event in entries + sorted(repairs, key=lambda e: e['rev']):
            chain = history.setdefault(event['id'], [])
            if event['rev'] != len(chain) + 1 or (event['kind'] == 'repair' and
                                                  (not chain or event['parent'] != chain[-1]['message'])):
                raise MekoError('Incomplete ticket history. Reload before acting.')
            chain.append(event)
        tickets = []
        for chain in history.values():
            ticket = chain[-1]
            if incident and affected(ticket, incident):
                status = 'Recall'
                why = 'The current route uses the closed entrance during the outage.'
            elif ticket['kind'] == 'repair':
                status, why = 'Revised', ticket['why']
            elif ticket['kind'] == 'late':
                status, why = 'Checked', ticket['why']
            elif incident and ticket['route'] == incident['route']:
                status, why = 'Keep', 'Arrival falls outside the closure window.'
            elif incident and any(affected(old, incident) for old in chain[:-1]):
                status, why = 'Keep', 'A later booking already replaced the affected route.'
            elif incident:
                status, why = 'Keep', 'This route does not use the closed entrance.'
            else:
                status, why = 'Booked', ticket['why']
            handoff = advice.get(ticket.get('parent', ticket['message']))
            if handoff and (not incident or handoff['closure'] != incident['memory']):
                raise MekoError('The handoff belongs to another notice.')
            tickets.append(dict(ticket, status=status, explanation=why, history=chain, handoff=handoff))
        return dict(name=self.name, routes=self.routes, incident=incident, tickets=tickets,
                    intake=self.usage)

    def reroute(self, key, parent):
        state = self.state()
        ticket = next((t for t in state['tickets'] if t['id'] == key), None)
        if not ticket or ticket['message'] != parent or ticket['status'] != 'Recall':
            raise ValueError('That ticket changed. Reload its trace.')
        routes, source = self.sheet(self.desk)
        old = routes[ticket['route']]
        target = old['backup']
        if routes[target]['stepFree'] != ticket['stepFree'] or target == ticket['route']:
            raise MekoError('No matching route. Ask the house manager.')
        decision = {field: ticket[field] for field in ('id', 'guest', 'time', 'stepFree')}
        decision.update(kind='repair', rev=ticket['rev'] + 1, route=target, parent=parent,
                        memory=state['incident']['memory'], source=source)
        if ticket['handoff']:
            advice = ticket['handoff']
            if advice['answer']['route'] != target or advice['answer']['stepFree'] != ticket['stepFree']:
                raise MekoError('The handoff disagrees with the venue sheet.')
            decision.update(advice=advice['message'], draft=advice['answer']['note'])
        self.desk.record(parent, f"Check {ticket['guest']}'s {ticket['time']} arrival.", decision,
                         f"{old['label']} is closed. LTN-42 names {routes[target]['label']} "
                         'as the replacement with the same access.')

    def late_booking(self, route, time, guest, count):
        incident = self.closure(self.booking)
        if not incident or route not in self.routes or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', time):
            raise ValueError('A late booking needs an active notice, route and valid arrival time.')
        guest = guest.strip()
        if not guest or len(guest) > 18:
            raise ValueError('Use a fictional name up to 18 characters.')
        entries = self.booking.read()
        keys = {e['id'] for e in entries}
        if count != len(keys):
            raise ValueError('The guest list changed. Reload before booking.')
        key = str(max(map(int, keys)) + 1)
        blocked = affected(dict(route=route, time=time), incident)
        chosen = self.routes[route]['backup'] if blocked else route
        decision = dict(kind='late', guest=guest, id=key, time=time, seq=len(entries), rev=1, route=chosen,
                        memory=incident['memory'], stepFree=self.routes[route]['stepFree'], source=self.source)
        label = self.routes[route]['label']
        self.booking.record('late:' + key, f'{guest} requested {label} at {time}.', decision,
                            f'{label} is closed at {time}. Use the LTN-42 replacement.' if blocked
                            else 'The requested route is available at arrival.')

    def report(self):
        raw = json.dumps(self.state(), indent=2, ensure_ascii=False).encode()
        result = self.desk.tool('artifact_put', filename='lantern-audit.json', content_type='application/json',
                                content_base64=base64.b64encode(raw).decode())
        digest = result['content_hash']
        saved = self.desk.tool('artifact_get', content_hash=digest)
        if hashlib.sha256(raw).hexdigest() != digest or base64.b64decode(saved['content_base64']) != raw:
            raise MekoError('Audit readback did not match. No report exported.')
        return raw, digest
