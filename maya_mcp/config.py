"""Settings for the Maya MCP server, read from environment variables.

A .env file is loaded if present: first maya_mcp/.env, then the folder above it (mcp/.env in a
checkout). Real environment variables always win over the file, and the first file to set a name
wins over the second.

Only MAYA_API_KEY is required. Maya sends each paper's text to an OpenAI-compatible model to find
its terms, and it uses the key of whoever runs the server for that.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_here = Path(__file__).resolve().parent
_load_dotenv(_here / ".env")
_load_dotenv(_here.parent / ".env")

DEFAULT_BASE_URL = "https://flash.luminal.cloud/v1"
DEFAULT_MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1017"


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() not in ("0", "false", "no", "off")


def _number(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    api_key: str
    base_url: str
    model: str
    decision_model: str | None
    timeout: float
    ocr: bool
    max_pdf_bytes: int
    output_root: Path

    @classmethod
    def from_env(cls) -> "Settings":
        output = os.environ.get("MAYA_OUTPUT_DIR", "").strip()
        return cls(
            api_key=os.environ.get("MAYA_API_KEY", "").strip(),
            base_url=os.environ.get("MAYA_BASE_URL", "").strip() or DEFAULT_BASE_URL,
            model=os.environ.get("MAYA_MODEL", "").strip() or DEFAULT_MODEL,
            decision_model=os.environ.get("MAYA_DECISION_MODEL", "").strip() or None,
            timeout=_number("MAYA_TIMEOUT", 120),
            ocr=_flag("MAYA_OCR", True),
            max_pdf_bytes=int(_number("MAYA_MAX_PDF_MB", 50) * 1024 * 1024),
            output_root=Path(output).expanduser() if output else Path.home() / "maya-output",
        )
