# 汽水音乐 VIP 自动领取（qushui-vip-auto）

在 Windows 上，通过**屏幕文字识别**判断页面状态，用**窗口消息后台点击**模拟器里的汽水音乐，自动完成「看广告领 VIP 天数」的循环。

- 不移动、不占用真实鼠标 —— 点击通过 `PostMessage` 直接投递给模拟器窗口，电脑可以同时正常使用
- 不注入、不 Hook、不修改 APP —— 只做截图 + 读字 + 发点击消息
- 自动处理三类异常页面：奖励弹窗、误入直播间、广告落地页

## 适用前提

| 条件 | 说明 |
|---|---|
| 系统 | Windows 10 / 11（用系统自带的 `Windows.Media.Ocr`） |
| 运行环境 | 安卓模拟器，窗口标题含「汽水音乐」，**不能最小化** |
| Python | 3.9 ~ 3.13 |
| 依赖 | `winocr`、`Pillow` |

> Python 3.15 暂不可用 —— 该版本没有可用的 WinRT 组件，`winocr` 装不上。请用 3.12 或 3.13。

## 安装

### 方式一：作为 WorkBuddy 技能（推荐）

```bash
git clone https://github.com/jiayuan1s2x/qushui-vip-auto.git \
  "%USERPROFILE%\.workbuddy\skills\qushui-vip-auto"
python -m pip install winocr Pillow
```

重启 WorkBuddy，之后直接说「继续领取」即可。

### 方式二：双击运行（不装 WorkBuddy）

下载 [Release](https://github.com/jiayuan1s2x/qushui-vip-auto/releases) 里的
`qushui-vip-auto-portable.zip`，解压后双击 **`直接运行.bat`**。

首次运行会自动安装 `winocr` 和 `Pillow`，之后每次双击即可开跑。想停止就关掉窗口，
或在文件夹里新建一个空文件 `STOP`。

### 方式三：独立命令行使用

```bash
git clone https://github.com/jiayuan1s2x/qushui-vip-auto.git
cd qushui-vip-auto
python -m pip install winocr Pillow
python scripts/auto_claim.py --dry-run --once    # 先检测一次，确认能认出页面
```

## 使用

```bash
# 正式循环
python scripts/auto_claim.py --interval 2.5

# 只看一眼当前识别结果，不点击
python scripts/auto_claim.py --once --dry-run

# 诊断：输出截图 + 各区域像素 + 状态推断
python scripts/probe.py
```

### 参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--title` | `汽水音乐` | 窗口标题匹配关键字 |
| `--interval` | `3.0` | 每轮检测间隔（秒） |
| `--log` | `qushui_auto.log` | 日志路径 |
| `--shot` | `qushui_shot.bmp` | 每轮临时截图路径 |
| `--stop` | `STOP` | 该文件存在时退出循环 |
| `--pause` | `PAUSE` | 该文件存在时暂停，删掉即恢复 |
| `--once` | — | 只执行一轮 |
| `--dry-run` | — | 只识别不点击 |

**停止**：在任意目录建一个空文件 `STOP` 并指向它，或直接把脚本 Ctrl+C。3 秒内退出。
**暂停**：建 `PAUSE`，删掉自动恢复。

## 工作原理

```
 截屏（BitBlt，PrintWindow 兜底）
      ↓
 OCR 读右上角 → 命中「领取成功」？
      ↓ 没有
 OCR 读全屏 → 分类页面
      ↓
 ┌───────────┬───────────┬──────────┬──────────┐
 claim      dialog      live       playing    unknown
 点 ×       点奖励按钮   点 × 退出   等倒计时    等/兜底
```

几个关键设计：

1. **弹窗优先于「领取成功」**。奖励弹窗弹出时，右上角「领取成功 ×」仍在屏幕上。若先点 ×，弹窗被关掉，当天奖励就丢了。所以判定顺序固定为：弹窗 → 领取 → 直播间 → 播放中。

2. **识别区域分级**。先读右上角小块（约 60ms），没命中再读全屏（约 300ms），平时 CPU 占用可忽略。

3. **OCR 引擎复用**。`winocr` 自带的同步接口每次调用都新建并销毁一个 asyncio 事件循环，socketpair 句柄约 50 秒耗尽，进程会无提示退出。`scripts/ocr_win.py` 复用同一个事件循环和引擎，压测 300 轮稳定，速度约快 6 倍。

4. **坐标等比缩放**。所有点位按 780×1340 基准定义，运行时按实际窗口尺寸换算，换了模拟器分辨率也能用。按钮位置不确定时，直接用 OCR 返回的文字包围盒中心点。

## 目录结构

```
qushui-vip-auto/
├── 直接运行.bat                # 双击启动（不装 WorkBuddy）
├── SKILL.md                    # WorkBuddy 技能定义（技能模式必读）
├── scripts/
│   ├── run_launcher.py         # 便携版启动器：查版本、装依赖、拉起主程序
│   ├── auto_claim.py           # 主状态机
│   ├── ocr_win.py              # Windows OCR 封装（复用事件循环）
│   ├── win_auto.py             # Win32 截图 / 后台点击 / 图像工具
│   └── probe.py                # 诊断工具
└── references/
    ├── coordinates.md          # 坐标表与阈值说明
    └── troubleshooting.md      # 常见问题排查
```

## 常见问题

**识别不到文字** — 先跑 `python scripts/probe.py` 看截图是否全黑。全黑基本是窗口被最小化或被其他窗口完全遮挡。

**点不中按钮** — 模拟器缩放比例变了。跑 `probe.py` 看实际截图尺寸，改 `coordinates.md` 里的基准值即可；点击点本身会按比例换算。

**运行几十秒后无提示退出** — 这是旧版 `winocr.recognize_pil_sync` 的问题，确认你用的是本仓库 `scripts/ocr_win.py`。

**提示缺少依赖** — `python -m pip install winocr Pillow`，国内网络可加 `-i https://pypi.tuna.tsinghua.edu.cn/simple`。

更多见 [`references/troubleshooting.md`](references/troubleshooting.md)。

## 免责声明

本项目仅供**个人在自己账号上**做界面自动化练习，不修改 APP、不破解、不绕过任何付费校验。

自动化操作可能违反汽水音乐的用户协议，**账号被限制或封禁的风险由使用者自行承担**。请勿用于批量账号、代领、转卖等用途。

## License

[MIT](LICENSE)
