"use strict";

import { useState } from "react";
import { Activity, Eye, EyeOff, LockKeyhole, Radio } from "lucide-react";
import "./LoginPage.css";

export default function LoginPage({ onLogin }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      await onLogin(username.trim(), password);
      setPassword("");
    } catch {
      setError("Unable to sign in with those credentials.");
      setPassword("");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-screen">
      <div className="login-grid" aria-hidden="true" />
      <section className="login-shell" aria-labelledby="login-title">
        <div className="login-brand">
          <span className="login-brand-mark"><Activity size={21} strokeWidth={2.4} /></span>
          <span><strong>NetPulse</strong><small>NETWORK OPERATIONS</small></span>
        </div>
        <div className="login-rule"><span /><span /><span /></div>
        <div className="login-heading">
          <span className="login-kicker"><Radio size={13} /> SECURE ACCESS</span>
          <h1 id="login-title">Sign in</h1>
          <p>Access the network operations workspace.</p>
        </div>
        <form className="login-form" onSubmit={handleSubmit}>
          <label htmlFor="login-username">Username</label>
          <input
            id="login-username"
            name="username"
            autoComplete="username"
            required
            maxLength={128}
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            disabled={submitting}
          />
          <label htmlFor="login-password">Password</label>
          <div className="password-field">
            <LockKeyhole size={16} aria-hidden="true" />
            <input
              id="login-password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              required
              maxLength={1024}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={submitting}
            />
            <button
              className="password-toggle"
              type="button"
              onClick={() => setShowPassword((visible) => !visible)}
              aria-label={showPassword ? "Hide password" : "Show password"}
              title={showPassword ? "Hide password" : "Show password"}
              disabled={submitting}
            >
              {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
            </button>
          </div>
          {error && <p className="login-error" role="alert">{error}</p>}
          <button className="login-submit" type="submit" disabled={submitting || !username.trim() || !password}>
            {submitting ? "Signing in..." : "Continue"}
          </button>
        </form>
        <div className="login-footer"><span>NETPULSE ACCESS CONTROL</span><span>LOCAL SESSION</span></div>
      </section>
      <p className="login-caption">NETWORK VISIBILITY <span>·</span> CONTROLLED ACCESS</p>
    </main>
  );
}