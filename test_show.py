import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from meko import MekoError, event_reply
from handoff import handoff
from show import Show
from standin import local_meko


class Theatre(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(local_meko(':memory:'))
        self.show = Show(self.client, 'matinee')

    def test_exact_scope_and_supersession(self):
        self.show.close('NL', '18:00', '21:00')
        tickets = self.show.state()['tickets']
        self.assertEqual([t['guest'] for t in tickets if t['status'] == 'Recall'], ['Nila', 'Dev', 'Ari'])
        self.assertEqual([e['route'] for e in tickets[3]['history']], ['NL', 'WR'])
        self.assertIn('later booking', tickets[3]['explanation'])
        with self.assertRaises(ValueError):
            self.show.reroute('02', tickets[1]['message'])
        with self.assertRaises(ValueError):
            self.show.close('ES', '17:00', '22:00')
        self.assertIsNone(Show(self.client, 'other').state()['incident'])

    def test_resume_after_socket_and_storage_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'house.sqlite'
            with local_meko(path) as client:
                show = Show(client, 'one')
                show.close('NL', '18:00', '21:00')
                parent = show.state()['tickets'][0]['message']
                show.reroute('01', parent)
            with local_meko(path) as client:
                show = Show(client, 'one')
                with self.assertRaises(ValueError):
                    show.reroute('01', parent)
                show.late_booking('NL', '19:30', 'Pia', 12)
                report, digest = show.report()
                state = json.loads(report)
                self.assertEqual(state['tickets'][0]['parent'], parent)
                self.assertEqual(state['tickets'][-1]['route'], 'WR')
                self.assertEqual(state['tickets'][-1]['memory'], state['incident']['memory'])
                self.assertEqual([t['id'] for t in state['tickets'] if t['status']=='Recall'], ['05', '08'])
                self.assertEqual(show.report()[1], digest)

    def test_invalid_times_and_other_access_class(self):
        for start, end in [('18:00','18:00'), ('19:00','17:00'), ('00:00','24:00')]:
            with self.assertRaises(ValueError):
                self.show.close('NS', start, end)
        self.show.close('NS', '17:00', '20:00')
        t = self.show.state()['tickets'][1]
        self.show.reroute(t['id'], t['message'])
        self.assertEqual(self.show.state()['tickets'][1]['route'], 'ES')
        self.show.late_booking('NS', '20:00', 'Rio', 12)
        self.assertEqual(self.show.state()['tickets'][-1]['route'], 'NS')
        with self.assertRaises(ValueError):
            self.show.late_booking('NS', '18:15', 'Tao', 12)
        self.show.late_booking('NS', '18:15', 'Tao', 13)
        self.assertEqual([(t['guest'], t['route']) for t in self.show.state()['tickets'][-2:]],
                         [('Rio', 'NS'), ('Tao', 'ES')])

    def test_handoff_is_scoped_and_cannot_approve_a_ticket(self):
        self.show.close('NL', '18:00', '21:00')
        scout = json.loads(Path(__file__).with_name('scout-answer.json').read_text())
        desk = json.loads(Path(__file__).with_name('desk-answer.json').read_text())
        self.assertEqual(handoff(self.show, '01'), scout['prompt'])
        self.assertEqual(handoff(self.show, '01', scout), desk['prompt'])
        with self.assertRaises(ValueError):
            handoff(self.show, '01', dict(desk, answer=desk['answer'].replace('WR', 'NS')))
        handoff(self.show, '01', desk)
        ticket = self.show.state()['tickets'][0]
        self.assertEqual(ticket['status'], 'Recall')
        self.assertEqual(ticket['handoff']['memory'], ticket['handoff']['scout']['memory'])
        self.show.reroute('01', ticket['message'])
        revised = self.show.state()['tickets'][0]
        self.assertEqual(revised['draft'], json.loads(desk['answer'])['note'])
        self.assertEqual(revised['advice'], ticket['handoff']['message'])

    def test_loopback_never_uses_an_environment_proxy(self):
        with patch.dict(os.environ, {'HTTP_PROXY': 'http://127.0.0.1:1'}, clear=True):
            with local_meko(':memory:') as client:
                self.assertEqual(Show(client, 'offline').state()['tickets'][0]['guest'], 'Nila')

    def test_expired_session_reconnects_only_on_the_next_request(self):
        client = self.client
        client.headers['Mcp-Session-Id'] = 'expired'
        with patch.object(client, 'open', side_effect=HTTPError(client.endpoint, 404, 'Expired', {}, None)) as send:
            with self.assertRaisesRegex(MekoError, 'expired'):
                self.show.manager.tool('memory_add', text='Do not replay this write')
            self.assertEqual(send.call_count, 1)
        with patch.object(client, 'open', wraps=client.open) as send:
            self.assertEqual(self.show.booking.read()[0]['guest'], 'Nila')
            requests = [call.args[0] for call in send.call_args_list]
            self.assertEqual([json.loads(req.data)['method'] for req in requests],
                             ['initialize', 'notifications/initialized', 'tools/call'])
            self.assertFalse(any(req.has_header('Mcp-session-id') for req in requests))

    def test_stale_reader_cannot_lose_confirmed_closure(self):
        self.show.close('NL', '18:00', '21:00')
        self.show.manager._read_pages = lambda: []
        with self.assertRaisesRegex(MekoError, 'not visible'):
            self.show.state()

    def test_wrong_owner_and_unknown_memory_fail_closed(self):
        with self.assertRaises(MekoError):
            self.client.call('conversation_get', 'wrong', conversation_id=self.show.desk.id,
                             include_messages=True, limit=50, offset=0)
        self.show.manager.tool('conversation_add_message', input='{}', output='{"memory":"missing","kind":"outage"}',
                               seed='orphan', metadata='{}', reasoning='No evidence')
        with self.assertRaises(MekoError):
            self.show.state()

    def test_event_stream_ignores_unrelated_notifications(self):
        data = b': ping\n\ndata: {"method":"note"}\n\nevent: message\ndata: {"id":"a","result":42}\n\n'
        self.assertEqual(event_reply(io.BytesIO(data), 'a')['result'], 42)
