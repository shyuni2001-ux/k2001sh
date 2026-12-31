"""Versioned Korean Year-End Tax Deduction policy store with hot-reload & remote sync."""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_INCOME_TAX_BRACKETS: list[dict[str, Any]] = [
    {"up_to": 14_000_000, "rate": 0.06, "progressive_deduction": 0, "label": "1,400만원 이하 (6.6%)"},
    {"up_to": 50_000_000, "rate": 0.15, "progressive_deduction": 1_260_000, "label": "5,000만원 이하 (16.5%)"},
    {"up_to": 88_000_000, "rate": 0.24, "progressive_deduction": 5_760_000, "label": "8,800만원 이하 (26.4%)"},
    {"up_to": 150_000_000, "rate": 0.35, "progressive_deduction": 15_440_000, "label": "1.5억원 이하 (38.5%)"},
    {"up_to": 300_000_000, "rate": 0.38, "progressive_deduction": 19_940_000, "label": "3억원 이하 (41.8%)"},
    {"up_to": 500_000_000, "rate": 0.40, "progressive_deduction": 25_940_000, "label": "5억원 이하 (44.0%)"},
    {"up_to": 1_000_000_000, "rate": 0.42, "progressive_deduction": 35_940_000, "label": "10억원 이하 (46.2%)"},
    {"up_to": None, "rate": 0.45, "progressive_deduction": 65_940_000, "label": "10억원 초과 (49.5%)"},
]

REQUIRED_RATE_KEYS = ("credit", "debit", "cash_receipt", "culture", "market", "transit")
REQUIRED_TIER_KEYS = ("base", "child_1_bonus", "child_2_plus_bonus", "extra_limit")


def _build_builtin_presets() -> dict[int, dict[str, Any]]:
    """Return built-in Korean statutory year-end tax deduction presets for 2024~2027."""
    base_brackets = copy.deepcopy(DEFAULT_INCOME_TAX_BRACKETS)
    return {
        2024: {
            "year": 2024,
            "version": "2024.1",
            "effective_date": "2024-01-01",
            "updated_at": "2024-01-01T00:00:00",
            "source_name": "2024년 귀속 조세특례제한법 (기본)",
            "min_spend_ratio": 0.25,
            "rates": {
                "credit": 0.15,
                "debit": 0.30,
                "cash_receipt": 0.30,
                "culture": 0.30,
                "market": 0.40,
                "transit": 0.40,
            },
            "culture_salary_cap": 70_000_000,
            "basic_limits": {
                "salary_threshold": 70_000_000,
                "under_or_equal": {
                    "base": 3_000_000,
                    "child_1_bonus": 0,
                    "child_2_plus_bonus": 0,
                    "extra_limit": 3_000_000,
                },
                "over": {
                    "base": 2_500_000,
                    "child_1_bonus": 0,
                    "child_2_plus_bonus": 0,
                    "extra_limit": 2_000_000,
                },
            },
            "local_tax_multiplier": 1.1,
            "income_tax_brackets": copy.deepcopy(base_brackets),
            "changelog": [
                {
                    "at": "2024-01-01",
                    "version": "2024.1",
                    "note": "2024년 귀속 법령 프리셋 (신용 15%, 체크·현금·문화 30%, 전통시장·대중교통 40%)",
                }
            ],
        },
        2025: {
            "year": 2025,
            "version": "2025.1",
            "effective_date": "2025-07-01",
            "updated_at": "2025-07-01T00:00:00",
            "source_name": "2025년 귀속 조세특례제한법 (체육시설 문화비 포함)",
            "min_spend_ratio": 0.25,
            "rates": {
                "credit": 0.15,
                "debit": 0.30,
                "cash_receipt": 0.30,
                "culture": 0.30,
                "market": 0.40,
                "transit": 0.40,
            },
            "culture_salary_cap": 70_000_000,
            "basic_limits": {
                "salary_threshold": 70_000_000,
                "under_or_equal": {
                    "base": 3_000_000,
                    "child_1_bonus": 0,
                    "child_2_plus_bonus": 0,
                    "extra_limit": 3_000_000,
                },
                "over": {
                    "base": 2_500_000,
                    "child_1_bonus": 0,
                    "child_2_plus_bonus": 0,
                    "extra_limit": 2_000_000,
                },
            },
            "local_tax_multiplier": 1.1,
            "income_tax_brackets": copy.deepcopy(base_brackets),
            "changelog": [
                {
                    "at": "2025-07-01",
                    "version": "2025.1",
                    "note": "2025년 귀속 법령 프리셋 (수영장·체력단련장 시설이용료 문화비 30% 확대 반영)",
                }
            ],
        },
        2026: {
            "year": 2026,
            "version": "2026.1",
            "effective_date": "2026-01-01",
            "updated_at": "2026-01-01T00:00:00",
            "source_name": "2026년 귀속 조세특례제한법 (자녀 가산한도 신설)",
            "min_spend_ratio": 0.25,
            "rates": {
                "credit": 0.15,
                "debit": 0.30,
                "cash_receipt": 0.30,
                "culture": 0.30,
                "market": 0.40,
                "transit": 0.40,
            },
            "culture_salary_cap": 70_000_000,
            "basic_limits": {
                "salary_threshold": 70_000_000,
                "under_or_equal": {
                    "base": 3_000_000,
                    "child_1_bonus": 500_000,
                    "child_2_plus_bonus": 1_000_000,
                    "extra_limit": 3_000_000,
                },
                "over": {
                    "base": 2_500_000,
                    "child_1_bonus": 250_000,
                    "child_2_plus_bonus": 500_000,
                    "extra_limit": 2_000_000,
                },
            },
            "local_tax_multiplier": 1.1,
            "income_tax_brackets": copy.deepcopy(base_brackets),
            "changelog": [
                {
                    "at": "2026-01-01",
                    "version": "2026.1",
                    "note": "2026년 귀속 법령 프리셋 (7천만원 이하 자녀1명 +50만/2명+ +100만, 초과 +25만/+50만 가산)",
                }
            ],
        },
        2027: {
            "year": 2027,
            "version": "2027.1",
            "effective_date": "2027-01-01",
            "updated_at": "2027-01-01T00:00:00",
            "source_name": "2027년 귀속 일몰 가정 프리셋 (대중교통 30%, 연장 시 즉시 수정)",
            "min_spend_ratio": 0.25,
            "rates": {
                "credit": 0.15,
                "debit": 0.30,
                "cash_receipt": 0.30,
                "culture": 0.30,
                "market": 0.40,
                "transit": 0.30,
            },
            "culture_salary_cap": 70_000_000,
            "basic_limits": {
                "salary_threshold": 70_000_000,
                "under_or_equal": {
                    "base": 3_000_000,
                    "child_1_bonus": 500_000,
                    "child_2_plus_bonus": 1_000_000,
                    "extra_limit": 3_000_000,
                },
                "over": {
                    "base": 2_500_000,
                    "child_1_bonus": 250_000,
                    "child_2_plus_bonus": 500_000,
                    "extra_limit": 2_000_000,
                },
            },
            "local_tax_multiplier": 1.1,
            "income_tax_brackets": copy.deepcopy(base_brackets),
            "changelog": [
                {
                    "at": "2027-01-01",
                    "version": "2027.1",
                    "note": "2027년 귀속 일몰 가정 프리셋 (대중교통 40%→30%; 특례 연장 시 정책 수정/동기화로 즉시 반영 가능)",
                }
            ],
        },
    }


BUILTIN_PRESETS: dict[int, dict[str, Any]] = _build_builtin_presets()


def _bump_version(current_version: str, year: int) -> str:
    parts = str(current_version or "").split(".")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return f"{parts[0]}.{int(parts[1]) + 1}"
    return f"{year}.2"


def _validate_ratio(value: Any, name: str) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name}은(는) 숫자여야 합니다.") from exc
    if num < 0.0 or num > 1.0:
        raise ValueError(f"{name}은(는) 0.0에서 1.0 사이의 비율이어야 합니다.")
    return round(num, 4)


def _validate_nonneg_int(value: Any, name: str) -> int:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name}은(는) 정수여야 합니다.") from exc
    if num < 0:
        raise ValueError(f"{name}은(는) 0 이상이어야 합니다.")
    return num


def _validate_brackets(brackets: Any) -> list[dict[str, Any]]:
    if not isinstance(brackets, list) or not brackets:
        raise ValueError("income_tax_brackets는 비어 있지 않은 리스트여야 합니다.")
    validated: list[dict[str, Any]] = []
    for idx, br in enumerate(brackets):
        if not isinstance(br, dict):
            raise ValueError(f"income_tax_brackets[{idx}]는 객체여야 합니다.")
        up_to_raw = br.get("up_to")
        up_to = None if up_to_raw is None else _validate_nonneg_int(up_to_raw, f"brackets[{idx}].up_to")
        rate = _validate_ratio(br.get("rate"), f"brackets[{idx}].rate")
        prog = _validate_nonneg_int(br.get("progressive_deduction", 0), f"brackets[{idx}].progressive_deduction")
        label = str(br.get("label") or "").strip()
        validated.append(
            {
                "up_to": up_to,
                "rate": rate,
                "progressive_deduction": prog,
                "label": label,
            }
        )
    return validated


def _apply_policy_patch(
    base: dict[str, Any],
    patch: dict[str, Any],
    year: int,
    default_note: str = "사용자 정책 수정",
) -> tuple[dict[str, Any], list[str]]:
    """Validate and merge patch onto a base policy dict, returning (new_policy, changed_fields)."""
    if not isinstance(patch, dict):
        raise ValueError("정책 수정 데이터는 JSON 객체여야 합니다.")

    updated = copy.deepcopy(base)
    updated["year"] = int(year)
    changed: list[str] = []

    if "min_spend_ratio" in patch and patch["min_spend_ratio"] is not None:
        val = _validate_ratio(patch["min_spend_ratio"], "min_spend_ratio")
        if val != updated["min_spend_ratio"]:
            changed.append(f"min_spend_ratio: {updated['min_spend_ratio']} -> {val}")
        updated["min_spend_ratio"] = val

    if "culture_salary_cap" in patch and patch["culture_salary_cap"] is not None:
        val = _validate_nonneg_int(patch["culture_salary_cap"], "culture_salary_cap")
        if val != updated["culture_salary_cap"]:
            changed.append(f"culture_salary_cap: {updated['culture_salary_cap']} -> {val}")
        updated["culture_salary_cap"] = val

    if "local_tax_multiplier" in patch and patch["local_tax_multiplier"] is not None:
        try:
            mult = float(patch["local_tax_multiplier"])
        except (TypeError, ValueError) as exc:
            raise ValueError("local_tax_multiplier는 숫자여야 합니다.") from exc
        if mult <= 0.0 or mult > 2.0:
            raise ValueError("local_tax_multiplier는 0 초과 2.0 이하의 값이어야 합니다.")
        mult = round(mult, 4)
        if mult != updated.get("local_tax_multiplier", 1.1):
            changed.append(f"local_tax_multiplier: {updated.get('local_tax_multiplier', 1.1)} -> {mult}")
        updated["local_tax_multiplier"] = mult

    if "rates" in patch and patch["rates"] is not None:
        rates_patch = patch["rates"]
        if not isinstance(rates_patch, dict):
            raise ValueError("rates는 객체여야 합니다.")
        for rk, rv in rates_patch.items():
            if rk not in REQUIRED_RATE_KEYS:
                raise ValueError(f"알 수 없는 공제율 키입니다: {rk}")
            val = _validate_ratio(rv, f"rates.{rk}")
            if val != updated["rates"].get(rk):
                changed.append(f"rates.{rk}: {updated['rates'].get(rk)} -> {val}")
            updated["rates"][rk] = val

    if "basic_limits" in patch and patch["basic_limits"] is not None:
        bl_patch = patch["basic_limits"]
        if not isinstance(bl_patch, dict):
            raise ValueError("basic_limits는 객체여야 합니다.")
        if "salary_threshold" in bl_patch and bl_patch["salary_threshold"] is not None:
            val = _validate_nonneg_int(bl_patch["salary_threshold"], "basic_limits.salary_threshold")
            if val != updated["basic_limits"]["salary_threshold"]:
                changed.append(
                    f"basic_limits.salary_threshold: {updated['basic_limits']['salary_threshold']} -> {val}"
                )
            updated["basic_limits"]["salary_threshold"] = val

        for tier_name in ("under_or_equal", "over"):
            if tier_name in bl_patch and bl_patch[tier_name] is not None:
                tier_patch = bl_patch[tier_name]
                if not isinstance(tier_patch, dict):
                    raise ValueError(f"basic_limits.{tier_name}는 객체여야 합니다.")
                for tk, tv in tier_patch.items():
                    if tk not in REQUIRED_TIER_KEYS:
                        raise ValueError(f"알 수 없는 한도 키입니다: basic_limits.{tier_name}.{tk}")
                    val = _validate_nonneg_int(tv, f"basic_limits.{tier_name}.{tk}")
                    old_val = updated["basic_limits"][tier_name].get(tk)
                    if val != old_val:
                        changed.append(f"basic_limits.{tier_name}.{tk}: {old_val} -> {val}")
                    updated["basic_limits"][tier_name][tk] = val

    if "income_tax_brackets" in patch and patch["income_tax_brackets"] is not None:
        updated["income_tax_brackets"] = _validate_brackets(patch["income_tax_brackets"])
        changed.append("income_tax_brackets updated")

    if "effective_date" in patch and patch["effective_date"] is not None:
        eff = str(patch["effective_date"]).strip()
        if eff and eff != updated.get("effective_date"):
            changed.append(f"effective_date: {updated.get('effective_date')} -> {eff}")
            updated["effective_date"] = eff

    if "source_name" in patch and patch["source_name"] is not None:
        src = str(patch["source_name"]).strip()
        if src and src != updated.get("source_name"):
            changed.append(f"source_name: {updated.get('source_name')} -> {src}")
            updated["source_name"] = src

    explicit_version = str(patch.get("version") or "").strip()
    if explicit_version and explicit_version != updated.get("version"):
        new_version = explicit_version
    else:
        new_version = _bump_version(updated.get("version", f"{year}.1"), year)

    now_iso = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    updated["version"] = new_version
    updated["updated_at"] = now_iso

    note = str(patch.get("note") or patch.get("changelog_note") or "").strip()
    if not note:
        note = ", ".join(changed[:4]) if changed else default_note

    changelog = list(updated.get("changelog") or [])
    changelog.insert(
        0,
        {
            "at": now_iso,
            "version": new_version,
            "note": note,
        },
    )
    updated["changelog"] = changelog[:20]

    return updated, changed


class TaxPolicyStore:
    """Thread-safe DB + JSON-backed policy store with automatic mtime hot-reload."""

    def __init__(self, policy_path: str | Path = "data/tax_policies.json", db: Any | None = None) -> None:
        self.policy_path = Path(policy_path)
        self.db = db
        try:
            self.policy_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self._lock = threading.RLock()
        self._policies: dict[int, dict[str, Any]] = {}
        self._file_sig: tuple[int, int] | None = None
        self._ensure_initialized()

    def _get_file_sig(self) -> tuple[int, int] | None:
        try:
            st = os.stat(self.policy_path)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    @staticmethod
    def _merge_policy_map(
        target: dict[int, dict[str, Any]],
        source_map: dict[Any, Any],
    ) -> None:
        for year_key, pol in source_map.items():
            if not str(year_key).isdigit() or not isinstance(pol, dict):
                continue
            y = int(year_key)
            base = copy.deepcopy(target.get(y) or BUILTIN_PRESETS.get(y) or BUILTIN_PRESETS[2026])
            base["year"] = y
            if "min_spend_ratio" in pol:
                try:
                    base["min_spend_ratio"] = _validate_ratio(pol["min_spend_ratio"], "min_spend_ratio")
                except ValueError:
                    pass
            if "culture_salary_cap" in pol:
                try:
                    base["culture_salary_cap"] = _validate_nonneg_int(pol["culture_salary_cap"], "culture_salary_cap")
                except ValueError:
                    pass
            if "local_tax_multiplier" in pol:
                try:
                    mult = float(pol["local_tax_multiplier"])
                    if 0.0 < mult <= 2.0:
                        base["local_tax_multiplier"] = round(mult, 4)
                except (TypeError, ValueError):
                    pass
            if isinstance(pol.get("rates"), dict):
                for rk in REQUIRED_RATE_KEYS:
                    if rk in pol["rates"]:
                        try:
                            base["rates"][rk] = _validate_ratio(pol["rates"][rk], f"rates.{rk}")
                        except ValueError:
                            pass
            if isinstance(pol.get("basic_limits"), dict):
                bl = pol["basic_limits"]
                if "salary_threshold" in bl:
                    try:
                        base["basic_limits"]["salary_threshold"] = _validate_nonneg_int(
                            bl["salary_threshold"], "salary_threshold"
                        )
                    except ValueError:
                        pass
                for tier_name in ("under_or_equal", "over"):
                    if isinstance(bl.get(tier_name), dict):
                        for tk in REQUIRED_TIER_KEYS:
                            if tk in bl[tier_name]:
                                try:
                                    base["basic_limits"][tier_name][tk] = _validate_nonneg_int(
                                        bl[tier_name][tk], f"{tier_name}.{tk}"
                                    )
                                except ValueError:
                                    pass
            if isinstance(pol.get("income_tax_brackets"), list):
                try:
                    base["income_tax_brackets"] = _validate_brackets(pol["income_tax_brackets"])
                except ValueError:
                    pass
            for meta_key in ("version", "effective_date", "updated_at", "source_name"):
                if pol.get(meta_key):
                    base[meta_key] = str(pol[meta_key])
            if isinstance(pol.get("changelog"), list):
                base["changelog"] = pol["changelog"][:20]
            target[y] = base

    def _overlay_db_overrides_locked(self, target: dict[int, dict[str, Any]]) -> None:
        if self.db is None:
            return
        fn = getattr(self.db, "get_all_tax_policy_overrides", None)
        if not callable(fn):
            return
        try:
            overrides = fn()
            if isinstance(overrides, dict) and overrides:
                self._merge_policy_map(target, overrides)
        except Exception:
            pass

    def _ensure_initialized(self) -> None:
        with self._lock:
            if not self.policy_path.exists():
                merged = copy.deepcopy(BUILTIN_PRESETS)
                self._overlay_db_overrides_locked(merged)
                self._policies = merged
                self._save_locked()
            else:
                self._load_locked(apply_db_overrides=True)

    def _save_locked(self) -> None:
        payload = {
            "schema_version": 1,
            "updated_at": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "policies": {str(y): self._policies[y] for y in sorted(self._policies)},
        }
        try:
            self.policy_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.policy_path.with_suffix(".json.tmp")
            tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp_path, self.policy_path)
            self._file_sig = self._get_file_sig()
        except OSError:
            self._file_sig = None

    def _load_locked(self, apply_db_overrides: bool = False) -> None:
        merged = copy.deepcopy(BUILTIN_PRESETS)
        try:
            raw = json.loads(self.policy_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            if apply_db_overrides:
                self._overlay_db_overrides_locked(merged)
            self._policies = merged
            self._file_sig = self._get_file_sig()
            return

        source_map: dict[str, Any] = {}
        if isinstance(raw, dict):
            if isinstance(raw.get("policies"), dict):
                source_map = raw["policies"]
            else:
                source_map = raw

        self._merge_policy_map(merged, source_map)
        if apply_db_overrides:
            self._overlay_db_overrides_locked(merged)

        self._policies = merged
        self._file_sig = self._get_file_sig()

    def _reload_if_changed_locked(self) -> None:
        current_sig = self._get_file_sig()
        if current_sig is None:
            merged = copy.deepcopy(BUILTIN_PRESETS)
            self._overlay_db_overrides_locked(merged)
            self._policies = merged
            self._save_locked()
            return
        if current_sig != self._file_sig:
            self._load_locked(apply_db_overrides=False)

    def get_policy(self, year: int) -> dict[str, Any]:
        y = int(year)
        with self._lock:
            self._reload_if_changed_locked()
            if y in self._policies:
                return copy.deepcopy(self._policies[y])
            # Fall back to closest available year preset (latest if future, earliest if past)
            avail = sorted(self._policies.keys())
            closest = avail[-1] if y > avail[-1] else avail[0]
            pol = copy.deepcopy(self._policies[closest])
            pol["year"] = y
            return pol

    def list_policies(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            self._reload_if_changed_locked()
            return {str(y): copy.deepcopy(self._policies[y]) for y in sorted(self._policies)}

    def available_years(self) -> list[int]:
        with self._lock:
            self._reload_if_changed_locked()
            return sorted(self._policies.keys())

    def update_policy(self, year: int, patch_dict: dict[str, Any]) -> dict[str, Any]:
        y = int(year)
        with self._lock:
            self._reload_if_changed_locked()
            base = self._policies.get(y)
            if base is None:
                base = copy.deepcopy(BUILTIN_PRESETS.get(y) or BUILTIN_PRESETS[2026])
                base["year"] = y
            updated, _ = _apply_policy_patch(base, patch_dict, year=y)
            self._policies[y] = updated
            if self.db is not None and callable(getattr(self.db, "save_tax_policy_override", None)):
                self.db.save_tax_policy_override(y, updated)
            self._save_locked()
            return copy.deepcopy(updated)

    def reset_policy(self, year: int) -> dict[str, Any]:
        y = int(year)
        with self._lock:
            self._reload_if_changed_locked()
            preset = copy.deepcopy(BUILTIN_PRESETS.get(y) or BUILTIN_PRESETS[2026])
            preset["year"] = y
            now_iso = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            preset["updated_at"] = now_iso
            self._policies[y] = preset
            if self.db is not None and callable(getattr(self.db, "delete_tax_policy_override", None)):
                self.db.delete_tax_policy_override(y)
            self._save_locked()
            return copy.deepcopy(preset)

    def sync_policy(
        self,
        url: str | None = None,
        policy_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Apply policy updates from a remote JSON feed URL or an inline JSON payload."""
        payload = policy_payload
        source_label = "JSON 정책 동기화"

        if payload is None:
            clean_url = str(url or "").strip()
            if not clean_url:
                raise ValueError("동기화할 정책 URL 또는 JSON 페이로드가 필요합니다.")
            parsed_url = urllib.parse.urlsplit(clean_url)
            if parsed_url.scheme not in ("http", "https"):
                raise ValueError("정책 피드 URL은 http:// 또는 https:// 형식이어야 합니다.")
            req = urllib.request.Request(
                clean_url,
                headers={"Accept": "application/json", "User-Agent": "CardGlance-TaxPolicySync/1.0"},
            )
            try:
                with urllib.request.urlopen(req, timeout=5.0) as resp:
                    raw_bytes = resp.read(1024 * 1024)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ValueError(f"원격 정책 피드를 가져오지 못했습니다: {exc}") from exc
            try:
                payload = json.loads(raw_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(f"원격 정책 JSON 파싱 실패: {exc}") from exc
            source_label = f"원격 피드 동기화 ({parsed_url.netloc})"

        if not isinstance(payload, dict):
            raise ValueError("정책 동기화 페이로드는 JSON 객체여야 합니다.")

        # Support:
        # 1) {"year": 2026, "rates": {...}, ...}
        # 2) {"policies": {"2026": {...}, "2027": {...}}}
        # 3) {"2026": {...}, "2027": {...}}
        year_patches: dict[int, dict[str, Any]] = {}
        if "year" in payload and str(payload["year"]).isdigit():
            year_patches[int(payload["year"])] = payload
        elif isinstance(payload.get("policies"), dict):
            for k, v in payload["policies"].items():
                if not str(k).isdigit() or not isinstance(v, dict):
                    raise ValueError(f"유효하지 않은 연도별 정책 항목입니다: {k}")
                year_patches[int(k)] = v
        else:
            for k, v in payload.items():
                if str(k).isdigit() and isinstance(v, dict):
                    year_patches[int(k)] = v

        if not year_patches:
            raise ValueError("유효한 연도별 정책 데이터가 포함되어 있지 않습니다.")

        with self._lock:
            self._reload_if_changed_locked()
            staged = copy.deepcopy(self._policies)
            diffs: dict[str, list[str]] = {}
            updated_years: list[int] = []

            for y in sorted(year_patches):
                base = staged.get(y)
                if base is None:
                    base = copy.deepcopy(BUILTIN_PRESETS.get(y) or BUILTIN_PRESETS[2026])
                    base["year"] = y
                updated_pol, changed = _apply_policy_patch(
                    base,
                    year_patches[y],
                    year=y,
                    default_note=source_label,
                )
                staged[y] = updated_pol
                diffs[str(y)] = changed
                updated_years.append(y)

            self._policies = staged
            if self.db is not None and callable(getattr(self.db, "save_tax_policy_override", None)):
                for y in updated_years:
                    self.db.save_tax_policy_override(y, self._policies[y])
            self._save_locked()
            return {
                "updated_years": updated_years,
                "diffs": diffs,
                "policies": {str(y): copy.deepcopy(self._policies[y]) for y in sorted(self._policies)},
            }
