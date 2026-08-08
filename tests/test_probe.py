import json
import unittest

from rpclat.probe import (
    ProbeError,
    call_endpoint,
    parse_endpoints,
    percentile,
    probe_all,
    sample_endpoint,
)


def rpc_response(result=None, error=None):
    payload = {'jsonrpc': '2.0', 'id': 1}
    if error is not None:
        payload['error'] = error
    else:
        payload['result'] = result
    return json.dumps(payload).encode('utf-8')


def static_transport(value):
    def transport(url, body, timeout):
        return value
    return transport


class ParseEndpointsTest(unittest.TestCase):
    def test_space_and_equals_forms(self):
        text = '''
        # local nodes
        main http://127.0.0.1:8545
        backup=http://127.0.0.1:8546
        '''
        endpoints = parse_endpoints(text)
        self.assertEqual([item['name'] for item in endpoints], ['main', 'backup'])
        self.assertEqual(endpoints[1]['url'], 'http://127.0.0.1:8546')

    def test_empty_file_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_endpoints('# only comments' + chr(10))


class CallEndpointTest(unittest.TestCase):
    def test_reads_hex_block(self):
        body = rpc_response('0x2a')
        latency, block = call_endpoint(
            'http://127.0.0.1:8545',
            transport=static_transport(body),
        )
        self.assertGreaterEqual(latency, 0)
        self.assertEqual(block, 42)

    def test_rpc_error_is_reported(self):
        body = rpc_response(error={'code': -32000, 'message': 'busy'})
        with self.assertRaises(ProbeError):
            call_endpoint('http://127.0.0.1:8545', transport=static_transport(body))


class SummaryTest(unittest.TestCase):
    def test_percentile_handles_empty_and_values(self):
        self.assertIsNone(percentile([], 0.5))
        self.assertEqual(percentile([10, 20, 30], 0.5), 20)

    def test_sample_endpoint_collects_blocks(self):
        body = rpc_response('0x10')
        result = sample_endpoint(
            {'name': 'local', 'url': 'http://127.0.0.1:8545'},
            samples=3,
            transport=static_transport(body),
        )
        self.assertEqual(result['best_block'], 16)
        self.assertEqual(len(result['latencies']), 3)
        self.assertEqual(result['errors'], [])

    def test_probe_all_marks_freshness(self):
        endpoints = [
            {'name': 'old', 'url': 'http://127.0.0.1:8545'},
            {'name': 'new', 'url': 'http://127.0.0.1:8546'},
        ]
        responses = iter([
            rpc_response('0x10'),
            rpc_response('0x12'),
        ])
        def transport(url, body, timeout):
            return next(responses)
        results = probe_all(endpoints, samples=1, transport=transport)
        self.assertEqual(results[0]['freshness'], 2)
        self.assertEqual(results[1]['freshness'], 0)
