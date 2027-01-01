# SPDX-License-Identifier: GPL-2.0-only
"""Read-only compatibility gate for five fixed, previously published call sites.

The hashes are from public reference signatures, not from an input image.
No search, decoding, patching, or access to camera devices. See README.md.
"""
from hashlib import sha256
from io import BytesIO


# Reference order: main/tests/test_jpeg_profiles.py:15–21, then
# GFX100S-LiveCrop 0f626e88 src/patch.py:20–22 and 38.
# Stock RAM file offsets and SHA-256 of the four expected bytes at each.
_CONTROL = (36294540, "40070400a69c446aada24a9c56f139360ef0a2be03070b80792b6f07439e5847")
_CANDIDATES = (
    (37154436, "c48d27ffdc9bb0075bb12b33839bb0eae8f035cfdc753a327b59ff9a9cccdd18"),
    (37158680, "a441ce8f2a64a2303eb98b75696f4b35e1adc14118ad78bb0d36b39b7b9c9c3e"),
    (37160564, "e2f1f08ab006e8fec334c830a7ef825f480ea620beda9b7db0a42c828c580c05"),
    (37125996, "b7f9c2ac45136d6afdaec7326d590acd57db24a29a62eb3db823fa933f09a1c0"),
)


def _match(handle, reference):
    offset, expected = reference
    handle.seek(offset)
    chunk = handle.read(4)
    if len(chunk) != 4:
        raise ValueError("Incomplete stock RAM input")
    return sha256(chunk).hexdigest() == expected


def _gate(match):
    if not match(_CONTROL):
        raise ValueError("Positive control failed. No candidates checked.")
    hits = sum(match(candidate) for candidate in _CANDIDATES)
    return dict(positiveControl=True, matches=hits, total=len(_CANDIDATES),
                status="UNVERIFIED" if hits == len(_CANDIDATES) else "INCOMPATIBLE")


def check(path):
    if not path.is_file():
        raise ValueError("Supply an existing regular stock RAM file")
    with path.open("rb", buffering=0) as handle:
        return _gate(lambda reference: _match(handle, reference))


def self_check():
    # Synthetic bytes/predicates only. The gate cannot report success for activation.
    reference = (1, sha256(b"test").hexdigest())
    if not _match(BytesIO(b".test."), reference) or _match(BytesIO(b".text."), reference):
        raise ValueError("Reference comparison failed")
    try:
        _match(BytesIO(b".tes"), reference)
    except ValueError:
        pass
    else:
        raise ValueError("A truncated reference was accepted")
    visits = []
    try:
        _gate(lambda ref: visits.append(ref))
    except ValueError:
        if visits != [_CONTROL]:
            raise ValueError("Control failure must stop checks immediately")
    else:
        raise ValueError("Missing control rejection")
    for count in range(5):
        visits.clear()
        allowed = (_CONTROL,) + _CANDIDATES[:count]

        def predicate(ref):
            visits.append(ref)
            return ref in allowed

        expected = "INCOMPATIBLE" if count < 4 else "UNVERIFIED"
        result = _gate(predicate)
        if (visits != [_CONTROL, *_CANDIDATES] or result["matches"] != count or
                result["status"] != expected or result["total"] != 4):
            raise ValueError("Unexpected compatibility gate result")
