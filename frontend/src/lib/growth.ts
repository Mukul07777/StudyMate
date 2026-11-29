/** Growth links that survive the sign-up detour: an invite code (/signup?ref=…) and a class to join (/join/CODE),
    kept on this device until the new account can use them. */
const REF = "studymate-ref";
const JOIN = "studymate-join";

export function rememberRef(code: string | null) {
  if (code && /^[a-z0-9]{3,12}$/i.test(code)) localStorage.setItem(REF, code.toLowerCase());
}
export const pendingRef = () => localStorage.getItem(REF) ?? undefined;
export const clearRef = () => localStorage.removeItem(REF);

export function rememberJoin(code: string) {
  if (/^[a-z0-9]{4,10}$/i.test(code)) localStorage.setItem(JOIN, code.toUpperCase());
}
export function takeJoin(): string | null {
  const code = localStorage.getItem(JOIN);
  localStorage.removeItem(JOIN);
  return code;
}

export const inviteLink = (code: string) => `${location.origin}/signup?ref=${code}`;
export const joinLink = (code: string) => `${location.origin}/join/${code}`;
/** Opens WhatsApp with the message ready to send (on a phone, the app; on a computer, WhatsApp Web). */
export const whatsapp = (text: string) => `https://wa.me/?text=${encodeURIComponent(text)}`;
