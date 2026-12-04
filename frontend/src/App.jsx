"use strict";
import { useEffect, useState } from "react";
import { Activity, ArrowDownRight, ArrowUpRight, Boxes, CheckCircle2, CircleAlert, Database, LogOut, Network, Plus, Power, Radio, RefreshCw, Router, Search, Server, UserPlus, WifiOff, X } from "lucide-react";
import { listDevices, updateDeviceStatus } from "./api.js";
import { useAuth } from "./useAuth.js";
import DeviceForm from "./DeviceForm.jsx";
import UserForm from "./UserForm.jsx";
import LoginPage from "./LoginPage.jsx";
import "./App.css";

// Select the matching Lucide icon for a router, switch, or server.
function DeviceIcon({ type }) {
  if (type === "router") return <Router size={17} />;
  if (type === "switch") return <Network size={17} />;
  return <Server size={17} />;
}
// Dashboard component that loads, filters, summarizes, and displays devices.
function Dashboard({ user, onLogout }) {
  const [devices, setDevices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refresh, setRefresh] = useState(0);
  const [updatedAt, setUpdatedAt] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [showUserForm, setShowUserForm] = useState(false);
  const [success, setSuccess] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [updatingDevice, setUpdatingDevice] = useState(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [filteredDevices, setFilteredDevices] = useState([]);
  const [filterLoading, setFilterLoading] = useState(false);
  const [filterError, setFilterError] = useState(null);
  const [filterRetry, setFilterRetry] = useState(0);
  const hasFilters = Boolean(search.trim() || statusFilter || typeFilter);
  useEffect(() => {
    const controller = new AbortController();
    // Load the inventory and update connection or loading state.
    async function loadDevices() {
      try {
        const data = await listDevices(controller.signal);
        setDevices(data);
        setUpdatedAt(new Date());
        setError(null);
      } catch (reason) {
        if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : "Unable to load devices");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void loadDevices();
    return () => controller.abort();
  }, [refresh]);
  useEffect(() => {
    if (!hasFilters) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const results = await listDevices(controller.signal, {
          search: search.trim() || undefined,
          status: statusFilter || undefined,
          device_type: typeFilter || undefined
        });
        setFilteredDevices(results);
        setFilterError(null);
      } catch (reason) {
        if (!controller.signal.aborted) {
          setFilterError(reason instanceof Error ? reason.message : "Unable to load devices");
        }
      } finally {
        if (!controller.signal.aborted) setFilterLoading(false);
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [hasFilters, search, statusFilter, typeFilter, refresh, filterRetry]);
  // Trigger a fresh inventory request and preserve filter loading state.
  function refreshInventory() {
    setLoading(true);
    if (hasFilters) setFilterLoading(true);
    setRefresh((current) => current + 1);
  }
  // Clear stale filter errors and show that filter results are loading.
  function prepareFilter() {
    setFilterError(null);
    setFilterLoading(true);
  }
  // Reset search and dropdown filters to their unfiltered state.
  function clearFilters() {
    setSearch("");
    setStatusFilter("");
    setTypeFilter("");
    setFilterError(null);
    setFilterLoading(false);
  }
  async function toggleDeviceStatus(device) {
    const nextStatus = device.status === "online" ? "offline" : "online";
    setActionError(null);
    setUpdatingDevice(device.device_id);
    try {
      await updateDeviceStatus(device.device_id, nextStatus);
      setSuccess(`${device.name} set to ${nextStatus}.`);
      refreshInventory();
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "Unable to update device status.");
    } finally {
      setUpdatingDevice(null);
    }
  }
  const onlineCount = devices.filter((device) => device.status === "online").length;
  const offlineCount = devices.filter((device) => device.status === "offline").length;
  const hasData = updatedAt !== null;
  const visibleDevices = hasFilters ? filteredDevices : devices;
  return <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark"><Activity size={21} strokeWidth={2.4} /></div><div><strong>NetPulse</strong><span>NETWORK OPERATIONS</span></div></div>
        <div className="nav-label">WORKSPACE</div>
        <div className="nav-active"><Boxes size={17} /><span>Overview</span><span className="nav-indicator" /></div>
        <div className="sidebar-bottom"><span className="sidebar-status" /> Network inventory <span className="sidebar-version">01</span></div>
      </aside>

      <main className="main-content">
        <div className="topbar"><span>WORKSPACE <span className="breadcrumb-separator">/</span> <strong>OVERVIEW</strong></span><div className="topbar-session"><span className="topbar-right"><span className={error ? "connection-dot disconnected" : "connection-dot"} />{error ? "Connection unavailable" : loading && !hasData ? "Connecting" : "Connected"}</span><span className="session-user"><strong>{user.username}</strong><span>{user.role === "viewer" ? "user" : user.role}</span></span><button className="logout-button" type="button" onClick={onLogout} title="Sign out" aria-label="Sign out"><LogOut size={15} /></button></div></div>
        <div className="content">
            <div className="heading-row"><div><div className="eyebrow"><span /> NETWORK MONITORING</div><h1>NetPulse</h1><p className="heading-subtitle">Network overview</p></div><div className="heading-actions"><button className="refresh-button" type="button" onClick={refreshInventory} disabled={loading} title="Refresh inventory"><RefreshCw size={15} className={loading ? "spinning" : ""} /><span>Refresh</span></button>{user.username === "cult_12" && user.role === "admin" && <button className="refresh-button" type="button" onClick={() => setShowUserForm(true)}><UserPlus size={16} />Create account</button>}{user.role === "admin" && <button className="primary-button" type="button" onClick={() => {
    setSuccess(null);
    setShowForm(true);
          }}><Plus size={16} />Add device</button>}</div></div>

          {success && <div className="notice success-notice" role="status"><CheckCircle2 size={18} /><strong>{success}</strong><button type="button" onClick={() => setSuccess(null)}>Dismiss</button></div>}
          {actionError && <div className="notice error-notice" role="alert"><CircleAlert size={18} /><div><strong>Unable to update device</strong><span>{actionError}</span></div><button type="button" onClick={() => setActionError(null)}>Dismiss</button></div>}

          <div className="section-heading"><div><span className="section-number">01</span><h2>Fleet summary</h2></div><span className="section-caption">DEVICE STATUS</span></div>
          <div className="stats-grid" aria-label="Device summary">
            <article className="stat-card total"><div className="stat-top"><span>Total devices</span><span className="stat-icon"><Database size={17} /></span></div><div className="stat-value">{hasData ? devices.length : "\u2014"}</div><div className="stat-footer"><span className="footer-dot neutral" /> Registered inventory</div></article>
            <article className="stat-card online"><div className="stat-top"><span>Online devices</span><span className="stat-icon"><ArrowUpRight size={18} /></span></div><div className="stat-value">{hasData ? onlineCount : "\u2014"}</div><div className="stat-footer"><span className="footer-dot green" /> Operational</div></article>
            <article className="stat-card offline"><div className="stat-top"><span>Offline devices</span><span className="stat-icon"><ArrowDownRight size={18} /></span></div><div className="stat-value">{hasData ? offlineCount : "\u2014"}</div><div className="stat-footer"><span className="footer-dot orange" /> Needs attention</div></article>
          </div>

          <div className="section-heading inventory-heading"><div><span className="section-number">02</span><h2>Device inventory</h2><span className="count-badge">{hasData && !(hasFilters && filterLoading) ? visibleDevices.length : "\u2014"}</span></div><span className="section-caption">{updatedAt ? `UPDATED ${updatedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "INVENTORY"}</span></div>
          <div className="inventory-filters">
            <label className="search-control"><span className="visually-hidden">Search devices</span><Search size={16} /><input type="search" placeholder="Search devices" value={search} onChange={(event) => {
    prepareFilter();
    setSearch(event.target.value);
  }} /></label>
            <label className="filter-control"><span>Status</span><select value={statusFilter} onChange={(event) => {
    prepareFilter();
    setStatusFilter(event.target.value);
  }}><option value="">All</option><option value="online">Online</option><option value="offline">Offline</option></select></label>
            <label className="filter-control"><span>Device type</span><select value={typeFilter} onChange={(event) => {
    prepareFilter();
    setTypeFilter(event.target.value);
  }}><option value="">All</option><option value="router">Router</option><option value="switch">Switch</option><option value="server">Server</option></select></label>
            <button type="button" className="clear-filters" onClick={clearFilters} disabled={!hasFilters}><X size={14} />Clear filters</button>
          </div>
          {error && <div className="notice error-notice" role="alert"><CircleAlert size={18} /><div><strong>Unable to load inventory</strong><span>{error}</span></div><button type="button" onClick={refreshInventory}>Try again</button></div>}
          {hasFilters && filterError && <div className="notice error-notice" role="alert"><CircleAlert size={18} /><div><strong>Unable to load filtered devices</strong><span>{filterError}</span></div><button type="button" onClick={() => {
    prepareFilter();
    setFilterRetry((current) => current + 1);
  }}>Try again</button></div>}
          {loading && !hasData || hasFilters && filterLoading ? <div className="empty-state" role="status"><RefreshCw className="spinning" size={22} /><strong>Loading devices</strong></div> : hasFilters && filterError ? null : !error && visibleDevices.length === 0 ? <div className="empty-state"><WifiOff size={23} /><strong>{hasFilters ? "No devices match your filters" : "No devices found"}</strong></div> : hasData && <div className="table-wrap" aria-busy={loading}><table><thead><tr><th>DEVICE</th><th>DEVICE ID</th><th>TYPE</th><th>IP ADDRESS</th><th>STATUS</th>{user.role === "admin" && <th>CONTROL</th>}</tr></thead><tbody>{visibleDevices.map((device) => <tr key={device.device_id}><td><div className="device-name"><span className={`device-icon ${device.device_type}`}><DeviceIcon type={device.device_type} /></span><span>{device.name}</span></div></td><td className="mono device-id">{device.device_id}</td><td><span className="type-label">{device.device_type}</span></td><td className="mono">{device.ip_address}</td><td><span className={`status-badge ${device.status}`}><span />{device.status}</span></td>{user.role === "admin" && <td><button className="status-action" type="button" onClick={() => toggleDeviceStatus(device)} disabled={updatingDevice === device.device_id} title={`Set ${device.status === "online" ? "offline" : "online"}`} aria-label={`Set ${device.device_id} ${device.status === "online" ? "offline" : "online"}`}>{updatingDevice === device.device_id ? <RefreshCw size={15} className="spinning" /> : <Power size={15} />}</button></td>}</tr>)}</tbody></table></div>}
          <div className="inventory-footer"><span><Radio size={13} /> NETPULSE INVENTORY</span><span>{hasData && !(hasFilters && filterLoading) && !(hasFilters && filterError) ? `${visibleDevices.length} ${visibleDevices.length === 1 ? "DEVICE" : "DEVICES"}` : "AWAITING DATA"}</span></div>
        </div>
      </main>
      {showForm && <DeviceForm onClose={() => setShowForm(false)} onCreated={(device) => {
    setShowForm(false);
    setSuccess(`${device.name} added successfully.`);
    refreshInventory();
  }} />}
      {showUserForm && <UserForm onClose={() => setShowUserForm(false)} onCreated={(account) => {
    setShowUserForm(false);
    setSuccess(`Account ${account.username} created successfully.`);
  }} />}
    </div>;
}

function App() {
  const { user, login, logout } = useAuth();
  if (!user) return <LoginPage onLogin={login} />;
  return <Dashboard key={user.id} user={user} onLogout={logout} />;
}

export default App;
