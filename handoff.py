"""Pass one booking between two independent model sessions through a Meko memory."""
import argparse
import json
import os
from pathlib import Path

from app import connection, show_argument
from meko import MekoError
from show import Show, Thread, encode


def handoff(show, key, response=None, *, fresh=False):
    state = show.state()
    ticket = next((t for t in state['tickets'] if t['id'] == key), None)
    if not ticket:
        raise ValueError('Choose a ticket ID from the current guest list.')
    if not state['incident']:
        raise ValueError(f'Run python3 app.py --show {show.name} and confirm the closure before the handoff.')
    if ticket['status'] != 'Recall' or ticket.get('handoff'):
        raise ValueError('This ticket needs no further handoff. Start a new show and confirm '
                         'the closure before revising the ticket.')
    first = Thread(show.booking.client, show.name, 'route-scout')
    saved = [e for e in first.read() if e['parent'] == ticket['message']]
    route = ticket['route']
    target = show.routes[route]['backup']
    if not saved:
        routes, source = show.sheet(first)
        prompt = ('You are the route scout. Read the guest request and the venue sheet. '
                  'Identify the correct fallback if the assigned entrance closes. '
                  'Return JSON only with keys route (backup code), stepFree (boolean), '
                  'note (one sentence naming the replacement and access requirement, max 90 chars).\n'
                  + encode(dict(request=ticket['input'], assigned=route, routes=routes)))
        if response is None:
            return prompt
        answer = validate(response, prompt, target, ticket['stepFree'])
        text = encode(answer)
        memory = first.tool('memory_add', text=text)['results'][0]['id']
        decision = dict(kind='scout', parent=ticket['message'], source=source, memory=memory,
                        answer=answer, model=response['model'], usage=response['usage'])
        record(first, prompt, decision, fresh)
        return handoff(show, key)

    scout, = saved
    memory = show.desk.tool('memory_get_by_id', memory_id=scout['memory'])
    advice = json.loads(memory['memory'])
    if advice != scout['answer']:
        raise ValueError('The scout memory no longer matches its source.')
    closure = state['incident']
    prompt = ('You are the access desk. The guest is arriving during a confirmed closure. '
              'Use only the other agent’s stored fallback. Return JSON only with keys route '
              '(replacement code), stepFree (boolean), note (a guest-facing draft, max 100 chars, '
              'address them by name and mention the closed route, arrival time and replacement).\n'
              + encode(dict(guest=ticket['guest'], arrival=ticket['time'],
                            closed=show.routes[closure['route']]['label'], memory=advice)))
    if response is None:
        return prompt
    if response['model'] == scout['model']:
        raise ValueError('Use a different model for the second opinion.')
    answer = validate(response, prompt, target, ticket['stepFree'])
    decision = dict(kind='advice', parent=ticket['message'], scout=scout, memory=scout['memory'],
                    closure=closure['memory'], answer=answer, model=response['model'], usage=response['usage'])
    record(show.desk, prompt, decision, fresh)
    return None


def validate(response, prompt, target, step_free):
    if response['prompt'] != prompt:
        raise ValueError('Model answer belongs to another prompt.')
    answer = json.loads(response['answer'])
    if (set(answer) != {'route', 'stepFree', 'note'} or answer['route'] != target or
            answer['stepFree'] is not step_free or not isinstance(answer['note'], str) or
            not 1 <= len(answer['note']) <= 140):
        raise ValueError('Draft does not meet the approved venue rules.')
    return answer


def record(thread, prompt, decision, fresh):
    decision['inference'] = 'fresh' if fresh else 'recorded replay'
    result = thread.record(decision['kind'] + ':' + decision['parent'], prompt, decision, decision['answer']['note'])
    if fresh:
        track(thread, result['message_id'], decision)


def track(thread, message, decision):
    usage = decision['usage']
    thread.tool('track_token_usage', message_id=message, name='LLM Response',
                model=decision['model'], input_tokens=usage['input'] + usage['cacheRead'],
                output_tokens=usage['output'], total_tokens=usage['total'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    show_argument(parser)
    parser.add_argument('--answer', type=Path)
    parser.add_argument('--fresh', action='store_true', help='Report a new model call to Meko, never a replay')
    parser.add_argument('--ticket', default='01')
    args = parser.parse_args()
    try:
        response = json.loads(args.answer.read_text()) if args.answer else None
        with connection(os.getenv('MEKO_CONFIG')) as client:
            result = handoff(Show(client, args.show), args.ticket, response, fresh=args.fresh)
            print(json.dumps({'prompt': result}, ensure_ascii=False))
    except (MekoError, ValueError, OSError) as exc:
        parser.exit(1, f'Handoff: {exc}\n')
