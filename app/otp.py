import base64
import hmac
import time


def code(secret, step):
    mac = hmac.digest(base64.b32decode(secret), step.to_bytes(8, "big"), "sha1")
    offset = mac[-1] & 15
    value = int.from_bytes(mac[offset:offset+4], "big") & 0x7fffffff
    return f"{value % 1000000:06d}"


def verify(secret, supplied):
    if not secret or not supplied.isascii():
        return None
    now = int(time.time()) // 30
    for step in (now, now-1, now+1):
        if hmac.compare_digest(code(secret, step), supplied):
            return step
    return None
