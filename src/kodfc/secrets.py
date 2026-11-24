"""제공처 인증키 조회와 보관.

키는 환경변수를 먼저 보고, 없으면 사용자 설정 폴더의 ``secrets.toml``(소유자만 읽기)을 본다.
키 값은 MCP 응답·오류·로그에 쓰지 않는다. 이 모듈의 ``status``는 설정 여부와 출처만 돌려준다.
"""

from __future__ import annotations

import json
import os
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from kodfc.errors import KODFCError

SECRET_ENV_NAMES: Final[dict[str, tuple[str, ...]]] = {
    "data-go-kr": ("KODFC_DATA_GO_KR_KEY", "DATA_GO_KR_KEY"),
    "aihub": ("KODFC_AIHUB_KEY", "AIHUB_APIKEY", "AIHUB_API_KEY"),
    "kosis": ("KODFC_KOSIS_KEY", "KOSIS_API_KEY"),
    "huggingface": ("KODFC_HF_TOKEN", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"),
}
KEY_ISSUE_URLS: Final[dict[str, str]] = {
    "data-go-kr": "https://www.data.go.kr/ugs/selectPublicDataUseGuideView.do",
    "aihub": "https://aihub.or.kr/devsport/apishell/list.do?currMenu=403&topMenu=100",
    "kosis": "https://kosis.kr/openapi/",
    "huggingface": "https://huggingface.co/settings/tokens",
}
MAX_SECRET_LENGTH: Final[int] = 4096
_SECRETS_FILE_NAME: Final[str] = "secrets.toml"
_MAX_SECRETS_FILE_BYTES: Final[int] = 64 * 1024


@dataclass(frozen=True, slots=True)
class SecretStatus:
    """키 값 없이 설정 여부와 출처만 담는다."""

    provider: str
    configured: bool
    source: str | None
    env_names: tuple[str, ...]
    issue_url: str

    def to_dict(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "configured": self.configured,
            "source": self.source,
            "env_names": list(self.env_names),
            "issue_url": self.issue_url,
        }


def default_config_dir(env: Mapping[str, str] | None = None) -> Path:
    """``KODFC_CONFIG_DIR``, ``XDG_CONFIG_HOME/kodfc``, ``~/.config/kodfc`` 순서로 고른다."""

    values = os.environ if env is None else env
    explicit = values.get("KODFC_CONFIG_DIR")
    if explicit:
        return Path(explicit).expanduser()
    xdg = values.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg).expanduser() / "kodfc"
    return Path.home() / ".config" / "kodfc"


class SecretStore:
    """환경변수와 사용자 설정 파일에서 제공처 키를 찾는다."""

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        config_dir: Path | None = None,
    ) -> None:
        self._env: Mapping[str, str] = os.environ if env is None else env
        self._path = (config_dir or default_config_dir(self._env)) / _SECRETS_FILE_NAME

    @property
    def path(self) -> Path:
        return self._path

    def get(self, provider: str) -> str | None:
        """키를 돌려준다. 호출자는 이 값을 응답·오류·로그에 넣지 않는다."""

        _check_provider(provider)
        for name in SECRET_ENV_NAMES[provider]:
            value = self._env.get(name, "").strip()
            if value:
                return value
        return self._read_file().get(provider)

    def require(self, provider: str) -> str:
        value = self.get(provider)
        if value is None:
            names = " 또는 ".join(SECRET_ENV_NAMES[provider][:2])
            raise KODFCError(
                f"PROVIDER_AUTH_REQUIRED: {provider} 인증키가 설정되지 않았습니다. 터미널에서 "
                f"`kodfc auth set {provider}`를 실행하거나 환경변수 {names}를 설정하세요. "
                "키를 대화에 붙여 넣지 마세요."
            )
        return value

    def status(self) -> list[SecretStatus]:
        stored = self._read_file()
        result = []
        for provider, names in SECRET_ENV_NAMES.items():
            source: str | None = None
            if any(self._env.get(name, "").strip() for name in names):
                source = "env"
            elif provider in stored:
                source = "file"
            result.append(
                SecretStatus(
                    provider=provider,
                    configured=source is not None,
                    source=source,
                    env_names=names,
                    issue_url=KEY_ISSUE_URLS[provider],
                )
            )
        return result

    def set(self, provider: str, value: str) -> None:
        """키를 설정 파일에 저장한다(파일 권한 0600)."""

        _check_provider(provider)
        cleaned = value.strip()
        printable = cleaned.isprintable() and cleaned.encode("utf-8", "ignore").decode() == cleaned
        if not cleaned or len(cleaned) > MAX_SECRET_LENGTH or not printable:
            raise KODFCError("INVALID_SECRET: 인증키가 비어 있거나 형식이 올바르지 않습니다.")
        stored = self._read_file()
        stored[provider] = cleaned
        self._write_file(stored)

    def remove(self, provider: str) -> bool:
        _check_provider(provider)
        stored = self._read_file()
        if provider not in stored:
            return False
        del stored[provider]
        self._write_file(stored)
        return True

    def _read_file(self) -> dict[str, str]:
        try:
            status = self._path.lstat()
        except FileNotFoundError:
            return {}
        except OSError as error:
            raise KODFCError("SECRETS_FILE_UNREADABLE: 키 설정 파일을 읽을 수 없습니다.") from error
        if not stat.S_ISREG(status.st_mode) or status.st_size > _MAX_SECRETS_FILE_BYTES:
            raise KODFCError(
                "SECRETS_FILE_UNSAFE: 키 설정 파일이 일반 파일이 아니거나 너무 큽니다."
            )
        if os.name == "posix" and status.st_mode & 0o077:
            raise KODFCError(
                "SECRETS_FILE_UNSAFE: 키 설정 파일을 다른 사용자가 읽을 수 있습니다. "
                "`chmod 600`으로 권한을 줄인 뒤 다시 시도하세요."
            )
        try:
            document = tomllib.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            raise KODFCError(
                "SECRETS_FILE_INVALID: 키 설정 파일 형식이 올바르지 않습니다."
            ) from error
        return {
            provider: value.strip()
            for provider, value in document.items()
            if provider in SECRET_ENV_NAMES and isinstance(value, str) and value.strip()
        }

    def _write_file(self, values: Mapping[str, str]) -> None:
        lines = ["# KODFC 제공처 인증키. 이 파일을 공유하거나 저장소에 넣지 마세요."]
        # JSON 문자열은 TOML 기본 문자열과 같은 이스케이프를 쓴다. 다만 JSON의 대리 문자 쌍
        # 표기(\ud83d\ude00)는 TOML에서 쓸 수 없으므로 ASCII 밖 글자는 그대로 적는다.
        lines.extend(
            f"{json.dumps(key)} = {json.dumps(values[key], ensure_ascii=False)}"
            for key in sorted(values)
        )
        payload = ("\n".join(lines) + "\n").encode("utf-8")
        temporary = self._path.with_name(self._path.name + ".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.fchmod(descriptor, 0o600) if hasattr(os, "fchmod") else None
                os.write(descriptor, payload)
            finally:
                os.close(descriptor)
            os.replace(temporary, self._path)
        except OSError as error:
            raise KODFCError("SECRETS_FILE_UNWRITABLE: 키 설정 파일을 쓸 수 없습니다.") from error


def _check_provider(provider: str) -> None:
    if provider not in SECRET_ENV_NAMES:
        known = ", ".join(SECRET_ENV_NAMES)
        raise KODFCError(f"UNKNOWN_PROVIDER: 지원하는 제공처는 {known}입니다.")
