/**
 * Meow Quest — Bounded JPEG Camera & Image Capture Helpers
 *
 * Pure ES module (no top-level window/document/localStorage access on import).
 */

import { MAX_BINARY_BYTES } from "./api_client.js";

/**
 * Draw an HTMLVideoElement or HTMLImageElement (unmirrored) into a bounded canvas
 * and encode as JPEG with quality backoff until blob.size <= maxBytes.
 */
export async function captureElementToJpegBlob(
  sourceEl,
  {
    maxDim = 480,
    canvasEl = null,
    qualities = [0.78, 0.6, 0.45, 0.32],
    maxBytes = MAX_BINARY_BYTES,
  } = {}
) {
  if (!sourceEl || typeof sourceEl !== "object") {
    return null;
  }

  const isVideo =
    (typeof HTMLVideoElement !== "undefined" && sourceEl instanceof HTMLVideoElement) ||
    ("videoWidth" in sourceEl && "readyState" in sourceEl);
  const isImage =
    !isVideo &&
    ((typeof HTMLImageElement !== "undefined" && sourceEl instanceof HTMLImageElement) ||
      "naturalWidth" in sourceEl);

  let srcWidth = 0;
  let srcHeight = 0;
  if (isVideo) {
    if (Number(sourceEl.readyState ?? 0) < 2) {
      return null;
    }
    if ("srcObject" in sourceEl && sourceEl.srcObject === null && !sourceEl.currentSrc && !sourceEl.src) {
      return null;
    }
    srcWidth = Number(sourceEl.videoWidth) || 480;
    srcHeight = Number(sourceEl.videoHeight) || 360;
  } else if (isImage) {
    srcWidth = Number(sourceEl.naturalWidth) || 480;
    srcHeight = Number(sourceEl.naturalHeight) || 480;
  } else {
    return null;
  }

  const canvas = canvasEl || globalThis.document?.createElement?.("canvas") || null;
  if (!canvas || typeof canvas.getContext !== "function" || typeof canvas.toBlob !== "function") {
    return null;
  }

  const boundedDim = Math.max(1, Number(maxDim) || 480);
  const scale = Math.min(1, boundedDim / Math.max(srcWidth, srcHeight));
  const w = Math.max(1, Math.round(srcWidth * scale));
  const h = Math.max(1, Math.round(srcHeight * scale));

  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return null;
  }
  // Always unmirrored drawImage for backend ML and avatar processing.
  ctx.drawImage(sourceEl, 0, 0, w, h);

  for (const quality of qualities) {
    const blob = await new Promise((resolve) =>
      canvas.toBlob((b) => resolve(b), "image/jpeg", quality)
    );
    if (blob && blob.size <= maxBytes) {
      return blob;
    }
  }
  return null;
}

/**
 * Create a single-flight frame capturer sharing a reusable canvas element.
 */
export function createFrameCapturer({ canvasEl = null, maxDim = 480 } = {}) {
  let targetCanvas = canvasEl;
  let inFlight = false;

  return {
    setCanvas(nextCanvasEl) {
      targetCanvas = nextCanvasEl || null;
    },
    async capture(videoEl) {
      if (!videoEl || inFlight) {
        return null;
      }
      inFlight = true;
      try {
        return await captureElementToJpegBlob(videoEl, {
          maxDim,
          canvasEl: targetCanvas,
        });
      } finally {
        inFlight = false;
      }
    },
  };
}

/**
 * Load a File/Blob into an HTMLImageElement and release the temporary object URL.
 */
export function readFileAsImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = (err) => {
      URL.revokeObjectURL(url);
      reject(err);
    };
    img.src = url;
  });
}
