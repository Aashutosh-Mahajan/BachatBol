/** Turning on one payment app. The server refuses every alert until it knows the person agreed. */
export async function turnOnApp(steps: {
  phoneAllowed: () => Promise<boolean>;
  askPhone: () => void;
  sameAccount: () => boolean;
  tellServer: () => Promise<void>;
  enable: () => void;
}): Promise<"ask_phone" | "changed" | "on"> {
  if (!(await steps.phoneAllowed())) {
    steps.askPhone();
    return "ask_phone";
  }
  if (!steps.sameAccount()) return "changed";
  await steps.tellServer();
  // The account can change while the request is on its way.
  if (!steps.sameAccount()) return "changed";
  steps.enable();
  return "on";
}
