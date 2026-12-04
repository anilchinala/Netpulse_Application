"use strict";
import { useEffect, useRef, useState } from "react";
import { UserPlus, X } from "lucide-react";
import { createUser } from "./api.js";

export default function UserForm({ onClose, onCreated }) {
  const dialog = useRef(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [role, setRole] = useState("viewer");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    if (!username.trim()) {
      setError("Enter a username.");
      return;
    }
    if (password !== confirmation) {
      setError("Passwords do not match.");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      onCreated(await createUser({ username: username.trim(), password, role }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to create account.");
    } finally {
      setSubmitting(false);
    }
  }

  return <dialog ref={dialog} className="device-dialog" aria-labelledby="user-form-title" onCancel={(event) => {
    event.preventDefault();
    if (!submitting) onClose();
  }}>
    <div className="dialog-heading"><div><span className="dialog-eyebrow">ACCOUNT MANAGEMENT</span><h2 id="user-form-title">Create account</h2></div><button className="icon-button" type="button" title="Close" aria-label="Close" onClick={onClose} disabled={submitting}><X size={18} /></button></div>
    <form onSubmit={handleSubmit}>
      <div className="form-fields">
        <label>Username<input autoFocus required maxLength={128} autoComplete="off" value={username} onChange={(event) => setUsername(event.target.value)} /></label>
        <label>Account type<select value={role} onChange={(event) => setRole(event.target.value)}><option value="viewer">User (read-only)</option><option value="admin">Admin</option></select></label>
        <label>Password<input required type="password" minLength={12} maxLength={1024} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        <label>Confirm password<input required type="password" minLength={12} maxLength={1024} autoComplete="new-password" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} /></label>
      </div>
      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="form-actions"><button className="refresh-button" type="button" onClick={onClose} disabled={submitting}>Cancel</button><button className="primary-button" type="submit" disabled={submitting}><UserPlus size={16} />{submitting ? "Creating..." : "Create account"}</button></div>
    </form>
  </dialog>;
}