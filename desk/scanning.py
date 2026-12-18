import os
import socket
import struct

from django.conf import settings


def clean_blob(data):
    address = os.getenv("CLAMD_SOCKET")
    if not address:
        return settings.DEBUG
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(15)
            client.connect(address)
            client.sendall(b"zINSTREAM\0")
            for start in range(0, len(data), 65536):
                chunk = data[start : start + 65536]
                client.sendall(struct.pack(">I", len(chunk)) + chunk)
            client.sendall(b"\0" * 4)
            return client.recv(512).rstrip(b"\0") == b"stream: OK"
    except OSError:
        return False
