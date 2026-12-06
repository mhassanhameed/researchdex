import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useState } from "react";
import { providersQuery } from "@/api/client";
import { DEMO } from "@/demo/demo";

/** Google's "G" mark, as published in its sign-in branding guidelines. */
function GoogleMark() {
  return (
    <svg aria-hidden viewBox="0 0 48 48" className="size-[18px] shrink-0">
      <path
        fill="#EA4335"
        d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"
      />
      <path
        fill="#4285F4"
        d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"
      />
      <path
        fill="#FBBC05"
        d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"
      />
      <path
        fill="#34A853"
        d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"
      />
    </svg>
  );
}

/**
 * "Continue with Google", per Google's branding guidelines (white button, grey outline, the
 * multicolour G, Roboto-like weight). Hidden unless the server offers Google, and in offline mode.
 */
export function GoogleButton({
  href,
  disabled = false,
  onBlocked,
}: {
  href: string;
  disabled?: boolean;
  onBlocked?: () => void;
}) {
  const providers = useQuery({ ...providersQuery, enabled: !DEMO });
  const [busy, setBusy] = useState(false);
  if (DEMO || !providers.data?.google) return null;
  return (
    <div className="grid gap-4">
      <a
        href={href}
        aria-disabled={busy || undefined}
        onClick={(event) => {
          if (disabled) {
            event.preventDefault();
            onBlocked?.();
            return;
          }
          setBusy(true);
        }}
        className={`inline-flex min-h-11 w-full items-center justify-center gap-3 rounded-md border border-[#747775] bg-white px-4 text-sm font-medium text-[#1f1f1f] transition-colors hover:bg-[#f8f9fa] active:bg-[#eef0f1] aria-disabled:cursor-not-allowed aria-disabled:opacity-60 ${disabled ? "opacity-70" : ""}`}
        data-testid="google-sign-in"
      >
        {busy ? <Loader2 aria-hidden className="size-[18px] animate-spin" /> : <GoogleMark />}
        {busy ? "Opening Google…" : "Continue with Google"}
      </a>
      <div className="flex items-center gap-3 text-xs text-muted" aria-hidden>
        <span className="h-px flex-1 bg-line" />
        or
        <span className="h-px flex-1 bg-line" />
      </div>
    </div>
  );
}

const GOOGLE_ERRORS: Record<string, string> = {
  state: "That sign-in took too long or was already used. Please try again.",
  denied: "Google sign-in was cancelled.",
  exchange: "We couldn't confirm your Google sign-in. Please try again.",
  token: "We couldn't confirm your Google sign-in. Please try again.",
  unverified: "Your Google address isn't verified by Google, so it can't be used to sign in.",
  no_account:
    "No account for this Google address yet. Ask for an invite, then sign up with Google.",
  invite: "That invite code isn't valid or has already been used.",
  unavailable: "Google sign-in isn't available right now.",
  link_admin: "This is an administrator account. Log in with your password.",
  link_conflict: "This account is already linked to a different Google account.",
};

/** The plain message for `?google_error=` on the login and register pages. */
export function googleErrorMessage(search: string): string | null {
  const reason = new URLSearchParams(search).get("google_error");
  if (!reason) return null;
  return GOOGLE_ERRORS[reason] ?? GOOGLE_ERRORS.token ?? null;
}
