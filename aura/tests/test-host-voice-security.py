#!/usr/bin/env python3
"""HTTP regression tests for local host actions and Python wake integration."""
import http.client
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

# Never initialise or seed the user's actual database during a test.
TEST_DATA = tempfile.TemporaryDirectory(prefix='aura-host-security-')
os.environ['AURA_DATA_DIR'] = TEST_DATA.name
os.environ['AURA_DB_PATH'] = os.path.join(TEST_DATA.name, 'test.db')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bridge
import serve


class HostVoiceSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_actions, cls.old_bridge = serve.ALLOW_ACTIONS, serve.bridge
        serve.ALLOW_ACTIONS, serve.bridge = True, bridge
        cls.server = serve.ThreadedHTTPServer(('0.0.0.0', 0), serve.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        serve.ALLOW_ACTIONS, serve.bridge = cls.old_actions, cls.old_bridge

    def setUp(self):
        self.server._last_wake_ts = 0.0
        while not serve._VOICE_EVENT_QUEUE.empty():
            serve._VOICE_EVENT_QUEUE.get_nowait()

    def request(self, method, path, body=None, headers=None, address='127.0.0.1'):
        conn = http.client.HTTPConnection(address, self.port, timeout=3)
        try:
            payload = json.dumps(body) if body is not None else None
            conn.request(method, path, body=payload, headers=headers or {})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_local_token_action_and_pairing(self):
        code, obj = self.request('GET', '/api/token')
        self.assertEqual(code, 200)
        headers = {'X-AURA-Token': obj['token']}
        code, action = self.request('POST', '/api/action', {'action': 'get_policy'}, headers)
        self.assertEqual(code, 200)
        self.assertTrue(action['ok'])
        code, pairing = self.request('POST', '/api/devices/pair-start', {}, headers)
        self.assertEqual(code, 200)
        code, device = self.request('POST', '/api/device/pair', {
            'code': pairing['code'], 'name': 'Test phone', 'platform': 'android',
            'capabilities': ['open_url'],
        })
        self.assertEqual(code, 200)
        self.assertTrue(device['token'])
        serve.devices.reset()

    def test_rebinding_host_cannot_get_tokens(self):
        for path in ('/api/token', '/api/voice/token', '/api/db/token'):
            self.assertEqual(self.request('GET', path, headers={'Host': 'attacker.example'})[0], 403)

    def test_voice_token_contract_and_validation(self):
        self.assertEqual(self.request('POST', '/api/voice/wake', {'phrase': 'Nova'})[0], 401)
        self.assertEqual(self.request('GET', '/api/voice/events')[0], 401)
        code, obj = self.request('GET', '/api/voice/token')
        self.assertEqual(code, 200)
        headers = {'X-AURA-Voice-Token': obj['token']}
        self.assertEqual(self.request('POST', '/api/voice/wake', {'score': 'bad'}, headers)[0], 400)
        self.assertEqual(self.request('POST', '/api/voice/wake', ['bad'], headers)[0], 400)
        code, _ = self.request('POST', '/api/voice/wake', {
            'phrase': 'Hey Nova', 'score': 0.9, 'command': 'status',
        }, headers)
        self.assertEqual(code, 200)
        code, result = self.request('GET', '/api/voice/events', headers=headers)
        self.assertEqual(code, 200)
        self.assertEqual(result['event']['command'], 'status')
        self.assertEqual(result['event']['phrase'], 'Hey Nova')

    def test_python_service_sends_event_with_actions_disabled(self):
        # Import the service with microphone/model dependencies stubbed: this
        # exercises its real HTTP sender without opening a microphone.
        modules = {name: types.ModuleType(name) for name in
                   ('numpy', 'pyaudiowpatch', 'openwakeword', 'openwakeword.model')}
        modules['openwakeword.model'].Model = object
        with patch.dict(sys.modules, modules):
            spec = importlib.util.spec_from_file_location(
                'test_wake_service', os.path.join(serve.ROOT, 'voice', 'wake_service.py'))
            service = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(service)
        old_actions = serve.ALLOW_ACTIONS
        try:
            serve.ALLOW_ACTIONS = False
            service.send_wake_event(f'http://127.0.0.1:{self.port}/api/voice/wake',
                                    'Hey Nova', 0.9)
            code, obj = self.request('GET', '/api/voice/token')
            self.assertEqual(code, 200)
            code, obj = self.request('GET', '/api/voice/events',
                                     headers={'X-AURA-Voice-Token': obj['token']})
            self.assertEqual(code, 200)
            self.assertEqual(obj['event']['phrase'], 'Hey Nova')
        finally:
            serve.ALLOW_ACTIONS = old_actions

    def test_database_requires_local_token_for_read_write_and_delete(self):
        self.assertEqual(self.request('GET', '/api/db/vault/reveal')[0], 401)
        self.assertEqual(self.request('POST', '/api/db/vault', {'provider': 'openai', 'key': 'fake'})[0], 401)
        self.assertEqual(self.request('DELETE', '/api/db/memory/conversation')[0], 401)
        old_actions = serve.ALLOW_ACTIONS
        try:
            serve.ALLOW_ACTIONS = False
            code, obj = self.request('GET', '/api/db/token')
            self.assertEqual(code, 200)
            headers = {'X-AURA-Data-Token': obj['token']}
            self.assertEqual(self.request('POST', '/api/db/vault', {'provider': 'openai', 'key': 'fake'}, headers)[0], 200)
            code, obj = self.request('GET', '/api/db/vault/reveal', headers=headers)
            self.assertEqual(code, 200)
            self.assertEqual(obj['keys']['openai'], 'fake')
            self.assertEqual(self.request('DELETE', '/api/db/vault?provider=openai', headers=headers)[0], 200)
            self.assertEqual(self.request('GET', '/api/health')[0], 200)
        finally:
            serve.ALLOW_ACTIONS = old_actions

    def test_voice_queue_is_bounded(self):
        headers = {'X-AURA-Voice-Token': serve.VOICE_TOKEN}
        for _ in range(serve._VOICE_EVENT_QUEUE.maxsize):
            serve._VOICE_EVENT_QUEUE.put_nowait({'type': 'wake_detected'})
        self.assertEqual(self.request('POST', '/api/voice/wake', {}, headers)[0], 429)

    def test_host_auth_uses_socket_peer_not_forwarded_headers(self):
        class Fake:
            client_address = ('192.0.2.8', 1234)
            headers = {'X-AURA-Token': serve.TOKEN, 'X-AURA-Voice-Token': serve.VOICE_TOKEN,
                       'X-Forwarded-For': '127.0.0.1'}
            _local_client = serve.Handler._local_client
        self.assertFalse(serve.Handler._authed(Fake()))
        self.assertFalse(serve.Handler._voice_authed(Fake()))

    def test_real_non_loopback_peer_when_available(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(('192.0.2.1', 9))  # selects an interface; sends no packet
            local_ip = sock.getsockname()[0]
        except OSError:
            self.skipTest('No non-loopback interface available')
        finally:
            sock.close()
        if local_ip.startswith('127.'):
            self.skipTest('No non-loopback interface available')
        self.assertEqual(self.request('GET', '/api/token', address=local_ip)[0], 403)
        self.assertEqual(self.request('GET', '/api/voice/token', address=local_ip)[0], 403)
        self.assertEqual(self.request('GET', '/api/db/token', address=local_ip)[0], 403)
        self.assertEqual(self.request('GET', '/api/db/vault/reveal', headers={'X-AURA-Data-Token': serve.DATA_TOKEN}, address=local_ip)[0], 401)
        self.assertEqual(self.request('POST', '/api/action', {'action': 'get_policy'},
                                      {'X-AURA-Token': serve.TOKEN}, local_ip)[0], 401)
        self.assertEqual(self.request('POST', '/api/voice/wake', {},
                                      {'X-AURA-Voice-Token': serve.VOICE_TOKEN}, local_ip)[0], 401)


if __name__ == '__main__':
    unittest.main()
