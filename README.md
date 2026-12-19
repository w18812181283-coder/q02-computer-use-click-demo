# Q02 Computer Use：让 Agent 看屏幕并点击

本目录是题卡 Q02 的完整提交成果，包含**可直接运行的控制脚本**、**两次真实执行的原始截图/日志/OCR 证据**和本说明。核心作品 `click_demo.py` 在本机 Windows 桌面上按以下闭环真实执行了两次，两次都通过：

> 打开本地 `control_panel.html` → 实时整屏截屏 → 仅从截图识别按钮文字并定位“已确认” → 真实移动系统鼠标并左键点击 → 再次整屏截屏 → OCR + 像素差分验证状态变为“当前状态：任务已确认”。

![两次真实运行的点击前后对照（缩略概览；原始截图未改动）](evidence/overview.png)

> 上面的 `overview.png` 是便于快速阅读的标注拼图。**验收用的原始截图是各 `run_00x` 下的 `before_click.png` 与 `after_click.png`**，均为程序实时抓取的 2560×1600 整屏 PNG，未做任何像素修改。

---

## 1. 交付清单

```text
提交成果/
├─ click_demo.py                    ★ 核心控制脚本（可演示小作品入口）
├─ ocr_win.ps1                       Windows 自带 OCR 的本地桥接脚本（只读取截图文件）
├─ run_demo.cmd                      本机便捷启动器（把参数转发给 click_demo.py）
├─ README.md                        本文件
├─ 材料/
│  └─ control_panel.html            题卡材料的原样副本（SHA-256 与原文件一致）
└─ evidence/
   ├─ overview.png                   两次运行的可视化总览（派生标注图）
   ├─ run_001/                       第一次真实执行（成功）
   │  ├─ before_click.png            ★ 点击前原始整屏截图
   │  ├─ after_click.png             ★ 点击后原始整屏截图
   │  ├─ annotated_before.png        派生标注图：目标框、十字点击点
   │  ├─ annotated_after.png         派生标注图：状态文字框 + OCR 结果
   │  ├─ ocr_before.json             点击前整屏 OCR 原始结果
   │  ├─ ocr_after.json              点击后整屏 OCR 原始结果
   │  ├─ vision/                     三个候选按钮的裁剪/OCR 输入及标签结果
   │  ├─ result.json                 ★ 结构化证据：坐标、SHA-256、检查项等
   │  └─ run.log                     带毫秒时间戳的真实运行日志
   └─ run_002/                       第二次真实执行（刷新后布局改变，成功）
      └─ …（同上结构）
```

题卡原始文件未改动；`提交成果/材料/control_panel.html` 是 `材料/control_panel.html` 的逐字节副本，SHA-256 为 `eace49429108249fc7bf5ff82989eddaf3e3a7834459594587093d215849bdb4`。

---

## 2. 运行命令

### 2.1 标准演示入口

```powershell
# 在“提交成果”目录执行（普通环境里 python 指向 Python 3.10+ 即可）
cd "D:\Q02_ComputerUse桌面点击\Q02_ComputerUse桌面点击\提交成果"
python click_demo.py
```

没有参数时，脚本自动寻找旁边的 `材料/control_panel.html`，在 `evidence/run_00N/` 下新建本次证据目录，完整执行演示并打印结果；成功退出码为 `0`，失败为非 `0` 且不会伪报成功。

### 2.2 本机实测的等价启动方式

本机 PATH 中的 `python.exe` 是空的 Windows Store 占位别名，直接调用会退出 9009；因此实测时使用随 DSH 提供的 Python 3.12 解释器。下面两种方式与 `python click_demo.py` 完全等价：

```powershell
# 方式 A：把可用的 python 放到本次命令的 PATH 最前面，再按题卡入口调用
$env:PATH = "D:\DSH\dsh-runtimes\dsh-primary-runtime\dependencies\python;" + $env:PATH
python click_demo.py

# 方式 B：直接写解释器全路径
& "D:\DSH\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" .\click_demo.py
```

也可以双击或运行本目录的便捷启动器 `run_demo.cmd`；它会自动查找 `py -3`、可用的 `python`，找不到时回退到本机已安装的上述解释器。本机实测的两次正式运行即通过“方式 A”的 `python click_demo.py` 完成。

可选参数（`python click_demo.py --help`）：

| 参数 | 作用 |
|---|---|
| `--html PATH` | 指定 `control_panel.html`；默认找脚本旁/上级的 `材料/control_panel.html` |
| `--output-dir DIR` | 指定证据根目录；默认脚本旁 `evidence/`，自动取下一个 `run_00N`，不覆盖旧证据 |
| `--browser PATH` | 指定 `msedge.exe`/`chrome.exe`；默认自动查找 |
| `--timeout 25` | 等待浏览器窗口和页面渲染的秒数 |
| `--settle 0.75` | 左键抬起后首次复核截图前的等待秒数 |
| `--keep-open` | 成功后保留浏览器窗口供肉眼查看（默认自动关闭并删除临时配置） |

### 2.3 依赖与实测环境

| 项目 | 实际环境 / 要求 |
|---|---|
| 操作系统 | Windows 11（`Windows-11-10.0.26200-SP0`），单屏，启用 150% 缩放；物理屏幕/截图为 2560×1600 |
| Python | 3.12.14（要求 3.10+） |
| Python 第三方包 | Pillow 12.3.0、NumPy 2.3.5。换环境时：`python -m pip install pillow numpy` |
| 浏览器 | Microsoft Edge 159.0.4402.55，`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe` |
| 视觉/OCR | Windows 自带 `Windows.Media.Ocr.OcrEngine`，识别语言 `zh-Hans-CN`；由 `ocr_win.ps1` 通过 Windows PowerShell 5.1 调用，无需联网或云 API |
| 鼠标/窗口 API | Python `ctypes` 调用 `user32.dll`（`SetCursorPos`、`mouse_event` 等），无额外原生扩展 |
| PyAutoGUI | **未使用**：运行环境未预装 `pyautogui`。按题卡“若无法安装 PyAutoGUI，可用系统自带的鼠标/截图 API 替代，并在 README 注明实际工具”，改用 Pillow `ImageGrab` 截屏 + Win32 系统鼠标 API；未安装、未打包任何额外依赖 |

> `ocr_win.ps1` 是 Windows 系统 OCR 的桥接器：它只读取磁盘上的 PNG 像素并输出 JSON（文字、行、词框），不访问浏览器、不修改网页。脚本本身是纯 ASCII，兼容 Windows PowerShell 5.1。若系统的 OCR 语言包不含简体中文，脚本会明确报错而不是假装成功。

---

## 3. 实现说明：如何做到真实截图、视觉定位、真实点击

### 3.1 流程图

```text
click_demo.py
  │
  ├─ ① DPI 感知 + 启动 Edge（全新临时用户配置、可见窗口、非 headless）
  │     等待标题含“Agent 桌面控制练习面板”的本次新窗口并置前
  │
  ├─ ② 实时整屏截图 → before_click.png（Pillow ImageGrab）
  │
  ├─ ③ 仅对截图做像素分析：高饱和实心大色块 → 3 个候选按钮矩形
  │     对每个候选：裁剪 → 灰度反相（白字变黑字）→ 对比度拉伸 → 3× 放大
  │     → Windows OCR 读出标签：提交测试 / 运行脚本 / 已确认
  │     → 选唯一标签为“已确认”的候选，得到屏幕坐标中心 (cx, cy)
  │
  ├─ ④ 整屏 OCR：确认点击前状态为“当前状态：等待操作”
  │
  ├─ ⑤ 安全校验：前台窗口是本次 Edge，且 WindowFromPoint(cx,cy) 的根窗口也是本次 Edge
  │     SetCursorPos 平滑移动真实光标到 (cx,cy)
  │     user32.mouse_event(LEFTDOWN) → 85 ms → user32.mouse_event(LEFTUP)
  │
  └─ ⑥ 等待界面更新 → 再次整屏截图 → after_click.png
        整屏 OCR：必须为“当前状态：任务已确认”
        独立像素差分：状态文字区域必须发生显著变化
        9 项检查全部为 true 才退出 0
```

### 3.2 关键点

1. **真实 GUI 页面、非 headless。** 脚本用子进程启动本机 `msedge.exe`，参数包括 `--start-maximized --new-window` 和本地 `file:///…/control_panel.html`，使用每次新建的临时 `--user-data-dir`（结束后关闭并删除）；不使用 `--headless`、`--remote-debugging-port`、Playwright、Selenium 或 CDP。
2. **不读/不改 DOM，不用选择器。** `click_demo.py` 没有任何 HTML 解析、JS 注入、DOM 查询或浏览器自动化定位逻辑；定位输入只有 2560×1600 的 RGB 屏幕截图。原文 `control_panel.html` 的脚本会每次刷新随机打乱按钮顺序，截图就是当时屏幕的真实状态。
3. **颜色只用于“找候选色块”，不用于决定目标。** 饱和像素连通域 + 面积/填充率/长宽比筛选出三个实心按钮；随后三个按钮都做 OCR，选标签为“已确认”的那一个。即使三个位置/颜色排列变化，选择仍由读到的文字决定；也不硬编码任何坐标。
4. **处理屏幕缩放。** 进程启动即 `SetProcessDpiAwareness(2)`，使 `GetSystemMetrics`、截图、`SetCursorPos` 都在同一套 2560×1600 物理像素坐标中；若截图尺寸与系统物理尺寸不一致，脚本会中止。
5. **真实系统鼠标。** 核心点击是 `user32.SetCursorPos` 逐步移动 + `user32.mouse_event(MOUSEEVENTF_LEFTDOWN/LEFTUP)`，由 Windows 指针输入层投递到当时屏幕上的本次 Edge，不是 HTML `element.click()`、不是 JS 事件、不是直接改状态文字；`result.json` 另有 `browser_synthetic_events: false` 标记。脚本点击前检查前台与坐标命中测试，防止焦点被抢时误点；若不在本次 Edge 上会安全中止。
6. **双通道验证。** 语义上：Windows OCR 读出的规范化状态必须由 `当前状态:等待操作` 变为 `当前状态:任务已确认`（OCR 中文常带空格、全角冒号，做了归一）。像素上：点击前后状态文字所在区域的 RGB 差分必须显著；脚本还检查截图哈希不同、光标到位、命中窗口正确等，共 9 项。
7. **原始证据与派生图分离。** `before_click.png` / `after_click.png` 保存后不再写入；`annotated_*`、`overview.png` 仅为便于人工查看的派生标注副本，并在图中明文标注。

---

## 4. 执行结果与验证证据

两次正式运行均由 `python click_demo.py`（PATH 指向 Python 3.12.14 后）真实执行，退出码均为 `0`。两次使用的都是全新的 Edge 临时配置，独立截图/日志分别位于 `evidence/run_001`、`evidence/run_002`。

| 运行 | 左→右按钮（由截图 OCR 读出） | 识别出的“已确认” bbox `[x1,y1,x2,y2)` | 真实点击点 (x,y) | 点击前状态（OCR） | 点击后状态（OCR） | 结论 |
|---|---|---|---|---|---|---|
| `run_001` | 提交测试 / 运行脚本 / **已确认** | `[1521, 685, 1851, 793]` | **(1686, 739)** | 当前状态：等待操作 | 当前状态：任务已确认 | ✅ 成功（9/9 检查） |
| `run_002` | **已确认** / 运行脚本 / 提交测试 | `[710, 685, 1040, 793]` | **(875, 739)** | 当前状态：等待操作 | 当前状态：任务已确认 | ✅ 成功（9/9 检查） |

> OCR 原文示例：`当 前 状 态 ： 等 待 操 作` → `当 前 状 态 ： 任 务 已 确 认`；JSON 中规范化为半角冒号 `当前状态:任务已确认`。截图上的实际页面文字为全角冒号“当前状态：任务已确认”。

两次的按钮排列不同（第一次绿色“已确认”在右列 x=1686，第二次在左列 x=875），脚本都没有改 HTML；它确实按当次截图重新识别定位。两次真实光标轨迹也分别记录在 `result.json`：`run_001` 观察到光标恰好还停留在上一轮的目标位置 (1686,739)，脚本先把它停到按钮旁的空白 (1431,739)，再平滑移到 (1686,739) 点击（`cursor_initial_observed`、`cursor_before`、`cursor_at_target` 可查）；`run_002` 从 (1894,1485) 平滑移到 (875,739) 完成点击。

### 4.1 run_001：点击前 / 点击后（原始整屏截图）

| 点击前 `before_click.png` | 点击后 `after_click.png` |
|---|---|
| ![run_001 点击前原始截图](evidence/run_001/before_click.png) | ![run_001 点击后原始截图](evidence/run_001/after_click.png) |

- 点击前：橙“提交测试”在左、蓝“运行脚本”在中、绿“已确认”在右；底部显示“当前状态：等待操作”。
- 点击后：右侧的“已确认”按钮出现网页原生的黄色键盘焦点描边；底部状态文字变为“当前状态：任务已确认”。状态区 OCR 文字 bbox 从 `[675,1123,916,1150]` 变为 `[675,1123,943,1150]`。

### 4.2 run_002：点击前 / 点击后（原始整屏截图）

| 点击前 `before_click.png` | 点击后 `after_click.png` |
|---|---|
| ![run_002 点击前原始截图](evidence/run_002/before_click.png) | ![run_002 点击后原始截图](evidence/run_002/after_click.png) |

- 点击前：绿“已确认”在左、蓝“运行脚本”在中、橙“提交测试”在右；底部显示“当前状态：等待操作”。
- 点击后：左侧“已确认”按钮出现焦点描边；底部显示“当前状态：任务已确认”。

### 4.3 自动验证指标（取自各 `result.json`）

| 检查 / 指标 | run_001 | run_002 |
|---|---|---|
| 三个实心按钮候选均被视觉发现 | ✅ 3 个 | ✅ 3 个 |
| 三个候选均 OCR 出标签 | ✅ 提交测试 / 运行脚本 / 已确认 | ✅ 已确认 / 运行脚本 / 提交测试 |
| 唯一匹配目标标签“已确认” | ✅ bbox `[1521,685,1851,793]` | ✅ bbox `[710,685,1040,793]` |
| 点击前 OCR 状态 | ✅ `当前状态:等待操作` | ✅ `当前状态:等待操作` |
| 按下前前台窗口 = 本次 Edge 且命中测试通过 | ✅ 同一 hwnd | ✅ 同一 hwnd |
| 光标到达目标中心并完成 85 ms 真实左键点击 | ✅ (1686,739) | ✅ (875,739) |
| 点击后 OCR 状态 | ✅ `当前状态:任务已确认` | ✅ `当前状态:任务已确认` |
| 状态区像素差分校验 | ✅ 2311 / 9660 像素改变（23.92%） | ✅ 2311 / 9660 像素改变（23.92%） |
| before/after 原始 PNG 哈希不同 | ✅ | ✅ |
| `result.json.checks` 全 true | ✅ 9/9 | ✅ 9/9 |
| 截图分辨率 / 文件 | 2560×1600 PNG | 2560×1600 PNG |

原始 PNG 的 SHA-256（完整值见 `result.json`）：

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| `run_001/before_click.png` | 111141 | `ad57400bf9f8fc58bf4a03628b29a3005f0b18ad8877788e00e213ee00abb6be` |
| `run_001/after_click.png` | 113419 | `b99f28cf956d20b0d040a68ff17847d5ce390804d3a861fc0356402311857e2d` |
| `run_002/before_click.png` | 111170 | `1c5a0fc23a951af7433786818a7e1ff01ce6ff80862d848c176084d5e200b500` |
| `run_002/after_click.png` | 113472 | `938fd286da252e2849658e9fd6e44505a8598f7635f60ba4c283b324ecf4e284` |

### 4.4 如何人工复核 / 重跑

```powershell
# 1) 看两次运行的最终结构化结果（status 应为 success，checks 应全为 true）
Get-Content .\evidence\run_001\result.json -Raw -Encoding UTF8
Get-Content .\evidence\run_002\result.json -Raw -Encoding UTF8

# 2) 打开原始截图逐张查看：before 最底行是“当前状态：等待操作”，after 是“当前状态：任务已确认”
Start-Process .\evidence\run_001\before_click.png
Start-Process .\evidence\run_001\after_click.png

# 3) 重跑一次（会自动写入 run_003，不覆盖现有证据）
python click_demo.py
```

`ocr_before.json` / `ocr_after.json` 保存 Windows OCR 原始全文与所有词框；`vision/candidate_01..03_ocr_input.png` 是三个按钮裁剪反相放大后的真实 OCR 输入，`vision/candidate_01..03_ocr.json` 是各自识别结果，`run.log` 是含毫秒时间戳的全流程真实日志。`annotated_before.png` / `annotated_after.png` 额外用框/十字标出了目标和验证区域，只用于辅助阅读，不属于原始截图。

---

## 5. 使用的 Agent / 模型 / 工具

| 项目 | 实际使用 |
|---|---|
| **Agent / 模型** | DeepSeek Harness 桌面会话中的编码 Agent，运行标识 `deepseek-flash`；负责读题、环境探测、实现脚本、审阅截图、整理交付。 |
| **核心控制脚本内工具** | Python 3.12.14；Pillow 12.3.0 `ImageGrab.grab`（真实整屏截屏）；NumPy 2.3.5（像素颜色掩膜/连通域/差分）；`ctypes` + Win32 `user32.dll`（窗口枚举、前台/命中校验、`SetCursorPos`、`mouse_event`）；Windows PowerShell 5.1 + `Windows.Media.Ocr`（`zh-Hans-CN`）读取截图文字。 |
| **浏览器** | Microsoft Edge 159.0.4402.55，独立临时用户配置，本地 `file:///` 页面；无外部业务网站、无报名/支付。 |
| **开发/证据审阅工具** | DeepSeek Harness 工具系统（读材料、执行命令、结构化校验结果）；office 技能 + python-docx 读取题卡；CUA/`cua.getCapabilities`/`listApps` 观察桌面能力与窗口；`read_image` 视觉读图人工复核四张最终原始截图及派生标注图。实际点击不是 CUA 的模拟输入，而是 `click_demo.py` 内的 Win32 系统鼠标调用。 |
| **未使用 / 无密钥** | 未使用 PyAutoGUI、pytesseract、OpenCV、Selenium、Playwright、CDP、云 OCR/云视觉 API；无网络上传；不含任何 API Key、密码、Cookie。 |

---

## 6. 遇到的问题与处理（2–3 句话）

实际遇到了两个问题：一是环境未预装 PyAutoGUI，且初次用 `ctypes` 读到的逻辑屏幕是 1707×1067，而 Pillow 真实截屏是 2560×1600 物理像素；于是按题卡允许的降级方案改用 Pillow `ImageGrab` + Win32 API，并在任何截图/坐标操作前启用 Per-Monitor DPI Aware，使截图坐标与鼠标坐标完全一致。二是整屏 OCR 会漏掉彩色按钮上的白字；脚本改为先由截图像素分割出候选按钮，再对每个按钮区域裁剪、灰度反相、拉伸对比度并放大 3 倍后做 Windows OCR，最终在三个候选中唯一、正确锁定“已确认”。此外，开发中曾遇到前台窗口被短暂抢占的情况，最终脚本在按左键前连续复核前台窗口与 `WindowFromPoint` 命中根窗口，发现不安全就中止，绝不盲目点击。

---

## 7. 题卡提交要求对照

| 题卡要求 | 对应交付 |
|---|---|
| ① 核心文件：控制脚本 | `click_demo.py`（+ 本地 OCR 桥接 `ocr_win.ps1`、便捷启动 `run_demo.cmd`） |
| ② 执行证据：点击前后两张真实截图 | `evidence/run_001/before_click.png`、`after_click.png`；`run_002/` 再一组（两次共四张原始整屏 PNG） |
| ③ README：运行命令、Agent/模型/工具、结果如何验证 | 本 README 第 2、4、5 节 |
| ④ 说明：一个遇到并处理的问题（2–3 句） | 第 6 节 |
| ⑤ 可演示小作品：演示入口与演示证据 | 入口 `python click_demo.py`（本机等价 `run_demo.cmd`）；演示证据为两次真实运行的截图/OCR/日志/结构化结果（选择“截图”而非视频） |
| 状态文字变为“当前状态：任务已确认” | 两次 `after_click.png` 可见；`ocr_after.json` 与 `result.json.after.status_normalized` 可查 |
| 使用真实屏幕坐标/视觉定位，不修改 DOM | 第 3 节；脚本无任何 DOM/JS/浏览器自动化定位；指针真实移动并点击，原始 `control_panel.html` 未改 |
| 能按演示入口启动/打开，并重复演示一次 | 两次 `python click_demo.py` 均退出 0；`run_001` 目标 x=1686、`run_002` 目标 x=875，布局随机改变仍成功 |
| 真实执行，不访问真实报名/支付/业务网站 | 只打开本地临时配置 Edge；页面为本地模拟；无外部业务请求 |
| 输出可查看的结果文件、截图或日志 | 原始截图、标注图、OCR JSON、候选裁剪、`run.log`、`result.json`、`overview.png` |
| 额外依赖写明 | 第 2.3 节：仅 Pillow、NumPy + Windows 内置 Edge/OCR/PowerShell；PyAutoGUI 未使用并说明实际替代工具 |
