"""로컬 텍스트 파일의 문자 인코딩 판별.

한국 공공데이터 CSV는 UTF-8이 아니라 CP949(EUC-KR 포함)인 경우가 많다. 글자 분포로 추측하지
않고, 끝까지 오류 없이 해석되는 인코딩만 고른다. UTF-8을 먼저 보므로 UTF-8 파일이 CP949로
읽히는 일은 없다. 어느 쪽으로도 해석되지 않으면 ``None``이며, 부르는 쪽이 사용자에게 알린다.

한계: 일본어 Shift-JIS나 중국어 GBK 파일은 CP949로도 오류 없이 해석될 수 있다. 그래서 UTF-8이
아닌 인코딩으로 읽었다는 사실을 결과에 함께 적는다.
"""

from __future__ import annotations

import codecs
from typing import BinaryIO, Final, Literal

type TextEncoding = Literal["utf-8-sig", "cp949", "utf-16"]

# 사용자에게 보여 줄 이름
ENCODING_LABELS: Final[dict[TextEncoding, str]] = {
    "utf-8-sig": "UTF-8",
    "cp949": "CP949",
    "utf-16": "UTF-16",
}
_CHUNK_BYTES: Final[int] = 1024 * 1024


def detect_text_encoding(stream: BinaryIO, *, complete: bool = True) -> TextEncoding | None:
    """``stream``을 처음부터 읽어 인코딩을 정하고 읽기 위치를 처음으로 되돌린다.

    ``complete=False``는 파일의 앞부분만 담은 stream이라는 뜻이다. 이때는 끝에서 잘린 글자를
    오류로 보지 않는다. UTF-16은 BOM이 있을 때만 알아본다.
    """

    stream.seek(0)
    head = stream.read(2)
    candidates: tuple[TextEncoding, ...] = (
        ("utf-16",)
        if head in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
        else ("utf-8-sig", "cp949")
    )
    try:
        for encoding in candidates:
            stream.seek(0)
            if _decodes(stream, encoding, complete=complete):
                return encoding
        return None
    finally:
        stream.seek(0)


def _decodes(stream: BinaryIO, encoding: TextEncoding, *, complete: bool) -> bool:
    decoder = codecs.getincrementaldecoder(encoding)(errors="strict")
    try:
        while chunk := stream.read(_CHUNK_BYTES):
            decoder.decode(chunk)
        decoder.decode(b"", final=complete)
    except UnicodeDecodeError:
        return False
    return True
