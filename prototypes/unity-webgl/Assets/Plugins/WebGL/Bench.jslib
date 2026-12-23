// Browser side of the C5 benchmark for the Unity WebGL prototype (issue C4). It mirrors what
// tools/bench/harness.js does for the JavaScript prototypes: the same clock (performance.now(), so
// time to first image counts from navigation start), gl.finish() after every frame, the same
// environment fields and a downloaded JSON file in the harness schema.
mergeInto(LibraryManager.library, {
  Bench_Now: function () {
    return performance.now();
  },

  Bench_Finish: function () {
    if (typeof GLctx !== "undefined" && GLctx) GLctx.finish();
  },

  // Value of an integer query parameter: -1 when absent, `fallback` when present without a number.
  Bench_QueryInt: function (namePtr, fallback) {
    var params = new URLSearchParams(location.search);
    var name = UTF8ToString(namePtr);
    if (!params.has(name)) return -1;
    var value = parseInt(params.get(name), 10);
    return isNaN(value) ? fallback : value;
  },

  Bench_Environment: function () {
    var env = { userAgent: navigator.userAgent, devicePixelRatio: window.devicePixelRatio, gpu: "unknown" };
    try {
      var info = GLctx.getExtension("WEBGL_debug_renderer_info");
      if (info) env.gpu = GLctx.getParameter(info.UNMASKED_RENDERER_WEBGL);
    } catch (e) {}
    var text = JSON.stringify(env);
    var size = lengthBytesUTF8(text) + 1;
    var buffer = _malloc(size);
    stringToUTF8(text, buffer, size);
    return buffer;
  },

  Bench_Report: function (jsonPtr) {
    var result = JSON.parse(UTF8ToString(jsonPtr));
    window.__ionolanderBench = result;
    console.log("IONOLANDER benchmark result", result);
    var blob = new Blob([JSON.stringify(result, null, 2)], { type: "application/json" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = result.label + "-" + result.measuredAt.slice(0, 19).replace(/[:T]/g, "-") + ".json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(a.href);
  },
});
