"""3-tier OCR service for Korean card approval/history screenshots.

Tier 1: Gemini Vision REST API (optional, when GEMINI_API_KEY env var is set)
Tier 2: macOS native Apple Vision CLI (`backend/mac_ocr.swift`, compiled on demand)
Tier 3: Tesseract OCR + Pillow preprocessing (Linux / Render Docker & fallback)
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
MAC_OCR_SWIFT_PATH = BACKEND_DIR / "mac_ocr.swift"
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"

_COMPILE_LOCK = threading.Lock()


def _find_swiftc() -> str | None:
    if sys.platform != "darwin":
        return None
    if os.path.isfile("/usr/bin/swiftc") and os.access("/usr/bin/swiftc", os.X_OK):
        return "/usr/bin/swiftc"
    return shutil.which("swiftc")


def _find_tesseract() -> str | None:
    return shutil.which("tesseract")


def get_ocr_capabilities(data_dir: Path | str | None = None) -> dict[str, Any]:
    """Report available OCR engines in priority order."""
    engines: list[str] = []
    if (os.environ.get("GEMINI_API_KEY") or "").strip():
        engines.append("gemini_vision")
    if _find_swiftc() and MAC_OCR_SWIFT_PATH.is_file():
        engines.append("macos_vision")
    if _find_tesseract():
        engines.append("tesseract")
    return {
        "available": bool(engines),
        "engine": engines[0] if engines else "none",
        "engines": engines,
    }


def _guess_image_ext(filename: str = "", mime_type: str = "", image_bytes: bytes = b"") -> str:
    ext = Path(filename).suffix.lower() if filename else ""
    if ext in (".png", ".jpg", ".jpeg", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tif", ".tiff"):
        return ext

    mt = (mime_type or "").split(";", 1)[0].strip().lower()
    mime_map = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/heic": ".heic",
        "image/heif": ".heif",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "image/bmp": ".bmp",
        "image/tiff": ".tiff",
    }
    if mt in mime_map:
        return mime_map[mt]

    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP":
        return ".webp"
    if b"ftypheic" in image_bytes[:32] or b"ftypheix" in image_bytes[:32]:
        return ".heic"
    return ".png"


def _guess_mime_type(filename: str = "", mime_type: str = "", image_bytes: bytes = b"") -> str:
    mt = (mime_type or "").split(";", 1)[0].strip().lower()
    if mt.startswith("image/"):
        return mt
    ext = _guess_image_ext(filename, mime_type, image_bytes)
    ext_map = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".heic": "image/heic",
        ".heif": "image/heif",
        ".gif": "image/gif",
    }
    return ext_map.get(ext, "image/png")


# ------------------------------------------------------------------
# Tier 1: Gemini Vision REST API (optional)
# ------------------------------------------------------------------
def _extract_via_gemini(image_bytes: bytes, filename: str = "", mime_type: str = "") -> str | None:
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None

    model = (os.environ.get("GEMINI_OCR_MODEL") or "gemini-2.5-flash").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    resolved_mime = _guess_mime_type(filename, mime_type, image_bytes)
    b64_data = base64.b64encode(image_bytes).decode("ascii")

    prompt = (
        "이 이미지는 한국 카드 승인 문자 또는 카드사 이용내역 스크린샷입니다. "
        "이미지에 보이는 모든 한국어/영문/숫자 텍스트를 줄바꿈을 유지하여 있는 그대로 정확히 옮겨 적어주세요. "
        "설명이나 마크다운 코드블록 없이 원문 텍스트만 출력하세요."
    )
    body = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": resolved_mime, "data": b64_data}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.0},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20.0) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        candidates = data.get("candidates") or []
        if not candidates:
            return None
        parts = (candidates[0].get("content") or {}).get("parts") or []
        texts = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and p.get("text")]
        joined = "\n".join(texts).strip()
        return joined if joined else None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, KeyError, IndexError):
        return None


# ------------------------------------------------------------------
# Tier 2: macOS Native Apple Vision Swift CLI
# ------------------------------------------------------------------
def _ensure_mac_ocr_binary(data_dir: Path | str | None = None) -> Path:
    swiftc = _find_swiftc()
    if not swiftc:
        raise RuntimeError("macOS swiftc 컴파일러를 찾을 수 없습니다.")
    if not MAC_OCR_SWIFT_PATH.is_file():
        raise RuntimeError(f"mac_ocr.swift 소스 파일이 없습니다: {MAC_OCR_SWIFT_PATH}")

    # Prefer shared project data/mac_ocr so isolated temp-DB tests reuse the compiled binary instantly.
    target_dir = DEFAULT_DATA_DIR
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        target_dir = Path(data_dir) if data_dir is not None else Path(tempfile.gettempdir())
        target_dir.mkdir(parents=True, exist_ok=True)
    binary_path = target_dir / "mac_ocr"

    with _COMPILE_LOCK:
        need_compile = True
        if binary_path.is_file() and os.access(binary_path, os.X_OK):
            try:
                if binary_path.stat().st_mtime >= MAC_OCR_SWIFT_PATH.stat().st_mtime:
                    need_compile = False
            except OSError:
                need_compile = True

        if need_compile:
            tmp_bin = target_dir / f"mac_ocr.tmp.{os.getpid()}"
            module_cache = target_dir / ".swift_module_cache"
            module_cache.mkdir(parents=True, exist_ok=True)
            try:
                proc = subprocess.run(
                    [
                        swiftc,
                        "-O",
                        "-module-cache-path",
                        str(module_cache),
                        str(MAC_OCR_SWIFT_PATH),
                        "-o",
                        str(tmp_bin),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=60.0,
                    check=False,
                )
                if proc.returncode != 0:
                    err_msg = (proc.stderr or proc.stdout or "").strip()
                    raise RuntimeError(f"mac_ocr.swift 컴파일 실패: {err_msg}")
                os.replace(tmp_bin, binary_path)
            finally:
                if tmp_bin.exists():
                    try:
                        tmp_bin.unlink()
                    except OSError:
                        pass

    return binary_path


def _extract_via_macos_vision(
    image_bytes: bytes,
    filename: str = "",
    mime_type: str = "",
    data_dir: Path | str | None = None,
) -> str:
    binary_path = _ensure_mac_ocr_binary(data_dir=data_dir)
    ext = _guess_image_ext(filename, mime_type, image_bytes)

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
            tf.write(image_bytes)
            tmp_path = tf.name

        proc = subprocess.run(
            [str(binary_path), tmp_path],
            capture_output=True,
            text=True,
            timeout=35.0,
            check=False,
        )
        if proc.returncode != 0:
            err_msg = (proc.stderr or "").strip() or f"exit code {proc.returncode}"
            raise RuntimeError(f"Apple Vision OCR 실행 오류: {err_msg}")
        return (proc.stdout or "").strip()
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


# ------------------------------------------------------------------
# Tier 3: Tesseract OCR + Pillow Preprocessing (Linux / Render)
# ------------------------------------------------------------------
def _preprocess_for_tesseract(src_path: str) -> str:
    """Optionally preprocess image via Pillow (EXIF orient, dark-mode invert, upscale, autocontrast)."""
    try:
        from PIL import Image, ImageOps, ImageStat  # type: ignore[import-not-found]
    except ImportError:
        return src_path

    try:
        with Image.open(src_path) as img:
            img = ImageOps.exif_transpose(img)
            gray = img.convert("L")

            # Auto-invert dark-mode screenshots (white text on dark background)
            mean_brightness = ImageStat.Stat(gray).mean[0]
            if mean_brightness < 110.0:
                gray = ImageOps.invert(gray)

            # Upscale narrow screenshots 2x for crisper Korean glyphs (capped for 512MB RAM safety)
            w, h = gray.size
            if w > 0 and w < 1200:
                scale = min(2.0, 2200.0 / max(w, h))
                if scale > 1.05:
                    new_w = max(1, int(round(w * scale)))
                    new_h = max(1, int(round(h * scale)))
                    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
                    gray = gray.resize((new_w, new_h), resample)

            gray = ImageOps.autocontrast(gray)

            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                out_path = tf.name
            gray.save(out_path, format="PNG")
            return out_path
    except Exception:
        return src_path


def _extract_via_tesseract(image_bytes: bytes, filename: str = "", mime_type: str = "") -> str:
    tesseract_bin = _find_tesseract()
    if not tesseract_bin:
        raise RuntimeError("tesseract OCR 바이너리를 찾을 수 없습니다.")

    ext = _guess_image_ext(filename, mime_type, image_bytes)
    raw_tmp: str | None = None
    prep_tmp: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
            tf.write(image_bytes)
            raw_tmp = tf.name

        prep_tmp = _preprocess_for_tesseract(raw_tmp)

        last_err = ""
        for lang in ("kor+eng", "kor", "eng"):
            proc = subprocess.run(
                [tesseract_bin, prep_tmp, "stdout", "-l", lang, "--oem", "1", "--psm", "6"],
                capture_output=True,
                text=True,
                timeout=25.0,
                check=False,
            )
            if proc.returncode == 0:
                return (proc.stdout or "").strip()
            last_err = (proc.stderr or "").strip()

        raise RuntimeError(f"Tesseract OCR 실행 실패: {last_err}")
    finally:
        for path in (prep_tmp, raw_tmp):
            if path and os.path.exists(path):
                try:
                    os.unlink(path)
                except OSError:
                    pass


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------
def extract_text_from_image(
    image_bytes: bytes,
    filename: str = "",
    mime_type: str = "",
    data_dir: Path | str | None = None,
) -> tuple[str, str]:
    """Extract raw text from image bytes using the best available OCR tier.

    Returns (extracted_text, engine_name).
    """
    if not image_bytes:
        raise ValueError("이미지 데이터가 비어 있습니다.")

    errors: list[str] = []

    # Tier 1: Gemini Vision (optional if GEMINI_API_KEY is configured)
    if (os.environ.get("GEMINI_API_KEY") or "").strip():
        text = _extract_via_gemini(image_bytes, filename=filename, mime_type=mime_type)
        if text is not None:
            return text, "gemini_vision"
        errors.append("gemini_vision: 호출 실패")

    # Tier 2: macOS Apple Vision
    if _find_swiftc() and MAC_OCR_SWIFT_PATH.is_file():
        try:
            text = _extract_via_macos_vision(
                image_bytes,
                filename=filename,
                mime_type=mime_type,
                data_dir=data_dir,
            )
            return text, "macos_vision"
        except Exception as exc:
            errors.append(f"macos_vision: {exc}")

    # Tier 3: Tesseract OCR (Render Linux Docker & fallback)
    if _find_tesseract():
        try:
            text = _extract_via_tesseract(image_bytes, filename=filename, mime_type=mime_type)
            return text, "tesseract"
        except Exception as exc:
            errors.append(f"tesseract: {exc}")

    detail = " / ".join(errors) if errors else "사용 가능한 OCR 엔진이 없습니다."
    raise RuntimeError(f"이미지 문자 인식(OCR)에 실패했습니다: {detail}")


def extract_transactions_from_image(
    image_bytes: bytes,
    filename: str = "",
    mime_type: str = "",
    received_at: str | None = None,
    data_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Run OCR on an image and extract 0..N Korean card transactions via parse_multi_card_sms."""
    from backend.sms_parser import parse_multi_card_sms

    try:
        raw_text, engine = extract_text_from_image(
            image_bytes,
            filename=filename,
            mime_type=mime_type,
            data_dir=data_dir,
        )
    except Exception as exc:
        return {
            "ok": False,
            "engine": "none",
            "raw_text": "",
            "items": [],
            "error": str(exc),
        }

    parsed_items = parse_multi_card_sms(raw_text, received_at=received_at)
    return {
        "ok": True,
        "engine": engine,
        "raw_text": raw_text,
        "items": parsed_items,
        "error": None,
    }
