"""AES-256-CBC / PKCS#7, as used by the Music Flow TCP protocol.

Key and IV are hard-coded in the official app's native library
(libnative-lib.so, MultiroomCipher.getKey/getIV) and are the same for every
speaker. Uses the `cryptography` package when installed, otherwise falls back
to a small pure-Python AES (payloads are tiny JSON messages, speed is fine).
"""

KEY = b"4efgvbn m546Uy7kolKrftgbn =-0u&~"
IV = b"54eRty@hkL,;/y9U"


def _pad(data: bytes) -> bytes:
    n = 16 - len(data) % 16
    return data + bytes([n]) * n


def _unpad(data: bytes) -> bytes:
    n = data[-1] if data else 0
    if not 1 <= n <= 16 or data[-n:] != bytes([n]) * n:
        raise ValueError("bad PKCS#7 padding")
    return data[:-n]


try:  # pragma: no cover - depends on environment
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    def encrypt(plain: bytes, key: bytes = KEY, iv: bytes = IV) -> bytes:
        enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        return enc.update(_pad(plain)) + enc.finalize()

    def decrypt(data: bytes, key: bytes = KEY, iv: bytes = IV) -> bytes:
        dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        return _unpad(dec.update(data) + dec.finalize())

    BACKEND = "cryptography"

except ImportError:
    BACKEND = "pure-python"

    def _xt(a):
        return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1

    def _build_sbox():
        sbox = [0] * 256
        p = q = 1
        while True:
            p = p ^ _xt(p)  # p *= 3
            q ^= q << 1  # q /= 3
            q ^= q << 2
            q ^= q << 4
            q &= 0xFF
            if q & 0x80:
                q ^= 0x09
            x = q ^ (q << 1 | q >> 7) ^ (q << 2 | q >> 6) ^ (q << 3 | q >> 5) ^ (q << 4 | q >> 4)
            sbox[p] = (x ^ 0x63) & 0xFF
            if p == 1:
                break
        sbox[0] = 0x63
        return sbox

    _SBOX = _build_sbox()
    _INV = [0] * 256
    for _i, _v in enumerate(_SBOX):
        _INV[_v] = _i

    def _mul(a, b):
        r = 0
        while b:
            if b & 1:
                r ^= a
            a = _xt(a)
            b >>= 1
        return r

    def _expand(key):
        nk = len(key) // 4
        nr = nk + 6
        w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
        rcon = 1
        for i in range(nk, 4 * (nr + 1)):
            t = list(w[i - 1])
            if i % nk == 0:
                t = [_SBOX[b] for b in t[1:] + t[:1]]
                t[0] ^= rcon
                rcon = _xt(rcon)
            elif nk > 6 and i % nk == 4:
                t = [_SBOX[b] for b in t]
            w.append([a ^ b for a, b in zip(w[i - nk], t)])
        return [sum(w[4 * r:4 * r + 4], []) for r in range(nr + 1)]

    def _enc_block(rk, s):
        s = [a ^ b for a, b in zip(s, rk[0])]
        for r in range(1, len(rk)):
            s = [_SBOX[b] for b in s]
            s = [s[(i + 4 * (i % 4)) % 16] for i in range(16)]  # ShiftRows
            if r != len(rk) - 1:
                o = []
                for c in range(4):
                    a = s[4 * c:4 * c + 4]
                    o += [_mul(a[0], 2) ^ _mul(a[1], 3) ^ a[2] ^ a[3],
                          a[0] ^ _mul(a[1], 2) ^ _mul(a[2], 3) ^ a[3],
                          a[0] ^ a[1] ^ _mul(a[2], 2) ^ _mul(a[3], 3),
                          _mul(a[0], 3) ^ a[1] ^ a[2] ^ _mul(a[3], 2)]
                s = o
            s = [a ^ b for a, b in zip(s, rk[r])]
        return s

    def _dec_block(rk, s):
        n = len(rk) - 1
        s = [a ^ b for a, b in zip(s, rk[n])]
        for r in range(n - 1, -1, -1):
            s = [s[(i - 4 * (i % 4)) % 16] for i in range(16)]  # InvShiftRows
            s = [_INV[b] for b in s]
            s = [a ^ b for a, b in zip(s, rk[r])]
            if r:
                o = []
                for c in range(4):
                    a = s[4 * c:4 * c + 4]
                    o += [_mul(a[0], 14) ^ _mul(a[1], 11) ^ _mul(a[2], 13) ^ _mul(a[3], 9),
                          _mul(a[0], 9) ^ _mul(a[1], 14) ^ _mul(a[2], 11) ^ _mul(a[3], 13),
                          _mul(a[0], 13) ^ _mul(a[1], 9) ^ _mul(a[2], 14) ^ _mul(a[3], 11),
                          _mul(a[0], 11) ^ _mul(a[1], 13) ^ _mul(a[2], 9) ^ _mul(a[3], 14)]
                s = o
        return s

    def encrypt(plain: bytes, key: bytes = KEY, iv: bytes = IV) -> bytes:
        rk, prev, out = _expand(key), list(iv), bytearray()
        data = _pad(plain)
        for i in range(0, len(data), 16):
            prev = _enc_block(rk, [a ^ b for a, b in zip(data[i:i + 16], prev)])
            out += bytes(prev)
        return bytes(out)

    def decrypt(data: bytes, key: bytes = KEY, iv: bytes = IV) -> bytes:
        if len(data) % 16:
            raise ValueError("ciphertext length is not a multiple of 16")
        rk, prev, out = _expand(key), list(iv), bytearray()
        for i in range(0, len(data), 16):
            blk = list(data[i:i + 16])
            out += bytes(a ^ b for a, b in zip(_dec_block(rk, blk), prev))
            prev = blk
        return _unpad(bytes(out))
