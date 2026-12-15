#!/usr/bin/env python3
"""닥터펫 Q&A — 로컬 브라우저 스모크 테스트 (Playwright 필요)

  pip install playwright && playwright install chromium
  python3 scripts/smoke_test.py            # 로컬 파일(file://)로 검사
  python3 scripts/smoke_test.py --url https://hongsoonil02-maker.github.io/pet-qna-prototype/

검사 항목
  1) 콘솔 오류·페이지 오류 0건
  2) 상담 카드 17건 렌더 / 카테고리 건수 합계 17
  3) 카드 제목이 실제 링크(#c-<id>)이고 17개
  4) 사례별 주소(#c-q01)로 바로 열기 — 제목·답변·진료실 메모 표시
  5) 카드 클릭 → 모달 · 주소 해시 · Esc 로 닫으면 해시 제거
  6) 검색(혈변) 결과가 17건 미만이면서 1건 이상
  7) 모바일 390x844 가로 스크롤 0px
  8) 문서 내 JSON-LD 파싱 + FAQPage 17건
  9) canonical·og:image 메타 존재
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_URL = (ROOT / "index.html").as_uri()
EXPECTED = 17


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=LOCAL_URL, help="검사할 주소 (기본: 로컬 index.html)")
    ap.add_argument("--shots", default="", help="스크린샷을 저장할 폴더(선택)")
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright 가 필요합니다: pip install playwright && playwright install chromium")
        return 2

    rows: list[tuple[bool, str]] = []

    def ok(cond, label, detail=""):
        rows.append((bool(cond), label + (f" — {detail}" if detail else "")))
        return bool(cond)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        console_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: console_errors.append(str(e)))

        page.goto(args.url)
        page.wait_for_selector(".qa-card")

        # 1) 오류
        ok(not console_errors, "콘솔·페이지 오류 0건", "; ".join(console_errors[:3]))

        # 2) 카드 수 / 카테고리
        cards = page.locator(".qa-card").count()
        ok(cards == EXPECTED, f"상담 카드 {EXPECTED}건 렌더", f"{cards}건")
        counts = page.eval_on_selector_all(
            "#categoryChips .chip-btn .n", "nodes => nodes.map(n => Number(n.textContent))"
        )
        ok(sum(counts[1:]) == EXPECTED and counts[0] == EXPECTED, "카테고리 건수 합계 = 17", str(counts))

        # 3) 카드 제목 링크
        hrefs = page.eval_on_selector_all(".qa-card__link", "nodes => nodes.map(n => n.getAttribute('href'))")
        ok(len(hrefs) == EXPECTED and all(h.startswith("#c-") for h in hrefs), "카드 제목 링크 17개(#c-)", str(len(hrefs)))
        ids = page.eval_on_selector_all(".qa-card", "nodes => nodes.map(n => n.dataset.id)")
        ok(all(f"#c-{i}" in hrefs for i in ids), "카드 해시 = 사례 id")

        # 4) 사례별 주소로 바로 열기
        first_title = page.locator(".qa-card__link").first.inner_text()
        page.goto(args.url + "#c-q01")
        page.wait_for_selector("#detailModal:not([hidden])", timeout=5000)
        detail_title = page.locator("#detailTitle").inner_text()
        ok(detail_title == first_title, "해시(#c-q01)로 상세 열림", detail_title[:30])
        blocks = page.locator("#detailBody .answer__block").count()
        page.wait_for_timeout(400)  # 페이드 인 전환을 기다린 뒤 화면을 캡처한다
        ok(blocks >= 3, "상세 답변 블록 3개 이상", f"{blocks}개")
        ok(page.locator("#detailBody .answer__vet").count() == 1, "q01 진료실 메모 표시")
        ok("진료실 메모" in page.locator("#detailBody").inner_text(), "진료실 메모 문구")
        if args.shots:
            Path(args.shots).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(args.shots) / "detail_deeplink.png"))

        # 해시 제거(Esc) → 모달 닫힘 + 주소 정리
        page.keyboard.press("Escape")
        page.wait_for_timeout(120)
        ok(page.locator("#detailModal[hidden]").count() == 1, "Esc 로 상세 닫힘")
        ok("#c-" not in page.url, "닫으면 주소에서 해시 제거", page.url)

        # 5) 카드 클릭 → 모달
        page.goto(args.url)
        page.wait_for_selector(".qa-card")
        page.locator(".qa-card__link").nth(3).click()
        page.wait_for_selector("#detailModal:not([hidden])", timeout=5000)
        ok("#c-" in page.url, "카드 클릭 시 주소 해시 생성", page.url.split("#")[-1])
        page.keyboard.press("Escape")
        page.wait_for_timeout(120)

        # 6) 검색
        page.fill("#searchInput", "혈변")
        page.wait_for_timeout(300)
        found = page.locator(".qa-card").count()
        ok(0 < found < EXPECTED, "검색 '혈변' 필터 동작", f"{found}건")
        summary = page.locator("#resultSummary").inner_text()
        ok(str(found) in summary, "검색 결과 요약 문구", summary)
        page.click("#searchClear")
        page.wait_for_timeout(300)
        ok(page.locator(".qa-card").count() == EXPECTED, "검색 초기화 후 17건 복귀")

        # 7) 구조화 데이터
        ld = page.eval_on_selector_all(
            'script[type="application/ld+json"]', "nodes => nodes.map(n => n.textContent)"
        )
        ok(len(ld) == 1, "JSON-LD 블록 1개", f"{len(ld)}개")
        parsed = None
        if ld:
            try:
                parsed = json.loads(ld[0])
                ok(True, "브라우저에서 JSON-LD 파싱")
            except json.JSONDecodeError as exc:
                ok(False, "브라우저에서 JSON-LD 파싱", str(exc))
        if parsed:
            graph = parsed.get("@graph", [])
            faq = next((n for n in graph if n.get("@type") == "FAQPage"), {})
            qs = faq.get("mainEntity", [])
            ok(len(qs) == EXPECTED, "FAQPage 질문 17건", f"{len(qs)}건")
            ok(
                all((q.get("acceptedAnswer") or {}).get("text") for q in qs),
                "모든 질문에 답변 텍스트",
            )
            persons = [n for n in graph if n.get("@type") == "Person"]
            ok(len(persons) == 5, "Person 5인", ", ".join(n.get("name", "") for n in persons))

        # 8) 메타
        ok(page.locator('link[rel="canonical"]').count() == 1, "canonical 링크")
        ok(page.locator('meta[property="og:image"]').count() == 1, "og:image")
        ok(page.locator('meta[name="twitter:card"]').count() == 1, "twitter:card")

        if args.shots:
            Path(args.shots).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(args.shots) / "desktop.png"), full_page=False)

        # 9) 모바일
        mob = browser.new_page(viewport={"width": 390, "height": 844})
        mob.goto(args.url)
        mob.wait_for_selector(".qa-card")
        overflow = mob.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        ok(overflow <= 0, "모바일 390px 가로 스크롤 0", f"{overflow}px")
        mob.locator(".qa-card__link").first.click()
        mob.wait_for_selector("#detailModal:not([hidden])", timeout=5000)
        mob.wait_for_timeout(400)
        ok(True, "모바일에서 상세 모달 열림")
        if args.shots:
            mob.screenshot(path=str(Path(args.shots) / "mobile_detail.png"))
        browser.close()

    for good, label in rows:
        print(("PASS  " if good else "FAIL  ") + label)
    bad = [r for r in rows if not r[0]]
    print(f"\n{len(rows) - len(bad)}/{len(rows)} 통과" + ("" if not bad else f" · 실패 {len(bad)}건"))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
