import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../hooks/useAuth";
import { useNavigate } from "react-router-dom";
import { RefreshCw, Clock, Activity, ChevronDown, ChevronUp } from "lucide-react";
import api from "../api";

// Telemetry
function TelemetrySection() {
  const qc = useQueryClient();
  const [showMore, setShowMore] = useState(false);
  const [showPacket, setShowPacket] = useState(false);

  const { data: telemetry, isLoading } = useQuery({
    queryKey: ["telemetry-status"],
    queryFn: () => api.get("/admin/telemetry").then((r) => r.data),
  });

  const enable = useMutation({
    mutationFn: () => api.post("/admin/telemetry/enable"),
    onSuccess: () => qc.invalidateQueries(["telemetry-status"]),
  });

  const disable = useMutation({
    mutationFn: () => api.post("/admin/telemetry/disable"),
    onSuccess: () => qc.invalidateQueries(["telemetry-status"]),
  });

  const isPending = enable.isPending || disable.isPending;

  const lastPacket = (() => {
    if (!telemetry?.last_packet) return null;
    try { return JSON.parse(telemetry.last_packet); }
    catch { return null; }
  })();

  const formatDate = (iso) => (iso ? new Date(iso).toLocaleString() : null);
  const lastSentLabel = formatDate(telemetry?.last_sent);

  if (isLoading) {
    return (
      <div className="settings-card">
        <div className="section-label">Anonymous Usage Telemetry</div>
        <div className="loading">Loading</div>
      </div>
    );
  }

  if (telemetry?.suppressed) {
    return (
      <div className="settings-card">
        <div className="section-label">Anonymous Usage Telemetry</div>
        <div className="telemetry-notel-banner">
          <Activity size={15} className="telemetry-notel-icon" />
          <span>
            Telemetry is disabled via{" "}
            <code className="code-inline">NOTEL=true</code>. No data is
            collected and no scheduler is running. Remove{" "}
            <code className="code-inline">NOTEL</code> from your{" "}
            <code className="code-inline">.env</code> to re-enable this setting.
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="settings-card">
      <div className="section-label">Anonymous Usage Telemetry</div>

      <div className="telemetry-toggle-row">
        <div className="toggle-wrap">
          <label className={`toggle-label${isPending ? ' toggle-label-disabled' : ''}`}>
            <input
              type="checkbox"
              checked={!!telemetry?.enabled}
              onChange={() => telemetry?.enabled ? disable.mutate() : enable.mutate()}
              disabled={isPending}
              className="toggle-input"
            />
            <span
              className="toggle-track"
              style={{ background: telemetry?.enabled ? "var(--accent)" : "var(--surface2)" }}
            />
            <span
              className="toggle-thumb"
              style={{ left: telemetry?.enabled ? "17px" : "3px" }}
            />
          </label>
        </div>

        <div style={{ flex: 1 }}>
          <div className="telemetry-toggle-title">
            {telemetry?.enabled
              ? "Sharing anonymous usage data"
              : "Help improve OpenMTG by sharing anonymous usage data"}
          </div>
          <div className="telemetry-toggle-desc">
            {telemetry?.enabled ? (
              <>
                A daily heartbeat is being sent to the OpenMTG development team.
                Your anonymous ID is{" "}
                <code className="telemetry-id-code">{telemetry.id}</code>
                . Opting out will permanently delete this ID.
              </>
            ) : (
              "If enabled, a random ID is generated and a small daily heartbeat is sent. No personal data is collected. Disabled by default."
            )}
          </div>
        </div>
      </div>

      {/* Last sent packet viewer */}
      {telemetry?.enabled && (
        <div style={{ marginBottom: "0.6rem" }}>
          <button
            className="btn btn-ghost btn-compact"
            onClick={() => setShowPacket((v) => !v)}
          >
            {showPacket ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
            {showPacket ? "Hide last sent data" : "View last sent data"}
          </button>

          {showPacket && (
            <div className="telemetry-packet-panel">
              <div className="telemetry-packet-header">
                <span className="telemetry-packet-meta">
                  <Clock size={11} />
                  Last sent: {lastSentLabel ?? "-"}
                </span>
                <span className="telemetry-packet-badge">JSON</span>
              </div>
              <pre className="telemetry-packet-pre">
                {lastPacket ? JSON.stringify(lastPacket, null, 2) : "No packet sent yet."}
              </pre>
              <div className="telemetry-packet-footer">
                This is the complete payload sent to the OpenMTG development team.
                Timestamps are rounded to the nearest minute.
              </div>
            </div>
          )}
        </div>
      )}

      <button
        className="btn btn-ghost btn-compact"
        onClick={() => setShowMore((v) => !v)}
      >
        {showMore ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
        {showMore ? "Show less" : "Read more"}
      </button>

      {showMore && (
        <div className="telemetry-more-panel">
          <p style={{ margin: "0 0 0.7rem" }}>
            OpenMTG does not have access to reliable usage metrics through GitHub or
            the Scryfall API. To better understand how many people actively use the
            tool, this optional feature sends a minimal daily usage signal to the
            OpenMTG development team.
          </p>
          <p style={{ margin: "0 0 0.7rem" }}>
            If enabled, a random ID is generated and stored locally in your database.
            Once per day, a small heartbeat request is sent. This allows the
            development team to estimate active user counts over time.
          </p>
          <p style={{ margin: "0 0 0.7rem" }}>
            <strong style={{ color: "var(--text)" }}>Data collected:</strong> an
            anonymous unique ID and a UTC timestamp rounded to the nearest minute.
            This ID is rotated every 60 days to limit long-term linkability, only
            created after opting in, and permanently deleted if you opt out.
          </p>
          <p style={{ margin: "0 0 0.7rem" }}>
            <strong style={{ color: "var(--text)" }}>Retention:</strong> logs are
            kept for 60 days, then aggregated into raw statistics with no IDs
            attached. Individual heartbeat records are never shared, sold, or
            transferred to any third party.
          </p>
          <p style={{ margin: "0 0 0.7rem" }}>
            To suppress all telemetry prompts and options permanently, add the
            following to your <code className="code-inline">.env</code> file:
          </p>
          <pre className="telemetry-more-pre">NOTEL=true</pre>
          <p style={{ margin: 0 }}>
            OpenMTG respects your privacy. Participation is completely optional and
            no personally identifiable information is ever collected. Anonymous data
            is used purely for development and is never shared, sold, traded, or
            transferred to any third party.
          </p>
        </div>
      )}
    </div>
  );
}

// Main Settings
export default function Settings() {
  useEffect(() => {
    document.title = "Settings - OpenMTG";
  }, []);

  const { user } = useAuth();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const { data: currentSettings, isLoading: loadingSettings } = useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get("/admin/settings").then((r) => r.data),
    enabled: !!user?.is_admin,
  });

  const [pollFast, setPollFast] = useState(false);

  const { data: status, isLoading: loadingStatus } = useQuery({
    queryKey: ["refresh-status"],
    queryFn: () =>
      api.get("/admin/settings/refresh-status").then((r) => r.data),
    enabled: !!user?.is_admin,
    refetchInterval: pollFast ? 500 : 30000,
  });

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (pollFast && status?.stale_cards === 0) setPollFast(false);
  }, [status?.stale_cards, pollFast]);

  const [form, setForm] = useState({
    price_refresh_hours: 72, showroom_enabled: true, card_search_enabled: true, trades_enabled: true,
    home_assistant_integration_enabled: false, home_assistant_max_credentials_per_user: 3,
    locations_enabled: false,
  });
  const [refreshing, setRefreshing] = useState(false);
  const [refreshMsg, setRefreshMsg] = useState("");

  useEffect(() => {
    if (currentSettings) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setForm({
        price_refresh_hours: parseInt(currentSettings.price_refresh_hours),
        scryfall_rps: parseInt(currentSettings.scryfall_rps),
        showroom_enabled: currentSettings.showroom_enabled !== 'false',
        card_search_enabled: currentSettings.card_search_enabled !== 'false',
        trades_enabled: currentSettings.trades_enabled !== 'false',
        home_assistant_integration_enabled: currentSettings.home_assistant_integration_enabled === 'true',
        home_assistant_max_credentials_per_user: parseInt(currentSettings.home_assistant_max_credentials_per_user) || 3,
        locations_enabled: currentSettings.locations_enabled === 'true',
      });
    }
  }, [currentSettings]);

  const save = useMutation({
    mutationFn: (payload) => api.patch("/admin/settings", payload),
    onSuccess: () => qc.invalidateQueries(["settings"]),
  });

  const triggerRefresh = async () => {
    setRefreshing(true);
    setRefreshMsg("");
    try {
      const res = await api.post("/admin/settings/refresh-now");
      setRefreshMsg(res.data.message);
      setPollFast(true);
    } catch (err) {
      setRefreshMsg(err.response?.data?.detail || "Failed to start refresh");
    } finally {
      setRefreshing(false);
    }
  };

  const hoursToHuman = (h) => {
    if (h < 24) return `${h} hour${h !== 1 ? "s" : ""}`;
    const days = Math.floor(h / 24);
    const rem = h % 24;
    return rem > 0 ? `${days}d ${rem}h` : `${days} day${days !== 1 ? "s" : ""}`;
  };

  const formatDate = (iso) => (iso ? new Date(iso).toLocaleString() : "-");

  const stalePct = status
    ? Math.round((status.stale_cards / (status.total_cards || 1)) * 100)
    : 0;

  const freshnessClass =
    stalePct > 50 ? "danger" : stalePct > 20 ? "gold" : "success";

  if (user && !user.is_admin) {
    navigate("/");
    return null;
  }

  return (
    <div className="settings-page">
      <div className="page-header">
        <h1>Settings</h1>
      </div>

      {/* Card Price Cache */}
      <div className="settings-card">
        <div className="section-label">
          Card Price Cache
          {pollFast && (
            <span className="updating-badge">
              <RefreshCw size={11} className="spin" /> Updating
            </span>
          )}
        </div>

        {loadingStatus ? (
          <div className="loading">Loading</div>
        ) : (
          status && (
            <>
              <div className="stat-grid">
                <div className="stat-item">
                  <div className="stat-value">{status.total_cards}</div>
                  <div className="stat-label">Cached Cards</div>
                </div>
                <div className="stat-item">
                  <div
                    className="stat-value"
                    style={{ color: status.fresh_cards > 0 ? "var(--success)" : "var(--text-muted)" }}
                  >
                    {status.fresh_cards}
                  </div>
                  <div className="stat-label">Fresh</div>
                </div>
                <div className="stat-item">
                  <div
                    className="stat-value"
                    style={{ color: status.stale_cards > 0 ? "var(--gold)" : "var(--text-muted)" }}
                  >
                    {status.stale_cards}
                  </div>
                  <div className="stat-label">Stale</div>
                </div>
              </div>

              {status.total_cards > 0 && (
                <div className="freshness-wrap">
                  <div className="freshness-info">
                    <span>Cache freshness</span>
                    <span>{100 - stalePct}% fresh</span>
                  </div>
                  <div className="freshness-track">
                    <div
                      className={`freshness-bar freshness-bar--${freshnessClass}`}
                      style={{ '--bar-w': `${100 - stalePct}%` }}
                    />
                  </div>
                </div>
              )}

              <div className="meta-grid">
                <div>Oldest: <span>{formatDate(status.oldest_fetch)}</span></div>
                <div>Newest: <span>{formatDate(status.newest_fetch)}</span></div>
              </div>

              {refreshMsg && <div className="info-banner">{refreshMsg}</div>}

              <button
                className="btn btn-ghost"
                onClick={triggerRefresh}
                disabled={refreshing || status.total_cards === 0}
              >
                <RefreshCw size={16} className={refreshing ? "spin" : ""} />
                {refreshing ? "Starting Refresh" : "Refresh Prices Now"}
              </button>
            </>
          )
        )}
      </div>

      {/* Price Refresh Settings */}
      <div className="settings-card">
        <div className="section-label">Price Refresh Settings</div>

        {loadingSettings ? (
          <div className="loading">Loading</div>
        ) : (
          <>
            <div className="form-group">
              <label className="label-icon">Auto-refresh Interval</label>
              <div className="range-row">
                <input
                  type="range"
                  min={1}
                  max={168}
                  step={1}
                  value={form.price_refresh_hours}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, price_refresh_hours: parseInt(e.target.value) }))
                  }
                  onMouseUp={() => save.mutate({ price_refresh_hours: form.price_refresh_hours })}
                  onTouchEnd={() => save.mutate({ price_refresh_hours: form.price_refresh_hours })}
                />
                <div className="range-value">{hoursToHuman(form.price_refresh_hours)}</div>
              </div>
              <div className="range-labels">
                <span>1 hour</span>
                <span>Default: 3 days</span>
                <span>7 days</span>
              </div>
              <div className="field-hint">
                Prices older than {hoursToHuman(form.price_refresh_hours)} will be automatically
                refreshed. The scheduler checks every 30 minutes.
              </div>
            </div>

            <div className="info-banner" style={{ marginTop: "0.5rem" }}>
              Scryfall API requests are hardcoded to 2 req/s per their published rate limits.
              All requests share a single priority queue, interactive searches are served before
              background price refreshes.
            </div>
          </>
        )}
      </div>

      {/* Feature Toggles */}
      <div className="settings-card">
        <div className="section-label">Feature Toggles</div>
        {loadingSettings ? (
          <div className="loading">Loading</div>
        ) : (
          <>
            <div className="telemetry-toggle-row">
              <div className="toggle-wrap">
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    checked={!!form.showroom_enabled}
                    onChange={() => {
                      const next = !form.showroom_enabled;
                      setForm(f => ({ ...f, showroom_enabled: next }));
                      save.mutate({ showroom_enabled: next });
                    }}
                    className="toggle-input"
                  />
                  <span
                    className="toggle-track"
                    style={{ background: form.showroom_enabled ? 'var(--accent)' : 'var(--surface2)' }}
                  />
                  <span
                    className="toggle-thumb"
                    style={{ left: form.showroom_enabled ? '17px' : '3px' }}
                  />
                </label>
              </div>
              <div style={{ flex: 1 }}>
                <div className="telemetry-toggle-title">
                  {form.showroom_enabled ? 'Showroom is enabled' : 'Showroom is disabled'}
                </div>
                <div className="telemetry-toggle-desc">
                  When disabled, the Showroom nav link, display page, and per-card and per-deck visibility toggles are hidden for all users.
                </div>
              </div>
            </div>

            <div className="telemetry-toggle-row" style={{ marginTop: '0.75rem' }}>
              <div className="toggle-wrap">
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    checked={!!form.card_search_enabled}
                    onChange={() => {
                      const next = !form.card_search_enabled;
                      setForm(f => ({ ...f, card_search_enabled: next }));
                      save.mutate({ card_search_enabled: next });
                    }}
                    className="toggle-input"
                  />
                  <span
                    className="toggle-track"
                    style={{ background: form.card_search_enabled ? 'var(--accent)' : 'var(--surface2)' }}
                  />
                  <span
                    className="toggle-thumb"
                    style={{ left: form.card_search_enabled ? '17px' : '3px' }}
                  />
                </label>
              </div>
              <div style={{ flex: 1 }}>
                <div className="telemetry-toggle-title">
                  {form.card_search_enabled ? 'Card Search is enabled' : 'Card Search is disabled'}
                </div>
                <div className="telemetry-toggle-desc">
                  When disabled, the Card Search nav link and page are hidden for all users.
                </div>
              </div>
            </div>

            <div className="telemetry-toggle-row" style={{ marginTop: '0.75rem' }}>
              <div className="toggle-wrap">
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    checked={!!form.trades_enabled}
                    onChange={() => {
                      const next = !form.trades_enabled;
                      setForm(f => ({ ...f, trades_enabled: next }));
                      save.mutate({ trades_enabled: next });
                    }}
                    className="toggle-input"
                  />
                  <span
                    className="toggle-track"
                    style={{ background: form.trades_enabled ? 'var(--accent)' : 'var(--surface2)' }}
                  />
                  <span
                    className="toggle-thumb"
                    style={{ left: form.trades_enabled ? '17px' : '3px' }}
                  />
                </label>
              </div>
              <div style={{ flex: 1 }}>
                <div className="telemetry-toggle-title">
                  {form.trades_enabled ? 'Trades are enabled' : 'Trades are disabled'}
                </div>
                <div className="telemetry-toggle-desc">
                  When disabled, the Trades nav link and pages are hidden for all users.
                </div>
              </div>
            </div>

            <div className="telemetry-toggle-row" style={{ marginTop: '0.75rem' }}>
              <div className="toggle-wrap">
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    checked={!!form.locations_enabled}
                    onChange={() => {
                      const next = !form.locations_enabled;
                      setForm(f => ({ ...f, locations_enabled: next }));
                      save.mutate({ locations_enabled: next });
                    }}
                    className="toggle-input"
                  />
                  <span
                    className="toggle-track"
                    style={{ background: form.locations_enabled ? 'var(--accent)' : 'var(--surface2)' }}
                  />
                  <span
                    className="toggle-thumb"
                    style={{ left: form.locations_enabled ? '17px' : '3px' }}
                  />
                </label>
              </div>
              <div style={{ flex: 1 }}>
                <div className="telemetry-toggle-title">
                  {form.locations_enabled ? 'Locations are enabled' : 'Locations are disabled'}
                </div>
                <div className="telemetry-toggle-desc">
                  When enabled, every user gets a Locations page and can record which binder, box, deck or
                  other location holds each card and deck. When disabled, Locations is hidden for all users,
                  but every location and assignment is kept.
                </div>
              </div>
            </div>

            <div className="telemetry-toggle-row" style={{ marginTop: '0.75rem' }}>
              <div className="toggle-wrap">
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    checked={!!form.home_assistant_integration_enabled}
                    onChange={() => {
                      const next = !form.home_assistant_integration_enabled;
                      setForm(f => ({ ...f, home_assistant_integration_enabled: next }));
                      save.mutate({ home_assistant_integration_enabled: next });
                    }}
                    className="toggle-input"
                  />
                  <span
                    className="toggle-track"
                    style={{ background: form.home_assistant_integration_enabled ? 'var(--accent)' : 'var(--surface2)' }}
                  />
                  <span
                    className="toggle-thumb"
                    style={{ left: form.home_assistant_integration_enabled ? '17px' : '3px' }}
                  />
                </label>
              </div>
              <div style={{ flex: 1 }}>
                <div className="telemetry-toggle-title">
                  {form.home_assistant_integration_enabled ? 'Home Assistant Integration is enabled' : 'Home Assistant Integration is disabled'}
                </div>
                <div className="telemetry-toggle-desc">
                  When enabled, every user gets a Webhooks page to generate their own credentials for
                  pushing trade and wishlist alerts to Home Assistant, and pulling live collection stats.
                </div>
                {form.home_assistant_integration_enabled && (
                  <div className="form-group" style={{ marginTop: '0.5rem', maxWidth: 220 }}>
                    <label style={{ fontSize: '0.8rem' }}>Max webhook credentials per user</label>
                    <input
                      type="number"
                      min={1}
                      max={20}
                      value={form.home_assistant_max_credentials_per_user}
                      onChange={e => setForm(f => ({ ...f, home_assistant_max_credentials_per_user: parseInt(e.target.value) || 1 }))}
                      onBlur={() => save.mutate({ home_assistant_max_credentials_per_user: form.home_assistant_max_credentials_per_user })}
                    />
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </div>

      {/* Anonymous Usage Telemetry */}
      <TelemetrySection />
      
    </div>
  );
}