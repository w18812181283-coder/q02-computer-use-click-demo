#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""click_demo.py — Q02 可演示小作品：真实截屏 → 视觉识别按钮 → 鼠标点击 → 再截屏验证。

设计约束（与题卡一致）：
  * 只通过屏幕像素定位按钮，不读取/修改 DOM，不向网页注入 JavaScript。
  * 鼠标点击由 Windows 系统 API 真正移动光标并按下/抬起左键。
  * 点击前的整屏截图与点击后的整屏截图分别原样保存；标注图只用于辅助阅读。

公开入口：
    python click_demo.py

依赖：Python 3.10+、Pillow、NumPy；Windows 10/11、Microsoft Edge、Windows 自带 OCR。
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import unicodedata
from typing import Any, Iterable

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageGrab, ImageOps


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------
PAGE_TITLE = "Agent 桌面控制练习面板"
TARGET_LABEL = "已确认"
STATUS_WAITING = "当前状态:等待操作"
STATUS_CONFIRMED = "当前状态:任务已确认"

SW_SHOWMAXIMIZED = 3
WM_CLOSE = 0x0010
GA_ROOT = 2
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

SCRIPT_DIR = Path(__file__).resolve().parent
OCR_SCRIPT = SCRIPT_DIR / "ocr_win.ps1"


class DemoError(RuntimeError):
    """演示流程中可预期的失败；带清晰的日志，而不是静默继续。"""


# ---------------------------------------------------------------------------
# 时间、JSON、日志
# ---------------------------------------------------------------------------
def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class RunLogger:
    """同时输出到终端和 <run_dir>/run.log。"""

    def __init__(self, log_path: Path) -> None:
        self.log_path = log_path
        self.lines: list[str] = []

    def __call__(self, message: str) -> None:
        stamp = datetime.now().astimezone().strftime("%H:%M:%S.%f")[:-3]
        line = f"[{stamp}] {message}"
        print(line, flush=True)
        self.lines.append(line)
        self.log_path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Win32 绑定（真实鼠标/窗口，不使用浏览器自动化 DOM 接口）
# ---------------------------------------------------------------------------
user32 = ctypes.WinDLL("user32", use_last_error=True)

user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetForegroundWindow.argtypes = []
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user32.keybd_event.restype = None
user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
user32.mouse_event.restype = None


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    pid: int
    rect: tuple[int, int, int, int]  # left, top, right, bottom（物理像素）

    @property
    def width(self) -> int:
        return self.rect[2] - self.rect[0]

    @property
    def height(self) -> int:
        return self.rect[3] - self.rect[1]

    def as_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "pid": self.pid,
            "rect_left_top_right_bottom": list(self.rect),
            "width": self.width,
            "height": self.height,
        }


def enable_dpi_awareness() -> str:
    """必须在任何截图/坐标读取前调用，否则 150% 缩放下逻辑坐标与截图错位。"""
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE；成功返回 S_OK。
        result = ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return f"SetProcessDpiAwareness(2) -> 0x{result & 0xFFFFFFFF:08x}"
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
            return "SetProcessDPIAware()"
        except Exception as exc:  # pragma: no cover - 仅非 Windows 会走到
            return f"DPI awareness unavailable: {exc}"


def get_window_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def list_visible_windows() -> list[WindowInfo]:
    windows: list[WindowInfo] = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def callback(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            title = get_window_text(hwnd)
            if title:
                rect = wintypes.RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    pid = wintypes.DWORD(0)
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    windows.append(
                        WindowInfo(int(hwnd), title, int(pid.value), (rect.left, rect.top, rect.right, rect.bottom))
                    )
        return True

    user32.EnumWindows(callback, 0)
    return windows


def wait_for_new_browser_window(baseline_hwnds: set[int], timeout: float, logger: RunLogger) -> WindowInfo:
    deadline = time.monotonic() + timeout
    candidate: WindowInfo | None = None
    while time.monotonic() < deadline:
        current = list_visible_windows()
        fresh = [w for w in current if w.hwnd not in baseline_hwnds and PAGE_TITLE in w.title]
        if fresh:
            candidate = max(fresh, key=lambda w: w.width * w.height)
            # 窗口先出现，再完成最大化；等它足够大，避免截到启动中的小窗。
            if candidate.width >= 1000 and candidate.height >= 650:
                return candidate
        time.sleep(0.2)
    if candidate is not None:
        raise DemoError(
            f"新 Edge 窗口在 {timeout:.1f}s 内未达到可截屏大小：{candidate.width}x{candidate.height}（{candidate.title}）"
        )
    raise DemoError(f"等待新 Edge 窗口超时（{timeout:.1f}s）：未找到标题含“{PAGE_TITLE}”的新窗口")


def ensure_foreground(hwnd: int, timeout: float = 4.0, logger: RunLogger | None = None) -> bool:
    """把本次启动的 Edge 窗口置前，确保真实鼠标点到的是目标窗口。"""
    deadline = time.monotonic() + timeout
    attempt = 0
    while time.monotonic() < deadline:
        foreground = user32.GetForegroundWindow()
        if foreground == hwnd:
            return True
        if attempt == 0:
            user32.ShowWindow(hwnd, SW_SHOWMAXIMIZED)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.12)
        if user32.GetForegroundWindow() == hwnd:
            return True
        # 某些 Windows 前台锁定场景：模拟一次 Alt 键后再调用 SetForegroundWindow。
        if attempt in (1, 2):
            user32.keybd_event(VK_MENU, 0, 0, 0)
            user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.12)
            if user32.GetForegroundWindow() == hwnd:
                return True
        attempt += 1
        time.sleep(0.15)
    if logger:
        fg = user32.GetForegroundWindow()
        logger(f"置前失败：foreground={int(fg) if fg else None}，title={get_window_text(fg) if fg else ''!r}")
    return user32.GetForegroundWindow() == hwnd


def get_cursor_pos() -> tuple[int, int]:
    point = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(point.x), int(point.y)


def move_cursor_smooth(target_x: int, target_y: int, duration: float = 0.35) -> tuple[int, int]:
    start_x, start_y = get_cursor_pos()
    steps = max(8, int(duration * 60))
    for step in range(1, steps + 1):
        t = step / steps
        eased = t * t * (3.0 - 2.0 * t)  # smoothstep，便于肉眼看清光标移向目标
        x = round(start_x + (target_x - start_x) * eased)
        y = round(start_y + (target_y - start_y) * eased)
        if not user32.SetCursorPos(int(x), int(y)):
            raise DemoError(f"SetCursorPos({x}, {y}) 调用失败")
        time.sleep(duration / steps)
    # 最后再显式落点一次，消除四舍五入误差。
    if not user32.SetCursorPos(int(target_x), int(target_y)):
        raise DemoError(f"SetCursorPos({target_x}, {target_y}) 调用失败")
    actual = get_cursor_pos()
    if actual != (int(target_x), int(target_y)):
        raise DemoError(f"光标未到达预期坐标：期望 {(target_x, target_y)}，实际 {actual}")
    return actual


def root_window_at(x: int, y: int) -> int | None:
    hit = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    if not hit:
        return None
    root = user32.GetAncestor(hit, GA_ROOT) or hit
    return int(root)


# ---------------------------------------------------------------------------
# 截屏与视觉定位（只看像素）
# ---------------------------------------------------------------------------
def grab_screen() -> Image.Image:
    image = ImageGrab.grab(all_screens=False)
    if image.mode != "RGB":
        image = image.convert("RGB")
    return image


def find_solid_button_candidates(image: Image.Image) -> list[dict[str, Any]]:
    """仅用屏幕像素找出按钮：高饱和、实心、横向的大圆角矩形区域。

    不依赖按钮坐标、不读取网页源码；颜色也不用于决定哪个是目标，目标由下一步 OCR 标签决定。
    """
    rgb = image.convert("RGB")
    arr = np.asarray(rgb)
    height, width = arr.shape[:2]
    max_channel = arr.max(axis=2)
    min_channel = arr.min(axis=2)
    saturation = max_channel.astype(np.int16) - min_channel.astype(np.int16)
    # 三个按钮是饱和色块；浅色背景、白色文字、灰色阴影、边框都在掩膜之外。
    mask = (saturation > 45) & (max_channel < 235)
    visited = np.zeros((height, width), dtype=bool)
    ys, xs = np.nonzero(mask)
    found: list[dict[str, Any]] = []

    for start_y, start_x in zip(ys.tolist(), xs.tolist()):
        if visited[start_y, start_x]:
            continue
        stack: list[tuple[int, int]] = [(start_y, start_x)]
        visited[start_y, start_x] = True
        area = 0
        min_x = max_x = start_x
        min_y = max_y = start_y
        while stack:
            y, x = stack.pop()
            area += 1
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
            if x + 1 < width and mask[y, x + 1] and not visited[y, x + 1]:
                visited[y, x + 1] = True
                stack.append((y, x + 1))
            if x > 0 and mask[y, x - 1] and not visited[y, x - 1]:
                visited[y, x - 1] = True
                stack.append((y, x - 1))
            if y + 1 < height and mask[y + 1, x] and not visited[y + 1, x]:
                visited[y + 1, x] = True
                stack.append((y + 1, x))
            if y > 0 and mask[y - 1, x] and not visited[y - 1, x]:
                visited[y - 1, x] = True
                stack.append((y - 1, x))

        box_w = max_x - min_x + 1
        box_h = max_y - min_y + 1
        fill_ratio = area / float(box_w * box_h)
        aspect = box_w / float(box_h)
        # 仅保留与按钮尺度/实心度/长宽比相符的连通块；任务栏图标、文字笔画等都会落选。
        if area >= 8000 and box_w >= 120 and box_h >= 45 and fill_ratio >= 0.72 and 1.2 <= aspect <= 6.0:
            region = arr[min_y : max_y + 1, min_x : max_x + 1].reshape(-1, 3)
            colors, counts = np.unique(region, axis=0, return_counts=True)
            bg = colors[int(counts.argmax())]
            x1, y1, x2, y2 = int(min_x), int(min_y), int(max_x + 1), int(max_y + 1)
            found.append(
                {
                    "bbox": [x1, y1, x2, y2],  # [左, 上, 右(不含), 下(不含)]，物理屏幕像素
                    "center": [(x1 + x2) // 2, (y1 + y2) // 2],
                    "area": int(area),
                    "fill_ratio": round(float(fill_ratio), 4),
                    "background_rgb": [int(v) for v in bg],
                    "background_hex": "#{:02x}{:02x}{:02x}".format(int(bg[0]), int(bg[1]), int(bg[2])),
                }
            )
    found.sort(key=lambda c: (c["bbox"][1], c["bbox"][0]))
    return found


def canonical_text(text: str) -> str:
    """OCR 输出对中文常带空格，全角冒号也需归一；去掉空白并兼容归一。"""
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = normalized.replace("\u200b", "").replace("\ufeff", "")
    normalized = normalized.replace("：", ":")
    return re.sub(r"\s+", "", normalized)


def build_button_ocr_image(screenshot: Image.Image, bbox: list[int], destination: Path) -> None:
    """把屏幕上的按钮小区域变成更适合 OCR 的黑字白底输入。

    仅处理从整屏截图裁出的像素副本：去掉几像素圆角边界 -> 灰度 -> 反相（白字变黑字）
    -> 拉伸对比度 -> 3 倍放大 -> 加白边。原始 before_click.png 不做任何修改。
    """
    x1, y1, x2, y2 = bbox
    crop = screenshot.crop((x1 + 3, y1 + 3, x2 - 3, y2 - 3))
    gray = ImageOps.invert(ImageOps.grayscale(crop))
    gray = ImageOps.autocontrast(gray)
    enlarged = gray.resize((gray.width * 3, gray.height * 3), Image.Resampling.LANCZOS)
    canvas = Image.new("L", (enlarged.width + 80, enlarged.height + 80), 255)
    canvas.paste(enlarged, (40, 40))
    canvas.save(destination, format="PNG")


def ocr_line_bbox(line: dict[str, Any]) -> list[int] | None:
    words = line.get("words") or []
    if not words:
        return None
    left = min(float(w["x"]) for w in words)
    top = min(float(w["y"]) for w in words)
    right = max(float(w["x"]) + float(w["width"]) for w in words)
    bottom = max(float(w["y"]) + float(w["height"]) for w in words)
    return [int(left // 1), int(top // 1), int(right + 0.999), int(bottom + 0.999)]


def extract_status(ocr_payload: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """从 Windows OCR 结果提取状态行，返回（规范化状态文字, 原行）。"""
    pattern = re.compile(r"当前状态:?(等待操作|任务已确认|脚本已启动\(模拟\)|测试提交成功\(模拟\))")
    for line in ocr_payload.get("lines") or []:
        match = pattern.search(canonical_text(line.get("text", "")))
        if match:
            return "当前状态:" + match.group(1), line
    match = pattern.search(canonical_text(ocr_payload.get("text", "")))
    if match:
        return "当前状态:" + match.group(1), None
    return "", None


class WindowsOCR:
    def __init__(self, script: Path, logger: RunLogger) -> None:
        self.script = script
        self.logger = logger
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        default = Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        self.powershell = str(default if default.exists() else (shutil.which("powershell.exe") or "powershell.exe"))

    def recognize(self, image_path: Path, output_json: Path) -> dict[str, Any]:
        if not self.script.exists():
            raise DemoError(f"缺少 Windows OCR 辅助脚本：{self.script}")
        if output_json.exists():
            output_json.unlink()
        command = [
            self.powershell,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(self.script),
            "-ImagePath",
            str(image_path.resolve()),
            "-OutputPath",
            str(output_json.resolve()),
        ]
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            completed = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                creationflags=creation_flags,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DemoError(f"Windows OCR 超时：{image_path.name}") from exc
        if completed.returncode != 0 or not output_json.exists():
            detail = (completed.stderr or completed.stdout or "").strip()[-1200:]
            raise DemoError(f"Windows OCR 失败（exit {completed.returncode}）：{detail}")
        try:
            payload = json.loads(output_json.read_text(encoding="utf-8"))
        except Exception as exc:
            raise DemoError(f"Windows OCR 输出不是合法 JSON：{output_json}") from exc
        return payload


# ---------------------------------------------------------------------------
# 标注图（仅辅助阅读，证据原图另存）
# ---------------------------------------------------------------------------
def _load_annotation_font(size: int) -> ImageFont.ImageFont:
    for candidate in (r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\arial.ttf"):
        try:
            if Path(candidate).exists():
                return ImageFont.truetype(candidate, size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def annotate_screenshot(
    screenshot: Image.Image,
    destination: Path,
    target: dict[str, Any],
    stage: str,
    status_bbox: list[int] | None = None,
) -> None:
    canvas = screenshot.copy().convert("RGB")
    draw = ImageDraw.Draw(canvas)
    x1, y1, x2, y2 = target["bbox"]
    cx, cy = target["center"]
    accent = (230, 30, 57)
    for rect, color, width in ((8, (255, 255, 255), 10), (8, accent, 6)):
        draw.rounded_rectangle((x1 - rect, y1 - rect, x2 + rect, y2 + rect), radius=18, outline=color, width=width)
    # 十字准星：明确标出真实鼠标点击的物理像素位置。
    for width, color in ((9, (255, 255, 255)), (5, accent)):
        draw.line((cx - 28, cy, cx + 28, cy), fill=color, width=width)
        draw.line((cx, cy - 28, cx, cy + 28), fill=color, width=width)
        draw.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), outline=color, width=width)

    title_font = _load_annotation_font(32)
    body_font = _load_annotation_font(25)
    if stage == "before":
        title = f"目标按钮：{TARGET_LABEL}  |  点击坐标 (x={cx}, y={cy})"
        body = f"bbox = ({x1}, {y1}) – ({x2}, {y2})   ·   照片来自 Pillow 实时整屏截取，标注为本脚本后绘"
    else:
        title = "点击完成  |  再截图 OCR：当前状态：任务已确认"
        body = f"已点击：{TARGET_LABEL} @ ({cx}, {cy})   ·   原始截图另存，未做任何像素修改"

    title_box = draw.textbbox((0, 0), title, font=title_font)
    body_box = draw.textbbox((0, 0), body, font=body_font)
    panel_w = max(title_box[2] - title_box[0], body_box[2] - body_box[0]) + 44
    panel_h = (title_box[3] - title_box[1]) + (body_box[3] - body_box[1]) + 46
    panel_x = max(20, min(x1 - 20, canvas.width - panel_w - 20))
    panel_y = max(20, y1 - panel_h - 28)
    draw.rounded_rectangle((panel_x, panel_y, panel_x + panel_w, panel_y + panel_h), radius=16, fill=(255, 255, 255), outline=accent, width=4)
    draw.text((panel_x + 22, panel_y + 14), title, font=title_font, fill=(105, 15, 30))
    draw.text((panel_x + 22, panel_y + 60), body, font=body_font, fill=(48, 60, 72))

    if stage == "after" and status_bbox:
        sx1, sy1, sx2, sy2 = status_bbox
        draw.rounded_rectangle((sx1 - 9, sy1 - 7, sx2 + 9, sy2 + 7), radius=10, outline=(15, 138, 92), width=5)
    canvas.save(destination, format="PNG")


# ---------------------------------------------------------------------------
# 浏览器与清理
# ---------------------------------------------------------------------------
def find_browser(explicit: str | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_browser = os.environ.get("CLICK_DEMO_BROWSER")
    if env_browser:
        candidates.append(Path(env_browser).expanduser())
    found = shutil.which("msedge")
    if found:
        candidates.append(Path(found))
    for variable in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432"):
        root = os.environ.get(variable)
        if root:
            candidates.append(Path(root) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
            candidates.append(Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe")
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise DemoError("未找到 Edge/Chromium 可执行文件；请用 --browser 指定 msedge.exe 或 chrome.exe 的路径。")


def resolve_html(explicit: str | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_html = os.environ.get("CLICK_DEMO_HTML")
    if env_html:
        candidates.append(Path(env_html).expanduser())
    candidates.extend(
        [
            SCRIPT_DIR / "材料" / "control_panel.html",
            SCRIPT_DIR / "control_panel.html",
            SCRIPT_DIR.parent / "材料" / "control_panel.html",
            Path.cwd() / "材料" / "control_panel.html",
            Path.cwd() / "control_panel.html",
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise DemoError("未找到 control_panel.html；请用 --html 指定材料文件，或保留默认的“材料”目录结构。")


def launch_browser(browser: Path, html: Path, profile_dir: Path, timeout: float, logger: RunLogger) -> tuple[subprocess.Popen[bytes], WindowInfo]:
    baseline = {w.hwnd for w in list_visible_windows()}
    # 每次都是全新临时用户配置 + 专用窗口：不复用日常浏览器会话，也不留下 cookie。
    args = [
        str(browser),
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=EdgeFirstRunExperience,msEdgeFirstRunExperience,msImplicitSignin",
        "--disable-sync",
        "--disable-background-networking",
        "--start-maximized",
        "--new-window",
        html.as_uri(),
    ]
    creation_flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    process = subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation_flags,
    )
    logger(f"已启动 Edge：pid={process.pid}；独立临时配置；本地页面={html.as_uri()}")
    try:
        window = wait_for_new_browser_window(baseline, timeout, logger)
    except Exception:
        # 启动失败也尽量不留下孤儿进程。
        if process.poll() is None:
            process.terminate()
        raise
    logger(f"发现本次新窗口：hwnd={window.hwnd} title={window.title!r} rect={window.rect}")
    if not ensure_foreground(window.hwnd, timeout=4.0, logger=logger):
        raise DemoError("无法将本次启动的 Edge 窗口置于前台，已中止，绝不盲目点击。")
    time.sleep(0.25)
    # 置前后窗口矩形可能更新，刷新窗口信息。
    refreshed = [w for w in list_visible_windows() if w.hwnd == window.hwnd]
    if refreshed:
        window = refreshed[0]
        logger(f"窗口置前并最大化：rect={window.rect} ({window.width}x{window.height})")
    return process, window


def cleanup_browser(process: subprocess.Popen[bytes] | None, window: WindowInfo | None, profile_dir: Path | None, logger: RunLogger, keep_open: bool) -> dict[str, Any]:
    info: dict[str, Any] = {"closed": False}
    if keep_open:
        info["closed"] = False
        info["note"] = "--keep-open：按请求保留浏览器窗口和临时配置目录"
        logger("按 --keep-open 保留浏览器窗口（演示结束后可手动关闭）。")
        return info
    if window is not None and user32.IsWindow(window.hwnd):
        user32.PostMessageW(window.hwnd, WM_CLOSE, 0, 0)
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline and user32.IsWindow(window.hwnd):
            time.sleep(0.15)
    if process is not None:
        try:
            process.wait(timeout=3.0)
            info["closed"] = True
        except subprocess.TimeoutExpired:
            try:
                process.terminate()
                process.wait(timeout=3.0)
                info["closed"] = True
            except Exception:
                pass
        if process.poll() is None:
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
            try:
                subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    check=False,
                )
                info["closed"] = True
                info["forced_taskkill"] = True
            except Exception as exc:
                info["cleanup_error"] = str(exc)
    # 浏览器退出后其子进程可能稍后才释放配置文件的文件锁，重试几次删除临时目录。
    if profile_dir is not None:
        removed = False
        for _ in range(8):
            shutil.rmtree(profile_dir, ignore_errors=True)
            if not profile_dir.exists():
                removed = True
                break
            time.sleep(0.35)
        info["temporary_profile_removed"] = removed
        if not removed:
            info["temporary_profile_path"] = str(profile_dir)
    logger(f"清理浏览器与临时配置：{info}")
    return info


# ---------------------------------------------------------------------------
# 单次演示主流程
# ---------------------------------------------------------------------------
def execute_demo(
    run_dir: Path,
    browser: Path,
    html: Path,
    timeout: float,
    settle: float,
    keep_open: bool,
    logger: RunLogger,
) -> dict[str, Any]:
    vision_dir = run_dir / "vision"
    vision_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "schema": "q02-click-demo-result/1.0",
        "run_id": run_dir.name,
        "status": "running",
        "started_at": now_iso(),
        "finished_at": None,
        "input_html": str(html),
        "input_html_sha256": sha256_file(html),
        "environment": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "pillow": Image.__version__,
            "numpy": np.__version__,
            "agent_runtime": "DeepSeek Harness / deepseek-flash",
            "browser": str(browser),
        },
        "browser": {},
        "before": {},
        "click": {},
        "after": {},
        "checks": {},
    }
    process: subprocess.Popen[bytes] | None = None
    window: WindowInfo | None = None
    profile_dir: Path | None = None

    try:
        dpi_detail = enable_dpi_awareness()
        screen_w, screen_h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        result["environment"]["dpi_awareness"] = dpi_detail
        result["environment"]["screen"] = {"width": screen_w, "height": screen_h}
        logger(f"DPI：{dpi_detail}；系统坐标 {screen_w}x{screen_h} 物理像素")
        if screen_w < 1000 or screen_h < 650:
            raise DemoError(f"屏幕过小（{screen_w}x{screen_h}），无法演示该页面。")
        if not OCR_SCRIPT.exists():
            raise DemoError(f"缺少 OCR 辅助脚本：{OCR_SCRIPT}")
        ocr_client = WindowsOCR(OCR_SCRIPT, logger)

        profile_dir = Path(tempfile.mkdtemp(prefix="click_demo_edge_profile_"))
        process, window = launch_browser(browser, html, profile_dir, timeout, logger)
        result["browser"] = {"pid": process.pid, **window.as_dict(), "temporary_profile": True}
        logger("开始仅依赖截图像素的视觉定位；未调用浏览器 DOM / JavaScript / 自动化选择器。")

        # ---- 1) 等页面按钮绘制完成，并获取点击前的原始整屏截图 ----
        deadline = time.monotonic() + timeout
        before_image: Image.Image | None = None
        candidates: list[dict[str, Any]] = []
        while time.monotonic() < deadline:
            frame = grab_screen()
            if frame.size != (screen_w, screen_h):
                raise DemoError(f"截图尺寸 {frame.size} 与系统物理屏幕 {(screen_w, screen_h)} 不一致，拒绝点击。")
            candidates = find_solid_button_candidates(frame)
            if len(candidates) >= 3:
                before_image = frame
                break
            time.sleep(0.25)
        if before_image is None:
            raise DemoError(f"{timeout:.1f}s 内未在截图中检测到 3 个实心候选按钮（实际 {len(candidates)} 个）。")
        if len(candidates) != 3:
            raise DemoError(f"预期 3 个按钮候选，实际 {len(candidates)} 个；为避免误点已中止。")

        before_path = run_dir / "before_click.png"
        before_image.save(before_path, format="PNG")
        logger(f"点击前原始整屏截图：{before_path.name} ({before_image.width}x{before_image.height}) sha256={sha256_file(before_path)[:16]}…")
        result["before"] = {
            "screenshot": before_path.name,
            "sha256": sha256_file(before_path),
            "size": list(before_image.size),
            "capture_api": "PIL.ImageGrab.grab(all_screens=False) @ per-monitor-DPI-aware process",
            "candidate_count": len(candidates),
            "candidates": [],
        }

        # ---- 2) 对每个视觉候选按钮做 OCR，读它写的是什么，选“已确认” ----
        for index, candidate in enumerate(candidates, start=1):
            bbox = candidate["bbox"]
            crop_path = vision_dir / f"candidate_{index:02d}_ocr_input.png"
            ocr_path = vision_dir / f"candidate_{index:02d}_ocr.json"
            build_button_ocr_image(before_image, bbox, crop_path)
            payload = ocr_client.recognize(crop_path, ocr_path)
            raw_label = " / ".join((line.get("text") or "").strip() for line in payload.get("lines") or []).strip()
            normalized_label = canonical_text(payload.get("text") or raw_label)
            candidate.update(
                {
                    "index": index,
                    "label_raw_ocr": raw_label or payload.get("text", ""),
                    "label_normalized": normalized_label,
                    "ocr_engine": payload.get("engine"),
                    "ocr_language": payload.get("language"),
                    "ocr_input": f"vision/{crop_path.name}",
                }
            )
            logger(
                f"候选 #{index}: bbox={bbox} center={candidate['center']} bg={candidate['background_hex']} "
                f"OCR 识别标签=“{raw_label}” → “{normalized_label}”"
            )

        targets = [c for c in candidates if c["label_normalized"] == TARGET_LABEL]
        if len(targets) != 1:
            # 不靠颜色或固定坐标降级：标签不唯一/读不出就明确失败。
            labels = [c["label_normalized"] for c in candidates]
            raise DemoError(f"未唯一识别到“{TARGET_LABEL}”按钮；三个候选标签为 {labels}")
        target = targets[0]
        for candidate in candidates:
            candidate["selected"] = candidate is target
            result["before"]["candidates"].append(candidate)
        logger(f"视觉定位成功：唯一目标“{TARGET_LABEL}” → bbox={target['bbox']}，真实点击点={target['center']}")

        # ---- 3) 读取点击前状态，保存 OCR 证据 ----
        before_ocr_path = run_dir / "ocr_before.json"
        before_ocr = ocr_client.recognize(before_path, before_ocr_path)
        before_status, before_line = extract_status(before_ocr)
        result["before"]["ocr_file"] = before_ocr_path.name
        result["before"]["status_raw_ocr"] = before_line.get("text") if before_line else before_ocr.get("text", "")
        result["before"]["status_normalized"] = before_status
        logger(f"点击前状态 OCR：“{result['before']['status_raw_ocr']}” → “{before_status}”")
        if before_status != STATUS_WAITING:
            raise DemoError(f"点击前状态异常：期望“{STATUS_WAITING}”，OCR 得到“{before_status}”。")
        if before_line:
            result["before"]["status_text_bbox"] = ocr_line_bbox(before_line)

        # ---- 4) 置前校验 + 把真实系统光标平滑移动到目标中心，然后物理左键点击 ----
        if not ensure_foreground(window.hwnd, timeout=3.0, logger=logger):
            raise DemoError("点击前 Edge 不再处于前台，为安全起见中止。")
        refreshed = [w for w in list_visible_windows() if w.hwnd == window.hwnd]
        if refreshed:
            window = refreshed[0]
            result["browser"].update(window.as_dict())
        cx, cy = target["center"]
        if not (window.rect[0] <= cx < window.rect[2] and window.rect[1] <= cy < window.rect[3]):
            raise DemoError(f"目标点 {(cx, cy)} 不在本次 Edge 窗口矩形 {window.rect} 内，拒绝点击。")
        cursor_initial = get_cursor_pos()
        parked_from = None
        # 如果上一次演示恰好把光标留在“已确认”上，先把光标停到按钮旁的空白处，
        # 这样本次仍能看到一次完整的“移动到位 → 点击”过程。
        if target["bbox"][0] <= cursor_initial[0] < target["bbox"][2] and target["bbox"][1] <= cursor_initial[1] < target["bbox"][3]:
            parked_from = list(cursor_initial)
            park_x = target["bbox"][0] - 90
            if park_x <= window.rect[0] + 20:
                park_x = target["bbox"][2] + 90
            if not user32.SetCursorPos(int(park_x), int(cy)):
                raise DemoError("无法把停留在目标上的光标暂时移到旁边，已中止。")
            time.sleep(0.12)
        cursor_before = get_cursor_pos()
        move_started = time.monotonic()
        cursor_at_target = move_cursor_smooth(cx, cy, duration=0.38)
        time.sleep(0.18)  # 让悬停效果/事件循环稳定下来
        # 光标移动/悬停后 Windows 的前台窗口偶尔会被其他程序短暂抢走；在真正按下左键前
        # 连续复核“前台窗口 + 坐标命中测试”。若被抢走，先重新置前；仍不安全则中止，绝不盲点。
        foreground_hwnd = 0
        hit_root: int | None = None
        foreground_recoveries = 0
        for safety_attempt in range(1, 7):
            foreground_hwnd = int(user32.GetForegroundWindow() or 0)
            hit_root = root_window_at(cx, cy)
            if foreground_hwnd == window.hwnd and hit_root == window.hwnd:
                break
            foreground_recoveries += 1
            if not ensure_foreground(window.hwnd, timeout=1.5, logger=logger):
                time.sleep(0.12)
                continue
            time.sleep(0.08)
        else:
            raise DemoError(
                f"按下鼠标前复核失败：期望前台/命中均为 hwnd={window.hwnd}，"
                f"实际前台={foreground_hwnd}、命中根窗口={hit_root}，中止。"
            )
        logger(
            f"点击前安全复核：前台 hwnd={foreground_hwnd}，坐标 ({cx}, {cy}) 命中根窗口 hwnd={hit_root}"
            + (f"；期间重新置前 {foreground_recoveries} 次" if foreground_recoveries else "")
        )
        clicked_at = now_iso()
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.085)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        click_released = time.monotonic()
        cursor_after_click = get_cursor_pos()
        result["click"] = {
            "target_label": TARGET_LABEL,
            "target_bbox": target["bbox"],
            "screen_point": [cx, cy],
            "api": "user32.SetCursorPos + user32.mouse_event(LEFTDOWN/LEFTUP)",
            "browser_synthetic_events": False,
            "cursor_initial_observed": list(cursor_initial),
            "cursor_parked_from_target_to": parked_from,
            "cursor_before": list(cursor_before),
            "cursor_at_target": list(cursor_at_target),
            "cursor_after_click": list(cursor_after_click),
            "move_duration_seconds": round(time.monotonic() - move_started, 3),
            "foreground_hwnd": foreground_hwnd,
            "hit_test_root_hwnd": hit_root,
            "clicked_at": clicked_at,
        }
        logger(f"真实鼠标：{cursor_before} → {cursor_at_target}；在 ({cx}, {cy}) 按下左键 85ms 后抬起。")

        # ---- 5) 点击后再次整屏截图 + OCR 语义验证 + 状态区域像素差分 ----
        time.sleep(max(0.15, settle))
        after_image: Image.Image | None = None
        after_ocr: dict[str, Any] = {}
        after_status = ""
        after_line: dict[str, Any] | None = None
        after_path = run_dir / "after_click.png"
        after_ocr_path = run_dir / "ocr_after.json"
        attempts = 0
        for attempts in range(1, 9):
            after_image = grab_screen()
            if after_image.size != before_image.size:
                raise DemoError(f"点击后截图尺寸变化：{after_image.size} vs {before_image.size}")
            after_image.save(after_path, format="PNG")
            after_ocr = ocr_client.recognize(after_path, after_ocr_path)
            after_status, after_line = extract_status(after_ocr)
            if after_status == STATUS_CONFIRMED:
                break
            time.sleep(0.45)
        if after_image is None:
            raise DemoError("未取得点击后截图。")
        logger(
            f"点击后再次实时截屏：{after_path.name} sha256={sha256_file(after_path)[:16]}…；"
            f"状态 OCR=“{after_line.get('text') if after_line else after_ocr.get('text', '')}” → “{after_status}”"
        )
        if after_status != STATUS_CONFIRMED:
            raise DemoError(
                f"点击后状态未达到预期。期望“{STATUS_CONFIRMED}”，OCR 得到“{after_status or '未识别到状态'}”（尝试 {attempts} 次）。"
            )

        # 独立于 OCR 的视觉证据：状态文字所占像素区域确实发生了显著变化。
        after_status_bbox = ocr_line_bbox(after_line) if after_line else None
        before_arr = np.asarray(before_image, dtype=np.int16)
        after_arr = np.asarray(after_image, dtype=np.int16)
        changed_pixels = None
        changed_ratio = None
        region_bbox = None
        before_status_bbox = result["before"].get("status_text_bbox")
        boxes_for_union = [b for b in (before_status_bbox, after_status_bbox) if b]
        if boxes_for_union and before_arr.shape == after_arr.shape:
            ux1 = max(0, min(b[0] for b in boxes_for_union) - 4)
            uy1 = max(0, min(b[1] for b in boxes_for_union) - 4)
            ux2 = min(before_image.width, max(b[2] for b in boxes_for_union) + 4)
            uy2 = min(before_image.height, max(b[3] for b in boxes_for_union) + 4)
            delta = np.any(before_arr[uy1:uy2, ux1:ux2] != after_arr[uy1:uy2, ux1:ux2], axis=2)
            changed_pixels = int(delta.sum())
            total = int(delta.size)
            changed_ratio = round(changed_pixels / total, 4) if total else 0.0
            region_bbox = [ux1, uy1, ux2, uy2]
            logger(f"状态文字区域像素差分：{changed_pixels}/{total} 像素改变（{changed_ratio * 100:.2f}%），bbox={region_bbox}")
            if changed_pixels < 200:
                raise DemoError(f"OCR 报告状态已变，但状态文字区域仅 {changed_pixels} 个像素变化，视觉验证不通过。")

        result["after"] = {
            "screenshot": after_path.name,
            "sha256": sha256_file(after_path),
            "size": list(after_image.size),
            "capture_api": "PIL.ImageGrab.grab(all_screens=False) after user32.mouse_event(LEFTUP)",
            "ocr_file": after_ocr_path.name,
            "status_raw_ocr": after_line.get("text") if after_line else after_ocr.get("text", ""),
            "status_normalized": after_status,
            "expected_status_normalized": STATUS_CONFIRMED,
            "status_text_bbox": after_status_bbox,
            "ocr_attempts": attempts,
            "time_from_leftup_to_final_capture_seconds": round(time.monotonic() - click_released, 3),
            "status_region_pixel_diff": {
                "region_bbox": region_bbox,
                "changed_pixels": changed_pixels,
                "changed_ratio": changed_ratio,
            },
        }

        # ---- 6) 生成带定位/验证标注的辅助图；原始 before/after PNG 不改动 ----
        before_annotated = run_dir / "annotated_before.png"
        after_annotated = run_dir / "annotated_after.png"
        annotate_screenshot(before_image, before_annotated, target, "before")
        annotate_screenshot(after_image, after_annotated, target, "after", after_status_bbox)
        result["before"]["annotated"] = before_annotated.name
        result["after"]["annotated"] = after_annotated.name

        result["checks"] = {
            "three_button_candidates_found": len(candidates) == 3,
            "all_candidates_labeled_by_vision_ocr": all(bool(c.get("label_normalized")) for c in candidates),
            "unique_target_已确认": len(targets) == 1,
            "before_status_is_waiting": before_status == STATUS_WAITING,
            "foreground_and_hit_test_ok": foreground_hwnd == window.hwnd and hit_root == window.hwnd,
            "cursor_reached_target": list(cursor_at_target) == [cx, cy],
            "after_status_is_confirmed": after_status == STATUS_CONFIRMED,
            "status_text_pixels_changed": bool(changed_pixels is not None and changed_pixels >= 200),
            "raw_before_and_after_are_distinct": sha256_file(before_path) != sha256_file(after_path),
        }
        if not all(result["checks"].values()):
            failed = [key for key, value in result["checks"].items() if not value]
            raise DemoError(f"最终检查未全部通过：{failed}")
        result["status"] = "success"
        logger(f"✅ 验收通过：唯一识别“{TARGET_LABEL}” @ {target['center']}；状态由“{before_status}”变为“{after_status}”。")
        return result
    except Exception as exc:
        result["status"] = "failed"
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()
        logger(f"❌ 运行失败：{type(exc).__name__}: {exc}")
        raise
    finally:
        try:
            cleanup_info = cleanup_browser(process, window, profile_dir, logger, keep_open)
        except Exception as cleanup_exc:  # 清理错误不应掩盖主异常
            cleanup_info = {"cleanup_error": repr(cleanup_exc)}
            logger(f"清理阶段异常：{cleanup_exc!r}")
        result["browser"]["cleanup"] = cleanup_info
        result["finished_at"] = now_iso()
        write_json(run_dir / "result.json", result)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Q02 桌面自动点击演示：打开 control_panel.html → 真实截图 → OCR 视觉定位“已确认” → 真实鼠标点击 → 再截图并验证状态。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  python click_demo.py\n"
            "  python click_demo.py --html 材料/control_panel.html --output-dir evidence\n"
            "  python click_demo.py --keep-open   # 演示后保留窗口供查看\n"
        ),
    )
    parser.add_argument("--html", help="control_panel.html 路径（默认自动寻找脚本旁或上级的 材料/control_panel.html）")
    parser.add_argument("--output-dir", help="证据输出根目录（默认：脚本旁的 evidence/）")
    parser.add_argument("--browser", help="msedge.exe/chrome.exe 路径（默认自动寻找）")
    parser.add_argument("--timeout", type=float, default=25.0, help="等待窗口与页面渲染的秒数（默认 25）")
    parser.add_argument("--settle", type=float, default=0.75, help="左键抬起后首次复核截图前等待秒数（默认 0.75）")
    parser.add_argument("--keep-open", action="store_true", help="演示成功后不关闭本次启动的浏览器（默认关闭并删除临时配置）")
    return parser


def choose_run_dir(evidence_root: Path) -> Path:
    highest = 0
    if evidence_root.exists():
        for child in evidence_root.iterdir():
            match = re.fullmatch(r"run_(\d+)", child.name)
            if match and child.is_dir():
                highest = max(highest, int(match.group(1)))
    run_dir = evidence_root / f"run_{highest + 1:03d}"
    run_dir.mkdir(parents=False, exist_ok=False)
    return run_dir


def main(argv: Iterable[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    if os.name != "nt":
        print("此演示依赖 Windows 的 Win32 鼠标 API 与 Windows.Media.Ocr，请在 Windows 上运行。", file=sys.stderr)
        return 2
    try:
        html = resolve_html(args.html)
        browser = find_browser(args.browser)
        evidence_root = Path(args.output_dir).expanduser().resolve() if args.output_dir else (SCRIPT_DIR / "evidence").resolve()
        evidence_root.mkdir(parents=True, exist_ok=True)
        run_dir = choose_run_dir(evidence_root)
        logger = RunLogger(run_dir / "run.log")
    except Exception as exc:
        print(f"启动前检查失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    print("=" * 76)
    print("Q02 桌面自动点击演示 | 截屏 → 视觉定位 → 真实鼠标点击 → 再截屏验证")
    print(f"本次证据目录：{run_dir}")
    print("=" * 76)
    try:
        result = execute_demo(run_dir, browser, html, args.timeout, args.settle, args.keep_open, logger)
    except KeyboardInterrupt:
        print("\n已由用户中断。", file=sys.stderr)
        return 130
    except Exception:
        print(f"\n演示未通过，请查看 {run_dir / 'run.log'} 与 result.json。", file=sys.stderr)
        return 1

    print("-" * 76)
    print(f"演示成功：{run_dir}")
    print(f"  目标按钮 : {TARGET_LABEL}   bbox={result['click']['target_bbox']}   点击中心={result['click']['screen_point']}")
    print(f"  状态变化 : {result['before']['status_normalized']}  →  {result['after']['status_normalized']}")
    print(f"  原始截图 : {run_dir / 'before_click.png'}")
    print(f"             {run_dir / 'after_click.png'}")
    print(f"  结构化记录: {run_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
