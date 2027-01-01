"""Korean credit/check card approval & cancellation SMS parser.

Python 3.11 standard library only. Supports major Korean card issuers,
sender-number inference, approvals, cancellations, installments, accumulated
spending, overseas currencies, auto-categorization, and deduplication hashing.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta
from typing import Any

CATEGORIES: list[str] = [
    "식비",
    "주거/통신",
    "구독",
    "교통/차량",
    "쇼핑/생활",
    "의료/건강",
    "여가/여행",
    "보험/금융",
    "경조사/선물",
    "기타",
]

CARD_COMPANIES: list[str] = [
    "신한카드",
    "삼성카드",
    "현대카드",
    "KB국민카드",
    "우리카드",
    "하나카드",
    "롯데카드",
    "NH농협카드",
    "BC카드",
    "카카오뱅크",
    "토스뱅크",
    "IBK기업은행",
    "씨티카드",
    "인천e음",
    "기타카드",
]

PAYMENT_METHODS: list[str] = ["credit", "debit", "cash_receipt"]

TAX_SPECIAL_TYPES: list[str] = ["none", "transit", "culture", "market"]

# Approximate KRW exchange rates used only when an overseas SMS omits a KRW amount.
APPROX_KRW_RATES: dict[str, float] = {
    "USD": 1380.0,
    "EUR": 1500.0,
    "JPY": 9.2,
    "GBP": 1750.0,
    "CNY": 190.0,
    "AUD": 900.0,
    "CAD": 1000.0,
    "SGD": 1020.0,
    "HKD": 177.0,
    "TWD": 43.0,
    "THB": 40.0,
    "VND": 0.055,
    "CHF": 1550.0,
}

# Official Korean card issuer customer-center SMS sender numbers (digits only).
SENDER_TO_CARD_COMPANY: dict[str, str] = {
    "15447200": "신한카드",
    "15447000": "신한카드",
    "15447070": "신한카드",
    "15447300": "신한카드",
    "15888700": "삼성카드",
    "15888900": "삼성카드",
    "15888188": "삼성카드",
    "15776200": "현대카드",
    "15776000": "현대카드",
    "15776100": "현대카드",
    "15881688": "KB국민카드",
    "16449999": "KB국민카드",
    "15889999": "KB국민카드",
    "15889955": "우리카드",
    "15999955": "우리카드",
    "15885000": "우리카드",
    "18001111": "하나카드",
    "15991111": "하나카드",
    "15888100": "롯데카드",
    "15778100": "롯데카드",
    "16444000": "NH농협카드",
    "15881600": "NH농협카드",
    "16613000": "NH농협카드",
    "15884000": "BC카드",
    "15664000": "BC카드",
    "15993333": "카카오뱅크",
    "16617654": "토스뱅크",
    "15662566": "IBK기업은행",
    "15882588": "IBK기업은행",
    "15661000": "씨티카드",
    "15887000": "씨티카드",
}

# Realistic Korean card SMS samples used by `/api/meta` and frontend simulator.
SAMPLE_SMS_LIST: list[dict[str, str]] = [
    {
        "label": "신한카드 · 스타벅스 (일시불)",
        "card_company": "신한카드",
        "sender": "1544-7200",
        "text": (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 12/28 09:15\n"
            "6,500원 일시불\n"
            "스타벅스코리아\n"
            "누적 342,500원"
        ),
    },
    {
        "label": "삼성카드 · 쿠팡 (3개월 할부)",
        "card_company": "삼성카드",
        "sender": "1588-8700",
        "text": (
            "[Web발신]\n"
            "삼성카드승인 홍*동\n"
            "5*6*\n"
            "12/28 19:20\n"
            "쿠팡(주)\n"
            "135,900원 3개월\n"
            "누적1,234,567원"
        ),
    },
    {
        "label": "현대카드 · 교촌치킨 (일시불)",
        "card_company": "현대카드",
        "sender": "1577-6200",
        "text": (
            "[Web발신]\n"
            "현대카드M 승인\n"
            "홍*동\n"
            "26,500원 일시불\n"
            "12/27 20:10\n"
            "교촌치킨 역삼점\n"
            "누적 482,000원"
        ),
    },
    {
        "label": "KB국민카드 · 투썸플레이스 (승인취소)",
        "card_company": "KB국민카드",
        "sender": "1588-1688",
        "text": (
            "[Web발신]\n"
            "KB국민카드승인취소\n"
            "홍*동님\n"
            "12/27 14:25\n"
            "11,200원\n"
            "일시불\n"
            "투썸플레이스 강남점"
        ),
    },
    {
        "label": "우리카드 · 배달의민족 (일시불)",
        "card_company": "우리카드",
        "sender": "1588-9955",
        "text": (
            "[Web발신]\n"
            "우리(4321)승인\n"
            "홍*동님\n"
            "24,800원 일시불\n"
            "12/26 19:45\n"
            "배달의민족\n"
            "누적 310,000원"
        ),
    },
    {
        "label": "하나카드 · CGV 영화 (일시불)",
        "card_company": "하나카드",
        "sender": "1800-1111",
        "text": (
            "[Web발신]\n"
            "하나(2468)승인 홍*동 30,000원 일시불 12/25 18:30 "
            "CGV용산아이파크몰 누적450,000원"
        ),
    },
    {
        "label": "롯데카드 · 코레일 KTX (일시불)",
        "card_company": "롯데카드",
        "sender": "1588-8100",
        "text": (
            "[Web발신]\n"
            "롯데(7788)승인 홍*동\n"
            "59,800원 일시불\n"
            "12/24 08:10\n"
            "코레일(철도)\n"
            "누적 620,000원"
        ),
    },
    {
        "label": "NH농협카드 · GS칼텍스 주유 (일시불)",
        "card_company": "NH농협카드",
        "sender": "1644-4000",
        "text": (
            "[Web발신]\n"
            "NH카드승인 홍*동\n"
            "65,000원 일시불\n"
            "12/23 17:40\n"
            "GS칼텍스 서초주유소\n"
            "누적 298,000원"
        ),
    },
    {
        "label": "BC카드 · 올리브영 (일시불)",
        "card_company": "BC카드",
        "sender": "1588-4000",
        "text": (
            "[Web발신]\n"
            "BC(9012)승인 홍*동\n"
            "38,400원 일시불\n"
            "12/22 15:20\n"
            "올리브영 강남역점\n"
            "누적 380,000원"
        ),
    },
    {
        "label": "카카오뱅크 · GS25 편의점 (체크카드)",
        "card_company": "카카오뱅크",
        "sender": "1599-3333",
        "text": (
            "[Web발신]\n"
            "카카오뱅크 체크카드 승인\n"
            "홍*동(1122)\n"
            "12/21 22:05\n"
            "7,800원\n"
            "GS25 역삼타워점"
        ),
    },
    {
        "label": "토스뱅크 · 네이버페이 (체크카드)",
        "card_company": "토스뱅크",
        "sender": "1661-7654",
        "text": (
            "[Web발신]\n"
            "토스뱅크카드 결제\n"
            "홍*동(9988)\n"
            "12/20 13:15\n"
            "42,000원\n"
            "네이버페이"
        ),
    },
    {
        "label": "IBK기업은행 · 이마트 장보기 (일시불)",
        "card_company": "IBK기업은행",
        "sender": "1566-2566",
        "text": (
            "[Web발신]\n"
            "IBK기업은행(5566)승인 홍*동\n"
            "87,500원 일시불\n"
            "12/19 16:30\n"
            "이마트 역삼점\n"
            "누적 270,000원"
        ),
    },
    {
        "label": "씨티카드 · 연세내과의원 (의료)",
        "card_company": "씨티카드",
        "sender": "1566-1000",
        "text": (
            "[Web발신]\n"
            "씨티카드승인 홍*동(6677)\n"
            "18,500원 일시불\n"
            "12/18 11:20\n"
            "연세내과의원\n"
            "누적 512,000원"
        ),
    },
    {
        "label": "신한카드 · 넷플릭스 해외승인 (USD)",
        "card_company": "신한카드",
        "sender": "1544-7200",
        "text": (
            "[Web발신]\n"
            "신한카드해외승인 홍*동(1234) 12/17 04:12\n"
            "USD 13.50\n"
            "NETFLIX.COM"
        ),
    },
    {
        "label": "KB국민체크 · 티머니 대중교통 (체크카드)",
        "card_company": "KB국민카드",
        "sender": "1588-1688",
        "text": (
            "[Web발신]\n"
            "KB국민체크(8901)승인\n"
            "홍*동님\n"
            "12/28 08:25\n"
            "54,200원\n"
            "티머니 후불교통"
        ),
    },
    {
        "label": "신한카드 · 교보문고 (도서·문화비)",
        "card_company": "신한카드",
        "sender": "1544-7200",
        "text": (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 12/26 15:40\n"
            "34,000원 일시불\n"
            "교보문고 강남점\n"
            "누적 412,000원"
        ),
    },
    {
        "label": "현금영수증 · 광장시장 (전통시장)",
        "card_company": "기타카드",
        "sender": "126",
        "text": (
            "[Web발신]\n"
            "[국세청] 현금영수증 승인\n"
            "12/27 13:20\n"
            "22,000원\n"
            "광장시장 빈대떡"
        ),
    },
    {
        "label": "인천e음 · 송도정육점 (캐시백 차감)",
        "card_company": "인천e음",
        "sender": "1811-8668",
        "text": (
            "[Web발신]\n"
            "인천e음 결제완료\n"
            "12/28 14:22\n"
            "송도정육점\n"
            "25,000원\n"
            "캐시백 사용 2,500원"
        ),
    },
    {
        "label": "인천e음 · 송도센트럴약국 (결제취소)",
        "card_company": "인천e음",
        "sender": "1811-8668",
        "text": (
            "[Web발신]\n"
            "인천e음 결제취소\n"
            "12/28 18:05\n"
            "송도센트럴약국\n"
            "4,600원"
        ),
    },
]

# Issuer detection rules: explicit issuer/card prefixes so merchant names like
# "롯데시네마", "현대백화점", "하나로마트", "우리동네마트" never mis-trigger.
_ISSUER_TEXT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "신한카드",
        re.compile(
            r"(?:신한(?:카드|체크|법인|신용|해외)?(?:\s*[\(\[]?[0-9*]{4}[\)\]]?)?\s*(?:승인|취소|결제|해외|이용)|"
            r"신한(?:카드|체크|법인)|\[신한\]|신한\([0-9*]{4}\))",
            re.IGNORECASE,
        ),
    ),
    (
        "삼성카드",
        re.compile(
            r"(?:삼성(?:카드|체크|법인|신용|해외)?(?:\s*[\(\[]?[0-9*]{4}[\)\]]?)?\s*(?:승인|취소|결제|해외|이용)|"
            r"삼성(?:카드|체크|법인)|\[삼성\]|삼성\([0-9*]{4}\)|삼성[0-9*]{4}(?:승인|취소|결제))",
            re.IGNORECASE,
        ),
    ),
    (
        "현대카드",
        re.compile(
            r"(?:현대카드(?:[A-Za-z0-9+\-]+)?|현대체크|현대법인|\[현대\]|"
            r"현대\([0-9*]{4}\)|현대(?:[A-Za-z0-9]+)?\s*(?:승인|취소|결제|해외승인))",
            re.IGNORECASE,
        ),
    ),
    (
        "KB국민카드",
        re.compile(
            r"(?:KB국민(?:카드|체크|법인)?|국민(?:카드|체크|법인)|KB(?:카드|체크|법인)|"
            r"\[KB(?:국민)?\]|KB\([0-9*]{4}\)|국민\([0-9*]{4}\))",
            re.IGNORECASE,
        ),
    ),
    (
        "우리카드",
        re.compile(
            r"(?:우리(?:카드|체크|BC|법인)|\[우리\]|우리\([0-9*]{4}\)|"
            r"우리[0-9*]{4}(?:승인|취소|결제)|우리\s*(?:승인|취소|결제|해외승인))",
            re.IGNORECASE,
        ),
    ),
    (
        "하나카드",
        re.compile(
            r"(?:하나(?:카드|체크|SK|법인)|\[하나\]|하나\([0-9*]{4}\)|"
            r"하나[0-9*]{4}(?:승인|취소|결제)|하나\s*(?:승인|취소|결제|해외승인))",
            re.IGNORECASE,
        ),
    ),
    (
        "롯데카드",
        re.compile(
            r"(?:롯데(?:카드|체크|법인)|\[롯데\]|롯데\([0-9*]{4}\)|"
            r"롯데[0-9*]{4}(?:승인|취소|결제)|롯데\s*(?:승인|취소|결제|해외승인))",
            re.IGNORECASE,
        ),
    ),
    (
        "NH농협카드",
        re.compile(
            r"(?:NH농협(?:카드|체크|법인)?|농협(?:카드|체크|법인)|NH(?:카드|체크|채움|법인)|"
            r"\[NH(?:농협)?\]|NH\([0-9*]{4}\)|농협\([0-9*]{4}\))",
            re.IGNORECASE,
        ),
    ),
    (
        "BC카드",
        re.compile(
            r"(?:(?:BC|비씨)(?:카드|체크|법인)|\[(?:BC|비씨)\]|(?:BC|비씨)\([0-9*]{4}\)|"
            r"(?:BC|비씨)[0-9*]{4}(?:승인|취소|결제)|(?:BC|비씨)\s*(?:승인|취소|결제|해외승인))",
            re.IGNORECASE,
        ),
    ),
    (
        "카카오뱅크",
        re.compile(r"(?:카카오뱅크|\[카뱅\]|카뱅\s*(?:체크|카드|승인|결제))", re.IGNORECASE),
    ),
    (
        "토스뱅크",
        re.compile(r"(?:토스뱅크(?:카드|체크)?|토스카드|\[토스뱅크\])", re.IGNORECASE),
    ),
    (
        "IBK기업은행",
        re.compile(
            r"(?:IBK기업은행|IBK기업|IBK(?:카드|체크|법인)|기업은행(?:카드|체크)|"
            r"기업(?:카드|체크)|\[IBK\]|IBK\([0-9*]{4}\))",
            re.IGNORECASE,
        ),
    ),
    (
        "씨티카드",
        re.compile(
            r"(?:씨티(?:카드|체크|은행|법인)|CITI(?:BANK|CARD)?|\[씨티\]|씨티\([0-9*]{4}\))",
            re.IGNORECASE,
        ),
    ),
    (
        "인천e음",
        re.compile(
            r"(?:인천\s*e음(?:카드)?|인천\s*이음(?:카드)?|이음카드|코나카드|코나아이|e음카드)",
            re.IGNORECASE,
        ),
    ),
]

# Non-transaction / rejection filters
_REJECTED_TX_RE = re.compile(
    r"(?:승인\s*거절|결제\s*거절|거래\s*거절|사용\s*거절|승인\s*실패|결제\s*실패|"
    r"한도\s*초과|잔액\s*부족|비밀번호\s*오류|유효기간\s*오류|카드\s*정지|분실\s*신고|"
    r"거절\s*\(|승인불가|결제불가)"
)

_NON_TX_SPAM_RE = re.compile(
    r"(?:인증번호|본인확인|본인인증|보안코드|확인코드|\bOTP\b|"
    r"\(광고\)|\[광고\]|무료수신거부|수신거부\s*080|"
    r"결제예정금액|청구예정금액|청구금액|이용대금명세서|명세서\s*안내|"
    r"출금예정|자동이체\s*예정|캐시백\s*이벤트|포인트\s*소멸|연회비\s*청구|"
    r"카드발급|발급완료|배송안내|수령완료|이벤트\s*안내)"
)

# OCR normalization helpers
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u2060\u00ad]")
_FULLWIDTH_TRANS = str.maketrans(
    "［］（），：．／－＋￦＄０１２３４５６７８９",
    "[](),:./-+₩$0123456789",
)
_OCR_WEB_SENDER_RE = re.compile(
    r"(?:[\[\(【]\s*(?:w[ea][bhld]|web|meb|veb)\s*발[신선]\s*[\]\)】]|"
    r"(?:^|(?<=\n))[ \t]*(?:w[ea][bhld]|web)\s*발[신선](?=[ \t]*[\n\s]))",
    re.IGNORECASE,
)
_OCR_OVERSEAS_SENDER_RE = re.compile(r"[\[\(【]\s*(국외|국제)\s*발[신선]\s*[\]\)】]")
_OCR_AMOUNT_RE = re.compile(
    r"(?<![A-Za-z가-힣0-9:/.\-])(-?[ \t]*)([0-9lI|Oo]+(?:[ \t]*[,.][ \t]*[0-9lI|Oo]{3})+)([ \t]*[원윈왼웬])|"
    r"(?<![A-Za-z가-힣0-9:/.\-])(-?[ \t]*)([0-9lI|Oo]{2,7})([ \t]*[원윈왼웬])"
)
_OCR_AMPM_TIME_RE = re.compile(
    r"(?<![가-힣A-Za-z])(오전|오후)[ \t]*(\d{1,2})[ \t]*:[ \t]*(\d{2})(?::(\d{2}))?(?!\d)"
)
_OCR_DATE_RE = re.compile(
    r"(?<![A-Za-z가-힣0-9])([0-9OoIl]{2,4})([/.\-])([0-9OoIl]{1,2})(?:([/.\-])([0-9OoIl]{1,2}))?(?![A-Za-z가-힣0-9])"
)
_OCR_TIME_RE = re.compile(
    r"(?<![A-Za-z가-힣0-9])([0-9OoIl]{1,2})[ \t]*:[ \t]*([0-9OoIl]{2})(?::([0-9OoIl]{2}))?(?![A-Za-z가-힣0-9])"
)
_OCR_DIGIT_TRANS = str.maketrans("lI|Oo", "11100")


def _fix_ocr_amount_match(m: re.Match[str]) -> str:
    sign = m.group(1) if m.group(2) is not None else m.group(4)
    body = m.group(2) if m.group(2) is not None else m.group(5)
    won = m.group(3) if m.group(2) is not None else m.group(6)
    # Require at least one actual digit so random words aren't mutated
    if not any(ch.isdigit() for ch in body):
        return m.group(0)
    fixed = body.translate(_OCR_DIGIT_TRANS)
    # Collapse spaces around commas/dots inside amounts (e.g. "12, 500" -> "12,500")
    fixed = re.sub(r"[ \t]*,[ \t]*", ",", fixed)
    fixed = re.sub(r"[ \t]*\.[ \t]*", ".", fixed)
    # In KRW amounts, a dot followed by 3 digits is an OCR dot-for-comma artifact
    fixed = re.sub(r"(?<=\d)\.(?=\d{3}(?:[,.]|$))", ",", fixed)
    sign_clean = "-" if "-" in sign else ""
    won_clean = "원"
    return f"{sign_clean}{fixed}{won_clean}"


def _fix_ocr_ampm_time(m: re.Match[str]) -> str:
    meridiem, h_str, mi_str, s_str = m.group(1), m.group(2), m.group(3), m.group(4)
    h, mi = int(h_str), int(mi_str)
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return m.group(0)
    if meridiem == "오전":
        if h == 12:
            h = 0
    else:  # 오후
        if 1 <= h <= 11:
            h += 12
    if s_str is not None:
        return f"{h:02d}:{mi:02d}:{int(s_str):02d}"
    return f"{h:02d}:{mi:02d}"


def _fix_ocr_date_match(m: re.Match[str]) -> str:
    p1, sep1, p2, sep2, p3 = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
    raw_digits = p1 + p2 + (p3 or "")
    # Must contain at least one actual digit and at least one OCR-confused letter to touch it
    if not any(ch.isdigit() for ch in raw_digits):
        return m.group(0)
    if not any(ch in "OoIl" for ch in raw_digits):
        return m.group(0)

    c1 = p1.translate(_OCR_DIGIT_TRANS)
    c2 = p2.translate(_OCR_DIGIT_TRANS)
    c3 = p3.translate(_OCR_DIGIT_TRANS) if p3 else None

    if c3 is not None:
        if sep1 != sep2:
            return m.group(0)
        y, mo, d = int(c1), int(c2), int(c3)
        if not ((2000 <= y <= 2099 or 20 <= y <= 39) and 1 <= mo <= 12 and 1 <= d <= 31):
            return m.group(0)
        return f"{c1}{sep1}{c2}{sep2}{c3}"

    if len(c1) > 2:
        return m.group(0)
    mo, d = int(c1), int(c2)
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return m.group(0)
    return f"{c1}{sep1}{c2}"


def _fix_ocr_time_match(m: re.Match[str]) -> str:
    h_raw, mi_raw, s_raw = m.group(1), m.group(2), m.group(3)
    combined = h_raw + mi_raw + (s_raw or "")
    if not any(ch.isdigit() for ch in combined):
        return m.group(0)
    h = h_raw.translate(_OCR_DIGIT_TRANS)
    mi = mi_raw.translate(_OCR_DIGIT_TRANS)
    s = s_raw.translate(_OCR_DIGIT_TRANS) if s_raw else None
    if not (0 <= int(h) <= 23 and 0 <= int(mi) <= 59):
        return m.group(0)
    if s is not None and not (0 <= int(s) <= 59):
        return m.group(0)
    return f"{h}:{mi}:{s}" if s is not None else f"{h}:{mi}"


def normalize_ocr_text(text: str) -> str:
    """Clean common Korean OCR artifacts without corrupting normal SMS text."""
    if not isinstance(text, str) or not text:
        return ""

    out = text.replace("\r\n", "\n").replace("\r", "\n")
    out = _ZERO_WIDTH_RE.sub("", out)
    out = out.replace("\u00a0", " ").replace("\u3000", " ")
    out = out.translate(_FULLWIDTH_TRANS)

    # Normalize [Web발신] / [국외발신] / [국제발신] OCR variants
    out = _OCR_WEB_SENDER_RE.sub("[Web발신]", out)
    out = _OCR_OVERSEAS_SENDER_RE.sub(lambda m: f"[{m.group(1)}발신]", out)

    # Common Korean card SMS OCR word confusions
    out = re.sub(r"일시[풀물불]", "일시불", out)
    out = re.sub(r"(?<=[카드체크외\s\]\)])승언(?=$|[\s\(\[가-힣0-9])", "승인", out)
    out = re.sub(r"누척(?=[ \t]*[\d,]+)", "누적", out)

    # Surgical digit-confusion fixes inside amounts, dates, and times only
    out = _OCR_AMOUNT_RE.sub(_fix_ocr_amount_match, out)
    out = _OCR_DATE_RE.sub(_fix_ocr_date_match, out)
    out = _OCR_TIME_RE.sub(_fix_ocr_time_match, out)

    # Convert Korean AM/PM times ("오후 2:15" -> "14:15", "오전 9:30" -> "09:30")
    out = _OCR_AMPM_TIME_RE.sub(_fix_ocr_ampm_time, out)

    # Normalize Korean middle-dot / bullet separators consistently ("•", "ㆍ" -> " · ")
    out = re.sub(r"[ \t]*[·•ㆍ][ \t]*", " · ", out)
    # Normalize spaced pipe separators (" | ") without touching digits
    out = re.sub(r"(?<=\s)\|(?=\s)", "·", out)

    # Collapse excessive spaces within lines while keeping newlines intact
    lines = [re.sub(r"[ \t]{2,}", " ", ln).strip() for ln in out.split("\n")]
    return "\n".join(lines).strip()

_CARD_TX_SIGNAL_RE = re.compile(
    r"(?:승인|결제|취소|일시불|할부|체크|신용|카드|해외이용|해외승인|사용|현금\s*영수증)"
)

_BANK_TRANSFER_ONLY_RE = re.compile(
    r"(?:입금|출금|계좌이체|자동이체|송금|이체완료)"
)

# Non-spending local-currency / prepaid top-up & standalone reward rows (skip unless paired with payment)
_TOPUP_OR_REWARD_ONLY_RE = re.compile(
    r"(?:자동\s*충전|계좌\s*충전|잔액\s*충전|충전\s*완료|충전\s*취소|"
    r"(?:^|[\s·•|])충전(?=$|[\s·•|\d])|"
    r"캐시백\s*(?:적립|지급)|인센티브\s*지급|환불\s*입금)"
)
_MERCHANT_PAYMENT_SIGNAL_RE = re.compile(
    r"(?:결제\s*완료|결제\s*취소|승인\s*취소|결제|승인)"
)

# Cashback earned (ignore), cashback used (deduct), and explicit prepaid amount (충전금)
_CASHBACK_EARNED_RE = re.compile(
    r"(?:캐시백[ \t]*\+?[ \t]*([\d,]+)[ \t]*원?[ \t]*(?:적립|지급)|"
    r"(?:캐시백|인센티브)[ \t]*(?:적립|지급)[ \t]*[:.]?[ \t]*\+?[ \t]*([\d,]+)[ \t]*원?|"
    r"(?:^|(?<=[\s·•|(]))(?:적립|인센티브)[ \t]*[:.]?[ \t]*\+?[ \t]*([\d,]+)[ \t]*원?)"
)
_PREPAID_PAID_RE = re.compile(
    r"(?:결제[ \t]*)?충전금(?:[ \t]*(?:결제|사용))?[ \t]*[:.]?[ \t]*-?[ \t]*([\d,]+)[ \t]*원?"
)
_CASHBACK_USED_RE = re.compile(
    r"(?:(?:캐시백|포인트)[ \t]*(?:사용|결제|차감)[ \t]*[:.]?[ \t]*-?[ \t]*([\d,]+)[ \t]*원?|"
    r"(?:캐시백|포인트)[ \t]*-?[ \t]*([\d,]+)[ \t]*원?[ \t]*(?:사용|결제|차감))"
)
_BARE_CASHBACK_AMT_RE = re.compile(
    r"캐시백[ \t]*[:.]?[ \t]*-?[ \t]*([\d,]+)[ \t]*원?"
)
_CASHBACK_OR_PREPAID_LINE_RE = re.compile(
    r"^(?:[\(\[]?\s*(?:캐시백|포인트|인센티브|적립|충전금|결제충전금)\b.*\d+.*)$"
)

_CANCEL_RE = re.compile(
    r"(?:승인\s*취소|결제\s*취소|매출\s*취소|부분\s*취소|전체\s*취소|취소\s*승인|취소\s*완료|"
    r"거래\s*취소|카드\s*취소|체크\s*취소|해외\s*취소|\[취소\]|환불|"
    r"(?:^|[\s\)\]0-9가-힣·•|])취소(?=$|[\s\(\[,.:0-9\-·•|]))"
)

_ACCUMULATED_RE = re.compile(
    r"(?:당월[ \t]*|(?<![가-힣])월[ \t]*)?누적[ \t]*(?:금액|사용액|이용액)?[ \t]*[:.]?[ \t]*([\d,]+)[ \t]*원?"
)

_BALANCE_RE = re.compile(
    r"(?:계좌[ \t]*|출금가능[ \t]*)?잔액[ \t]*[:.]?[ \t]*([\d,]+)[ \t]*원?"
)

_INSTALLMENT_RE = re.compile(
    r"(?:\([ \t]*일시불[ \t]*\)|일시불|"
    r"\(?[ \t]*무이자[ \t]*(\d{1,2})[ \t]*개월(?:[ \t]*할부)?[ \t]*\)?|"
    r"\(?[ \t]*(\d{1,2})[ \t]*개월(?:[ \t]*(?:무이자|할부))?[ \t]*\)?|"
    r"\(?[ \t]*할부[ \t]*(\d{1,2})[ \t]*개월?[ \t]*\)?)"
)

_KRW_AMOUNT_RE = re.compile(
    r"(?:(?:(?<![가-힣A-Za-z0-9])(-\s*[\d,]+)|([\d,]+))\s*원|"
    r"(?:(?<![가-힣A-Za-z0-9])-\s*)?(?:KRW|₩)\s*(-\s*[\d,]+|[\d,]+))",
    re.IGNORECASE,
)

_FOREIGN_CODE_FIRST_RE = re.compile(
    r"(?:(?<![가-힣A-Za-z0-9])(-\s*))?\b(USD|EUR|JPY|GBP|CNY|AUD|CAD|SGD|HKD|TWD|THB|VND|CHF)\s*(-?[\d,]+(?:\.\d{1,2})?)\b",
    re.IGNORECASE,
)

_FOREIGN_CODE_AFTER_RE = re.compile(
    r"(?:(?<![가-힣A-Za-z0-9])(-[\d,]+(?:\.\d{1,2})?)|([\d,]+(?:\.\d{1,2})?))\s*(USD|EUR|JPY|GBP|CNY|AUD|CAD|SGD|HKD|TWD|THB|VND|CHF)\b",
    re.IGNORECASE,
)

_FOREIGN_SYMBOL_RE = re.compile(
    r"(?:(?<![가-힣A-Za-z0-9])(-\s*))?(\$|€|¥|£)\s*(-?[\d,]+(?:\.\d{1,2})?)"
)

_FOREIGN_KO_RE = re.compile(
    r"(?:(?<![가-힣A-Za-z0-9])(-[\d,]+(?:\.\d{1,2})?)|([\d,]+(?:\.\d{1,2})?))\s*(달러|불|엔|유로|파운드|위안)"
)

_SYMBOL_TO_CODE = {"$": "USD", "€": "EUR", "¥": "JPY", "£": "GBP"}
_KO_TO_CODE = {
    "달러": "USD",
    "불": "USD",
    "엔": "JPY",
    "유로": "EUR",
    "파운드": "GBP",
    "위안": "CNY",
}

# Date/time patterns ordered from most specific to least specific.
_DT_FULL_RE = re.compile(
    r"(?<!\d)(20\d{2}|\d{2})\s*[/.\-년]\s*(\d{1,2})\s*[/.\-월]\s*(\d{1,2})일?"
    r"(?:\s*\([월화수목금토일]\))?\s+(\d{1,2}):(\d{2})(?::(\d{2}))?(?!\d)"
)

_DT_MD_TIME_RE = re.compile(
    r"(?<!\d)(\d{1,2})\s*[/.\-월]\s*(\d{1,2})일?(?:\s*\([월화수목금토일]\))?"
    r"[\s\n]+(\d{1,2}):(\d{2})(?::(\d{2}))?(?!\d)"
)

_DT_FULL_DATE_ONLY_RE = re.compile(
    r"(?<!\d)(20\d{2})\s*[/.\-년]\s*(\d{1,2})\s*[/.\-월]\s*(\d{1,2})일?(?!\d)"
)

_DT_MD_ONLY_RE = re.compile(
    r"(?<!\d)(0?[1-9]|1[0-2])\s*[/월]\s*(0?[1-9]|[12]\d|3[01])일?(?!\d)|"
    r"(?<![\d.$€¥£])(0?[1-9]|1[0-2])\.(0[1-9]|[12]\d|3[01])(?=$|\s|\([월화수목금토일]\))"
)

# Category rules for the 10-category modern household budget taxonomy:
# ["식비", "주거/통신", "구독", "교통/차량", "쇼핑/생활", "의료/건강", "여가/여행", "보험/금융", "경조사/선물", "기타"]
# Ordered carefully so specific compounds win over generic stems (e.g., 파리바게트(길병원점)
# & 써브웨이인천길병원점 -> 식비 before 병원 -> 의료/건강; 코레일유통 -> 식비 before 코레일 -> 교통/차량;
# 애플스토어 -> 쇼핑/생활 before 애플 -> 구독; lg전자 렌탈/구독료 -> 주거/통신 before 구독).
_AUTO_INSURANCE_MERCHANTS: tuple[str, ...] = (
    "현대해상화재보험",
    "axa손해보험",
    "메리츠화재",
)

_CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    # 1. High-specificity disambiguation rules first
    (
        "식비",
        (
            "파리바게뜨",
            "파리바게트",
            "파리크라상",
            "뚜레쥬르",
            "써브웨이",
            "서브웨이",
            "subway",
            "코레일유통",
            "스토리웨이",
            "쿠팡이츠",
            "배달의민족",
            "우아한형제들",
            "배민",
            "요기요",
            "땡겨요",
            "먹깨비",
            "롯데리아",
            "노브랜드버거",
            "케이에프씨",
            "kfc",
            "맥도날드",
            "mcdonald",
            "버거킹",
            "burger king",
            "맘스터치",
            "스타벅스",
            "starbucks",
            "에스씨케이 컴퍼니",
            "에스씨케이컴퍼니",
            "주식회사이학",
            "이학갈비",
            "주식회사 쉐도우컴퍼니",
            "쉐도우컴퍼니",
            "죠죠",
            "세교푸드시스템",
        ),
    ),
    (
        "주거/통신",
        (
            "쿠쿠홈시스",
            "lg전자 렌탈",
            "lg전자 구독료",
            "지오바스",
            "아파트관리비",
            "관리비",
            "도시가스",
            "한국전력",
            "수도요금",
            "sk텔레콤",
            "케이티",
            "lg유플러스",
            "lgu+",
            "알뜰폰",
            "통신요금",
            "휴대폰요금",
            "인터넷요금",
        ),
    ),
    (
        "경조사/선물",
        (
            "선물하기_카카오페이",
            "카카오선물",
            "카카오(상품권)",
            "꽃물상",
            "꽃과당",
            "베네치아스튜디오",
            "법원행정처",
            "대법원",
            "공공기관_fiserv",
            "공공기관_kpn",
            "경조사",
            "축의금",
            "부조금",
        ),
    ),
    (
        "보험/금융",
        (
            "카드사용알림서비스이용료",
            "손해보험",
            "화재보험",
            "생명보험",
            "kb손해보험",
            "케이비손해보험",
            "한화손해보험",
            "악사손해보험",
            "axa손해보험",
            "axa general insurance",
            "현대해상",
            "삼성화재",
            "db손해보험",
            "메리츠화재",
            "교원라이프",
            "대명스테이션",
        ),
    ),
    (
        "교통/차량",
        (
            "gs칼텍스",
            "sk에너지",
            "sk주유소",
            "s-oil",
            "에쓰오일",
            "현대오일뱅크",
            "알뜰주유소",
            "주유소",
            "서서울선학현대",
            "선학현대",
            "충전소",
            "전기차충전",
            "카카오t",
            "카카오택시",
            "카카오모빌리티",
            "인천국제공항공사",
            "세외수입",
            "강릉시청",
            "공공서비스_모빌",
            "플레이스월드",
            "해명산업",
            "소인카",
            "오토오아시스",
            "스피드메이트",
        ),
    ),
    (
        "여가/여행",
        (
            "씨제이올리브네트웍스",
            "롯데시네마",
            "롯데월드",
            "롯데호텔",
            "롯데면세",
            "신라면세",
            "신세계면세",
            "현대면세",
            "네이버웹툰",
            "카카오웹툰",
            "카카오페이지",
            "멜론티켓",
            "예스24",
            "yes24",
            "인터파크티켓",
            "조원관광진흥",
            "한국민속촌",
            "캘리클럽",
            "이니시스_취급수수료",
            "대한항공",
            "korean air",
            "아시아나",
            "asiana",
            "제주항공",
            "진에어",
            "티웨이",
            "에어부산",
            "에어서울",
            "이스타항공",
            "vietjet",
            "비엣젯",
            "parata air",
            "엘케이매니지먼트",
            "외교부",
        ),
    ),
    (
        "쇼핑/생활",
        (
            "애플스토어",
            "apple store",
            "에이비씨마트",
            "abc마트",
            "하이마트",
            "스마트스토어",
            "쿠쿠 연수점",
            "다이소",
            "daiso",
            "올리브영",
            "우정사업본부",
            "우체국",
            "남영판지",
            "세탁",
            "현대백화점",
            "롯데백화점",
            "신세계백화점",
            "네이버페이",
            "네이버쇼핑",
            "카카오쇼핑",
            "카카오_카카오페이",
            "g마켓",
            "gmarket",
            "지마켓",
            "스마일페이",
            "gsshop",
            "gs shop",
            "11번가",
            "십일번가",
            "롯데홈쇼핑",
            "공영홈쇼핑",
            "우리홈쇼핑",
            "현대홈쇼핑",
            "홈쇼핑",
            "cj온스타일",
            "쇼핑엔티",
            "롯데쇼핑",
            "서부티엔디",
            "인터넷상거래",
            "윈썸",
            "비알케이컴퍼니",
            "솔드아웃",
            "미용실",
            "강아지왈츠",
            "오늘의집",
            "버킷플레이스",
            "모던하우스",
            "엠에이치앤코",
            "앙츠",
            "삼성전자서비스",
            "엠포피",
            "기프트펫",
            "펫츠플레이트",
            "건강한 펫",
            "펫월드",
            "펫글로비즈",
            "니즈더펫",
            "오앤권",
            "디팡",
            "브릿지앤컴퍼니",
            "빛돌커뮤니케이션",
            "티몬",
        ),
    ),
    (
        "구독",
        (
            "쿠팡와우",
            "로켓와우",
            "네이버플러스",
            "스마일클럽",
            "gamsgo",
            "애플뮤직",
            "apple.com/bill",
            "apple.com",
            "apple music",
            "icloud",
            "넷플릭스",
            "netflix",
            "유튜브",
            "youtube",
            "디즈니플러스",
            "disney",
            "티빙",
            "tving",
            "웨이브",
            "wavve",
            "왓챠",
            "watcha",
            "스포티파이",
            "spotify",
            "멜론",
            "melon",
            "지니뮤직",
            "openai",
            "chatgpt",
            "claude",
            "anthropic",
            "구글원",
            "google one",
            "노션",
            "notion",
            "어도비",
            "adobe",
            "마이크로소프트",
            "microsoft",
            "밀리의서재",
            "리디셀렉트",
            "oracle",
            "자동결제",
            "애플",
        ),
    ),
    # 2. General category rules
    (
        "교통/차량",
        (
            "티머니",
            "tmoney",
            "코레일",
            "korail",
            "고속버스",
            "시외버스",
            "버스",
            "지하철",
            "서울교통공사",
            "철도",
            "대중교통",
            "후불교통",
            "교통카드",
            "교통요금",
            "택시",
            "우버",
            "uber",
            "타다",
            "grab",
            "쏘카",
            "그린카",
            "하이패스",
            "한국도로공사",
            "통행료",
            "주차장",
            "주차",
            "아이파킹",
            "정비",
            "세차",
            "따릉이",
            "킥고잉",
            "지쿠터",
        ),
    ),
    (
        "의료/건강",
        (
            "동물병원",
            "병원",
            "의원",
            "클리닉",
            "치과",
            "한의원",
            "내과",
            "외과",
            "피부과",
            "안과",
            "이비인후과",
            "정형외과",
            "산부인과",
            "소아과",
            "정신건강",
            "성형외과",
            "약국",
            "보건소",
            "건강검진",
            "영양제",
            "물리치료",
            "도수치료",
            "헬스장",
            "헬스",
            "피트니스",
            "필라테스",
            "요가",
            "크로스핏",
            "스포츠센터",
            "수영장",
            "스포애니",
            "체육시설",
            "의료재단",
        ),
    ),
    (
        "여가/여행",
        (
            "cgv",
            "메가박스",
            "영화관",
            "시네마",
            "교보문고",
            "영풍문고",
            "알라딘",
            "인터파크",
            "티켓링크",
            "공연",
            "뮤지컬",
            "전시회",
            "미술관",
            "박물관",
            "에버랜드",
            "서울랜드",
            "원마운트",
            "아쿠아리움",
            "워터파크",
            "스키장",
            "골프",
            "볼링",
            "당구",
            "노래방",
            "pc방",
            "피시방",
            "방탈출",
            "보드게임",
            "만화카페",
            "스팀",
            "steam",
            "닌텐도",
            "플레이스테이션",
            "넥슨",
            "라이엇",
            "야놀자",
            "여기어때",
            "에어비앤비",
            "airbnb",
            "아고다",
            "agoda",
            "부킹닷컴",
            "booking.com",
            "호텔스닷컴",
            "hotels.com",
            "익스피디아",
            "트립닷컴",
            "트리바고",
            "면세점",
            "호텔",
            "hotel",
            "리조트",
            "resort",
            "소노인터내셔널",
            "펜션",
            "모텔",
            "게스트하우스",
            "풀빌라",
            "글램핑",
            "캠핑장",
            "하나투어",
            "모두투어",
            "마이리얼트립",
            "클룩",
            "klook",
            "항공",
            "airlines",
            "여행",
        ),
    ),
    (
        "식비",
        (
            # 마트·편의점·장보기
            "이마트24",
            "이마트",
            "emart",
            "롯데마트",
            "롯데슈퍼",
            "gs25",
            "gs더프레시",
            "gs the fresh",
            "gs수퍼",
            "세븐일레븐",
            "코리아세븐",
            "7-eleven",
            "하나로마트",
            "농협하나로",
            "홈플러스",
            "코스트코",
            "costco",
            "트레이더스",
            "노브랜드",
            "마켓컬리",
            "컬리",
            "오아시스마켓",
            "미니스톱",
            "킴스클럽",
            "ssg닷컴",
            "편의점",
            "마트",
            "슈퍼마켓",
            "슈퍼",
            "식자재",
            "정육점",
            "청과",
            "반찬가게",
            # 카페·간식·베이커리
            "투썸",
            "메가커피",
            "메가mgc",
            "이디야",
            "ediya",
            "컴포즈",
            "빽다방",
            "할리스",
            "파스쿠찌",
            "엔제리너스",
            "탐앤탐스",
            "커피빈",
            "폴바셋",
            "블루보틀",
            "더벤티",
            "매머드커피",
            "바나프레소",
            "감성커피",
            "공차",
            "아마스빈",
            "팔공티",
            "카페",
            "커피",
            "coffee",
            "cafe",
            "베이커리",
            "성심당",
            "노티드",
            "런던베이글",
            "던킨",
            "크리스피크림",
            "배스킨라빈스",
            "베스킨라빈스",
            "설빙",
            "디저트",
            "마카롱",
            "도넛",
            "와플",
            "붕어빵",
            "탕후루",
            "아이스크림",
            "케이크",
            "젤라또",
            "브런치",
            # 외식·음식점
            "김밥천국",
            "김가네",
            "본죽",
            "한솥",
            "쉐이크쉑",
            "파이브가이즈",
            "프랭크버거",
            "교촌치킨",
            "bhc",
            "bbq",
            "굽네치킨",
            "푸라닭",
            "네네치킨",
            "처갓집",
            "치킨",
            "도미노피자",
            "피자헛",
            "미스터피자",
            "파파존스",
            "피자",
            "아웃백",
            "빕스",
            "애슐리",
            "매드포갈릭",
            "엽기떡볶이",
            "신전떡볶이",
            "떡볶이",
            "분식",
            "국밥",
            "순대국",
            "해장국",
            "설렁탕",
            "곰탕",
            "감자탕",
            "찌개",
            "백반",
            "한정식",
            "삼겹살",
            "갈비",
            "고깃집",
            "한우",
            "곱창",
            "막창",
            "족발",
            "보쌈",
            "냉면",
            "칼국수",
            "수제비",
            "라면",
            "돈까스",
            "돈가스",
            "초밥",
            "스시",
            "라멘",
            "우동",
            "규동",
            "일식",
            "중식",
            "짜장면",
            "짬뽕",
            "마라탕",
            "양꼬치",
            "훠궈",
            "쌀국수",
            "파스타",
            "스테이크",
            "샤브샤브",
            "뷔페",
            "포케",
            "샐러드",
            "식당",
            "음식점",
            "한식",
            "포차",
            "호프",
            "이자카야",
            "맥주",
            "술집",
            "와인바",
            "푸드코트",
            "구내식당",
            "휴게소",
            "버거",
            "국수",
            "김밥",
            "만두",
            "빈대떡",
            "회관",
        ),
    ),
    (
        "쇼핑/생활",
        (
            "쿠팡",
            "coupang",
            "무신사",
            "29cm",
            "지그재그",
            "에이블리",
            "브랜디",
            "옥션",
            "위메프",
            "알리익스프레스",
            "aliexpress",
            "테무",
            "temu",
            "아마존",
            "amazon",
            "이케아",
            "ikea",
            "한샘",
            "전자랜드",
            "삼성스토어",
            "삼성디지털프라자",
            "lg베스트샵",
            "프리스비",
            "갤러리아",
            "ak플라자",
            "백화점",
            "아울렛",
            "스타필드",
            "유니클로",
            "uniqlo",
            "자라",
            "zara",
            "h&m",
            "스파오",
            "탑텐",
            "에잇세컨즈",
            "나이키",
            "nike",
            "아디다스",
            "adidas",
            "뉴발란스",
            "데카트론",
            "아모레퍼시픽",
            "이니스프리",
            "세포라",
            "아트박스",
            "문구",
            "의류",
            "패션",
            "화장품",
            "스토어",
            "쇼핑몰",
        ),
    ),
]

# Short ASCII keywords that require letter-boundary matching to avoid false positives
# (e.g., "CU" shouldn't match "SECURITY", "KT" shouldn't match "MARKET").
_BOUNDARY_CATEGORY_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("식비", re.compile(r"(?<![a-z])cu(?![a-z])", re.IGNORECASE)),
    ("주거/통신", re.compile(r"(?<![a-z])(?:skt|kt)(?![a-z])", re.IGNORECASE)),
    ("구독", re.compile(r"(?<![a-z])(?:flo|apple)(?![a-z])", re.IGNORECASE)),
    ("교통/차량", re.compile(r"(?<![a-z])(?:ktx|srt|gtx)(?![a-z])", re.IGNORECASE)),
]

# Payment method detection patterns (for Year-End Tax Deduction)
_CASH_RECEIPT_RE = re.compile(r"현금\s*영수증")
_EXPLICIT_CREDIT_RE = re.compile(r"(?:신용\s*카드|신용\s*승인|신용\s*결제|신용\s*취소|신용\s*\(|(?:^|[\s\[\(])신용(?=$|[\s\]\),]))")
_DEBIT_KEYWORD_RE = re.compile(
    r"(?:체크\s*카드|직불\s*카드?|선불\s*카드?|"
    r"(?:신한|삼성|현대|KB국민|국민|KB|우리|하나|롯데|NH농협|농협|NH|BC|비씨|IBK기업은행|IBK|씨티|수협|신협|새마을|우체국|카카오뱅크|토스뱅크)\s*체크|"
    r"체크\s*(?:\([0-9*]{4}\)|승인|결제|취소|이용)|"
    r"(?:^|[\s\[\(])체크(?!인|아웃)(?=$|[\s\]\),0-9]))",
    re.IGNORECASE,
)
_DEBIT_DEFAULT_ISSUERS = frozenset({"카카오뱅크", "토스뱅크", "인천e음"})
_INCHEON_EEUM_RE = re.compile(
    r"(?:인천\s*e음(?:카드)?|인천\s*이음(?:카드)?|이음카드|코나카드|코나아이|e음카드)",
    re.IGNORECASE,
)

# Tax special deduction classification (transit / culture / market)
_TRANSIT_EXCLUDE_RE = re.compile(
    r"(?:택시|카카오\s*t|카카오모빌리티|우버|uber|타다|코레일유통|"
    r"주유소|gs칼텍스|sk에너지|s-oil|에쓰오일|현대오일뱅크|충전소|"
    r"하이패스|한국도로공사|통행료|주차장|아이파킹|쏘카|그린카|항공|airlines)",
    re.IGNORECASE,
)
_TRANSIT_KEYWORDS: tuple[str, ...] = (
    "티머니",
    "tmoney",
    "교통카드",
    "후불교통",
    "코레일",
    "korail",
    "지하철",
    "버스",
    "서울교통공사",
    "부산교통공사",
    "대구교통공사",
    "인천교통공사",
    "대전교통공사",
    "광주교통공사",
    "철도",
    "신분당선",
    "대중교통",
    "캐시비",
    "이즐",
    "레일플러스",
    "교통요금",
)
_TRANSIT_BOUNDARY_RE = re.compile(r"(?<![a-z])(?:srt|ktx|gtx)(?![a-z])", re.IGNORECASE)

_CULTURE_KEYWORDS: tuple[str, ...] = (
    "교보문고",
    "예스24",
    "yes24",
    "알라딘",
    "영풍문고",
    "반디앤루니스",
    "서점",
    "문고",
    "cgv",
    "롯데시네마",
    "메가박스",
    "영화관",
    "시네마",
    "인터파크티켓",
    "인터파크 티켓",
    "티켓링크",
    "멜론티켓",
    "박물관",
    "미술관",
    "공연",
    "뮤지컬",
    "연극",
    "콘서트",
    "전시회",
    "예술의전당",
    "세종문화회관",
    "헬스",
    "피트니스",
    "필라테스",
    "수영장",
    "스포애니",
    "체육시설",
    "스포츠센터",
    "크로스핏",
    "요가",
)

_MARKET_KEYWORDS: tuple[str, ...] = (
    "전통시장",
    "재래시장",
    "광장시장",
    "망원시장",
    "남대문시장",
    "동대문시장",
    "통인시장",
    "경동시장",
    "모란시장",
    "서문시장",
    "국제시장",
    "자갈치시장",
    "부평깡통시장",
    "동문시장",
    "올레시장",
    "속초중앙시장",
    "전주남부시장",
)


def detect_payment_method(text: str, card_company: str = "") -> str:
    """Detect payment method ('credit' | 'debit' | 'cash_receipt') from SMS & issuer."""
    body = text if isinstance(text, str) else ""
    issuer = (card_company or "").strip() if isinstance(card_company, str) else ""

    if _CASH_RECEIPT_RE.search(body):
        return "cash_receipt"

    if _DEBIT_KEYWORD_RE.search(body):
        return "debit"

    if (
        issuer in _DEBIT_DEFAULT_ISSUERS or _INCHEON_EEUM_RE.search(body)
    ) and not _EXPLICIT_CREDIT_RE.search(body):
        return "debit"

    return "credit"


def classify_tax_special_type(merchant: str, category: str = "") -> str:
    """Classify merchant into Korean Year-End Tax special deduction type.

    Returns one of: 'transit', 'culture', 'market', 'none'.
    """
    _ = category  # Reserved for future category-aware heuristics
    if not merchant or not isinstance(merchant, str):
        return "none"

    normalized = re.sub(r"\s+", " ", merchant.strip()).lower()
    compact = normalized.replace(" ", "")
    if not normalized:
        return "none"

    # 1. Traditional markets (guard against '온누리약국' pharmacy franchise)
    for kw in _MARKET_KEYWORDS:
        if kw in normalized or kw in compact:
            return "market"
    if "온누리" in compact and "약국" not in compact:
        return "market"

    # 2. Public transit (explicitly excluding taxi, gas stations, tolls, parking, flights)
    if not _TRANSIT_EXCLUDE_RE.search(normalized):
        for kw in _TRANSIT_KEYWORDS:
            if kw in normalized or kw.replace(" ", "") in compact:
                return "transit"
        if _TRANSIT_BOUNDARY_RE.search(normalized):
            return "transit"

    # 3. Culture / books / performance / cinema / museum / gym & sports facilities
    for kw in _CULTURE_KEYWORDS:
        if kw in normalized or kw.replace(" ", "") in compact:
            return "culture"

    return "none"


def classify_category(merchant: str, amount: int | None = None) -> str:
    """Classify a Korean/English merchant name (and optional amount) into one of CATEGORIES."""
    if not merchant or not isinstance(merchant, str):
        return "기타"

    normalized = re.sub(r"\s+", " ", merchant.strip()).lower()
    compact = normalized.replace(" ", "")
    if not normalized:
        return "기타"

    # Amount-sensitive consensus rules (annual auto insurance & Coupang Wow membership)
    if amount is not None:
        abs_amt = abs(amount)
        if abs_amt >= 500_000 and any(kw in compact for kw in _AUTO_INSURANCE_MERCHANTS):
            return "교통/차량"
        if abs_amt in (4990, 7890) and "쿠팡(쿠페이)" in compact:
            return "구독"

    for category, keywords in _CATEGORY_RULES:
        for kw in keywords:
            if kw in normalized or kw.replace(" ", "") in compact:
                return category

    for category, pattern in _BOUNDARY_CATEGORY_RULES:
        if pattern.search(normalized):
            return category

    return "기타"


def _normalize_sender_digits(sender: str) -> str:
    digits = re.sub(r"\D", "", sender or "")
    if digits.startswith("82") and len(digits) >= 10:
        digits = digits[2:]
    return digits


def _detect_card_company(text: str, sender: str) -> tuple[str, bool]:
    """Return (card_company, matched_known), preferring the earliest match in text."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    header_chunk = "\n".join(lines[:2]) if lines else text

    best_company: str | None = None
    best_pos: int | None = None
    for company, pattern in _ISSUER_TEXT_PATTERNS:
        m = pattern.search(header_chunk)
        if m and (best_pos is None or m.start() < best_pos):
            best_pos = m.start()
            best_company = company
    if best_company is not None:
        return best_company, True

    for company, pattern in _ISSUER_TEXT_PATTERNS:
        m = pattern.search(text)
        if m and (best_pos is None or m.start() < best_pos):
            best_pos = m.start()
            best_company = company
    if best_company is not None:
        return best_company, True

    sender_digits = _normalize_sender_digits(sender)
    if sender_digits in SENDER_TO_CARD_COMPANY:
        return SENDER_TO_CARD_COMPANY[sender_digits], True

    # Also check suffix match for prefixed/internationalized sender numbers.
    for num, company in SENDER_TO_CARD_COMPANY.items():
        if sender_digits.endswith(num):
            return company, True

    return "기타카드", False


def _is_valid_last4(token: str) -> bool:
    if len(token) != 4:
        return False
    digit_count = sum(ch.isdigit() for ch in token)
    return digit_count >= 2 and all(ch.isdigit() or ch == "*" for ch in token)


def _extract_card_last4(text: str) -> str | None:
    # 1. Explicit label like 카드번호 1234 / ****-1234
    m = re.search(
        r"카드번호\s*[:.]?\s*(?:[0-9*]{4}-){0,3}([0-9*]{4})",
        text,
    )
    if m and _is_valid_last4(m.group(1)):
        return m.group(1)

    # 2. Masked full card number like ****-****-****-1234 or ****1234
    m = re.search(r"\*{4,}-?([0-9]{4})(?!\d)", text)
    if m and _is_valid_last4(m.group(1)):
        return m.group(1)

    # 3. Parenthesized 4-char digits/stars: 신한(1234), 홍*동(1234), 체크(8901), (5*6*)
    for m in re.finditer(r"\(([0-9*]{4})\)", text):
        cand = m.group(1)
        if _is_valid_last4(cand):
            return cand

    # 4. Attached directly to issuer/card token: 삼성5678승인, 신한1234, 삼성카드 5*6*
    m = re.search(
        r"(?:신한|삼성|현대|KB국민|국민|KB|우리|하나|롯데|NH농협|농협|NH|BC|비씨|"
        r"카카오뱅크|토스뱅크|IBK기업은행|IBK|씨티|체크|신용)(?:카드)?\s*([0-9*]{4})"
        r"(?=\s|승인|취소|결제|\)|$)",
        text,
        re.IGNORECASE,
    )
    if m and _is_valid_last4(m.group(1)):
        return m.group(1)

    # 5. Standalone masked 4-char token with at least one '*' on its own line/token: e.g. 5*6*, 1*23
    for m in re.finditer(r"(?<![0-9*])([0-9*]{4})(?![0-9*])", text):
        cand = m.group(1)
        if "*" in cand and _is_valid_last4(cand):
            return cand

    return None


def _parse_reference_datetime(received_at: str | None) -> datetime:
    if received_at and isinstance(received_at, str):
        raw = received_at.strip()
        if raw:
            iso = raw[:-1] if raw.endswith("Z") else raw
            try:
                dt = datetime.fromisoformat(iso)
                return dt.replace(tzinfo=None)
            except ValueError:
                pass
            for fmt in (
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%Y/%m/%d %H:%M:%S",
                "%Y/%m/%d %H:%M",
                "%Y-%m-%d",
            ):
                try:
                    return datetime.strptime(raw, fmt)
                except ValueError:
                    continue
    return datetime.now().replace(microsecond=0)


def _safe_datetime(
    year: int, month: int, day: int, hour: int, minute: int, second: int
) -> datetime | None:
    try:
        return datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None


def _resolve_year_for_md(
    month: int, day: int, hour: int, minute: int, second: int, ref: datetime
) -> datetime | None:
    cand = _safe_datetime(ref.year, month, day, hour, minute, second)
    if cand is None:
        # Handle Feb 29 when ref.year is not a leap year.
        for delta in (-1, 1, -2, -3):
            cand = _safe_datetime(ref.year + delta, month, day, hour, minute, second)
            if cand is not None:
                return cand
        return None

    diff_days = (cand - ref).days
    if diff_days > 30:
        prev = _safe_datetime(ref.year - 1, month, day, hour, minute, second)
        if prev is not None:
            return prev
    elif diff_days < -330:
        nxt = _safe_datetime(ref.year + 1, month, day, hour, minute, second)
        if nxt is not None:
            return nxt

    return cand


def _extract_datetime(text: str, ref: datetime) -> tuple[str, bool]:
    """Return (ISO YYYY-MM-DDTHH:MM:SS, found_in_sms)."""
    m = _DT_FULL_RE.search(text)
    if m:
        y = int(m.group(1))
        if y < 100:
            y += 2000
        dt = _safe_datetime(
            y,
            int(m.group(2)),
            int(m.group(3)),
            int(m.group(4)),
            int(m.group(5)),
            int(m.group(6) or 0),
        )
        if dt is not None:
            return dt.strftime("%Y-%m-%dT%H:%M:%S"), True

    m = _DT_MD_TIME_RE.search(text)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        hour, minute, sec = int(m.group(3)), int(m.group(4)), int(m.group(5) or 0)
        if 1 <= month <= 12 and 1 <= day <= 31 and 0 <= hour <= 23 and 0 <= minute <= 59:
            dt = _resolve_year_for_md(month, day, hour, minute, sec, ref)
            if dt is not None:
                return dt.strftime("%Y-%m-%dT%H:%M:%S"), True

    m = _DT_FULL_DATE_ONLY_RE.search(text)
    if m:
        dt = _safe_datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 0, 0, 0)
        if dt is not None:
            return dt.strftime("%Y-%m-%dT%H:%M:%S"), True

    # Strip foreign currency amounts before date-only MD matching so "USD 12.15"
    # is never confused with Dec 15 ("12.15").
    text_for_md_only = _FOREIGN_CODE_FIRST_RE.sub(" ", text)
    text_for_md_only = _FOREIGN_CODE_AFTER_RE.sub(" ", text_for_md_only)
    text_for_md_only = _FOREIGN_SYMBOL_RE.sub(" ", text_for_md_only)
    text_for_md_only = _FOREIGN_KO_RE.sub(" ", text_for_md_only)

    m = _DT_MD_ONLY_RE.search(text_for_md_only)
    if m:
        month = int(m.group(1) or m.group(3))
        day = int(m.group(2) or m.group(4))
        dt = _resolve_year_for_md(month, day, 0, 0, 0, ref)
        if dt is not None:
            return dt.strftime("%Y-%m-%dT%H:%M:%S"), True

    return ref.strftime("%Y-%m-%dT%H:%M:%S"), False


def _extract_accumulated_and_strip(text: str) -> tuple[int | None, str]:
    acc_amount: int | None = None
    m = _ACCUMULATED_RE.search(text)
    if m:
        digits = m.group(1).replace(",", "")
        if digits.isdigit():
            acc_amount = int(digits)
    cleaned = _ACCUMULATED_RE.sub(" ", text)
    cleaned = _BALANCE_RE.sub(" ", cleaned)
    return acc_amount, cleaned


def _extract_cashback_and_strip(
    text: str,
) -> tuple[int | None, int | None, str]:
    """Extract (prepaid_paid_amount, cashback_used_amount, cleaned_text).

    Earned cashback phrases ('캐시백 적립 1,200원', '캐시백 1,200원 적립', '적립 1,200원')
    are stripped without deducting from transaction spend.
    """
    cleaned = _CASHBACK_EARNED_RE.sub(" ", text)

    prepaid_amt: int | None = None
    pm = _PREPAID_PAID_RE.search(cleaned)
    if pm:
        digits = pm.group(1).replace(",", "")
        if digits.isdigit():
            prepaid_amt = int(digits)
        cleaned = _PREPAID_PAID_RE.sub(" ", cleaned)

    cashback_used: int | None = None
    cm = _CASHBACK_USED_RE.search(cleaned)
    if cm:
        digits = (cm.group(1) or cm.group(2) or "").replace(",", "")
        if digits.isdigit():
            cashback_used = int(digits)
        cleaned = _CASHBACK_USED_RE.sub(" ", cleaned)
    elif prepaid_amt is not None:
        # When explicit 충전금 is present alongside '캐시백 1,500원', treat that cashback as used
        bm = _BARE_CASHBACK_AMT_RE.search(cleaned)
        if bm:
            digits = bm.group(1).replace(",", "")
            if digits.isdigit():
                cashback_used = int(digits)
            cleaned = _BARE_CASHBACK_AMT_RE.sub(" ", cleaned)

    return prepaid_amt, cashback_used, cleaned


_BARE_COMMA_AMOUNT_RE = re.compile(
    r"(?<![가-힣A-Za-z0-9:/.\-])(-?[ \t]*)(\d{1,3}(?:,\d{3})+)(?![\d,A-Za-z가-힣%])"
)


def _extract_amount_and_currency(
    text: str, *, allow_bare_comma: bool = False
) -> tuple[int | None, str, bool]:
    """Return (raw_amount_int, currency, is_negative_amount)."""
    foreign_currency: str | None = None
    foreign_val: float | None = None
    foreign_neg = False

    for pat, mode in (
        (_FOREIGN_CODE_FIRST_RE, "code_first"),
        (_FOREIGN_CODE_AFTER_RE, "code_after"),
        (_FOREIGN_SYMBOL_RE, "symbol"),
        (_FOREIGN_KO_RE, "ko"),
    ):
        fm = pat.search(text)
        if fm:
            leading_neg = False
            if mode == "code_first":
                leading_neg = bool(fm.group(1))
                code = fm.group(2).upper()
                num_str = fm.group(3)
            elif mode == "code_after":
                num_str = fm.group(1) or fm.group(2)
                code = fm.group(3).upper()
            elif mode == "symbol":
                leading_neg = bool(fm.group(1))
                code = _SYMBOL_TO_CODE[fm.group(2)]
                num_str = fm.group(3)
            else:
                num_str = fm.group(1) or fm.group(2)
                code = _KO_TO_CODE[fm.group(3)]
            cleaned_num = num_str.replace(",", "").replace(" ", "")
            try:
                val = float(cleaned_num)
            except ValueError:
                continue
            if abs(val) > 0:
                foreign_currency = code
                foreign_neg = leading_neg or val < 0
                foreign_val = abs(val)
                break

    km = _KRW_AMOUNT_RE.search(text)
    if km:
        matched_str = km.group(0)
        num_str = (km.group(1) or km.group(2) or km.group(3) or "").replace(",", "").replace(" ", "")
        is_neg = num_str.startswith("-") or matched_str.lstrip().startswith("-")
        digits = num_str.lstrip("-")
        if digits.isdigit():
            raw_krw = int(digits)
            if raw_krw > 0:
                # If both overseas currency and KRW equivalent appear, use exact KRW
                # figure while recording the overseas currency code.
                currency = foreign_currency or "KRW"
                return raw_krw, currency, is_neg or foreign_neg

    if foreign_currency is not None and foreign_val is not None:
        rate = APPROX_KRW_RATES.get(foreign_currency, 1.0)
        converted_krw = max(1, int(round(foreign_val * rate)))
        return converted_krw, foreign_currency, foreign_neg

    if allow_bare_comma:
        # Match comma-formatted amounts when OCR drops '원' (e.g. "6,500", "-45,900")
        matches = list(_BARE_COMMA_AMOUNT_RE.finditer(text))
        if matches:
            # Prefer the last comma amount on the line/row (right-column amount)
            bm = matches[-1]
            is_neg = "-" in bm.group(1)
            digits = bm.group(2).replace(",", "")
            if digits.isdigit():
                val_int = int(digits)
                if 100 <= val_int <= 999_999_999:
                    return val_int, "KRW", is_neg

    return None, "KRW", False


def _extract_installment(text: str) -> tuple[int, bool]:
    m = _INSTALLMENT_RE.search(text)
    if not m:
        return 0, False
    for grp in (m.group(1), m.group(2), m.group(3)):
        if grp is not None:
            months = int(grp)
            return (months if 2 <= months <= 60 else 0), True
    return 0, True  # 일시불


# Patterns stripped during residue-based merchant extraction
_BOILERPLATE_LINE_RE = re.compile(
    r"(?:고객센터|문의\s*[:.]?\s*\d|본인이\s*아닌|승인번호\s*[:.]?\s*\d+|"
    r"https?://|www\.|카드사용알림|문자알림|이용안내|정상승인|정상처리)"
)

_HEADER_STRIP_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"\[(?:Web발신|국외발신|국제발신|웹발신|국세청|KB|KB국민|신한|삼성|현대|우리|하나|롯데|NH|NH농협|BC|비씨|IBK|씨티|카카오뱅크|토스뱅크|인천e음|인천이음|이음카드|코나카드|코나아이|승인|취소|현금영수증)\]",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:인천\s*e음(?:카드)?|인천\s*이음(?:카드)?|이음카드|코나카드|코나아이|e음카드)(?:\s*\([0-9*]{4}\))?",
        re.IGNORECASE,
    ),
    re.compile(r"현금\s*영수증(?:\s*(?:승인|취소|발행|결제))?"),
    re.compile(r"\(\s*(?:소득공제|지출증빙)\s*\)|소득공제|지출증빙"),
    re.compile(
        r"(?:신한|삼성|현대|KB국민|국민|KB|우리|하나|롯데|NH농협|농협|NH|BC|비씨|IBK기업은행|IBK기업|IBK|씨티|CITI|수협|신협|새마을|우체국|전북|광주|부산|대구|경남|제주)"
        r"(?:카드(?:[A-Za-z0-9+\-]+)?|체크(?:카드)?|신용(?:카드)?|법인(?:카드)?|은행(?:카드)?|BC|SK|채움)"
        r"(?:\s*\([0-9*]{4}\))?",
        re.IGNORECASE,
    ),
    re.compile(r"(?:카카오뱅크|토스뱅크)(?:\s*(?:체크카드|체크|카드))?", re.IGNORECASE),
    re.compile(r"토스카드", re.IGNORECASE),
    re.compile(
        r"(?:신한|삼성|현대|KB|국민|우리|하나|롯데|NH|농협|BC|비씨|IBK|씨티)"
        r"(?:\([0-9*]{4}\)|[0-9*]{4})(?=\s|승인|취소|결제|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:신한|삼성|현대|KB|국민|우리|하나|롯데|NH|농협|BC|비씨|IBK|씨티)"
        r"(?=\s*(?:해외승인|해외취소|승인취소|결제취소|체크승인|신용승인|승인|취소|결제))",
        re.IGNORECASE,
    ),
    re.compile(r"(?:체크카드|신용카드|법인카드|해외카드|직불카드|선불카드|체크(?!인|아웃)|신용(?!정보|평가|보증))(?:\([0-9*]{4}\))?"),
    re.compile(
        r"(?:해외\s*승인\s*취소|해외\s*승인|해외\s*취소|해외\s*결제|"
        r"승인\s*취소|결제\s*취소|매출\s*취소|부분\s*취소|전체\s*취소|취소\s*승인|"
        r"거래\s*취소|결제\s*완료|결제\s*승인|체크\s*승인|신용\s*승인|일시불\s*승인|"
        r"국내이용|해외이용|이용금액|결제금액|승인금액)"
    ),
    re.compile(r"(?:^|(?<=[\s\)\]0-9]))(?:승인|취소|결제|사용|발행)(?=$|[\s\(\[,.:])"),
    # Masked Korean personal names: 홍*동, 홍*동님, 김**, 이*수(1234)
    re.compile(r"[가-힣]{1,2}\*[가-힣*]{0,2}(?:\s*님)?(?:\([0-9*]{4}\))?"),
    # Unmasked Korean name with 님 suffix (2-4 Korean chars): 홍길동님
    re.compile(r"(?:^|(?<=\s))[가-힣]{2,4}님(?=$|[\s\(,.:])"),
    # Card numbers & last 4 digits (only strip masked 4-char tokens containing '*',
    # so merchant names with years like "포차 1943" stay intact)
    re.compile(r"카드번호\s*[:.]?\s*(?:[0-9*]{4}-){0,3}[0-9*]{4}"),
    re.compile(r"\*{4,}-?[0-9]{4}"),
    re.compile(r"\([0-9*]{4}\)"),
    re.compile(r"(?<![0-9A-Za-z가-힣*])(?=[0-9*]{4}(?![0-9A-Za-z가-힣*]))[0-9]*\*[0-9*]+"),
]


def _clean_merchant_candidate(s: str) -> str:
    s = re.sub(r"\(\s*\)", " ", s)
    s = re.sub(r"\[\s*\]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.strip(" -:/|,·•[]()<>")
    # Preserve valid trailing closing paren like 쿠팡(주) or 코레일(철도)
    return s


def _strip_merchant_edges(s: str) -> str:
    s = re.sub(r"\(\s*\)", " ", s)
    s = re.sub(r"\[\s*\]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Only strip unmatched leading/trailing punctuation without breaking "(주)"
    s = re.sub(r"^[\s\-:/|,·•>]+", "", s)
    s = re.sub(r"[\s\-:/|,·•<]+$", "", s)
    if s.startswith(")") or s.startswith("]"):
        s = s[1:].strip()
    if s.endswith("(") or s.endswith("["):
        s = s[:-1].strip()
    return s


def _extract_merchant(
    cleaned_no_acc: str, *, strip_bare_comma: bool = False
) -> tuple[str, bool]:
    # 1. Explicit label like 가맹점: 스타벅스 / 사용처: 쿠팡 / 이용처: GS25
    m = re.search(
        r"(?:가맹점명?|사용처|이용처|결제처)\s*[:：]?\s*([^\n]+)",
        cleaned_no_acc,
    )
    if m:
        cand = m.group(1)
        cand = _DT_FULL_RE.sub(" ", cand)
        cand = _DT_MD_TIME_RE.sub(" ", cand)
        cand = _KRW_AMOUNT_RE.sub(" ", cand)
        if strip_bare_comma:
            cand = _BARE_COMMA_AMOUNT_RE.sub(" ", cand)
        cand = _INSTALLMENT_RE.sub(" ", cand)
        cand = _strip_merchant_edges(cand)
        if cand:
            return cand, True

    # 2. Residue-based line extraction
    candidates: list[str] = []
    for raw_line in cleaned_no_acc.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _BOILERPLATE_LINE_RE.search(line):
            continue

        work = line
        work = _DT_FULL_RE.sub(" ", work)
        work = _DT_MD_TIME_RE.sub(" ", work)
        work = _DT_FULL_DATE_ONLY_RE.sub(" ", work)
        work = _DT_MD_ONLY_RE.sub(" ", work)
        work = _KRW_AMOUNT_RE.sub(" ", work)
        work = _FOREIGN_CODE_FIRST_RE.sub(" ", work)
        work = _FOREIGN_CODE_AFTER_RE.sub(" ", work)
        work = _FOREIGN_SYMBOL_RE.sub(" ", work)
        work = _FOREIGN_KO_RE.sub(" ", work)
        if strip_bare_comma:
            work = _BARE_COMMA_AMOUNT_RE.sub(" ", work)
        work = _INSTALLMENT_RE.sub(" ", work)

        for pat in _HEADER_STRIP_PATTERNS:
            work = pat.sub(" ", work)

        # Strip leftover isolated time like 14:23
        work = re.sub(r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)", " ", work)
        # Strip isolated single Korean status words left at edges
        work = re.sub(r"(?:^|(?<=\s))(?:승인|취소|결제|사용|원|님|환불|총|총액|합계|총결제)(?=$|\s)", " ", work)

        work = _strip_merchant_edges(work)
        if not work:
            continue
        # Reject pure digits / punctuation / phone numbers
        if re.fullmatch(r"[\d\s\-.,*:/()·•|]+", work):
            continue
        # Reject lone 1-char punctuation/symbol noise
        if len(work) == 1 and not re.match(r"[가-힣A-Za-z]", work):
            continue
        candidates.append(work)

    if candidates:
        # Prefer the last meaningful candidate if first line had residual card-product name,
        # otherwise if only one candidate exists, return it directly.
        if len(candidates) == 1:
            return candidates[0], True
        # Filter out obvious card-product-only fragments if another merchant line exists
        non_card_cands = [
            c
            for c in candidates
            if not re.search(r"(?:카드|체크|법인|신용|할인|포인트|알림|안내)$", c)
        ]
        chosen_pool = non_card_cands or candidates
        return chosen_pool[-1], True

    return "미확인 가맹점", False


def _compute_dedup_hash(
    card_company: str,
    raw_amount: int,
    tx_type: str,
    merchant: str,
    tx_datetime: str,
) -> str:
    norm_merchant = re.sub(r"\s+", " ", merchant.strip()).lower()
    payload = "|".join(
        [
            card_company.strip(),
            str(raw_amount),
            tx_type.strip().lower(),
            norm_merchant,
            tx_datetime[:16],
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fail_result(raw_sms: str, sender: str, error: str, tx_datetime: str = "") -> dict[str, Any]:
    return {
        "parsed": False,
        "card_company": "",
        "card_last4": None,
        "amount": 0,
        "raw_amount": 0,
        "currency": "KRW",
        "merchant": "",
        "category": "기타",
        "payment_method": "credit",
        "tax_special_type": "none",
        "tx_type": "approval",
        "installment_months": 0,
        "accumulated_amount": None,
        "tx_datetime": tx_datetime,
        "memo": "",
        "raw_sms": raw_sms,
        "sender": sender,
        "dedup_hash": "",
        "confidence": 0.0,
        "error": error,
    }


def _parse_single_card_sms(
    text: str,
    sender: str = "",
    received_at: str | None = None,
    *,
    fallback_card_company: str | None = None,
    fallback_payment_method: str | None = None,
    allow_usage_row: bool = False,
    allow_bare_comma: bool = False,
    explicit_merchant: str | None = None,
) -> dict[str, Any]:
    """Internal single-transaction parser shared by parse_card_sms and parse_multi_card_sms."""
    raw_sms = text if isinstance(text, str) else ""
    sender_clean = (sender or "").strip() if isinstance(sender, str) else ""
    ref_dt = _parse_reference_datetime(received_at)
    default_iso = ref_dt.strftime("%Y-%m-%dT%H:%M:%S")

    if not raw_sms.strip():
        return _fail_result(raw_sms, sender_clean, "빈 메시지입니다.", default_iso)

    normalized_text = normalize_ocr_text(raw_sms)
    if not normalized_text:
        return _fail_result(raw_sms, sender_clean, "빈 메시지입니다.", default_iso)

    # Reject non-transaction SMS early (declined/rejected, OTP/auth, ads, statements)
    if _REJECTED_TX_RE.search(normalized_text):
        return _fail_result(
            raw_sms, sender_clean, "승인 거절/실패 메시지입니다.", default_iso
        )

    if _NON_TX_SPAM_RE.search(normalized_text):
        return _fail_result(
            raw_sms, sender_clean, "카드 승인 내역이 아닌 안내/광고/인증 문자입니다.", default_iso
        )

    card_company, known_company = _detect_card_company(normalized_text, sender_clean)
    used_fallback_company = False
    if not known_company and fallback_card_company and fallback_card_company in CARD_COMPANIES:
        card_company = fallback_card_company
        known_company = card_company != "기타카드"
        used_fallback_company = True

    has_tx_signal = bool(_CARD_TX_SIGNAL_RE.search(normalized_text))

    # Reject pure bank deposit/withdrawal alerts without card transaction signal
    if _BANK_TRANSFER_ONLY_RE.search(normalized_text) and not re.search(
        r"(?:승인|결제|할부|일시불|취소|환불|체크카드|신용카드)", normalized_text
    ):
        return _fail_result(
            raw_sms, sender_clean, "계좌 입출금 알림으로 카드 결제 문자가 아닙니다.", default_iso
        )

    # Reject standalone top-up / cashback-reward rows not paired with a merchant payment
    if _TOPUP_OR_REWARD_ONLY_RE.search(normalized_text) and not _MERCHANT_PAYMENT_SIGNAL_RE.search(
        normalized_text
    ):
        return _fail_result(
            raw_sms, sender_clean, "충전/캐시백 적립 내역은 지출 거래가 아닙니다.", default_iso
        )

    # Extract accumulated spending & strip balance/accumulated before amount parsing
    accumulated_amount, text_no_acc = _extract_accumulated_and_strip(normalized_text)

    # Extract cashback earned (ignore), cashback used (deduct), and explicit 충전금
    prepaid_amt, cashback_used, text_no_cb = _extract_cashback_and_strip(text_no_acc)

    # Extract transaction amount & currency
    total_amount, currency, is_neg_amount = _extract_amount_and_currency(
        text_no_cb, allow_bare_comma=allow_bare_comma
    )

    memo = ""
    raw_amount: int | None = total_amount
    label_prefix = "인천e음 · " if card_company == "인천e음" else ""
    if prepaid_amt is not None and prepaid_amt > 0:
        raw_amount = prepaid_amt
        deducted = (
            cashback_used
            if cashback_used is not None and cashback_used > 0
            else (
                total_amount - prepaid_amt
                if total_amount is not None and total_amount > prepaid_amt
                else 0
            )
        )
        if deducted > 0:
            orig_total = (
                total_amount
                if total_amount is not None and total_amount > prepaid_amt
                else prepaid_amt + deducted
            )
            memo = f"{label_prefix}캐시백 {deducted:,}원 차감 (총 {orig_total:,}원)"
    elif (
        cashback_used is not None
        and total_amount is not None
        and total_amount > cashback_used > 0
    ):
        raw_amount = total_amount - cashback_used
        memo = f"{label_prefix}캐시백 {cashback_used:,}원 차감 (총 {total_amount:,}원)"

    if raw_amount is None or raw_amount <= 0:
        return _fail_result(
            raw_sms, sender_clean, "결제 금액을 찾을 수 없습니다.", default_iso
        )

    # Date & time (also handle time-only like "14:23" in usage rows using ref_dt's date)
    tx_datetime, found_dt = _extract_datetime(text_no_cb, ref_dt)
    if not found_dt and allow_usage_row:
        tm = re.search(r"(?<!\d)(\d{1,2}):(\d{2})(?::(\d{2}))?(?!\d)", text_no_cb)
        if tm:
            hh, mm, ss = int(tm.group(1)), int(tm.group(2)), int(tm.group(3) or 0)
            if 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59:
                dt_with_time = ref_dt.replace(hour=hh, minute=mm, second=ss)
                tx_datetime = dt_with_time.strftime("%Y-%m-%dT%H:%M:%S")
                found_dt = True

    # Must have either a recognized card company/sender, a card transaction keyword,
    # or usage-row mode
    if not known_company and not has_tx_signal and not allow_usage_row:
        return _fail_result(
            raw_sms, sender_clean, "카드 승인/결제 형식이 아닙니다.", default_iso
        )

    # Determine approval vs cancel:
    # In card-app usage lists (Toss, Shinhan SOL, KB Pay, KakaoBank, 인천e음), normal spending
    # is often displayed with a leading minus ("-12,500원"), whereas refunds/cancellations
    # explicitly say 취소/승인취소/결제취소/환불. Standard SMS keeps minus -> cancel.
    has_cancel_keyword = bool(_CANCEL_RE.search(normalized_text))
    if allow_usage_row:
        is_cancel = has_cancel_keyword
    else:
        is_cancel = has_cancel_keyword or is_neg_amount
    tx_type = "cancel" if is_cancel else "approval"
    signed_amount = -abs(raw_amount) if is_cancel else abs(raw_amount)

    # Card last 4 digits
    card_last4 = _extract_card_last4(normalized_text)

    # Installment months
    installment_months, found_installment = _extract_installment(text_no_cb)

    # Merchant, auto-category, and tax deduction fields
    if explicit_merchant and explicit_merchant.strip():
        merchant = explicit_merchant.strip()
        found_merchant = True
    else:
        merchant, found_merchant = _extract_merchant(
            text_no_cb, strip_bare_comma=allow_bare_comma
        )
    category = classify_category(merchant, amount=raw_amount)
    payment_method = detect_payment_method(normalized_text, card_company)
    if (
        used_fallback_company
        and payment_method == "credit"
        and fallback_payment_method in ("debit", "cash_receipt")
        and not _EXPLICIT_CREDIT_RE.search(normalized_text)
    ):
        payment_method = fallback_payment_method
    tax_special_type = classify_tax_special_type(merchant, category)

    # In usage-row mode, require a real merchant so summary/noise lines are rejected
    if allow_usage_row and not found_merchant:
        return _fail_result(
            raw_sms, sender_clean, "가맹점 정보를 식별할 수 없습니다.", tx_datetime
        )

    # If neither known issuer nor merchant nor explicit approval keyword, reject weak match
    if not known_company and not found_merchant and not found_dt:
        return _fail_result(
            raw_sms, sender_clean, "카드 거래 정보를 충분히 식별할 수 없습니다.", tx_datetime
        )

    dedup_hash = _compute_dedup_hash(
        card_company=card_company,
        raw_amount=raw_amount,
        tx_type=tx_type,
        merchant=merchant,
        tx_datetime=tx_datetime,
    )

    confidence = 0.50
    if known_company:
        confidence += 0.15
    if found_dt:
        confidence += 0.15
    if found_merchant:
        confidence += 0.10
    if has_tx_signal:
        confidence += 0.05
    if card_last4 or found_installment or accumulated_amount is not None:
        confidence += 0.05
    confidence = round(min(1.0, confidence), 2)

    return {
        "parsed": True,
        "card_company": card_company,
        "card_last4": card_last4,
        "amount": signed_amount,
        "raw_amount": raw_amount,
        "currency": currency,
        "merchant": merchant,
        "category": category,
        "payment_method": payment_method,
        "tax_special_type": tax_special_type,
        "tx_type": tx_type,
        "installment_months": installment_months,
        "accumulated_amount": accumulated_amount,
        "tx_datetime": tx_datetime,
        "memo": memo,
        "raw_sms": raw_sms,
        "sender": sender_clean,
        "dedup_hash": dedup_hash,
        "confidence": confidence,
        "error": None,
    }


def parse_card_sms(
    text: str,
    sender: str = "",
    received_at: str | None = None,
) -> dict[str, Any]:
    """Parse a Korean card approval or cancellation SMS into structured data."""
    return _parse_single_card_sms(text, sender=sender, received_at=received_at)


# ---------------------------------------------------------------------------
# Multi-SMS & Card-App Usage History Screenshot Parser
# ---------------------------------------------------------------------------

_WEB_MARKER_SPLIT_RE = re.compile(r"(?=\[(?:Web발신|국외발신|국제발신)\])")

# iPhone Messages date/time dividers & card-app date section headers (standalone lines only)
_IMESSAGE_DIVIDER_RE = re.compile(
    r"^(?:"
    r"(?:오늘|어제|그제)(?:\s*\(?[월화수목금토일](?:요일)?\)?)?(?:\s+(?:(?:오전|오후)\s*)?\d{1,2}:\d{2})?|"
    r"(?:20\d{2}년\s*)?\d{1,2}월\s*\d{1,2}일(?:\s*\(?[월화수목금토일](?:요일)?\)?)?(?:\s+(?:(?:오전|오후)\s*)?\d{1,2}:\d{2})?|"
    r"(?:오전|오후)\s*\d{1,2}:\d{2}|"
    r"20\d{2}[./\-]\d{1,2}[./\-]\d{1,2}(?:\s*\(?[월화수목금토일](?:요일)?\)?)?|"
    r"(?:0?[1-9]|1[0-2])[./](?:0?[1-9]|[12]\d|3[01])\s*(?:\([월화수목금토일](?:요일)?\)|[월화수목금토일]요일)"
    r")$"
)

_STANDALONE_DATE_HEADER_RE = re.compile(
    r"^(?:"
    r"(오늘|어제|그제)(?:\s*\(?[월화수목금토일](?:요일)?\)?)?|"
    r"(?:(20\d{2})\s*[년./\-]\s*)?(\d{1,2})\s*[월./\-]\s*(\d{1,2})일?"
    r"(?:\s*\(?[월화수목금토일](?:요일)?\)?)?"
    r")$"
)

_USAGE_APP_CONTEXT_RE = re.compile(
    r"(?:이용내역|승인내역|결제내역|사용내역|거래내역|카드내역|매출내역|이용\s*목록|소비내역|지출내역)"
)

_USAGE_SUMMARY_OR_UI_LINE_RE = re.compile(
    r"^(?:"
    r"(?:총|전체|월|월간|당월|이번\s*달|합계|이용\s*합계|총\s*이용금액|총\s*결제금액|결제예정금액|청구금액).*\d.*|"
    r".*(?:이용내역|승인내역|결제내역|사용내역|거래내역|카드내역|매출내역|소비내역|지출내역)$|"
    r"20\d{2}년\s*\d{1,2}월$|"
    r"(?:전체|최신순|과거순|필터|검색|더보기|닫기|완료|확인|문자\s*메시지|SMS|iMessage|LTE|5G|Wi-Fi)$|"
    r"총\s*\d+\s*건$|"
    r"\d{4}-\d{4}\s*[>〉›]?$"
    r")$",
    re.IGNORECASE,
)

_USAGE_SUBTITLE_KEYWORDS_RE = re.compile(
    r"(?:일시불|\d{1,2}\s*개월|할부|무이자|승인|결제|취소|환불|정상매입|매입|국내|해외|"
    r"충전\s*완료|충전|적립|지급|캐시백|충전금|"
    r"신한|삼성|현대|KB|국민|우리|하나|롯데|NH|농협|BC|비씨|카카오뱅크|토스뱅크|IBK|씨티|"
    r"인천\s*e음|인천\s*이음|이음카드|코나카드|코나아이|"
    r"카드|체크|신용|직불|현금영수증)",
    re.IGNORECASE,
)

_ISSUER_HEADER_LINE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"^(?:\[Web발신\]\s*)?(?:\[국세청\]\s*현금\s*영수증|현금\s*영수증\s*(?:승인|발행|취소)|"
        r"신한(?:카드|체크|법인|\([0-9*]{4}\)|[0-9*]{4}|승인|취소)|"
        r"삼성(?:카드|체크|법인|\([0-9*]{4}\)|[0-9*]{4}|승인|취소)|"
        r"현대(?:카드|체크|법인|\([0-9*]{4}\)|[A-Za-z0-9]*\s*(?:승인|취소|결제))|"
        r"(?:KB국민|국민|KB)(?:카드|체크|법인|\([0-9*]{4}\))|\[KB(?:국민)?\]|"
        r"우리(?:카드|체크|BC|법인|\([0-9*]{4}\)|[0-9*]{4}|승인|취소)|"
        r"하나(?:카드|체크|SK|법인|\([0-9*]{4}\)|[0-9*]{4}|승인|취소)|"
        r"롯데(?:카드|체크|법인|\([0-9*]{4}\)|[0-9*]{4}|승인|취소)|"
        r"(?:NH농협|농협|NH)(?:카드|체크|채움|법인|\([0-9*]{4}\))|\[NH(?:농협)?\]|"
        r"(?:BC|비씨)(?:카드|체크|법인|\([0-9*]{4}\)|[0-9*]{4}|승인|취소)|"
        r"(?:카카오뱅크|\[카카오뱅크\]|토스뱅크|\[토스뱅크\]|토스카드)|"
        r"(?:인천\s*e음(?:카드)?|인천\s*이음(?:카드)?|이음카드|코나카드|코나아이|e음카드)|"
        r"(?:IBK기업은행|IBK기업|IBK(?:카드|체크|\([0-9*]{4}\))|기업은행(?:카드|체크))|"
        r"(?:씨티(?:카드|체크|은행|\([0-9*]{4}\))|CITI(?:CARD|BANK)?))",
        re.IGNORECASE,
    )
]


def _is_issuer_header_start(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    # Ignore card-app title lines ("신한카드 이용내역") and card-app subtitle lines ("신한카드 · 일시불")
    if _USAGE_APP_CONTEXT_RE.search(stripped) or "·" in stripped:
        return False
    return any(p.search(stripped) for p in _ISSUER_HEADER_LINE_PATTERNS)


def _is_cashback_or_prepaid_detail_line(line: str) -> bool:
    """Return True if line is a cashback/prepaid breakdown detail line attached to a payment."""
    s = line.strip()
    if not s:
        return False
    return bool(_CASHBACK_OR_PREPAID_LINE_RE.match(s))


def _line_has_tx_amount(line: str, *, allow_bare_comma: bool = False) -> bool:
    if _is_cashback_or_prepaid_detail_line(line):
        return False
    _, cleaned = _extract_accumulated_and_strip(line)
    amt, _, _ = _extract_amount_and_currency(cleaned, allow_bare_comma=allow_bare_comma)
    return amt is not None and amt > 0


def _resolve_standalone_date_header(line: str, ref_dt: datetime) -> str | None:
    """Resolve standalone date header ('12월 31일 (목)', '12.31 (목)', '오늘', '어제') -> 'YYYY/MM/DD' or 'MM/DD'."""
    s = line.strip()
    if not s or _line_has_tx_amount(s):
        return None
    dm = _STANDALONE_DATE_HEADER_RE.match(s)
    if not dm:
        return None
    rel = dm.group(1)
    if rel:
        delta = {"오늘": 0, "어제": -1, "그제": -2}[rel]
        target = ref_dt + timedelta(days=delta)
        return target.strftime("%Y/%m/%d")
    yr, mo, dy = dm.group(2), dm.group(3), dm.group(4)
    if mo and dy and 1 <= int(mo) <= 12 and 1 <= int(dy) <= 31:
        return f"{yr}/{int(mo):02d}/{int(dy):02d}" if yr else f"{int(mo):02d}/{int(dy):02d}"
    return None


def _is_usage_subtitle_line(line: str) -> bool:
    """Return True if line is a card-app metadata/subtitle line (not a merchant name or amount).

    Examples:
      - '14:23 · 일시불'
      - '11:05 · 신한카드 Deep Dream · 일시불'
      - '19:40 · 3개월 할부'
      - '12/31 14:23 · 현대카드 ZERO'
      - '신한카드 Deep Dream · 일시불'
      - '3개월 할부' / '승인취소' / '14:23'
    """
    s = line.strip()
    if not s:
        return False
    if _is_cashback_or_prepaid_detail_line(s):
        return True
    if _line_has_tx_amount(s, allow_bare_comma=True):
        return False
    # Standalone time like "14:23"
    if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", s):
        return True
    # Pure installment/status/date-time line with no merchant residue
    if not _line_has_merchant_text(s):
        return True
    # Starts with time or date + separator/metadata ("11:05 · 신한카드 Deep Dream · 일시불")
    if re.match(r"^(?:\d{1,2}[./\-]\d{1,2}\s+)?\d{1,2}:\d{2}\s*(?:·|\||$)", s):
        return True
    # Contains middle-dot separator with card/payment metadata ("신한카드 Deep Dream · 일시불")
    if "·" in s and _USAGE_SUBTITLE_KEYWORDS_RE.search(s):
        parts = [p.strip() for p in s.split("·") if p.strip()]
        # If every segment is time/date/card/installment/status or a card product name paired with issuer
        meta_hits = sum(
            1
            for p in parts
            if _USAGE_SUBTITLE_KEYWORDS_RE.search(p)
            or _line_has_date_or_time(p)
            or not _line_has_merchant_text(p)
        )
        if meta_hits == len(parts):
            return True
    return False


def _block_looks_like_usage_row(block: str) -> bool:
    """Detect whether a single-amount block is a card-app row (e.g. 2/3-line Toss/SOL row) vs SMS."""
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    if not lines:
        return False
    # If it starts with a classic SMS issuer approval/cancel header, treat as SMS
    if _is_issuer_header_start(lines[0]):
        return False
    if any(_is_usage_subtitle_line(ln) for ln in lines):
        return True
    return False


def _detect_page_defaults(
    normalized: str, sender: str
) -> tuple[str | None, str | None, str]:
    """Detect page-level default (card_company, payment_method, inferred_sender) from header lines."""
    lines = [ln.strip() for ln in normalized.splitlines() if ln.strip()]
    header_lines = lines[:4]
    inferred_sender = sender

    # Check if top lines contain a known card issuer phone number (e.g. "1544-7200 >")
    if not inferred_sender:
        for ln in header_lines[:2]:
            digits = _normalize_sender_digits(ln)
            if digits in SENDER_TO_CARD_COMPANY:
                inferred_sender = digits
                break

    # Build header chunk strictly BEFORE the first transaction amount line
    pre_tx_lines: list[str] = []
    for ln in lines[:5]:
        if _line_has_tx_amount(ln) and not _USAGE_APP_CONTEXT_RE.search(ln):
            break
        pre_tx_lines.append(ln)
    header_text = "\n".join(pre_tx_lines)

    page_company: str | None = None
    if header_text:
        comp, known = _detect_card_company(header_text, inferred_sender)
        if known:
            page_company = comp
    elif inferred_sender:
        comp, known = _detect_card_company("", inferred_sender)
        if known:
            page_company = comp

    page_method: str | None = None
    if header_text:
        detected_m = detect_payment_method(header_text, page_company or "")
        if detected_m in ("debit", "cash_receipt"):
            page_method = detected_m
    elif page_company in _DEBIT_DEFAULT_ISSUERS:
        page_method = "debit"

    return page_company, page_method, inferred_sender


def _split_by_repeated_issuer_headers(chunk: str) -> list[str]:
    """Split a block when multiple issuer-headed SMS messages are stuck together."""
    lines = [ln for ln in chunk.splitlines() if ln.strip()]
    if len(lines) <= 1:
        return [chunk] if chunk.strip() else []

    groups: list[list[str]] = []
    current: list[str] = []
    current_has_issuer = False
    current_has_amount = False

    for ln in lines:
        is_hdr = _is_issuer_header_start(ln)
        if is_hdr and current and (current_has_amount or current_has_issuer):
            groups.append(current)
            current = [ln]
            current_has_issuer = True
            current_has_amount = _line_has_tx_amount(ln)
        else:
            current.append(ln)
            if is_hdr:
                current_has_issuer = True
            if _line_has_tx_amount(ln):
                current_has_amount = True

    if current:
        groups.append(current)

    return ["\n".join(g).strip() for g in groups if g]


def _split_into_candidate_blocks(
    normalized: str, ref_dt: datetime
) -> list[tuple[str, str | None]]:
    """Split OCR text into (block_text, optional_date_hint) pairs."""
    # 1. Ensure mid-line [Web발신] markers start on a new line
    prepared = _WEB_MARKER_SPLIT_RE.sub("\n", normalized)

    # 2. Split on [Web발신]/[국외발신]/[국제발신] and iMessage timestamp dividers
    raw_chunks: list[tuple[str, str | None]] = []
    buf: list[str] = []
    active_date_hint: str | None = None
    for raw_line in prepared.split("\n"):
        line = raw_line.strip()
        if not line:
            # Preserve blank-line separation
            buf.append("")
            continue
        if _IMESSAGE_DIVIDER_RE.match(line):
            if any(x.strip() for x in buf):
                raw_chunks.append(("\n".join(buf).strip(), active_date_hint))
            buf = []
            resolved_hint = _resolve_standalone_date_header(line, ref_dt)
            if resolved_hint is not None:
                active_date_hint = resolved_hint
            else:
                active_date_hint = None
            continue
        if re.match(r"^\[(?:Web발신|국외발신|국제발신)\]", line):
            if any(x.strip() for x in buf):
                raw_chunks.append(("\n".join(buf).strip(), active_date_hint))
            buf = [line]
            continue
        buf.append(line)

    if any(x.strip() for x in buf):
        raw_chunks.append(("\n".join(buf).strip(), active_date_hint))

    # 3. Split chunks on double newlines, then on repeated card issuer headers
    blocks: list[tuple[str, str | None]] = []
    for chunk, date_hint in raw_chunks:
        for para in re.split(r"\n\s*\n+", chunk):
            para = para.strip()
            if not para:
                continue
            for sub in _split_by_repeated_issuer_headers(para):
                blocks.append((sub, date_hint))

    return blocks


def _count_tx_amount_lines(block: str, *, allow_bare_comma: bool = False) -> int:
    count = 0
    for ln in block.splitlines():
        s = ln.strip()
        if not s or _USAGE_SUMMARY_OR_UI_LINE_RE.match(s):
            continue
        if _line_has_tx_amount(s, allow_bare_comma=allow_bare_comma):
            count += 1
    return count


def _line_has_date_or_time(line: str) -> bool:
    return bool(
        _DT_FULL_RE.search(line)
        or _DT_MD_TIME_RE.search(line)
        or _DT_FULL_DATE_ONLY_RE.search(line)
        or _DT_MD_ONLY_RE.search(line)
        or re.search(r"(?<!\d)\d{1,2}:\d{2}(?!\d)", line)
    )


def _line_has_merchant_text(line: str, *, strip_bare_comma: bool = False) -> bool:
    _, no_acc = _extract_accumulated_and_strip(line)
    _, found = _extract_merchant(no_acc, strip_bare_comma=strip_bare_comma)
    return found


def _apply_date_hint(text: str, date_hint: str | None) -> str:
    if not date_hint:
        return text
    if (
        _DT_FULL_RE.search(text)
        or _DT_MD_TIME_RE.search(text)
        or _DT_FULL_DATE_ONLY_RE.search(text)
        or _DT_MD_ONLY_RE.search(text)
    ):
        return text
    if re.search(r"(?<!\d)\d{1,2}:\d{2}(?!\d)", text):
        return re.sub(
            r"(?<!\d)(\d{1,2}:\d{2}(?::\d{2})?)(?!\d)",
            f"{date_hint} \\1",
            text,
            count=1,
        )
    return f"{date_hint} {text}"


def _parse_eeum_cash_row(
    row_text: str,
    *,
    sender: str = "",
    received_at: str | None = None,
    explicit_label: str | None = None,
    allow_bare_comma: bool = False,
) -> dict[str, Any] | None:
    """Parse a standalone 인천e음 cash/top-up/reward row for preview (eeum_kind='cash')."""
    normalized_row = normalize_ocr_text(row_text)
    if not normalized_row:
        return None
    if not _TOPUP_OR_REWARD_ONLY_RE.search(normalized_row):
        return None
    if _MERCHANT_PAYMENT_SIGNAL_RE.search(normalized_row):
        return None

    ref_dt = _parse_reference_datetime(received_at)
    acc_amt, text_no_acc = _extract_accumulated_and_strip(normalized_row)
    raw_amount, currency, is_neg = _extract_amount_and_currency(
        text_no_acc, allow_bare_comma=allow_bare_comma
    )
    if raw_amount is None or raw_amount <= 0:
        return None

    tx_datetime, found_dt = _extract_datetime(text_no_acc, ref_dt)
    if not found_dt:
        tm = re.search(r"(?<!\d)(\d{1,2}):(\d{2})(?::(\d{2}))?(?!\d)", text_no_acc)
        if tm:
            hh, mm, ss = int(tm.group(1)), int(tm.group(2)), int(tm.group(3) or 0)
            if 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59:
                tx_datetime = ref_dt.replace(hour=hh, minute=mm, second=ss).strftime(
                    "%Y-%m-%dT%H:%M:%S"
                )

    is_cancel = is_neg or bool(re.search(r"(?:충전\s*취소|환불|취소)", normalized_row))
    tx_type = "cancel" if is_cancel else "approval"
    abs_amt = abs(raw_amount)
    signed_amount = -abs_amt if is_cancel else abs_amt

    # Build clean label (e.g. "계좌 자동충전", "캐시백 적립", "캐시백 지급", "환불입금")
    label = (explicit_label or "").strip()
    if not label:
        first_non_meta = ""
        for ln in text_no_acc.splitlines():
            w = ln.strip()
            if not w:
                continue
            w = _DT_FULL_RE.sub(" ", w)
            w = _DT_MD_TIME_RE.sub(" ", w)
            w = _DT_FULL_DATE_ONLY_RE.sub(" ", w)
            w = _DT_MD_ONLY_RE.sub(" ", w)
            w = _KRW_AMOUNT_RE.sub(" ", w)
            if allow_bare_comma:
                w = _BARE_COMMA_AMOUNT_RE.sub(" ", w)
            w = re.sub(r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)", " ", w)
            w = re.sub(
                r"\[(?:Web발신|인천e음|인천이음|이음카드|코나카드|코나아이)\]",
                " ",
                w,
                flags=re.IGNORECASE,
            )
            w = _INCHEON_EEUM_RE.sub(" ", w)
            w = re.sub(r"[·•|+]", " ", w)
            w = _strip_merchant_edges(w)
            if w and not re.fullmatch(r"[\d\s\-.,*:/()]+", w):
                first_non_meta = w
                break
        label = first_non_meta

    if not label:
        if "자동충전" in normalized_row or "자동 충전" in normalized_row:
            label = "계좌 자동충전"
        elif "계좌충전" in normalized_row or "계좌 충전" in normalized_row:
            label = "계좌충전"
        elif "잔액충전" in normalized_row or "잔액 충전" in normalized_row:
            label = "잔액충전"
        elif "환불입금" in normalized_row or "환불 입금" in normalized_row:
            label = "환불입금"
        elif "인센티브" in normalized_row:
            label = "인센티브 지급"
        elif "캐시백" in normalized_row and "지급" in normalized_row:
            label = "캐시백 지급"
        elif "캐시백" in normalized_row:
            label = "캐시백 적립"
        else:
            label = "인천e음 충전"

    dedup_hash = _compute_dedup_hash(
        card_company="인천e음",
        raw_amount=abs_amt,
        tx_type=tx_type,
        merchant=label,
        tx_datetime=tx_datetime,
    )

    return {
        "parsed": True,
        "eeum_kind": "cash",
        "card_company": "인천e음",
        "card_last4": _extract_card_last4(normalized_row),
        "amount": signed_amount,
        "raw_amount": abs_amt,
        "currency": currency,
        "merchant": label,
        "category": "기타",
        "payment_method": "debit",
        "tax_special_type": "none",
        "tx_type": tx_type,
        "installment_months": 0,
        "accumulated_amount": acc_amt,
        "tx_datetime": tx_datetime,
        "memo": "인천e음 캐시·충전 (지출 제외 권장)",
        "raw_sms": row_text,
        "sender": (sender or "").strip(),
        "dedup_hash": dedup_hash,
        "confidence": 0.85,
        "error": None,
    }


def _parse_usage_list_block(
    block: str,
    *,
    default_card_company: str | None,
    default_payment_method: str | None,
    sender: str,
    received_at: str | None,
    has_page_card_context: bool,
    initial_date_str: str | None = None,
    allow_bare_comma: bool = False,
    include_eeum_cash: bool = False,
) -> list[dict[str, Any]]:
    """Extract multiple usage rows (1-line, 2-line, or 3-line card-app items)."""
    ref_dt = _parse_reference_datetime(received_at)
    raw_lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    assembled: list[tuple[str, str | None]] = []  # (row_text, explicit_merchant)
    current_date_str: str | None = initial_date_str

    i = 0
    n = len(raw_lines)
    while i < n:
        ln = raw_lines[i]

        # Track standalone date section headers ('12월 31일 (목)', '12.31 (목)', '오늘', '어제')
        resolved_date = _resolve_standalone_date_header(ln, ref_dt)
        if resolved_date is not None:
            current_date_str = resolved_date
            i += 1
            continue

        # Skip app headers, summary totals, and chrome UI strings
        if _USAGE_SUMMARY_OR_UI_LINE_RE.match(ln):
            i += 1
            continue

        # Standalone single-line cash/reward row (not attached to a preceding payment row)
        if (
            include_eeum_cash
            and _is_cashback_or_prepaid_detail_line(ln)
            and _TOPUP_OR_REWARD_ONLY_RE.search(ln)
            and not _MERCHANT_PAYMENT_SIGNAL_RE.search(ln)
        ):
            row_text = _apply_date_hint(ln, current_date_str)
            assembled.append((row_text, None))
            i += 1
            continue

        has_amt = _line_has_tx_amount(ln, allow_bare_comma=allow_bare_comma)
        is_sub = _is_usage_subtitle_line(ln)
        has_merch = (not is_sub) and _line_has_merchant_text(
            ln, strip_bare_comma=allow_bare_comma
        )

        row_parts: list[str] = []
        explicit_merchant: str | None = None

        if has_amt and has_merch:
            # Pattern 1: Single-line row ("12/30 스타벅스 강남점 6,500원" or "배달의민족 28,500원")
            _, no_acc = _extract_accumulated_and_strip(ln)
            m_cand, m_found = _extract_merchant(no_acc, strip_bare_comma=allow_bare_comma)
            if m_found:
                explicit_merchant = m_cand
            row_parts.append(ln)
            i += 1
            # Attach trailing subtitle line(s), e.g. "19:40 · 3개월 할부" or "11:05 · 신한카드 Deep Dream · 일시불"
            while (
                i < n
                and _resolve_standalone_date_header(raw_lines[i], ref_dt) is None
                and not _USAGE_SUMMARY_OR_UI_LINE_RE.match(raw_lines[i])
                and _is_usage_subtitle_line(raw_lines[i])
            ):
                row_parts.append(raw_lines[i])
                i += 1
        elif not has_amt and has_merch:
            # Pattern 2 & 3: Merchant line followed by optional subtitle(s) + amount line (+ optional trailing subtitle)
            # e.g. "스타벅스 강남역점\n14:23 · 일시불\n6,500원"
            # or   "쿠팡(주)\n11:05 · 신한카드 Deep Dream · 일시불\n-45,900원"
            # or   "스타벅스 강남점\n12/30 14:20  6,500원"
            # or   "올리브영 강남점\n-32,000원\n15:10 · 삼성카드 · 일시불"
            look = i + 1
            sub_lines: list[str] = []
            while (
                look < n
                and len(sub_lines) < 2
                and _resolve_standalone_date_header(raw_lines[look], ref_dt) is None
                and not _USAGE_SUMMARY_OR_UI_LINE_RE.match(raw_lines[look])
                and _is_usage_subtitle_line(raw_lines[look])
            ):
                sub_lines.append(raw_lines[look])
                look += 1

            if (
                look < n
                and not _USAGE_SUMMARY_OR_UI_LINE_RE.match(raw_lines[look])
                and _line_has_tx_amount(raw_lines[look], allow_bare_comma=allow_bare_comma)
                and not _line_has_merchant_text(
                    raw_lines[look], strip_bare_comma=allow_bare_comma
                )
            ):
                _, no_acc = _extract_accumulated_and_strip(ln)
                m_cand, m_found = _extract_merchant(no_acc, strip_bare_comma=allow_bare_comma)
                if m_found:
                    explicit_merchant = m_cand
                row_parts.append(ln)
                row_parts.extend(sub_lines)
                row_parts.append(raw_lines[look])
                i = look + 1
                is_current_topup = bool(
                    _TOPUP_OR_REWARD_ONLY_RE.search("\n".join(row_parts))
                    and not _MERCHANT_PAYMENT_SIGNAL_RE.search("\n".join(row_parts))
                )
                # Attach optional trailing subtitle line after amount (e.g. "15:10 · 삼성카드 · 일시불"
                # or "캐시백 사용 2,500원" attached to a payment row — never swallow a standalone
                # cashback reward line onto a preceding top-up row!)
                while (
                    i < n
                    and _resolve_standalone_date_header(raw_lines[i], ref_dt) is None
                    and not _USAGE_SUMMARY_OR_UI_LINE_RE.match(raw_lines[i])
                    and _is_usage_subtitle_line(raw_lines[i])
                    and not (
                        is_current_topup and _is_cashback_or_prepaid_detail_line(raw_lines[i])
                    )
                ):
                    row_parts.append(raw_lines[i])
                    i += 1
            else:
                i += 1
                continue
        elif not has_amt and (is_sub or _line_has_date_or_time(ln)) and i + 1 < n:
            # Pattern 4: Leading subtitle/date line followed by merchant+amount (or merchant + sub + amount)
            nxt = raw_lines[i + 1]
            if (
                not _USAGE_SUMMARY_OR_UI_LINE_RE.match(nxt)
                and _line_has_tx_amount(nxt, allow_bare_comma=allow_bare_comma)
                and _line_has_merchant_text(nxt, strip_bare_comma=allow_bare_comma)
            ):
                _, no_acc = _extract_accumulated_and_strip(nxt)
                m_cand, m_found = _extract_merchant(no_acc, strip_bare_comma=allow_bare_comma)
                if m_found:
                    explicit_merchant = m_cand
                row_parts.extend([ln, nxt])
                i += 2
            elif (
                not _USAGE_SUMMARY_OR_UI_LINE_RE.match(nxt)
                and not _line_has_tx_amount(nxt, allow_bare_comma=allow_bare_comma)
                and not _is_usage_subtitle_line(nxt)
                and _line_has_merchant_text(nxt, strip_bare_comma=allow_bare_comma)
            ):
                # 4-line pattern: date/time -> merchant -> optional subtitle -> amount
                look = i + 2
                mid_subs: list[str] = []
                while (
                    look < n
                    and len(mid_subs) < 2
                    and _is_usage_subtitle_line(raw_lines[look])
                ):
                    mid_subs.append(raw_lines[look])
                    look += 1
                if (
                    look < n
                    and _line_has_tx_amount(raw_lines[look], allow_bare_comma=allow_bare_comma)
                    and not _line_has_merchant_text(
                        raw_lines[look], strip_bare_comma=allow_bare_comma
                    )
                ):
                    _, no_acc = _extract_accumulated_and_strip(nxt)
                    m_cand, m_found = _extract_merchant(
                        no_acc, strip_bare_comma=allow_bare_comma
                    )
                    if m_found:
                        explicit_merchant = m_cand
                    row_parts.append(ln)
                    row_parts.append(nxt)
                    row_parts.extend(mid_subs)
                    row_parts.append(raw_lines[look])
                    i = look + 1
                else:
                    i += 1
                    continue
            else:
                i += 1
                continue
        else:
            i += 1
            continue

        row_text = _apply_date_hint("\n".join(row_parts), current_date_str)
        assembled.append((row_text, explicit_merchant))

    # Parse assembled rows
    parsed_candidates: list[dict[str, Any]] = []
    for row_text, explicit_merchant in assembled:
        parsed = _parse_single_card_sms(
            row_text,
            sender=sender,
            received_at=received_at,
            fallback_card_company=default_card_company or "기타카드",
            fallback_payment_method=default_payment_method,
            allow_usage_row=True,
            allow_bare_comma=allow_bare_comma,
            explicit_merchant=explicit_merchant,
        )
        if parsed["parsed"]:
            if include_eeum_cash:
                parsed["eeum_kind"] = "usage"
            parsed_candidates.append(parsed)
        elif include_eeum_cash:
            cash_item = _parse_eeum_cash_row(
                row_text,
                sender=sender,
                received_at=received_at,
                explicit_label=explicit_merchant,
                allow_bare_comma=allow_bare_comma,
            )
            if cash_item is not None:
                parsed_candidates.append(cash_item)

    if not parsed_candidates:
        return []

    # Guard against non-card plain lists (e.g. "오늘 장볼 것\n사과 5,000원\n우유 3,000원"):
    # Accept if page has card/usage context, OR any row has date/time/card/payment signal,
    # OR >= 2 recognized commercial merchants (cropped card-app screenshot with no header!).
    has_strong_signal = has_page_card_context or bool(initial_date_str)
    if not has_strong_signal:
        has_row_meta = any(
            _line_has_date_or_time(rt)
            or bool(_CARD_TX_SIGNAL_RE.search(rt))
            or bool(re.search(r"-\s*[\d,]+", rt))
            for rt, _ in assembled
        )
        recognized_merchants = sum(
            1 for item in parsed_candidates if item["category"] != "기타"
        )
        if not has_row_meta and recognized_merchants < 2:
            return []

    return parsed_candidates


def parse_multi_card_sms(
    text: str,
    sender: str = "",
    received_at: str | None = None,
    include_eeum_cash: bool = False,
) -> list[dict[str, Any]]:
    """Extract 1 or multiple valid card transactions from OCR/multi-SMS text.

    When `include_eeum_cash=True`, every regular merchant payment/cancel gets
    `eeum_kind="usage"` and standalone 인천e음 top-up/reward rows are also
    returned with `eeum_kind="cash"` for preview filtering before saving.
    """
    if not isinstance(text, str) or not text.strip():
        return []

    normalized = normalize_ocr_text(text)
    if not normalized:
        return []

    ref_dt = _parse_reference_datetime(received_at)
    page_company, page_method, inferred_sender = _detect_page_defaults(normalized, sender)
    has_usage_app_header = bool(_USAGE_APP_CONTEXT_RE.search(normalized))
    has_page_card_context = bool(
        page_company
        or has_usage_app_header
        or _CARD_TX_SIGNAL_RE.search(normalized)
    )
    # Enable bare comma-formatted amounts without '원' when the screenshot looks like a
    # multi-row usage list (2+ comma amounts or explicit card-app history header)
    total_bare_amount_lines = _count_tx_amount_lines(normalized, allow_bare_comma=True)
    allow_bare_comma = total_bare_amount_lines >= 2 or has_usage_app_header

    blocks = _split_into_candidate_blocks(normalized, ref_dt)
    collected: list[dict[str, Any]] = []

    for block, date_hint in blocks:
        if not block.strip():
            continue

        tx_amount_lines = _count_tx_amount_lines(block, allow_bare_comma=allow_bare_comma)
        has_web_tag = bool(re.search(r"\[(?:Web발신|국외발신|국제발신)\]", block))

        # Multi-row card-app usage history block, OR single usage-style card-app block
        if not has_web_tag and (
            tx_amount_lines >= 2
            or (
                tx_amount_lines >= 1
                and (has_usage_app_header or _block_looks_like_usage_row(block))
            )
        ):
            row_items = _parse_usage_list_block(
                block,
                default_card_company=page_company,
                default_payment_method=page_method,
                sender=inferred_sender,
                received_at=received_at,
                has_page_card_context=has_page_card_context,
                initial_date_str=date_hint,
                allow_bare_comma=allow_bare_comma,
                include_eeum_cash=include_eeum_cash,
            )
            if row_items:
                collected.extend(row_items)
                continue

        # Standard single SMS block parse (with page-level fallback only if block lacks issuer)
        block_with_date = _apply_date_hint(block, date_hint)
        res = _parse_single_card_sms(
            block_with_date,
            sender=inferred_sender,
            received_at=received_at,
            fallback_card_company=page_company,
            fallback_payment_method=page_method,
            allow_usage_row=False,
        )
        if res["parsed"]:
            if include_eeum_cash:
                res["eeum_kind"] = "usage"
            collected.append(res)
            continue

        # Fallback: single card-app usage row (e.g. separated from header by blank line or date divider)
        if tx_amount_lines >= 1:
            row_items = _parse_usage_list_block(
                block,
                default_card_company=page_company,
                default_payment_method=page_method,
                sender=inferred_sender,
                received_at=received_at,
                has_page_card_context=has_page_card_context,
                initial_date_str=date_hint,
                allow_bare_comma=allow_bare_comma,
                include_eeum_cash=include_eeum_cash,
            )
            if row_items:
                collected.extend(row_items)
                continue

        # Standalone 인천e음 cash/top-up/reward block (e.g. "캐시백 지급 +5,000원") when previewing cash
        if include_eeum_cash:
            cash_item = _parse_eeum_cash_row(
                block_with_date,
                sender=inferred_sender,
                received_at=received_at,
                allow_bare_comma=allow_bare_comma,
            )
            if cash_item is not None:
                collected.append(cash_item)

    # Final fallback: try parsing the whole normalized blob directly as 1 SMS
    # (or as a whole usage-history list if splitting fragmented 2/3-line pairs)
    if not collected:
        direct = _parse_single_card_sms(
            normalized,
            sender=inferred_sender,
            received_at=received_at,
            fallback_card_company=page_company,
            fallback_payment_method=page_method,
            allow_usage_row=False,
        )
        if direct["parsed"]:
            if include_eeum_cash:
                direct["eeum_kind"] = "usage"
            collected.append(direct)
        else:
            collected.extend(
                _parse_usage_list_block(
                    normalized,
                    default_card_company=page_company,
                    default_payment_method=page_method,
                    sender=inferred_sender,
                    received_at=received_at,
                    has_page_card_context=has_page_card_context,
                    allow_bare_comma=allow_bare_comma,
                    include_eeum_cash=include_eeum_cash,
                )
            )
            if not collected and include_eeum_cash:
                cash_item = _parse_eeum_cash_row(
                    normalized,
                    sender=inferred_sender,
                    received_at=received_at,
                    allow_bare_comma=allow_bare_comma,
                )
                if cash_item is not None:
                    collected.append(cash_item)

    # Deduplicate by dedup_hash while preserving original order
    seen_hashes: set[str] = set()
    unique_items: list[dict[str, Any]] = []
    for item in collected:
        if not item.get("parsed"):
            continue
        if include_eeum_cash and "eeum_kind" not in item:
            item["eeum_kind"] = "usage"
        dh = item.get("dedup_hash", "")
        if dh and dh in seen_hashes:
            continue
        if dh:
            seen_hashes.add(dh)
        unique_items.append(item)

    return unique_items
