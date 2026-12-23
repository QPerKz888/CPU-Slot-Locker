# 插槽控制器 Slot Lock

🌐 **中文** · [English](README.md) · [Русский](README.ru.md)

双路 Xeon E5-2686 v4 ×2（72 逻辑核）实测可用。把 **Strata 引擎 / Unsloth llama 引擎**
按整颗物理 CPU（插槽）分配与锁定，进程一出现即自动接管，运行期每秒重钉强制卡位。

> 一句话：在 **>64 逻辑核** 的 Windows 上（双路、EPYC、Threadripper…），任务管理器的"设置相关性"
> 在进程线程横跨处理器组后必然报 *拒绝访问*，llama.cpp 的 `--cpu-mask` 也明确不支持 >64 核。
> 本工具用 `SetProcessGroupAffinity`（kernelbase）直接对 live 进程跨组搬迁，内核随之迁移全部线程
> 并解锁线程组 API，之后每秒强制卡位。零依赖（Python 标准库 + ctypes），GSAP 网页控制台，中/英/俄三语。Win7+，Intel/AMD 通用。

## 适用范围（是否通病？其它 CPU？）

是的，这是 **Windows 处理器组机制的通病，与 CPU 品牌/代际无关**（Win7 / Server 2008R2 起）：

| 机型 | 逻辑核 | 说明 |
|---|---|---|
| 消费级 ≤64 线程（如 5950X/9950X） | ≤64 | 不存在"被拒绝"问题；本工具退化为普通亲和设置器，仍可做自动接管与锁定 |
| 双路 Xeon、Xeon W、EPYC、Threadripper(-PRO) 等 | >64 | **同病同解**：组墙 + 定组墙 + 线程 API 锁完全一致 |
| 单 NUMA 节点 >64 线程（大核数 EPYC、NPS4 细分等） | >64 | 一个插槽跨两个组，本工具启动时会警告；当前取主组（可扩多组模式） |
| Linux | 任意 | 无处理器组机制，不受此病影响，本工具不适用 |

## 快速使用

**方式一：SlotLock.exe（推荐，免装 Python）**

1. 下载 Releases 里的 `SlotLock.exe`（或按文末"自行打包"自己构建），放到任意目录，双击 → UAC 确认 → 浏览器自动打开 `http://127.0.0.1:8757`。
2. 它是独立后台进程：不依赖终端/IDE，关掉其它软件不会杀它；日志写在 exe 旁 `logs\slotlock.log`，配置持久化在 `config.json`。
3. 运行中再次双击 exe = 直接重新打开 UI（单实例互斥，不会起第二份）。
4. 开机自启（可选，登录触发 + 最高权限、无 UAC 弹窗）：命令行执行 `SlotLock.exe --autostart`；撤销用 `--no-autostart`。
5. 应急停机：`SlotLock.exe --pause` 立即暂停**一切**钉核（手动"立即应用"同样被拦）——万一锁定干扰引擎启动时的逃生开关；`SlotLock.exe --resume` 或界面右上"钉核总闸"开关恢复。
6. 停止：任务管理器结束 `SlotLock.exe`，或 UI 所在浏览器访问 `POST /api/shutdown`。

**方式二：源码运行**

双击 `启动控制器.bat`（需已安装 Python 3.8+，自动申请管理员）。关闭窗口即停止。

**界面**：每个引擎一张卡片，点 `CPU 0 / CPU 1` 即分配并立即应用；中间金色圆钮 = **一键对调**。引擎未运行时显示"待启动"，被启动后 ≤1 秒自动接管钉核。

**界面语言**：右上角 中文 / EN / Рус 一键切换（含事件流历史条目的实时重译）；首次打开按浏览器语言自动选择，你的选择会同时记住在浏览器与 `config.json` 的 `lang` 字段（换浏览器也跟随）。内置引擎的显示名同样跟随语言（`Strata 引擎 / Strata Engine / Движок Strata`）；若你在 `config.json` 里把 `label` 改成自定义名字，则任何语言下都原样显示。

## GPU 亲和建议（N 卡）

双路机器最隐蔽的降速源头：**引擎钉在 CPU0，而它被分配的 GPU 挂在 CPU1**（或一次选了横跨两颗 CPU 的卡）——每个 token 的显存流量都要穿一次 CPU 交换总线（UPI/QPI）。本软件通过 `nvidia-smi`（`--query-gpu` + `--query-compute-apps`）枚举 N 卡与占用进程，判断每块卡挂在哪颗 CPU 上，并在每张引擎卡片下方给出 chip：

- ✓ 绿色 —— 引擎的 GPU 与锁定插槽同侧；
- ⚠ 琥珀 —— GPU 全在另一侧 → 点 **采纳建议** 一键把引擎移到 GPU 所在插槽；
- ⚠ 琥珀 —— 引擎的 GPU 横跨两颗 CPU —— 正是"软件里同时勾选了 CPU0 和 CPU1 的 GPU"的场景，chip 会提示把模型收拢到同一侧的卡上。

归属判定方法：每个 PCI 设备的 `DEVPKEY_Device_LocationPaths` 首段为 `PCIROOT(<基址>)`，即其 PCIe root complex 总线窗口；把所有窗口按升序对应 NUMA 节点升序（x86 固件按 `_PXM`/插槽顺序分配总线窗口——本机实测：`PCIROOT(0)`↔NUMA0、`PCIROOT(80)`↔NUMA1）。属带说明的推断性建议（UI 悬停有说明）。无 N 卡/无 N 驱动时 chip 静默消失，零打扰。

**实测优先于推断。** 本机所有权威 GPU↔NUMA 接口全部不可用（NVML `GetMemoryAffinity` 在 Windows 返回 NOT_SUPPORTED、WMI 系统节点类为空、`nvidia-smi topo` 不支持、ACPI 邻近域键缺失），上面的对应关系是固件惯例推断，不是测量结果。若你自己的 A/B 实测显示另一侧更快，在设置里勾选 **「GPU 侧判定反了」**：所有建议 5 秒内对调，无需重启。做公平 A/B 有两个坑必须避开：
1. **换侧之后必须重启引擎再测。** `SetProcessGroupAffinity` 只搬线程、不搬已分配的内存页——移动前已映射的模型页仍留在旧插槽的内存里被远程读取（首触页局部性），这会让"错误的一侧"反而更快。流程：换侧 → 重启引擎 → 再测速。
2. 同条件对比：同 prompt、同批量、先预热，每侧各跑两轮取各自最好值。

## 钉核总闸（备份开关）

少见但真实：个别引擎初始化阶段对亲和变化敏感，被钉核时可能启动失败。头部 **钉核总闸** 复选框（UI）或 `SlotLock.exe --pause` / `--resume`（CLI）可即时冻结*一切*钉核动作——监视 tick、进程接管、手动"立即应用"全部熄火，界面照常监控。另有 `startup_grace_ms`：新进程出现后延迟若干毫秒再首次钉核（默认 0；比如设 2000 让 CUDA/线程池先完成初始化）。

## 全核模式（双插槽铺线程）

单独跑一个引擎、想让它吃满**全部 72 逻辑核**而不是一颗 CPU 的 36 核？每张引擎卡片右上角有 **全核** 芯片。打开：线程按 `第 i 个 → 组 i % N` 轮转分布到两个处理器组，每秒重钉——和钉侧模式同一套机器，只是布位表不同。关闭（或点回 CPU0/CPU1）：恢复单侧钉核。

本机 2026-12-17 实测要点：
- **不存在任何启动顺序问题。** 外部 `SetThreadGroupAffinity` 随时可跨组移动线程，进程被定组在单侧也不例外。对*已在运行*的引擎直接切换即可生效——无需启动垫片、无需 IFEO 注册表、无需重启引擎。
- Windows 里**没有"多组创建许可"这种属性**：文档中的 `PROC_THREAD_ATTRIBUTE_GROUP_AFFINITY` 收的是单个 `GROUP_AFFINITY`，只决定主线程的出生组。（早期草案里"IFEO 垫片开双组"的构想基于讹传——已实测证伪。）
- 跨插槽代价真实存在：CPU1 上的线程读 CPU0 上首触落位的模型页要走 UPI；"错侧"线程的 GPU 流量也跨插槽。全核模式面向**单引擎聚合吞吐/并发**，不是 GPU 同侧低延迟场景。此模式下 GPU 建议自动变为中性说明。
- API：`POST /api/mode {"id": "llama", "mode": "dual" | "single"}`；持久化在 `engines[].mode`。

## 为什么任务管理器 / 引擎自身都"被拒绝"（根因）

本机 72 逻辑核 > 64，Windows 启用**处理器组**：组0 = NUMA0 = CPU0 插槽（36核），
组1 = NUMA1 = CPU1 插槽。真正存在的墙：

| 通道 | 机制 | 为什么失败 |
|---|---|---|
| 任务管理器"设置相关性" | `SetProcessAffinityMask`（64 位、单组语义） | 线程横跨两个组后必然拒绝访问 → 你的"加载完就不能设"现象 |
| llama.cpp `--cpu-mask` | `SetThreadAffinityMask`（同为 64 位单组） | 源码自带注释：`ggml_thread_apply_affinity` "TODO: support > 64 CPUs"，且 Windows NUMA 钉核是空桩 |

*修正（2026-12-17）：*本表早期版本称"外部调用 `SetThreadGroupAffinity` 对未定组进程一律 ACCESS_DENIED、SeDebug 也绕不过"。重新实测：权限足够时该调用对 live 进程**跨组也成功**——全核模式正是建立在这条事实之上。当年的"被拒绝"来自上面的*旧版* API（以及权限等级不匹配），不是线程组 API 本身。

## 本软件的破解方式（实测有效）

**主通道：`SetProcessGroupAffinity`（kernelbase.dll）** —— live 进程直接跨组搬迁，
内核自动把所有线程带到目标插槽；成功定组后：
- 新建线程天然继承目标组（引擎自己扩容线程也跑不掉）；
- 线程组 API 随之解锁，进入最强形态。

**补刀通道：`SetThreadGroupAffinity` 每秒重钉** —— 清掉任何漏网/漂移线程。

进程模式徽章：`·P定` = 进程已定组（最强）；`·T线` = 进程拒绝定组
（仅出现在"先于本软件启动且线程已散在双组"的进程，Win32 内核限制），
自动回退为线程级每秒重钉，**实际落位效果等同**。`·D全核` = 线程轮转分布在两组。

## 关于"劫持"（结论）

- **启动阶段劫持：监视器本身就是**。引擎创建后 ≤1s 被抓到，此时线程还没散开，
  进程定组一次成功 → **出生即进钉核状态**，之后随便对调。这就是实测中
  llama-server 77/77 线程一步到位的原因。
- ~~IFEO 启动重定向（`Image File Execution Options\<exe>\Debugger` 指向用
  `PROC_THREAD_ATTRIBUTE_GROUP_AFFINITY` 出生的启动代理）~~ —— **实测证伪，无需**：
  Windows 不存在"多组创建属性"（文档属性只定主线程出生组），且跨组线程移动对
  live 进程本来就行。全核模式原生实现，不碰注册表。
- **运行期 DLL 注入 / 远程线程劫持：不推荐**。线程组 API + 进程组迁移已覆盖
  全部需求，注入只会引入稳定性与安全问题。

## 配置（config.json）

| 字段 | 说明 |
|---|---|
| `interval_ms` | 重钉周期（默认 1000，可在 UI 改 250~10000） |
| `locked` | 钉核总闸（false=一切钉核暂停，含手动应用；UI 开关或 `--pause`/`--resume`） |
| `startup_grace_ms` | 新进程首次钉核前的延迟毫秒（默认 0；引擎启动期对亲和敏感时设 2000~10000） |
| `apply_existing` | 是否接管"软件启动前已存在"的进程（默认 false，避免误伤） |
| `gpu_invert` | 反转 GPU↔插槽 的推断映射（默认 false）。当"换侧并重启引擎"后的实测与绿/琥珀建议矛盾时打开——实测优先于推断 |
| `lang` | 界面语言 `auto`/`zh`/`en`/`ru` |
| `engines[].exe` | 监听的进程名数组（当前：`strata.exe`、`llama-server.exe`） |
| `engines[].cpu` | 分配的物理插槽（0/1），UI 修改会即时写回 |
| `engines[].mode` | `single`（默认）= 钉在 `cpu` 一侧；`dual` = 全核模式（线程轮转分布双插槽）；`flat` = **平铺模式**：钉在本侧，但每个线程独占一颗物理核（先主后兄），消灭超线程兄弟争用——少线程重负载（CPU 专家池）常有增益；`flatdual` = **双U平铺**：跨两颗 CPU 一人一颗物理核（两侧主核交错发号）——双侧内存带宽 + 零 SMT 争用，收益取决于模型页是否真的分落两侧，值得亲手 A/B。首次开启自旋标定兄弟核（约 1 秒，原生线程、正负对照抗噪，结果缓存进 `flat_map`）；标定不过自动降级为普通钉侧/全核并稍后重试 |

当前进程名按实际环境固化：Strata = `strata.exe`（AppData\Local\Strata\components\engine\...\strata.exe）；
Llama = `llama-server.exe`（`.unsloth\llama.cpp\build\bin\Release\llama-server.exe`，由 Unsloth Studio 拉起）。
注意别把 `python.exe` 加进监控名单——两家都用 python，名字会互相撞。

## 文件说明

| 文件 | 用途 |
|---|---|
| `SlotLock.exe`（Releases 下载） | 单文件成品：免 Python，双击即用 |
| `启动控制器.bat` | 源码方式的自提权启动（找 Python → 起服务 → 开浏览器） |
| `server.py` | 全部后端（纯标准库 + ctypes，零 pip 依赖） |
| `web/` | 前端（HTML/CSS + GSAP 3.12.7 本地化 + `i18n.js` 中/英/俄三语字典，无网络也能用） |
| `probe_topology.py` | 只读诊断：拓扑 + 任意 pid 的线程落位 |
| `diag_affinity.py` / `diag_processmove.py` | 权限/进程组机制诊断（排查"拒绝访问"用） |
| `restart-helper.bat` | 内部用的重启助手 |
| `logs\slotlock.log` | exe 形态的运行日志（自动生成，超 2MB 自动截旧留新） |

实际控制台界面（双路 72 核，两引擎分别锁定 CPU1 / CPU0）：

<img width="1718" height="982" alt="局部截取_20261212_093654" src="https://github.com/user-attachments/assets/9ab5d67b-64df-400b-af37-3db8191f2562" />

## 自行打包（构建 SlotLock.exe）

需要一台能上网的 Windows，任意 Python 3.8+：

```bat
pip install pyinstaller
pyinstaller --noconfirm --clean --onefile --noconsole --uac-admin ^
  --name SlotLock --add-data "web;web" server.py
```

产物在 `dist\SlotLock.exe`（约 8 MB）。要点：

- `--uac-admin` 把 `requireAdministrator` 写进清单 → 双击必过 UAC，等同启动脚本的自提权；
- `--add-data "web;web"` 把前端整体打进单文件，运行时从临时解包目录读取；
  `config.json` 与日志则始终写在 **exe 所在目录**（可携带、可手改）；
- 无控制台窗口，故运行日志落盘到 `logs\slotlock.log`；
- 未做代码签名，浏览器/SmartScreen 首次下载可能提示"未知发布者"，属正常（本地双击不受影响）。

## 限制与备注

- 必须管理员 + SeDebugPrivilege（启动脚本已自动处理）；否则对高完整性进程全部"拒绝访问"。
- `llama.cpp` / Strata 本体**从未被修改**，全部分析均为只读；本软件只调用内核亲和 API，
  不注入、不挂起、不写内存。
- 拓扑自适应：若换机器（NUMA 与处理器组非 1:1），启动横幅会给出提示。
- 调试接口：`POST /api/shutdown` 可远程关闭服务（仅绑定 127.0.0.1）。
