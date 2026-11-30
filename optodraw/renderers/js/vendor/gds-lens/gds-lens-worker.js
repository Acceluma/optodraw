(() => {
  // src/load-errors.js
  var OOM_PATTERN = /memory access out of bounds|Cannot enlarge memory|Aborted\(|out of memory|Array buffer allocation failed|Invalid (typed )?array length/i;
  var OOM_MESSAGE = "Out of memory: this layout is too large to open.\n\nThe viewer parses layouts in a 32-bit WebAssembly module, so the whole flattened design has to fit in 4 GB. Layouts that reuse cells (arrays and repeated placements) go much further than fully flattened ones, because a repeated cell is drawn as GPU instances instead of being copied for every placement.";
  function describeLoadFailure(err, prefix) {
    const text = err && err.message ? err.message : String(err);
    if (OOM_PATTERN.test(text)) return `${OOM_MESSAGE}

(${text})`;
    return prefix ? `${prefix}: ${text}` : text;
  }

  // src/wasm-worker.js
  var debugToConsole = false;
  var taggingProgress = false;
  function safeStringify(arg) {
    if (typeof arg === "string") return arg;
    if (arg instanceof Error) return arg.stack || arg.message;
    try {
      return JSON.stringify(arg);
    } catch {
      return String(arg);
    }
  }
  var originalLog = console.log.bind(console);
  var originalError = console.error.bind(console);
  console.log = (...args) => {
    if (debugToConsole) originalLog(...args);
    try {
      postMessage({ type: "gdsLog", level: "log", text: args.map(safeStringify).join(" ") });
    } catch {
    }
  };
  console.error = (...args) => {
    originalError(...args);
    try {
      postMessage({ type: "gdsLog", level: "error", text: args.map(safeStringify).join(" ") });
    } catch {
    }
  };
  console.log("[GDS worker] script started executing, typeof createGdstkModule:", typeof createGdstkModule);
  self.onerror = (msg, url, line, col, err) => {
    console.error("[GDS worker] self.onerror:", msg, "at", url + ":" + line + ":" + col, err && err.stack);
  };
  self.addEventListener("unhandledrejection", (event) => {
    console.error("[GDS worker] unhandled promise rejection inside worker:", event.reason);
  });
  function moduleArgs() {
    const base = self.gdsLensScriptBase;
    if (!base) return {};
    return { locateFile: (file) => new URL(file, base).href };
  }
  var inspectModule = null;
  var SNAPSHOT_ARRAYS = [
    "roots",
    "counts",
    "xy",
    "starts",
    "tagIndex",
    "tags",
    "placements",
    "labels",
    "text",
    "reps",
    "boxes"
  ];
  function startInspect(message) {
    debugToConsole = !!message.debug;
    createGdstkModule(moduleArgs()).then((Module) => {
      Module.FS.writeFile("/input.layout", new Uint8Array(message.fileData));
      const options = { releaseFile: true, snapshot: true };
      if (message.root) options.root = message.root;
      const result = Module.inspectLoad("/input.layout", options);
      console.log("[GDS worker] inspect index:", result.ok ? `${result.polygons} polygons, ${result.placements} placements, ${result.labels} labels` : result.error);
      const transferList = result.ok ? SNAPSHOT_ARRAYS.map((name) => result.snapshot[name].buffer) : [];
      postMessage({ type: "inspectSnapshot", ...result }, transferList);
    }).catch((err) => {
      console.error("[GDS worker] inspect index failed:", err, err && err.stack);
      postMessage({ type: "inspectSnapshot", ok: false, error: describeLoadFailure(err, "Inspect worker failed") });
    });
  }
  function restoreInspect(message) {
    debugToConsole = !!message.debug;
    createGdstkModule(moduleArgs()).then((Module) => {
      Module.inspectRestore(message.snapshot);
      inspectModule = Module;
      postMessage({ type: "inspectReady", ok: true });
    }).catch((err) => {
      console.error("[GDS worker] inspect restore failed:", err, err && err.stack);
      postMessage({ type: "inspectReady", ok: false, error: describeLoadFailure(err, "Inspect worker failed") });
    });
  }
  function answerInspect(message) {
    if (!inspectModule) {
      postMessage({ type: "inspectHits", id: message.id, hits: [], total: 0, truncated: false });
      return;
    }
    const result = inspectModule.inspectAt(
      message.x,
      message.y,
      message.tolerance,
      message.ranks,
      message.limit,
      message.labelPx || 0
    );
    const transferList = result.hits.map((hit) => hit.points.buffer);
    postMessage({
      type: "inspectHits",
      id: message.id,
      hits: result.hits,
      total: result.total,
      truncated: result.truncated
    }, transferList);
  }
  console.log("[GDS worker] registering onmessage handler");
  self.onmessage = (event) => {
    const message = event.data;
    console.log("[GDS worker] received message, type:", message.type);
    if (message.type === "inspect") return startInspect(message);
    if (message.type === "inspectRestore") return restoreInspect(message);
    if (message.type === "inspectAt") return answerInspect(message);
    if (message.type !== "parse") return;
    debugToConsole = !!message.debug;
    if (message.shard && !taggingProgress) {
      taggingProgress = true;
      const realPostMessage = self.postMessage.bind(self);
      const shardIndex = message.shard.index;
      self.postMessage = (data, transfer) => {
        if (data && data.type === "gdsProgress") data = { ...data, shard: shardIndex };
        return transfer === void 0 ? realPostMessage(data) : realPostMessage(data, transfer);
      };
    }
    console.log("[GDS worker] fileData byteLength:", message.fileData && message.fileData.byteLength);
    console.log("[GDS worker] calling createGdstkModule()...");
    createGdstkModule(moduleArgs()).then((Module) => {
      console.log("[GDS worker] createGdstkModule() resolved, Module keys:", Object.keys(Module).filter((k) => typeof Module[k] === "function"));
      console.log("[GDS worker] writing /input.layout to MEMFS...");
      Module.FS.writeFile("/input.layout", new Uint8Array(message.fileData));
      const shard = message.shard || null;
      const options = shard ? {
        tags: shard.tags,
        stripes: shard.stripes,
        labels: shard.index === 0,
        hierarchy: shard.index === 0,
        releaseFile: true
      } : {};
      if (message.root) options.root = message.root;
      console.log(
        "[GDS worker] calling Module.parseGdsToLayers('/input.layout')",
        shard ? `shard ${shard.index} of ${shard.count}, ${shard.tags.length} tags (${(shard.stripes || []).length / 3} shared)` : "unsplit"
      );
      const result = Module.parseGdsToLayers("/input.layout", options);
      console.log("[GDS worker] parseGdsToLayers returned, ok:", result.ok, "format:", result.format, "error:", result.error);
      if (!options.releaseFile) Module.FS.unlink("/input.layout");
      if (!result.ok) {
        postMessage({ type: "gdsResult", ok: false, error: result.error });
        return;
      }
      console.log(
        "[GDS worker] layers:",
        result.layers.length,
        "instance groups:",
        result.instanceGroups.length,
        "cells:",
        result.hierarchy ? result.hierarchy.cellCount : 0,
        "-- posting gdsResult back to main thread"
      );
      const transferList = [];
      for (const layer of result.layers) {
        transferList.push(
          layer.outlineVertices.buffer,
          layer.outlineRanges.buffer,
          layer.fillVertices.buffer
        );
        transferList.push(
          layer.textChars.buffer,
          layer.textLengths.buffer,
          layer.textOrigins.buffer,
          layer.textAnchors.buffer
        );
      }
      for (const group of result.instanceGroups) {
        transferList.push(group.instances.buffer);
        for (const layer of group.layers) {
          transferList.push(
            layer.outlineVertices.buffer,
            layer.outlineRanges.buffer,
            layer.fillVertices.buffer
          );
        }
      }
      for (const cell of result.hierarchy && result.hierarchy.cells || []) {
        for (const ref of cell.refs) {
          if (ref.placements) transferList.push(ref.placements.buffer);
        }
      }
      const ports = result.ports && result.ports.xydw ? result.ports : null;
      if (ports) {
        transferList.push(
          ports.xydw.buffer,
          ports.type.buffer,
          ports.nameChars.buffer,
          ports.nameOffsets.buffer
        );
      }
      postMessage(
        {
          type: "gdsResult",
          ok: true,
          shard: shard ? shard.index : 0,
          layers: result.layers,
          instanceGroups: result.instanceGroups,
          hierarchy: result.hierarchy && result.hierarchy.cells ? result.hierarchy : null,
          bbox: result.bbox,
          hasGeometry: result.hasGeometry,
          ports,
          topCells: result.topCells,
          root: result.root
        },
        transferList
      );
      console.log("[GDS worker] postMessage(gdsResult) call returned");
    }).catch((err) => {
      console.error("[GDS worker] createGdstkModule() chain rejected:", err, err && err.stack);
      postMessage({ type: "gdsResult", ok: false, error: describeLoadFailure(err, "Layout worker failed") });
    });
  };
  console.log("[GDS worker] onmessage handler registered, script finished top-level execution");
})();
