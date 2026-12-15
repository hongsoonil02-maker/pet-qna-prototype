#!/usr/bin/env python3
"""닥터펫 Q&A — 공유 카드(OG) 이미지·홈화면 아이콘 생성.

  python3 scripts/make_brand_images.py

결과물
  assets/og-image.png         1200x630  (Open Graph / Twitter Card 공유 카드)
  assets/apple-touch-icon.png  180x180  (iOS 홈화면 아이콘)

브랜드 색·문구가 바뀌면 이 파일의 상수를 고쳐 다시 실행한다.
(브랜드 원칙: 겉 이미지에도 제품명은 넣지 않는다 — 파보겔·몬스멕타 등 0건)
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"

EMERALD = (14, 92, 74)      # --emerald #0E5C4A
EMERALD_D = (9, 64, 51)
MINT = (63, 174, 135)       # #3FAE87
CREAM = (250, 247, 240)     # #FAF7F0
CREAM_2 = (214, 235, 226)

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size)


def draw_paw(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, color) -> None:
    """favicon(SVG)과 같은 모양의 발바닥 마크."""
    s = scale
    # 발가락 3개
    for dx, dy in ((-0.75, -0.15), (0.0, -0.45), (0.75, -0.15)):
        w, h = 0.30 * s, 0.38 * s
        draw.ellipse(
            [cx + dx * s - w / 2, cy + dy * s - h / 2, cx + dx * s + w / 2, cy + dy * s + h / 2],
            fill=color,
        )
    # 발바닥
    w, h = 1.55 * s, 1.30 * s
    draw.ellipse([cx - w / 2, cy + 0.30 * s, cx + w / 2, cy + 0.30 * s + h], fill=color)


def make_og_image() -> Path:
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), EMERALD)
    draw = ImageDraw.Draw(img, "RGBA")

    # 장식: 오른쪽 아래 큰 원, 오른쪽 위 작은 원
    draw.ellipse([W - 330, H - 250, W + 180, H + 260], fill=(*MINT, 38))
    draw.ellipse([W - 210, 60, W - 90, 180], fill=(*CREAM, 22))

    # 좌측 상단 발바닥 + 브랜드
    draw_paw(draw, 118, 96, 46, CREAM)

    x = 96
    draw.text((x, 176), "닥터펫 Q&A", font=font(96), fill=CREAM, stroke_width=2, stroke_fill=CREAM)
    draw.text((x + 4, 316), "반려동물 건강 상담 · 보호자를 위한 질문과 답변", font=font(40), fill=CREAM_2)
    draw.text(
        (x + 4, 380),
        "하남사랑동물병원 김동준 원장 · 자문 수의사진 5인",
        font=font(38),
        fill=CREAM,
    )

    draw.line([(x + 4, 460), (x + 604, 460)], fill=(*CREAM_2, 120), width=2)
    draw.text(
        (x + 4, 486),
        "상담 사례 17건 · 영업일 1일 이내 답변 목표",
        font=font(30),
        fill=CREAM_2,
    )
    draw.text(
        (x + 4, 532),
        "진단·처방이 아닌 참고용 건강 가이드 (수의사법 준수)",
        font=font(28),
        fill=(*CREAM_2, 220),
    )

    out = ASSETS / "og-image.png"
    img.save(out, "PNG", optimize=True)
    return out


def make_touch_icon() -> Path:
    S = 180
    img = Image.new("RGB", (S, S), EMERALD)
    draw = ImageDraw.Draw(img, "RGBA")
    draw_paw(draw, S // 2, S // 2 - 12, 46, CREAM)
    out = ASSETS / "apple-touch-icon.png"
    img.save(out, "PNG", optimize=True)
    return out


if __name__ == "__main__":
    for path in (make_og_image(), make_touch_icon()):
        print("wrote", path.relative_to(ROOT), path.stat().st_size, "bytes")
