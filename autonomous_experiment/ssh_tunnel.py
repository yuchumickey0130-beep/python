"""Account-free fallback through localhost.run, with a pinned public host key."""
import base64
import hashlib
import json
import os
import re
import shutil
from urllib.parse import urlsplit

from remote import TOOLS, Tunnel

# Fingerprint published at https://localhost.run/docs/security (checked 2026-12-04).
# Public key retrieved with ssh-keyscan and matched against that fingerprint.
HOST_KEY_SHA256 = 'pG6qrBxubYfWa1Zadu/V0NUgjEDiBds/7e2xzte/QNM'
HOST_KEY = 'localhost.run ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILVqOuSMnyeGDVO1lG6EaG5In/dXABCchhmHKkuRU2s9'


def verified_host_key(output):
    for line in output.splitlines():
        fields = line.split()
        if len(fields) != 3 or fields[:2] != ['localhost.run', 'ssh-ed25519']:
            continue
        try:
            raw = base64.b64decode(fields[2], validate=True)
        except ValueError:
            continue
        digest = base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip('=')
        if digest == HOST_KEY_SHA256:
            return line + '\n'
    raise RuntimeError('localhost.runのSSHホスト鍵が公式の指紋と一致しません。接続を中止しました。')


def ssh_command(target):
    parsed = urlsplit(target)
    if parsed.scheme != 'http' or parsed.hostname != '127.0.0.1' or not parsed.port:
        raise ValueError('転送先はホスト内の参加者用ポートに限定します。')
    executable = shutil.which('ssh')
    if not executable:
        raise RuntimeError('WindowsのOpenSSHクライアントが見つかりません。')
    key = verified_host_key(HOST_KEY)
    TOOLS.mkdir(exist_ok=True)
    known_hosts = TOOLS/'localhost-run-known-hosts'
    known_hosts.write_text(key, encoding='ascii')
    # Ignore user SSH configuration, agents and identity files. No personal key is sent.
    return [executable, '-F', os.devnull, '-T',
            '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityFile=none',
            '-o', 'IdentityAgent=none', '-o', 'PubkeyAuthentication=no',
            '-o', 'PasswordAuthentication=no', '-o', 'KbdInteractiveAuthentication=no',
            '-o', 'PreferredAuthentications=none', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'HostKeyAlgorithms=ssh-ed25519', '-o', f'UserKnownHostsFile={known_hosts}',
            '-o', f'GlobalKnownHostsFile={os.devnull}', '-o', 'ExitOnForwardFailure=yes',
            '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3',
            '-R', f'80:127.0.0.1:{parsed.port}', 'nokey@localhost.run', '--', '--output', 'json']


class SshTunnel(Tunnel):
    address_pattern = re.compile(r'[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:lhr\.life|lhr\.rocks|localhost\.run)')

    def __init__(self, target):
        self.folder = None
        self._start(ssh_command(target))

    def origin_from_line(self, line):
        # Welcome text contains the provider's admin URL; only accept assigned tunnel events.
        try:
            event = json.loads(line)
        except ValueError:
            return None
        if not isinstance(event, dict) or event.get('type') != 'run.localhost.tunnel.registered':
            return None
        data = event.get('data')
        address = data.get('address') if isinstance(data, dict) else None
        if not isinstance(address, str) or not self.address_pattern.fullmatch(address):
            return None
        if address in ('admin.localhost.run', 'www.localhost.run', 'blog.localhost.run'):
            return None
        return 'https://' + address
