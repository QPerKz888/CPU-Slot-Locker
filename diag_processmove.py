# -*- coding: utf-8 -*-
"""诊断 v2：进程级组移动能否解锁线程组亲和 API。

对每个 pid：
  1) SetProcessGroupAffinity(目标组)         —— 不挂起，直接尝试
  2) 失败则 NtSuspendProcess -> 再试 -> NtResumeProcess
  3) 之后测试 SetThreadGroupAffinity（同组无害写）是否解锁
用法: python -I diag_processmove.py <pid:group> ...
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "diag_move_result.txt")

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
kb = ctypes.WinDLL("kernelbase", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll", use_last_error=True)


class GA(ctypes.Structure):
    _fields_ = [("Mask", ctypes.c_size_t), ("Group", wt.WORD), ("Reserved", wt.WORD * 3)]


class TE32(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ThreadID", wt.DWORD),
                ("th32OwnerProcessID", wt.DWORD), ("tpBasePri", wt.LONG),
                ("tpDeltaPri", wt.LONG), ("dwFlags", wt.DWORD)]


k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.OpenProcess.restype = wt.HANDLE
k32.OpenThread.restype = wt.HANDLE
kb.SetProcessGroupAffinity.restype = wt.BOOL
kb.SetProcessGroupAffinity.argtypes = [wt.HANDLE, ctypes.POINTER(GA)]
ntdll.NtSuspendProcess.restype = ctypes.c_long
ntdll.NtSuspendProcess.argtypes = [wt.HANDLE]
ntdll.NtResumeProcess.restype = ctypes.c_long
ntdll.NtResumeProcess.argtypes = [wt.HANDLE]


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line)
    with open(OUT, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def threads_of(pid):
    snap = k32.CreateToolhelp32Snapshot(4, 0)
    e = TE32(); e.dwSize = ctypes.sizeof(TE32)
    out = []
    if k32.Thread32First(snap, ctypes.byref(e)):
        while True:
            if e.th32OwnerProcessID == pid:
                out.append(e.th32ThreadID)
            if not k32.Thread32Next(snap, ctypes.byref(e)):
                break
    k32.CloseHandle(snap)
    return out


def main():
    open(OUT, "w", encoding="utf-8").close()
    jobs = []
    for a in sys.argv[1:]:
        pid_s, grp_s = a.split(":")
        jobs.append((int(pid_s), int(grp_s)))
    prev = ctypes.c_bool()
    log(f"elevated={bool(ctypes.windll.shell32.IsUserAnAdmin())} "
        f"debug={ntdll.RtlAdjustPrivilege(20, True, False, ctypes.byref(prev)) == 0}")

    for pid, grp in jobs:
        log(f"===== pid {pid} -> group {grp} =====")
        hp = k32.OpenProcess(0x0400 | 0x1000 | 0x0200, False, pid)  # QI|QLI|SET_INFO
        if not hp:
            log(f"  OpenProcess FAIL {ctypes.get_last_error()}")
            continue
        ga = GA(Mask=0xFFFFFFFFF, Group=grp)
        r = kb.SetProcessGroupAffinity(hp, ctypes.byref(ga))
        err1 = 0 if r else ctypes.get_last_error()
        log(f"  SetProcessGroupAffinity(run) ok={r} err={err1}")
        if not r:
            s = ntdll.NtSuspendProcess(hp)
            log(f"  NtSuspendProcess status=0x{s & 0xFFFFFFFF:X}")
            r2 = kb.SetProcessGroupAffinity(hp, ctypes.byref(ga))
            err2 = 0 if r2 else ctypes.get_last_error()
            log(f"  SetProcessGroupAffinity(susp) ok={r2} err={err2}")
            rs = ntdll.NtResumeProcess(hp)
            log(f"  NtResumeProcess status=0x{rs & 0xFFFFFFFF:X}")
            r = r2
        # 线程组亲和现在解锁了吗？
        moved = 0
        for tid in threads_of(pid):
            h = k32.OpenThread(0x04 | 0x20 | 0x08, False, tid)
            if not h:
                continue
            cur = GA()
            got = k32.GetThreadGroupAffinity(h, ctypes.byref(cur))
            same = GA(Mask=cur.Mask if got and cur.Mask else 0xFFFFFFFFF,
                      Group=cur.Group if got else grp)
            ok = k32.SetThreadGroupAffinity(h, ctypes.byref(same))
            if ok:
                moved += 1
            else:
                log(f"    tid {tid}: SetThreadGroupAffinity still FAIL err={ctypes.get_last_error()}")
            k32.CloseHandle(h)
        log(f"  SetThreadGroupAffinity now works on {moved} thread(s)")
        k32.CloseHandle(hp)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        with open(OUT, "a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        raise
