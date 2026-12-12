# -*- coding: utf-8 -*-
"""权限诊断（一次性工具）。

对给定 pid 依次测试：
  1) 启用 SeDebugPrivilege 是否成功
  2) OpenThread 各种访问掩码变体分别的成功/失败(错误码)
  3) 同组 SetThreadGroupAffinity（无害写入）是否成功
  4) 跨组 SetThreadGroupAffinity 是否成功
输出写入 diag_result.txt。
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "diag_result.txt")

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll", use_last_error=True)


class GA(ctypes.Structure):
    _fields_ = [("Mask", ctypes.c_size_t), ("Group", wt.WORD), ("Reserved", wt.WORD * 3)]


class TE32(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ThreadID", wt.DWORD),
                ("th32OwnerProcessID", wt.DWORD), ("tpBasePri", wt.LONG),
                ("tpDeltaPri", wt.LONG), ("dwFlags", wt.DWORD)]


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line)
    with open(OUT, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    open(OUT, "w", encoding="utf-8").close()
    pids = [int(a) for a in sys.argv[1:]]
    log(f"pid={os.getpid()} elevated(IsUserAnAdmin)={bool(ctypes.windll.shell32.IsUserAnAdmin())}")
    prev = ctypes.c_bool()
    r = ntdll.RtlAdjustPrivilege(20, True, False, ctypes.byref(prev))
    log(f"RtlAdjustPrivilege(SE_DEBUG) status=0x{r & 0xFFFFFFFF:X}")
    log(f"GetLastError={k32.GetLastError()}")

    for pid in pids:
        log(f"===== pid {pid} =====")
        hp = k32.OpenProcess(0x1000 | 0x0400 | 0x0010, False, pid)  # QLI|QI|VM_READ
        if not hp:
            log(f"  OpenProcess(QLI|QI|VM_READ) FAIL err={ctypes.get_last_error()}")
            continue
        # 进程组
        ga = GA()
        ok = k32.GetProcessGroupAffinity(hp, ctypes.byref(ga))
        ginfo = f"group={ga.Group} mask=0x{ga.Mask:X}" if ok else "-"
        log(f"  GetProcessGroupAffinity ok={ok} err={ctypes.get_last_error() if not ok else 0} {ginfo}")
        # 线程亲和现状（用第一个线程）
        snap = k32.CreateToolhelp32Snapshot(4, 0)
        e = TE32(); e.dwSize = ctypes.sizeof(TE32)
        tid0 = None
        if k32.Thread32First(snap, ctypes.byref(e)):
            while True:
                if e.th32OwnerProcessID == pid:
                    tid0 = e.th32ThreadID
                    break
                if not k32.Thread32Next(snap, ctypes.byref(e)):
                    break
        k32.CloseHandle(snap)
        if tid0 is None:
            log("  no thread found")
            k32.CloseHandle(hp)
            continue
        # 访问掩码变体
        for mask, name in [(0x08, "QUERY_LIMITED"), (0x40, "QUERY_INFORMATION"),
                           (0x04, "SET_LIMITED"), (0x20, "SET_INFORMATION"),
                           (0x04 | 0x40, "SET_LIMITED|QUERY_INFORMATION"),
                           (0x04 | 0x08, "SET_LIMITED|QUERY_LIMITED"),
                           (0x20 | 0x40, "SET_INFORMATION|QUERY_INFORMATION")]:
            h = k32.OpenThread(mask, False, tid0)
            if h:
                log(f"  OpenThread(tid {tid0}, {name}) OK")
                if mask & 0x04:  # 有 SET_LIMITED 才能测 SetThreadGroupAffinity
                    cur = GA()
                    got = k32.GetThreadGroupAffinity(h, ctypes.byref(cur))
                    log(f"    GetThreadGroupAffinity ok={got} group={cur.Group} mask=0x{cur.Mask:X}")
                    if got:
                        same = GA(Mask=cur.Mask, Group=cur.Group)
                        r1 = k32.SetThreadGroupAffinity(h, ctypes.byref(same))
                        log(f"    SetThreadGroupAffinity SAME-GROUP ok={r1} err={ctypes.get_last_error() if not r1 else 0}")
                        other = 1 - cur.Group
                        cross = GA(Mask=0xFFFFFFFFF, Group=other)
                        r2 = k32.SetThreadGroupAffinity(h, ctypes.byref(cross))
                        log(f"    SetThreadGroupAffinity CROSS-GROUP->{other} ok={r2} err={ctypes.get_last_error() if not r2 else 0}")
                        if r2:  # 移回来了，别改变目标进程行为
                            back = GA(Mask=cur.Mask, Group=cur.Group)
                            k32.SetThreadGroupAffinity(h, ctypes.byref(back))
                            log("    restored thread back to original group")
                k32.CloseHandle(h)
            else:
                log(f"  OpenThread(tid {tid0}, {name}) FAIL err={ctypes.get_last_error()}")
        k32.CloseHandle(hp)


if __name__ == "__main__":
    main()
