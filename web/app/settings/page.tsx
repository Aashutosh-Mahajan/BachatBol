"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ExportData } from "@/components/ExportData";
import { ProfileForm } from "@/components/ProfileForm";
import { LegalLinks } from "@/components/Legal";
import { RecoverySettingsSection } from "@/components/RecoverySettingsSection";
import { Shell, useLang } from "@/components/Shell";
import { BillsScreen } from "@/app/bills/screen";
import { GoalsScreen } from "@/app/goals/screen";
import { api } from "@/lib/api";
import { PAYMENT_APPS, appLabel } from "@/lib/apps";
import { t } from "@/lib/copy";
import { formatWhen } from "@/lib/format";
import { forgetLogin, lt, openedWithEmail } from "@/lib/login";
import type { ConsentRequest, DemoSession, Profile } from "@/lib/contracts";
import {
  getNativeBridge,
  nativeFlushQueue,
  nativeGetStatus,
  nativeLogout,
  nativeOpenAppInfo,
  nativeOpenNotificationAccess,
  nativeRequestConsent,
  nativeSetAppEnabled,
  nativeSetSession,
  showAndroidAlerts,
  type NativeStatus,
} from "@/lib/native";
import {
  captureOffConfirmed,
  clearPendingOff,
  consentPostAllowed,
  disableAllApps,
  pendingOff,
  pendingRetryAllowed,
  rememberPendingOff,
} from "@/lib/captureOff";
import { turnOnApp } from "@/lib/captureOn";
import { clearGrants, forgetGrant, forgetOwnVoice, forgetVoiceGrant, grantedOnThisDevice, rememberGrant } from "@/lib/consentGrants";
import { clearPrivateAccount, getAccountId, getDemoVoiceKey, getToken, isDemo, setDemoSession } from "@/lib/session";
import { voiceSessionId } from "@/lib/voiceSession";
import { homeShouldReload } from "@/lib/sessionReload";
import { beginWrite, finishWrite } from "@/lib/writeKey";

const PURPOSES: ConsentRequest["purpose"][] = [
  "notification_capture",
  "sarvam_text",
  "sarvam_voice",
  "sarvam_image",
  "sarvam_statement",
  "sarvam_own_voice",
];

export default function SettingsPage() {
  return (
    <Shell>
      <Settings />
    </Shell>
  );
}

function Settings() {
  const lang = useLang();
  const router = useRouter();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [consentNote, setConsentNote] = useState<string | null>(null);
  const [granted, setGranted] = useState<ConsentRequest["purpose"][]>([]);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [demo, setDemo] = useState(false);
  const [sessionKnown, setSessionKnown] = useState(false);
  const [canSignOut, setCanSignOut] = useState(false);
  const [android, setAndroid] = useState(false);
  const [status, setStatus] = useState<NativeStatus | null>(null);
  const [retryOff, setRetryOff] = useState(false);
  const [retryPurpose, setRetryPurpose] = useState<ConsentRequest["purpose"] | null>(null);

  useEffect(() => {
    const sync = () => {
      if (!homeShouldReload(getToken())) return;
      setDemo(isDemo());
      setSessionKnown(true);
      setCanSignOut(!isDemo() && openedWithEmail(getAccountId()));
      setGranted(grantedOnThisDevice());
      const bridge = getNativeBridge();
      const show = showAndroidAlerts(isDemo(), bridge);
      setAndroid(show);
      void api<Profile>("/profile", { lang })
        .then(setProfile)
        .catch((err) => setError(err instanceof Error ? err.message : "error"));
      if (show && bridge) {
        void nativeGetStatus(bridge)
          .then(setStatus)
          .catch(() => setStatus(null));
      } else {
        setStatus(null);
      }
    };
    sync();
    window.addEventListener("bachatbol:session", sync);
    return () => window.removeEventListener("bachatbol:session", sync);
  }, [lang]);

  useEffect(() => {
    const accountId = getAccountId();
    const pending = pendingOff(accountId);
    if (
      !pendingRetryAllowed({
        demo: isDemo(),
        accountId,
        pendingPurposes: pending,
      })
    ) {
      return;
    }
    if (!pending.includes("notification_capture") && !pending.includes("sarvam_text")) return;
    void retryPendingServerOff();
    // Retry a consent turn-off that failed while the phone was already switched off.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang]);

  async function confirmCaptureOff(): Promise<boolean> {
    disableAllApps(
      PAYMENT_APPS.map((app) => app.packageName),
      (packageName, enabled) => nativeSetAppEnabled(packageName, enabled),
    );
    const bridge = getNativeBridge();
    if (!bridge) return true;
    try {
      const next = await nativeGetStatus(bridge);
      setStatus(next);
      return captureOffConfirmed(next);
    } catch {
      setStatus(null);
      return false;
    }
  }

  async function postConsent(purpose: ConsentRequest["purpose"], accountId: string | null, granted: boolean) {
    if (
      !consentPostAllowed({
        demo: isDemo(),
        capturedAccountId: accountId,
        activeAccountId: getAccountId(),
      })
    ) {
      throw new Error("SESSION_CHANGED");
    }
    const body: ConsentRequest = {
      purpose,
      granted,
      policy_version: "1",
      language: lang,
    };
    const key = beginWrite(`consents:${purpose}`, body);
    await api("/consents", {
      method: "POST",
      body,
      lang,
      idempotent: true,
      idempotencyKey: key,
    });
    finishWrite(`consents:${purpose}`);
    clearPendingOff(purpose, accountId);
  }

  function dropVoiceGrantLocally() {
    forgetGrant("sarvam_voice");
    forgetVoiceGrant(voiceSessionId(getToken(), getAccountId(), isDemo(), getDemoVoiceKey()));
    setGranted(grantedOnThisDevice());
  }

  /** The clip goes first, so nothing can be sent even if the server cannot be reached. */
  function dropOwnVoiceLocally() {
    forgetOwnVoice();
    forgetGrant("sarvam_own_voice");
    forgetVoiceGrant(voiceSessionId(getToken(), getAccountId(), isDemo(), getDemoVoiceKey()), "sarvam_own_voice");
  }

  async function retryPendingServerOff() {
    const accountId = getAccountId();
    const pending = pendingOff(accountId);
    if (
      !pendingRetryAllowed({
        demo: isDemo(),
        accountId,
        pendingPurposes: pending,
      })
    ) {
      return;
    }
    for (const purpose of pending) {
      try {
        if (purpose === "sarvam_voice") dropVoiceGrantLocally();
        await postConsent(purpose as ConsentRequest["purpose"], accountId, false);
        forgetGrant(purpose as ConsentRequest["purpose"]);
        if (purpose === "sarvam_voice") dropVoiceGrantLocally();
      } catch {
        return;
      }
    }
    setGranted(grantedOnThisDevice());
  }

  async function turnOff(purpose: ConsentRequest["purpose"]) {
    const accountId = getAccountId();
    setError(null);
    setRetryOff(false);
    setRetryPurpose(null);
    if (purpose === "sarvam_voice") dropVoiceGrantLocally();
    if (purpose === "sarvam_own_voice") dropOwnVoiceLocally();
    if (purpose === "notification_capture") {
      const confirmed = await confirmCaptureOff();
      if (!confirmed) {
        setConsentNote(null);
        setError(t(lang, "consentOffUnconfirmed"));
        setRetryOff(true);
        setRetryPurpose(purpose);
        return;
      }
    }
    try {
      await postConsent(purpose, accountId, false);
      forgetGrant(purpose);
      if (purpose === "sarvam_voice") dropVoiceGrantLocally();
      setGranted(grantedOnThisDevice());
      setConsentNote(t(lang, "consentOffDone"));
    } catch (err) {
      rememberPendingOff(purpose, accountId);
      if (purpose === "notification_capture") {
        setConsentNote(t(lang, "consentOffPending"));
      }
      if (!(err instanceof Error && err.message === "SESSION_CHANGED")) {
        setError(err instanceof Error ? err.message : "error");
      }
      setRetryOff(true);
      setRetryPurpose(purpose);
    }
  }

  /** Leaves this device only. The account and its data stay on the server. */
  function signOut() {
    nativeLogout();
    clearPrivateAccount();
    clearGrants();
    forgetLogin();
    router.replace("/");
  }

  async function deleteAccount() {
    try {
      await api("/account", {
        method: "DELETE",
        lang,
      });
      nativeLogout();
      clearPrivateAccount();
      clearGrants();
      forgetLogin();
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    }
  }

  async function toggleApp(packageName: string, enabled: boolean) {
    const bridge = getNativeBridge();
    if (!bridge) return;
    if (enabled) {
      const accountId = getAccountId();
      setError(null);
      try {
        const result = await turnOnApp({
          phoneAllowed: async () => (await nativeGetStatus(bridge)).consentGranted,
          askPhone: () => nativeRequestConsent(),
          sameAccount: () =>
            consentPostAllowed({ demo: isDemo(), capturedAccountId: accountId, activeAccountId: getAccountId() }),
          tellServer: () => postConsent("notification_capture", accountId, true),
          enable: () => nativeSetAppEnabled(packageName, true),
        });
        if (result !== "on") return;
      } catch (err) {
        setError(err instanceof Error ? err.message : "error");
        return;
      }
      rememberGrant("notification_capture");
      setGranted(grantedOnThisDevice());
    } else {
      nativeSetAppEnabled(packageName, false);
    }
    try {
      setStatus(await nativeGetStatus(bridge));
    } catch {
      setStatus((prev) =>
        prev
          ? {
              ...prev,
              enabledApps: enabled
                ? [...new Set([...prev.enabledApps, packageName])]
                : prev.enabledApps.filter((item) => item !== packageName),
            }
          : prev,
      );
    }
  }

  const lastCapture =
    status && status.lastCaptureAtMs > 0
      ? formatWhen(new Date(status.lastCaptureAtMs).toISOString(), lang)
      : t(lang, "noCaptureYet");

  return (
    <div className="page columns">
      <h2 className="q">{t(lang, "settings")}</h2>
      {error ? <p className="warn">{error}</p> : null}
      {!demo ? (
        <button
          className="btn secondary"
          type="button"
          style={{ width: "100%", marginBottom: 12 }}
          onClick={() => {
            void api<DemoSession>("/demo/session", { method: "POST", lang })
              .then((session) => {
                setDemoSession(session.token);
                nativeSetSession(session.token, true, null);
                router.push("/home/");
              })
              .catch((err) => setError(err instanceof Error ? err.message : "error"));
          }}
        >
          {t(lang, "tryDemo")}
        </button>
      ) : null}
      {profile ? (
        <ProfileForm
          lang={lang}
          initial={profile}
          submitLabel={t(lang, "saveSettings")}
          onSave={async (next) => {
            const savedProfile = await api<Profile>("/profile", { method: "PUT", body: next, lang });
            setProfile(savedProfile);
            setSaved(true);
          }}
        />
      ) : (
        <p className="muted">{t(lang, "loading")}</p>
      )}
      {saved ? <p className="muted">{t(lang, "saved")}</p> : null}
      <BillsScreen compact />
      <GoalsScreen compact />

      {!demo ? (
        <div className="tile">
          <strong>{t(lang, "consentsTitle")}</strong>
          <p>{t(lang, "consentsHint")}</p>
          {granted.length === 0 ? <p>{t(lang, "consentsNone")}</p> : null}
          {PURPOSES.filter((purpose) => granted.includes(purpose)).map((purpose) => (
            <button
              key={purpose}
              className="btn secondary"
              type="button"
              style={{ width: "100%", marginTop: 8 }}
              onClick={() => void turnOff(purpose)}
            >
              {t(lang, `consentOff_${purpose}`)}
            </button>
          ))}
          {consentNote ? <p>{consentNote}</p> : null}
          {retryOff && retryPurpose ? (
            <button className="btn secondary" type="button" style={{ width: "100%", marginTop: 8 }} onClick={() => void turnOff(retryPurpose)}>
              {t(lang, "consentOffRetry")}
            </button>
          ) : null}
        </div>
      ) : null}

      {android ? (
        <div className="tile" data-android-alerts="1">
          <strong>{t(lang, "androidTitle")}</strong>
          <p>{t(lang, "androidHint")}</p>
          <ol className="steps">
            <li>{t(lang, "androidStep1")}</li>
            <li>{t(lang, "androidStep2")}</li>
            <li>{t(lang, "androidStep3")}</li>
          </ol>
          <button className="btn secondary" type="button" style={{ width: "100%" }} onClick={() => nativeOpenAppInfo()}>
            {t(lang, "openAppInfo")}
          </button>
          <button
            className="btn secondary"
            type="button"
            style={{ width: "100%", marginTop: 8 }}
            onClick={() => nativeOpenNotificationAccess()}
          >
            {t(lang, "openNotifyAccess")}
          </button>
          <button
            className="btn secondary"
            type="button"
            style={{ width: "100%", marginTop: 8 }}
            onClick={() => {
              nativeRequestConsent();
            }}
          >
            {t(lang, "askNotifyConsent")}
          </button>
          <p>
            {t(lang, "lastCapture")}: {lastCapture}
          </p>
          <p>
            {t(lang, "waitingCount")}: {status?.pendingCount ?? 0}
          </p>
          {PAYMENT_APPS.map((app) => {
            const on = Boolean(status?.enabledApps.includes(app.packageName));
            return (
              <label className="check app-switch" key={app.packageName}>
                <input
                  type="checkbox"
                  checked={on}
                  onChange={(e) => void toggleApp(app.packageName, e.target.checked)}
                />
                {appLabel(app, lang)}
              </label>
            );
          })}
          <button className="btn secondary" type="button" style={{ width: "100%", marginTop: 8 }} onClick={() => nativeFlushQueue()}>
            {t(lang, "flushQueue")}
          </button>
        </div>
      ) : null}

      {canSignOut ? (
        <div className="tile">
          <strong>{lt(lang, "signOutTitle")}</strong>
          <p>{lt(lang, "signOutHint")}</p>
          <button className="btn secondary" type="button" style={{ width: "100%" }} onClick={signOut}>
            {lt(lang, "signOut")}
          </button>
        </div>
      ) : null}

      {!demo ? <RecoverySettingsSection lang={lang} /> : null}

      {sessionKnown && !demo ? (
        <div className="tile">
          <strong>{t(lang, "deleteTitle")}</strong>
          <p>{t(lang, "deleteHint")}</p>
          <label className="check">
            <input
              type="checkbox"
              checked={confirmDelete}
              onChange={(e) => setConfirmDelete(e.target.checked)}
            />
            {t(lang, "deleteConfirm")}
          </label>
          <button
            className="btn danger"
            type="button"
            disabled={!confirmDelete}
            onClick={() => void deleteAccount()}
          >
            {t(lang, "deleteAccount")}
          </button>
        </div>
      ) : null}
      <ExportData lang={lang} />
      <LegalLinks lang={lang} />
    </div>
  );
}
