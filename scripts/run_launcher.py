# -*- coding: utf-8 -*-
"""便携版启动器（不需要 WorkBuddy）。

双击「直接运行.bat」后由它接管：检查 Python 版本、按需安装识别依赖、
清理上次残留的 STOP 标志，然后启动 scripts/auto_claim.py。

所有中文提示都放在这里而不是 .bat 里 —— cmd 在 UTF-8 代码页下解析
多字节字符会丢字节，把中文写进批处理会随机报「不是内部或外部命令」。
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRY = os.path.join(HERE, "scripts", "auto_claim.py")
MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"

BANNER = """
==================================================
   汽水音乐 VIP 自动领取  |  直接运行版
==================================================
"""

HINT = """
  运行前请确认：
    1. 模拟器里的汽水音乐窗口已打开，且没有最小化
    2. 窗口标题里能看到「汽水音乐」

  运行期间不会占用鼠标，电脑可以正常使用。
  要停止：关掉本窗口，或在本文件夹新建一个空文件 STOP
"""


def has_deps():
    try:
        import PIL  # noqa: F401
        import winocr  # noqa: F401
        return True
    except Exception:
        return False


def pip_install(extra=None):
    cmd = [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    cmd += (extra or []) + ["winocr", "Pillow"]
    return subprocess.call(cmd)


def install_deps():
    print("  [i] 首次运行，正在安装识别组件（需联网，约 10 秒）...")
    if pip_install() == 0 and has_deps():
        return True
    print("  [i] 默认源失败，改用国内镜像重试...")
    if pip_install(["-i", MIRROR]) == 0 and has_deps():
        return True
    return False


def main():
    print(BANNER)
    print("  Python %s  %s" % (sys.version.split()[0], sys.executable))

    if sys.version_info < (3, 9):
        print("\n  [X] Python 版本过低，需要 3.9 以上（推荐 3.12）。")
        return 1
    if sys.version_info >= (3, 15):
        print("\n  [X] 当前 Python 版本过新，缺少可用的 WinRT 组件。")
        print("      请改装 Python 3.10 ~ 3.13（推荐 3.12）。")
        print("      下载：https://www.python.org/downloads/")
        return 1

    if not os.path.isfile(ENTRY):
        print("\n  [X] 找不到 scripts\\auto_claim.py")
        print("      请把压缩包完整解压后再运行，不要直接在压缩包里双击。")
        return 1

    print("  [i] 检查识别组件...")
    if has_deps():
        print("  [OK] 组件就绪")
    else:
        if not install_deps():
            print("\n  [X] 识别组件安装失败，请手动执行：")
            print("        python -m pip install winocr Pillow")
            print("      网络慢可加国内源：")
            print("        python -m pip install winocr Pillow -i %s" % MIRROR)
            return 1
        print("  [OK] 组件安装完成")

    print(HINT)

    stop = os.path.join(os.getcwd(), "STOP")
    if os.path.exists(stop):
        try:
            os.remove(stop)
            print("  [i] 已清理上次残留的 STOP 标志")
        except OSError:
            pass

    print("-" * 50)
    sys.stdout.flush()
    try:
        rc = subprocess.call([sys.executable, ENTRY] + sys.argv[1:])
    except KeyboardInterrupt:
        rc = 0
    print("-" * 50)
    print("  [i] 已退出，日志保存在本文件夹的 qushui_auto.log")
    return rc


if __name__ == "__main__":
    sys.exit(main())
