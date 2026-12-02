"""앱 아이콘 생성 (web/public/icons/favicon.svg 와 같은 디자인)

검정 바탕 + 주황 WC 네모 + 흰 화살표(하차). PWA / iOS / Android 아이콘을 한 번에 만든다.
실행: python scripts/make_icons.py   (Pillow 필요)
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
INK = (17, 20, 24, 255)
ORANGE = (255, 106, 19, 255)
WHITE = (255, 255, 255, 255)
SS = 4  # 4배로 그린 뒤 줄여서 가장자리를 부드럽게


def _font(px):
    for name in ("arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default()


def draw(size, *, bg="rounded", scale=1.0):
    """bg: rounded(둥근 네모) | square(꽉 찬 네모) | circle | none(투명, 안드로이드 전경)
    scale: 마크 크기 (마스커블·안드로이드 안전영역용으로 줄일 때)"""
    S = size * SS
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if bg == "rounded":
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=S * 14 / 64, fill=INK)
    elif bg == "square":
        d.rectangle([0, 0, S, S], fill=INK)
    elif bg == "circle":
        d.ellipse([0, 0, S - 1, S - 1], fill=INK)

    u = S / 64 * scale                 # 64칸 격자 1칸
    off = (S - 64 * u) / 2             # 가운데 정렬

    def p(x, y):
        return (off + (x + 2) * u, off + (y - 2) * u)   # 마크 묶음(14~46, 14~54)을 가운데로

    # 주황 WC 네모
    d.rounded_rectangle([*p(14, 14), *p(36, 36)], radius=6 * u, fill=ORANGE)
    f = _font(int(9.5 * u))
    cx, cy = p(25, 25)
    d.text((cx, cy), "WC", font=f, fill=WHITE, anchor="mm")
    # 흰 화살표 (내리는 방향)
    w = int(4.2 * u)
    d.line([p(18, 47), p(45, 47)], fill=WHITE, width=w)
    d.line([p(38, 40), p(46, 47), p(38, 54)], fill=WHITE, width=w, joint="curve")
    for pt in (p(18, 47), p(38, 40), p(38, 54)):  # 둥근 끝
        r = w / 2
        d.ellipse([pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r], fill=WHITE)
    return im.resize((size, size), Image.LANCZOS)


def save(im, path, *, rgb=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if rgb:  # iOS 앱 아이콘은 투명 금지
        flat = Image.new("RGB", im.size, INK[:3])
        flat.paste(im, mask=im.split()[3])
        im = flat
    im.save(path, optimize=True)
    print("saved", path.relative_to(ROOT))


def main():
    icons = WEB / "public" / "icons"
    save(draw(192), icons / "icon-192.png")
    save(draw(512), icons / "icon-512.png")
    save(draw(1024), icons / "icon-1024.png")
    save(draw(512, bg="square", scale=0.8), icons / "icon-maskable-512.png")   # 안전영역 80%
    save(draw(180, bg="square"), icons / "apple-touch-icon.png", rgb=True)

    ios = WEB / "ios" / "App" / "App" / "Assets.xcassets" / "AppIcon.appiconset" / "AppIcon-512@2x.png"
    if ios.parent.exists():
        save(draw(1024, bg="square"), ios, rgb=True)

    res = WEB / "android" / "app" / "src" / "main" / "res"
    if res.exists():
        for dpi, n in {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}.items():
            save(draw(n), res / f"mipmap-{dpi}" / "ic_launcher.png")
            save(draw(n, bg="circle", scale=0.92), res / f"mipmap-{dpi}" / "ic_launcher_round.png")
            # 적응형 아이콘 전경: 108dp 캔버스 중 가운데 66dp만 항상 보임 -> 마크를 61%로
            save(draw(int(n * 108 / 48), bg="none", scale=0.61), res / f"mipmap-{dpi}" / "ic_launcher_foreground.png")
        bgxml = res / "values" / "ic_launcher_background.xml"
        bgxml.write_text('<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
                         '    <color name="ic_launcher_background">#111418</color>\n</resources>\n', encoding="utf-8")
        print("saved", bgxml.relative_to(ROOT))


if __name__ == "__main__":
    main()
