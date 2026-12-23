# -*- coding: utf-8 -*-
"""插槽控制器 (Slot Lock) — 双路 CPU 引擎插槽锁定器
=====================================================

零依赖（Python 3.8+ 标准库 + ctypes）的本地高权限工具：

  * 自动发现拓扑：本机 72 逻辑核 = 2 个处理器组，组 0 = NUMA0(CPU0 插槽)，
    组 1 = NUMA1(CPU1 插槽)。"分配给哪一个 CPU" 即 "把进程所有线程钉进哪个组"。
  * 持续监控目标引擎进程（默认 strata.exe / llama-server.exe）。
    进程一出现立刻钉核，并在运行期间每个 tick（默认 1s）重钉一次，
    把漂移 / 新建线程强行卡回目标插槽。
  * 关键 API 是 SetThreadGroupAffinity（线程组亲和）。
    任务管理器的"设置相关性"走进程级 SetProcessAffinityMask，
    对线程已横跨 >64 核处理器组的进程必然失败（表现为"拒绝访问"）；
    llama.cpp 自身的 --cpu-mask 在 Windows 上同样不支持 >64 核
    （见 .unsloth/llama.cpp: ggml_thread_apply_affinity "TODO: support > 64 CPUs"）。
    线程组亲和是唯一能跨插槽移动线程的常规 API —— 这就是本工具的破解点。
  * Web UI（GSAP 动效）：每个引擎选 CPU0/CPU1，中间一键对调。

仅使用查询与亲和 API，绝不挂起 / 注入 / 杀死被监控进程。
"""

import bisect
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import socket as _socket
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ----------------------------------------------------------------------------
# Win32 绑定
# ----------------------------------------------------------------------------

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
kb = ctypes.WinDLL("kernelbase", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll", use_last_error=True)


def enable_debug_privilege():
    """启用 SeDebugPrivilege。
    目标引擎（如以 SYSTEM / 服务令牌启动的 strata.exe）线程的 DACL 会拒绝
    普通管理员句柄；启用调试特权后 OpenThread/OpenProcess 可绕过对象 DACL。
    RtlAdjustPrivilege(Privilege=20=SE_DEBUG, Enable=TRUE, CurrentThread=FALSE)
    """
    prev = ctypes.c_bool()
    try:
        ntdll.RtlAdjustPrivilege.restype = ctypes.c_int
        ntdll.RtlAdjustPrivilege.argtypes = [wt.DWORD, wt.BOOL, wt.BOOL,
                                             ctypes.POINTER(ctypes.c_bool)]
        return ntdll.RtlAdjustPrivilege(20, True, False, ctypes.byref(prev)) == 0
    except Exception:  # noqa
        return False

INVALID_HANDLE = ctypes.c_void_p(-1).value


class GROUP_AFFINITY(ctypes.Structure):
    _fields_ = [
        ("Mask", ctypes.c_size_t),          # KAFFINITY（组内位掩码）
        ("Group", wt.WORD),
        ("Reserved", wt.WORD * 3),
    ]


class PROC_NUM(ctypes.Structure):
    _fields_ = [
        ("Group", wt.WORD),
        ("Number", ctypes.c_ubyte),
        ("Reserved", ctypes.c_ubyte),
    ]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class THREADENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ThreadID", wt.DWORD),
        ("th32OwnerProcessID", wt.DWORD),
        ("tpBasePri", wt.LONG),
        ("tpDeltaPri", wt.LONG),
        ("dwFlags", wt.DWORD),
    ]


TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPTHREAD = 0x00000004
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_SET_INFORMATION = 0x0200
THREAD_QUERY_LIMITED_INFORMATION = 0x0008
THREAD_SET_LIMITED_INFORMATION = 0x0004
THREAD_SET_INFORMATION = 0x0020

k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.CloseHandle.restype = wt.BOOL
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.OpenThread.restype = wt.HANDLE
k32.OpenThread.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.GetActiveProcessorGroupCount.restype = wt.WORD
k32.GetActiveProcessorCount.restype = wt.DWORD
k32.GetActiveProcessorCount.argtypes = [wt.WORD]
k32.GetNumaProcessorNodeEx.restype = wt.BOOL
k32.GetNumaProcessorNodeEx.argtypes = [ctypes.POINTER(PROC_NUM), ctypes.POINTER(wt.WORD)]
k32.GetProcessGroupAffinity.restype = wt.BOOL
k32.GetProcessGroupAffinity.argtypes = [wt.HANDLE, ctypes.POINTER(GROUP_AFFINITY)]
k32.SetThreadGroupAffinity.restype = wt.BOOL
k32.SetThreadGroupAffinity.argtypes = [wt.HANDLE, ctypes.POINTER(GROUP_AFFINITY)]
# 真正的杀器：进程级处理器组迁移。live 进程可直接执行、可跨组、
# 内核自动搬迁全部线程，且不要求目标是 group-aware 进程。
# 注意它不在 kernel32 导出，必须从 kernelbase 取。
kb.SetProcessGroupAffinity.restype = wt.BOOL
kb.SetProcessGroupAffinity.argtypes = [wt.HANDLE, ctypes.POINTER(GROUP_AFFINITY)]
k32.GetThreadGroupAffinity.restype = wt.BOOL
k32.GetThreadGroupAffinity.argtypes = [wt.HANDLE, ctypes.POINTER(GROUP_AFFINITY)]
k32.SetProcessAffinityMask.restype = wt.BOOL
k32.SetProcessAffinityMask.argtypes = [wt.HANDLE, ctypes.c_size_t]

ERR_TEXT = {
    5: "拒绝访问（请以管理员身份运行，或目标完整性级别更高）",
    87: "参数错误",
    122: "进程横跨多个处理器组（正常现象，逐线程处理）",
    193: "目标进程无效",
}


def err_text(code):
    return ERR_TEXT.get(code, f"Win32 错误 {code}")


# ----------------------------------------------------------------------------
# 拓扑发现：NUMA 节点(=物理 CPU 插槽) -> (处理器组, 组内掩码)
# ----------------------------------------------------------------------------

def discover_sockets():
    """返回 {cpu_id: {"group","mask","cpu_count","cross_group"}}。
    本机等到 NUMA 节点与处理器组 1:1（组 0=CPU0，组 1=CPU1）。
    若某节点横跨多组（异构机器），取覆盖最多的组并在日志中提示。"""
    node_groups = {}  # node -> {group: [cpu_idx_in_group]}
    ngroups = k32.GetActiveProcessorGroupCount()
    for g in range(ngroups):
        ncpu = k32.GetActiveProcessorCount(g)
        for i in range(ncpu):
            pn = PROC_NUM(Group=g, Number=i & 0xFF)
            node = wt.WORD(0xFFFF)
            if k32.GetNumaProcessorNodeEx(ctypes.byref(pn), ctypes.byref(node)):
                node_groups.setdefault(node.value, {}).setdefault(g, []).append(i)
            else:  # 查询失败则按组号视为节点（保守回退）
                node_groups.setdefault(g, {}).setdefault(g, []).append(i)
    sockets = {}
    for node, groups in sorted(node_groups.items()):
        g, cpus = max(groups.items(), key=lambda kv: len(kv[1]))
        mask = 0
        for c in cpus:
            mask |= 1 << c
        sockets[node] = {
            "group": g,
            "mask": mask,
            "cpu_count": len(cpus),
            "cross_group": len(groups) > 1,
        }
    return sockets


# ----------------------------------------------------------------------------
# NVIDIA GPU 亲和探测（只适配 N 卡；无 N 卡 / 无驱动时整体静默降级）
# ----------------------------------------------------------------------------
#
# 原理（本机 E5-2686 v4 ×2 + 2×V100 实测）：
#   1) nvidia-smi --query-compute-apps=pid,gpu_bus_id  → 哪个进程在用哪块卡（PCI 总线号）
#   2) 每个 PCI 设备的 DEVPKEY_Device_LocationPaths（cfgmgr32，pid 37）首段
#      形如 "PCIROOT(80)#..."，即该设备所属 root complex 的总线窗口基址；
#      收集全机 PCI 设备即可得到各插槽的总线窗口（如 0x00 / 0x80）。
#   3) 总线号落在哪个窗口 → 第几个 root complex → 按升序对应第几个 NUMA 节点
#      （=本工具的 CPU 插槽号）。x86 固件按 _PXM 顺序分配总线窗口，
#      本机交叉验证：PCI0↔bus0-0x7F↔NUMA0，PCI1↔bus0x80+-↔NUMA1。
#   4) 引擎所有进程用到的 GPU 若跨两个总线窗口 → 正是"跨插槽走 UPI/QPI
#      交换总线"的降速根源，直接标红；若 GPU 插槽 ≠ 引擎当前锁定插槽 → 建议改配。

cfg32 = ctypes.WinDLL("cfgmgr32", use_last_error=True)


class DEVPROPKEY(ctypes.Structure):
    _fields_ = [("d1", wt.DWORD), ("d2", wt.WORD), ("d3", wt.WORD),
                ("d4", wt.BYTE * 8), ("pid", wt.DWORD)]


# DEVPKEY_Device 类别 {a45c254e-df1c-4efd-8020-67d146a850e0}，pid 37 = LocationPaths
_K_LOCPATHS = DEVPROPKEY(0xa45c254e, 0xdf1c, 0x4efd,
                         (wt.BYTE * 8)(0x80, 0x20, 0x67, 0xd1, 0x46, 0xa8, 0x50, 0xe0), 37)
cfg32.CM_Locate_DevNodeW.argtypes = [ctypes.POINTER(wt.DWORD), wt.LPCWSTR, wt.ULONG]
cfg32.CM_Get_DevNode_PropertyW.argtypes = [
    wt.DWORD, ctypes.POINTER(DEVPROPKEY), ctypes.POINTER(wt.DWORD),
    ctypes.c_void_p, ctypes.POINTER(wt.ULONG), wt.DWORD]

_ROOT_RE = re.compile(r"PCIROOT\(([0-9A-Fa-f]+)\)")
_BASES_CACHE = None


def _locpaths_first(inst):
    vt = wt.DWORD(0)
    sz = wt.ULONG(4096)
    buf = (ctypes.c_ubyte * 4096)()
    if cfg32.CM_Get_DevNode_PropertyW(inst, ctypes.byref(_K_LOCPATHS),
                                      ctypes.byref(vt), buf, ctypes.byref(sz), 0):
        return ""
    if vt.value not in (0x12, 0x2012, 0x10, 0x2010):  # STRING / STRING_LIST（实测本机为 0x2012）
        return ""
    return ctypes.cast(buf, ctypes.c_wchar_p).value or ""


def pci_root_bases():
    """全机 PCIROOT 总线窗口基址升序表；进程内缓存（硬件拓扑静态）。"""
    global _BASES_CACHE
    if _BASES_CACHE is not None:
        return _BASES_CACHE
    bases = set()
    try:
        raw = ctypes.create_unicode_buffer(262144)
        if cfg32.CM_Get_Device_ID_ListW("PCI", raw, 524288, 3) == 0:
            whole = ctypes.wstring_at(ctypes.addressof(raw), 262144)
            for dev in whole.split("\x00"):
                if not dev:
                    continue
                inst = wt.DWORD(0)
                if cfg32.CM_Locate_DevNodeW(ctypes.byref(inst), dev, 0):
                    continue
                m = _ROOT_RE.match(_locpaths_first(inst.value))
                if m:
                    bases.add(int(m.group(1), 16))
    except Exception:  # noqa  探测失败仅降级
        pass
    # 固件常把“窗口终点”设备（uncore 等）的路径写成下一窗口基址-1，
    # 例如本机 PCIROOT(7F)/PCIROOT(FF)。凡 base+1 仍是 base 者视为终点剔除。
    ordered = sorted(bases)
    _BASES_CACHE = [b for i, b in enumerate(ordered)
                    if i + 1 >= len(ordered) or b + 1 != ordered[i + 1]]
    return _BASES_CACHE


class GpuAdvisor:
    """GPU↔插槽匹配顾问。run 循环每 5s（探测失败 30s）刷新一次，UI 只读快照。"""

    def __init__(self, core):
        self.core = core
        self.smi = self._find_smi()
        self.next_at = 0.0
        self.data = {"available": False,
                     "reason": "" if self.smi else "no_smi",
                     "gpus": [], "advice": {}}

    @staticmethod
    def _find_smi():
        cands = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                              "System32", "nvidia-smi.exe"),
                 os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                              "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe")]
        for p in cands:
            if os.path.isfile(p):
                return p
        try:
            r = subprocess.run(["where", "nvidia-smi"], capture_output=True,
                               text=True, errors="replace", timeout=5,
                               creationflags=_NO_WINDOW)
            for line in (r.stdout or "").splitlines():
                if line.strip().lower().endswith("nvidia-smi.exe"):
                    return line.strip()
        except Exception:  # noqa
            pass
        return None

    def _smi(self, args):
        try:
            r = subprocess.run([self.smi] + args, capture_output=True, text=True,
                               errors="replace", timeout=4, creationflags=_NO_WINDOW)
            if r.returncode != 0:
                return None
            return [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
        except Exception:  # noqa
            return None

    def maybe_refresh(self):
        now = time.time()
        if now < self.next_at:
            return
        self.next_at = now + (5.0 if self.smi else 30.0)
        try:
            self._refresh()
        except Exception:  # noqa  永不影响监控主循环
            pass

    def _refresh(self):
        core = self.core
        if not self.smi:
            self.smi = self._find_smi()  # 驱动可能后装
            if not self.smi:
                return
        gpu_rows = self._smi(["--query-gpu=index,name,pci.bus_id",
                              "--format=csv,noheader,nounits"])
        if gpu_rows is None:
            self.data = {"available": False, "reason": "query_fail",
                         "gpus": [], "advice": {}}
            return

        def bus_of(s):  # "00000000:81:00.0" -> 0x81
            try:
                return int(s.split(":")[1], 16)
            except Exception:  # noqa
                return None

        gpus = []
        for row in gpu_rows:
            parts = [p.strip() for p in row.split(",")]
            if len(parts) >= 3:
                gpus.append({"index": parts[0], "name": parts[1],
                             "bus": parts[2], "busnum": bus_of(parts[2])})
        apps = self._smi(["--query-compute-apps=pid,gpu_bus_id",
                          "--format=csv,noheader,nounits"]) or []
        pid_bus = {}
        for row in apps:
            parts = [p.strip() for p in row.split(",")]
            if len(parts) >= 2:
                try:
                    pid_bus[int(parts[0])] = bus_of(parts[1])
                except ValueError:
                    pass

        bases = pci_root_bases()
        sock_list = sorted(core.sockets)
        invert = bool(core.cfg.get("gpu_invert", False))

        def bus_to_socket(b):
            """总线号 -> (插槽号, 是否可靠)。总线窗口按升序对应 NUMA 节点升序；
            gpu_invert=True 时两侧对调（用户实测优先于固件惯例推断）。"""
            if b is None or not bases or not sock_list:
                return None, False
            idx = bisect.bisect_right(bases, b) - 1
            if idx < 0:
                idx = 0
            if len(bases) != len(sock_list):
                idx = min(idx, len(sock_list) - 1)
                if len(bases) == 1 and len(sock_list) > 1 and bases[0] > 0x7F:
                    idx = len(sock_list) - 1  # 只见到远端窗口：大概率是第二个插槽
                ok = False
            else:
                ok = True
            if invert:
                idx = len(sock_list) - 1 - idx
            return sock_list[idx], ok

        name_by_bus = {g["busnum"]: g["name"] for g in gpus if g["busnum"] is not None}
        advice = {}
        for eng in core.cfg["engines"]:
            with core.lock:
                pids = list(core.rt[eng["id"]]["pids"].keys())
            socks, used, unknown = {}, [], False
            for pid in pids:
                b = pid_bus.get(pid)
                if b is None:
                    continue
                s, ok = bus_to_socket(b)
                if s is None:
                    unknown = True
                    continue
                socks[s] = socks.get(s, 0) + 1
                used.append({"pid": pid, "bus": "%02X" % b,
                             "socket": s, "name": name_by_bus.get(b, "GPU")})
            if not used and not unknown:
                continue  # 该引擎当前没有 GPU 上下文
            item = {"gpus": used}
            if eng.get("mode") in ("dual", "flatdual") and len(core.sockets) > 1:
                item["dual"] = True   # 跨侧模式：跨插槽是有意为之，不再报"交叉"
                advice[eng["id"]] = item
                continue
            if len(socks) > 1:
                item["span"] = True          # 跨插槽：正是降速核心源头
            elif len(socks) == 1:
                sug = next(iter(socks))
                item["suggest"] = sug
                item["mismatch"] = (sug != eng.get("cpu"))
            else:
                item["unknown"] = True
            advice[eng["id"]] = item
        self.data = {"available": True, "reason": "",
                     "gpus": [{"index": g["index"], "name": g["name"], "bus": g["bus"]}
                              for g in gpus],
                     "advice": advice}


# ----------------------------------------------------------------------------
# 进程 / 线程枚举
# ----------------------------------------------------------------------------

def enum_processes():
    out = []
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE:
        return out
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if k32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                out.append((entry.th32ProcessID, entry.szExeFile))
                if not k32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        k32.CloseHandle(snap)
    return out


def enum_threads(pid):
    out = []
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    if not snap or snap == INVALID_HANDLE:
        return out
    try:
        entry = THREADENTRY32()
        entry.dwSize = ctypes.sizeof(THREADENTRY32)
        if k32.Thread32First(snap, ctypes.byref(entry)):
            while True:
                if entry.th32OwnerProcessID == pid:
                    out.append(entry.th32ThreadID)
                if not k32.Thread32Next(snap, ctypes.byref(entry)):
                    break
    finally:
        k32.CloseHandle(snap)
    return out


# ----------------------------------------------------------------------------
# 钉核核心
# ----------------------------------------------------------------------------

def pin_process(pid, sock):
    """把 pid 整体钉到 sock={"group","mask"}（=目标物理 CPU 插槽）。

    两级机制（实测于本机 E5-2686 v4 ×2 / 72 逻辑核 / 双处理器组）：
      1) SetProcessGroupAffinity —— 主通道。live 进程直接跨组搬迁，
         内核自动把所有线程带到目标组；成功一次后进程被“定组”，
         之后新建线程天然继承目标组。目标进程不需要 group-aware。
      2) SetThreadGroupAffinity  —— 补刀。进程定组后线程组 API 即解锁，
         清掉任何残留/漏网线程（这些 API 对未定组进程会一律
         ERROR_ACCESS_DENIED —— 这正是任务管理器/llama.cpp 被“拒绝”的根源）。
    只做亲和设置，不挂起 / 不写内存 / 不注入。"""
    res = {"total": 0, "ok": 0, "drift_before": 0, "fails": {}, "proc_group": None,
           "proc_moved": False, "proc_move_err": None, "proc_mask_err": None}
    hproc = k32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_QUERY_INFORMATION
        | PROCESS_SET_INFORMATION, False, pid)
    if not hproc:
        code = ctypes.get_last_error()
        res["fails"][code] = res["fails"].get(code, 0) + 1
        res["fatal"] = code
        return res
    try:
        ga = GROUP_AFFINITY()
        if k32.GetProcessGroupAffinity(hproc, ctypes.byref(ga)):
            res["proc_group"] = ga.Group

        target = GROUP_AFFINITY(Mask=sock["mask"], Group=sock["group"])

        # —— 主通道：进程级组迁移（幂等，可在每个 tick 重复调用） ——
        if res["proc_group"] != sock["group"] or res["proc_group"] is None:
            if kb.SetProcessGroupAffinity(hproc, ctypes.byref(target)):
                res["proc_moved"] = True
                res["proc_group"] = sock["group"]
            else:
                res["proc_move_err"] = ctypes.get_last_error()

        # —— 进程 64 位亲和掩码（进程已定组时有效；失败无害） ——
        if res["proc_group"] == sock["group"]:
            if not k32.SetProcessAffinityMask(hproc, ctypes.c_size_t(sock["mask"])):
                res["proc_mask_err"] = ctypes.get_last_error()

        # —— 补刀：逐线程组亲和（QUERY_INFORMATION=0x40 才能读到真实组） ——
        for tid in enum_threads(pid):
            res["total"] += 1
            h = k32.OpenThread(
                THREAD_SET_LIMITED_INFORMATION | THREAD_SET_INFORMATION
                | 0x0040, False, tid)
            if not h:
                code = ctypes.get_last_error()
                res["fails"][code] = res["fails"].get(code, 0) + 1
                continue
            try:
                cur = GROUP_AFFINITY()
                got = k32.GetThreadGroupAffinity(h, ctypes.byref(cur))
                if not (got and cur.Group == target.Group and cur.Mask == target.Mask):
                    res["drift_before"] += 1
                    if k32.SetThreadGroupAffinity(h, ctypes.byref(target)):
                        res["ok"] += 1
                    else:
                        code = ctypes.get_last_error()
                        res["fails"][code] = res["fails"].get(code, 0) + 1
                else:
                    res["ok"] += 1  # 已在目标组，无需写
            finally:
                k32.CloseHandle(h)
    finally:
        k32.CloseHandle(hproc)
    return res


def pin_process_dual(pid, socks):
    """全核模式：把线程轮转分布到所有处理器组（第 i 个线程 → socks[i % N]）。

    与钉侧模式互斥的两条实测事实（2026-12-17 本机）：
      * SetThreadGroupAffinity 可被外部进程跨组调用——即使目标进程只被
        限定在单组，无需任何“多组许可”（所谓多组创建属性在 Windows 里
        并不存在；文档里的 GROUP_AFFINITY 属性只是给主线程选出生组）。
      * SetProcessGroupAffinity 只能把整个进程放进单一个组——跨组分布时
        必须跳过定组，改为纯线程级布位，每秒重钉兜底新线程。
    """
    res = {"total": 0, "ok": 0, "drift_before": 0, "fails": {}, "proc_group": None,
           "proc_moved": False, "proc_move_err": None, "proc_mask_err": None,
           "dual": True, "pgroups": {}}
    for i, tid in enumerate(enum_threads(pid)):
        tgt = socks[i % len(socks)]
        target = GROUP_AFFINITY(Mask=tgt["mask"], Group=tgt["group"])
        res["total"] += 1
        h = k32.OpenThread(
            THREAD_SET_LIMITED_INFORMATION | THREAD_SET_INFORMATION
            | 0x0040, False, tid)
        if not h:
            code = ctypes.get_last_error()
            res["fails"][code] = res["fails"].get(code, 0) + 1
            continue
        try:
            cur = GROUP_AFFINITY()
            got = k32.GetThreadGroupAffinity(h, ctypes.byref(cur))
            if not (got and cur.Group == target.Group and cur.Mask == target.Mask):
                res["drift_before"] += 1
                if k32.SetThreadGroupAffinity(h, ctypes.byref(target)):
                    res["ok"] += 1
                else:
                    code = ctypes.get_last_error()
                    res["fails"][code] = res["fails"].get(code, 0) + 1
                    continue
            else:
                res["ok"] += 1
            g = str(target.Group)
            res["pgroups"][g] = res["pgroups"].get(g, 0) + 1
        finally:
            k32.CloseHandle(h)
    return res


# ----------------------------------------------------------------------------
# 平铺模式：一侧钉核 + 每线程独占一颗物理核（避开超线程兄弟争用）
#
# 兄弟核映射由 tools\SiblingCal.exe（原生线程标定器）实测得出——纯 Python 自旋
# 会被 GIL 串行化而彻底失真，Win32 拓扑 API 在 19045 上的 core 条目又是未公开
# 变体布局。标定器用"吞吐型 8 链自旋 + 逐对现基线 + 正负双对照"：
# 兄弟对比率≈0.6、非兄弟≈1.0，噪声下输出 none → 本侧自动降级为普通钉侧，
# 60 秒冷却后重试，成功才缓存进 config.flat_map。
# ----------------------------------------------------------------------------


def calibrate_siblings(group, ncpu):
    """返回 [(primary_bit, sibling_bit), ...] 或 None。经 SiblingCal.exe 实测。"""
    if ncpu < 4:
        return None
    exe = os.path.join(RES_DIR, "SiblingCal.exe")
    if not os.path.exists(exe):
        alt = os.path.join(RES_DIR, "tools", "SiblingCal.exe")  # 脚本态
        if os.path.exists(alt):
            exe = alt
    if not os.path.exists(exe):
        return None
    try:
        r = subprocess.run([exe, str(group)], capture_output=True, text=True,
                           timeout=30, creationflags=_NO_WINDOW)
        lines = (r.stdout or "").strip().splitlines()
        out = lines[-1] if lines else ""
        if out.startswith("["):
            m = json.loads(out)
            if (isinstance(m, list) and m
                    and all(isinstance(c, list) and len(c) == 2 for c in m)):
                return [(int(c[0]), int(c[1])) for c in m]
    except Exception:  # noqa
        pass
    return None


def build_flat_pattern(socks, maps):
    """把多组的物理核合成"一人一物理核"的发号顺序：
    先各组主逻辑核交错轮转（17 个工人 ≈ 每组 9 个，全在不同物理核），
    核用满后再上兄弟逻辑核。socks=[(cpu,sock)...]，maps={group:[(主,兄)...]}。"""
    prim, sib = [], []
    lists = [(maps[s["group"]], s["group"]) for _, s in socks
             if maps.get(s["group"])]
    if not lists:
        return None
    maxlen = max(len(m) for m, _ in lists)
    for i in range(maxlen):
        for m, g in lists:
            if i < len(m):
                prim.append((g, m[i][0]))
                sib.append((g, m[i][1]))
    return prim + sib


def _apply_flat_pattern(pid, pattern):
    res = {"total": 0, "ok": 0, "drift_before": 0, "fails": {}, "proc_group": None,
           "proc_moved": False, "proc_move_err": None, "proc_mask_err": None,
           "dual": False, "flat": True, "pgroups": {}}
    for i, tid in enumerate(enum_threads(pid)):
        g, bit = pattern[i % len(pattern)]
        target = GROUP_AFFINITY(Mask=1 << bit, Group=g)
        res["total"] += 1
        h = k32.OpenThread(
            THREAD_SET_LIMITED_INFORMATION | THREAD_SET_INFORMATION
            | 0x0040, False, tid)
        if not h:
            code = ctypes.get_last_error()
            res["fails"][code] = res["fails"].get(code, 0) + 1
            continue
        try:
            cur = GROUP_AFFINITY()
            got = k32.GetThreadGroupAffinity(h, ctypes.byref(cur))
            if not (got and cur.Group == target.Group and cur.Mask == target.Mask):
                res["drift_before"] += 1
                if k32.SetThreadGroupAffinity(h, ctypes.byref(target)):
                    res["ok"] += 1
                else:
                    code = ctypes.get_last_error()
                    res["fails"][code] = res["fails"].get(code, 0) + 1
                    continue
            else:
                res["ok"] += 1
            key = str(target.Group)
            res["pgroups"][key] = res["pgroups"].get(key, 0) + 1
        finally:
            k32.CloseHandle(h)
    return res


def pin_process_flat(pid, sock, cores):
    """平铺（单侧）：同侧钉核，每线程独占一颗物理核（先主后兄，超量轮转）。
    无兄弟映射(cores=None)时降级为单侧全组掩码的纯线程布位。"""
    if not cores:
        return pin_process_dual(pid, [sock])
    pattern = [(sock["group"], b) for b in
               [c[0] for c in cores] + [c[1] for c in cores]]
    return _apply_flat_pattern(pid, pattern)


def pin_process_flatdual(pid, pattern, sock_list):
    """双U平铺：跨两组，一人一颗物理核。映射不全时降级为普通全核轮转。"""
    if not pattern:
        return pin_process_dual(pid, sock_list)
    return _apply_flat_pattern(pid, pattern)


# ----------------------------------------------------------------------------
# 配置
# ----------------------------------------------------------------------------
# 路径三兄弟：
#   脚本态   —— 配置与 web 资源都在脚本旁
#   exe 态   —— 配置在 exe 旁（可携带、可编辑），web 资源在 PyInstaller 解包目录
FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    HERE = os.path.dirname(os.path.abspath(sys.executable))
    RES_DIR = getattr(sys, "_MEIPASS", HERE)
else:
    HERE = os.path.dirname(os.path.abspath(__file__))
    RES_DIR = HERE
CONFIG_PATH = os.path.join(HERE, "config.json")

DEFAULT_CONFIG = {
    "port": 8757,
    "interval_ms": 1000,
    "lang": "auto",  # auto=跟随浏览器；或 zh / en / ru
    # 总闸：false = 完全暂停一切钉核动作（含手动按钮），作为“锁定导致引擎
    # 启动失败”等情况的逃生开关。等价命令行 SlotLock.exe --pause / --resume。
    "locked": True,
    # 新进程出现后宽限多少毫秒再钉核（默认 0=立即）。个别引擎初始化阶段
    # 对亲和敏感时，可设 2000~10000 让它先完成 CUDA/线程池初始化。
    "startup_grace_ms": 0,
    # GPU↔插槽归属翻转：判定依赖“PCIe 总线窗口升序 ↔ NUMA 节点升序”的
    # x86 固件惯例（本机无 NVML/topo/DEVPKEY 权威源可查）。若你的引擎实测
    # 与软件建议相反（换侧需重启引擎以重置页内存落位后再比较），打开即可。
    "gpu_invert": False,
    # 对“软件启动前就已存在”的进程是否自动钉核。默认 False：
    # 只接管软件启动后新出现的进程（不打扰当前正在运行的 strata）。
    # UI 上的“对已运行进程应用”可随时打开。
    "apply_existing": False,
    # 平铺模式的兄弟核标定缓存（组号 -> [[主,兄],...]；空数组=该机标定失败，平铺自动降级）
    "flat_map": {},
    "engines": [
        {"id": "strata", "label": "Strata 引擎", "exe": ["strata.exe"],
         "cpu": 1, "apply": True},
        {"id": "llama", "label": "Llama 引擎", "exe": ["llama-server.exe"],
         "cpu": 0, "apply": True},
    ],
}


def load_config():
    cfg = None
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as e:  # noqa
            print(f"[警告] config.json 解析失败（{e}），使用默认配置")
    if not cfg or not cfg.get("engines"):
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        save_config(cfg)
    # 补全缺省字段
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, json.loads(json.dumps(v)))
    return cfg


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


# ----------------------------------------------------------------------------
# 核心状态 + 监控线程
# ----------------------------------------------------------------------------

class Core:
    def __init__(self, cfg, sockets):
        self.cfg = cfg
        self.sockets = sockets
        self.lock = threading.RLock()
        self.tick = 0
        self.started = time.time()
        self.log = deque(maxlen=220)
        self._log_id = 0
        # 运行时：engine_id -> {"pids": {pid: {...}}, ...}
        self.rt = {}
        for e in cfg["engines"]:
            self.rt[e["id"]] = {"pids": {}}
        self._flat_try = {}     # 平铺标定失败冷却（内存态）
        self._flat_warned = set()
        self.admin = bool(shell32.IsUserAnAdmin())
        # GPU 匹配顾问（无 NVIDIA 环境自动静默）
        try:
            self.gpu = GpuAdvisor(self)
        except Exception:  # noqa
            self.gpu = None

    # ---- 日志（结构化：key + params，由前端 i18n 渲染） ----
    def log_add(self, key, level="info", **params):
        with self.lock:
            self._log_id += 1
            self.log.append({
                "id": self._log_id,
                "t": time.strftime("%H:%M:%S"),
                "level": level,
                "key": key,
                "params": params,
            })

    # ---- 钉核（对单 pid） ----
    def _engine_cpu(self, eng):
        cpu = eng.get("cpu")
        if cpu not in self.sockets:
            cpu = next(iter(self.sockets))
        return cpu, self.sockets[cpu]

    def _flat_cores(self, group):
        """取（或标定）该组的兄弟核映射。成功才写配置缓存；失败只记内存冷却
        （60s 后重试），期间平铺自动降级为单侧全组掩码——绝不误伤。"""
        cfgm = self.cfg.setdefault("flat_map", {})
        key = str(group)
        if cfgm.get(key):
            return [tuple(c) for c in cfgm[key]]
        now = time.time()
        if now - self._flat_try.get(key, 0) < 60:
            return None
        self._flat_try[key] = now
        ncpu = k32.GetActiveProcessorCount(wt.WORD(group))
        m = None
        for _ in range(2):
            m = calibrate_siblings(group, ncpu)
            if m:
                break
        if m:
            cfgm[key] = [list(c) for c in m]
            try:
                save_config(self.cfg)
            except Exception:  # noqa
                pass
            return [tuple(c) for c in m]
        if key not in self._flat_warned:
            self._flat_warned.add(key)
            self.log_add("flat_calib_fail", "warn")
        return None

    def apply_pid(self, eng, pid, info, reason):
        cpu, sock = self._engine_cpu(eng)
        mode = eng.get("mode", "single")
        dual = mode == "dual" and len(self.sockets) > 1
        flat = mode == "flat"
        flatdual = mode == "flatdual" and len(self.sockets) > 1
        if dual:
            res = pin_process_dual(pid, [self.sockets[c] for c in sorted(self.sockets)])
            cpu_label = "+".join(str(c) for c in sorted(self.sockets))
        elif flatdual:
            socks_list = [self.sockets[c] for c in sorted(self.sockets)]
            maps = {s["group"]: self._flat_cores(s["group"]) for s in socks_list}
            pattern = build_flat_pattern(
                [(c, self.sockets[c]) for c in sorted(self.sockets)], maps)
            res = pin_process_flatdual(pid, pattern, socks_list)
            cpu_label = "+".join(str(c) for c in sorted(self.sockets))
        elif flat:
            res = pin_process_flat(pid, sock, self._flat_cores(sock["group"]))
            cpu_label = cpu
        else:
            res = pin_process(pid, sock)
            cpu_label = cpu
        info.update({
            "total": res["total"], "ok": res["ok"],
            "drift_before": res["drift_before"],
            "fails": res["fails"], "proc_group": res["proc_group"],
            "proc_moved": res["proc_moved"],
            "proc_move_err": res["proc_move_err"],
            "proc_mask_err": res["proc_mask_err"],
            "dual": dual, "flat": flat or flatdual, "pgroups": res.get("pgroups") or {},
            "fatal": res.get("fatal"),
            "last": time.time(), "last_reason": reason,
        })
        # 结果分级：
        #   - 全核模式                  -> 模式 D（线程轮转分布所有组）
        #   - 平铺模式                  -> 模式 F（同侧，每物理核一工人）
        #   - 进程定组成功            -> 模式 P（最强，新线程自动继承）
        #   - 进程拒绝定组(如已横跨组) -> 模式 T：线程级每秒重钉，效果等效
        #   - 只有零星线程失败(6/87 竞态) -> 忽略
        #   - 半数以上线程失败        -> 真错误
        if dual:
            info["mode"] = "D"
        elif flat or flatdual:
            info["mode"] = "F"
        else:
            info["mode"] = "P" if res["proc_group"] == sock["group"] else "T"
        if res.get("fatal"):
            info["status"] = "error"
            self.log_add("pid_fatal", "err", label=eng["label"], pid=pid, err=res["fatal"])
            return info
        fail_core = sum(n for c, n in res["fails"].items() if c not in (6, 87))
        if res.get("proc_move_err"):
            if fail_core >= max(1, res["total"] // 2) or res["total"] == 0:
                info["status"] = "error"
                self.log_add("move_reject_hard", "err", label=eng["label"], pid=pid,
                             err=res["proc_move_err"])
                return info
            if not info.get("move_warned"):
                info["move_warned"] = True
                self.log_add("move_reject_fallback", "warn", label=eng["label"], pid=pid)
        elif fail_core and fail_core >= max(1, res["total"] // 2):
            info["status"] = "error"
            self.log_add("pin_partial_fail", "warn", label=eng["label"], pid=pid,
                         ok=res["ok"], total=res["total"],
                         codes=[[c, n] for c, n in res["fails"].items()])
            return info
        if info.get("status") != "pinned" or reason in ("detect", "manual", "keep"):
            info["status"] = "pinned"
        if res["drift_before"] and reason == "keep":
            self.log_add("drift_fixed", "ok", label=eng["label"], pid=pid,
                         drift=res["drift_before"], cpu=cpu_label)
        elif reason == "detect":
            self.log_add("pinned_new", "ok", label=eng["label"], pid=pid,
                         ok=res["ok"], total=res["total"], cpu=cpu_label)
        return info

    # ---- 每 tick：发现 + 重钉 ----
    def tick_once(self):
        self.tick += 1
        locked = self.cfg.get("locked", True)
        grace = float(self.cfg.get("startup_grace_ms", 0) or 0) / 1000.0
        procs = enum_processes()
        now = time.time()
        with self.lock:
            engines = list(self.cfg["engines"])
        for eng in engines:
            names = {n.lower() for n in eng.get("exe", [])}
            matched = [pid for pid, name in procs if name.lower() in names]
            rt = self.rt[eng["id"]]
            pids = rt["pids"]
            # 移除已退出进程
            for pid in list(pids.keys()):
                if pid not in matched:
                    self.log_add("pid_exited", "info", label=eng["label"], pid=pid)
                    del pids[pid]
            if not locked:
                continue  # 总闸关闭：只登记进程，绝不钉核
            # 新出现的进程
            for pid in matched:
                if pid not in pids:
                    # 首个 tick 看到 = 软件启动前就存在；之后的 tick 才可能是新进程
                    after_start = self.tick > 1
                    pids[pid] = {
                        "pid": pid, "seen_at": now, "after_start": after_start,
                        "force": False, "status": "watching",
                        "total": 0, "ok": 0, "drift_before": 0, "fails": {},
                    }
                    info = pids[pid]
                    authorized = eng.get("apply", True) and (
                        after_start or self.cfg.get("apply_existing", False))
                    if authorized:
                        if grace > 0:
                            info["grace_until"] = now + grace  # 宽限后在重钉段补钉
                        else:
                            info["applied"] = True
                            self.apply_pid(eng, pid, info, "detect")
                    else:
                        self.log_add("pid_preexist", "info", label=eng["label"], pid=pid)
            # 对已知进程按策略重钉
            for pid in matched:
                info = pids.get(pid)
                if info is None:
                    continue
                if info.get("grace_until") and now < info["grace_until"]:
                    continue  # 启动宽限期：让引擎先完成初始化
                if info.get("status") == "watching" and not (
                        eng.get("apply", True) and (
                            self.cfg.get("apply_existing", False)
                            or info["after_start"] or info["force"])):
                    continue  # 未授权被动钉核（软件启动前就存在的进程）
                if not eng.get("apply", True) and not info["force"]:
                    continue
                if info.get("status") == "error" and time.time() - info.get("last", 0) < 3:
                    continue  # 出错退避 3s，避免刷屏
                rsn = "keep" if info.get("applied") else "detect"
                info["applied"] = True
                self.apply_pid(eng, pid, info, rsn)

    def run(self, stop_evt):
        while not stop_evt.is_set():
            t0 = time.time()
            try:
                self.tick_once()
            except Exception as e:  # noqa  监控线程永不崩溃
                self.log_add("watch_err", "err", err=repr(e))
            if self.gpu:
                self.gpu.maybe_refresh()
            dt = (time.time() - t0)
            wait = max(0.05, self.cfg["interval_ms"] / 1000.0 - dt)
            stop_evt.wait(wait)

    # ---- 供 API 调用 ----
    def engine_by_id(self, eid):
        for e in self.cfg["engines"]:
            if e["id"] == eid:
                return e
        return None

    def force_apply(self, eng):
        """立即对当前匹配的所有进程钉核（用户显式操作，无视 apply_existing）。
        总闸关闭时一切钉核（含手动）都被拒绝——这就是备份开关的意义。"""
        if not self.cfg.get("locked", True):
            return []
        names = {n.lower() for n in eng.get("exe", [])}
        matched = [pid for pid, name in enum_processes() if name.lower() in names]
        rt = self.rt[eng["id"]]
        for pid in matched:
            info = rt["pids"].setdefault(pid, {
                "pid": pid, "seen_at": time.time(), "after_start": False,
                "force": True, "status": "watching", "total": 0, "ok": 0,
                "drift_before": 0, "fails": {},
            })
            info["force"] = True
            self.apply_pid(eng, pid, info, "manual")
        return matched

    def swap(self):
        engs = [e for e in self.cfg["engines"]]
        if len(engs) < 2:
            return False
        cpus = [e.get("cpu") for e in engs]
        cpus = cpus[1:] + cpus[:1]  # 两台时对调；多于两台时轮转
        for e, c in zip(engs, cpus):
            e["cpu"] = c
        save_config(self.cfg)
        plan = ["{}→CPU{}".format(e["label"], e["cpu"]) for e in engs]
        self.log_add("swap_done", "ok", plan=plan)
        for e in engs:
            self.force_apply(e)
        return True

    def assign(self, eid, cpu):
        e = self.engine_by_id(eid)
        if e is None or cpu not in self.sockets:
            return False
        e["cpu"] = int(cpu)
        e["mode"] = "single"  # 显式选边 = 回到钉侧模式
        save_config(self.cfg)
        self.log_add("assigned", "info", label=e["label"], cpu=cpu)
        self.force_apply(e)
        return True

    def set_mode(self, eid, mode):
        """single=钉在 engines[].cpu 一侧；dual=全核（跨组轮转）；
        flat=平铺（同侧，每物理核一工人）。"""
        e = self.engine_by_id(eid)
        if e is None or mode not in ("single", "dual", "flat", "flatdual"):
            return False
        same = e.get("mode", "single") == mode
        e["mode"] = mode
        save_config(self.cfg)
        if not same:
            self.log_add("engine_mode_" + mode, "info", label=e["label"])
        self.force_apply(e)
        return True

    # ---- 状态快照 ----
    def state(self):
        with self.lock:
            engines = []
            for e in self.cfg["engines"]:
                rt = self.rt[e["id"]]
                pids = []
                for info in rt["pids"].values():
                    pids.append({
                        "pid": info["pid"],
                        "total": info.get("total", 0),
                        "ok": info.get("ok", 0),
                        "drift": info.get("drift_before", 0),
                        "proc_group": info.get("proc_group"),
                        "pmode": info.get("mode"),
                        "pgroups": info.get("pgroups") or {},
                        "fails": {str(k): v for k, v in info.get("fails", {}).items()},
                        "status": info.get("status", "watching"),
                        "fatal": info.get("fatal"),
                    })
                if not pids:
                    status = "idle"          # 待启动
                elif not self.cfg.get("locked", True):
                    status = "paused"        # 总闸关闭
                elif not e.get("apply", True):
                    status = "disabled"
                elif any(p["status"] == "error" for p in pids):
                    status = "error"
                elif all(p["status"] == "pinned" for p in pids):
                    status = "pinned"
                else:
                    status = "watching"     # 已发现但还没被授权钉核
                engines.append({
                    "id": e["id"], "label": e["label"], "exe": e["exe"],
                    "cpu": e.get("cpu"), "apply": e.get("apply", True),
                    "mode": e.get("mode", "single"),
                    "status": status, "pids": pids,
                })
            sockets = [{
                "cpu": cid, "group": s["group"],
                "mask": f"0x{s['mask']:X}", "cpus": s["cpu_count"],
            } for cid, s in sorted(self.sockets.items())]
            return {
                "tick": self.tick,
                "now": time.strftime("%H:%M:%S"),
                "interval_ms": self.cfg["interval_ms"],
                "apply_existing": bool(self.cfg.get("apply_existing", False)),
                "locked": bool(self.cfg.get("locked", True)),
                "startup_grace_ms": int(self.cfg.get("startup_grace_ms", 0) or 0),
                "gpu_invert": bool(self.cfg.get("gpu_invert", False)),
                "lang": self.cfg.get("lang", "auto"),
                "admin": self.admin,
                "sockets": sockets,
                "engines": engines,
                "gpu": self.gpu.data if self.gpu else {
                    "available": False, "reason": "off", "gpus": [], "advice": {}},
                "log": list(self.log)[-80:],
            }


# ----------------------------------------------------------------------------
# HTTP / 静态资源
# ----------------------------------------------------------------------------

WEB_DIR = os.path.join(RES_DIR, "web")
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}

core: Core = None  # main() 中注入


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # 静音访问日志
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _static(self, path):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.normpath(os.path.join(WEB_DIR, rel))
        if not full.startswith(WEB_DIR) or not os.path.isfile(full):
            return self._send(404, {"error": "not found"})
        ext = os.path.splitext(full)[1].lower()
        with open(full, "rb") as f:
            return self._send(200, f.read(), MIME.get(ext, "application/octet-stream"))

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/state":
            return self._send(200, core.state())
        return self._static(path)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:  # noqa
            body = {}
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/assign":
                ok = core.assign(str(body.get("id")), body.get("cpu"))
                return self._send(200 if ok else 400, {"ok": bool(ok)})
            if path == "/api/mode":
                ok = core.set_mode(str(body.get("id")), str(body.get("mode")))
                return self._send(200 if ok else 400, {"ok": bool(ok)})
            if path == "/api/swap":
                ok = core.swap()
                return self._send(200 if ok else 400, {"ok": bool(ok)})
            if path == "/api/apply":
                eid = body.get("id")
                engs = ([core.engine_by_id(eid)] if eid else core.cfg["engines"])
                for e in engs:
                    if e:
                        core.force_apply(e)
                return self._send(200, {"ok": True})
            if path == "/api/engine":
                e = core.engine_by_id(str(body.get("id")))
                if e is None:
                    return self._send(400, {"ok": False, "error": "engine not found"})
                with core.lock:
                    if "apply" in body:
                        e["apply"] = bool(body["apply"])
                        core.log_add("engine_lock_on" if e["apply"] else "engine_lock_off",
                                     "info", label=e["label"])
                    save_config(core.cfg)
                if body.get("apply"):
                    core.force_apply(e)
                return self._send(200, {"ok": True})
            if path == "/api/shutdown":
                self._send(200, {"ok": True, "bye": True})
                core.log_add("srv_shutdown", "info")
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if path == "/api/settings":
                with core.lock:
                    if "interval_ms" in body:
                        core.cfg["interval_ms"] = max(200, min(10000, int(body["interval_ms"])))
                    if "startup_grace_ms" in body:
                        core.cfg["startup_grace_ms"] = max(
                            0, min(30000, int(body["startup_grace_ms"])))
                    if "gpu_invert" in body:
                        core.cfg["gpu_invert"] = bool(body["gpu_invert"])
                        core.log_add("gpu_invert_on" if core.cfg["gpu_invert"]
                                     else "gpu_invert_off", "info")
                    if "locked" in body:
                        core.cfg["locked"] = bool(body["locked"])
                        core.log_add("lock_on" if core.cfg["locked"] else "lock_off",
                                     "info")
                    if "apply_existing" in body:
                        core.cfg["apply_existing"] = bool(body["apply_existing"])
                        core.log_add("apply_existing_on" if core.cfg["apply_existing"]
                                     else "apply_existing_off", "info")
                    if body.get("lang") in ("auto", "zh", "en", "ru"):
                        core.cfg["lang"] = body["lang"]
                    save_config(core.cfg)
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})
        except Exception as e:  # noqa
            return self._send(500, {"ok": False, "error": repr(e)})


# ----------------------------------------------------------------------------
# exe 形态辅助：文件日志 / 单实例 / 开机自启
# ----------------------------------------------------------------------------

_NO_WINDOW = 0x08000000  # schtasks 等子进程不弹黑窗


def _setup_file_logging():
    """无控制台（--noconsole / stdout 被剥离）时，把 print 重定向到 logs/slotlock.log。"""
    try:
        log_dir = os.path.join(HERE, "logs")
        os.makedirs(log_dir, exist_ok=True)
        path = os.path.join(log_dir, "slotlock.log")
        if os.path.exists(path) and os.path.getsize(path) > 2 * 1024 * 1024:
            with open(path, "rb") as f:  # 超 2MB 截旧留新
                f.seek(-200 * 1024, os.SEEK_END)
                tail = f.read()
            with open(path, "wb") as f:
                f.write(b"...(older log truncated)...\n" + tail)
        fh = open(path, "a", encoding="utf-8", errors="replace", buffering=1)

        class _Tee:
            def write(self, s):
                try:
                    fh.write(s)
                except Exception:  # noqa
                    pass

            def flush(self):
                try:
                    fh.flush()
                except Exception:  # noqa
                    pass

        sys.stdout = sys.stderr = _Tee()
    except Exception:  # noqa
        class _Null:
            def write(self, s):
                pass

            def flush(self):
                pass

        sys.stdout = sys.stderr = _Null()


def acquire_singleton():
    """单实例互斥。返回 False 表示已有一个 SlotLock 在跑。"""
    try:
        h = k32.CreateMutexW(None, False, "Global\\SlotLock.Singleton")
        if not h:
            h = k32.CreateMutexW(None, False, "Local\\SlotLock.Singleton")
        if not h:
            return True  # API 异常不拦启动
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
    except Exception:  # noqa
        return True


def manage_autostart(enable):
    """开/关开机自启：计划任务（登录触发 + 最高权限，无 UAC 弹窗）。仅 exe 态有意义。"""
    if not FROZEN:
        print("[提示] --autostart 仅支持打包后的 SlotLock.exe（任务要指向 exe 本体）")
        return 1
    exe = os.path.abspath(sys.executable)
    if enable:
        cmd = ["schtasks", "/Create", "/F", "/TN", "SlotLock",
               "/TR", '"{}" --no-browser'.format(exe), "/SC", "ONLOGON",
               "/RL", "HIGHEST"]
    else:
        cmd = ["schtasks", "/Delete", "/TN", "SlotLock", "/F"]
    r = subprocess.run(cmd, capture_output=True, text=True,
                       errors="replace", creationflags=_NO_WINDOW)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    if out:
        print(out)
    if r.returncode == 0:
        print("[OK] 开机自启已{}（任务名 SlotLock）".format("开启" if enable else "关闭"))
    else:
        print("[失败] schtasks 返回码 {}（需要管理员权限）".format(r.returncode))
    return r.returncode


# ----------------------------------------------------------------------------
# main
# ----------------------------------------------------------------------------

def cli_set_lock(pause):
    """--pause / --resume：通过回环 HTTP 命令正在运行的实例，免管理员权限。"""
    import urllib.request
    port = int(load_config().get("port", 8757))
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:{}/api/settings".format(port),
            data=json.dumps({"locked": not pause}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=4) as r:
            r.read()
    except Exception as e:  # noqa
        print("[失败] 无法联系 SlotLock（没有在运行？端口对吗？）：%r" % e)
        return 1
    print("[OK] 钉核总闸已{}{}".format(
        "暂停" if pause else "恢复",
        "——引擎不会再被钉核（含手动按钮）" if pause else "——监控恢复每 tick 重钉"))
    return 0


def main():
    global core
    if "--autostart" in sys.argv:
        sys.exit(manage_autostart(True))
    if "--no-autostart" in sys.argv:
        sys.exit(manage_autostart(False))
    if "--pause" in sys.argv or "--resume" in sys.argv:
        sys.exit(cli_set_lock("--pause" in sys.argv))

    if FROZEN or sys.stdout is None:
        _setup_file_logging()
    else:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa
            pass

    if not acquire_singleton():
        # 已在运行：再双击 exe 不再起一份，直接把 UI 打开
        print("[提示] SlotLock 已在运行，打开现有实例界面")
        try:
            webbrowser.open("http://127.0.0.1:{}/".format(
                int(load_config().get("port", 8757))))
        except Exception:  # noqa
            pass
        sys.exit(0)

    print("=" * 62)
    print(" 插槽控制器 Slot Lock — 双路 CPU 引擎插槽锁定")
    print("=" * 62)

    cfg = load_config()
    sockets = discover_sockets()
    print("拓扑：")
    for cid, s in sorted(sockets.items()):
        tag = "（横跨多组，仅主组）" if s["cross_group"] else ""
        print(f"  CPU{cid} (NUMA{cid}) -> 处理器组 {s['group']}，"
              f"{s['cpu_count']} 逻辑核，掩码 0x{s['mask']:X} {tag}")
    if len(sockets) < 2:
        print("[警告] 未检测到双插槽拓扑！本工具预期 2 个 NUMA 节点。")

    dbg = enable_debug_privilege()
    print(f"SeDebugPrivilege: {'已启用' if dbg else '不可用（非管理员？）'}")

    core = Core(cfg, sockets)
    core.log_add("dbg_ok" if dbg else "dbg_no", "ok" if dbg else "warn")
    core.log_add("boot_admin" if core.admin else "boot_user",
                 "ok" if core.admin else "warn")
    if not core.admin:
        core.log_add("warn_notadmin", "warn")
    for e in cfg["engines"]:
        core.log_add("engine_init", "info", label=e["label"], cpu=e.get("cpu"),
                     exes=", ".join(e["exe"]))

    stop_evt = threading.Event()
    threading.Thread(target=core.run, args=(stop_evt,), daemon=True).start()

    port = int(cfg.get("port", 8757))
    srv = None
    for p in range(port, port + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError:
            continue
    if srv is None:
        print("[错误] 没有可用端口")
        sys.exit(1)
    if port != int(cfg.get("port", port)):
        cfg["port"] = port
        save_config(cfg)  # 记住实际端口，供“再次双击 exe = 打开 UI”使用

    url = f"http://127.0.0.1:{port}/"
    print(f"\nUI 已启动： {url}")
    print(f"  · 重钉间隔 {cfg['interval_ms']} ms   · Ctrl+C 退出\n")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        stop_evt.set()
        print("\n已退出。")


if __name__ == "__main__":
    main()
