"""앱 아이콘(icon.ico, icon.png) 생성: python src\\make_icon.py"""
import math
import os

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
S = 1024  # 그리기 해상도


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def rounded_mask(size, box, r):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle(box, r, fill=255)
    return m


def arc_arrow(d, cx, cy, r, a0, a1, width, color):
    """a0→a1(도) 방향의 굵은 원호 + 끝 화살촉."""
    lo, hi = min(a0, a1), max(a0, a1)
    d.arc((cx - r - width / 2, cy - r - width / 2, cx + r + width / 2, cy + r + width / 2), lo, hi,
          fill=color, width=width)
    # 화살촉
    a = math.radians(a1)
    tip_dir = 1 if a1 > a0 else -1
    tx, ty = cx + r * math.cos(a), cy + r * math.sin(a)
    tang = (-math.sin(a) * tip_dir, math.cos(a) * tip_dir)
    norm = (math.cos(a), math.sin(a))
    L, W = width * 1.9, width * 1.35
    p1 = (tx + tang[0] * L, ty + tang[1] * L)
    p2 = (tx + norm[0] * W - tang[0] * width * 0.2, ty + norm[1] * W - tang[1] * width * 0.2)
    p3 = (tx - norm[0] * W - tang[0] * width * 0.2, ty - norm[1] * W - tang[1] * width * 0.2)
    d.polygon([p1, p2, p3], fill=color)


def make():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # 1) 배경: 파란 그라데이션 둥근 사각형
    bg = Image.new("RGBA", (S, S))
    top, bot = (45, 125, 255), (10, 45, 120)
    for y in range(S):
        ImageDraw.Draw(bg).line([(0, y), (S, y)], fill=lerp(top, bot, y / S) + (255,))
    pad = 40
    img.paste(bg, (0, 0), rounded_mask((S, S), (pad, pad, S - pad, S - pad), 200))
    d = ImageDraw.Draw(img)

    # 배경 위 옅은 모눈 (청사진 느낌)
    grid = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for x in range(pad, S - pad, 64):
        gd.line([(x, pad), (x, S - pad)], fill=(255, 255, 255, 22), width=3)
        gd.line([(pad, x), (S - pad, x)], fill=(255, 255, 255, 22), width=3)
    img.alpha_composite(Image.composite(grid, Image.new("RGBA", (S, S), (0, 0, 0, 0)),
                                        rounded_mask((S, S), (pad, pad, S - pad, S - pad), 200)))

    # 2) 도면 용지 (그림자 + 흰 종이 + 접힌 귀퉁이)
    x0, y0, x1, y1, fold = 200, 150, 760, 840, 150
    sheet = [(x0, y0), (x1 - fold, y0), (x1, y0 + fold), (x1, y1), (x0, y1)]
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).polygon([(x + 18, y + 26) for x, y in sheet], fill=(0, 0, 0, 110))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(22)))
    d = ImageDraw.Draw(img)
    d.polygon(sheet, fill=(255, 255, 255, 255))
    d.polygon([(x1 - fold, y0), (x1 - fold, y0 + fold), (x1, y0 + fold)], fill=(200, 216, 240, 255))

    # 3) 용지 안의 부품 도면 (판금 형상 + 구멍 + 치수선)
    ink = (20, 70, 170, 255)
    lw = 22
    px0, py0, px1, py1 = 285, 330, 650, 640
    d.rounded_rectangle((px0, py0, px1, py1), 26, outline=ink, width=lw)
    cx, cy, r = (px0 + px1) // 2, (py0 + py1) // 2, 70
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=ink, width=lw)
    # 중심선
    cl = (230, 90, 60, 255)
    d.line([(cx - 130, cy), (cx + 130, cy)], fill=cl, width=8)
    d.line([(cx, cy - 130), (cx, cy + 130)], fill=cl, width=8)
    # 모서리 구멍 4개
    for hx, hy in ((px0 + 55, py0 + 55), (px1 - 55, py0 + 55), (px0 + 55, py1 - 55), (px1 - 55, py1 - 55)):
        d.ellipse((hx - 18, hy - 18, hx + 18, hy + 18), fill=ink)
    # 치수선 (아래)
    dy = 725
    d.line([(px0, py1 + 25), (px0, dy + 25)], fill=ink, width=8)
    d.line([(px1, py1 + 25), (px1, dy + 25)], fill=ink, width=8)
    d.line([(px0 + 10, dy), (px1 - 10, dy)], fill=ink, width=10)
    for xx, s in ((px0, 1), (px1, -1)):
        d.polygon([(xx, dy), (xx + 45 * s, dy - 18), (xx + 45 * s, dy + 18)], fill=ink)
    # 제목칸 줄
    d.line([(x0 + 60, 225), (x0 + 300, 225)], fill=(150, 170, 200, 255), width=14)

    # 4) 변환 뱃지: 주황 원 + 양방향 회전 화살표
    bx, by, br = 745, 760, 200
    badge_sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(badge_sh).ellipse((bx - br + 10, by - br + 22, bx + br + 10, by + br + 22), fill=(0, 0, 0, 120))
    img.alpha_composite(badge_sh.filter(ImageFilter.GaussianBlur(18)))
    badge = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(badge)
    bd.ellipse((bx - br, by - br, bx + br, by + br), fill=(255, 128, 40, 255))
    hl = Image.new("RGBA", (S, S), (0, 0, 0, 0))  # 위쪽 하이라이트
    ImageDraw.Draw(hl).ellipse((bx - br * 0.8, by - br * 0.95, bx + br * 0.8, by + br * 0.2), fill=(255, 200, 90, 120))
    hl = hl.filter(ImageFilter.GaussianBlur(30))
    badge.alpha_composite(hl)
    badge.putalpha(Image.composite(badge.getchannel("A"), Image.new("L", (S, S), 0),
                                   rounded_mask((S, S), (bx - br, by - br, bx + br, by + br), br)))
    img.alpha_composite(badge)
    d = ImageDraw.Draw(img)
    d.ellipse((bx - br, by - br, bx + br, by + br), outline=(255, 255, 255, 255), width=16)
    white = (255, 255, 255, 255)
    arc_arrow(d, bx, by, 105, 200, 330, 34, white)
    arc_arrow(d, bx, by, 105, 20, 150, 34, white)

    return img


def main():
    big = make()
    out_png = os.path.join(HERE, "icon.png")
    big.resize((256, 256), Image.LANCZOS).save(out_png)
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    big.resize((256, 256), Image.LANCZOS).save(os.path.join(HERE, "icon.ico"),
                                                sizes=[(s, s) for s in sizes])
    # 미리보기 (여러 크기 나란히)
    prev = Image.new("RGBA", (256 + 128 + 64 + 48 + 32 + 16 + 70, 270), (240, 240, 240, 255))
    x = 10
    for s in (256, 128, 64, 48, 32, 16):
        prev.alpha_composite(big.resize((s, s), Image.LANCZOS), (x, 10))
        x += s + 10
    prev.save(os.path.join(HERE, "icon_preview.png"))
    print("완료")


if __name__ == "__main__":
    main()
