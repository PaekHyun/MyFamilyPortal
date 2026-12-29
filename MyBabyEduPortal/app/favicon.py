"""favicon.ico — 브라우저가 자동으로 요청하는 파비콘.

루트 404는 기능 오류가 아니라 '아이콘 파일이 없다'는 뜻이므로,
아주 작은 아이콘을 코드로 만들어 제공한다.
"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import Response

router = APIRouter()


def _ico_bytes() -> bytes:
    """32x32 파랑 원 + 집 모양 ICO 생성(Pillow 사용)."""
    import io
    from PIL import Image, ImageDraw

    size = 32
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, size - 3, size - 3), fill=(80, 130, 200, 255))
    d.polygon([(8, 18), (16, 9), (24, 18)], fill=(255, 255, 255, 255))
    d.rectangle((10, 18, 22, 25), fill=(255, 255, 255, 255))
    d.rectangle((14, 20, 18, 25), fill=(80, 130, 200, 255))
    buf = io.BytesIO()
    img.save(buf, format="ICO", sizes=[(16, 16), (32, 32)])
    return buf.getvalue()


_ICON = None


@router.get("/favicon.ico")
def favicon():
    global _ICON
    if _ICON is None:
        _ICON = _ico_bytes()
    return Response(content=_ICON, media_type="image/x-icon",
                    headers={"Content-Length": str(len(_ICON)),
                             "Cache-Control": "max-age=86400"})
