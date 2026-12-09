import sys
from drl.context import serialize_context, context_stats

def test_getsizeof_is_not_bytes_or_tokens():
    ascii_s = "orders(order_id, customer_id)"
    uni_s = ascii_s + " – €"
    # CPython object size: header + 1 or 2/4 bytes per char depending on max code point
    assert sys.getsizeof(ascii_s) > len(ascii_s.encode())
    assert sys.getsizeof(uni_s) - len(uni_s) > 40 and sys.getsizeof(uni_s) > 1.5 * len(uni_s)
    st = context_stats(uni_s)
    assert st["characters"] == len(uni_s)
    assert st["utf8_bytes"] == len(uni_s.encode("utf-8")) == len(uni_s) + 4   # – and € are 3 bytes each
    assert 0 < st["tokens"] < st["characters"]

def test_serialization_deterministic():
    a = serialize_context({"b": ["x"], "a": ["y", "z"]})
    assert a == "a(y, z)\nb(x)"
    assert context_stats(a)["sha256_utf8"] == context_stats(serialize_context({"a": ["y", "z"], "b": ["x"]}))["sha256_utf8"]
