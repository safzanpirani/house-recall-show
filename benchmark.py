"""Generate paired prompts via the MCP client, or score captured model responses."""
import json
import os
import sys
from pathlib import Path

from app import connection
from show import Show, encode

# Independent manual labels, before looking at model output.
CASES = [
    ('NL', '18:00', '21:00', ['01', '05', '08']),
    ('NL', '17:00', '21:16', ['01', '03', '05', '06', '08']),
    ('WR', '19:00', '21:15', ['04', '07']),
    ('NS', '17:50', '19:00', ['11']),
    ('ES', '18:16', '19:15', []),
]


def prompts():
    with connection(os.getenv('MEKO_CONFIG')) as client:
        show = Show(client, os.getenv('HOUSE_SHOW', 'benchmark'))
        turns = sorted(show.booking.read(), key=lambda e: e['seq'])
        if any(t['kind'] != 'booking' for t in turns) or show.manager.read():
            raise ValueError('Choose a show with only the original booking decisions.')
        # Forward the actual old and new decisions without transport IDs or model telemetry.
        full = [{k: t[k] for k in ('id','guest','time','route','rev','stepFree','input','why')} for t in turns]
        latest = [{k: t[k] for k in ('id','time','route')} for t in show.state()['tickets']]
        result = []
        for i, (route, start, end, _) in enumerate(CASES):
            question = (f'Lantern access desk. {route} is closed from {start} inclusive to {end} exclusive. '
                        'Which bookings require a different route? Use only the last revision per ID. '
                        'Match the exact route code and arrival time. Return only a sorted JSON array of '
                        'two-digit booking ID strings, or [] if none. Booking records in order:\n')
            arms = [('history', full), ('shared', latest)]
            for arm, records in arms[::(-1 if i % 2 else 1)]:
                result.append(dict(case=i+1, arm=arm, prompt=question+encode(records)))
        return result


def score(rows):
    pairs = {(r['case'], r['arm']) for r in rows}
    if len(rows) != 10 or pairs != {(i, a) for i in range(1,6) for a in ('history','shared')}:
        raise ValueError('Expected five complete pairs')
    for arm in ['history', 'shared']:
        correct = total = inputs = outputs = 0
        for row in rows:
            if row['arm'] != arm:
                continue
            case = row['case']
            usage = row['usage']
            inputs += usage['input'] + usage['cacheRead']
            outputs += usage['output']
            total += usage['total']
            try:
                passed = json.loads(row['answer']) == CASES[case-1][-1]
            except ValueError:
                passed = False
            correct += passed
            print(arm, case, row['answer'], usage['total'], 'exact' if passed else 'miss')
        print(f'{arm}: {correct}/5 exact, input {inputs}, output {outputs}, total {total}')


if __name__ == '__main__':
    if len(sys.argv) == 1:
        print(json.dumps(prompts(), indent=2))
    else:
        score(json.loads(Path(sys.argv[1]).read_text()))
