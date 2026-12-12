"""Exchange one fixed approval notice with the account worker over its private socket."""
import json
import socket
import struct

from drive_jobs import valid_receipt

PEER_CREDENTIALS = struct.Struct('3i')
NOTICE_TIMEOUT_SECONDS = 15
MAX_NOTICE_REPLY_BYTES = 2048


def post_notice(path, worker_uid, payload):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(NOTICE_TIMEOUT_SECONDS)
        client.connect(str(path))
        credentials = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, PEER_CREDENTIALS.size)
        _, uid, _ = PEER_CREDENTIALS.unpack(credentials)
        if uid != worker_uid:
            return False
        client.sendall(json.dumps(payload).encode() + b'\n')
        with client.makefile('rb') as stream:
            line = stream.readline(MAX_NOTICE_REPLY_BYTES + 1)
    if len(line) > MAX_NOTICE_REPLY_BYTES or not line.endswith(b'\n'):
        return False
    reply = json.loads(line)
    if not isinstance(reply, dict) or reply.get('accepted') is not True:
        return False
    return payload['Phase'] != 'notice' or valid_receipt(reply.get('receipt'))
