'''Probe JSON-RPC endpoints for latency and block height.'''

import json
import statistics
import time
import urllib.request

DEFAULT_TIMEOUT = 4.0


class ProbeError(Exception):
    '''Raised when an endpoint response cannot be used.'''


def parse_endpoints(text):
    '''Parse endpoint lines from name/url text.'''
    endpoints = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if '=' in line:
            name, url = line.split('=', 1)
        else:
            parts = line.split(None, 1)
            if len(parts) != 2:
                raise ValueError(f'line {line_no}: expected name url or name=url')
            name, url = parts
        name = name.strip()
        url = url.strip()
        if not name or not url.startswith(('http://', 'https://')):
            raise ValueError(f'line {line_no}: invalid endpoint')
        endpoints.append({'name': name, 'url': url})
    if not endpoints:
        raise ValueError('no endpoints found')
    return endpoints


def default_transport(url, body, timeout):
    '''Send one JSON-RPC request using urllib.'''
    request = urllib.request.Request(
        url,
        data=body,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def call_endpoint(url, timeout=DEFAULT_TIMEOUT, transport=None, request_id=1):
    '''Call eth_blockNumber and return latency in ms plus block height.'''
    transport = transport or default_transport
    payload = json.dumps(
        {
            'jsonrpc': '2.0',
            'id': request_id,
            'method': 'eth_blockNumber',
            'params': [],
        }
    ).encode('utf-8')
    started = time.perf_counter()
    raw = transport(url, payload, timeout)
    latency_ms = (time.perf_counter() - started) * 1000.0
    try:
        text = raw.decode('utf-8') if isinstance(raw, bytes) else raw
        data = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProbeError('invalid JSON response') from exc
    if 'error' in data:
        error = data['error']
        raise ProbeError(f'rpc error: {error}')
    result = data.get('result')
    if not isinstance(result, str):
        raise ProbeError('missing hex block result')
    try:
        block = int(result, 16)
    except ValueError as exc:
        raise ProbeError('block result is not hex') from exc
    return latency_ms, block


def percentile(values, ratio):
    '''Return a simple nearest-rank percentile.'''
    if not values:
        return None
    ordered = sorted(values)
    index = int(round((len(ordered) - 1) * ratio))
    index = max(0, min(index, len(ordered) - 1))
    return ordered[index]


def sample_endpoint(endpoint, samples=5, timeout=DEFAULT_TIMEOUT, transport=None):
    '''Collect samples from one endpoint and compute summary fields.'''
    latencies = []
    blocks = []
    errors = []
    for request_id in range(1, samples + 1):
        try:
            latency_ms, block = call_endpoint(
                endpoint['url'], timeout, transport, request_id
            )
            latencies.append(latency_ms)
            blocks.append(block)
        except Exception as exc:
            errors.append(f'{type(exc).__name__}: {exc}')
    result = {
        'name': endpoint['name'],
        'url': endpoint['url'],
        'latencies': latencies,
        'blocks': blocks,
        'errors': errors,
    }
    result['p50_ms'] = statistics.median(latencies) if latencies else None
    result['p95_ms'] = percentile(latencies, 0.95)
    result['best_block'] = max(blocks) if blocks else None
    return result


def probe_all(endpoints, samples=5, timeout=DEFAULT_TIMEOUT, transport=None):
    '''Sample every endpoint and annotate block freshness.'''
    results = [
        sample_endpoint(endpoint, samples, timeout, transport)
        for endpoint in endpoints
    ]
    best = max(
        (result['best_block'] for result in results if result['best_block'] is not None),
        default=None,
    )
    for result in results:
        block = result['best_block']
        result['freshness'] = None if block is None or best is None else best - block
    return results
