# -*- coding: utf-8 -*-
"""Windows 自带 OCR（Windows.Media.Ocr）封装 —— 直接读页面文字判断状态。

相比像素/模板判定，文字判定不受广告画面配色、直播间杂色影响。
需要:  python -m pip install winocr Pillow

注意：不要直接调用 winocr.recognize_pil_sync —— 它内部每次 asyncio.run()
新建并销毁事件循环，连续调用约 50 秒后 socketpair/句柄耗尽，进程会直接
崩溃（无 traceback，退出码 127）。这里改为复用同一个事件循环与 OCR 引擎。
"""
import asyncio

_loop = None
_engines = {}


def available():
    try:
        import winocr  # noqa: F401
        from PIL import Image  # noqa: F401
        from winrt.windows.media.ocr import OcrEngine  # noqa: F401
        return True
    except Exception:
        return False


def _get_loop():
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop


def _get_engine(lang):
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine
    if lang not in _engines:
        _engines[lang] = OcrEngine.try_create_from_language(Language(lang))
    return _engines[lang]


async def _await_op(op):
    return await op


def _recognize(img, lang):
    from winrt.windows.storage.streams import DataWriter
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat

    if img.mode != "RGBA":
        img = img.convert("RGBA")
    writer = DataWriter()
    writer.write_bytes(img.tobytes())
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.RGBA8, img.width, img.height)
    engine = _get_engine(lang)
    return _get_loop().run_until_complete(_await_op(engine.recognize_async(bitmap)))


def ocr(img, box=None, scale=2, lang="zh-Hans"):
    """对 PIL 图像（或其中 box 区域）做 OCR，返回 (去空格文本, 行列表)。

    行列表元素: {"text","x","y","x0","y0","x1","y1"}，坐标为原图像素坐标。
    """
    from PIL import Image

    ox, oy = 0, 0
    crop = img
    if box:
        ox, oy = box[0], box[1]
        crop = img.crop(box)
    if scale and scale != 1:
        crop = crop.resize((int(crop.width * scale), int(crop.height * scale)), Image.LANCZOS)

    result = _recognize(crop, lang)

    lines = []
    for ln in result.lines:
        words = list(ln.words or [])
        if not words:
            continue
        xs = [w.bounding_rect.x for w in words]
        ys = [w.bounding_rect.y for w in words]
        x2 = [w.bounding_rect.x + w.bounding_rect.width for w in words]
        y2 = [w.bounding_rect.y + w.bounding_rect.height for w in words]
        x0, y0, x1, y1 = min(xs), min(ys), max(x2), max(y2)
        lines.append({
            "text": ln.text.replace(" ", ""),
            "x": ox + (x0 + x1) / 2 / scale,
            "y": oy + (y0 + y1) / 2 / scale,
            "x0": ox + x0 / scale,
            "y0": oy + y0 / scale,
            "x1": ox + x1 / scale,
            "y1": oy + y1 / scale,
        })
    return "".join(l["text"] for l in lines), lines


def find(lines, *keys):
    """返回第一个文本包含任一关键字的行。"""
    for l in lines:
        for k in keys:
            if k in l["text"]:
                return l
    return None


def has(lines, *keys):
    return find(lines, *keys) is not None
