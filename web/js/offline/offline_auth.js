/**
 * Meow Quest Offline — Parent PIN & Recovery Code Authentication Manager
 *
 * Manages PBKDF2/SHA-256 PIN setup, single-use recovery code reset,
 * 5-attempt lockout, and sessionStorage-backed parent auth state.
 */

import { ApiError } from "../api_client.js";
import {
  createRecoveryCode,
  hashSecret,
  verifySecret,
} from "./storage_idb.js";

export const DEFAULT_DEMO_PIN = "1234";
export const PARENT_SESSION_TTL_SEC = 900;
export const PIN_MAX_FAILED_ATTEMPTS = 5;
export const PIN_LOCKOUT_SEC = 60;

const PARENT_SESSION_STORAGE_KEY = "mq_offline_parent_session";

export class OfflineParentAuthManager {
  /**
   * @param {{
   *   storage: import("./storage_idb.js").OfflineStorage,
   *   ensureReady: () => Promise<unknown>,
   *   nowFn: () => number,
   *   mode: "demo" | "full",
   *   sessionStorage?: Storage | null,
   * }} options
   */
  constructor({ storage, ensureReady, nowFn, mode, sessionStorage = null }) {
    this.storage = storage;
    this.ensureReady = ensureReady;
    this._nowFn = nowFn;
    this.mode = mode === "full" ? "full" : "demo";
    this._sessionStorage = sessionStorage;
    this._parentSessionFallback = null;
  }

  _now() {
    return Math.trunc(this._nowFn());
  }

  writeSession(sessionObj) {
    this._parentSessionFallback = sessionObj;
    if (this._sessionStorage) {
      try {
        if (sessionObj) {
          this._sessionStorage.setItem(PARENT_SESSION_STORAGE_KEY, JSON.stringify(sessionObj));
        } else {
          this._sessionStorage.removeItem(PARENT_SESSION_STORAGE_KEY);
        }
      } catch (_) {
        // Ignore Safari private mode or Quota errors on sessionStorage
      }
    }
  }

  readSession() {
    if (this._sessionStorage) {
      try {
        const raw = this._sessionStorage.getItem(PARENT_SESSION_STORAGE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed && typeof parsed === "object") {
            this._parentSessionFallback = parsed;
            return parsed;
          }
        }
      } catch (_) {
        // Fall through to in-memory session
      }
    }
    return this._parentSessionFallback;
  }

  requireAuth() {
    const sess = this.readSession();
    const now = this._now();
    if (!sess || !sess.authenticated || Number(sess.expires_at || 0) <= now) {
      this.writeSession(null);
      throw new ApiError(401, "Parent authentication required.");
    }
    return sess;
  }

  async isPinConfigured() {
    await this.ensureReady();
    const rec = await this.storage.get("parent_settings", "pin_hash_sha256");
    return Boolean(rec?.value && typeof rec.value === "object" && rec.value.hash);
  }

  async setupInitialPin(pin) {
    await this.ensureReady();
    const cleanPin = String(pin ?? "").trim();
    if (cleanPin.length < 4) {
      throw new ApiError(422, "家長 PIN 碼至少需要 4 碼。");
    }
    const alreadyConfigured = await this.isPinConfigured();
    if (alreadyConfigured) {
      // Require active parent auth before overwriting an existing PIN
      this.requireAuth();
    }

    const pinRecord = await hashSecret(cleanPin);
    const recoveryCode = createRecoveryCode();
    const recoveryRecord = await hashSecret(recoveryCode);

    await this.storage.put("parent_settings", { key: "pin_hash_sha256", value: pinRecord });
    await this.storage.put("parent_settings", {
      key: "recovery_code_hash_sha256",
      value: { ...recoveryRecord, used: false },
    });
    await this.storage.put("parent_settings", {
      key: "__parent_pin_lockout",
      value: { fails: 0, locked_until_ts: 0 },
    });

    const now = this._now();
    this.writeSession({
      authenticated: true,
      expires_at: now + PARENT_SESSION_TTL_SEC,
    });

    return {
      recovery_code: recoveryCode,
      authenticated: true,
      expires_in_sec: PARENT_SESSION_TTL_SEC,
    };
  }

  async resetPinWithRecoveryCode(code, newPin) {
    await this.ensureReady();
    const cleanNewPin = String(newPin ?? "").trim();
    if (cleanNewPin.length < 4) {
      throw new ApiError(422, "新 PIN 碼至少需要 4 碼。");
    }
    const recEntry = await this.storage.get("parent_settings", "recovery_code_hash_sha256");
    const rec = recEntry?.value;
    if (!rec || typeof rec !== "object" || rec.used === true) {
      throw new ApiError(401, "復原碼無效或已使用過。");
    }

    const normalizedCode = String(code ?? "").trim().toUpperCase();
    const ok = await verifySecret(normalizedCode, rec);
    if (!ok) {
      throw new ApiError(401, "復原碼不正確。");
    }

    // Single-use invalidation
    await this.storage.put("parent_settings", {
      key: "recovery_code_hash_sha256",
      value: { ...rec, used: true },
    });
    const newPinRecord = await hashSecret(cleanNewPin);
    await this.storage.put("parent_settings", { key: "pin_hash_sha256", value: newPinRecord });
    await this.storage.put("parent_settings", {
      key: "__parent_pin_lockout",
      value: { fails: 0, locked_until_ts: 0 },
    });

    const now = this._now();
    this.writeSession({
      authenticated: true,
      expires_at: now + PARENT_SESSION_TTL_SEC,
    });

    return {
      reset: true,
      authenticated: true,
      expires_in_sec: PARENT_SESSION_TTL_SEC,
    };
  }

  async parentLogin(pin) {
    await this.ensureReady();
    const now = this._now();
    const lockoutRec = await this.storage.get("parent_settings", "__parent_pin_lockout");
    const lockout = lockoutRec?.value || { fails: 0, locked_until_ts: 0 };
    if (Number(lockout.locked_until_ts || 0) > now) {
      const rem = Number(lockout.locked_until_ts) - now;
      throw new ApiError(429, `PIN 嘗試次數過多，請 ${rem} 秒後再試。`);
    }

    const pinEntry = await this.storage.get("parent_settings", "pin_hash_sha256");
    const pinRecord = pinEntry?.value;
    let verified = false;

    if (!pinRecord || typeof pinRecord !== "object" || !pinRecord.hash) {
      if (this.mode === "demo") {
        verified = String(pin ?? "") === DEFAULT_DEMO_PIN;
      } else {
        throw new ApiError(403, "尚未設定家長 PIN 碼，請先完成首次設定。");
      }
    } else {
      verified = await verifySecret(String(pin ?? ""), pinRecord);
    }

    if (!verified) {
      const nextFails = Number(lockout.fails || 0) + 1;
      if (nextFails >= PIN_MAX_FAILED_ATTEMPTS) {
        await this.storage.put("parent_settings", {
          key: "__parent_pin_lockout",
          value: { fails: 0, locked_until_ts: now + PIN_LOCKOUT_SEC },
        });
        throw new ApiError(429, `PIN 連續錯誤 ${PIN_MAX_FAILED_ATTEMPTS} 次，已鎖定 ${PIN_LOCKOUT_SEC} 秒。`);
      }
      await this.storage.put("parent_settings", {
        key: "__parent_pin_lockout",
        value: { fails: nextFails, locked_until_ts: 0 },
      });
      throw new ApiError(401, "PIN 碼錯誤");
    }

    await this.storage.put("parent_settings", {
      key: "__parent_pin_lockout",
      value: { fails: 0, locked_until_ts: 0 },
    });
    this.writeSession({
      authenticated: true,
      expires_at: now + PARENT_SESSION_TTL_SEC,
    });

    return {
      authenticated: true,
      expires_in_sec: PARENT_SESSION_TTL_SEC,
    };
  }

  async parentLogout() {
    await this.ensureReady();
    this.writeSession(null);
    return { authenticated: false };
  }

  async createPairCode() {
    await this.ensureReady();
    this.requireAuth();
    return { pair_code: "OFFLINE", expires_in_sec: 0 };
  }
}
