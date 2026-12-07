# -*- coding: utf-8 -*-
"""Windows 窗口自动化底层封装（纯标准库，无需 pip 安装）

提供：按标题定位窗口、GDI 截屏、BMP 解析、像素统计、PostMessage 后台点击。
后台点击不会移动真实鼠标，也不抢占前台焦点。
"""
import ctypes
import ctypes.wintypes as wt
import struct
import time
import zlib

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

WINDOW_TITLE = "汽水音乐"


def find_window(title=WINDOW_TITLE):
    """按标题精确或模糊匹配可见窗口，返回 hwnd 或 None"""
    hwnd = user32.FindWindowW(None, title)
    if hwnd:
        return hwnd
    found = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def _cb(h, lp):
        if user32.IsWindowVisible(h):
            n = user32.GetWindowTextLengthW(h)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(h, buf, n + 1)
                if title in buf.value:
                    found.append(h)
        return True

    user32.EnumWindows(EnumProc(_cb), 0)
    return found[0] if found else None


def get_rect(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def client_offset(hwnd):
    """客户区原点相对窗口左上角的偏移（window 坐标 -> client 坐标需减去它）"""
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    l, t, _, _ = get_rect(hwnd)
    return pt.x - l, pt.y - t


def activate(hwnd):
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    try:
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass
    time.sleep(0.3)


def screenshot(hwnd, bmp_path):
    """截取窗口（含边框），保存为 24 位 BMP，返回 (宽, 高)"""
    l, t, w, h = get_rect(hwnd)
    hdc_win = user32.GetWindowDC(hwnd)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_win, w, h)
    old = gdi32.SelectObject(hdc_mem, hbmp)
    gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_win, 0, 0, 0x00CC0020)

    class BMIH(ctypes.Structure):
        _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                    ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                    ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32)]

    bmi = BMIH()
    bmi.biSize = ctypes.sizeof(BMIH)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 24
    bmi.biCompression = 0
    row_size = ((w * 3) + 3) & ~3
    bmi.biSizeImage = row_size * h
    buf = ctypes.create_string_buffer(bmi.biSizeImage)
    gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)

    with open(bmp_path, "wb") as f:
        f.write(struct.pack("<2sIHHI", b"BM", 54 + bmi.biSizeImage, 0, 0, 54))
        f.write(struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, bmi.biSizeImage, 0, 0, 0, 0))
        f.write(buf.raw)

    gdi32.SelectObject(hdc_mem, old)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(hwnd, hdc_win)
    return w, h


def load_bmp(path):
    """读取 24 位 BMP，返回 (data, offset, w, h, bpp, row_stride)"""
    with open(path, "rb") as f:
        data = f.read()
    off = struct.unpack("<I", data[10:14])[0]
    w = struct.unpack("<i", data[18:22])[0]
    h = abs(struct.unpack("<i", data[22:26])[0])
    bpp = struct.unpack("<H", data[28:30])[0] // 8
    row = ((w * bpp) + 3) & ~3
    return data, off, w, h, bpp, row


def count_colors(img, box, kind):
    """统计窗口坐标区域内指定颜色像素数。kind: 'white' | 'green' | 'red'"""
    data, off, w, h, bpp, row = img
    x0, y0, x1, y1 = box
    n = 0
    for y in range(max(0, y0), min(y1, h)):
        base = off + y * row
        for x in range(max(0, x0), min(x1, w)):
            i = base + x * bpp
            b, g, r = data[i], data[i + 1], data[i + 2]
            if kind == "white":
                if r > 200 and g > 200 and b > 200:
                    n += 1
            elif kind == "green":
                if g > 130 and r < 100 and b < 150 and g > r + 40 and g > b + 20:
                    n += 1
            elif kind == "red":
                if r > 180 and g < 100 and b < 110:
                    n += 1
    return n


def color_centroid(img, box, kind):
    """返回区域内指定颜色像素的中位坐标 (x, y)，无匹配返回 None。

    用于把固定点击点改为“按实际像素定位按钮中心”，避免版式变化导致点到热区。
    """
    data, off, w, h, bpp, row = img
    x0, y0, x1, y1 = box
    xs, ys = [], []
    for y in range(max(0, y0), min(y1, h)):
        base = off + y * row
        for x in range(max(0, x0), min(x1, w)):
            i = base + x * bpp
            b, g, r = data[i], data[i + 1], data[i + 2]
            ok = False
            if kind == "white":
                ok = r > 200 and g > 200 and b > 200
            elif kind == "green":
                ok = g > 130 and r < 100 and b < 150 and g > r + 40 and g > b + 20
            elif kind == "red":
                ok = r > 180 and g < 100 and b < 110
            if ok:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    xs.sort()
    ys.sort()
    return xs[len(xs) // 2], ys[len(ys) // 2]


def rightmost_white_cluster(img, box, min_col=2, max_width=32):
    """取区域内最右侧「白色像素簇」的中心坐标 (x, y)。

    用于定位「领取成功 ×」中的 × 图标：× 是系统级关闭控件，点击它不会触发
    广告画面上的「进入直播间」热区，比点文字更安全。簇过宽（可能是文字）时返回 None。
    """
    data, off, w, h, bpp, row = img
    x0, y0, x1, y1 = box
    x1 = min(x1, w)
    y1 = min(y1, h)
    if x1 <= x0 or y1 <= y0:
        return None
    n = x1 - x0
    col = [0] * n
    for y in range(y0, y1):
        base = off + y * row
        for x in range(x0, x1):
            i = base + x * bpp
            b, g, r = data[i], data[i + 1], data[i + 2]
            if r > 200 and g > 200 and b > 200:
                col[x - x0] += 1
    right = -1
    for i in range(n - 1, -1, -1):
        if col[i] >= min_col:
            right = i
            break
    if right < 0:
        return None
    left = right
    while left - 1 >= 0 and col[left - 1] >= min_col:
        left -= 1
    if right - left + 1 > max_width:
        return None
    ys = []
    for y in range(y0, y1):
        base = off + y * row
        for x in range(x0 + left, x0 + right + 1):
            i = base + x * bpp
            b, g, r = data[i], data[i + 1], data[i + 2]
            if r > 200 and g > 200 and b > 200:
                ys.append(y)
    ys.sort()
    cy = ys[len(ys) // 2] if ys else (y0 + y1) // 2
    return x0 + (left + right) // 2, cy


def template_match_score(img, box, pts, max_shift=4, thr=185):
    """用「白点集合」与当前画面做平移匹配，返回 0~1 相似度。

    pts 为模板白点的相对坐标（基准坐标系）。用于识别「领取成功 ×」这串文字：
    广告页命中率接近 1.0，直播间画面再白也只有 0.1~0.3，能彻底避免把直播间
    的人气值、× 图标误认成领取按钮。
    """
    data, off, w, h, bpp, row = img
    x0, y0, x1, y1 = box
    n = len(pts)
    if n == 0:
        return 0.0
    if x1 <= x0 or y1 <= y0 or x1 > w or y1 > h:
        return 0.0
    best = 0.0
    for dy in range(-max_shift, max_shift + 1):
        for dx in range(-max_shift, max_shift + 1):
            hit = 0
            for px, py in pts:
                x = x0 + px + dx
                y = y0 + py + dy
                if 0 <= x < w and 0 <= y < h:
                    i = off + y * row + x * bpp
                    if data[i] > thr and data[i + 1] > thr and data[i + 2] > thr:
                        hit += 1
            s = hit / n
            if s > best:
                best = s
    return best


def post_click(hwnd, win_x, win_y, offs=None):
    """以窗口坐标发送后台左键点击（内部换算为客户区坐标）"""
    if offs is None:
        offs = client_offset(hwnd)
    cx, cy = int(win_x - offs[0]), int(win_y - offs[1])
    lparam = (cy << 16) | (cx & 0xFFFF)
    user32.PostMessageW(hwnd, 0x0200, 0, lparam)   # WM_MOUSEMOVE
    time.sleep(0.08)
    user32.PostMessageW(hwnd, 0x0201, 0x0001, lparam)  # WM_LBUTTONDOWN
    time.sleep(0.08)
    user32.PostMessageW(hwnd, 0x0202, 0, lparam)   # WM_LBUTTONUP


def bmp_to_pil(bmp_path):
    """把 24 位 BMP 读成 PIL.Image（供 OCR 使用），需要 Pillow"""
    from PIL import Image
    data, off, w, h, bpp, row = load_bmp(bmp_path)
    return Image.frombytes("RGB", (w, h), data[off:off + row * h], "raw", "BGR", row, 1)


def bmp_to_png(bmp_path, png_path=None):
    """把 24 位 BMP 转成 PNG（便于人工/视觉模型查看）"""
    data, off, w, h, bpp, row = load_bmp(bmp_path)
    rows = []
    for y in range(h):
        px = bytearray(data[off + y * row: off + y * row + w * bpp])
        for x in range(w):
            px[x * 3], px[x * 3 + 2] = px[x * 3 + 2], px[x * 3]
        rows.append(b"\x00" + bytes(px))

    def chunk(t, d):
        c = t + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(b"".join(rows), 6))
           + chunk(b"IEND", b""))
    if png_path is None:
        png_path = bmp_path.rsplit(".", 1)[0] + ".png"
    with open(png_path, "wb") as f:
        f.write(png)
    return png_path
