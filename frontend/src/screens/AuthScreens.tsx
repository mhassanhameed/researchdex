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

function AuthFrame({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto grid min-h-dvh max-w-sm content-center gap-6 px-4 py-10">
      <div>
        <p className="font-mono text-sm text-accent">ResearchDex</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight">{title}</h1>
      </div>
      {children}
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

  function submit(event: FormEvent) {
    event.preventDefault();
    login.mutate();
  }

  return (
    <AuthFrame title="Log in">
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
        <Button type="submit" disabled={login.isPending}>
          {login.isPending ? "Logging in…" : "Log in"}
        </Button>
      </form>
      <p className="text-sm text-muted">
        Have an invite?{" "}
        <Link to="/register" className="inline-block py-3 text-accent underline">
          Create an account
        </Link>
      </p>
    </AuthFrame>
  );
}

export function RegisterScreen() {
  const [inviteCode, setInviteCode] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const onSuccess = useAuthSuccess();
  const register = useMutation({
    mutationFn: () => api.register(inviteCode, email, password),
    onSuccess,
  });

  const registerProblem = formError(register.error, ["invite_code", "email", "password"]);

  function submit(event: FormEvent) {
    event.preventDefault();
    register.mutate();
  }

  return (
    <AuthFrame title="Create an account">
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
        <Button type="submit" disabled={register.isPending}>
          {register.isPending ? "Creating account…" : "Create account"}
        </Button>
      </form>
      <p className="text-sm text-muted">
        Already registered?{" "}
        <Link to="/login" className="inline-block py-3 text-accent underline">
          Log in
        </Link>
      </p>
    </AuthFrame>
  );
}
