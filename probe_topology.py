# -*- coding: utf-8 -*-
"""READ-ONLY topology & affinity probe.

Enumerates processor groups, NUMA node membership, and the *current*
group/affinity state of the given PIDs (query APIs only, never sets).
Run:  python -I probe_topology.py [pid ...]
"""
import ctypes
import ctypes.wintypes as wt
import sys
import json

k32 = ctypes.WinDLL("kernel32", use_last_error=True)

PROCESSOR_NUMBER = ctypes.wintypes.WORD * 2  # placeholder, real struct below


class PROC_NUM(ctypes.Structure):
    _fields_ = [("Group", wt.WORD), ("Number", ctypes.c_ubyte), ("Reserved", ctypes.c_ubyte)]


class GROUP_AFFINITY(ctypes.Structure):
    _fields_ = [
        ("Mask", ctypes.c_size_t),
        ("Group", wt.WORD),
        ("Reserved", wt.WORD * 3),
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


TH32CS_SNAPTHREAD = 0x00000004
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
THREAD_QUERY_LIMITED_INFORMATION = 0x40
ERROR_SUCCESS = 0


def mask_str(mask):
    return f"0x{mask:016X}"


def numa_nodes_of_group(group):
    """Return {proc_number_in_group: numa_node} for a processor group."""
    k32.GetActiveProcessorCount.argtypes = [wt.WORD]
    k32.GetActiveProcessorCount.restype = wt.DWORD
    k32.GetNumaProcessorNodeEx.argtypes = [ctypes.POINTER(PROC_NUM), ctypes.POINTER(wt.WORD)]
    k32.GetNumaProcessorNodeEx.restype = wt.BOOL
    out = {}
    n = k32.GetActiveProcessorCount(group)
    for i in range(n):
        pn = PROC_NUM(Group=group, Number=i & 0xFF)
        node = wt.WORD(0xFFFF)
        if k32.GetNumaProcessorNodeEx(ctypes.byref(pn), ctypes.byref(node)):
            out[i] = node.value
        else:
            out[i] = None
    return out


def thread_ids(pid):
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    if snap in (INVALID_HANDLE_VALUE, None):
        return []
    try:
        entry = THREADENTRY32()
        entry.dwSize = ctypes.sizeof(THREADENTRY32)
        tids = []
        if k32.Thread32First(snap, ctypes.byref(entry)):
            while True:
                if entry.th32OwnerProcessID == pid:
                    tids.append(entry.th32ThreadID)
                if not k32.Thread32Next(snap, ctypes.byref(entry)):
                    break
        return tids
    finally:
        k32.CloseHandle(snap)


def query_process(pid):
    info = {"pid": pid}
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        info["open_error"] = ctypes.get_last_error()
        return info
    try:
        # process group affinity
        ga = GROUP_AFFINITY()
        if k32.GetProcessGroupAffinity(wt.HANDLE(h), ctypes.byref(ga)):
            info["process_group"] = ga.Group
        else:
            info["process_group_error"] = ctypes.get_last_error()
        # process affinity mask (needs QUERY_INFORMATION + VM_READ); lives in kernelbase.dll
        try:
            kb = ctypes.WinDLL("kernelbase", use_last_error=True)
            kb.QueryProcessAffinityMask.restype = wt.BOOL
            kb.QueryProcessAffinityMask.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
            h2 = k32.OpenProcess(PROCESS_QUERY_INFORMATION | 0x0010, False, pid)  # VM_READ = 0x10
            if h2:
                am, sy = ctypes.c_size_t(0), ctypes.c_size_t(0)
                if kb.QueryProcessAffinityMask(wt.HANDLE(h2), ctypes.byref(am), ctypes.byref(sy)):
                    info["process_affinity_mask"] = mask_str(am.value)
                    info["system_affinity_mask"] = mask_str(sy.value)
                else:
                    info["query_affinity_error"] = ctypes.get_last_error()
                k32.CloseHandle(h2)
            else:
                info["open_vm_read_error"] = ctypes.get_last_error()
        except Exception as e:  # noqa
            info["query_affinity_unavailable"] = repr(e)

        # per-thread group affinity (sample: all threads)
        per_thread = {}
        open_fails = {}
        for tid in thread_ids(pid):
            th = k32.OpenThread(0x0040, False, tid)  # QUERY_INFORMATION
            if not th:
                code = ctypes.get_last_error()
                open_fails[code] = open_fails.get(code, 0) + 1
                continue
            tga = GROUP_AFFINITY()
            if k32.GetThreadGroupAffinity(wt.HANDLE(th), ctypes.byref(tga)):
                key = (tga.Group, tga.Mask)
                per_thread.setdefault(key, []).append(tid)
            k32.CloseHandle(th)
        info["threads"] = [
            f"group={g} mask={mask_str(m)} count={len(v)}" for (g, m), v in per_thread.items()
        ]
        info["open_fails"] = open_fails
        info["thread_count"] = sum(len(v) for v in per_thread.values()) + sum(open_fails.values())
    finally:
        k32.CloseHandle(h)
    return info


def main():
    pids = [int(a) for a in sys.argv[1:]]
    print("=== processor groups ===")
    k32.GetActiveProcessorGroupCount.restype = wt.WORD
    k32.GetMaximumProcessorGroupCount.restype = wt.WORD
    ng = k32.GetActiveProcessorGroupCount()
    mg = k32.GetMaximumProcessorGroupCount()
    print(f"active groups={ng} max={mg}")
    for g in range(ng):
        nodes = numa_nodes_of_group(g)
        cnt = len(nodes)
        mask = 0
        for i in nodes:
            mask |= 1 << i
        nodeset = {}
        for i, nd in nodes.items():
            nodeset.setdefault(nd, []).append(i)
        print(f"group {g}: {cnt} logical cpus, mask={mask_str(mask)}")
        for nd, lst in sorted(nodeset.items(), key=lambda kv: (kv[0] is None, kv[0])):
            print(f"   numa node {nd}: {len(lst)} cpus {lst}")

    for pid in pids:
        print(f"=== pid {pid} ===")
        try:
            print(json.dumps(query_process(pid), ensure_ascii=False, indent=2, default=list))
        except Exception as e:  # noqa
            print(f"  error: {e!r}")


if __name__ == "__main__":
    main()
