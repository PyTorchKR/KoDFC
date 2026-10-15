"""저장소 고정 경로를 symlink·hardlink·rename 경합 없이 읽는 공통 descriptor I/O."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ArtifactTextSnapshot:
    """고정 루트 FD에서 읽은 텍스트와 파일 시스템 식별자."""

    content: str
    identity: tuple[int, int]
    state: tuple[int, int, int, int, int] | None = None


@dataclass(frozen=True, slots=True)
class ArtifactFileSnapshot:
    """내용을 읽지 않고 확인한 일반 파일의 파일 시스템 식별자."""

    identity: tuple[int, int]
    state: tuple[int, int, int, int, int] | None = None


def read_repository_file(
    repository_root: Path,
    parts: tuple[str, ...],
    *,
    max_bytes: int,
    hardlink_message: str = "고정 증거 경로는 hardlink가 아닌 단일-link 파일이어야 합니다.",
) -> tuple[bool, bytes | None, str | None]:
    """검증된 상대경로 구성요소를 no-follow descriptor와 재개방 확인으로 읽는다.

    ``(파일 존재 여부, 내용, 오류 설명)``을 돌려준다. 파일이 없으면 오류 없이
    ``(False, None, None)``이다. 오류 설명에는 절대경로가 들어가지 않는다. ``parts``는
    호출자가 자신의 경로 규칙으로 이미 검증한 값이어야 한다.
    """

    if not parts:
        return False, None, "안전하지 않은 저장소 상대경로입니다."

    root_descriptor = -1
    directory_descriptors: list[int] = []
    file_descriptor = -1
    present = False
    try:
        root_initial = repository_root.lstat()
        root_descriptor = os.open(repository_root, secure_open_flags(directory=True))
        root_opened = os.fstat(root_descriptor)
        if not stat.S_ISDIR(root_opened.st_mode) or stat_identity(root_initial) != stat_identity(
            root_opened
        ):
            raise OSError("저장소 루트가 여는 중 변경되었습니다.")

        parent_descriptor = root_descriptor
        directory_chain: list[tuple[int, str, os.stat_result]] = []
        for component in parts[:-1]:
            try:
                descriptor = os.open(
                    component,
                    secure_open_flags(directory=True),
                    dir_fd=parent_descriptor,
                )
            except FileNotFoundError:
                return False, None, None
            opened = os.fstat(descriptor)
            if not stat.S_ISDIR(opened.st_mode):
                os.close(descriptor)
                raise OSError("고정 경로의 중간 구성요소가 디렉터리가 아닙니다.")
            directory_descriptors.append(descriptor)
            directory_chain.append((parent_descriptor, component, opened))
            parent_descriptor = descriptor

        try:
            file_descriptor = os.open(
                parts[-1],
                secure_open_flags(),
                dir_fd=parent_descriptor,
            )
        except FileNotFoundError:
            return False, None, None
        present = True
        before = os.fstat(file_descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise OSError("고정 증거 경로는 일반 파일이어야 합니다.")
        if before.st_nlink != 1:
            raise OSError(hardlink_message)
        if before.st_size > max_bytes:
            raise OSError(oversize_message(max_bytes))

        chunks: list[bytes] = []
        total_bytes = 0
        while total_bytes <= max_bytes:
            chunk = os.read(file_descriptor, min(64 * 1024, max_bytes + 1 - total_bytes))
            if not chunk:
                break
            chunks.append(chunk)
            total_bytes += len(chunk)
        if total_bytes > max_bytes:
            raise OSError(oversize_message(max_bytes))
        after = os.fstat(file_descriptor)
        if stat_identity(before) != stat_identity(after):
            raise OSError("파일이 읽는 중 변경되었습니다.")

        current_descriptor = os.open(
            parts[-1],
            secure_open_flags(),
            dir_fd=parent_descriptor,
        )
        try:
            if stat_identity(after) != stat_identity(os.fstat(current_descriptor)):
                raise OSError("고정 파일 경로가 읽는 중 교체되었습니다.")
        finally:
            os.close(current_descriptor)

        for parent, component, expected in directory_chain:
            current_directory = os.open(
                component,
                secure_open_flags(directory=True),
                dir_fd=parent,
            )
            try:
                if stat_identity(expected) != stat_identity(os.fstat(current_directory)):
                    raise OSError("고정 디렉터리 경로가 읽는 중 교체되었습니다.")
            finally:
                os.close(current_directory)
        if stat_identity(root_opened) != stat_identity(repository_root.lstat()):
            raise OSError("저장소 루트가 읽는 중 교체되었습니다.")
        return True, b"".join(chunks), None
    except OSError as error:
        return (
            present,
            None,
            f"고정 경로를 안전하게 읽을 수 없습니다: {safe_os_error_message(error)}",
        )
    finally:
        if file_descriptor >= 0:
            os.close(file_descriptor)
        for descriptor in reversed(directory_descriptors):
            os.close(descriptor)
        if root_descriptor >= 0:
            os.close(root_descriptor)


def oversize_message(max_bytes: int) -> str:
    """크기 한도 초과를 알리는 고정 문구. 호출자가 다른 읽기 실패와 구분할 때도 쓴다."""

    return f"파일이 {max_bytes}바이트 한도를 초과합니다."


def secure_open_flags(*, directory: bool = False) -> int:
    """no-follow descriptor 열기에 필요한 flag를 돌려주고, 지원하지 않는 환경에서는 거부한다."""

    no_follow = getattr(os, "O_NOFOLLOW", None)
    directory_flag = getattr(os, "O_DIRECTORY", None)
    non_block = getattr(os, "O_NONBLOCK", None)
    if (
        not isinstance(no_follow, int)
        or not isinstance(directory_flag, int)
        or not isinstance(non_block, int)
        or os.open not in os.supports_dir_fd
    ):
        raise OSError("안전한 descriptor 기반 파일 열기를 지원하지 않는 환경입니다.")
    flags = os.O_RDONLY | no_follow | getattr(os, "O_CLOEXEC", 0)
    return flags | directory_flag if directory else flags | non_block


def safe_os_error_message(error: OSError) -> str:
    """절대경로를 포함할 수 있는 filename은 버리고 안전한 오류 설명만 반환한다."""

    if error.filename is not None or error.filename2 is not None:
        return error.strerror or "운영체제 경로 검사가 실패했습니다."
    return str(error)


def stat_identity(status_result: os.stat_result) -> tuple[int, ...]:
    """읽는 동안 같은 객체였는지 비교할 identity를 돌려준다.

    일반 파일은 내용 변경까지 잡도록 크기·시각·link 수를 포함한다. 디렉터리는 장치·inode·
    종류만 비교한다. 디렉터리의 크기·mtime·ctime·link 수는 무관한 항목이 하나 생기기만 해도
    바뀌므로, 포함하면 교체되지 않은 디렉터리를 교체된 것으로 오판한다.
    """

    if stat.S_ISDIR(status_result.st_mode):
        return (
            status_result.st_dev,
            status_result.st_ino,
            stat.S_IFMT(status_result.st_mode),
        )
    return (
        status_result.st_dev,
        status_result.st_ino,
        status_result.st_mode,
        status_result.st_size,
        status_result.st_mtime_ns,
        status_result.st_ctime_ns,
        status_result.st_nlink,
    )
