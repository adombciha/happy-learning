/**
 * Meow Quest — Shared Telemetry Queue (Node-safe pure ESM)
 *
 * Batches client_health and behavioral telemetry events for both
 * ApiClient (online) and OfflineApiClient (offline), ensuring telemetry
 * failures never disrupt child gameplay and concurrent enqueues drain fully.
 */

function makeUuid() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `evt-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

export class TelemetryQueue {
  /**
   * @param {{
   *   sendBatchFn: (events: Array<object>) => Promise<unknown>,
   *   batchSize?: number,
   * }} options
   */
  constructor({ sendBatchFn, batchSize = 20 } = {}) {
    if (typeof sendBatchFn !== "function") {
      throw new TypeError("TelemetryQueue requires a sendBatchFn function");
    }
    this._sendBatchFn = sendBatchFn;
    this._batchSize = Math.max(1, Number(batchSize) || 20);
    this.queue = [];
    this._flushing = false;
  }

  enqueueHealth(kind, details = {}, context = {}) {
    this.queue.push({
      event_uuid: makeUuid(),
      ts_ms: Date.now(),
      profile_id: context.profile_id || null,
      stage_id: context.stage_id || null,
      slot_id: context.slot_id || null,
      variant_id: context.variant_id || null,
      event_type: "client_health",
      payload: {
        kind,
        ...details,
      },
    });
    return this.flush();
  }

  enqueueBehavior(eventType, payload = {}, context = {}) {
    this.queue.push({
      event_uuid: makeUuid(),
      ts_ms: Date.now(),
      profile_id: context.profile_id || null,
      stage_id: context.stage_id || null,
      slot_id: context.slot_id || null,
      variant_id: context.variant_id || null,
      event_type: eventType,
      payload,
    });
    return this.flush();
  }

  async flush() {
    if (this._flushing || this.queue.length === 0) {
      return;
    }
    this._flushing = true;
    try {
      while (this.queue.length > 0) {
        const batch = this.queue.splice(0, this._batchSize);
        await this._sendBatchFn(batch);
      }
    } catch (_) {
      // Telemetry failures must never disrupt child gameplay
    } finally {
      this._flushing = false;
    }
  }
}
