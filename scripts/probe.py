# -*- coding: utf-8 -*-
"""诊断工具：定位窗口、截屏、读屏文字，判断当前页面状态。

用于首次使用或页面改版后自检；输出的 PNG 可直接给人工核对。

用法:
    python probe.py                 # 默认窗口标题「汽水音乐」
    python probe.py --out ./probe
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import win_auto as wa
import ocr_win

REF_W, REF_H = 780, 1340
CLAIM_ZONE = (455, 55, 780, 150)
DIALOG_ZONE = (120, 560, 680, 920)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", default="汽水音乐")
    ap.add_argument("--out", default="probe")
    args = ap.parse_args()

    if not ocr_win.available():
        print("缺少 OCR 依赖，请先执行: python -m pip install winocr Pillow")
        return 1

    hwnd = wa.find_window(args.title)
    if not hwnd:
        print(f"未找到窗口「{args.title}」，请确认模拟器已打开且标题匹配")
        return 1

    l, t, w, h = wa.get_rect(hwnd)
    offs = wa.client_offset(hwnd)
    print(f"窗口句柄: {hwnd}")
    print(f"窗口位置: ({l},{t})  尺寸: {w}x{h}")
    print(f"客户区偏移: {offs}  缩放: x{w / REF_W:.3f} y{h / REF_H:.3f}")

    os.makedirs(args.out, exist_ok=True)
    bmp = os.path.join(args.out, "shot.bmp")
    wa.screenshot(hwnd, bmp)
    png = wa.bmp_to_png(bmp)
    img = wa.bmp_to_pil(bmp)

    sx, sy = w / REF_W, h / REF_H

    def sc(b):
        return (int(b[0] * sx), int(b[1] * sy), int(b[2] * sx), int(b[3] * sy))

    claim_txt, claim_lines = ocr_win.ocr(img, sc(CLAIM_ZONE), 2)
    dialog_txt, dialog_lines = ocr_win.ocr(img, sc(DIALOG_ZONE), 2)
    full_txt, full_lines = ocr_win.ocr(img, None, 1)

    print(f"\n右上角区文字: {claim_txt or '(空)'}")
    print(f"弹窗区文字  : {dialog_txt or '(空)'}")
    print(f"整屏文字    : {'/'.join(l['text'] for l in full_lines) or '(空)'}")

    print("\n推断状态:")
    if any(k in dialog_txt for k in ("免费听", "领取奖励", "再看")) or "坚持退出" in dialog_txt:
        print("  领奖弹窗 -> 应点「领取奖励」")
    elif "领取成功" in claim_txt:
        print("  可领取 -> 应点「领取成功 ×」的 ×")
    elif "说点什么" in full_txt or "送礼物" in full_txt:
        print("  直播间 -> 应点右上角 × 退出")
    elif "可领取" in full_txt or "广告" in full_txt:
        print("  广告播放中 -> 等待")
    else:
        print("  未知/过渡页面 -> 截图人工确认")

    print(f"\n截图: {os.path.abspath(png)}")
    print("若识别区域没框住文字，改 scripts/config.json 的 coords.claim_zone / dialog_zone")
    return 0


if __name__ == "__main__":
    sys.exit(main())
