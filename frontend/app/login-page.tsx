"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CircleAlert,
  Eye,
  EyeOff,
  LoaderCircle,
  LockKeyhole,
  Mail,
  MailCheck,
  UserRound,
} from "lucide-react";
import { connectLibrary } from "./api";
import "./login.css";

type LoginProps = {
  config?: Parameters<typeof connectLibrary>[0] | null;
  ready: boolean;
};

function exitLogin() {
  if (window.history.state?.fromWorkspace) window.history.back();
  else window.history.replaceState(null, "", "/");
}

export function LoginPage({ config, ready }: LoginProps) {
  const [create, setCreate] = useState(false);
  const [shown, setShown] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const title = confirmation
    ? "Check your email"
    : create
      ? "Create an account"
      : "Welcome back";
  const action = create ? "Create account" : "Sign in";

  useEffect(() => {
    const previous = document.title;
    document.title = (confirmation ? title : action) + " · Quillnivo";
    heading.current?.focus({ preventScroll: true });
    return () => {
      document.title = previous;
    };
  }, [action, title, confirmation]);

  useEffect(() => {
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape" && !working) exitLogin();
    }
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [working]);

  function changeMode(next: boolean) {
    setCreate(next);
    setShown(false);
    setError("");
    setConfirmation("");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!config || working) return;
    const data = new FormData(event.currentTarget);
    const email = String(data.get("email")).trim();
    const password = String(data.get("password"));
    setError("");
    setWorking(true);
    try {
      const auth = connectLibrary(config);
      const result = create
        ? await auth.signUp({
            email,
            password,
            options: { emailRedirectTo: window.location.origin + "/login" },
          })
        : await auth.signInWithPassword({ email, password });
      if (result.error) {
        setError(
          result.error.code === "invalid_credentials"
            ? "The email or password is incorrect. Try again."
            : result.error.message,
        );
      } else if (!result.data.session) {
        setConfirmation(email);
      }
      // The workspace's auth subscriber opens the library on a valid session.
    } catch {
      setError(
        "Unable to reach the sign-in service. Try again or continue as a guest.",
      );
    } finally {
      setWorking(false);
    }
  }

  return (
    <main className="accessPage">
      <div className="accessTop">
        <span className="brand">
          <span className="mark" />
          Quillnivo
        </span>
        <button disabled={working} onClick={exitLogin}>
          <ArrowLeft size={16} />
          Back to workspace
        </button>
      </div>
      <div className="accessLayout">
        <div className="libraryIntro">
          <div className="libraryArt" aria-hidden="true" />
          <h2>
            Pick up where
            <br />
            <span>you left off.</span>
          </h2>
          <p>
            Save the documents you choose and return to your chats, with every
            source in place.
          </p>
        </div>
        <div className="accessPanel">
          <div className="accessContent">
            {confirmation && <MailCheck className="mailCheck" size={38} />}
            <h1 ref={heading} tabIndex={-1}>
              {title}
            </h1>
            {!ready ? (
              <p role="status">Connecting to your library…</p>
            ) : !config ? (
              <p role="status">
                Sign-in is unavailable right now. You can still work with
                documents as a guest.
              </p>
            ) : confirmation ? (
              <>
                <p role="status">
                  Look for a confirmation link at{" "}
                  <strong>{confirmation}</strong>. Confirm your email, then come
                  back to this tab to sign in.
                </p>
                <button
                  className="accessPrimary"
                  onClick={() => changeMode(false)}
                >
                  Back to sign in
                  <ArrowRight size={18} />
                </button>
              </>
            ) : (
              <>
                <p>
                  {create
                    ? "Choose which documents and chats to keep."
                    : "Sign in to access your saved documents and chats."}
                </p>
                <form onSubmit={submit}>
                  <label htmlFor="account-email">Email address</label>
                  <div className="accessField">
                    <Mail size={18} />
                    <input
                      type="email"
                      id="account-email"
                      name="email"
                      placeholder="you@example.com"
                      autoComplete="username"
                      autoCapitalize="none"
                      spellCheck={false}
                      required
                      readOnly={working}
                    />
                  </div>
                  <label htmlFor="account-password">Password</label>
                  <div className="accessField">
                    <LockKeyhole size={18} />
                    <input
                      key={action}
                      type={shown ? "text" : "password"}
                      id="account-password"
                      name="password"
                      autoComplete={
                        create ? "new-password" : "current-password"
                      }
                      required
                      readOnly={working}
                      placeholder={
                        create ? "Choose a password" : "Enter your password"
                      }
                    />
                    <button
                      type="button"
                      aria-label={shown ? "Hide password" : "Show password"}
                      onClick={() => setShown(!shown)}
                    >
                      {shown ? <EyeOff size={18} /> : <Eye size={18} />}
                    </button>
                  </div>
                  {error && (
                    <div className="accessError" role="alert">
                      <CircleAlert size={16} />
                      {error}
                    </div>
                  )}
                  <button
                    className="accessPrimary"
                    type="submit"
                    disabled={working}
                  >
                    {working ? (
                      <>
                        <LoaderCircle className="spin" size={18} />
                        {create ? "Creating account…" : "Signing in…"}
                      </>
                    ) : (
                      <>
                        {action}
                        <ArrowRight size={18} />
                      </>
                    )}
                  </button>
                </form>
                <div className="accessSwitch">
                  {create ? "Already have an account?" : "New to Quillnivo?"}
                  <button
                    disabled={working}
                    onClick={() => changeMode(!create)}
                  >
                    {create ? "Sign in" : "Create account"}
                  </button>
                </div>
              </>
            )}
            <div className="accessDivider">or</div>
            <button
              className="guestAction"
              disabled={working}
              onClick={exitLogin}
            >
              <UserRound size={17} />
              Continue as guest
            </button>
            <small>Guest sessions expire after 1 hour of inactivity.</small>
          </div>
        </div>
      </div>
    </main>
  );
}
