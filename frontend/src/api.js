"use strict";

let accessToken = null;
let unauthorizedHandler = null;

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function setAccessToken(token) {
  accessToken = token;
}

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

async function errorMessage(response) {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      return body.detail
        .map((item) => `${item.loc?.at(-1) ?? "Field"}: ${item.msg ?? "Invalid value"}`)
        .join("; ");
    }
  } catch {
    return `Request failed (${response.status})`;
  }
  return `Request failed (${response.status})`;
}

async function request(path, options = {}, { authenticate = true } = {}) {
  const headers = new Headers(options.headers);
  const requestToken = authenticate ? accessToken : null;
  if (requestToken) headers.set("Authorization", `Bearer ${requestToken}`);
  let response;
  try {
    response = await fetch(`/api${path}`, { ...options, headers });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("Unable to connect to the server. Check your connection and try again.", 0);
  }
  if (!response.ok) {
    const error = new ApiError(await errorMessage(response), response.status);
    if (requestToken && accessToken === requestToken && response.status === 401) unauthorizedHandler?.();
    throw error;
  }
  return response.status === 204 ? null : response.json();
}

export function login(credentials) {
  return request("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(credentials),
  }, { authenticate: false });
}

export function getCurrentUser() {
  return request("/auth/me");
}

export function createUser(user) {
  return request("/auth/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(user),
  });
}

export async function listDevices(signal, filters = {}) {
  const query = new URLSearchParams();
  if (filters.search) query.set("search", filters.search);
  if (filters.status) query.set("status", filters.status);
  if (filters.device_type) query.set("device_type", filters.device_type);
  const suffix = query.toString();
  const data = await request(`/devices${suffix ? `?${suffix}` : ""}`, { signal });
  if (!Array.isArray(data)) throw new ApiError("Invalid inventory response", 500);
  return data;
}

export function createDevice(device) {
  return request("/devices", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(device),
  });
}

export function updateDeviceStatus(deviceId, status) {
  return request(`/devices/${encodeURIComponent(deviceId)}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
}