"""3-tier OCR service for Korean card approval/history screenshots.

Tier 1: Gemini Vision REST API (optional, when GEMINI_API_KEY env var is set)
Tier 2: macOS native Apple Vision CLI (`backend/mac_ocr.swift`, compiled on demand)
Tier 3: Tesseract OCR (TSV visual-row reconstruction + tall-image tiling + multi-pass)
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import statistics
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
        "이미지에 보이는 모든 한국어/영문/숫자 텍스트를 위에서 아래로, 같은 줄의 왼쪽(가맹점)과 오른쪽(금액)을 "
        "한 줄로 묶어 줄바꿈을 유지하여 정확히 옮겨 적어주세요. "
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
# Tier 3: Tesseract OCR (TSV Visual-Row Reconstruction + Tiling + Multi-Pass)
# ------------------------------------------------------------------
def _reconstruct_lines_from_tsv(tsv_text: str) -> str:
    """Reconstruct visual horizontal rows from Tesseract TSV word bounding boxes.

    Clusters tokens sharing the same vertical band (e.g., left-aligned merchant name
    and right-aligned KRW amount) and sorts each row left-to-right.
    """
    if not tsv_text:
        return ""

    tokens: list[tuple[int, int, int, int, float, str]] = []
    lines_raw = tsv_text.splitlines()
    for idx, raw_line in enumerate(lines_raw):
        if not raw_line.strip():
            continue
        cols = raw_line.split("\t")
        if idx == 0 and cols[0].strip().lower() == "level":
            continue
        if len(cols) < 12:
            continue
        word = cols[11].strip()
        if not word:
            continue
        try:
            left = int(float(cols[6]))
            top = int(float(cols[7]))
            width = int(float(cols[8]))
            height = int(float(cols[9]))
            conf = float(cols[10])
        except ValueError:
            continue
        if conf < 0:
            continue
        # Drop single stray punctuation artifacts with very low confidence
        if conf < 15 and len(word) == 1 and not (word.isalnum() or "가" <= word <= "힣"):
            continue
        mid_y = top + (height / 2.0)
        tokens.append((left, top, width, height, mid_y, word))

    if not tokens:
        return ""

    heights = [t[3] for t in tokens if t[3] > 0]
    median_h = float(statistics.median(heights)) if heights else 20.0
    line_tol = max(10.0, 0.65 * median_h)

    # Sort top-to-bottom by mid_y, then left-to-right
    tokens.sort(key=lambda t: (t[4], t[0]))

    visual_lines: list[list[tuple[int, int, int, int, float, str]]] = []
    for tok in tokens:
        placed = False
        for line in visual_lines:
            avg_mid_y = sum(item[4] for item in line) / len(line)
            if abs(tok[4] - avg_mid_y) <= line_tol:
                line.append(tok)
                placed = True
                break
        if not placed:
            visual_lines.append([tok])

    # Sort lines top-to-bottom by average mid_y, words inside each line left-to-right
    visual_lines.sort(key=lambda line: sum(item[4] for item in line) / len(line))

    reconstructed: list[str] = []
    for line in visual_lines:
        line.sort(key=lambda item: item[0])
        reconstructed.append(" ".join(item[5] for item in line))
    return "\n".join(reconstructed).strip()


def _slice_tall_image_bounds(
    height: int,
    tile_height: int = 2200,
    overlap: int = 240,
    tall_threshold: int = 2600,
) -> list[tuple[int, int]]:
    """Compute overlapping vertical strip (y0, y1) bounds for tall scrolling screenshots."""
    h = max(0, int(height))
    if h == 0:
        return []
    if h <= tall_threshold:
        return [(0, h)]

    safe_tile = max(200, int(tile_height))
    safe_overlap = max(0, min(int(overlap), safe_tile // 2))
    step = max(1, safe_tile - safe_overlap)

    bounds: list[tuple[int, int]] = []
    y0 = 0
    while y0 < h:
        y1 = min(h, y0 + safe_tile)
        bounds.append((y0, y1))
        if y1 >= h:
            break
        y0 += step
    return bounds


def _slice_tall_image(
    img: Any,
    tile_height: int = 2200,
    overlap: int = 240,
    tall_threshold: int = 2600,
) -> list[Any]:
    """Slice a tall Pillow Image (height > 2600) into overlapping vertical tiles."""
    w, h = img.size
    bounds = _slice_tall_image_bounds(h, tile_height=tile_height, overlap=overlap, tall_threshold=tall_threshold)
    if len(bounds) <= 1:
        return [img]
    return [img.crop((0, y0, w, y1)) for y0, y1 in bounds]


def _estimate_background_luminance(gray_img: Any) -> float:
    """Estimate background brightness from border & sampled grid pixels (more accurate than naive mean)."""
    w, h = gray_img.size
    if w <= 0 or h <= 0:
        return 255.0

    samples: list[int] = []
    # Sample left/right/top/bottom border strips
    step_x = max(1, w // 30)
    step_y = max(1, h // 40)
    margin_x = min(12, max(1, w // 20))
    margin_y = min(12, max(1, h // 20))

    for x in range(0, w, step_x):
        samples.append(int(gray_img.getpixel((x, min(margin_y, h - 1)))))
        samples.append(int(gray_img.getpixel((x, max(0, h - 1 - margin_y)))))
    for y in range(0, h, step_y):
        samples.append(int(gray_img.getpixel((min(margin_x, w - 1), y))))
        samples.append(int(gray_img.getpixel((max(0, w - 1 - margin_x), y))))
    # Also include a coarse interior grid sample
    for y in range(step_y, h, step_y * 2):
        for x in range(step_x, w, step_x * 2):
            samples.append(int(gray_img.getpixel((x, y))))

    return float(statistics.median(samples)) if samples else 255.0


def _preprocess_tile_image(tile_img: Any, invert: bool) -> Any:
    """Preprocess a single grayscale Pillow tile: invert if dark, upscale by width, autocontrast & sharpen."""
    from PIL import Image, ImageFilter, ImageOps  # type: ignore[import-not-found]

    gray = tile_img.convert("L")
    if invert:
        gray = ImageOps.invert(gray)

    # Upscale by WIDTH only (never capped by tall height!) so narrow/tall iPhone screenshots stay crisp.
    w, h = gray.size
    if w > 0 and w < 1400:
        scale = min(2.0, 1800.0 / float(w))
        if scale > 1.05:
            new_w = max(1, int(round(w * scale)))
            new_h = max(1, int(round(h * scale)))
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
            gray = gray.resize((new_w, new_h), resample)

    gray = ImageOps.autocontrast(gray, cutoff=1)
    gray = gray.filter(ImageFilter.SHARPEN)
    return gray


def _prepare_tesseract_tiles(
    src_path: str,
    invert_override: bool | None = None,
) -> tuple[list[str], bool]:
    """Slice tall images and preprocess tiles to temporary PNGs.

    Returns (list_of_temp_tile_paths, was_inverted).
    """
    try:
        from PIL import Image, ImageOps  # type: ignore[import-not-found]
    except ImportError:
        return [src_path], False

    tile_paths: list[str] = []
    try:
        with Image.open(src_path) as img:
            img = ImageOps.exif_transpose(img)
            gray_full = img.convert("L")
            bg_lum = _estimate_background_luminance(gray_full)
            should_invert = (bg_lum < 120.0) if invert_override is None else bool(invert_override)

            tiles = _slice_tall_image(gray_full, tile_height=2200, overlap=240)
            for tile in tiles:
                proc_tile = _preprocess_tile_image(tile, invert=should_invert)
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                    out_path = tf.name
                proc_tile.save(out_path, format="PNG")
                tile_paths.append(out_path)
            return tile_paths, should_invert
    except Exception:
        for p in tile_paths:
            if os.path.exists(p):
                try:
                    os.unlink(p)
                except OSError:
                    pass
        return [src_path], False


def _preprocess_for_tesseract(src_path: str, invert_override: bool | None = None) -> str:
    """Preprocess a single image path for Tesseract (backwards-compatible single-path helper)."""
    tile_paths, _ = _prepare_tesseract_tiles(src_path, invert_override=invert_override)
    if not tile_paths:
        return src_path
    # Clean any extra tiles if caller only asked for first
    for extra in tile_paths[1:]:
        if extra != src_path and os.path.exists(extra):
            try:
                os.unlink(extra)
            except OSError:
                pass
    return tile_paths[0]


def _run_tesseract_tsv(img_path: str, psm: int = 6) -> str:
    """Run Tesseract in TSV mode and reconstruct crisp visual horizontal rows."""
    tesseract_bin = _find_tesseract()
    if not tesseract_bin:
        raise RuntimeError("tesseract OCR 바이너리를 찾을 수 없습니다.")

    last_err = ""
    for lang in ("kor+eng", "kor", "eng"):
        proc = subprocess.run(
            [tesseract_bin, img_path, "stdout", "-l", lang, "--oem", "1", "--psm", str(psm), "--dpi", "300", "tsv"],
            capture_output=True,
            text=True,
            timeout=25.0,
            check=False,
        )
        if proc.returncode == 0:
            return _reconstruct_lines_from_tsv(proc.stdout or "")
        last_err = (proc.stderr or "").strip()

    raise RuntimeError(f"Tesseract TSV OCR 실행 실패: {last_err}")


def _run_tesseract_plain(img_path: str, psm: int = 3) -> str:
    """Run Tesseract in plain text mode."""
    tesseract_bin = _find_tesseract()
    if not tesseract_bin:
        raise RuntimeError("tesseract OCR 바이너리를 찾을 수 없습니다.")

    last_err = ""
    for lang in ("kor+eng", "kor", "eng"):
        proc = subprocess.run(
            [tesseract_bin, img_path, "stdout", "-l", lang, "--oem", "1", "--psm", str(psm), "--dpi", "300"],
            capture_output=True,
            text=True,
            timeout=25.0,
            check=False,
        )
        if proc.returncode == 0:
            return (proc.stdout or "").strip()
        last_err = (proc.stderr or "").strip()

    raise RuntimeError(f"Tesseract OCR 실행 실패: {last_err}")


def _ocr_tiles_with_tesseract(tile_paths: list[str], mode: str, psm: int) -> str:
    chunks: list[str] = []
    for path in tile_paths:
        if mode == "tsv":
            txt = _run_tesseract_tsv(path, psm=psm)
        else:
            txt = _run_tesseract_plain(path, psm=psm)
        if txt:
            chunks.append(txt)
    return "\n".join(chunks).strip()


def _extract_via_tesseract(image_bytes: bytes, filename: str = "", mime_type: str = "") -> str:
    """Single-pass Tesseract extraction using vertical tiling + TSV visual-row reconstruction."""
    if not _find_tesseract():
        raise RuntimeError("tesseract OCR 바이너리를 찾을 수 없습니다.")

    ext = _guess_image_ext(filename, mime_type, image_bytes)
    raw_tmp: str | None = None
    tile_paths: list[str] = []
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
            tf.write(image_bytes)
            raw_tmp = tf.name

        tile_paths, _ = _prepare_tesseract_tiles(raw_tmp)
        return _ocr_tiles_with_tesseract(tile_paths, mode="tsv", psm=6)
    finally:
        for path in set(tile_paths + ([raw_tmp] if raw_tmp else [])):
            if path and os.path.exists(path):
                try:
                    os.unlink(path)
                except OSError:
                    pass


def _extract_transactions_via_tesseract_multipass(
    image_bytes: bytes,
    filename: str = "",
    mime_type: str = "",
    received_at: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Multi-pass Tesseract OCR picking the pass yielding the most valid card transactions."""
    from backend.sms_parser import parse_multi_card_sms

    if not _find_tesseract():
        raise RuntimeError("tesseract OCR 바이너리를 찾을 수 없습니다.")

    ext = _guess_image_ext(filename, mime_type, image_bytes)
    raw_tmp: str | None = None
    tile_paths: list[str] = []
    alt_tile_paths: list[str] = []
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
            tf.write(image_bytes)
            raw_tmp = tf.name

        tile_paths, was_inverted = _prepare_tesseract_tiles(raw_tmp)

        best_text = ""
        best_items: list[dict[str, Any]] = []

        def _consider(txt: str) -> None:
            nonlocal best_text, best_items
            items = parse_multi_card_sms(txt, received_at=received_at)
            if (len(items), len(txt)) > (len(best_items), len(best_text)):
                best_text = txt
                best_items = items

        # Pass 1: TSV visual-row reconstruction with PSM 6
        _consider(_ocr_tiles_with_tesseract(tile_paths, mode="tsv", psm=6))

        # Pass 2 & 3: If fewer than 2 items found, also try TSV PSM 4 (variable-size column) and plain PSM 3
        if len(best_items) < 2:
            _consider(_ocr_tiles_with_tesseract(tile_paths, mode="tsv", psm=4))
            _consider(_ocr_tiles_with_tesseract(tile_paths, mode="plain", psm=3))

        # Pass 4: If still 0 items found (dark/light header ambiguity), retry with flipped inversion
        if len(best_items) == 0:
            alt_tile_paths, _ = _prepare_tesseract_tiles(raw_tmp, invert_override=not was_inverted)
            _consider(_ocr_tiles_with_tesseract(alt_tile_paths, mode="tsv", psm=6))
            if len(best_items) == 0:
                _consider(_ocr_tiles_with_tesseract(alt_tile_paths, mode="tsv", psm=4))

        return best_text, best_items
    finally:
        cleanup = set(tile_paths + alt_tile_paths + ([raw_tmp] if raw_tmp else []))
        for path in cleanup:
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

    if not image_bytes:
        return {
            "ok": False,
            "engine": "none",
            "raw_text": "",
            "items": [],
            "error": "이미지 데이터가 비어 있습니다.",
        }

    # If Tier 3 Tesseract is the active engine (e.g. Render Linux Docker without GEMINI_API_KEY/swiftc),
    # run multi-pass TSV + tiling best-result selection directly!
    has_gemini = bool((os.environ.get("GEMINI_API_KEY") or "").strip())
    has_macos = bool(_find_swiftc() and MAC_OCR_SWIFT_PATH.is_file())

    if not has_gemini and not has_macos and _find_tesseract():
        try:
            raw_text, parsed_items = _extract_transactions_via_tesseract_multipass(
                image_bytes,
                filename=filename,
                mime_type=mime_type,
                received_at=received_at,
            )
            return {
                "ok": True,
                "engine": "tesseract",
                "raw_text": raw_text,
                "items": parsed_items,
                "error": None,
            }
        except Exception as exc:
            return {
                "ok": False,
                "engine": "none",
                "raw_text": "",
                "items": [],
                "error": str(exc),
            }

    try:
        raw_text, engine = extract_text_from_image(
            image_bytes,
            filename=filename,
            mime_type=mime_type,
            data_dir=data_dir,
        )
    except Exception as exc:
        # If Tier 1/2 failed but Tesseract is available, fall back to multi-pass Tesseract!
        if _find_tesseract():
            try:
                raw_text, parsed_items = _extract_transactions_via_tesseract_multipass(
                    image_bytes,
                    filename=filename,
                    mime_type=mime_type,
                    received_at=received_at,
                )
                return {
                    "ok": True,
                    "engine": "tesseract",
                    "raw_text": raw_text,
                    "items": parsed_items,
                    "error": None,
                }
            except Exception:
                pass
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
