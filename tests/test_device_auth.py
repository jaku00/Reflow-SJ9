import hashlib
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from musicflow.server import cast, device_auth as auth

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
except ImportError:
    x509 = None


def field(tag, data):
    length = len(data)
    prefix = bytearray([tag])
    while length >= 128:
        prefix.append(128 | (length & 127))
        length >>= 7
    return bytes(prefix) + bytes([length]) + data


class ProtocolTests(unittest.TestCase):
    def test_bad_field(self):
        for bad in (b"\x12\x04x", b"\x08\x80", b"\x08\x01\x08\x02"):
            with self.assertRaises(ValueError):
                auth._fields(bad)

    def test_repeated_chain(self):
        chain = field(26, b"one") + field(26, b"two")
        self.assertIn(26, auth._fields(chain, intermediates=True))
        with self.assertRaises(ValueError):
            auth._fields(chain)

    def test_no_downgrade(self):
        from musicflow.server.http import HttpServer
        with patch.dict("os.environ", MUSICFLOW_CAST_SHA256="0"*64,
                        MUSICFLOW_CAST_DEVICE_SHA256="1"*64):
            with self.assertRaises(ValueError):
                HttpServer(None)


@unittest.skipUnless(x509, "Run with cryptography installed for device proof tests")
class DeviceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = datetime.now(timezone.utc)
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test receiver")])
        cls.cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                    .not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=1))
                    .public_key(cls.key.public_key()).serial_number(1).sign(cls.key, hashes.SHA256())
                    .public_bytes(serialization.Encoding.DER))
        cls.pin = hashlib.sha256(cls.cert).hexdigest()

    def frame(self, nonce, leaf):
        sig = self.key.sign(nonce+leaf, padding.PKCS1v15(), hashes.SHA256())
        response = field(10, sig)+field(18, self.cert)+field(42, nonce)+b"\x30\x01"
        return (b"\x08\x00"+field(18,b"receiver-0")+field(26,b"sender-0")+
                field(34,auth.NAMESPACE.encode())+b"\x28\x01"+field(58,field(18,response)))

    def test_rotation(self):
        for leaf in (b"old", b"new"):
            self.assertEqual(auth._verify(self.frame(b"a", leaf), b"a", leaf, self.pin), self.pin)

    def test_replay(self):
        with self.assertRaises(ValueError):
            auth._verify(self.frame(b"a", b"old"), b"b", b"old", self.pin)

    def test_other_channel(self):
        from cryptography.exceptions import InvalidSignature
        with self.assertRaises(InvalidSignature):
            auth._verify(self.frame(b"a", b"old"), b"a", b"new", self.pin)

    def test_wrong_device(self):
        with self.assertRaises(cast.CastError):
            auth._verify(self.frame(b"a", b"old"), b"a", b"old", "0"*64)
