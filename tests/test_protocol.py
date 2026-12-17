import unittest

from package.core.protocol import encode, decode, MAX_FRAME


class ProtocolTests(unittest.TestCase):
    def test_roundtrip(self):
        event = dict(v=1, id="a", type="rows", batch=1, set=1, values=[["🌊", None]])
        self.assertTrue(encode(event).endswith(b"\n"))
        self.assertEqual(decode(encode(event), "a"), event)

    def test_reject(self):
        base = dict(v=1, id="a", type="columns", batch=1, set=1, names=["n"])
        for frame in [b"oops\n", b"\xff\n", b"[]\n", encode(base)[:-1],
                      b" " * MAX_FRAME + encode(base),
                      *(encode(base | change) for change in
                        [dict(v=2), dict(v=True), dict(id="b"), dict(type="other"),
                         dict(names=[1]), dict(type="done")])]:
            with self.assertRaises(ValueError):
                decode(frame, "a")
        with self.assertRaises(ValueError):
            encode(dict(text="🌊" * MAX_FRAME))
