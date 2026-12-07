# -*- coding: utf-8 -*-
"""汽水音乐「看广告领VIP天数」自动领取循环（OCR 文字识别 + Windows 后台点击）

用法:
    python auto_claim.py                       # 启动循环（Ctrl+C 或建 STOP 文件退出）
    python auto_claim.py --once --dry-run      # 只检测一次页面状态并打印，不点击
    python auto_claim.py --interval 2          # 检测间隔（秒）

判定方式:
    直接读屏幕文字（Windows.Media.Ocr），不再依赖像素/模板：
      右上角读到「领取成功」      -> 点击其中的 ×
      中间读到「再看N个视频」弹窗  -> 点击弹窗按钮
      读不到领取文字、出现「说点什么/关注」 -> 直播间，点右上角 ×
      读到「广告 / 反馈」         -> 广告播放中，等待
      其余                        -> 未知页，超时后点 × / 返回
"""
import argparse
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import win_auto as wa
import ocr_win

# ---- 基准坐标：窗口 780x1340 时实测 ----
REF_W, REF_H = 780, 1340
BASE = {
    "claim_zone":  (455, 55, 780, 150),    # 右上角「广告 / 反馈 / 领取成功 ×」区域
    "claim_click": (600, 107),             # 兜底点击点
    "dialog_zone": (120, 560, 680, 920),   # 弹窗文字区域
    "dialog_box":  (200, 700, 560, 860),   # 弹窗大按钮像素区（白底校验）
    "dialog_click": (367, 753),            # 兜底按钮点
    "live_x":      (691, 90),              # 直播间右上角 ×
    "back":        (22, 20),               # 左上角返回键
}
TH = {
    "dialog_px": 2500,      # 弹窗按钮像素下限
    "dialog_bg": 12000,     # 弹窗区白底像素下限
    "stuck_rounds": 3,      # 同一状态连续点击无变化次数上限
    "unknown_ticks": 4,     # 无任何特征轮数后开始尝试退出
}
CLAIM_KEY = "领取成功"
TIMER_RE = re.compile(r"\d+\s*[sS秒]")  # 「33s」「33秒」这类倒计时文本
LIVE_KEYS = ("说点什么", "送礼物", "在线观看", "人气榜", "直播间", "直播中")
AD_KEYS = ("广告", "反馈")


def load_config():
    cfg, th = dict(BASE), dict(TH)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if os.path.exists(path):
        try:
            import json
            user = json.load(open(path, encoding="utf-8"))
            for k, v in (user.get("coords") or {}).items():
                if k in cfg:
                    cfg[k] = tuple(v)
            th.update(user.get("thresholds") or {})
        except Exception as e:
            print(f"[warn] 读取 config.json 失败: {e}")
    return cfg, th


class Runner:
    def __init__(self, args):
        self.args = args
        self.coords, self.th = load_config()
        self.log_path = args.log
        self.round = 0
        self.sx = self.sy = 1.0
        self.offs = (0, 0)
        self.unknown_ticks = 0
        self.last_sig = None
        self.same_count = 0
        self.ocr_ok = ocr_win.available()
        self.claim_text = ""
        self.dialog_text = ""
        self.dialog_lines = []
        self.full_text = ""

    # ---------- 基础 ----------
    def log(self, msg):
        line = time.strftime("[%H:%M:%S] ") + msg
        print(line, flush=True)
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def scale(self, box):
        return (int(box[0] * self.sx), int(box[1] * self.sy),
                int(box[2] * self.sx), int(box[3] * self.sy))

    def click(self, hwnd, pt):
        wa.post_click(hwnd, int(pt[0] * self.sx), int(pt[1] * self.sy), self.offs)

    def click_px(self, hwnd, pt):
        wa.post_click(hwnd, int(pt[0]), int(pt[1]), self.offs)

    def shot(self, hwnd):
        """截屏，返回 (像素原图, PIL 图像)"""
        wa.screenshot(hwnd, self.args.shot)
        raw = wa.load_bmp(self.args.shot)
        return raw, wa.bmp_to_pil(self.args.shot)

    # ---------- 识别 ----------
    def read_screen(self, img):
        """先读中间弹窗区，再读右上角；都没命中才全屏读一次判断页面类型。

        弹窗出现时右上角的「领取成功 ×」仍然在，所以弹窗必须优先判断，
        否则会去点 × 而错过「领取奖励」。
        """
        self.dialog_text, self.dialog_lines = ocr_win.ocr(
            img, self.scale(self.coords["dialog_zone"]), 2)
        self.claim_text, claim_lines = ocr_win.ocr(
            img, self.scale(self.coords["claim_zone"]), 2)
        self.claim_lines = claim_lines
        self.full_lines = []
        if self.is_dialog() or CLAIM_KEY in self.claim_text.replace(" ", ""):
            self.full_text = ""
            return
        self.full_text, self.full_lines = ocr_win.ocr(img, None, 1)

    def is_dialog(self):
        t = (self.dialog_text or "").replace(" ", "")
        return ("免费听" in t) or ("领取奖励" in t) or ("再看" in t and "视频" in t) \
            or ("坚持退出" in t)

    def is_claim(self):
        """真的可领取：文案为「领取成功 ×」。

        倒计时阶段屏幕上是「N秒后可领取奖励 ×」，OCR 常把后半段识别成
        「…丨领取成」，若不排除会在广告播完前就点 ×，白白浪费一轮广告。
        """
        t = self.claim_text.replace(" ", "")
        if "可领取" in t or TIMER_RE.search(t):
            return False
        return (CLAIM_KEY in t) or ("领取成" in t) or ("领取" in t and "成功" in t)

    def claim_point(self):
        """「领取成功 ×」中 × 的位置：取该行文字最右端内侧。"""
        for l in getattr(self, "claim_lines", []):
            if "领取" in l["text"] or "成功" in l["text"]:
                x = l["x1"] - max(10, (l["x1"] - l["x0"]) * 0.08)
                return (x, l["y"])
        return self.coords["claim_click"]

    def find_dialog_btn(self, img):
        """弹窗按钮位置：优先用 OCR 识别出的按钮行，其次用颜色质心兜底。"""
        for l in getattr(self, "dialog_lines", []):
            if any(k in l["text"] for k in ("领取奖励", "立即领取", "领取", "继续观看")):
                return (l["x"], l["y"])
        for l in getattr(self, "full_lines", []):
            if any(k in l["text"] for k in ("领取奖励", "立即领取", "领取", "继续观看")):
                if l["y"] > 400:
                    return (l["x"], l["y"])
        box = self.scale(self.coords["dialog_box"])
        bg = wa.count_colors(img, box, "white")
        g = wa.count_colors(img, box, "green")
        r = wa.count_colors(img, box, "red")
        if bg > self.th["dialog_bg"] and max(g, r) > self.th["dialog_px"]:
            return wa.color_centroid(img, box, "green" if g >= r else "red")
        return None

    # ---------- 主循环 ----------
    def run(self):
        a = self.args
        if not self.ocr_ok:
            self.log("缺少 OCR 依赖，请先执行: python -m pip install winocr Pillow")
            return
        self.log(f"自动循环启动(文字识别) | 标题={a.title} 间隔={a.interval}s")
        while True:
            if os.path.exists(a.stop):
                os.remove(a.stop)
                self.log("检测到 STOP 文件，退出")
                return
            if os.path.exists(a.pause):
                if not getattr(self, "_paused", False):
                    self.log("已暂停（PAUSE 文件存在）")
                    self._paused = True
                time.sleep(a.interval)
                continue
            if getattr(self, "_paused", False):
                self.log("PAUSE 文件已删除，恢复运行")
                self._paused = False

            hwnd = wa.find_window(a.title)
            if not hwnd:
                self.log(f"未找到窗口「{a.title}」，5 秒后重试")
                time.sleep(5)
                continue
            _, _, w, h = wa.get_rect(hwnd)
            self.sx, self.sy = w / REF_W, h / REF_H
            self.offs = wa.client_offset(hwnd)

            try:
                raw, img = self.shot(hwnd)
                t0 = time.time()
                self.read_screen(img)
                state = self.classify(raw)
                cost = int((time.time() - t0) * 1000)
            except Exception as e:
                self.log(f"识别失败: {e}")
                time.sleep(2)
                continue

            self.log(f"页面={state}  [{cost}ms]  右上={self.claim_text or '-'}  "
                     f"弹窗={self.dialog_text or '-'}  "
                     f"全文={'/'.join(l['text'] for l in getattr(self, 'full_lines', [])[:5]) or '-'}")
            if a.dry_run:
                return
            try:
                self.step(hwnd, state, raw)
            except Exception as e:
                self.log(f"动作异常: {e}")
            if a.once:
                return
            time.sleep(a.interval)

    def classify(self, raw):
        if self.is_dialog():
            return "dialog"
        if self.is_claim():
            return "claim"
        full = self.full_text or ""
        # 直播间铁证：底部输入框「说点什么」/ 礼物按钮。广告页永远不会出现，
        # 因此这一条要先于「广告」判断，避免直播间被当成广告页死等。
        if "说点什么" in full or "送礼物" in full:
            return "live"
        # 「N秒后可领取奖励」是广告倒计时独有的文案，优先于其它关键词，
        # 避免广告画面里恰好出现「关注/直播间/直播中」等字样时被误判成直播间。
        if "可领取" in full or ("秒后" in full and "领取" in full):
            return "playing"
        # 「广告」标签只在广告页顶部出现（直播间左上角是头像），是最稳的正向特征。
        if "广告" in full:
            return "playing"
        if any(k in full for k in LIVE_KEYS):
            return "live"
        if any(k in full for k in AD_KEYS):
            return "playing"
        # 右上角已有「领取」或倒计时字样：仍在广告页，只是还没到可点状态。
        # 这类页面若判成 unknown 会累积计数后误点 ×，提前关掉广告。
        if "领取" in self.claim_text or TIMER_RE.search(self.claim_text):
            return "playing"
        return "unknown"

    def step(self, hwnd, state, raw):
        if state == "claim":
            self.unknown_ticks = 0
            sig = ("claim", self.claim_text)
            if sig == self.last_sig:
                self.same_count += 1
            else:
                self.same_count = 0
                self.last_sig = sig
            if self.same_count >= self.th["stuck_rounds"]:
                self.log(f"连续 {self.same_count + 1} 次点击无变化 -> 等待 3 秒后重试")
                self.same_count = 0
                time.sleep(3)
                return
            self.round += 1
            pt = self.claim_point()
            self.log(f"[{self.round}] 读到「{self.claim_text}」-> 点击 × @({int(pt[0])},{int(pt[1])})")
            self.click_px(hwnd, pt)
            time.sleep(1.2)
            self.verify(hwnd)
            return

        if state == "dialog":
            self.unknown_ticks = 0
            pt = self.find_dialog_btn(raw)
            if pt:
                self.round += 1
                self.log(f"[{self.round}] 弹窗 -> 点击领取按钮 @({int(pt[0])},{int(pt[1])})")
                self.click_px(hwnd, pt)
                time.sleep(2)
            else:
                self.log("识别到弹窗文字但没定位到按钮 -> 点兜底位置")
                self.click(hwnd, self.coords["dialog_click"])
                time.sleep(2)
            self.last_sig = None
            self.same_count = 0
            return

        if state == "live":
            self.unknown_ticks = 0
            self.log("识别到直播间特征 -> 点右上角 × 退出")
            self.click(hwnd, self.coords["live_x"])
            self.last_sig = None
            self.same_count = 0
            time.sleep(2)
            return

        if state == "playing":
            self.unknown_ticks = 0
            return

        # unknown
        self.unknown_ticks += 1
        if self.unknown_ticks == self.th["unknown_ticks"]:
            self.log(f"连续 {self.unknown_ticks} 次无任何文字特征 -> 点右上角 ×")
            self.click(hwnd, self.coords["live_x"])
            time.sleep(2)
        elif self.unknown_ticks >= self.th["unknown_ticks"] * 2:
            self.log("× 仍无效 -> 点左上角返回键")
            self.click(hwnd, self.coords["back"])
            self.unknown_ticks = 0
            time.sleep(2)

    def verify(self, hwnd):
        """点击后快速复核：若已不是可领取页且没进弹窗/新广告，视为误触，点 × 退出。"""
        for i in range(2):
            _, img = self.shot(hwnd)
            self.read_screen(img)
            if self.is_dialog() or self.is_claim():
                return
            full = self.full_text or ""
            if any(k in full for k in AD_KEYS):
                return
            if i == 0:
                time.sleep(0.8)
                continue
            self.log(f"点击后页面异常(全文={full[:40] or '空'}) -> 疑似误入落地页/直播间，点×退出")
            self.click(hwnd, self.coords["live_x"])
            time.sleep(1.2)


def main():
    d = os.getcwd()
    p = argparse.ArgumentParser(description="汽水音乐看广告领VIP - 自动领取循环(OCR)")
    p.add_argument("--title", default="汽水音乐")
    p.add_argument("--interval", type=float, default=3.0)
    p.add_argument("--log", default=os.path.join(d, "qushui_auto.log"))
    p.add_argument("--shot", default=os.path.join(d, "qushui_shot.bmp"))
    p.add_argument("--stop", default=os.path.join(d, "STOP"))
    p.add_argument("--pause", default=os.path.join(d, "PAUSE"))
    p.add_argument("--once", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    Runner(args).run()


if __name__ == "__main__":
    main()
