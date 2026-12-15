#!/usr/bin/env python3
"""닥터펫 Q&A — SEO·GEO·AEO 자산 생성/검증 (표준 라이브러리만 사용)

사용법
  python3 scripts/seo.py build     # index.html JSON-LD · llms.txt · sitemap.xml 재생성
  python3 scripts/seo.py check     # 화면 데이터(data.js)·페이지 내용과 생성물의 정합성 검사
  python3 scripts/seo.py build --check

원칙
  - 구조화 데이터의 상담 사례는 assets/data.js 의 QA_ITEMS 와 1:1 (추가·누락·요약 금지).
  - 자문단 Person 은 index.html '답변하는 사람들' 섹션의 이름·직함을 그대로 쓴다.
  - 겉 브랜딩(제목·설명·OG·llms.txt·목록 이름)에는 제품명을 넣지 않는다.
    제품 언급은 답변 본문('진료실 메모')에만 둔다.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
DATA = ROOT / "assets" / "data.js"
LLMS = ROOT / "llms.txt"
SITEMAP = ROOT / "sitemap.xml"
ROBOTS = ROOT / "robots.txt"

BASE_URL = "https://hongsoonil02-maker.github.io/pet-qna-prototype/"
SITE_NAME = "닥터펫 Q&A"
LANG = "ko-KR"
PRODUCTS = ["파보겔", "몬스멕타", "헤파맥스", "레날디톡스", "로타갈", "베타콜"]

SD_START = "<!-- STRUCTURED-DATA:START"
QA_HASH_PREFIX = "#c-"

PERSON_IDS = {
    "김동준": "person-kim-dongjun",
    "박봉균": "person-park-bonggyun",
    "윤화영": "person-yoon-hwayoung",
    "이후장": "person-lee-hujang",
    "정성대": "person-jung-seongdae",
}

KNOWS_ABOUT = {
    "김동준": ["소화기", "설사·구토", "노령견 만성질환", "영양·장 관리", "반려동물 건강 상담"],
    "박봉균": ["바이러스학", "동물 질병 진단", "가축 방역"],
    "윤화영": ["수의 내과학", "소동물 내과"],
    "이후장": ["공중보건", "위생", "인수공통전염병"],
    "정성대": ["임상 수의학", "동물병원 진료"],
}


# ---------------------------------------------------------------- JS 리터럴 읽기
class JsLiteral:
    """assets/data.js 의 객체 리터럴(주석·작은따옴표·끝쉼표)을 읽는 최소 파서."""

    _IDENT = re.compile(r"[A-Za-z_$][\w$]*")
    _NUM = re.compile(r"-?\d+(?:\.\d+)?")
    _ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}

    def __init__(self, src: str, pos: int = 0) -> None:
        self.s = src
        self.i = pos

    # 공백·주석 건너뛰기
    def ws(self) -> None:
        while self.i < len(self.s):
            c = self.s[self.i]
            if c in " \t\r\n":
                self.i += 1
            elif self.s.startswith("//", self.i):
                j = self.s.find("\n", self.i)
                self.i = len(self.s) if j < 0 else j + 1
            elif self.s.startswith("/*", self.i):
                j = self.s.find("*/", self.i)
                self.i = len(self.s) if j < 0 else j + 2
            else:
                return

    def value(self):
        self.ws()
        if self.i >= len(self.s):
            raise ValueError("데이터 끝")
        c = self.s[self.i]
        if c == "{":
            return self.obj()
        if c == "[":
            return self.arr()
        if c in "'\"":
            return self.string()
        m = self._NUM.match(self.s, self.i)
        if m:
            self.i = m.end()
            txt = m.group()
            return float(txt) if "." in txt else int(txt)
        m = self._IDENT.match(self.s, self.i)
        if m:
            self.i = m.end()
            word = m.group()
            if word == "true":
                return True
            if word == "false":
                return False
            if word == "null":
                return None
            return {"__ident__": word}
        raise ValueError(f"예상치 못한 문자 {c!r} (pos {self.i})")

    def string(self) -> str:
        quote = self.s[self.i]
        self.i += 1
        out = []
        while True:
            c = self.s[self.i]
            if c == "\\":
                nxt = self.s[self.i + 1]
                out.append(self._ESC.get(nxt, nxt))
                self.i += 2
                continue
            if c == quote:
                self.i += 1
                return "".join(out)
            out.append(c)
            self.i += 1

    def arr(self) -> list:
        self.i += 1  # [
        out = []
        while True:
            self.ws()
            if self.s[self.i] == "]":
                self.i += 1
                return out
            if self.s[self.i] == ",":
                self.i += 1
                continue
            out.append(self.value())

    def obj(self) -> dict:
        self.i += 1  # {
        out = {}
        while True:
            self.ws()
            c = self.s[self.i]
            if c == "}":
                self.i += 1
                return out
            if c == ",":
                self.i += 1
                continue
            if c in "'\"":
                key = self.string()
            else:
                m = self._IDENT.match(self.s, self.i)
                if not m:
                    raise ValueError(f"키를 읽을 수 없습니다 (pos {self.i})")
                key = m.group()
                self.i = m.end()
            self.ws()
            if self.s[self.i] != ":":
                raise ValueError(f"':' 가 없습니다 (pos {self.i})")
            self.i += 1
            out[key] = self.value()


def read_const(src: str, name: str):
    """`const NAME = <literal>;` 의 값을 읽는다."""
    m = re.search(r"const\s+" + re.escape(name) + r"\s*=\s*", src)
    if not m:
        raise ValueError(f"{name} 선언을 찾지 못했습니다")
    return JsLiteral(src, m.end()).value()


def load_site_data():
    src = DATA.read_text(encoding="utf-8")
    categories = read_const(src, "CATEGORIES")
    items = read_const(src, "QA_ITEMS")
    return categories, items


# ------------------------------------------------------------ index.html 읽기
def load_html() -> str:
    return INDEX.read_text(encoding="utf-8")


def html_text(fragment: str) -> str:
    """태그를 걷어내고 공백을 정리한 사람이 읽는 텍스트."""
    txt = re.sub(r"<[^>]+>", " ", fragment)
    txt = txt.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&#39;", "'").replace("&quot;", '"')
    txt = txt.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", txt).strip()


def vet_section(html: str) -> str:
    m = re.search(r'<section class="vet".*?</section>', html, re.S)
    if not m:
        raise ValueError("'답변하는 사람들(vet)' 섹션을 찾지 못했습니다")
    return m.group()


def read_people(html: str) -> list[dict]:
    """화면에 보이는 답변자 5인(대표 1 + 자문 4)의 이름·직함·분야."""
    sec = vet_section(html)
    people: list[dict] = []

    lead = re.search(
        r'<article class="vet-card vet-card--lead">(.*?)</article>', sec, re.S
    )
    if not lead:
        raise ValueError("대표 답변자 카드를 찾지 못했습니다")
    lead_html = lead.group(1)
    h3 = re.search(r"<h3>(.*?)</h3>", lead_html, re.S)
    role = re.search(r'<p class="vet-card__role">(.*?)</p>', lead_html, re.S)
    desc = re.search(r'<p class="vet-card__desc">(.*?)</p>', lead_html, re.S)
    tags = re.findall(r"<li>(.*?)</li>", re.search(r'<ul class="vet-card__tags">(.*?)</ul>', lead_html, re.S).group(1), re.S)
    people.append(
        {
            "name": "김동준",
            "display": html_text(h3.group(1)),
            "job_title": html_text(role.group(1)),
            "affiliation": html_text(desc.group(1)) if desc else "",
            "knows_about": [html_text(t) for t in tags] or KNOWS_ABOUT["김동준"],
            "field": "",
            "lead": True,
        }
    )

    advisor_cards = re.findall(r'<article class="advisor">(.*?)</article>', sec, re.S)
    for card in advisor_cards:
        h4 = re.search(r"<h4>(.*?)</h4>", card, re.S).group(1)
        field = re.search(r'<span class="advisor__role">(.*?)</span>', h4, re.S)
        name_html = re.sub(r'<span class="advisor__role">.*?</span>', "", h4, flags=re.S)
        career = re.search(r"<p>(.*?)</p>", card, re.S)
        display = html_text(name_html)
        name = display.split()[0]
        people.append(
            {
                "name": name,
                "display": display,
                "job_title": html_text(career.group(1)) if career else "",
                "affiliation": html_text(career.group(1)) if career else "",
                "field": html_text(field.group(1)) if field else "",
                "knows_about": KNOWS_ABOUT.get(name, []),
                "lead": False,
            }
        )
    return people


def head_slice(html: str) -> str:
    m = re.search(r"<head>(.*?)</head>", html, re.S)
    if not m:
        raise ValueError("<head> 를 찾지 못했습니다")
    return m.group(1)


def meta_content(head: str, attr: str, key: str) -> str | None:
    m = re.search(
        r'<meta\s+' + attr + r'="' + re.escape(key) + r'"\s+content="(.*?)"\s*/?>', head, re.S
    )
    if not m:
        m = re.search(
            r'<meta\s+content="(.*?)"\s+' + attr + r'="' + re.escape(key) + r'"\s*/?>', head, re.S
        )
    return m.group(1) if m else None


def link_href(head: str, rel: str) -> str | None:
    """<link> 태그 하나에서 rel 값이 일치하는 첫 href 를 돌려준다(속성 순서 무관)."""
    for tag in re.findall(r"<link\b[^>]*>", head, re.S):
        rels = re.search(r'rel="([^"]*)"', tag)
        href = re.search(r'href="([^"]*)"', tag)
        if rels and href and rel in rels.group(1).split():
            return href.group(1)
    return None


# ------------------------------------------------------ 구조화 데이터 만들기
def answer_text(item: dict) -> str:
    """화면(상세 모달)에 보이는 답변 본문을 순서대로 이어 붙인다."""
    parts = []
    for block in item.get("answer") or []:
        head = (block.get("h") or "").strip()
        if block.get("p"):
            body = block["p"].strip()
        elif block.get("list"):
            body = "\n".join("· " + t.strip() for t in block["list"])
        else:
            continue
        parts.append(f"{head}\n{body}" if head else body)
    if item.get("care"):
        parts.append("한 가지만 더\n" + item["care"].strip())
    return "\n\n".join(parts)


def person_node(p: dict) -> dict:
    pid = PERSON_IDS.get(p["name"])
    if pid is None:
        raise ValueError(f"PERSON_IDS 에 '{p['name']}' 를 먼저 추가하세요 (scripts/seo.py)")
    node = {
        "@type": "Person",
        "@id": f"{BASE_URL}#{pid}",
        "name": p["name"],
        "jobTitle": p["job_title"],
    }
    if p["name"] == "김동준":
        node["worksFor"] = {"@id": f"{BASE_URL}#hospital"}
        node["description"] = (
            "하남사랑동물병원(경기 하남시 하남대로 809) 원장 · 대표 상담 수의사. "
            "소화기·설사·구토, 노령견 만성질환, 영양·장 관리를 중심으로 보호자 질문에 답한다."
        )
    else:
        node["description"] = (
            f"{SITE_NAME} 자문 수의사진 · {p['field']} ({p['job_title']})"
            if p["field"]
            else p["job_title"]
        )
        node["memberOf"] = {"@id": f"{BASE_URL}#advisory-board"}
    if p["knows_about"]:
        node["knowsAbout"] = list(p["knows_about"])
    return node


def build_jsonld(items: list[dict], people: list[dict], cat_labels: dict[str, str]) -> str:
    lead = next(p for p in people if p["lead"])
    lead_id = f"{BASE_URL}#{PERSON_IDS[lead['name']]}"
    faq = {
        "@type": "FAQPage",
        "@id": f"{BASE_URL}#faq",
        "url": BASE_URL,
        "name": f"보호자 상담 사례 {len(items)}건 — {SITE_NAME}",
        "description": (
            "설사·구토, 피부·알러지, 노령견·만성질환, 영양·유산균, 응급 상황에 대한 "
            f"보호자 상담 사례 {len(items)}건과 김동준 원장의 답변. 진단·처방이 아닌 참고용 건강 정보."
        ),
        "inLanguage": LANG,
        "isPartOf": {"@id": f"{BASE_URL}#website"},
        "mainEntity": [],
    }
    for it in items:
        url = f"{BASE_URL}{QA_HASH_PREFIX}{it['id']}"
        faq["mainEntity"].append(
            {
                "@type": "Question",
                "@id": f"{BASE_URL}#q-{it['id']}",
                "url": url,
                "name": it["title"],
                "text": it["q"],
                "answerCount": 1,
                "acceptedAnswer": {
                    "@type": "Answer",
                    "url": url,
                    "text": answer_text(it),
                    "dateCreated": it["date"],
                    "author": {"@id": lead_id},
                },
            }
        )

    item_list = {
        "@type": "ItemList",
        "@id": f"{BASE_URL}#qa-list",
        "name": f"보호자 상담 사례 {len(items)}건",
        "description": "상담 사례 목록(최신 등록 순). 각 사례는 고유 주소로 바로 열 수 있다.",
        "numberOfItems": len(items),
        "itemListOrder": "https://schema.org/ItemListUnordered",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i,
                "url": f"{BASE_URL}{QA_HASH_PREFIX}{it['id']}",
                "name": it["title"],
            }
            for i, it in enumerate(items, start=1)
        ],
    }

    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "@id": f"{BASE_URL}#website",
                "url": BASE_URL,
                "name": SITE_NAME,
                "alternateName": ["닥터펫 Q&A", "닥터펫 큐앤에이", "반려동물 건강 상담 Q&A"],
                "description": (
                    "하남사랑동물병원 김동준 원장과 자문 수의사진이 보호자의 반려동물 건강 질문에 답하는 "
                    "상담 Q&A. 수의사법상 진단·처방이 아닌 참고용 건강 정보만 제공한다."
                ),
                "inLanguage": LANG,
                "isAccessibleForFree": True,
                "publisher": {"@id": f"{BASE_URL}#organization"},
                "about": [{"@type": "Thing", "name": label} for label in cat_labels.values()],
            },
            {
                "@type": "Organization",
                "@id": f"{BASE_URL}#organization",
                "name": SITE_NAME,
                "url": BASE_URL,
                "description": (
                    f"김동준 원장(하남사랑동물병원)과 자문 수의사진 {len(people) - 1}인이 운영하는 "
                    "반려동물 건강 상담 Q&A (검토용 프로토타입)."
                ),
                "logo": {
                    "@type": "ImageObject",
                    "url": f"{BASE_URL}assets/apple-touch-icon.png",
                    "width": 180,
                    "height": 180,
                },
                "member": [{"@id": f"{BASE_URL}#{PERSON_IDS[p['name']]}"} for p in people],
                "knowsAbout": [label for label in cat_labels.values()],
            },
            {
                "@type": "Organization",
                "@id": f"{BASE_URL}#advisory-board",
                "name": f"{SITE_NAME} 자문 수의사진",
                "description": (
                    "김동준 원장이 보호자 질문에 답하고, 분야별 자문 수의사진이 답변 검토와 자문을 맡는다. "
                    "게시되는 답변은 김동준 원장의 확인을 거친다."
                ),
                "member": [
                    {"@id": f"{BASE_URL}#{PERSON_IDS[p['name']]}"} for p in people if not p["lead"]
                ],
            },
            {
                "@type": "VeterinaryCare",
                "@id": f"{BASE_URL}#hospital",
                "name": "하남사랑동물병원",
                "address": {
                    "@type": "PostalAddress",
                    "streetAddress": "하남대로 809",
                    "addressLocality": "하남시",
                    "addressRegion": "경기도",
                    "addressCountry": "KR",
                },
            },
        ]
        + [person_node(p) for p in people]
        + [faq, item_list],
    }

    text = json.dumps(graph, ensure_ascii=False, indent=2)
    return text.replace("</", "<\\/")


# ---------------------------------------------------------------- llms.txt
def build_llms(items: list[dict], people: list[dict], cat_labels: dict[str, str]) -> str:
    lead = next(p for p in people if p["lead"])
    advisors = [p for p in people if not p["lead"]]
    lines: list[str] = []
    add = lines.append

    add(f"# {SITE_NAME} — 반려동물 건강 상담 Q&A (하남사랑동물병원 김동준 원장 · 자문 수의사진)")
    add("")
    add(
        "> 하남사랑동물병원 김동준 원장과 분야별 자문 수의사진이 보호자의 반려동물 건강 질문에 답하는 "
        f"상담 Q&A. 상담 사례 {len(items)}건을 공개하며, 답변은 영업일 1일 이내를 목표로 한다."
    )
    add(">")
    add(
        "> 모든 답변은 수의사법상 진단·처방이 아닌 참고용 건강 정보이며, 응급 상황에서는 온라인 답변 대신 "
        "가까운 동물병원 내원을 먼저 안내한다."
    )
    add("")
    add("## 기본 정보")
    add("")
    add(f"- 사이트: {BASE_URL}")
    add(f"- 이름: {SITE_NAME} (가칭 · 정식 오픈 전 브랜드명 확정 예정)")
    add("- 성격: 2026-12-15 공개한 검토용 프로토타입. 상담 사례 17건은 화면 확인용 예시 데이터이며, 실제 보호자 질문을 받아 게시하는 기능은 아직 연결되어 있지 않다.")
    add(f"- 언어: 한국어 ({LANG})")
    add(f"- 운영: 하남사랑동물병원 {lead['display']}(대표 상담 수의사) + 자문 수의사진 {len(advisors)}인")
    add("- 진료 지역: 경기도 하남시 (하남사랑동물병원 · 하남대로 809)")
    add("- 답변 목표: 영업일 1일 이내")
    add("- 비용: 무료 (프로토타입 단계)")
    add(f"- 문서 구조: 단일 페이지. 사례별 주소는 페이지 주소 뒤에 {QA_HASH_PREFIX}q01 ~ {QA_HASH_PREFIX}q{len(items):02d}")
    add("")
    add("## 이 사이트가 하는 일")
    add("")
    add("- 보호자가 적은 종·나이·체중·증상만으로 \"내원이 필요한가, 집에서 지켜봐도 되는가\"를 구분해 설명한다.")
    add("- 답변은 공감 → 판단 기준 → 내원 기준 → 생활 관리 → 진료실 메모 순서로 구성한다.")
    add("- 같은 증상이라도 아이마다 원인이 다르다는 전제를 유지하고, 약 이름·용량은 안내하지 않는다.")
    add("- 답변은 김동준 원장이 확인한 뒤 게시하며, 보호자 실명·연락처는 게시하지 않는다.")
    add("")
    add("## 이 사이트가 하지 않는 일")
    add("")
    add("- 동물의 진단·처방·수술 판단 (수의사법상 온라인 진단·처방 불가).")
    add("- 약품명·용량·투여 방법 안내, 처방 변경 권유.")
    add("- 응급 상황의 온라인 판단 대행 — 호흡곤란·경련·의식 저하·요도폐색 등은 즉시 내원이 원칙이다.")
    add("- 반려동물 건강 상담과 무관한 사업·투자·제품 홍보 정보. 이 사이트는 상담 Q&A 범위 밖의 어떤 사업 정보도 제공하지 않는다.")
    add("")
    add(f"## 답변하는 사람들 (자문단 {len(people)}인)")
    add("")
    add(f"- {lead['display']} — {lead['job_title']}. 소화기·설사·구토, 노령견 만성질환, 영양·장 관리 상담을 맡는다.")
    for p in advisors:
        add(f"- {p['display']} — {p['job_title']} · {p['field']}")
    add("")
    add(
        "> 자문 수의사진의 소속·직함은 자문 위촉 시점 기준이며, 표기는 페이지의 '답변하는 사람들' 섹션과 같다."
    )
    add("")
    add("## 답변 형식")
    add("")
    add("1. 먼저 걱정되는 마음부터 — 보호자 상황 공감")
    add("2. 판단 기준 — 왜 그런 증상이 생기는지, 무엇을 구분하는지")
    add("3. 집에서 확인할 것 / 시도할 것 — 탈수 확인, 변 사진, 급여 조정 등")
    add("4. 이럴 땐 내원하세요 — 내원 시점과 필요한 검사")
    add("5. 진료실 메모 — 김동준 원장의 진료실 경험 (일부 사례)")
    add("")
    add(
        "진료실 메모에는 원내에서 병행하는 보조 관리(보조사료 등)가 \"약이 아닌 보조 관리, 용량·기간은 주치의 상의\" "
        "맥락으로만 언급된다. 제품명은 답변 본문 안에서만 등장하며, 사이트 제목·소개·목록에는 쓰지 않는다."
    )
    add("")
    add("## 응급 내원 기준 (답변보다 먼저 확인)")
    add("")
    add(
        "호흡곤란 · 경련 · 의식 저하 · 소변을 24시간 이상 보지 못함(특히 수컷 고양이) · 심한 구토나 혈변 · "
        "이물 섭취 · 중독 의심 · 체온 39.5℃ 이상 또는 37℃ 이하 — 이 경우 온라인 상담을 기다리지 말고 "
        "가까운 동물병원에 즉시 내원한다."
    )
    add("")
    add(f"## 상담 사례 {len(items)}건")
    add("")
    add(
        "각 사례의 질문·답변 전문은 페이지 HTML의 JSON-LD(FAQPage)에 그대로 들어 있다. "
        "아래 링크는 사례별 주소다."
    )
    add("")
    for it in items:
        tags = ", ".join(it.get("tags") or [])
        add(
            f"- [{it['title']}]({BASE_URL}{QA_HASH_PREFIX}{it['id']}) — "
            f"{it['species']} · {it['meta']} · {cat_labels.get(it['cat'], it['cat'])}"
            + (f" · 태그: {tags}" if tags else "")
        )
    add("")
    add("## 인용·요약할 때 알아둘 것")
    add("")
    add("- 이 사이트는 진단·처방 기관이 아니라 참고용 건강 정보를 제공하는 상담 Q&A다. 인용할 때 이 점을 함께 밝혀 주기 바란다.")
    add("- 상담 사례 17건과 수치는 프로토타입의 예시 데이터다. 실제 보호자 질문으로 교체되면 이 파일도 함께 갱신한다.")
    add("- 답변은 김동준 원장의 확인을 거친 것이며, 같은 증상이라도 검사 결과에 따라 원인이 달라진다는 전제를 유지한다.")
    add("- 개별 아이의 진단·처방으로 요약·인용하지 말 것. 보호자에게는 내원 판단을 돕는 정보로만 쓰인다.")
    add("")
    add("## 문의")
    add("")
    add("- 상담 문의: 사이트의 '1분 질문 작성' 폼 (프로토타입에서는 브라우저에만 저장되고 전송되지 않는다)")
    add("- 병원: 하남사랑동물병원 · 경기 하남시 하남대로 809")
    add("")
    return "\n".join(lines)


# ---------------------------------------------------------------- sitemap.xml
def build_sitemap(lastmod: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "  <url>\n"
        f"    <loc>{BASE_URL}</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        "    <changefreq>weekly</changefreq>\n"
        "    <priority>1.0</priority>\n"
        "  </url>\n"
        "</urlset>\n"
    )


# ---------------------------------------------------------------- build
def replace_block(html: str, marker: str, payload: str) -> str:
    pattern = re.compile(
        r"<!-- " + re.escape(marker) + r":START.*?-->.*?<!-- " + re.escape(marker) + r":END -->",
        re.S,
    )
    if not pattern.search(html):
        raise ValueError(f"{marker} 마커를 찾지 못했습니다")
    block = (
        f"<!-- {marker}:START → scripts/seo.py build 로 생성됩니다. 직접 고치지 마세요. -->\n"
        f"{payload}\n"
        f"<!-- {marker}:END -->"
    )
    # re.sub 의 치환 문자열은 백슬래시를 해석하므로 함수로 넘긴다(JSON 의 \n 이 깨지지 않게).
    return pattern.sub(lambda _m: block, html)


def build(lastmod: str | None = None) -> list[str]:
    categories, items = load_site_data()
    cat_labels = {c["id"]: c["label"] for c in categories if c["id"] != "all"}
    html = load_html()
    people = read_people(html)

    payload = '<script type="application/ld+json">\n' + build_jsonld(items, people, cat_labels) + "\n</script>"
    new_html = replace_block(html, "STRUCTURED-DATA", payload)
    INDEX.write_text(new_html, encoding="utf-8")

    LLMS.write_text(build_llms(items, people, cat_labels), encoding="utf-8")

    lastmod = lastmod or _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9))).strftime("%Y-%m-%d")
    SITEMAP.write_text(build_sitemap(lastmod), encoding="utf-8")
    return [
        f"index.html JSON-LD: 사례 {len(items)}건 · 답변자 {len(people)}인",
        f"llms.txt: 사례 {len(items)}건 · 답변자 {len(people)}인",
        f"sitemap.xml: lastmod {lastmod}",
    ]


# ---------------------------------------------------------------- check
class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[bool, str]] = []

    def ok(self, cond: bool, label: str, detail: str = "") -> bool:
        self.rows.append((bool(cond), label + (f" — {detail}" if detail else "")))
        return bool(cond)

    def dump(self) -> int:
        for good, label in self.rows:
            print(("PASS  " if good else "FAIL  ") + label)
        bad = [r for r in self.rows if not r[0]]
        print(f"\n{len(self.rows) - len(bad)}/{len(self.rows)} 통과" + ("" if not bad else f" · 실패 {len(bad)}건"))
        return 0 if not bad else 1


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text or "")).strip()


def check() -> int:
    r = Report()
    categories, items = load_site_data()
    cat_labels = {c["id"]: c["label"] for c in categories if c["id"] != "all"}
    html = load_html()
    head = head_slice(html)
    people = read_people(html)

    # 1. 데이터 자체
    r.ok(len(items) == 17, "상담 사례 17건", f"{len(items)}건")
    r.ok(len({it["id"] for it in items}) == len(items), "사례 id 중복 없음")
    r.ok(len(people) == 5, "답변자 5인(대표 1 + 자문 4)", f"{len(people)}인")

    # 2. JSON-LD
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    if not r.ok(m is not None, "JSON-LD 블록 존재"):
        return r.dump()
    raw = m.group(1)
    try:
        graph = json.loads(raw)
        parsed = True
    except json.JSONDecodeError as exc:
        graph = None
        parsed = False
        r.ok(False, "JSON-LD 문법", str(exc))
    if not parsed:
        return r.dump()
    r.ok(True, "JSON-LD 문법(JSON 파싱)")

    nodes = graph.get("@graph", [])
    by_type: dict[str, list] = {}
    for node in nodes:
        by_type.setdefault(node.get("@type"), []).append(node)
    for t in ("WebSite", "Organization", "FAQPage", "ItemList", "Person", "VeterinaryCare"):
        r.ok(bool(by_type.get(t)), f"JSON-LD {t} 노드")
    r.ok(len(by_type.get("Person", [])) == 5, "JSON-LD Person 5인", f"{len(by_type.get('Person', []))}인")

    # 3. FAQPage ↔ data.js 1:1
    faq = by_type["FAQPage"][0]
    qs = faq.get("mainEntity", [])
    r.ok(len(qs) == len(items), "FAQPage Question 수 = 사례 수", f"{len(qs)} / {len(items)}")
    r.ok([q.get("name") for q in qs] == [it["title"] for it in items], "FAQPage 제목 순서·문구 일치")
    r.ok([q.get("text") for q in qs] == [it["q"] for it in items], "FAQPage 질문 원문 일치")
    actual = [norm(q.get("acceptedAnswer", {}).get("text", "")) for q in qs]
    expected = [norm(answer_text(it)) for it in items]
    r.ok(actual == expected, "FAQPage 답변 본문 = 화면 답변(진료실 메모 포함)")
    r.ok(
        all(base in txt for txt, it in zip(actual, items) for base in [norm(it["answer"][0]["p"])]),
        "FAQPage 답변에 각 사례 첫 문단 포함",
    )
    r.ok(
        [q.get("url") for q in qs] == [f"{BASE_URL}{QA_HASH_PREFIX}{it['id']}" for it in items],
        "FAQPage 사례별 주소 = #c-<id>",
    )
    r.ok(
        len({q.get("acceptedAnswer", {}).get("author", {}).get("@id") for q in qs}) == 1,
        "모든 답변의 author = 김동준 원장",
    )

    # 4. ItemList
    il = by_type["ItemList"][0]
    r.ok(il.get("numberOfItems") == len(items), "ItemList numberOfItems", str(il.get("numberOfItems")))
    r.ok(
        [e.get("name") for e in il.get("itemListElement", [])] == [it["title"] for it in items],
        "ItemList 항목 = 사례 제목 순서",
    )
    r.ok(
        [e.get("position") for e in il.get("itemListElement", [])] == list(range(1, len(items) + 1)),
        "ItemList position 1..17",
    )

    # 5. Person ↔ 페이지 표기
    for node in by_type["Person"]:
        name = node.get("name", "")
        r.ok(any(norm(name) == norm(p["name"]) for p in people), f"Person '{name}' 페이지에 존재")
        match = next((p for p in people if norm(p["name"]) == norm(name)), None)
        if match:
            r.ok(
                norm(node.get("jobTitle", "")) == norm(match["job_title"]),
                f"Person '{name}' 직함 = 화면 표기",
                norm(match["job_title"]),
            )
    for p in people:
        r.ok(norm(p["display"]) in norm(html_text(vet_section(html))), f"화면에 '{p['display']}' 표시")

    # 6. 헤드 메타
    title = re.search(r"<title>(.*?)</title>", head, re.S).group(1)
    title_txt = html_text(title)
    desc = meta_content(head, "name", "description") or ""
    canonical = link_href(head, "canonical") or ""
    r.ok(canonical.rstrip("/") == BASE_URL.rstrip("/"), "canonical = 배포 주소", canonical)
    r.ok(20 <= len(title_txt) <= 70, "title 길이 20~70자", f"{len(title_txt)}자: {title_txt}")
    r.ok("반려동물" in title_txt and "김동준" in title_txt, "title에 핵심 키워드·답변자 포함")
    r.ok(70 <= len(html_text(desc)) <= 220, "description 길이 70~220자", f"{len(html_text(desc))}자")
    r.ok(meta_content(head, "property", "og:url") == BASE_URL, "og:url = 배포 주소")
    r.ok(meta_content(head, "property", "og:title") is not None, "og:title 존재")
    r.ok(meta_content(head, "property", "og:description") is not None, "og:description 존재")
    r.ok(meta_content(head, "property", "og:type") == "website", "og:type = website")
    og_img = meta_content(head, "property", "og:image") or ""
    r.ok(og_img == BASE_URL + "assets/og-image.png", "og:image 절대 주소", og_img)
    og_path = ROOT / og_img.replace(BASE_URL, "")
    r.ok(og_path.exists(), "og:image 파일 존재", str(og_path.relative_to(ROOT)))
    if og_path.exists():
        from struct import unpack

        head_bytes = og_path.open("rb").read(33)
        w, h = unpack(">II", head_bytes[16:24])
        r.ok((w, h) == (1200, 630), "og:image 1200×630", f"{w}×{h}")
        r.ok(og_path.stat().st_size < 1_000_000, "og:image 1MB 이하", f"{og_path.stat().st_size // 1024}KB")
    r.ok(meta_content(head, "name", "twitter:card") == "summary_large_image", "twitter:card")
    r.ok((meta_content(head, "name", "twitter:image") or "") == og_img, "twitter:image = og:image")
    r.ok("index" in (meta_content(head, "name", "robots") or ""), "robots meta index")
    r.ok(link_href(head, "apple-touch-icon") is not None, "apple-touch-icon")
    r.ok((link_href(head, "alternate") or "") == "llms.txt", "llms.txt 발견 링크")

    # 7. 제품명 노출 범위 (겉 브랜딩 0건 · 답변 본문만 허용)
    surface = " ".join(
        [
            title_txt,
            html_text(desc),
            html_text(meta_content(head, "property", "og:title") or ""),
            html_text(meta_content(head, "property", "og:description") or ""),
            html_text(meta_content(head, "name", "twitter:title") or ""),
            html_text(meta_content(head, "name", "twitter:description") or ""),
            html_text(meta_content(head, "property", "og:image:alt") or ""),
            html_text(meta_content(head, "name", "author") or ""),
        ]
    )
    for node in nodes:
        if node.get("@type") in ("WebSite", "Organization", "VeterinaryCare"):
            surface += " " + json.dumps(node, ensure_ascii=False)
        if node.get("@type") == "Person":
            surface += " " + node.get("name", "") + " " + node.get("jobTitle", "") + " " + node.get("description", "")
        if node.get("@type") == "ItemList":
            surface += " " + " ".join(e.get("name", "") for e in node.get("itemListElement", []))
    surface += " " + faq.get("name", "") + " " + faq.get("description", "")
    surface += " " + " ".join(q.get("name", "") for q in qs)
    surface += " " + html_text(re.search(r"<body>.*</body>", html, re.S).group(0))
    hits = [p for p in PRODUCTS if p in surface]
    r.ok(not hits, "겉 브랜딩(제목·설명·OG·메타·목록) 제품명 0건", ", ".join(hits) or "0건")

    llms_txt = LLMS.read_text(encoding="utf-8") if LLMS.exists() else ""
    r.ok(bool(llms_txt), "llms.txt 존재")
    llms_hits = [p for p in PRODUCTS if p in llms_txt]
    r.ok(not llms_hits, "llms.txt 제품명 0건", ", ".join(llms_hits) or "0건")

    # 8. GEO: llms.txt 정합성
    r.ok(llms_txt.startswith(f"# {SITE_NAME}"), "llms.txt 제목 줄")
    r.ok(BASE_URL in llms_txt, "llms.txt 사이트 주소")
    for p in people:
        r.ok(p["display"] in llms_txt and p["job_title"] in llms_txt, f"llms.txt 자문단 '{p['display']}' 실명·직함")
    linked = sum(1 for it in items if f"({BASE_URL}{QA_HASH_PREFIX}{it['id']})" in llms_txt)
    r.ok(linked == len(items), "llms.txt 사례별 링크 17개", f"{linked}건")
    missing = [it["title"] for it in items if it["title"] not in llms_txt]
    r.ok(not missing, "llms.txt 사례 제목 누락 없음", ", ".join(missing) or "0건")
    r.ok("수의사법" in llms_txt and "진단·처방" in llms_txt, "llms.txt 수의사법 안내")
    r.ok("100bagger" not in llms_txt.lower() and "퀀트" not in llms_txt, "llms.txt 무관 사업 미포함")

    # 9. robots.txt / sitemap.xml
    robots = ROBOTS.read_text(encoding="utf-8") if ROBOTS.exists() else ""
    r.ok(bool(robots), "robots.txt 존재")
    r.ok(re.search(r"^User-agent: \*\s*$", robots, re.M) is not None, "robots.txt User-agent: *")
    r.ok(re.search(r"^Allow: /\s*$", robots, re.M) is not None, "robots.txt Allow: /")
    r.ok(f"Sitemap: {BASE_URL}sitemap.xml" in robots, "robots.txt Sitemap 주소")
    r.ok(SITEMAP.exists(), "sitemap.xml 존재")
    if SITEMAP.exists():
        try:
            root = ET.fromstring(SITEMAP.read_text(encoding="utf-8"))
            ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            locs = [e.text for e in root.findall(".//sm:loc", ns)]
            lastmods = [e.text for e in root.findall(".//sm:lastmod", ns)]
            r.ok(True, "sitemap.xml 문법(XML 파싱)")
            r.ok(locs == [BASE_URL], "sitemap URL = canonical", ", ".join(locs))
            r.ok(all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or "") for d in lastmods), "sitemap lastmod 형식")
        except ET.ParseError as exc:
            r.ok(False, "sitemap.xml 문법(XML 파싱)", str(exc))

    # 10. 화면 마크업 정합성
    r.ok(html.count("<h1") == 1, "h1 1개")
    chip = re.search(r'id="archiveCountChip">(.*?)<', html)
    r.ok(chip is not None and str(len(items)) in chip.group(1), "누적 사례 수 표기 = 17", chip.group(1) if chip else "없음")
    summary = re.search(r'id="resultSummary"[^>]*>(.*?)<', html)
    r.ok(summary is not None and str(len(items)) in summary.group(1), "결과 요약 초기값 = 17", summary.group(1) if summary else "없음")
    ids = re.findall(r'\sid="([^"]+)"', html)
    dup = sorted({x for x in ids if ids.count(x) > 1})
    r.ok(not dup, "HTML id 중복 없음", ", ".join(dup) or "0건")
    app_js = (ROOT / "assets" / "app.js").read_text(encoding="utf-8")
    r.ok("'#c-'" in app_js, "app.js 사례별 해시(#c-) 생성")
    r.ok("hashchange" in app_js, "app.js 해시 변경 대응(공유 링크)")
    r.ok("qa-card__link" in app_js, "카드 제목이 실제 링크")
    return r.dump()


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    lastmod = None
    if "--lastmod" in flags:
        i = argv.index("--lastmod")
        lastmod = argv[i + 1]

    cmd = args[0] if args else "check"
    if cmd == "build":
        for line in build(lastmod):
            print("BUILD", line)
        if "--check" in flags:
            print()
            return check()
        return 0
    if cmd == "check":
        return check()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
