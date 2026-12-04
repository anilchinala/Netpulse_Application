"use strict";
import { useEffect, useRef, useState } from "react";
import { Plus, X } from "lucide-react";
import { createDevice } from "./api.js";

// Validate a device IPv4 address before it is sent to the backend.
function isValidIPv4(address) {
  const parts = address.split(".");
  return parts.length === 4 && parts.every((part) => /^(0|[1-9]\d{0,2})$/.test(part) && Number(part) <= 255);
}

// Return the required device-ID prefix for the selected device type.
function getDeviceIdPrefix(deviceType) {
  if (deviceType === "router") return "RT";
  if (deviceType === "switch") return "SW";
  return "SRV";
}

// Validate prefix and exactly three trailing digits, for example RT_001.
function isValidDeviceId(deviceId, deviceType) {
  const prefix = getDeviceIdPrefix(deviceType);
  return new RegExp(`^${prefix}_\\d{3}$`, "i").test(deviceId);
}
// Dialog component for collecting and submitting a new network device.
export default function DeviceForm({ onClose, onCreated }) {
  const dialog = useRef(null);
  const [deviceId, setDeviceId] = useState("");
  const [name, setName] = useState("");
  const [deviceType, setDeviceType] = useState("router");
  const [ipAddress, setIpAddress] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  // Validate form fields, call the API, and report success or failure.
  async function handleSubmit(event) {
    event.preventDefault();
    const device = { device_id: deviceId.trim(), name: name.trim(), device_type: deviceType, ip_address: ipAddress.trim() };
    if (!device.device_id || !device.name) {
      setError("Device ID and name are required.");
      return;
    }
    if (!isValidDeviceId(device.device_id, device.device_type)) {
      setError(`Device ID must use ${getDeviceIdPrefix(device.device_type)}_001 format.`);
      return;
    }
    if (!isValidIPv4(device.ip_address)) {
      setError("Enter a valid IPv4 address, such as 192.168.80.10.");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      onCreated(await createDevice(device));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to connect to the server.");
    } finally {
      setSubmitting(false);
    }
  }
  return <dialog ref={dialog} className="device-dialog" aria-labelledby="form-title" onCancel={(event) => {
    event.preventDefault();
    if (!submitting) onClose();
  }}>
      <div className="dialog-heading"><div><span className="dialog-eyebrow">DEVICE MANAGEMENT</span><h2 id="form-title">Add device</h2></div><button className="icon-button" type="button" title="Close" aria-label="Close" onClick={onClose} disabled={submitting}><X size={18} /></button></div>
      <form onSubmit={handleSubmit}>
        <div className="form-fields">
          <label>Device ID<input autoFocus required value={deviceId} onChange={(event) => setDeviceId(event.target.value.toUpperCase())} placeholder={`e.g. ${getDeviceIdPrefix(deviceType)}_001`} /></label>
          <label>Device name<input required value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Chennai-Edge-Router" /></label>
          <label>Device type<select value={deviceType} onChange={(event) => setDeviceType(event.target.value)}><option value="router">Router</option><option value="switch">Switch</option><option value="server">Server</option></select></label>
          <label>IP address<input required inputMode="decimal" value={ipAddress} onChange={(event) => setIpAddress(event.target.value)} placeholder="e.g. 192.168.80.10" /></label>
        </div>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions"><button className="refresh-button" type="button" onClick={onClose} disabled={submitting}>Cancel</button><button className="primary-button" type="submit" disabled={submitting}><Plus size={16} />{submitting ? "Adding..." : "Add device"}</button></div>
      </form>
    </dialog>;
}
