// SiblingCal —— Slot Lock 平铺模式的兄弟核标定器（原生线程，无 GIL 干扰）
// 用法: SiblingCal.exe <group>   → stdout 最后一行 = [[主,兄],...] 或 none
// 原理: 逐对"现基线 solo → 双线程同旋 duo"，比率 duo/(soloA+soloB)：
//   真兄弟 ≈ 0.6-0.8（共享执行单元）；非兄弟 ≈ 1.0。正(3对)+负(2对)双对照，
//   噪声下宁可输出 none（软件侧自动降级为普通钉侧并稍后重试）。
// 编译: csc /nologo /optimize /target:exe /out:SiblingCal.exe tools\SiblingCal.cs
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

static class SiblingCal
{
    [StructLayout(LayoutKind.Sequential)]
    struct GA
    {
        public UIntPtr Mask;
        public ushort Group;
        public ushort R0, R1, R2;
    }

    [DllImport("kernel32", SetLastError = true)]
    static extern bool SetThreadGroupAffinity(IntPtr h, ref GA ga, out GA old);
    [DllImport("kernel32")]
    static extern IntPtr GetCurrentThread();
    [DllImport("kernel32")]
    static extern uint GetActiveProcessorCount(ushort group);

    const int SPIN_CHUNK = 1 << 14;

    static double SpinOne(int group, int idx, int ms)
    {
        double result = 0;
        var t = new Thread(() =>
        {
            GA ga = new GA();
            ga.Mask = new UIntPtr(1UL << idx);
            ga.Group = (ushort)group;
            GA old;
            SetThreadGroupAffinity(GetCurrentThread(), ref ga, out old);
            long n = 0;
            // 8 条独立链打满执行端口 = 吞吐瓶颈型负载，兄弟线程必争
            uint a = 1, b = 2, c = 3, d = 4, e = 5, f = 6, g = 7, hh = 8;
            Stopwatch sw = Stopwatch.StartNew();
            while (sw.ElapsedMilliseconds < ms)
            {
                for (int i = 0; i < SPIN_CHUNK; i++)
                {
                    a = a * 2654435761u + 1; b = b * 2654435761u + 3;
                    c = c * 2654435761u + 5; d = d * 2654435761u + 7;
                    e = e * 2654435761u + 11; f = f * 2654435761u + 13;
                    g = g * 2654435761u + 17; hh = hh * 2654435761u + 19;
                    n += 8;
                }
            }
            if (((a ^ b ^ c ^ d ^ e ^ f ^ g ^ hh) == 0xdeadbeefu)) n = -1;
            result = n / (double)Math.Max(1, sw.ElapsedMilliseconds) * 1000.0;
        });
        t.IsBackground = true;
        t.Start();
        t.Join();
        return result;
    }

    static double SpinPair(int group, int a, int b, int ms,
                           out double ra, out double rb)
    {
        double x1 = 0, x2 = 0;
        var t1 = new Thread(() => { x1 = SpinOne(group, a, ms); });
        var t2 = new Thread(() => { x2 = SpinOne(group, b, ms); });
        t1.IsBackground = true; t2.IsBackground = true;
        t1.Start(); t2.Start();
        t1.Join(); t2.Join();
        ra = x1; rb = x2;
        return x1 + x2;
    }

    static double SoloMax(int group, int idx)
    {
        double a = SpinOne(group, idx, 30);
        double b = SpinOne(group, idx, 30);
        return Math.Max(a, b);
    }

    static bool Verbose = false;

    static double PairRatio(int group, int a, int b)
    {
        double sa = SoloMax(group, a);
        double sb = SoloMax(group, b);
        if (sa <= 0 || sb <= 0) return 1.0;
        double ra, rb;
        double d = SpinPair(group, a, b, 45, out ra, out rb);
        double r = d / (sa + sb);
        if (Verbose)
            Console.WriteLine("# pair(" + a + "," + b + ") solo=" + sa.ToString("e")
                              + "/" + sb.ToString("e") + " duo=" + d.ToString("e")
                              + " ratio=" + r.ToString("0.000"));
        return r;
    }

    static int Main(string[] args)
    {
        if (args.Length < 1) { Console.WriteLine("none"); return 1; }
        int group = int.Parse(args[0]);
        Verbose = args.Length > 1 && args[1] == "v";
        int n = (int)GetActiveProcessorCount((ushort)group);
        if (n < 4) { Console.WriteLine("none"); return 0; }
        int half = n / 2;

        Func<int, int[]>[] makers =
        {
            i => new int[] { 2 * i, 2 * i + 1 },          // 相邻配对
            i => new int[] { i, i + half },               // 前后半配对
        };
        Func<int, int[]>[] crosses =
        {
            i => new int[] { 2 * i, 2 * i + 1 + half },   // 假设1下的保证非兄弟
            i => new int[] { i, (i + half + 1) % n },
        };
        int[] probes = { 0, 3, 7 };
        int[] cprobes = { 0, 3 };
        for (int h = 0; h < makers.Length; h++)
        {
            double pos = 0; int np = 0; bool bad = false;
            foreach (int j in probes)
            {
                int[] p = makers[h](j);
                if (p[0] >= n || p[1] >= n) { bad = true; break; }
                pos += PairRatio(group, p[0], p[1]); np++;
            }
            if (bad || np == 0) continue;
            pos /= np;
            double neg = 0; int nn = 0;
            foreach (int j in cprobes)
            {
                int[] p = crosses[h](j);
                if (p[0] >= n || p[1] >= n) { neg = 1; nn = 1; break; }
                neg += PairRatio(group, p[0], p[1]); nn++;
            }
            neg /= Math.Max(1, nn);
            if (pos < 0.82 && neg > 0.92)
            {
                var sb2 = new StringBuilder("[");
                for (int i = 0; i < half; i++)
                {
                    int[] p = makers[h](i);
                    sb2.Append("[" + p[0] + "," + p[1] + "]");
                    sb2.Append(i < half - 1 ? "," : "");
                }
                Console.WriteLine(sb2.Append(']').ToString());
                return 0;
            }
        }
        Console.WriteLine("none");
        return 0;
    }
}
