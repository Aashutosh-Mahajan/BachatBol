export type NativeStatus = {
  listenerEnabled: boolean;
  consentGranted: boolean;
  pendingCount: number;
  conflictCount: number;
  permanentErrorCount: number;
  enabledApps: string[];
  lastCaptureAtMs: number;
};

type NativeBridge = {
  postMessage: (data: string) => void;
  onmessage: ((event: { data: string }) => void) | null;
};

export function getNativeBridge(
  root: { BachatBolNative?: NativeBridge } | null | undefined = typeof window === "undefined"
    ? null
    : (window as unknown as { BachatBolNative?: NativeBridge }),
): NativeBridge | null {
  const bridge = root?.BachatBolNative;
  if (!bridge || typeof bridge.postMessage !== "function") return null;
  return bridge;
}

export function showAndroidAlerts(isDemo: boolean, bridge: NativeBridge | null = getNativeBridge()): boolean {
  return Boolean(bridge) && !isDemo;
}

function post(bridge: NativeBridge, body: Record<string, unknown>) {
  bridge.postMessage(JSON.stringify(body));
}

export function nativeGetStatus(bridge: NativeBridge = getNativeBridge()!): Promise<NativeStatus> {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error("NATIVE_TIMEOUT")), 4000);
    bridge.onmessage = (event) => {
      window.clearTimeout(timer);
      try {
        const data = JSON.parse(event.data) as NativeStatus;
        resolve({
          listenerEnabled: Boolean(data.listenerEnabled),
          consentGranted: Boolean(data.consentGranted),
          pendingCount: Number(data.pendingCount) || 0,
          conflictCount: Number(data.conflictCount) || 0,
          permanentErrorCount: Number(data.permanentErrorCount) || 0,
          enabledApps: Array.isArray(data.enabledApps) ? data.enabledApps : [],
          lastCaptureAtMs: Number(data.lastCaptureAtMs) || 0,
        });
      } catch (err) {
        reject(err);
      }
    };
    post(bridge, { action: "getStatus" });
  });
}

export function nativeSetAppEnabled(packageName: string, enabled: boolean, bridge = getNativeBridge()) {
  if (!bridge) return;
  post(bridge, { action: "setAppEnabled", packageName, enabled });
}

export function nativeSetSession(
  token: string | null,
  isDemo: boolean,
  ownerId: string | null = null,
  bridge = getNativeBridge(),
) {
  if (!bridge) return;
  post(bridge, { action: "setSession", token, ownerId, isDemo });
}

export function nativeRequestConsent(bridge = getNativeBridge()) {
  if (!bridge) return;
  post(bridge, { action: "requestNativeNotificationConsent" });
}

export function nativeOpenAppInfo(bridge = getNativeBridge()) {
  if (!bridge) return;
  post(bridge, { action: "openAppInfo" });
}

export function nativeOpenNotificationAccess(bridge = getNativeBridge()) {
  if (!bridge) return;
  post(bridge, { action: "openNotificationAccess" });
}

export function nativeFlushQueue(bridge = getNativeBridge()) {
  if (!bridge) return;
  post(bridge, { action: "flushQueue" });
}

export function nativeLogout(bridge = getNativeBridge()) {
  if (!bridge) return;
  post(bridge, { action: "logout" });
}
