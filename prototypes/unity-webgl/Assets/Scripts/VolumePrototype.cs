// Unity WebGL prototype C (issue C4): the shared synthetic electron-density volume ray-marched
// around a globe, plus the C5 benchmark run.
//
// Open the built page normally to see the globe turn; add ?bench to the URL to run the benchmark of
// docs/benchmarks/procedure.md (fixed orbit, 60 warm-up + 600 measured frames, JSON download).
// ?frames=<n> changes the number of measured frames (e.g. for a quick check).
using System.Collections;
using System.Collections.Generic;
using System.Security.Cryptography;
using UnityEngine;
using UnityEngine.Networking;

namespace Ionolander.Prototype
{
    public class VolumePrototype : MonoBehaviour
    {
        public const string Label = "unity-webgl";
        const string VolumeFile = "volume-128.raw";
        const int Size = 128;
        const float Exaggeration = 4f;
        const float EarthKm = 6371f;

        Camera cam;
        Material volumeMaterial;
        string status = "loading volume...";

        IEnumerator Start()
        {
            QualitySettings.vSyncCount = 0;
            Application.targetFrameRate = -1; // WebGL: render on every requestAnimationFrame
            BuildScene();

            byte[] bytes = null;
            var url = Application.streamingAssetsPath + "/" + VolumeFile;
            using (var request = UnityWebRequest.Get(url))
            {
                yield return request.SendWebRequest();
                if (request.result != UnityWebRequest.Result.Success)
                {
                    status = "could not load " + url + ": " + request.error;
                    Debug.LogError(status);
                    yield break;
                }
                bytes = request.downloadHandler.data;
            }
            if (bytes.Length != Size * Size * Size)
            {
                status = $"{VolumeFile} has {bytes.Length} bytes, expected {Size * Size * Size}";
                Debug.LogError(status);
                yield break;
            }

            // Bytes are ordered (altitude, latitude, longitude) with longitude fastest, which is
            // Texture3D order with x = longitude, y = latitude, z = altitude.
            var texture = new Texture3D(Size, Size, Size, TextureFormat.R8, false)
            {
                filterMode = FilterMode.Bilinear,
                wrapModeU = TextureWrapMode.Repeat, // longitude is periodic
                wrapModeV = TextureWrapMode.Clamp,
                wrapModeW = TextureWrapMode.Clamp,
            };
            texture.SetPixelData(bytes, 0);
            texture.Apply(false, true);
            volumeMaterial.SetTexture("_Volume", texture);
            var sha256 = Hex(SHA256.Create().ComputeHash(bytes));
            status = "";

            int frames = Bench.QueryInt("frames", 600);
            if (Bench.QueryInt("bench", 0) >= 0 || frames > 0)
                yield return RunBenchmark(frames > 0 ? frames : 600, sha256);
            else
                yield return Orbit();
        }

        // Same procedure as runBenchmark() in tools/bench/harness.js.
        IEnumerator RunBenchmark(int frames, string sha256)
        {
            const int warmup = 60;
            var endOfFrame = new WaitForEndOfFrame();

            SetCamera(0, frames);
            yield return endOfFrame;
            Bench.Finish();
            double timeToFirstImage = Bench.Now(); // start time 0 = navigation start

            for (int i = 0; i < warmup; i++)
            {
                yield return null;
                SetCamera(i, frames);
                yield return endOfFrame;
                Bench.Finish();
            }

            var intervals = new List<double>(frames);
            var renderTimes = new List<double>(frames);
            double previous = -1;
            for (int i = 0; i < frames; i++)
            {
                yield return null;
                double t0 = Bench.Now();
                if (previous >= 0) intervals.Add(t0 - previous);
                previous = t0;
                SetCamera(i, frames);
                yield return endOfFrame;
                Bench.Finish();
                renderTimes.Add(Bench.Now() - t0);
            }

            var interval = Bench.Summarize(intervals);
            var result = new Result
            {
                label = Label,
                measuredAt = System.DateTime.UtcNow.ToString("yyyy-MM-ddTHH:mm:ss.fffZ"),
                timeToFirstImageMs = timeToFirstImage,
                frames = frames,
                warmupFrames = warmup,
                fpsMean = 1000.0 / interval.mean,
                fpsMin = 1000.0 / interval.max,
                frameIntervalMs = interval,
                renderMs = Bench.Summarize(renderTimes),
                environment = Bench.CollectEnvironment(),
                page = new Page
                {
                    unityVersion = Application.unityVersion,
                    volume = VolumeFile,
                    volumeSha256 = sha256,
                    canvas = new[] { Screen.width, Screen.height },
                    transferFunction = "ionolander-test orange ne ramp, log10(Ne) 11-12.6, opacity 0.6",
                    exaggeration = Exaggeration,
                    volumeResolution = "full canvas (the Three.js client marches at half resolution)",
                    renderMsNote = "from the start of the frame's script update to gl.finish() after rendering",
                },
            };
            Bench.Report(JsonUtility.ToJson(result));
            status = $"benchmark done: {result.fpsMean:F1} FPS mean, first image {timeToFirstImage:F0} ms";
            yield return Orbit();
        }

        IEnumerator Orbit()
        {
            for (int i = 0; ; i++)
            {
                SetCamera(i, 600);
                yield return null;
            }
        }

        // cameraPath() of tools/bench/harness.js: 20 degrees elevation, 3 Earth radii, one turn.
        void SetCamera(int i, int frames)
        {
            float azimuth = 360f * (i % frames) / frames * Mathf.Deg2Rad;
            float elevation = 20f * Mathf.Deg2Rad;
            const float distance = 3f;
            cam.transform.position = distance * new Vector3(
                Mathf.Cos(elevation) * Mathf.Cos(azimuth),
                Mathf.Sin(elevation),
                Mathf.Cos(elevation) * Mathf.Sin(azimuth));
            cam.transform.LookAt(Vector3.zero, Vector3.up);
        }

        void BuildScene()
        {
            cam = gameObject.AddComponent<Camera>();
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = new Color(0.02f, 0.027f, 0.05f);
            cam.fieldOfView = 40f;
            cam.nearClipPlane = 0.01f;
            cam.farClipPlane = 200f;
            cam.allowMSAA = true;

            var sphere = SphereMesh(96, 48);
            AddSphere("Earth", sphere, 1f, new Material(LoadShader("Earth")));
            volumeMaterial = new Material(LoadShader("VolumeRaymarch"));
            volumeMaterial.SetFloat("_Size", Size);
            volumeMaterial.SetFloat("_Exaggeration", Exaggeration);
            // a little larger than the shell top, so the coarse mesh never cuts the shell off
            AddSphere("Ionosphere", sphere, 1.01f * (1f + 1000f * Exaggeration / EarthKm), volumeMaterial);
        }

        static Shader LoadShader(string name)
        {
            var shader = Resources.Load<Shader>(name);
            if (shader == null) Debug.LogError("shader not found: " + name);
            return shader;
        }

        static void AddSphere(string name, Mesh mesh, float radius, Material material)
        {
            var go = new GameObject(name);
            go.transform.localScale = Vector3.one * radius;
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            go.AddComponent<MeshRenderer>().sharedMaterial = material;
        }

        // Unit UV sphere (no physics module needed, unlike GameObject.CreatePrimitive).
        static Mesh SphereMesh(int segments, int rings)
        {
            var vertices = new List<Vector3>();
            var triangles = new List<int>();
            for (int r = 0; r <= rings; r++)
            {
                float lat = Mathf.PI * r / rings - Mathf.PI / 2f;
                for (int s = 0; s <= segments; s++)
                {
                    float lon = 2f * Mathf.PI * s / segments;
                    vertices.Add(new Vector3(Mathf.Cos(lat) * Mathf.Cos(lon), Mathf.Sin(lat), Mathf.Cos(lat) * Mathf.Sin(lon)));
                }
            }
            int row = segments + 1;
            for (int r = 0; r < rings; r++)
            {
                for (int s = 0; s < segments; s++)
                {
                    int a = r * row + s, b = a + row;
                    // clockwise seen from outside (Unity's front faces)
                    triangles.AddRange(new[] { a, b, a + 1, a + 1, b, b + 1 });
                }
            }
            var mesh = new Mesh { name = "UnitSphere" };
            mesh.SetVertices(vertices);
            mesh.SetTriangles(triangles, 0);
            mesh.RecalculateNormals();
            mesh.RecalculateBounds();
            return mesh;
        }

        static string Hex(byte[] data)
        {
            var sb = new System.Text.StringBuilder(data.Length * 2);
            foreach (var b in data) sb.Append(b.ToString("x2"));
            return sb.ToString();
        }

        void OnGUI()
        {
            if (!string.IsNullOrEmpty(status)) GUI.Label(new Rect(16, 16, 900, 40), status);
        }
    }
}
