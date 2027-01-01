"""Comprehensive unit tests for backend.sms_parser."""

from __future__ import annotations

import hashlib
import unittest

from backend.sms_parser import (
    CARD_COMPANIES,
    CATEGORIES,
    SAMPLE_SMS_LIST,
    classify_category,
    classify_tax_special_type,
    detect_payment_method,
    normalize_ocr_text,
    parse_card_sms,
    parse_multi_card_sms,
)

EXPECTED_RESULT_KEYS = {
    "parsed",
    "card_company",
    "card_last4",
    "amount",
    "raw_amount",
    "currency",
    "merchant",
    "category",
    "payment_method",
    "tax_special_type",
    "tx_type",
    "installment_months",
    "accumulated_amount",
    "tx_datetime",
    "memo",
    "raw_sms",
    "sender",
    "dedup_hash",
    "confidence",
    "error",
}


class TestMajorIssuers(unittest.TestCase):
    REF_TIME = "2026-05-20T18:00:00"

    def _assert_contract(self, res: dict) -> None:
        self.assertEqual(set(res.keys()), EXPECTED_RESULT_KEYS)
        self.assertIsInstance(res["parsed"], bool)
        self.assertIsInstance(res["amount"], int)
        self.assertIsInstance(res["raw_amount"], int)
        self.assertIsInstance(res["installment_months"], int)
        self.assertIsInstance(res["confidence"], float)
        self.assertIn(res["tx_type"], ("approval", "cancel"))
        self.assertIn(res["category"], CATEGORIES)
        self.assertIn(res["payment_method"], ("credit", "debit", "cash_receipt"))
        self.assertIn(res["tax_special_type"], ("none", "transit", "culture", "market"))
        if res["parsed"]:
            self.assertIn(res["card_company"], CARD_COMPANIES)
            self.assertIsNone(res["error"])
            self.assertEqual(len(res["dedup_hash"]), 64)
            self.assertRegex(res["tx_datetime"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

    def test_01_shinhan_multiline(self) -> None:
        sms = (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 05/12 14:23\n"
            "15,800원 일시불\n"
            "스타벅스코리아\n"
            "누적 342,500원"
        )
        res = parse_card_sms(sms, sender="1544-7200", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "신한카드")
        self.assertEqual(res["card_last4"], "1234")
        self.assertEqual(res["amount"], 15800)
        self.assertEqual(res["raw_amount"], 15800)
        self.assertEqual(res["currency"], "KRW")
        self.assertEqual(res["merchant"], "스타벅스코리아")
        self.assertEqual(res["category"], "식비")
        self.assertEqual(res["tx_type"], "approval")
        self.assertEqual(res["installment_months"], 0)
        self.assertEqual(res["accumulated_amount"], 342500)
        self.assertEqual(res["tx_datetime"], "2026-05-12T14:23:00")

    def test_02_shinhan_single_line(self) -> None:
        sms = "[Web발신] 신한카드(1234)승인 홍*동 12,500원(일시불) 03/15 12:30 배달의민족 누적125,400원"
        res = parse_card_sms(sms, received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "신한카드")
        self.assertEqual(res["card_last4"], "1234")
        self.assertEqual(res["amount"], 12500)
        self.assertEqual(res["merchant"], "배달의민족")
        self.assertEqual(res["category"], "식비")
        self.assertEqual(res["accumulated_amount"], 125400)
        self.assertEqual(res["tx_datetime"], "2026-03-15T12:30:00")

    def test_03_samsung_multiline_installment(self) -> None:
        sms = (
            "[Web발신]\n"
            "삼성카드승인 홍*동\n"
            "5*6*\n"
            "05/14 19:20\n"
            "쿠팡(주)\n"
            "45,900원 3개월\n"
            "누적1,234,567원"
        )
        res = parse_card_sms(sms, sender="1588-8700", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "삼성카드")
        self.assertEqual(res["card_last4"], "5*6*")
        self.assertEqual(res["amount"], 45900)
        self.assertEqual(res["merchant"], "쿠팡(주)")
        self.assertEqual(res["category"], "쇼핑/생활")
        self.assertEqual(res["installment_months"], 3)
        self.assertEqual(res["accumulated_amount"], 1234567)

    def test_04_samsung_compact_digits_attached(self) -> None:
        sms = (
            "[Web발신]\n"
            "삼성5678승인\n"
            "홍*동\n"
            "32,000원 일시불\n"
            "05/14 13:15 올리브영 강남점\n"
            "누적 520,000원"
        )
        res = parse_card_sms(sms, received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "삼성카드")
        self.assertEqual(res["card_last4"], "5678")
        self.assertEqual(res["amount"], 32000)
        self.assertEqual(res["merchant"], "올리브영 강남점")
        self.assertEqual(res["category"], "쇼핑/생활")
        self.assertEqual(res["accumulated_amount"], 520000)

    def test_05_hyundai_zero_padded_installment(self) -> None:
        sms = (
            "[Web발신]\n"
            "현대카드M 승인 홍*동\n"
            "120,000원 03개월할부\n"
            "05/15 15:40 무신사스토어\n"
            "누적 602,000원"
        )
        res = parse_card_sms(sms, sender="1577-6200", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "현대카드")
        self.assertEqual(res["amount"], 120000)
        self.assertEqual(res["installment_months"], 3)
        self.assertEqual(res["merchant"], "무신사스토어")
        self.assertEqual(res["category"], "쇼핑/생활")
        self.assertEqual(res["accumulated_amount"], 602000)

    def test_06_kb_kookmin_multiline(self) -> None:
        sms = (
            "[Web발신]\n"
            "KB국민카드승인\n"
            "홍*동님\n"
            "05/16 09:15\n"
            "4,500원\n"
            "일시불\n"
            "투썸플레이스\n"
            "누적215,400원"
        )
        res = parse_card_sms(sms, sender="1588-1688", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "KB국민카드")
        self.assertEqual(res["amount"], 4500)
        self.assertEqual(res["merchant"], "투썸플레이스")
        self.assertEqual(res["category"], "식비")
        self.assertEqual(res["accumulated_amount"], 215400)

    def test_07_kb_check_card_with_last4(self) -> None:
        sms = (
            "[Web발신]\n"
            "KB국민체크(8901)\n"
            "홍*동님\n"
            "05/16 11:30\n"
            "7,200원\n"
            "CU서초점\n"
            "사용"
        )
        res = parse_card_sms(sms, received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "KB국민카드")
        self.assertEqual(res["card_last4"], "8901")
        self.assertEqual(res["amount"], 7200)
        self.assertEqual(res["merchant"], "CU서초점")
        self.assertEqual(res["category"], "식비")

    def test_08_kb_compact_bracket(self) -> None:
        sms = "[Web발신]\n[KB]05/16 18:20 23,000원 이마트24 승인 홍*동"
        res = parse_card_sms(sms, received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "KB국민카드")
        self.assertEqual(res["amount"], 23000)
        self.assertEqual(res["merchant"], "이마트24")
        self.assertEqual(res["category"], "식비")

    def test_09_woori_card(self) -> None:
        sms = (
            "[Web발신]\n"
            "우리(4321)승인\n"
            "홍*동님\n"
            "18,500원 일시불\n"
            "05/17 12:45\n"
            "김밥천국 강남점\n"
            "누적 310,000원"
        )
        res = parse_card_sms(sms, sender="1588-9955", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "우리카드")
        self.assertEqual(res["card_last4"], "4321")
        self.assertEqual(res["amount"], 18500)
        self.assertEqual(res["merchant"], "김밥천국 강남점")
        self.assertEqual(res["category"], "식비")

    def test_10_hana_card_single_line(self) -> None:
        sms = "[Web발신] 하나(2468)승인 홍*동 35,000원 일시불 05/18 14:20 홈플러스 누적450,000원"
        res = parse_card_sms(sms, sender="1800-1111", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "하나카드")
        self.assertEqual(res["card_last4"], "2468")
        self.assertEqual(res["amount"], 35000)
        self.assertEqual(res["merchant"], "홈플러스")
        self.assertEqual(res["category"], "식비")
        self.assertEqual(res["accumulated_amount"], 450000)

    def test_11_lotte_card(self) -> None:
        sms = (
            "[Web발신]\n"
            "롯데(7788)승인 홍*동\n"
            "54,000원 일시불\n"
            "05/19 16:30\n"
            "코레일(철도)\n"
            "누적 620,000원"
        )
        res = parse_card_sms(sms, sender="1588-8100", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "롯데카드")
        self.assertEqual(res["card_last4"], "7788")
        self.assertEqual(res["amount"], 54000)
        self.assertEqual(res["merchant"], "코레일(철도)")
        self.assertEqual(res["category"], "교통/차량")

    def test_12_nh_nonghyup_card(self) -> None:
        sms = (
            "[Web발신]\n"
            "NH농협체크(3344)승인 홍*동\n"
            "9,500원\n"
            "05/20 13:10\n"
            "다이소강남점"
        )
        res = parse_card_sms(sms, sender="1644-4000", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "NH농협카드")
        self.assertEqual(res["card_last4"], "3344")
        self.assertEqual(res["amount"], 9500)
        self.assertEqual(res["merchant"], "다이소강남점")
        self.assertEqual(res["category"], "쇼핑/생활")

    def test_13_bc_card(self) -> None:
        sms = (
            "[Web발신]\n"
            "BC(9012)승인 홍*동\n"
            "65,000원 일시불\n"
            "05/19 20:10\n"
            "GS칼텍스 서초주유소\n"
            "누적 380,000원"
        )
        res = parse_card_sms(sms, sender="1588-4000", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "BC카드")
        self.assertEqual(res["card_last4"], "9012")
        self.assertEqual(res["amount"], 65000)
        self.assertEqual(res["merchant"], "GS칼텍스 서초주유소")
        self.assertEqual(res["category"], "교통/차량")

    def test_14_kakaobank(self) -> None:
        sms = (
            "[Web발신]\n"
            "카카오뱅크 체크카드 승인\n"
            "홍*동(1122)\n"
            "05/18 12:05\n"
            "12,000원\n"
            "쿠팡이츠"
        )
        res = parse_card_sms(sms, sender="1599-3333", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "카카오뱅크")
        self.assertEqual(res["card_last4"], "1122")
        self.assertEqual(res["amount"], 12000)
        self.assertEqual(res["merchant"], "쿠팡이츠")
        self.assertEqual(res["category"], "식비")

    def test_15_tossbank(self) -> None:
        sms = (
            "[Web발신]\n"
            "[토스뱅크] 19,800원 결제완료\n"
            "05/18 15:10 네이버페이"
        )
        res = parse_card_sms(sms, sender="1661-7654", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "토스뱅크")
        self.assertEqual(res["amount"], 19800)
        self.assertEqual(res["merchant"], "네이버페이")
        self.assertEqual(res["category"], "쇼핑/생활")

    def test_16_ibk_bank(self) -> None:
        sms = (
            "[Web발신]\n"
            "IBK기업은행(5566)승인 홍*동\n"
            "42,000원 일시불\n"
            "05/17 17:30\n"
            "이마트 역삼점\n"
            "누적 270,000원"
        )
        res = parse_card_sms(sms, sender="1566-2566", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "IBK기업은행")
        self.assertEqual(res["card_last4"], "5566")
        self.assertEqual(res["amount"], 42000)
        self.assertEqual(res["merchant"], "이마트 역삼점")
        self.assertEqual(res["category"], "식비")

    def test_17_citi_card(self) -> None:
        sms = (
            "[Web발신]\n"
            "씨티카드승인 홍*동(6677)\n"
            "88,000원 일시불\n"
            "05/16 19:45\n"
            "아웃백스테이크하우스\n"
            "누적 512,000원"
        )
        res = parse_card_sms(sms, sender="1566-1000", received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "씨티카드")
        self.assertEqual(res["card_last4"], "6677")
        self.assertEqual(res["amount"], 88000)
        self.assertEqual(res["merchant"], "아웃백스테이크하우스")
        self.assertEqual(res["category"], "식비")

    def test_18_generic_fallback_minor_issuer(self) -> None:
        sms = "[Web발신]\n수협체크승인 홍*동 05/15 10:05 6,300원 세븐일레븐"
        res = parse_card_sms(sms, received_at=self.REF_TIME)
        self._assert_contract(res)
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "기타카드")
        self.assertEqual(res["amount"], 6300)
        self.assertEqual(res["merchant"], "세븐일레븐")
        self.assertEqual(res["category"], "식비")


class TestSpecialCasesAndEdgeCases(unittest.TestCase):
    def test_19_sender_inference_without_issuer_in_body(self) -> None:
        sms = "[Web발신]\n승인 홍*동(1234) 05/19 12:00 11,000원 일시불 버거킹"
        res = parse_card_sms(sms, sender="1544-7200", received_at="2026-05-20T12:00:00")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "신한카드")
        self.assertEqual(res["card_last4"], "1234")
        self.assertEqual(res["merchant"], "버거킹")
        self.assertEqual(res["category"], "식비")

    def test_20_sender_inference_with_country_code(self) -> None:
        sms = "승인 05/19 08:30 4,800원 메가커피"
        res = parse_card_sms(sms, sender="+82-1588-8700", received_at="2026-05-20T12:00:00")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "삼성카드")
        self.assertEqual(res["merchant"], "메가커피")
        self.assertEqual(res["category"], "식비")

    def test_21_cancel_keyword_approval_cancel(self) -> None:
        sms = (
            "[Web발신]\n"
            "현대카드 승인취소\n"
            "홍*동\n"
            "28,500원 일시불\n"
            "05/15 12:15 교촌치킨 역삼점"
        )
        res = parse_card_sms(sms, received_at="2026-05-20T12:00:00")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["tx_type"], "cancel")
        self.assertEqual(res["raw_amount"], 28500)
        self.assertEqual(res["amount"], -28500)
        self.assertEqual(res["merchant"], "교촌치킨 역삼점")

    def test_22_cancel_keyword_short_and_negative_amount(self) -> None:
        sms = "[Web발신]\n신한카드취소 홍*동(1234) 05/15 14:30 -12,000원 스타벅스"
        res = parse_card_sms(sms, received_at="2026-05-20T12:00:00")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["tx_type"], "cancel")
        self.assertEqual(res["raw_amount"], 12000)
        self.assertEqual(res["amount"], -12000)
        self.assertEqual(res["merchant"], "스타벅스")

    def test_23_cancel_detected_by_negative_amount_alone(self) -> None:
        sms = "[Web발신]\n삼성카드(4455) 홍*동 05/15 15:00 -33,000원 요기요"
        res = parse_card_sms(sms, received_at="2026-05-20T12:00:00")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["tx_type"], "cancel")
        self.assertEqual(res["raw_amount"], 33000)
        self.assertEqual(res["amount"], -33000)

    def test_24_rejected_transaction_not_counted(self) -> None:
        for sms in (
            "[Web발신]\n신한카드 승인거절(한도초과) 홍*동 150,000원 쿠팡",
            "[Web발신]\n카카오뱅크 체크카드 결제거절 잔액부족 15,000원 GS25",
            "[Web발신]\n현대카드 승인실패 50,000원 스타벅스",
        ):
            res = parse_card_sms(sms)
            self.assertFalse(res["parsed"], f"Should reject: {sms}")
            self.assertIsNotNone(res["error"])

    def test_25_year_boundary_dec_received_in_jan(self) -> None:
        sms = "[Web발신]\n신한카드승인 홍*동(1234) 12/31 23:58 25,000원 일시불 스타벅스"
        res = parse_card_sms(sms, received_at="2026-01-01T00:05:00")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["tx_datetime"], "2025-12-31T23:58:00")

    def test_26_year_boundary_jan_received_in_dec_clock_skew(self) -> None:
        sms = "[Web발신]\n신한카드승인 홍*동(1234) 01/01 00:02 9,000원 일시불 GS25"
        res = parse_card_sms(sms, received_at="2025-12-31T23:59:30")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["tx_datetime"], "2026-01-01T00:02:00")

    def test_27_explicit_full_date_formats(self) -> None:
        sms1 = "[Web발신]\n삼성카드승인 2025/11/03 09:40 14,000원 이디야커피"
        res1 = parse_card_sms(sms1, received_at="2026-05-20T12:00:00")
        self.assertEqual(res1["tx_datetime"], "2025-11-03T09:40:00")

        sms2 = "[Web발신]\n현대카드 승인 2026.04.09 21:05:33 55,000원 야놀자"
        res2 = parse_card_sms(sms2, received_at="2026-05-20T12:00:00")
        self.assertEqual(res2["tx_datetime"], "2026-04-09T21:05:33")
        self.assertEqual(res2["category"], "여가/여행")

    def test_28_dot_md_date_format(self) -> None:
        sms = "[Web발신]\nKB국민카드승인 05.08 16:45 19,000원 메가박스"
        res = parse_card_sms(sms, received_at="2026-05-20T12:00:00")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["tx_datetime"], "2026-05-08T16:45:00")
        self.assertEqual(res["category"], "여가/여행")

    def test_29_installment_variants(self) -> None:
        cases = [
            ("신한카드승인 05/10 12:00 300,000원 6개월 하이마트", 6),
            ("현대카드승인 05/10 12:00 600,000원 12개월할부 애플스토어", 12),
            ("삼성카드승인 05/10 12:00 240,000원 무이자 4개월 지마켓", 4),
            ("우리카드승인 05/10 12:00 180,000원 할부3개월 11번가", 3),
            ("롯데카드승인 05/10 12:00 15,000원 일시불 김밥천국", 0),
        ]
        for sms, expected_months in cases:
            res = parse_card_sms(sms, received_at="2026-05-20T12:00:00")
            self.assertTrue(res["parsed"])
            self.assertEqual(res["installment_months"], expected_months, sms)

    def test_30_accumulated_and_balance_not_confused_with_amount(self) -> None:
        sms = (
            "[Web발신]\n"
            "신한체크(1234)승인 홍*동\n"
            "누적 1,520,000원\n"
            "8,500원\n"
            "05/15 11:20 세븐일레븐\n"
            "잔액 420,000원"
        )
        res = parse_card_sms(sms, received_at="2026-05-20T12:00:00")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["amount"], 8500)
        self.assertEqual(res["raw_amount"], 8500)
        self.assertEqual(res["accumulated_amount"], 1520000)
        self.assertEqual(res["merchant"], "세븐일레븐")

    def test_31_overseas_usd_and_korean_dollar(self) -> None:
        sms_usd = (
            "[Web발신]\n"
            "신한카드해외승인 홍*동(1234) 05/12 22:10\n"
            "USD 12.50\n"
            "NETFLIX.COM"
        )
        res1 = parse_card_sms(sms_usd, received_at="2026-05-20T12:00:00")
        self.assertTrue(res1["parsed"])
        self.assertEqual(res1["currency"], "USD")
        self.assertGreater(res1["amount"], 10000)
        self.assertEqual(res1["merchant"], "NETFLIX.COM")
        self.assertEqual(res1["category"], "구독")

        sms_ko = "[Web발신]\n현대카드 해외승인 05/12 23:00 12.50달러 SPOTIFY"
        res2 = parse_card_sms(sms_ko, received_at="2026-05-20T12:00:00")
        self.assertTrue(res2["parsed"])
        self.assertEqual(res2["currency"], "USD")
        self.assertEqual(res2["amount"], res1["amount"])
        self.assertEqual(res2["category"], "구독")

    def test_32_overseas_jpy_and_dual_krw(self) -> None:
        sms_jpy = "[Web발신]\n삼성카드 해외승인 05/13 18:00 JPY 1,500 STARBUCKS TOKYO"
        res1 = parse_card_sms(sms_jpy, received_at="2026-05-20T12:00:00")
        self.assertTrue(res1["parsed"])
        self.assertEqual(res1["currency"], "JPY")
        self.assertGreater(res1["amount"], 10000)
        self.assertEqual(res1["category"], "식비")

        sms_dual = "[Web발신]\nKB국민카드 해외승인 05/13 18:30 USD 12.50 (17,250원) APPLE.COM/BILL"
        res2 = parse_card_sms(sms_dual, received_at="2026-05-20T12:00:00")
        self.assertTrue(res2["parsed"])
        self.assertEqual(res2["currency"], "USD")
        self.assertEqual(res2["amount"], 17250)
        self.assertEqual(res2["category"], "구독")

    def test_33_merchant_with_issuer_name_does_not_corrupt_company_or_merchant(self) -> None:
        cases = [
            (
                "[Web발신]\nKB국민카드승인 홍*동 05/14 15:00 95,000원 일시불 현대백화점 판교점",
                "KB국민카드",
                "현대백화점 판교점",
                "쇼핑/생활",
            ),
            (
                "[Web발신]\n신한카드승인 홍*동(1234) 05/14 19:00 30,000원 일시불 롯데시네마 월드타워",
                "신한카드",
                "롯데시네마 월드타워",
                "여가/여행",
            ),
            (
                "[Web발신]\nNH농협카드승인 홍*동 05/14 11:00 41,000원 일시불 하나로마트 양재점",
                "NH농협카드",
                "하나로마트 양재점",
                "식비",
            ),
            (
                "[Web발신]\n우리카드승인 홍*동 05/14 21:00 38,000원 일시불 포차 1943 강남점",
                "우리카드",
                "포차 1943 강남점",
                "식비",
            ),
        ]
        for sms, exp_card, exp_merchant, exp_cat in cases:
            res = parse_card_sms(sms, received_at="2026-05-20T12:00:00")
            self.assertTrue(res["parsed"], sms)
            self.assertEqual(res["card_company"], exp_card, sms)
            self.assertEqual(res["merchant"], exp_merchant, sms)
            self.assertEqual(res["category"], exp_cat, sms)

    def test_34_dedup_hash_exact_specification_and_consistency(self) -> None:
        sms_a = (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 05/12 14:23\n"
            "15,800원 일시불\n"
            "스타벅스코리아\n"
            "누적 342,500원"
        )
        sms_b = "신한카드승인 05/12 14:23 15,800원 스타벅스코리아"
        res_a = parse_card_sms(sms_a, received_at="2026-05-20T12:00:00")
        res_b = parse_card_sms(sms_b, received_at="2026-05-20T12:00:00")

        self.assertEqual(res_a["dedup_hash"], res_b["dedup_hash"])

        expected_payload = "신한카드|15800|approval|스타벅스코리아|2026-05-12T14:23"
        expected_hash = hashlib.sha256(expected_payload.encode("utf-8")).hexdigest()
        self.assertEqual(res_a["dedup_hash"], expected_hash)

        # Cancel of the same amount/merchant/minute must have a different hash.
        sms_cancel = "신한카드취소 05/12 14:23 15,800원 스타벅스코리아"
        res_cancel = parse_card_sms(sms_cancel, received_at="2026-05-20T12:00:00")
        self.assertNotEqual(res_a["dedup_hash"], res_cancel["dedup_hash"])

    def test_35_non_card_spam_auth_statement_bank_transfer_return_false(self) -> None:
        non_card_messages = [
            "",
            "   \n\t  ",
            "오늘 저녁에 뭐 먹을까?",
            "[Web발신] 신한카드 본인확인 인증번호 [482910]을 입력해주세요.",
            "[Web발신] (광고) 삼성카드 50,000원 캐시백 이벤트! 무료수신거부 080-123-4567",
            "[Web발신] 현대카드 5월 결제예정금액 1,250,000원 결제일 05/25",
            "[Web발신] 카카오뱅크 입금 500,000원 홍길동 잔액 1,234,567원",
            "[Web발신] IBK기업은행 출금 100,000원 홍길동 잔액 200,000원",
            "[Web발신] 국민은행 계좌이체 300,000원 완료",
            "[Web발신] 롯데카드 카드발급 배송안내 문자를 확인해주세요.",
        ]
        for msg in non_card_messages:
            res = parse_card_sms(msg)
            self.assertFalse(res["parsed"], f"Expected parsed=False for: {msg!r}")
            self.assertEqual(res["dedup_hash"], "")
            self.assertIsNotNone(res["error"])

    def test_36_crlf_and_explicit_merchant_label(self) -> None:
        sms = (
            "[Web발신]\r\n"
            "하나카드 승인\r\n"
            "금액: 22,000원 일시불\r\n"
            "일시: 05/19 18:10\r\n"
            "가맹점: 연세치과의원\r\n"
        )
        res = parse_card_sms(sms, received_at="2026-05-20T12:00:00")
        self.assertTrue(res["parsed"])
        self.assertEqual(res["card_company"], "하나카드")
        self.assertEqual(res["amount"], 22000)
        self.assertEqual(res["merchant"], "연세치과의원")
        self.assertEqual(res["category"], "의료/건강")


class TestCategoryClassificationAndSamples(unittest.TestCase):
    def test_37_all_ten_categories_and_disambiguation(self) -> None:
        cases = [
            ("배달의민족", "식비"),
            ("쿠팡이츠", "식비"),
            ("요기요", "식비"),
            ("롯데리아 강남점", "식비"),
            ("스타벅스 역삼점", "식비"),
            ("투썸플레이스", "식비"),
            ("메가커피", "식비"),
            ("이디야커피", "식비"),
            ("GS25 강남점", "식비"),
            ("CU 서초점", "식비"),
            ("세븐일레븐", "식비"),
            ("이마트 성수점", "식비"),
            ("홈플러스", "식비"),
            ("SK텔레콤", "주거/통신"),
            ("아파트관리비", "주거/통신"),
            ("쿠쿠홈시스", "주거/통신"),
            ("LG전자 렌탈", "주거/통신"),
            ("넷플릭스", "구독"),
            ("유튜브 프리미엄", "구독"),
            ("스포티파이", "구독"),
            ("APPLE.COM/BILL", "구독"),
            ("카카오T 택시", "교통/차량"),
            ("티머니 후불교통", "교통/차량"),
            ("코레일 KTX", "교통/차량"),
            ("GS칼텍스 주유소", "교통/차량"),
            ("SK에너지 직영점", "교통/차량"),
            ("올리브영", "쇼핑/생활"),
            ("쿠팡(주)", "쇼핑/생활"),
            ("네이버페이", "쇼핑/생활"),
            ("무신사", "쇼핑/생활"),
            ("지마켓", "쇼핑/생활"),
            ("11번가", "쇼핑/생활"),
            ("애플스토어 가로수길", "쇼핑/생활"),
            ("다이소", "쇼핑/생활"),
            ("서울아산병원", "의료/건강"),
            ("온누리약국", "의료/건강"),
            ("바른치과의원", "의료/건강"),
            ("CGV용산", "여가/여행"),
            ("롯데시네마", "여가/여행"),
            ("네이버웹툰", "여가/여행"),
            ("야놀자", "여가/여행"),
            ("여기어때", "여가/여행"),
            ("대한항공", "여가/여행"),
            ("한화손해보험", "보험/금융"),
            ("(주)교원라이프", "보험/금융"),
            ("선물하기_카카오페이", "경조사/선물"),
            ("꽃물상", "경조사/선물"),
            ("SECURITY CONSULTING", "기타"),  # Must NOT false-match 'CU'
            ("미확인 가맹점", "기타"),
            ("", "기타"),
        ]
        for merchant, expected in cases:
            self.assertEqual(
                classify_category(merchant),
                expected,
                f"merchant={merchant!r} expected={expected!r}",
            )

    def test_38_sample_sms_list_completeness_and_parsing(self) -> None:
        self.assertGreaterEqual(len(SAMPLE_SMS_LIST), 12)
        seen_companies = set()
        has_installment = False
        has_cancel = False

        for sample in SAMPLE_SMS_LIST:
            self.assertEqual(
                set(sample.keys()), {"label", "card_company", "sender", "text"}
            )
            res = parse_card_sms(
                sample["text"],
                sender=sample["sender"],
                received_at="2026-12-30T12:00:00",
            )
            self.assertTrue(res["parsed"], f"Sample failed to parse: {sample['label']}")
            self.assertEqual(
                res["card_company"],
                sample["card_company"],
                f"Sample company mismatch: {sample['label']}",
            )
            self.assertNotEqual(res["merchant"], "미확인 가맹점", sample["label"])
            self.assertGreater(res["raw_amount"], 0, sample["label"])
            seen_companies.add(res["card_company"])
            if res["installment_months"] > 0:
                has_installment = True
            if res["tx_type"] == "cancel":
                has_cancel = True

        self.assertGreaterEqual(len(seen_companies), 10)
        self.assertTrue(has_installment, "SAMPLE_SMS_LIST must include an installment example")
        self.assertTrue(has_cancel, "SAMPLE_SMS_LIST must include a cancellation example")


class TestYearEndTaxDeductionParsing(unittest.TestCase):
    REF_TIME = "2026-12-28T18:00:00"

    def test_39_detect_payment_method_helper(self) -> None:
        # Cash receipt
        self.assertEqual(detect_payment_method("[국세청] 현금영수증 승인 15,000원"), "cash_receipt")
        self.assertEqual(detect_payment_method("현금 영수증 발행 22,000원 광장시장"), "cash_receipt")
        # Debit / check / prepaid
        self.assertEqual(detect_payment_method("신한체크(1234)승인 8,900원 GS25", "신한카드"), "debit")
        self.assertEqual(detect_payment_method("KB국민 체크카드 승인 12,000원", "KB국민카드"), "debit")
        self.assertEqual(detect_payment_method("우리 직불카드 결제 5,000원", "우리카드"), "debit")
        self.assertEqual(detect_payment_method("선불카드 결제 3,000원", "기타카드"), "debit")
        self.assertEqual(detect_payment_method("[토스뱅크] 19,800원 결제완료 네이버페이", "토스뱅크"), "debit")
        self.assertEqual(detect_payment_method("카카오뱅크 승인 9,000원 스타벅스", "카카오뱅크"), "debit")
        # KakaoBank / TossBank explicit credit override
        self.assertEqual(
            detect_payment_method("카카오뱅크 신용카드 승인 50,000원 쿠팡", "카카오뱅크"),
            "credit",
        )
        self.assertEqual(
            detect_payment_method("토스뱅크 신용승인 30,000원 무신사", "토스뱅크"),
            "credit",
        )
        # Standard credit & false-positive guard ("체크인호텔")
        self.assertEqual(
            detect_payment_method("신한카드승인 120,000원 체크인호텔", "신한카드"),
            "credit",
        )
        self.assertEqual(detect_payment_method("삼성카드승인 45,900원 쿠팡", "삼성카드"), "credit")

    def test_40_classify_tax_special_type_transit_and_exclusions(self) -> None:
        # Eligible public transit
        for merchant in (
            "티머니 후불교통",
            "모바일티머니",
            "교통카드 충전",
            "코레일(철도)",
            "SRT 수서역",
            "KTX 승차권",
            "서울교통공사",
            "지하철 2호선",
            "고속버스 티머니",
            "경기버스",
            "공항철도",
        ):
            self.assertEqual(
                classify_tax_special_type(merchant, "교통/차량"),
                "transit",
                f"Expected transit for {merchant!r}",
            )

        # Explicitly NOT transit: taxi, gas stations, highway tolls, parking, flights, station convenience store
        for merchant in (
            "카카오T 택시",
            "카카오택시",
            "개인택시",
            "우버 택시",
            "GS칼텍스 서초주유소",
            "SK에너지 직영주유소",
            "현대오일뱅크",
            "S-OIL 주유소",
            "하이패스 통행료",
            "한국도로공사",
            "코레일 주차장",
            "코레일유통 스토리웨이",
            "대한항공",
        ):
            self.assertEqual(
                classify_tax_special_type(merchant, "교통/차량"),
                "none",
                f"Expected none (not transit) for {merchant!r}",
            )

    def test_41_classify_tax_special_type_culture_and_market(self) -> None:
        for merchant in (
            "교보문고 강남점",
            "예스24 도서",
            "YES24",
            "알라딘 중고서점",
            "영풍문고 종로점",
            "CGV용산아이파크몰",
            "롯데시네마 월드타워",
            "메가박스 코엑스",
            "인터파크티켓",
            "국립중앙박물관",
            "서울시립미술관",
            "예술의전당 공연",
            "스포애니 강남점",
            "바른필라테스",
            "강남구민수영장",
            "헬스장 회원권",
            "공공체육시설",
        ):
            self.assertEqual(
                classify_tax_special_type(merchant),
                "culture",
                f"Expected culture for {merchant!r}",
            )

        for merchant in (
            "전통시장 상회",
            "재래시장 청과",
            "광장시장 빈대떡",
            "망원시장 정육점",
            "남대문시장 갈치조림",
            "통인시장 도시락",
            "온누리상품권 가맹점",
        ):
            self.assertEqual(
                classify_tax_special_type(merchant),
                "market",
                f"Expected market for {merchant!r}",
            )

        # Pharmacy franchise 온누리약국 must NOT be misclassified as traditional market
        self.assertEqual(classify_tax_special_type("온누리약국", "의료/건강"), "none")
        # Regular merchants -> none
        for merchant in ("스타벅스코리아", "쿠팡(주)", "이마트 역삼점", "배달의민족", ""):
            self.assertEqual(classify_tax_special_type(merchant), "none")

    def test_42_parse_card_sms_end_to_end_tax_fields(self) -> None:
        # 1. Cash receipt at traditional market
        sms_cash = (
            "[Web발신]\n"
            "[국세청] 현금영수증 승인\n"
            "12/27 13:20\n"
            "22,000원\n"
            "광장시장 빈대떡"
        )
        res_cash = parse_card_sms(sms_cash, sender="126", received_at=self.REF_TIME)
        self.assertTrue(res_cash["parsed"])
        self.assertEqual(res_cash["payment_method"], "cash_receipt")
        self.assertEqual(res_cash["tax_special_type"], "market")
        self.assertEqual(res_cash["merchant"], "광장시장 빈대떡")
        self.assertEqual(res_cash["amount"], 22000)

        # 2. Check card on public transit
        sms_transit = (
            "[Web발신]\n"
            "KB국민체크(8901)승인 홍*동님\n"
            "12/28 08:25\n"
            "54,200원\n"
            "티머니 후불교통"
        )
        res_transit = parse_card_sms(sms_transit, sender="1588-1688", received_at=self.REF_TIME)
        self.assertTrue(res_transit["parsed"])
        self.assertEqual(res_transit["payment_method"], "debit")
        self.assertEqual(res_transit["tax_special_type"], "transit")
        self.assertEqual(res_transit["category"], "교통/차량")

        # 3. Credit card on culture (bookstore / cinema / gym)
        sms_culture = (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 12/26 15:40\n"
            "34,000원 일시불\n"
            "교보문고 강남점"
        )
        res_culture = parse_card_sms(sms_culture, sender="1544-7200", received_at=self.REF_TIME)
        self.assertTrue(res_culture["parsed"])
        self.assertEqual(res_culture["payment_method"], "credit")
        self.assertEqual(res_culture["tax_special_type"], "culture")

        # 4. Failed parse still includes payment_method and tax_special_type keys
        res_fail = parse_card_sms("안녕하세요 스팸문자입니다")
        self.assertFalse(res_fail["parsed"])
        self.assertEqual(set(res_fail.keys()), EXPECTED_RESULT_KEYS)
        self.assertEqual(res_fail["payment_method"], "credit")
        self.assertEqual(res_fail["tax_special_type"], "none")

    def test_43_sample_sms_list_covers_tax_methods_and_specials(self) -> None:
        methods = set()
        specials = set()
        for sample in SAMPLE_SMS_LIST:
            res = parse_card_sms(
                sample["text"],
                sender=sample["sender"],
                received_at=self.REF_TIME,
            )
            self.assertTrue(res["parsed"], sample["label"])
            methods.add(res["payment_method"])
            specials.add(res["tax_special_type"])

        self.assertTrue({"credit", "debit", "cash_receipt"}.issubset(methods))
        self.assertTrue({"transit", "culture", "market"}.issubset(specials))


class TestOcrNormalizationAndMultiSms(unittest.TestCase):
    REF_TIME = "2026-12-30T20:00:00"

    def test_44_normalize_ocr_web_sender_and_fullwidth(self) -> None:
        raw = "\ufeff［Weh발신］\u200b\n신한카드승언 홍*동（1234） 12/30 14：20\n12，500원 일시풀\n스타벅스"
        norm = normalize_ocr_text(raw)
        self.assertIn("[Web발신]", norm)
        self.assertIn("신한카드승인", norm)
        self.assertIn("(1234)", norm)
        self.assertIn("14:20", norm)
        self.assertIn("12,500원", norm)
        self.assertIn("일시불", norm)
        self.assertNotIn("\u200b", norm)
        self.assertNotIn("\ufeff", norm)

        self.assertEqual(normalize_ocr_text("[Web발선]\n내용"), "[Web발신]\n내용")
        self.assertEqual(normalize_ocr_text("(Web발신)\n내용"), "[Web발신]\n내용")
        self.assertEqual(normalize_ocr_text("Web발신\n내용"), "[Web발신]\n내용")

    def test_45_normalize_ocr_digits_in_amounts_dates_without_corrupting_words(self) -> None:
        raw = (
            "[Weh발신]\n"
            "신한카드승인 홍*동(1234) O5/12 O9:15\n"
            "l2, 500원 일시풀\n"
            "I2. 500원\n"
            "APPLE.COM/BILL NETFLIX OLD NAVY I/O"
        )
        norm = normalize_ocr_text(raw)
        self.assertIn("05/12", norm)
        self.assertIn("09:15", norm)
        self.assertIn("12,500원", norm)
        self.assertEqual(norm.count("12,500원"), 2)
        self.assertIn("APPLE.COM/BILL NETFLIX OLD NAVY I/O", norm)

    def test_46_multi_sms_web_markers_mixed_issuers_approval_cancel_installment(self) -> None:
        ocr_blob = (
            "[Web발신]\n"
            "카카오뱅크 체크카드 승인\n"
            "홍*동(1122)\n"
            "12/28 08:25\n"
            "54,200원\n"
            "티머니 후불교통\n"
            "\n"
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 12/29 09:15\n"
            "6,500원 일시불\n"
            "스타벅스코리아\n"
            "누적 342,500원\n"
            "\n"
            "[Web발신]\n"
            "삼성카드승인 홍*동\n"
            "5*6*\n"
            "12/29 19:20\n"
            "쿠팡(주)\n"
            "135,900원 3개월\n"
            "누적1,234,567원\n"
            "\n"
            "[Web발신]\n"
            "현대카드 승인취소\n"
            "홍*동\n"
            "26,500원 일시불\n"
            "12/30 12:15 교촌치킨 역삼점"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 4)

        self.assertEqual(items[0]["card_company"], "카카오뱅크")
        self.assertEqual(items[0]["payment_method"], "debit")
        self.assertEqual(items[0]["tax_special_type"], "transit")
        self.assertEqual(items[0]["amount"], 54200)

        # Must NOT inherit debit from first message's 카카오뱅크
        self.assertEqual(items[1]["card_company"], "신한카드")
        self.assertEqual(items[1]["payment_method"], "credit")
        self.assertEqual(items[1]["merchant"], "스타벅스코리아")
        self.assertEqual(items[1]["amount"], 6500)

        self.assertEqual(items[2]["card_company"], "삼성카드")
        self.assertEqual(items[2]["installment_months"], 3)
        self.assertEqual(items[2]["amount"], 135900)

        self.assertEqual(items[3]["card_company"], "현대카드")
        self.assertEqual(items[3]["tx_type"], "cancel")
        self.assertEqual(items[3]["amount"], -26500)

    def test_47_imessage_timestamp_dividers_without_web_marker(self) -> None:
        ocr_blob = (
            "어제 오후 2:15\n"
            "삼성카드승인 홍*동\n"
            "45,900원 3개월\n"
            "12/29 14:15 쿠팡(주)\n"
            "오늘 오전 9:10\n"
            "삼성카드승인 홍*동\n"
            "6,500원 일시불\n"
            "12/30 09:10 스타벅스 강남점\n"
            "2026년 12월 30일\n"
            "오후 6:40\n"
            "삼성카드승인취소 홍*동\n"
            "45,900원 일시불\n"
            "12/30 18:40 쿠팡(주)"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 3)
        self.assertEqual([it["amount"] for it in items], [45900, 6500, -45900])
        self.assertEqual([it["merchant"] for it in items], ["쿠팡(주)", "스타벅스 강남점", "쿠팡(주)"])
        self.assertEqual(items[0]["installment_months"], 3)
        self.assertEqual(items[2]["tx_type"], "cancel")

    def test_48_repeated_issuer_headers_stuck_without_blank_lines(self) -> None:
        ocr_blob = (
            "KB국민카드승인\n"
            "홍*동님\n"
            "12/28 09:15\n"
            "4,500원\n"
            "일시불\n"
            "투썸플레이스\n"
            "KB국민카드승인취소\n"
            "홍*동님\n"
            "12/28 09:20\n"
            "4,500원\n"
            "투썸플레이스\n"
            "신한카드승인 홍*동(1234) 12/29 12:30 15,000원 일시불 배달의민족\n"
            "우리(4321)승인 홍*동님 12/30 18:10 22,000원 일시불 교보문고 강남점"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 4)
        self.assertEqual(
            [(it["card_company"], it["amount"], it["merchant"]) for it in items],
            [
                ("KB국민카드", 4500, "투썸플레이스"),
                ("KB국민카드", -4500, "투썸플레이스"),
                ("신한카드", 15000, "배달의민족"),
                ("우리카드", 22000, "교보문고 강남점"),
            ],
        )

    def test_49_ocr_typos_end_to_end_in_multi_sms(self) -> None:
        ocr_blob = (
            "[Weh발신]\n"
            "신한카드승언 홍*동(1234) 12/29 O9:15\n"
            "l2, 500원 일시풀\n"
            "스타벅스 강남점\n"
            "누척 342,500원\n"
            "(Web발신)\n"
            "현대카드 승인 홍*동 12/3O 18:20 I8. 900원 일시풀 배달의민족"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["amount"], 12500)
        self.assertEqual(items[0]["accumulated_amount"], 342500)
        self.assertEqual(items[0]["tx_datetime"], "2026-12-29T09:15:00")
        self.assertEqual(items[1]["amount"], 18900)
        self.assertEqual(items[1]["tx_datetime"], "2026-12-30T18:20:00")
        self.assertEqual(items[1]["merchant"], "배달의민족")

    def test_50_card_app_usage_history_single_line_rows(self) -> None:
        ocr_blob = (
            "신한카드 이용내역\n"
            "2026년 12월\n"
            "총 이용금액 102,400원\n"
            "12/30 스타벅스 강남점 6,500원\n"
            "12.29 쿠팡 45,900원 일시불\n"
            "12/28 올리브영 역삼점 32,000원 3개월\n"
            "12/27 교보문고 강남점 -18,000원 취소"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 4)
        for it in items:
            self.assertEqual(it["card_company"], "신한카드")
        self.assertEqual(items[0]["merchant"], "스타벅스 강남점")
        self.assertEqual(items[0]["amount"], 6500)
        self.assertEqual(items[0]["tx_datetime"], "2026-12-30T00:00:00")

        self.assertEqual(items[1]["merchant"], "쿠팡")
        self.assertEqual(items[1]["amount"], 45900)
        self.assertEqual(items[1]["tx_datetime"], "2026-12-29T00:00:00")

        self.assertEqual(items[2]["merchant"], "올리브영 역삼점")
        self.assertEqual(items[2]["amount"], 32000)
        self.assertEqual(items[2]["installment_months"], 3)

        self.assertEqual(items[3]["merchant"], "교보문고 강남점")
        self.assertEqual(items[3]["amount"], -18000)
        self.assertEqual(items[3]["tx_type"], "cancel")
        self.assertEqual(items[3]["tax_special_type"], "culture")

    def test_51_card_app_usage_history_two_line_pairs(self) -> None:
        ocr_blob = (
            "삼성카드 이용내역\n"
            "스타벅스 강남점\n"
            "12/30 14:20  6,500원\n"
            "쿠팡(주)\n"
            "12/29 19:20  45,900원 3개월\n"
            "배달의민족\n"
            "12/28 20:10  22,000원 일시불"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 3)
        self.assertEqual(
            [(it["card_company"], it["merchant"], it["amount"], it["installment_months"]) for it in items],
            [
                ("삼성카드", "스타벅스 강남점", 6500, 0),
                ("삼성카드", "쿠팡(주)", 45900, 3),
                ("삼성카드", "배달의민족", 22000, 0),
            ],
        )
        self.assertEqual(items[0]["tx_datetime"], "2026-12-30T14:20:00")

    def test_52_card_app_usage_history_with_korean_date_headers_and_debit(self) -> None:
        ocr_blob = (
            "카카오뱅크 체크카드 이용내역\n"
            "12월 30일\n"
            "스타벅스 강남점\n"
            "14:20  6,500원\n"
            "GS25 역삼점\n"
            "18:45  4,200원\n"
            "12월 29일\n"
            "쿠팡(주)\n"
            "11:10  35,000원"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 3)
        for it in items:
            self.assertEqual(it["card_company"], "카카오뱅크")
            self.assertEqual(it["payment_method"], "debit")
        self.assertEqual(items[0]["tx_datetime"], "2026-12-30T14:20:00")
        self.assertEqual(items[1]["tx_datetime"], "2026-12-30T18:45:00")
        self.assertEqual(items[2]["tx_datetime"], "2026-12-29T11:10:00")
        self.assertEqual([it["amount"] for it in items], [6500, 4200, 35000])

    def test_53_headerless_usage_rows_fallback_to_etc_card(self) -> None:
        ocr_blob = (
            "12/30 스타벅스 강남점 6,500원\n"
            "12.29 쿠팡 45,900원 일시불"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["card_company"], "기타카드")
        self.assertEqual(items[0]["merchant"], "스타벅스 강남점")
        self.assertEqual(items[1]["card_company"], "기타카드")
        self.assertEqual(items[1]["merchant"], "쿠팡")

    def test_54_sender_number_in_screenshot_header_infers_issuer(self) -> None:
        ocr_blob = (
            "1544-7200 >\n"
            "오늘 오전 11:30\n"
            "[Web발신]\n"
            "승인 홍*동(1234) 12/30 11:30 12,000원 일시불 버거킹\n"
            "[Web발신]\n"
            "승인 홍*동(1234) 12/30 13:15 5,500원 일시불 이디야커피"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["card_company"], "신한카드")
        self.assertEqual(items[1]["card_company"], "신한카드")

    def test_55_dedup_identical_messages_preserving_order(self) -> None:
        sms1 = "[Web발신]\n신한카드승인 홍*동(1234) 12/30 09:15 6,500원 일시불 스타벅스"
        sms2 = "[Web발신]\n삼성카드승인 홍*동 12/30 12:30 15,000원 일시불 김밥천국"
        ocr_blob = f"{sms1}\n\n{sms2}\n\n{sms1}"
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 2)
        self.assertEqual([it["card_company"] for it in items], ["신한카드", "삼성카드"])

    def test_56_single_sms_and_overseas_decimal_date_guard(self) -> None:
        sms = "[Web발신]\n신한카드해외승인 홍*동(1234)\nUSD 12.15\nNETFLIX.COM"
        items = parse_multi_card_sms(sms, received_at="2026-05-20T12:00:00")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["currency"], "USD")
        # Must NOT misread "12.15" in "USD 12.15" as Dec 15
        self.assertEqual(items[0]["tx_datetime"], "2026-05-20T12:00:00")

    def test_57_empty_and_non_card_screenshots_return_empty_list(self) -> None:
        non_card_blobs = [
            "",
            "   \n\n  ",
            "안녕하세요 오늘 저녁 7시에 강남역에서 만나요!",
            "오늘 장볼 것\n사과 5,000원\n우유 3,000원",
            "[Web발신] 신한카드 본인확인 인증번호 [482910]을 입력해주세요.",
            "[Web발신] (광고) 삼성카드 50,000원 캐시백 이벤트! 무료수신거부 080-123-4567",
            "[Web발신] 카카오뱅크 입금 500,000원 홍길동 잔액 1,234,567원",
        ]
        for blob in non_card_blobs:
            self.assertEqual(
                parse_multi_card_sms(blob, received_at=self.REF_TIME),
                [],
                f"Expected [] for non-card blob: {blob!r}",
            )


class TestCardAppMultiLineOcrUpgrades(unittest.TestCase):
    REF_TIME = "2026-12-31T20:00:00"

    def test_58_normalize_ocr_won_typos_separators_and_ampm(self) -> None:
        raw = "스타벅스  6,500 원\n12,500윈  8,900왼\n오후 2:15 • 일시불 | 오전 9:30\n오후 12:30 · 오전 12:15"
        norm = normalize_ocr_text(raw)
        self.assertIn("6,500원", norm)
        self.assertIn("12,500원", norm)
        self.assertIn("8,900원", norm)
        self.assertIn("14:15 · 일시불 · 09:30", norm)
        self.assertIn("12:30 · 00:15", norm)

    def test_59_toss_shinhan_five_item_three_line_card_app_screenshot(self) -> None:
        ocr_blob = (
            "신한카드 이용내역\n"
            "12월 31일 (목)\n"
            "쿠팡(주)\n"
            "11:05 · 신한카드 Deep Dream · 일시불\n"
            "-45,900원\n"
            "스타벅스 강남역점\n"
            "09:15 · 신한카드 Deep Dream · 일시불\n"
            "-6,500원\n"
            "교보문고 강남점\n"
            "14:40 · 신한카드 Deep Dream · 일시불\n"
            "-24,000원\n"
            "12월 30일 수요일\n"
            "배달의민족\n"
            "19:40 · 신한카드 Deep Dream · 3개월 할부\n"
            "-28,500원\n"
            "GS25 역삼타워점\n"
            "22:10 · 신한체크 · 일시불\n"
            "-4,800원"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 5)

        self.assertEqual(
            [(it["merchant"], it["amount"], it["tx_type"], it["card_company"]) for it in items],
            [
                ("쿠팡(주)", 45900, "approval", "신한카드"),
                ("스타벅스 강남역점", 6500, "approval", "신한카드"),
                ("교보문고 강남점", 24000, "approval", "신한카드"),
                ("배달의민족", 28500, "approval", "신한카드"),
                ("GS25 역삼타워점", 4800, "approval", "신한카드"),
            ],
        )
        self.assertEqual(items[0]["tx_datetime"], "2026-12-31T11:05:00")
        self.assertEqual(items[2]["tax_special_type"], "culture")
        self.assertEqual(items[3]["tx_datetime"], "2026-12-30T19:40:00")
        self.assertEqual(items[3]["installment_months"], 3)
        self.assertEqual(items[4]["payment_method"], "debit")

    def test_60_three_line_simple_and_two_line_trailing_subtitle(self) -> None:
        ocr_blob = (
            "KB Pay 이용내역\n"
            "12월 31일 (목)\n"
            "스타벅스 강남역점\n"
            "14:23 · 일시불\n"
            "6,500원\n"
            "배달의민족            28,500원\n"
            "19:40 · 3개월 할부"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["merchant"], "스타벅스 강남역점")
        self.assertEqual(items[0]["amount"], 6500)
        self.assertEqual(items[0]["tx_datetime"], "2026-12-31T14:23:00")
        self.assertEqual(items[0]["installment_months"], 0)

        self.assertEqual(items[1]["merchant"], "배달의민족")
        self.assertEqual(items[1]["amount"], 28500)
        self.assertEqual(items[1]["tx_datetime"], "2026-12-31T19:40:00")
        self.assertEqual(items[1]["installment_months"], 3)

    def test_61_three_line_amount_before_subtitle(self) -> None:
        ocr_blob = (
            "12.31 (목)\n"
            "올리브영 강남점\n"
            "-32,000원\n"
            "15:10 · 삼성카드 · 일시불\n"
            "이마트 역삼점\n"
            "-87,500원\n"
            "18:20 · 삼성카드 · 2개월"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["card_company"], "삼성카드")
        self.assertEqual(items[0]["merchant"], "올리브영 강남점")
        self.assertEqual(items[0]["amount"], 32000)
        self.assertEqual(items[0]["tx_datetime"], "2026-12-31T15:10:00")
        self.assertEqual(items[1]["merchant"], "이마트 역삼점")
        self.assertEqual(items[1]["amount"], 87500)
        self.assertEqual(items[1]["installment_months"], 2)

    def test_62_minus_expense_vs_explicit_cancel_and_refund_in_usage_list(self) -> None:
        ocr_blob = (
            "토스뱅크 이용내역\n"
            "12월 31일 (목)\n"
            "쿠팡(주)\n"
            "10:00 · 일시불\n"
            "-45,900원\n"
            "쿠팡(주)\n"
            "10:15 · 결제취소\n"
            "-45,900원\n"
            "무신사스토어\n"
            "13:00 · 환불\n"
            "62,000원"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["tx_type"], "approval")
        self.assertEqual(items[0]["amount"], 45900)
        self.assertEqual(items[1]["tx_type"], "cancel")
        self.assertEqual(items[1]["amount"], -45900)
        self.assertEqual(items[2]["tx_type"], "cancel")
        self.assertEqual(items[2]["amount"], -62000)

    def test_63_comma_amounts_without_won_and_card_number_guard(self) -> None:
        ocr_blob = (
            "현대카드 이용내역\n"
            "12월 31일 (목)\n"
            "스타벅스 강남점  6,500\n"
            "14:20 · 일시불\n"
            "쿠팡(주)\n"
            "15:30 · 3개월\n"
            "-45,900\n"
            "이마트 역삼점\n"
            "18:00 · 일시불\n"
            "1,234,500"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 3)
        self.assertEqual([it["amount"] for it in items], [6500, 45900, 1234500])
        self.assertEqual([it["merchant"] for it in items], ["스타벅스 강남점", "쿠팡(주)", "이마트 역삼점"])
        self.assertEqual(items[1]["installment_months"], 3)

    def test_64_cropped_multi_item_screenshot_without_card_header(self) -> None:
        # Cropped mid-screen with times only (no card issuer header, no date header)
        ocr_time_only = (
            "스타벅스 강남역점\n"
            "14:23 · 일시불\n"
            "6,500원\n"
            "GS25 역삼점\n"
            "16:10 · 일시불\n"
            "4,200원\n"
            "교보문고 강남점\n"
            "18:05 · 일시불\n"
            "18,000원"
        )
        items = parse_multi_card_sms(ocr_time_only, received_at=self.REF_TIME)
        self.assertEqual(len(items), 3)
        self.assertEqual([it["card_company"] for it in items], ["기타카드", "기타카드", "기타카드"])
        self.assertEqual([it["amount"] for it in items], [6500, 4200, 18000])
        self.assertEqual(items[0]["tx_datetime"], "2026-12-31T14:23:00")
        self.assertEqual(items[2]["tax_special_type"], "culture")

        # Cropped mid-screen with NO date/time/header at all, just known merchant rows
        ocr_minimal = (
            "스타벅스 강남역점  6,500원\n"
            "GS25 역삼점  4,200원\n"
            "교보문고 강남점  18,000원"
        )
        items_min = parse_multi_card_sms(ocr_minimal, received_at=self.REF_TIME)
        self.assertEqual(len(items_min), 3)
        self.assertEqual([it["merchant"] for it in items_min], ["스타벅스 강남역점", "GS25 역삼점", "교보문고 강남점"])

    def test_65_blank_lines_between_three_line_card_app_items(self) -> None:
        ocr_blob = (
            "12월 31일 (목)\n\n"
            "쿠팡(주)\n"
            "11:05 · 신한카드 Deep Dream · 일시불\n"
            "-45,900원\n\n"
            "스타벅스 강남역점\n"
            "09:15 · 신한카드 Deep Dream · 일시불\n"
            "-6,500원"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["merchant"], "쿠팡(주)")
        self.assertEqual(items[0]["amount"], 45900)
        self.assertEqual(items[0]["tx_type"], "approval")
        self.assertEqual(items[1]["merchant"], "스타벅스 강남역점")
        self.assertEqual(items[1]["amount"], 6500)
        self.assertEqual(items[1]["tx_type"], "approval")

    def test_66_relative_and_weekday_date_headers(self) -> None:
        ocr_blob = (
            "뱅크샐러드 소비내역\n"
            "오늘\n"
            "스타벅스 강남점\n"
            "09:10 · 일시불\n"
            "-6,500원\n"
            "어제\n"
            "배달의민족\n"
            "19:30 · 일시불\n"
            "-23,000원\n"
            "2026.12.28\n"
            "코레일(철도)\n"
            "08:00 · 일시불\n"
            "-59,800원"
        )
        items = parse_multi_card_sms(ocr_blob, received_at="2026-12-31T18:00:00")
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["tx_datetime"], "2026-12-31T09:10:00")
        self.assertEqual(items[1]["tx_datetime"], "2026-12-30T19:30:00")
        self.assertEqual(items[2]["tx_datetime"], "2026-12-28T08:00:00")
        self.assertEqual(items[2]["tax_special_type"], "transit")

    def test_67_ampm_times_inside_card_app_rows(self) -> None:
        ocr_blob = (
            "카카오뱅크 체크카드 이용내역\n"
            "12월 31일 (목)\n"
            "스타벅스 역삼점\n"
            "오전 9:30 · 일시불\n"
            "-6,500원\n"
            "교촌치킨 역삼점\n"
            "오후 7:45 · 일시불\n"
            "-26,000원"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["tx_datetime"], "2026-12-31T09:30:00")
        self.assertEqual(items[1]["tx_datetime"], "2026-12-31T19:45:00")
        self.assertEqual(items[0]["payment_method"], "debit")

    def test_68_won_ocr_artifacts_and_space_before_won_in_usage_list(self) -> None:
        ocr_blob = (
            "KB국민체크 이용내역\n"
            "12.31 (목)\n"
            "티머니 후불교통\n"
            "08:25 · 일시불\n"
            "54,200 원\n"
            "김밥천국 강남점\n"
            "12:10 · 일시불\n"
            "12,500윈\n"
            "CU서초점\n"
            "17:30 · 일시불\n"
            "-4,200"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 3)
        self.assertEqual([it["amount"] for it in items], [54200, 12500, 4200])
        self.assertEqual([it["payment_method"] for it in items], ["debit", "debit", "debit"])
        self.assertEqual(items[0]["tax_special_type"], "transit")

    def test_69_mixed_sms_and_usage_rows_in_one_dump(self) -> None:
        ocr_blob = (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 12/30 09:15\n"
            "6,500원 일시불\n"
            "스타벅스코리아\n"
            "\n"
            "12월 31일 (목)\n"
            "쿠팡(주)\n"
            "11:05 · 삼성카드 · 3개월\n"
            "-45,900원\n"
            "올리브영 강남점\n"
            "15:20 · 삼성카드 · 일시불\n"
            "-21,000원"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["card_company"], "신한카드")
        self.assertEqual(items[0]["amount"], 6500)
        self.assertEqual(items[1]["card_company"], "삼성카드")
        self.assertEqual(items[1]["amount"], 45900)
        self.assertEqual(items[1]["installment_months"], 3)
        self.assertEqual(items[2]["card_company"], "삼성카드")
        self.assertEqual(items[2]["amount"], 21000)

    def test_70_four_line_card_app_row(self) -> None:
        ocr_blob = (
            "12/30 14:20\n"
            "스타벅스 강남점\n"
            "신한카드 · 일시불\n"
            "6,500원\n"
            "12/30 19:10\n"
            "배달의민족\n"
            "현대카드 · 일시불\n"
            "24,000원"
        )
        items = parse_multi_card_sms(ocr_blob, received_at=self.REF_TIME)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["card_company"], "신한카드")
        self.assertEqual(items[0]["merchant"], "스타벅스 강남점")
        self.assertEqual(items[0]["tx_datetime"], "2026-12-30T14:20:00")
        self.assertEqual(items[1]["card_company"], "현대카드")
        self.assertEqual(items[1]["merchant"], "배달의민족")
        self.assertEqual(items[1]["tx_datetime"], "2026-12-30T19:10:00")


class TestConsensusCategoryClassification(unittest.TestCase):
    def test_71_categories_list_matches_modern_ten_category_taxonomy(self) -> None:
        self.assertEqual(
            CATEGORIES,
            [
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
            ],
        )
        self.assertEqual(len(CATEGORIES), 10)

    def test_72_consensus_merchants_across_all_ten_categories(self) -> None:
        cases = [
            # 식비 (장보기/외식/배달/카페/병원내 식음료/역사내 편의점)
            ("(주)이마트 연수점", "식비"),
            ("GS THE FRESH 송도센트럴시티점", "식비"),
            ("코레일유통 스토리웨이", "식비"),
            ("파리바게트(길병원점)", "식비"),
            ("(주)써브웨이인천길병원점", "식비"),
            ("(주)케이에프씨코리아 KFC에버랜드", "식비"),
            ("주식회사이학", "식비"),
            ("이학갈비 송도점", "식비"),
            ("주식회사 쉐도우컴퍼니", "식비"),
            ("죠죠", "식비"),
            ("(주)세교푸드시스템", "식비"),
            ("(주)에스씨케이 컴퍼니", "식비"),
            # 주거/통신
            ("아파트관리비", "주거/통신"),
            ("도시가스", "주거/통신"),
            ("한국전력", "주거/통신"),
            ("수도요금", "주거/통신"),
            ("SK텔레콤", "주거/통신"),
            ("LG유플러스", "주거/통신"),
            ("쿠쿠홈시스", "주거/통신"),
            ("LG전자 렌탈", "주거/통신"),
            ("LG전자 구독료", "주거/통신"),
            ("(주)지오바스", "주거/통신"),
            # 구독
            ("넷플릭스", "구독"),
            ("GOOGLE *YouTubePremium", "구독"),
            ("Disney Plus", "구독"),
            ("티빙", "구독"),
            ("웨이브", "구독"),
            ("왓챠", "구독"),
            ("스포티파이", "구독"),
            ("멜론", "구독"),
            ("쿠팡와우", "구독"),
            ("네이버플러스", "구독"),
            ("스마일클럽", "구독"),
            ("GamsGo", "구독"),
            ("OpenAI ChatGPT", "구독"),
            ("Claude Anthropic", "구독"),
            ("Adobe Premiere Pro", "구독"),
            ("Apple", "구독"),
            ("ORACLE", "구독"),
            # 교통/차량
            ("티머니 후불교통", "교통/차량"),
            ("02월지하철4건", "교통/차량"),
            ("코레일(철도)", "교통/차량"),
            ("Grab* A-7GAUK5NWWFRX", "교통/차량"),
            ("서서울선학현대", "교통/차량"),
            ("(주)소노인터내셔널 내린천(양양방향)주유소", "교통/차량"),
            ("인천국제공항공사", "교통/차량"),
            ("세외수입", "교통/차량"),
            ("강릉시청", "교통/차량"),
            ("공공서비스_모빌", "교통/차량"),
            ("플레이스월드", "교통/차량"),
            ("해명산업", "교통/차량"),
            ("소인카", "교통/차량"),
            ("오토오아시스", "교통/차량"),
            ("스피드메이트", "교통/차량"),
            # 쇼핑/생활
            ("(주)아성다이소", "쇼핑/생활"),
            ("CJ올리브영 라페스타점", "쇼핑/생활"),
            ("우정사업본부", "쇼핑/생활"),
            ("(주)남영판지", "쇼핑/생활"),
            ("G마켓", "쇼핑/생활"),
            ("스마일페이_G마켓", "쇼핑/생활"),
            ("GSSHOP", "쇼핑/생활"),
            ("GS SHOP", "쇼핑/생활"),
            ("11번가-SK pay", "쇼핑/생활"),
            ("십일번가 주식회사", "쇼핑/생활"),
            ("(주)공영홈쇼핑", "쇼핑/생활"),
            ("(주)롯데홈쇼핑", "쇼핑/생활"),
            ("(주)우리홈쇼핑", "쇼핑/생활"),
            ("현대홈쇼핑", "쇼핑/생활"),
            ("CJ온스타일", "쇼핑/생활"),
            ("쇼핑엔티(홈쇼핑)_NICE", "쇼핑/생활"),
            ("롯데쇼핑(주)", "쇼핑/생활"),
            ("서부티엔디", "쇼핑/생활"),
            ("인터넷상거래_3", "쇼핑/생활"),
            ("카카오_카카오페이", "쇼핑/생활"),
            ("윈썸", "쇼핑/생활"),
            ("비알케이컴퍼니", "쇼핑/생활"),
            ("솔드아웃", "쇼핑/생활"),
            ("강아지왈츠", "쇼핑/생활"),
            ("이케아", "쇼핑/생활"),
            ("한샘", "쇼핑/생활"),
            ("오늘의집", "쇼핑/생활"),
            ("버킷플레이스", "쇼핑/생활"),
            ("모던하우스", "쇼핑/생활"),
            ("엠에이치앤코", "쇼핑/생활"),
            ("앙츠", "쇼핑/생활"),
            ("삼성전자서비스", "쇼핑/생활"),
            ("(주)엠포피", "쇼핑/생활"),
            ("쿠쿠 연수점", "쇼핑/생활"),
            ("기프트펫", "쇼핑/생활"),
            ("주식회사 펫츠플레이트", "쇼핑/생활"),
            ("건강한 펫", "쇼핑/생활"),
            ("주식회사펫월드", "쇼핑/생활"),
            ("펫글로비즈", "쇼핑/생활"),
            ("(주) 니즈더펫", "쇼핑/생활"),
            ("주식회사 오앤권", "쇼핑/생활"),
            ("(주)디팡", "쇼핑/생활"),
            ("브릿지앤컴퍼니", "쇼핑/생활"),
            ("빛돌커뮤니케이션", "쇼핑/생활"),
            ("(주)에이비씨마트코리아", "쇼핑/생활"),
            # 의료/건강
            ("(의료)길의료재단", "의료/건강"),
            ("서울아산병원", "의료/건강"),
            ("온누리약국", "의료/건강"),
            ("스포애니 강남점", "의료/건강"),
            ("행복동물병원", "의료/건강"),
            # 여가/여행
            ("CGV 송도타임스페이스", "여가/여행"),
            ("씨제이올리브네트웍스", "여가/여행"),
            ("(주)교보문고", "여가/여행"),
            ("조원관광진흥(주)", "여가/여행"),
            ("한국민속촌", "여가/여행"),
            ("캘리클럽", "여가/여행"),
            ("VIETJET WEBSITE", "여가/여행"),
            ("PARATA AIR", "여가/여행"),
            ("엘케이매니지먼트", "여가/여행"),
            ("외교부", "여가/여행"),
            ("이니시스_취급수수료", "여가/여행"),
            # 보험/금융
            ("(주)케이비손해보험", "보험/금융"),
            ("한화손해보험(주)", "보험/금융"),
            ("악사손해보험(주)(AXA GENERAL INSURANCE CO, . LTD)", "보험/금융"),
            ("(주)교원라이프", "보험/금융"),
            ("(주)대명스테이션", "보험/금융"),
            ("01월카드사용알림서비스이용료", "보험/금융"),
            # 경조사/선물
            ("선물하기_카카오페이", "경조사/선물"),
            ("카카오(상품권)_다날", "경조사/선물"),
            ("꽃물상", "경조사/선물"),
            ("꽃과당", "경조사/선물"),
            ("베네치아스튜디오", "경조사/선물"),
            ("법원행정처", "경조사/선물"),
            ("(주)엘지씨엔에스_대법원전", "경조사/선물"),
            ("공공기관_Fiserv", "경조사/선물"),
            ("공공기관_KPN", "경조사/선물"),
            # 기타 (generic PG/VAN/kiosk/temp hold)
            ("NICE결제대행", "기타"),
            ("KCP-결제", "기타"),
            ("KCP결제", "기타"),
            ("kcp.co.kr", "기타"),
            ("(PG)이니시스", "기타"),
            ("이니시스", "기타"),
            ("이니시스_ARS", "기타"),
            ("결제대행KSNET", "기타"),
            ("결제대행_KSNET", "기타"),
            ("(주)다우데이타", "기타"),
            ("페이레터5", "기타"),
            ("키오스크_1", "기타"),
            ("KIOSK_나이스_3", "기타"),
            ("GOOGLE *TEMPORARY HOLD", "기타"),
            ("카카오페이", "기타"),
            ("대표인증_3", "기타"),
            ("인피니소프트_중소3", "기타"),
            ("섹타나인_코페이_비인증_일반", "기타"),
            ("현장결제(PG)_1", "기타"),
        ]
        for merchant, expected in cases:
            self.assertEqual(
                classify_category(merchant),
                expected,
                f"Taxonomy mismatch for {merchant!r}: expected {expected!r}",
            )

    def test_73_amount_rules_auto_insurance_and_coupang_wow(self) -> None:
        # 1. Annual auto insurance (>= 500,000) -> 교통/차량; monthly (< 500,000) or None -> 보험/금융
        for merchant in (
            "현대해상화재보험(주)",
            "AXA손해보험",
            "메리츠화재해상보험_APP",
        ):
            self.assertEqual(classify_category(merchant, 1_270_000), "교통/차량")
            self.assertEqual(classify_category(merchant, -500_000), "교통/차량")
            self.assertEqual(classify_category(merchant, 15_780), "보험/금융")
            self.assertEqual(classify_category(merchant, 499_999), "보험/금융")
            self.assertEqual(classify_category(merchant), "보험/금융")

        # 2. Coupang(쿠페이) Wow membership (4,990 / 7,890) -> 구독; other amounts -> 쇼핑/생활
        self.assertEqual(classify_category("쿠팡(쿠페이)", 4990), "구독")
        self.assertEqual(classify_category("쿠팡(쿠페이)", 7890), "구독")
        self.assertEqual(classify_category("쿠팡(쿠페이)", -7890), "구독")
        self.assertEqual(classify_category("쿠팡(쿠페이)", 45900), "쇼핑/생활")
        self.assertEqual(classify_category("쿠팡(쿠페이)"), "쇼핑/생활")

    def test_74_parse_card_sms_passes_amount_into_classify_category(self) -> None:
        sms_auto_ins = (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 11/12 10:15\n"
            "1,224,040원 일시불\n"
            "AXA손해보험"
        )
        res_auto = parse_card_sms(sms_auto_ins, received_at="2026-11-12T12:00:00")
        self.assertTrue(res_auto["parsed"])
        self.assertEqual(res_auto["category"], "교통/차량")

        sms_monthly_ins = (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 11/15 10:15\n"
            "15,780원 일시불\n"
            "AXA손해보험"
        )
        res_monthly = parse_card_sms(sms_monthly_ins, received_at="2026-11-15T12:00:00")
        self.assertTrue(res_monthly["parsed"])
        self.assertEqual(res_monthly["category"], "보험/금융")

        sms_wow = (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 12/19 08:00\n"
            "7,890원 일시불\n"
            "쿠팡(쿠페이)"
        )
        res_wow = parse_card_sms(sms_wow, received_at="2026-12-19T12:00:00")
        self.assertTrue(res_wow["parsed"])
        self.assertEqual(res_wow["category"], "구독")

        sms_coupang_shop = (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 12/19 14:00\n"
            "34,500원 일시불\n"
            "쿠팡(쿠페이)"
        )
        res_shop = parse_card_sms(sms_coupang_shop, received_at="2026-12-19T15:00:00")
        self.assertTrue(res_shop["parsed"])
        self.assertEqual(res_shop["category"], "쇼핑/생활")


class TestIncheonEeumSupport(unittest.TestCase):
    REF_TIME = "2026-12-28T20:00:00"

    def test_75_incheon_eeum_in_card_companies_and_debit_detection(self) -> None:
        self.assertIn("인천e음", CARD_COMPANIES)
        self.assertEqual(CARD_COMPANIES[-2], "인천e음")
        self.assertEqual(CARD_COMPANIES[-1], "기타카드")

        for alias in (
            "인천e음",
            "인천이음",
            "인천e음카드",
            "인천이음카드",
            "이음카드",
            "코나카드",
            "코나아이",
            "e음카드",
        ):
            sms = f"[Web발신]\n{alias} 결제완료 12/28 12:30 15,000원 김밥천국 송도점"
            res = parse_card_sms(sms, received_at=self.REF_TIME)
            self.assertTrue(res["parsed"], f"Failed for alias {alias!r}")
            self.assertEqual(res["card_company"], "인천e음", alias)
            self.assertEqual(res["payment_method"], "debit", alias)
            self.assertEqual(res["merchant"], "김밥천국 송도점", alias)
            self.assertEqual(res["amount"], 15000, alias)

        self.assertEqual(detect_payment_method("인천e음 결제 10,000원"), "debit")
        self.assertEqual(detect_payment_method("결제 10,000원", "인천e음"), "debit")
        self.assertEqual(detect_payment_method("인천e음 신용카드 승인 10,000원", "인천e음"), "credit")

    def test_76_incheon_eeum_skips_topup_and_reward_only_messages(self) -> None:
        non_spending_msgs = [
            "[Web발신]\n인천e음 충전완료 200,000원 잔액 250,000원",
            "[Web발신]\n인천e음 계좌 자동충전 +200,000원",
            "[Web발신]\n인천이음 계좌충전 100,000원",
            "[Web발신]\n코나카드 잔액충전 50,000원",
            "[Web발신]\n인천e음 캐시백 적립 1,200원",
            "[Web발신]\n인천e음 캐시백 지급 5,000원",
            "[Web발신]\n인천e음 인센티브 지급 10,000원",
        ]
        for msg in non_spending_msgs:
            res = parse_card_sms(msg, received_at=self.REF_TIME)
            self.assertFalse(res["parsed"], f"Should skip non-spending msg: {msg!r}")

    def test_77_incheon_eeum_cashback_earned_vs_used_and_prepaid_amount(self) -> None:
        # 1. Earned cashback ignored (do NOT subtract)
        sms_earned = (
            "[Web발신]\n"
            "인천e음 결제완료 12/28 09:15\n"
            "파리바게뜨 송도점\n"
            "12,000원\n"
            "캐시백 1,200원 적립"
        )
        res_earned = parse_card_sms(sms_earned, received_at=self.REF_TIME)
        self.assertTrue(res_earned["parsed"])
        self.assertEqual(res_earned["card_company"], "인천e음")
        self.assertEqual(res_earned["payment_method"], "debit")
        self.assertEqual(res_earned["amount"], 12000)
        self.assertEqual(res_earned["raw_amount"], 12000)
        self.assertEqual(res_earned["memo"], "")

        # 2. Cashback used deducted from total (25,000 - 2,500 = 22,500)
        sms_used = (
            "[Web발신]\n"
            "인천e음 결제완료 12/28 14:22\n"
            "송도정육점\n"
            "25,000원\n"
            "캐시백 사용 2,500원"
        )
        res_used = parse_card_sms(sms_used, received_at=self.REF_TIME)
        self.assertTrue(res_used["parsed"])
        self.assertEqual(res_used["amount"], 22500)
        self.assertEqual(res_used["raw_amount"], 22500)
        self.assertEqual(res_used["merchant"], "송도정육점")
        self.assertEqual(res_used["memo"], "인천e음 · 캐시백 2,500원 차감 (총 25,000원)")

        # 3. Explicit 충전금 13,500원 alongside total 15,000원 and 캐시백 1,500원
        sms_prepaid = (
            "[Web발신]\n"
            "인천e음 결제승인 홍*동 12/28 13:10\n"
            "총 15,000원 (충전금 13,500원, 캐시백 1,500원)\n"
            "스타벅스 송도점"
        )
        res_prepaid = parse_card_sms(sms_prepaid, received_at=self.REF_TIME)
        self.assertTrue(res_prepaid["parsed"])
        self.assertEqual(res_prepaid["amount"], 13500)
        self.assertEqual(res_prepaid["raw_amount"], 13500)
        self.assertEqual(res_prepaid["merchant"], "스타벅스 송도점")
        self.assertEqual(res_prepaid["memo"], "인천e음 · 캐시백 1,500원 차감 (총 15,000원)")

        # 4. 포인트 사용 / 캐시백 결제 variants
        sms_point = (
            "[Web발신]\n"
            "코나카드 결제 12/28 16:00\n"
            "올리브영 송도점\n"
            "20,000원\n"
            "포인트 사용 3,000원"
        )
        res_point = parse_card_sms(sms_point, received_at=self.REF_TIME)
        self.assertTrue(res_point["parsed"])
        self.assertEqual(res_point["amount"], 17000)
        self.assertEqual(res_point["memo"], "인천e음 · 캐시백 3,000원 차감 (총 20,000원)")

    def test_78_incheon_eeum_multi_item_app_history_with_and_without_blank_lines(self) -> None:
        history_with_blanks = (
            "인천e음 이용내역\n"
            "2026.12.28\n"
            "송도정육점\n"
            "14:22 · 결제완료\n"
            "-25,000원\n"
            "캐시백 사용 2,500원\n"
            "\n"
            "계좌 자동충전\n"
            "10:00 · 충전완료\n"
            "+200,000원\n"
            "\n"
            "파리바게뜨 송도점\n"
            "09:15 · 결제완료\n"
            "-12,000원\n"
            "캐시백 적립 1,200원\n"
            "\n"
            "송도센트럴약국\n"
            "18:05 · 결제취소\n"
            "4,600원"
        )
        history_compact = "\n".join(
            ln for ln in history_with_blanks.splitlines() if ln.strip()
        )

        for label, blob in (("with_blanks", history_with_blanks), ("compact", history_compact)):
            items = parse_multi_card_sms(blob, received_at=self.REF_TIME)
            self.assertEqual(len(items), 3, f"{label}: got {[x['merchant'] for x in items]}")

            self.assertEqual(items[0]["card_company"], "인천e음")
            self.assertEqual(items[0]["payment_method"], "debit")
            self.assertEqual(items[0]["merchant"], "송도정육점")
            self.assertEqual(items[0]["amount"], 22500)
            self.assertEqual(items[0]["tx_type"], "approval")
            self.assertEqual(items[0]["tx_datetime"], "2026-12-28T14:22:00")
            self.assertEqual(items[0]["memo"], "인천e음 · 캐시백 2,500원 차감 (총 25,000원)")

            self.assertEqual(items[1]["card_company"], "인천e음")
            self.assertEqual(items[1]["payment_method"], "debit")
            self.assertEqual(items[1]["merchant"], "파리바게뜨 송도점")
            self.assertEqual(items[1]["amount"], 12000)
            self.assertEqual(items[1]["tx_type"], "approval")
            self.assertEqual(items[1]["tx_datetime"], "2026-12-28T09:15:00")
            self.assertEqual(items[1]["memo"], "")

            self.assertEqual(items[2]["card_company"], "인천e음")
            self.assertEqual(items[2]["payment_method"], "debit")
            self.assertEqual(items[2]["merchant"], "송도센트럴약국")
            self.assertEqual(items[2]["amount"], -4600)
            self.assertEqual(items[2]["tx_type"], "cancel")
            self.assertEqual(items[2]["tx_datetime"], "2026-12-28T18:05:00")

    def test_79_sample_sms_list_includes_incheon_eeum_approval_and_cancel(self) -> None:
        eeum_samples = [s for s in SAMPLE_SMS_LIST if s["card_company"] == "인천e음"]
        self.assertGreaterEqual(len(eeum_samples), 2)
        parsed_samples = [
            parse_card_sms(s["text"], sender=s["sender"], received_at=self.REF_TIME)
            for s in eeum_samples
        ]
        self.assertTrue(all(p["parsed"] and p["payment_method"] == "debit" for p in parsed_samples))
        self.assertTrue(any(p["tx_type"] == "approval" and p["memo"] for p in parsed_samples))
        self.assertTrue(any(p["tx_type"] == "cancel" and p["amount"] < 0 for p in parsed_samples))

    def test_80_include_eeum_cash_distinguishes_usage_vs_cash_in_preview(self) -> None:
        mixed_dump = (
            "인천e음 이용내역\n"
            "2026.12.28\n"
            "송도정육점\n"
            "14:22 · 결제완료\n"
            "-25,000원\n"
            "캐시백 사용 2,500원\n"
            "\n"
            "계좌 자동충전\n"
            "10:00 · 충전완료\n"
            "+200,000원\n"
            "\n"
            "캐시백 지급 +5,000원\n"
            "\n"
            "파리바게뜨 송도점\n"
            "09:15 · 결제완료\n"
            "-12,000원\n"
            "캐시백 적립 1,200원\n"
            "\n"
            "송도센트럴약국\n"
            "18:05 · 결제취소\n"
            "4,600원"
        )
        compact_dump = "\n".join(ln for ln in mixed_dump.splitlines() if ln.strip())

        for label, blob in (("with_blanks", mixed_dump), ("compact", compact_dump)):
            # Default include_eeum_cash=False excludes cash/top-up/reward rows
            usage_only = parse_multi_card_sms(blob, received_at=self.REF_TIME)
            self.assertEqual(len(usage_only), 3, label)
            self.assertEqual(
                [x["merchant"] for x in usage_only],
                ["송도정육점", "파리바게뜨 송도점", "송도센트럴약국"],
                label,
            )

            # include_eeum_cash=True includes both usage and cash rows cleanly tagged
            all_items = parse_multi_card_sms(
                blob, received_at=self.REF_TIME, include_eeum_cash=True
            )
            self.assertEqual(
                len(all_items),
                5,
                f"{label}: got {[(x['merchant'], x.get('eeum_kind')) for x in all_items]}",
            )
            usage_items = [x for x in all_items if x.get("eeum_kind") == "usage"]
            cash_items = [x for x in all_items if x.get("eeum_kind") == "cash"]
            self.assertEqual(len(usage_items), 3, label)
            self.assertEqual(len(cash_items), 2, label)

            self.assertEqual(
                [(x["merchant"], x["amount"]) for x in usage_items],
                [
                    ("송도정육점", 22500),
                    ("파리바게뜨 송도점", 12000),
                    ("송도센트럴약국", -4600),
                ],
                label,
            )

            # Verify exact cash row schema & values
            topup, reward = cash_items[0], cash_items[1]
            self.assertTrue(topup["parsed"])
            self.assertEqual(topup["eeum_kind"], "cash")
            self.assertEqual(topup["card_company"], "인천e음")
            self.assertEqual(topup["payment_method"], "debit")
            self.assertEqual(topup["category"], "기타")
            self.assertEqual(topup["tx_type"], "approval")
            self.assertEqual(topup["amount"], 200000)
            self.assertEqual(topup["raw_amount"], 200000)
            self.assertEqual(topup["merchant"], "계좌 자동충전")
            self.assertEqual(topup["memo"], "인천e음 캐시·충전 (지출 제외 권장)")
            self.assertEqual(topup["tx_datetime"], "2026-12-28T10:00:00")
            self.assertEqual(topup["tax_special_type"], "none")
            self.assertEqual(topup["installment_months"], 0)
            self.assertEqual(topup["currency"], "KRW")
            self.assertEqual(len(topup["dedup_hash"]), 64)

            self.assertTrue(reward["parsed"])
            self.assertEqual(reward["eeum_kind"], "cash")
            self.assertEqual(reward["card_company"], "인천e음")
            self.assertEqual(reward["payment_method"], "debit")
            self.assertEqual(reward["category"], "기타")
            self.assertEqual(reward["tx_type"], "approval")
            self.assertEqual(reward["amount"], 5000)
            self.assertEqual(reward["raw_amount"], 5000)
            self.assertEqual(reward["merchant"], "캐시백 지급")
            self.assertEqual(reward["memo"], "인천e음 캐시·충전 (지출 제외 권장)")
            self.assertEqual(len(reward["dedup_hash"]), 64)

    def test_81_include_eeum_cash_dedup_and_refund_cash_row(self) -> None:
        blob = (
            "인천e음 이용내역\n"
            "2026.12.28\n"
            "환불입금\n"
            "11:30 · 충전취소\n"
            "-50,000원\n"
            "\n"
            "환불입금\n"
            "11:30 · 충전취소\n"
            "-50,000원"
        )
        self.assertEqual(parse_multi_card_sms(blob, received_at=self.REF_TIME), [])
        items = parse_multi_card_sms(
            blob, received_at=self.REF_TIME, include_eeum_cash=True
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["eeum_kind"], "cash")
        self.assertEqual(items[0]["tx_type"], "cancel")
        self.assertEqual(items[0]["raw_amount"], 50000)
        self.assertEqual(items[0]["merchant"], "환불입금")


if __name__ == "__main__":
    unittest.main()
