from __future__ import annotations

import io

import pytest

from kodfc import text_encoding
from kodfc.text_encoding import detect_text_encoding

TEXT = "이름,지역\n가나다,서울\n똠방각하,부산\n"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (TEXT.encode("utf-8"), "utf-8-sig"),
        (TEXT.encode("utf-8-sig"), "utf-8-sig"),
        (b"plain,ascii\n1,2\n", "utf-8-sig"),
        (b"", "utf-8-sig"),
        (TEXT.encode("cp949"), "cp949"),
        ("이름,지역\n가나다,서울\n".encode("euc-kr"), "cp949"),
        (TEXT.encode("utf-16"), "utf-16"),
        (b"\xfe\xff" + TEXT.encode("utf-16-be"), "utf-16"),
        (b"\x89PNG\r\n\x1a\n\xff\xff\x80", None),
        (b"caf\xe9 au lait\n", None),
    ],
)
def test_picks_only_encodings_that_decode_to_the_end(data: bytes, expected: str | None) -> None:
    stream = io.BytesIO(data)
    stream.read(3)
    assert detect_text_encoding(stream) == expected
    assert stream.tell() == 0


@pytest.mark.parametrize("encoding", ["utf-8", "cp949", "utf-16"])
def test_characters_split_across_chunks_are_not_errors(
    encoding: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(text_encoding, "_CHUNK_BYTES", 1)
    detected = detect_text_encoding(io.BytesIO(TEXT.encode(encoding)))
    assert detected == {"utf-8": "utf-8-sig"}.get(encoding, encoding)


def test_a_cut_last_character_is_an_error_only_in_a_complete_file() -> None:
    cut = "가나다".encode("cp949")[:-1]
    assert detect_text_encoding(io.BytesIO(cut)) is None
    assert detect_text_encoding(io.BytesIO(cut), complete=False) == "cp949"
    cut = "가나다라".encode()[:-1]
    assert detect_text_encoding(io.BytesIO(cut), complete=False) == "utf-8-sig"
