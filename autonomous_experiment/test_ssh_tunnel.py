"""SSH fallback trust boundary and assigned-URL parsing, with no network access."""
import json
import unittest

from ssh_tunnel import HOST_KEY, SshTunnel, verified_host_key


class SshTunnelTests(unittest.TestCase):
    def test_only_official_host_key_is_trusted(self):
        self.assertEqual(verified_host_key(HOST_KEY).strip(), HOST_KEY)
        for value in ('', HOST_KEY.replace('localhost.run', 'other.example'),
                      HOST_KEY.replace('ssh-ed25519', 'ssh-rsa'),
                      'localhost.run ssh-ed25519 AAAA'):
            with self.assertRaises(RuntimeError):
                verified_host_key(value)

    def test_banner_and_provider_admin_are_never_selected_as_participant_url(self):
        tunnel = object.__new__(SshTunnel)
        self.assertIsNone(tunnel.origin_from_line('Manage domains at https://admin.localhost.run/'))
        self.assertIsNone(tunnel.origin_from_line('https://example.app.lhr.life'))
        event = {'type': 'run.localhost.tunnel.registered',
                 'data': {'address': 'example.app.lhr.life', 'message': 'https://admin.localhost.run/'}}
        self.assertEqual(tunnel.origin_from_line(json.dumps(event)), 'https://example.app.lhr.life')
        for address in ('admin.localhost.run', 'example.app.lhr.life.evil.example',
                        'example.app.lhr.life/path', 'https://example.app.lhr.life', None):
            event['data']['address'] = address
            self.assertIsNone(tunnel.origin_from_line(json.dumps(event)))


if __name__ == '__main__':
    unittest.main()
