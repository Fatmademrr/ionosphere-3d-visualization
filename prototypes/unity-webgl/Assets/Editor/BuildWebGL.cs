// Builds the Unity WebGL prototype (issue C4) into Build/WebGL, from the menu or from the command line:
//
//   Unity.exe -batchmode -quit -projectPath prototypes/unity-webgl -buildTarget WebGL
//             -executeMethod Ionolander.Prototype.EditorTools.BuildWebGL.Build -logFile build.log
//
// The scene is generated here (one empty object with VolumePrototype), so no hand-edited scene file
// is needed. Compression is off: measure_build.py gzips every file itself, and the page then works
// from any static file server without Content-Encoding headers.
using System.IO;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Ionolander.Prototype.EditorTools
{
    public static class BuildWebGL
    {
        const string ScenePath = "Assets/Scenes/Main.unity";
        const string VolumePath = "Assets/StreamingAssets/volume-128.raw";
        const string OutputPath = "Build/WebGL";

        [MenuItem("IONOLANDER/Create scene")]
        public static void CreateScene()
        {
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            new GameObject("IONOLANDER prototype").AddComponent<VolumePrototype>();
            Directory.CreateDirectory(Path.GetDirectoryName(ScenePath));
            EditorSceneManager.SaveScene(scene, ScenePath);
        }

        [MenuItem("IONOLANDER/Build WebGL prototype")]
        public static void Build()
        {
            if (!File.Exists(VolumePath))
            {
                Fail($"{VolumePath} is missing: run tools/bench/make_synthetic_volume.py first (see README.md)");
                return;
            }
            CreateScene();

            PlayerSettings.companyName = "IONOLANDER";
            PlayerSettings.productName = "IONOLANDER Unity WebGL prototype";
            PlayerSettings.defaultWebScreenWidth = 1920;
            PlayerSettings.defaultWebScreenHeight = 1080;
            PlayerSettings.runInBackground = true;
            PlayerSettings.WebGL.template = "PROJECT:Bench";
            PlayerSettings.WebGL.compressionFormat = WebGLCompressionFormat.Disabled;
            PlayerSettings.WebGL.decompressionFallback = false;
            PlayerSettings.WebGL.dataCaching = false; // every run loads from the network, like a first visit

            var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
            {
                scenes = new[] { ScenePath },
                locationPathName = OutputPath,
                target = BuildTarget.WebGL,
                options = BuildOptions.None,
            });
            var summary = report.summary;
            if (summary.result != BuildResult.Succeeded)
            {
                Fail($"WebGL build {summary.result}: {summary.totalErrors} errors");
                return;
            }
            Debug.Log($"IONOLANDER: WebGL build written to {OutputPath} ({summary.totalSize / 1e6:F1} MB) in {summary.totalTime}");
        }

        static void Fail(string message)
        {
            Debug.LogError("IONOLANDER: " + message);
            if (Application.isBatchMode) EditorApplication.Exit(1);
        }
    }
}
