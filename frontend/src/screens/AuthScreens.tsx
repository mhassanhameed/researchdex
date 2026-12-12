import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useState, type FormEvent, type ReactNode } from "react";
import {
  api,
  fieldError,
  formError,
  meQuery,
  MIN_PASSWORD_LENGTH,
  type AuthState,
} from "@/api/client";
import { ErrorNote } from "@/components/ErrorNote";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Logo } from "@/components/Logo";
import { GoogleButton, googleErrorMessage } from "@/components/GoogleButton";
import { googleStartUrl } from "@/api/client";
import { useDocumentTitle } from "@/lib/useDocumentTitle";
import { Aurora, TickRuler } from "@/components/ui/atmosphere";
import { ThemeButton } from "@/components/PublicShell";
import { PipelineArt } from "@/landing/PipelineArt";

function AuthFrame({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
  footer: ReactNode;
}) {
  useDocumentTitle(title);
  return (
    <main id="main" className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="relative grid content-center justify-items-center bg-[radial-gradient(60rem_30rem_at_50%_-10%,var(--color-a-50),transparent)] px-4 py-10">
        <div className="absolute top-4 right-4">
          <ThemeButton />
        </div>
        <div className="grid w-full max-w-sm gap-6">
          <Link
            to="/"
            className="inline-flex min-h-11 items-center justify-self-start"
            aria-label="ResearchDex home"
          >
            <Logo />
          </Link>
          <div className="grid gap-5 rounded-xl border border-line bg-surface p-6 shadow-sm">
            <div className="grid gap-1">
              <h1 className="font-display text-3xl text-ink">{title}</h1>
              <p className="text-sm text-muted">{subtitle}</p>
            </div>
            {children}
          </div>
          <p className="text-center text-sm text-muted">{footer}</p>
        </div>
      </div>
      <aside
        aria-hidden
        className="relative hidden overflow-hidden border-l border-line bg-raised lg:grid lg:content-center"
      >
        <Aurora quiet />
        <div className="absolute inset-0 bg-graticule [mask-image:radial-gradient(closest-side,black,transparent)]" />
        <div className="relative grid gap-8 px-12 xl:px-20">
          <TickRuler />
          <p className="max-w-md text-balance font-display text-[2.75rem] leading-[1.05] tracking-display text-ink">
            Every sentence, back to its page.
          </p>
          <div className="corners relative max-w-lg rounded-xl border border-line bg-surface/70 p-4 shadow-md backdrop-blur-sm">
            <PipelineArt />
          </div>
        </div>
      </aside>
    </main>
  );
}

function useAuthSuccess() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return async (state: AuthState) => {
    client.setQueryData(meQuery.queryKey, state);
    await navigate({ to: "/" });
  };
}

export function LoginScreen() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const onSuccess = useAuthSuccess();
  const login = useMutation({ mutationFn: () => api.login(email, password), onSuccess });

  const loginProblem = formError(login.error, ["email", "password"]);
  const googleError = googleErrorMessage(window.location.search);
  const nextPath = new URLSearchParams(window.location.search).get("next") ?? undefined;

  function submit(event: FormEvent) {
    event.preventDefault();
    login.mutate();
  }

  return (
    <AuthFrame
      title="Log in"
      subtitle="Turn a research paper into a reproduction you can check."
      footer={
        <>
          Have an invite?{" "}
          <Link
            to="/register"
            className="inline-flex min-h-11 items-center font-medium text-accent hover:underline"
          >
            Create an account
          </Link>
        </>
      }
    >
      {googleError ? <ErrorNote message={googleError} /> : null}
      <GoogleButton href={googleStartUrl("login", { next: nextPath })} />
      <form onSubmit={submit} className="grid gap-4">
        <Field
          label="Email"
          type="email"
          autoComplete="username"
          required
          value={email}
          error={fieldError(login.error, "email")}
          onChange={(e) => {
            setEmail(e.target.value);
            if (login.isError) login.reset();
          }}
        />
        <Field
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          error={fieldError(login.error, "password")}
          onChange={(e) => {
            setPassword(e.target.value);
            if (login.isError) login.reset();
          }}
        />
        {loginProblem ? <ErrorNote message={loginProblem} /> : null}
        <Button type="submit" size="lg" loading={login.isPending}>
          {login.isPending ? "Logging in…" : "Log in"}
        </Button>
      </form>
    </AuthFrame>
  );
}

export function RegisterScreen() {
  // A sign-up link from the Ops page carries the code after the `#` (`#invite=`), which a
  // browser never sends to a server, so the code is in no access log. Fill it in, then take
  // it out of the address bar so it is not left in the history or copied along with the URL.
  const [inviteCode, setInviteCode] = useState(() => {
    const url = new URL(window.location.href);
    const code = new URLSearchParams(url.hash.slice(1)).get("invite") ?? "";
    if (code) {
      url.hash = "";
      window.history.replaceState(window.history.state, "", url);
    }
    return /^[A-Za-z0-9_-]{8,64}$/.test(code) ? code : "";
  });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const onSuccess = useAuthSuccess();
  const register = useMutation({
    mutationFn: () => api.register(inviteCode, email, password),
    onSuccess,
  });

  const registerProblem = formError(register.error, ["invite_code", "email", "password"]);
  const googleError = googleErrorMessage(window.location.search);
  const [needInvite, setNeedInvite] = useState(false);

  function submit(event: FormEvent) {
    event.preventDefault();
    register.mutate();
  }

  return (
    <AuthFrame
      title="Create an account"
      subtitle="Accounts are by invitation while we're onboarding new teams."
      footer={
        <>
          Already registered?{" "}
          <Link
            to="/login"
            className="inline-flex min-h-11 items-center font-medium text-accent hover:underline"
          >
            Log in
          </Link>
        </>
      }
    >
      {googleError ? <ErrorNote message={googleError} /> : null}
      <form onSubmit={submit} className="grid gap-4">
        <Field
          label="Invite code"
          autoComplete="off"
          required
          value={inviteCode}
          error={fieldError(register.error, "invite_code")}
          onChange={(e) => {
            setInviteCode(e.target.value);
            if (register.isError) register.reset();
          }}
        />
        <GoogleButton
          href={googleStartUrl("register", { invite: inviteCode.trim() })}
          disabled={!inviteCode.trim()}
          onBlocked={() => setNeedInvite(true)}
        />
        {needInvite && !inviteCode.trim() ? (
          <ErrorNote message="Enter your invite code first, then continue with Google." />
        ) : null}
        <Field
          label="Email"
          type="email"
          autoComplete="username"
          required
          value={email}
          error={fieldError(register.error, "email")}
          onChange={(e) => {
            setEmail(e.target.value);
            if (register.isError) register.reset();
          }}
        />
        <Field
          label="Password"
          type="password"
          autoComplete="new-password"
          required
          hint={`At least ${MIN_PASSWORD_LENGTH} characters.`}
          value={password}
          error={fieldError(register.error, "password")}
          onChange={(e) => {
            setPassword(e.target.value);
            if (register.isError) register.reset();
          }}
        />
        {registerProblem ? <ErrorNote message={registerProblem} /> : null}
        <Button type="submit" size="lg" loading={register.isPending}>
          {register.isPending ? "Creating account…" : "Create account"}
        </Button>
      </form>
    </AuthFrame>
  );
}
