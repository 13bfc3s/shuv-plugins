#!/usr/bin/env python3
"""Shuv's dependency-free agent plugin client (Codex and Claude Code). Emits JSON lines, never credentials.

Shuvs are end-to-end encrypted by default: sealed on this machine to each phone's key (HPKE, X25519 +
AES-256-GCM), with replies sealed back to this machine. Pass --plaintext to send a standard Shuv.
"""

import argparse
import email.utils
import getpass
import http.client
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import warnings

# Which plugin this copy ships in. scripts/sync-shuv-clients.py writes the Claude Code copy from this file.
PLUGIN_HOST = "claude"

# --- BEGIN shuv_hpke (generated from sdk/python/shuv_hpke.py by scripts/sync-shuv-clients.py; edit the source) ---
# Shuv end-to-end encryption with the Python standard library only.
#
# HPKE (RFC 9180) base mode, single-shot, DHKEM(X25519, HKDF-SHA256) + HKDF-SHA256 + AES-GCM.
#   version 2 (current): AES-256-GCM, info labels "shuv-e2ee-v2 ..."
#   version 1 (legacy phones, build 23 and older): AES-128-GCM, info labels "shuv-e2ee-v1 ..."
# Pure-Python arithmetic is not constant-time. It runs only on the sending machine with fresh
# ephemeral keys and the agent's own reply key, so timing is observable only to that machine.
# Checked against the RFC 9180 A.1 vector, FIPS-197, the GCM spec vectors, RFC 7748 and Tink on Android.
import hashlib as _hashlib
import hmac as _hmac
import secrets as _secrets

E2EE_VERSIONS = (2, 1)

_P = 2 ** 255 - 19


def x25519(scalar, u):
    """RFC 7748 X25519. Raises ValueError for an all-zero shared secret (a low-order point)."""
    if len(scalar) != 32 or len(u) != 32:
        raise ValueError("X25519 keys are 32 bytes")
    k = bytearray(scalar)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    k = int.from_bytes(k, "little")
    x1 = int.from_bytes(u, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in range(254, -1, -1):
        bit = (k >> t) & 1
        if swap ^ bit:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a, b = (x2 + z2) % _P, (x2 - z2) % _P
        aa, bb = a * a % _P, b * b % _P
        e = (aa - bb) % _P
        c, d = (x3 + z3) % _P, (x3 - z3) % _P
        da, cb = d * a % _P, c * b % _P
        x3, z3 = (da + cb) ** 2 % _P, x1 * (da - cb) ** 2 % _P
        x2, z2 = aa * bb % _P, e * (aa + 121665 * e) % _P
    if swap:
        x2, z2 = x3, z3
    out = (x2 * pow(z2, _P - 2, _P) % _P).to_bytes(32, "little")
    if not any(out):
        raise ValueError("invalid public key")
    return out


def x25519_public(private):
    return x25519(private, (9).to_bytes(32, "little"))


# ---------------------------------------------------------------- AES (FIPS-197) and GCM (SP 800-38D)

def _aes_tables():
    sbox, p, q = [0] * 256, 1, 1
    rotl = lambda x, s: ((x << s) | (x >> (8 - s))) & 0xFF
    while True:
        p = (p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)) & 0xFF
        q ^= (q << 1) & 0xFF
        q ^= (q << 2) & 0xFF
        q ^= (q << 4) & 0xFF
        if q & 0x80:
            q ^= 0x09
        sbox[p] = q ^ rotl(q, 1) ^ rotl(q, 2) ^ rotl(q, 3) ^ rotl(q, 4) ^ 0x63
        if p == 1:
            break
    sbox[0] = 0x63
    return sbox


_SBOX = _aes_tables()


def _xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _aes_expand(key):
    nk = len(key) // 4
    if len(key) not in (16, 32):
        raise ValueError("AES keys are 16 or 32 bytes")
    rounds = nk + 6
    words = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (rounds + 1)):
        t = list(words[i - 1])
        if i % nk == 0:
            t = [_SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = _xtime(rcon)
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        words.append([a ^ b for a, b in zip(words[i - nk], t)])
    return [sum(words[4 * r:4 * r + 4], []) for r in range(rounds + 1)]


def _aes_block(round_keys, block):
    s = [b ^ k for b, k in zip(block, round_keys[0])]
    last = len(round_keys) - 1
    for r in range(1, last + 1):
        s = [_SBOX[b] for b in s]
        # ShiftRows on the column-major state.
        s = [s[(i + 4 * (i % 4)) % 16] for i in range(16)]
        if r != last:
            mixed = []
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                total = a0 ^ a1 ^ a2 ^ a3
                mixed += [a0 ^ total ^ _xtime(a0 ^ a1), a1 ^ total ^ _xtime(a1 ^ a2),
                          a2 ^ total ^ _xtime(a2 ^ a3), a3 ^ total ^ _xtime(a3 ^ a0)]
            s = mixed
        s = [b ^ k for b, k in zip(s, round_keys[r])]
    return bytes(s)


_R = 0xE1 << 120


def _gf_mult(x, y):
    z = 0
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= y
        y = (y >> 1) ^ _R if y & 1 else y >> 1
    return z


def _ghash(h, aad, data):
    y = 0
    for chunk in (aad, data):
        for i in range(0, len(chunk), 16):
            y = _gf_mult(y ^ int.from_bytes(chunk[i:i + 16].ljust(16, b"\0"), "big"), h)
    lengths = (len(aad) * 8).to_bytes(8, "big") + (len(data) * 8).to_bytes(8, "big")
    return _gf_mult(y ^ int.from_bytes(lengths, "big"), h)


def _gcm_ctr(keys, j0, data):
    out = bytearray()
    counter = int.from_bytes(j0[12:], "big")
    for i in range(0, len(data), 16):
        counter = (counter + 1) & 0xFFFFFFFF
        stream = _aes_block(keys, j0[:12] + counter.to_bytes(4, "big"))
        out += bytes(a ^ b for a, b in zip(data[i:i + 16], stream))
    return bytes(out)


def aes_gcm_encrypt(key, nonce, plaintext, aad=b""):
    if len(nonce) != 12:
        raise ValueError("GCM nonces are 12 bytes")
    keys = _aes_expand(key)
    h = int.from_bytes(_aes_block(keys, bytes(16)), "big")
    j0 = nonce + b"\0\0\0\1"
    ciphertext = _gcm_ctr(keys, j0, plaintext)
    tag = _ghash(h, aad, ciphertext) ^ int.from_bytes(_aes_block(keys, j0), "big")
    return ciphertext + tag.to_bytes(16, "big")


def aes_gcm_decrypt(key, nonce, sealed, aad=b""):
    if len(nonce) != 12 or len(sealed) < 16:
        raise ValueError("could not decrypt")
    keys = _aes_expand(key)
    h = int.from_bytes(_aes_block(keys, bytes(16)), "big")
    j0 = nonce + b"\0\0\0\1"
    ciphertext, tag = sealed[:-16], sealed[-16:]
    expected = _ghash(h, aad, ciphertext) ^ int.from_bytes(_aes_block(keys, j0), "big")
    if not _hmac.compare_digest(expected.to_bytes(16, "big"), tag):
        raise ValueError("could not decrypt")
    return _gcm_ctr(keys, j0, ciphertext)


# ---------------------------------------------------------------- HPKE (RFC 9180)

_KEM = b"KEM\x00\x20"


def _suite(version):
    if version not in E2EE_VERSIONS:
        raise ValueError("unsupported encryption version")
    aead = 0x0002 if version == 2 else 0x0001  # AES-256-GCM or AES-128-GCM
    return b"HPKE\x00\x20\x00\x01" + aead.to_bytes(2, "big"), 32 if version == 2 else 16


def _extract(salt, ikm):
    return _hmac.new(salt or bytes(32), ikm, _hashlib.sha256).digest()


def _expand(prk, info, length):
    out, block, counter = b"", b"", 1
    while len(out) < length:
        block = _hmac.new(prk, block + info + bytes([counter]), _hashlib.sha256).digest()
        out += block
        counter += 1
    return out[:length]


def _labeled_extract(suite, salt, label, ikm):
    return _extract(salt, b"HPKE-v1" + suite + label + ikm)


def _labeled_expand(suite, prk, label, info, length):
    return _expand(prk, length.to_bytes(2, "big") + b"HPKE-v1" + suite + label + info, length)


def hpke_derive_private(ikm):
    """RFC 9180 DeriveKeyPair for X25519 (used for test vectors)."""
    prk = _labeled_extract(_KEM, b"", b"dkp_prk", ikm)
    return _labeled_expand(_KEM, prk, b"sk", b"", 32)


def _schedule(version, dh, enc, recipient, info):
    suite, nk = _suite(version)
    shared = _labeled_expand(_KEM, _labeled_extract(_KEM, b"", b"eae_prk", dh), b"shared_secret", enc + recipient, 32)
    context = b"\0" + _labeled_extract(suite, b"", b"psk_id_hash", b"") + _labeled_extract(suite, b"", b"info_hash", info)
    secret = _labeled_extract(suite, shared, b"secret", b"")
    return _labeled_expand(suite, secret, b"key", context, nk), _labeled_expand(suite, secret, b"base_nonce", context, 12)


def hpke_seal(version, recipient_public, info, plaintext, aad=b"", ephemeral=None):
    """Single-shot base-mode seal. Returns enc (32 bytes) || AES-GCM ciphertext and tag."""
    if len(recipient_public) != 32:
        raise ValueError("recipient key must be 32 bytes")
    ephemeral = ephemeral or _secrets.token_bytes(32)
    enc = x25519_public(ephemeral)
    key, nonce = _schedule(version, x25519(ephemeral, recipient_public), enc, recipient_public, info)
    return enc + aes_gcm_encrypt(key, nonce, plaintext, aad)


def hpke_open(version, private, info, sealed, aad=b""):
    if len(sealed) < 48:
        raise ValueError("could not decrypt")
    enc = sealed[:32]
    key, nonce = _schedule(version, x25519(private, enc), enc, x25519_public(private), info)
    return aes_gcm_decrypt(key, nonce, sealed[32:], aad)


def shuv_info(version, kind, ident):
    """Context label binding a ciphertext to one phone ("shuv") or one Shuv ("reply")."""
    return ("shuv-e2ee-v%d %s %s" % (version, kind, ident)).encode()


def fingerprint(public):
    """Safety number shown in the Android app (unchanged across versions)."""
    digest = _hashlib.sha256(b"shuv-e2ee-v1 fingerprint " + public).hexdigest()[:40].upper()
    return " ".join(digest[i:i + 4] for i in range(0, 40, 4))

# ---------------------------------------------------------------- Agent side: envelopes, pins, reply keys

import base64 as _base64
import json as _json
import os as _os
import sys as _sys
import time as _time

E2EE_MAX_PLAINTEXT = 2000  # bytes of JSON, so each phone's ciphertext fits one push message


class E2eeError(Exception):
    """Encryption could not be done safely. Messages never contain keys or message text."""


def b64u(data):
    return _base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64u(text):
    if not isinstance(text, str) or len(text) > 8192 or not all(c.isascii() and (c.isalnum() or c in "-_") for c in text):
        raise E2eeError("invalid base64url")
    return _base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _private_write(path, data):
    _os.makedirs(_os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = "%s.%d.tmp" % (path, _os.getpid())
    fd = _os.open(tmp, _os.O_WRONLY | _os.O_CREAT | _os.O_TRUNC | getattr(_os, "O_NOFOLLOW", 0), 0o600)
    with _os.fdopen(fd, "wb") as stream:
        stream.write(data)
    _os.replace(tmp, path)


def _private_read(path):
    fd = _os.open(path, _os.O_RDONLY | getattr(_os, "O_NOFOLLOW", 0))
    with _os.fdopen(fd, "rb") as stream:
        info = _os.fstat(stream.fileno())
        if _os.name == "posix" and (info.st_uid != _os.getuid() or info.st_mode & 0o077):
            raise E2eeError("%s must be private to you (chmod 600)" % path)
        return stream.read(1 << 20)


class AgentKeys:
    """This machine's reply key, trust-on-first-use pins of phone keys, and which reply belongs to which Shuv.

    Files live in the directory given (default ~/.config/shuv/e2ee), private to the user:
      reply-key     32-byte X25519 private key; phones encrypt replies to its public half
      pins.json     device ID -> safety number; a phone whose key changes is refused until re-trusted
      pending.json  Shuv ID -> message ID and versions, so replies can be opened later (last 200)
      outbox.json   request ID -> sealed body (ciphertext only), so a retried send is byte-identical (last 50)
    """

    def __init__(self, directory=None):
        self.dir = _os.path.expanduser(directory or _os.environ.get("SHUV_E2EE_DIR") or "~/.config/shuv/e2ee")

    def _path(self, name):
        return _os.path.join(self.dir, name)

    def _json(self, name):
        try:
            value = _json.loads(_private_read(self._path(name)))
            return value if isinstance(value, dict) else {}
        except FileNotFoundError:
            return {}
        except ValueError:
            raise E2eeError("%s is damaged; delete it to start over" % self._path(name)) from None

    def reply_private(self):
        try:
            key = _private_read(self._path("reply-key"))
            if len(key) != 32:
                raise E2eeError("%s is damaged" % self._path("reply-key"))
            return key
        except FileNotFoundError:
            key = _secrets.token_bytes(32)
            _private_write(self._path("reply-key"), key)
            return key

    def check_pins(self, devices, trust_new_keys=False):
        pins, changed = self._json("pins.json"), False
        for device in devices:
            safety = fingerprint(unb64u(device["publicKey"]))
            known = pins.get(device["deviceId"])
            browser = device.get("platform") == "web"
            label = "%s %s" % ("browser" if browser else "phone", device.get("name") or device["deviceId"][:8])
            if known and known != safety and not trust_new_keys:
                raise E2eeError("%s has a new encryption key (safety number %s). If you made a new key, compare the number in %s, "
                                "then send once with --trust-new-keys"
                                % (label, safety, "the portal (PHONES)" if browser else "the app's Settings > Encryption"))
            if not known and browser:
                # A trusted browser can read encrypted Shuvs; say so the first time, so an unexpected one is noticed.
                _sys.stderr.write("shuv: also encrypting to trusted %s (safety number %s)\n" % (label, safety))
            if known != safety:
                pins[device["deviceId"]], changed = safety, True
        if changed:
            _private_write(self._path("pins.json"), _json.dumps(pins, indent=1, sort_keys=True).encode())

    def remember(self, shuv_id, msg_id, versions):
        pending = self._json("pending.json")
        pending[shuv_id] = {"msgId": msg_id, "versions": list(versions), "at": int(_time.time())}
        newest = sorted(pending.items(), key=lambda item: item[1].get("at", 0))[-200:]
        _private_write(self._path("pending.json"), _json.dumps(dict(newest), sort_keys=True).encode())

    def outbox_get(self, request_id):
        entry = self._json("outbox.json").get(request_id)
        if isinstance(entry, dict) and isinstance(entry.get("body"), dict) and isinstance(entry.get("msgId"), str):
            return entry["body"], entry["msgId"], tuple(entry.get("versions") or (2,))
        return None

    def outbox_put(self, request_id, body, msg_id, versions):
        outbox = self._json("outbox.json")
        outbox[request_id] = {"body": body, "msgId": msg_id, "versions": list(versions), "at": int(_time.time())}
        newest = sorted(outbox.items(), key=lambda item: item[1].get("at", 0))[-50:]
        _private_write(self._path("outbox.json"), _json.dumps(dict(newest), sort_keys=True).encode())

    def open_reply(self, shuv_id, ciphertext):
        entry = self._json("pending.json").get(shuv_id)
        if not isinstance(entry, dict) or not isinstance(entry.get("msgId"), str):
            raise E2eeError("this machine didn't send that encrypted Shuv, so it can't read the reply")
        sealed, private = unb64u(ciphertext), self.reply_private()
        for version in [v for v in (2, 1) if v in entry.get("versions", [2, 1])]:
            try:
                data = _json.loads(hpke_open(version, private, shuv_info(version, "reply", entry["msgId"]), sealed))
            except ValueError:
                continue
            if data.get("v") == version and data.get("msgId") == entry["msgId"] and isinstance(data.get("message"), str):
                return data["message"]
        raise E2eeError("the reply could not be decrypted")


def seal_shuv(devices, title, body, priority, keys, trust_new_keys=False, options=None, allow_text=False):
    """Builds the POST /v1/shuvs body for the phones from GET /v1/e2ee/devices. Returns (body, msg_id, versions).
    options (answer buttons) and allow_text travel inside the ciphertext; the phone answers with an encrypted reply."""
    if not devices:
        raise E2eeError("no phone has an encryption key")
    keys.check_pins(devices, trust_new_keys)
    msg_id = b64u(_secrets.token_bytes(16))
    reply_public = b64u(x25519_public(keys.reply_private()))
    recipients, used = [], set()
    for device in devices[:20]:
        version = 2 if device.get("version") == 2 else 1
        inner = {"v": version, "msgId": msg_id, "title": title, "body": body, "replyKey": reply_public,
                 "sentAt": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())}
        if options:
            inner["options"] = list(options)
            if allow_text: inner["allowText"] = True
        plaintext = _json.dumps(inner,
                                separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if len(plaintext) > E2EE_MAX_PLAINTEXT:
            raise E2eeError("too long to encrypt: keep the title and body under about 1,800 bytes")
        sealed = hpke_seal(version, unb64u(device["publicKey"]), shuv_info(version, "shuv", device["deviceId"]), plaintext)
        recipients.append({"deviceId": device["deviceId"], "ciphertext": b64u(sealed)})
        used.add(version)
    versions = tuple(sorted(used, reverse=True))
    return {"encrypted": {"v": versions[0], "recipients": recipients}, "priority": priority}, msg_id, versions
# --- END shuv_hpke ---

API_ORIGIN = "https://api.shuv.cloud"
MAX_RESPONSE = 65_536
KEY = re.compile(r"shuv_[0-9a-f]{64}\Z")
ERROR_CODES = frozenset({
    "invalid_credentials", "insufficient_scope", "insufficient_credits", "no_devices",
    "rate_limit_exceeded", "global_limit", "account_inactive", "access_blocked",
    "account_blocked", "device_blocked", "service_paused", "configuration_error",
    "not_found", "idempotency_conflict", "invalid_idempotency_key", "validation_failed",
    "payload_too_large", "internal_error", "invalid_json", "invalid_key_lockout",
})


class Failure(Exception):
    def __init__(self, code, status=None):
        self.code = code
        self.status = status


def emit(event, **fields):
    print(json.dumps({"event": event, **fields}, ensure_ascii=True), flush=True)


def canonical_id(value):
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise Failure("invalid_id") from None


def valid_key(value):
    if not isinstance(value, str) or not KEY.fullmatch(value):
        raise Failure("invalid_key_format")
    return value


def key_path(explicit=None, for_write=False):
    if explicit or os.environ.get("SHUV_API_KEY_FILE"):
        return Path(explicit or os.environ["SHUV_API_KEY_FILE"]).expanduser()
    own = Path(f"~/.config/shuv/{PLUGIN_HOST}-key").expanduser()
    # Free accounts have one key: reuse the shuv command's key file when this plugin has none of its own.
    shared = Path("~/.config/shuv/key").expanduser()
    return own if for_write or own.exists() or not shared.exists() else shared


def load_key(explicit=None):
    # An explicit file wins, so setup can inspect the file it actually wrote.
    if explicit is None and "SHUV_API_KEY" in os.environ:
        return valid_key(os.environ["SHUV_API_KEY"])
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(key_path(explicit), flags)
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise Failure("unsafe_key_file")
            if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
                raise Failure("unsafe_key_file")
            value = stream.read(128).strip()
        return valid_key(value)
    except Failure:
        raise
    except (OSError, UnicodeError):
        raise Failure("key_file_unavailable") from None


def store_key(value, path):
    valid_key(value)
    temp = None
    try:
        path = Path(path).expanduser()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Do not redirect a credential write through a symlink.
        if path.is_symlink():
            raise Failure("unsafe_key_file")
        fd, temp = tempfile.mkstemp(prefix=".shuv-key-", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            if os.name == "posix":
                os.fchmod(stream.fileno(), 0o600)
            stream.write(value + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        temp = None
    except OSError:
        raise Failure("key_file_write_failed") from None
    finally:
        if temp is not None:
            os.unlink(temp)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, key, opener=None):
        self.key = valid_key(key)
        self.opener = opener or urllib.request.build_opener(NoRedirect())

    def request(self, method, path, body=None, request_id=None, timeout=10):
        headers = {"Authorization": "Bearer " + self.key, "Accept": "application/json",
                   "User-Agent": f"Shuv-{PLUGIN_HOST}-plugin/0.2", "Content-Type": "application/json"}
        if request_id:
            headers["Idempotency-Key"] = canonical_id(request_id)
        data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode() if body is not None else None
        req = urllib.request.Request(API_ORIGIN + path, data=data, headers=headers, method=method)
        try:
            try:
                response = self.opener.open(req, timeout=timeout)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                status = response.code
                raw = response.read(MAX_RESPONSE + 1)
                retry = response.headers.get("Retry-After")
        except (OSError, urllib.error.URLError, http.client.HTTPException):
            raise Failure("network_error") from None
        if len(raw) > MAX_RESPONSE:
            raise Failure("response_too_large", status)
        try:
            result = json.loads(raw)
        except (ValueError, UnicodeError, RecursionError):
            result = None
        if status not in (200, 201, 202, 429):
            error = result.get("error") if isinstance(result, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            raise Failure(code if isinstance(code, str) and code in ERROR_CODES else "http_error", status)
        return status, result, retry


def ask_fields(options=None, expires=None, default=None, verify=False):
    """Sender-chosen answers (buttons on the phone), a deadline, the answer recorded at it, and verification."""
    fields = {"requireAuthentication": True} if verify else {}
    if options:
        listed = [o.strip() for o in options.split(",") if o.strip()]
        if not 2 <= len(listed) <= 8 or any(len(o) > 40 for o in listed) or len({o.lower() for o in listed}) != len(listed):
            raise Failure("invalid_options")
        fields["options"] = listed
    if expires:
        m = re.fullmatch(r"(\d{1,6})([smhd]?)", expires.strip())
        if not m:
            raise Failure("invalid_expires")
        fields["expiresIn"] = int(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]
    if default:
        if "expiresIn" not in fields:
            raise Failure("default_needs_expires")
        fields["onTimeout"] = default.strip()
    return fields


def payload(title, body, priority, reply_requested=False):
    if not isinstance(title, str) or not isinstance(body, str) or priority not in ("normal", "high"):
        raise Failure("invalid_message")
    title, body = title.strip(), body.strip()
    try:
        title_units = len(title.encode("utf-16-le")) // 2
        body_units = len(body.encode("utf-16-le")) // 2
        size = len(json.dumps({"title": title, "body": body}, ensure_ascii=False,
                              separators=(",", ":")).encode())
    except UnicodeError:
        raise Failure("invalid_message") from None
    if not 1 <= title_units <= 120 or not 1 <= body_units <= 4000 or size > 3500:
        raise Failure("invalid_message")
    # The phone shows reply options only when the Shuv asks for a reply.
    return {"title": title, "body": body, "priority": priority, "replyRequested": bool(reply_requested)}


def e2ee_failure(error):
    text = str(error)
    if "new encryption key" in text:
        return Failure("phone_key_changed")
    if "too long" in text:
        return Failure("too_long_to_encrypt")
    return Failure("e2ee_failed")


def seal(client, message, request_id, keys, trust_new_keys=False):
    """The encrypted body for this request ID. A retry with the same ID reuses the stored ciphertext, so the
    server sees an identical body (encryption is randomized) and treats it as the same Shuv."""
    stored = keys.outbox_get(request_id)
    if stored:
        return stored
    status, envelope, _ = client.request("GET", "/v1/e2ee/devices")
    devices = envelope.get("data") if status == 200 and isinstance(envelope, dict) else None
    if not isinstance(devices, list) or not all(isinstance(d, dict) and isinstance(d.get("deviceId"), str)
                                                and isinstance(d.get("publicKey"), str) for d in devices):
        raise Failure("invalid_devices_response", status)
    if not devices:
        return None
    try:
        # Options travel inside the ciphertext and the phone answers with an encrypted reply. The deadline and
        # default travel beside it (Shuv applies them; the default is the one answer it can read).
        body, msg_id, versions = seal_shuv(devices, message["title"], message["body"], message["priority"], keys, trust_new_keys,
                                           message.get("options"))
        body["replyRequested"] = bool(message.get("replyRequested"))
        body.update({k: message[k] for k in ("expiresIn", "onTimeout", "requireAuthentication") if k in message})
    except (E2eeError, ValueError) as error:
        raise e2ee_failure(error) from None
    keys.outbox_put(request_id, body, msg_id, versions)
    return body, msg_id, versions


def send(client, message, request_id, keys=None, plaintext=True, trust_new_keys=False):
    request_id = canonical_id(request_id)
    # This event survives an ambiguous timeout, without persisting message content.
    emit("sending", request_id=request_id)
    sealed = None if plaintext else seal(client, message, request_id, keys, trust_new_keys)
    if not plaintext and sealed is None:
        emit("warning", code="no_phone_encryption_key", encrypted=False)
    status, envelope, _ = client.request("POST", "/v1/shuvs", sealed[0] if sealed else message, request_id)
    if status not in (200, 201):
        raise Failure("send_not_accepted", status)
    try:
        shuv_id = canonical_id(envelope["data"]["id"])
        credits = envelope["meta"]["creditsRemaining"]
        replay = envelope["meta"]["idempotentReplay"]
        if type(credits) is not int or credits < 0 or type(replay) is not bool:
            raise ValueError()
    except (KeyError, TypeError, ValueError, Failure):
        raise Failure("invalid_send_response", status) from None
    if sealed:
        keys.remember(shuv_id, sealed[1], sealed[2])
    emit("accepted", request_id=request_id, shuv_id=shuv_id, credits_remaining=credits,
         idempotent_replay=replay, phone_delivery_confirmed=False, encrypted=bool(sealed))
    return shuv_id


def retry_delay(value, now=time.time):
    if value is None:
        return 15
    if value.isascii() and value.isdigit():
        # Avoid arbitrary-sized integer conversion or unbounded sleeping.
        return math.inf if len(value) > 8 else max(15, int(value))
    try:
        parsed = email.utils.parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            return math.inf
        return max(15, math.ceil(parsed.timestamp() - now()))
    except (TypeError, ValueError, OverflowError):
        # An unreadable server minimum must not be guessed shorter.
        return math.inf


def read_reply(client, shuv_id, timeout=10, keys=None):
    status, envelope, retry = client.request("GET", f"/v1/shuvs/{shuv_id}/response", timeout=timeout)
    if status == 410:
        emit("expired", shuv_id=shuv_id, resend=False)
        return True, 0
    if status == 429:
        return False, retry_delay(retry)
    if status == 202:
        if not isinstance(envelope, dict) or envelope.get("data", "missing") is not None:
            raise Failure("invalid_reply_response", status)
        return False, retry_delay(retry)
    if status != 200:
        raise Failure("invalid_reply_response", status)
    data = envelope.get("data") if isinstance(envelope, dict) else None
    if not isinstance(data, dict) or data.get("shuvId") != shuv_id:
        raise Failure("invalid_reply_response", status)
    message = data.get("message")
    if not isinstance(message, str) or not message or len(message.encode()) > 16_384:
        raise Failure("invalid_reply_response", status)
    if data.get("encrypted") and data.get("choice") is None:
        if keys is None:
            raise Failure("encrypted_reply_unsupported", status)
        try:
            message = keys.open_reply(shuv_id, message)
        except (E2eeError, ValueError, OSError):
            raise Failure("encrypted_reply_unreadable", status) from None
        if not message:
            raise Failure("invalid_reply_response", status)
    # A provider response or human reply must not echo a Shuv credential into chat.
    message = re.sub(r"shuv_[0-9a-f]{64}", "[redacted Shuv key]", message)
    extra = {}
    if isinstance(data.get("choice"), str):
        extra["choice"] = data["choice"]
    if data.get("timedOut") is True:
        extra["timed_out"] = True
    if isinstance(data.get("answeredBy"), str):
        extra["answered_by"] = data["answeredBy"]
    if isinstance(data.get("authentication"), dict):
        extra["verified"] = data["authentication"].get("method")
    emit("reply", shuv_id=shuv_id, message=message, trusted=False, encrypted=bool(data.get("encrypted")) and "choice" not in extra, **extra)
    return True, 0


def wait(client, shuv_id, timeout=180, max_polls=12, interval=15,
         clock=time.monotonic, sleep=time.sleep, keys=None):
    shuv_id = canonical_id(shuv_id)
    if not 1 <= timeout <= 180 or not 1 <= max_polls <= 12 or not 15 <= interval <= 180:
        raise Failure("invalid_wait_budget")
    deadline = clock() + timeout
    polls = 0
    while polls < max_polls and clock() < deadline:
        found, delay = read_reply(client, shuv_id, timeout=min(10, deadline - clock()), keys=keys)
        polls += 1
        if found:
            return 0
        delay = max(interval, delay)
        if polls >= max_polls or delay >= deadline - clock():
            break
        sleep(delay)
    emit("pending", shuv_id=shuv_id, polls=polls, resend=False)
    return 1


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default error text can echo a secret accidentally passed as an argument.
        emit("error", code="invalid_arguments")
        raise SystemExit(2)


def main(argv=None):
    parser = SafeParser(description=__doc__)
    parser.add_argument("--key-file", help="protected key-file path; never pass the key itself")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("configure", help="enter a key privately in your own terminal")
    sub.add_parser("doctor", help="check credentials locally; sends no request")
    for name in ("send", "ask"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--title", required=True)
        cmd.add_argument("--body", required=True)
        cmd.add_argument("--priority", choices=("normal", "high"), default="normal")
        cmd.add_argument("--request-id", help="reuse the original UUID after an uncertain send")
        cmd.add_argument("--plaintext", action="store_true", help="send without end-to-end encryption")
        if name == "send":
            cmd.add_argument("--expect-reply", action="store_true", help="ask for a reply to read later with wait or reply")
        cmd.add_argument("--options", help="comma-separated answers shown as buttons, e.g. Ship,Hold (implies a reply)")
        cmd.add_argument("--expires", help="close the question after this long, e.g. 15m (implies a reply)")
        cmd.add_argument("--default", help="answer recorded at the deadline (needs --expires)")
        cmd.add_argument("--verify", action="store_true", help="the answer must be confirmed with fingerprint, face or PIN (or a passkey)")
        cmd.add_argument("--trust-new-keys", action="store_true",
                         help="accept a phone's new encryption key after the user compared its safety number")
    for name in ("reply", "wait"):
        sub.add_parser(name).add_argument("--shuv-id", required=True)
    for name in ("ask", "wait"):
        cmd = sub.choices[name]
        cmd.add_argument("--timeout", type=int, default=180)
        cmd.add_argument("--max-polls", type=int, default=12)
        cmd.add_argument("--interval", type=int, default=15)
    args = parser.parse_args(argv)
    try:
        if args.command == "configure":
            if not sys.stdin.isatty():
                raise Failure("interactive_setup_required")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                value = getpass.getpass("Shuv Key (hidden; stored locally): ")
            store_key(value, key_path(args.key_file, for_write=True))
            emit("configured", network_request=False)
            return 0
        # Validate all mutation parameters before loading credentials or sending.
        if args.command in ("ask", "wait"):
            if not 1 <= args.timeout <= 180 or not 1 <= args.max_polls <= 12 or not 15 <= args.interval <= 180:
                raise Failure("invalid_wait_budget")
        if args.command in ("send", "ask"):
            fields = ask_fields(args.options, args.expires, args.default, args.verify)
            message = payload(args.title, args.body, args.priority, args.command == "ask" or args.expect_reply or bool(fields))
            message.update(fields)
            request_id = canonical_id(args.request_id) if args.request_id else str(uuid.uuid4())
        if args.command in ("reply", "wait"):
            shuv_id = canonical_id(args.shuv_id)
        client = Client(load_key(args.key_file))
        keys = AgentKeys()
        if args.command == "doctor":
            emit("ready", credential_format_valid=True, network_request=False,
                 scopes_verified=False, e2ee=True)
            return 0
        if args.command in ("send", "ask"):
            shuv_id = send(client, message, request_id, keys, args.plaintext, args.trust_new_keys)
        if args.command in ("wait", "ask"):
            return wait(client, shuv_id, args.timeout, args.max_polls, args.interval, keys=keys)
        if args.command == "reply":
            found, _ = read_reply(client, shuv_id, keys=keys)
            if not found:
                emit("pending", shuv_id=shuv_id, polls=1, resend=False)
                return 1
        return 0
    except Failure as error:
        emit("error", code=error.code, **({"http_status": error.status} if error.status else {}))
        return 2
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        emit("error", code="interrupted")
        return 2
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
        emit("error", code="client_error")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
