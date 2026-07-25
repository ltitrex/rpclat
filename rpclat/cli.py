'''Command line entry point for rpclat.'''

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .probe import DEFAULT_TIMEOUT, parse_endpoints, probe_all


def build_parser():
    parser = argparse.ArgumentParser(
        prog='rpclat',
        description='Measure JSON-RPC latency and block freshness.',
    )
    parser.add_argument(
        'endpoints',
        type=Path,
        help='file with name url or name=url lines',
    )
    parser.add_argument(
        '--samples',
        type=int,
        default=5,
        help='requests per endpoint (default: 5)',
    )
    parser.add_argument(
        '--timeout',
        type=float,
        default=DEFAULT_TIMEOUT,
        help='seconds per request (default: 4.0)',
    )
    parser.add_argument(
        '--db',
        type=Path,
        help='optional SQLite file for probe history',
    )
    return parser


def format_table(results):
    lines = [
        '{:20} {:>9} {:>9} {:>12} {:>5} {:>6}'.format(
            'endpoint', 'p50 ms', 'p95 ms', 'block', 'lag', 'errors'
        )
    ]
    for result in results:
        p50 = '-' if result['p50_ms'] is None else '{:.1f}'.format(result['p50_ms'])
        p95 = '-' if result['p95_ms'] is None else '{:.1f}'.format(result['p95_ms'])
        block = '-' if result['best_block'] is None else str(result['best_block'])
        lag = '-' if result['freshness'] is None else str(result['freshness'])
        name = result['name'][:20]
        lines.append(
            '{:20} {:>9} {:>9} {:>12} {:>5} {:>6}'.format(
                name, p50, p95, block, lag, len(result['errors'])
            )
        )
    return chr(10).join(lines)


def save_results(db_path, results, samples, timeout):
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS probes (
                ran_at TEXT NOT NULL,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                samples INTEGER NOT NULL,
                timeout REAL NOT NULL,
                p50_ms REAL,
                p95_ms REAL,
                best_block INTEGER,
                freshness INTEGER,
                errors TEXT NOT NULL
            )
            '''
        )
        ran_at = datetime.now(timezone.utc).isoformat()
        for result in results:
            conn.execute(
                '''
                INSERT INTO probes (
                    ran_at, name, url, samples, timeout,
                    p50_ms, p95_ms, best_block, freshness, errors
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    ran_at,
                    result['name'],
                    result['url'],
                    samples,
                    timeout,
                    result['p50_ms'],
                    result['p95_ms'],
                    result['best_block'],
                    result['freshness'],
                    json.dumps(result['errors']),
                ),
            )
        conn.commit()


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.samples < 1:
        parser.error('--samples must be at least 1')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    try:
        endpoints = parse_endpoints(args.endpoints.read_text(encoding='utf-8'))
    except OSError as exc:
        print(f'cannot read {args.endpoints}: {exc}')
        return 2
    except ValueError as exc:
        print(f'invalid endpoints file: {exc}')
        return 2
    results = probe_all(endpoints, samples=args.samples, timeout=args.timeout)
    print(format_table(results))
    for result in results:
        label = result['name']
        for error in result['errors']:
            print(f'{label}: {error}')
    if args.db:
        try:
            save_results(args.db, results, args.samples, args.timeout)
        except sqlite3.Error as exc:
            print(f'cannot write {args.db}: {exc}')
            return 2
    return 0 if any(result['blocks'] for result in results) else 1
