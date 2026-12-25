// C# side of the C5 benchmark (issue C4): the browser calls in Plugins/WebGL/Bench.jslib and the
// result schema of tools/bench/harness.js (schemaVersion 1), so summarize.py reads Unity results
// like those of the JavaScript prototypes.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using UnityEngine;

namespace Ionolander.Prototype
{
    public static class Bench
    {
#if UNITY_WEBGL && !UNITY_EDITOR
        [DllImport("__Internal")] private static extern double Bench_Now();
        [DllImport("__Internal")] private static extern void Bench_Finish();
        [DllImport("__Internal")] private static extern int Bench_QueryInt(string name, int fallback);
        [DllImport("__Internal")] private static extern string Bench_Environment();
        [DllImport("__Internal")] private static extern void Bench_Report(string json);

        public static double Now() => Bench_Now();
        public static void Finish() => Bench_Finish();
        public static int QueryInt(string name, int fallback) => Bench_QueryInt(name, fallback);
        public static Environment CollectEnvironment() => JsonUtility.FromJson<Environment>(Bench_Environment());
        public static void Report(string json) => Bench_Report(json);
#else
        // In the editor: same flow, Unity's clock, result in the console.
        public static double Now() => Time.realtimeSinceStartupAsDouble * 1000.0;
        public static void Finish() { }
        public static int QueryInt(string name, int fallback) => -1;
        public static Environment CollectEnvironment() => new Environment
        {
            userAgent = "Unity Editor " + Application.unityVersion,
            devicePixelRatio = 1,
            gpu = SystemInfo.graphicsDeviceName,
        };
        public static void Report(string json) => Debug.Log("IONOLANDER benchmark result\n" + json);
#endif

        public static Stats Summarize(List<double> values)
        {
            var sorted = new List<double>(values);
            sorted.Sort();
            double At(double q) => sorted[Math.Min(sorted.Count - 1, (int)Math.Floor(q * sorted.Count))];
            double sum = 0;
            foreach (var v in values) sum += v;
            return new Stats
            {
                mean = sum / values.Count,
                median = At(0.5),
                p95 = At(0.95),
                p99 = At(0.99),
                min = sorted[0],
                max = sorted[sorted.Count - 1],
            };
        }
    }

    [Serializable]
    public class Stats
    {
        public double mean, median, p95, p99, min, max;
    }

    [Serializable]
    public class Environment
    {
        public string userAgent;
        public float devicePixelRatio;
        public string gpu;
    }

    [Serializable]
    public class Page
    {
        public string prototype = "Unity WebGL (C4)";
        public string unityVersion;
        public string volume;
        public string volumeSha256;
        public int[] canvas;
        public string transferFunction;
        public float exaggeration;
        public string volumeResolution;
        public string renderMsNote;
    }

    [Serializable]
    public class Result
    {
        public int schemaVersion = 1;
        public string label;
        public string measuredAt;
        public double timeToFirstImageMs;
        public int frames;
        public int warmupFrames;
        public double fpsMean;
        public double fpsMin;
        public Stats frameIntervalMs;
        public Stats renderMs;
        public Environment environment;
        public Page page;
    }
}
