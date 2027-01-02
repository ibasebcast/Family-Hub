/**
 * Family Hub Lovelace cards.
 *
 * Plain JavaScript and Web Components, with no build tooling or external CDN.
 * Every card uses the authenticated Home Assistant WebSocket API. Only Home
 * Backend permissions govern each action, including linked member self-service.
 */

const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[char]));

// Reload an open Family Hub dashboard once the updated server registers
// its resources. Do not reload unrelated Home Assistant dashboards.
if (typeof document !== "undefined" && typeof window !== "undefined" &&
    !window.__familyHubRevisionWatcher) {
  window.__familyHubRevisionWatcher = true;
  let activeRevision = null, checking = false, reloading = false;
  const checkRevision = async () => {
    if (checking || reloading) return;
    const hass = document.querySelector("home-assistant")?.hass;
    if (!hass?.callWS) return;
    checking = true;
    try {
      const revision = await hass.callWS({type:"family_hub/frontend_version"});
      if (typeof revision !== "string" || !revision) return;
      if (activeRevision === null) activeRevision = revision;
      else if (revision !== activeRevision &&
               /^\/family-hub(?:\/|[-]|$)/.test(window.location.pathname)) {
        reloading = true;
        window.location.reload();
      }
    } catch (_) {
      // The backend may be restarting. Try again on the next interval.
    } finally { checking = false; }
  };
  window.setInterval(checkRevision, 15000);
  document.addEventListener("visibilitychange", checkRevision);
  checkRevision();
}

/** Shared styling for the two custom cards. */
const style = `
  :host{display:block;color:var(--primary-text-color)}
  *,*::before,*::after{box-sizing:border-box}
  .wrap{background:var(--ha-card-background,var(--card-background-color,#fff));
    border-radius:var(--ha-card-border-radius,18px);padding:clamp(16px,3vw,24px);
    box-shadow:var(--ha-card-box-shadow,0 1px 4px #0002)}
  h2{margin:0;font-size:1.45rem;letter-spacing:-.03em}
  h3{font-size:1.03rem;letter-spacing:-.015em;margin:18px 0 10px}
  p{margin:8px 0}strong{font-weight:650}
  .muted,.eyebrow{color:var(--secondary-text-color,#888);font-size:.86rem}
  .eyebrow{text-transform:uppercase;font-size:.7rem;letter-spacing:.09em;font-weight:700}
  .hero{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:18px}
  .hero small{display:block;color:var(--secondary-text-color);font-size:.8rem;margin-top:5px}
  .date{background:var(--secondary-background-color,#8882);border-radius:18px;
    padding:7px 12px;color:var(--secondary-text-color);font-size:.83rem}
  .metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-bottom:20px}
  .metric{background:var(--secondary-background-color,#8882);
    border:1px solid var(--divider-color,#8884);border-radius:14px;padding:12px}
  .metric b{display:block;font-size:1.45rem;line-height:1.3}
  .metric small{font-size:.75rem;color:var(--secondary-text-color)}
  .section-head{display:flex;align-items:center;justify-content:space-between;gap:8px}
  .count{font-size:.76rem;color:var(--secondary-text-color);border-radius:20px;
    background:var(--secondary-background-color,#8882);padding:3px 10px}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:10px}
  .tile{border:1px solid var(--divider-color,#8884);border-radius:16px;padding:14px;
    min-width:0;background:var(--secondary-background-color,#8881)}
  .person-top{display:flex;align-items:center;gap:10px;margin-bottom:12px}
  .avatar{width:42px;height:42px;flex-shrink:0;border-radius:14px;
    display:grid;place-items:center;font-weight:750;font-size:1.1rem;
    color:var(--member-color,#64748b);
    background:color-mix(in srgb,var(--member-color,#64748b) 18%,transparent)}
  .person-name{flex:1;min-width:0;overflow-wrap:anywhere}
  .person-name strong{display:block;font-size:1rem}
  .person-name small{color:var(--secondary-text-color);font-size:.76rem}
  .points{font-weight:750;font-size:1.1rem}
  .points small{font-size:.72rem;font-weight:400;color:var(--secondary-text-color)}
  .progress{height:7px;background:var(--divider-color,#8884);border-radius:10px;
    overflow:hidden;margin:10px 0 5px}
  .progress>span{display:block;height:100%;border-radius:10px;
    background:var(--member-color,var(--primary-color,#03a9f4))}
  .row{display:flex;justify-content:space-between;gap:10px;align-items:center}
  .item{display:flex;align-items:center;justify-content:space-between;gap:10px;
    padding:11px 0;border-bottom:1px solid var(--divider-color,#8884)}
  .item:last-child{border-bottom:0}
  .item strong{display:block}.item small{color:var(--secondary-text-color)}
  .summary{border:1px solid var(--divider-color,#8884);border-radius:14px;padding:2px 14px}
  .empty{font-size:.87rem;color:var(--secondary-text-color);padding:12px 0}
  button,select,input{font:inherit;padding:10px;border-radius:10px}
  button{cursor:pointer;border:1px solid transparent;background:var(--primary-color,#03a9f4);color:white}
  button:disabled{opacity:.55;cursor:not-allowed}
  .outline{border-color:var(--divider-color,#8884);background:var(--secondary-background-color,#8882);
    color:var(--primary-text-color)}
  .toolbar{display:flex;justify-content:flex-end;margin-top:14px}
  .danger{color:var(--error-color,#f55)}
  .notice{padding:12px;border-radius:10px;background:var(--secondary-background-color,#8882)}
  @media(max-width:430px){.metrics{gap:6px}.metric{padding:9px}
    .metric b{font-size:1.18rem}.date{padding:6px 8px;font-size:.76rem}}
`

/** Common data-loading and error-handling behavior. */
class FamilyHubBase extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.data = null;
    this.error = "";
    this.loading = false;
    this._hass = null;
    this.config = {};
  }

  setConfig(config) { this.config = config; this.render(); }

  set hass(hass) {
    const previous = this._hass;
    this._hass = hass;
    // Fetch once per card mount, not on every Home Assistant state update.
    if (!previous && hass) this.refresh();
  }

  getCardSize() { return 5; }

  async refresh() {
    if (!this._hass || this.loading) return;
    this.loading = true;
    try {
      this.data = await this._hass.callWS({type:"family_hub/state"});
      this.error = "";
    } catch (error) {
      this.error = String(error.message || error);
    } finally {
      this.loading = false;
      this.render();
    }
  }

  async mutate(action, payload) {
    try {
      await this._hass.callWS({type:`family_hub/${action}`, ...payload});
      await this.refresh();
    } catch (error) {
      this.error = String(error.message || error);
      this.render();
    }
  }

  shell(body) {
    return `<style>${style}</style><section class="wrap">
      ${this.error ? `<p class="danger" role="alert">${escapeHtml(this.error)}</p>` : ""}
      ${body}</section>`;
  }
}

/**
 * A single calendar-first family command center.
 *
 * It replaces the previous overview card in place so existing dashboards
 * receive the redesign without touching any user-edited Lovelace YAML.
 * No user names or example household data are bundled in source code.
 */
const FAMILY_EVENT_COLORS = [
  "#318ce7", "#15a77e", "#aa73df", "#e49742",
  "#df6e92", "#54a3ab", "#b5a240", "#e16c51"
];

function familyDayKey(value) {
  const text = String(value || "");
  // YYYY-MM-DD is an all-day local date, not a midnight UTC instant.
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return text;
  const date = value instanceof Date ? value : new Date(text);
  if (Number.isNaN(date.getTime())) return "";
  return [date.getFullYear(),String(date.getMonth()+1).padStart(2,"0"),
    String(date.getDate()).padStart(2,"0")].join("-");
}

function familyDateFromKey(key) {
  // Explicit local noon avoids midnight DST transitions when moving days.
  return new Date(key + "T12:00:00");
}

function familyColor(value, fallback = "#64748b") {
  return /^#[a-f0-9]{6}$/i.test(value || "") ? value : fallback;
}

function familySourceColor(source) {
  let hash = 0;
  for (const char of String(source || "Family")) {
    hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  }
  return FAMILY_EVENT_COLORS[hash % FAMILY_EVENT_COLORS.length];
}

const familyCommandStyle = `
  .command{--fh-line:var(--divider-color,#8884);border-radius:18px}
  .command *{box-sizing:border-box}
  .command button{min-height:40px}
  .fh-header{display:flex;align-items:center;gap:15px;flex-wrap:wrap;
    padding-bottom:15px;border-bottom:1px solid var(--fh-line)}
  .fh-brand{flex:1;min-width:190px}
  .fh-brand h2{font-size:clamp(1.4rem,2vw,1.85rem)}
  .fh-brand small{display:block;margin-top:5px;color:var(--secondary-text-color)}
  .fh-clock{font-size:1.4rem;font-weight:800;font-variant-numeric:tabular-nums}
  .fh-date{font-size:.85rem;color:var(--secondary-text-color);text-align:right}
  .fh-weather{display:flex;align-items:center;gap:9px;padding:9px 12px;
    border:1px solid var(--fh-line);border-radius:12px}
  .fh-weather strong{font-size:1.12rem}
  .fh-weather small{display:block;font-size:.72rem;color:var(--secondary-text-color)}
  .fh-members{display:flex;gap:9px;overflow-x:auto;padding:15px 0;
    scrollbar-width:thin}
  .fh-person{display:flex;flex:1 0 130px;align-items:center;gap:8px;
    padding:10px 12px;border:1px solid var(--fh-line);border-radius:14px;
    background:var(--secondary-background-color,#8881);text-align:left;
    color:var(--primary-text-color);max-width:260px}
  .fh-person[aria-pressed="true"]{outline:2px solid var(--fh-color)}
  .fh-avatar{border-radius:50%;min-width:34px;width:34px;height:34px;
    display:grid;place-items:center;font-size:.92rem;font-weight:800;
    background:color-mix(in srgb,var(--fh-color) 24%,transparent);
    color:var(--fh-color)}
  .fh-person-content{min-width:0;flex:1}
  .fh-person-content b{display:block;overflow:hidden;text-overflow:ellipsis;
    white-space:nowrap;font-size:.88rem}
  .fh-person-content small{display:block;font-size:.72rem;color:var(--secondary-text-color)}
  .fh-headrow{display:flex;align-items:center;gap:8px;flex-wrap:wrap;
    margin:0 0 12px}
  .fh-headrow h3{margin:0;flex:1;font-size:1.12rem}
  .fh-controls{display:flex;align-items:center;gap:5px;flex-wrap:wrap}
  .fh-controls button,.fh-controls select{border:1px solid var(--fh-line);
    color:var(--primary-text-color);background:var(--secondary-background-color,#8882);
    border-radius:10px;font-size:.82rem;padding:8px}
  .fh-controls button[aria-pressed="true"]{background:var(--primary-color,#03a9f4);
    border-color:var(--primary-color,#03a9f4);color:#fff}
  .fh-main{display:grid;grid-template-columns:minmax(0,1.65fr) minmax(265px,.95fr);
    gap:14px;align-items:start}
  .fh-panel{border:1px solid var(--fh-line);background:var(--secondary-background-color,#8881);
    border-radius:16px;padding:clamp(12px,2vw,18px);min-width:0}
  .fh-calendar-days{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:5px}
  .fh-weekday{font-size:.73rem;color:var(--secondary-text-color);font-weight:700;
    text-align:center;padding:9px 0}
  .fh-day{min-width:0;min-height:125px;padding:9px 5px;border:1px solid var(--fh-line);
    border-radius:10px;display:flex;flex-direction:column;gap:5px;
    background:var(--ha-card-background,var(--card-background-color,#fff));
    color:var(--primary-text-color);text-align:left}
  .fh-day[aria-current="date"]{border:2px solid var(--primary-color,#03a9f4)}
  .fh-day[aria-pressed="true"]{background:color-mix(in srgb,var(--primary-color,#03a9f4) 10%,transparent)}
  .fh-day.outside{opacity:.52}
  .fh-day-number{font-weight:800;font-size:.88rem}
  .fh-day-event{border-left:3px solid var(--event-color,#888);border-radius:5px;
    padding:4px;background:color-mix(in srgb,var(--event-color,#888) 12%,transparent);
    font-size:.72rem;line-height:1.25;overflow-wrap:anywhere}
  .fh-more{color:var(--secondary-text-color);font-size:.69rem}
  .fh-calendar-days.month .fh-day{min-height:76px}
  .fh-calendar-days.month .fh-day-event{max-height:20px;overflow:hidden}
  .fh-day-list{display:grid;gap:8px}
  .fh-event{display:flex;gap:10px;align-items:start;padding:10px 11px;
    border-left:4px solid var(--event-color,#888);border-radius:9px;
    background:var(--ha-card-background,var(--card-background-color,#fff))}
  .fh-event-body{flex:1;min-width:0;overflow-wrap:anywhere}
  .fh-event strong{display:block;font-size:.88rem}
  .fh-event small{color:var(--secondary-text-color);font-size:.76rem}
  .fh-rail{display:grid;gap:12px;min-width:0}
  .fh-rail h3{font-size:1rem;margin:0 0 11px}
  .fh-row{display:flex;justify-content:space-between;align-items:center;gap:10px;
    border-bottom:1px solid var(--fh-line);padding:9px 0;font-size:.85rem}
  .fh-row:last-child{border-bottom:0}
  .fh-row small{display:block;color:var(--secondary-text-color);font-size:.74rem}
  .fh-task{display:flex;align-items:center;gap:9px;min-width:0}
  .fh-task-tag{width:7px;height:31px;flex-shrink:0;border-radius:5px;
    background:var(--fh-color)}
  .fh-task-info{flex:1;min-width:0;overflow-wrap:anywhere}
  .fh-task-info b{font-size:.86rem}
  .fh-task button{padding:7px 11px;min-height:34px;font-size:.79rem}
  .fh-task button[disabled]{background:var(--secondary-background-color,#8882);
    color:var(--secondary-text-color)}
  .fh-check{width:20px;height:20px;accent-color:var(--primary-color,#03a9f4)}
  .fh-progress{height:7px;border-radius:10px;background:var(--fh-line);
    overflow:hidden;margin-top:8px}
  .fh-progress>span{display:block;height:100%;border-radius:10px;
    background:var(--primary-color,#03a9f4)}
  .fh-note{font-size:.8rem;line-height:1.45;color:var(--secondary-text-color)}
  .fh-link{font-size:.78rem;color:var(--primary-color,#03a9f4);text-decoration:none}
  .fh-inline-alert{border:1px solid var(--warning-color,#e7a34b);border-radius:10px;
    padding:8px 10px;font-size:.78rem;margin-bottom:10px}
  .fh-empty{color:var(--secondary-text-color);font-size:.85rem;margin:7px 0}
  .fh-bottom{display:flex;justify-content:flex-end;padding-top:12px}
  .fh-bottom button{font-size:.8rem}
  @media(min-width:1250px){
    .fh-day{min-height:165px}
    .fh-calendar-days.month .fh-day{min-height:96px}
  }
  @media(max-width:850px){
    .fh-main{grid-template-columns:1fr}
    .fh-rail{grid-template-columns:repeat(2,minmax(0,1fr))}
    .fh-day{min-height:103px}
  }
  @media(max-width:550px){
    .command{padding:12px}
    .fh-header{gap:8px}
    .fh-brand{min-width:115px}
    .fh-brand h2{font-size:1.25rem}
    .fh-clock{font-size:1.02rem}
    .fh-date{font-size:.72rem}
    .fh-weather{flex-basis:100%;padding:7px}
    .fh-members{gap:7px;padding:11px 0}
    .fh-person{flex-basis:130px}
    .fh-rail{grid-template-columns:1fr}
    .fh-day{min-height:82px;padding:6px 2px;gap:3px}
    .fh-calendar-days.month .fh-day{min-height:56px}
    .fh-weekday{font-size:.65rem}
    .fh-day-number{font-size:.75rem}
    .fh-day-event{font-size:0;line-height:0;border-radius:4px;
      min-height:5px;max-height:5px;padding:0;margin-top:1px}
    .fh-more{font-size:.62rem}
    .fh-headrow h3{width:100%;flex-basis:100%}
    .fh-calendar-days{gap:3px}
  }
`;

class FamilyHubOverviewCard extends FamilyHubBase {
  constructor() {
    super();
    this.view = "week";
    this.cursor = new Date();
    this.selectedDay = familyDayKey(this.cursor);
    this.filterMember = null;
    this.external = [];
    this.calendarError = "";
    this.tick = null;
  }

  setConfig(config) {
    this.config = config || {};
    this.view = ["day","week","month"].includes(this.config.default_view)
      ? this.config.default_view : "week";
    this.render();
  }

  set hass(value) {
    const first = !this._hass;
    this._hass = value;
    if (first && value) this.refresh();
    else if (this.data) this.render();
  }

  connectedCallback() {
    if (!this.tick) this.tick = setInterval(() => this.refresh(), 60000);
  }

  disconnectedCallback() {
    if (this.tick) clearInterval(this.tick);
    this.tick = null;
  }

  getCardSize() { return 15; }

  get readOnly() {
    // The wall-display card must never turn into an editor just because the
    // same administrator opens that URL.
    return Boolean(this.config?.read_only || !this._hass?.user?.is_admin);
  }

  shell(body) {
    return `<style>${style}${familyCommandStyle}</style>
      <section class="wrap command">
      ${this.error ? `<p class="danger" role="alert">${escapeHtml(this.error)}</p>` : ""}
      ${body}</section>`;
  }

  async refresh() {
    if (!this._hass || this.loading) return;
    this.loading = true;
    try {
      const state = await this._hass.callWS({type:"family_hub/state"});
      this.data = state;
      this.error = "";
      this.calendarError = "";
      try {
        // A full year supports month navigation in the wall display.
        this.external = await this._hass.callWS({type:"family_hub/calendar", days:366});
      } catch (error) {
        this.external = [];
        this.calendarError = "Linked calendars could not be refreshed: " +
          String(error.message || error);
      }
    } catch (error) {
      this.error = String(error.message || error);
    } finally {
      this.loading = false;
      this.render();
    }
  }

  familyEvents() {
    const members = new Map((this.data?.members || []).map(m => [m.id,m]));
    const local = (this.data?.events || []).map(event => {
      const member = (event.member_ids || []).map(id => members.get(id))
        .find(Boolean);
      return {
        ...event,
        source:"Family Hub",
        color:member ? familyColor(member.color) : FAMILY_EVENT_COLORS[0],
      };
    });
    const external = (this.external || []).map(event => ({
      ...event,
      source:this._hass?.states?.[event.calendar_id]?.attributes?.friendly_name
        || event.calendar_id || "Shared calendar",
      color:familySourceColor(event.calendar_id),
    }));
    return [...local,...external]
      // A member filter applies to assigned Family Hub events. External
      // Google calendars stay visible because those events have no member IDs.
      .filter(event => !this.filterMember || event.calendar_id ||
        (event.member_ids || []).includes(this.filterMember))
      .filter(event => event.starts_at && familyDayKey(event.starts_at))
      .sort((a,b) => String(a.starts_at).localeCompare(String(b.starts_at)));
  }

  /** Handle inclusive timed events and exclusive all-day Google end dates. */
  eventsOn(day, events) {
    return events.filter(event => {
      const start = familyDayKey(event.starts_at);
      if (day < start) return false;
      if (!event.ends_at) return day === start;
      const allDay = String(event.starts_at).length === 10;
      if (allDay) {
        const end = familyDayKey(event.ends_at);
        // Google Calendar all-day ends are exclusive.
        return day < (end || start);
      }
      const endTime = new Date(event.ends_at).getTime();
      if (!Number.isFinite(endTime)) return day === start;
      const last = familyDayKey(new Date(endTime - 1));
      return day <= (last || start);
    });
  }

  pageDays() {
    const cursor = this.cursor;
    if (this.view === "day") return [familyDateFromKey(this.selectedDay)];
    const first = new Date(cursor.getFullYear(),cursor.getMonth(),
      this.view === "month" ? 1 : cursor.getDate(),12);
    const start = new Date(first);
    start.setDate(first.getDate()-first.getDay());
    const count = this.view === "month" ? 42 : 7;
    return Array.from({length:count},(_,i)=>{
      const day = new Date(start);
      day.setDate(start.getDate()+i);
      return day;
    });
  }

  shift(delta) {
    const day = new Date(this.cursor);
    if (this.view === "month") day.setMonth(day.getMonth()+delta);
    else day.setDate(day.getDate()+delta*(this.view === "week" ? 7 : 1));
    this.cursor = day;
    this.selectedDay = familyDayKey(day);
    this.render();
  }

  currentTasks() {
    const data = this.data || {};
    const now = data.chore_schedule_summary?.today
      ? familyDateFromKey(data.chore_schedule_summary.today) : new Date();
    const today = familyDayKey(now);
    const monday = new Date(now.getFullYear(),now.getMonth(),now.getDate(),12);
    monday.setDate(now.getDate()-(now.getDay()+6)%7);
    const week = familyDayKey(monday);
    const utcDay = key => Math.floor(Date.parse(key+"T00:00:00Z")/86400000);
    const tasks = [];
    for (const chore of data.chores || []) {
      if (!chore.title) continue;
      const ids = chore.assignee_ids || [];
      let assignees = ids;
      if (data.due_chores) {
        assignees = data.due_chores[chore.id] || [];
      } else if (chore.rotation_days && chore.rotation_start && ids.length) {
        const index = Math.floor((utcDay(today)-utcDay(chore.rotation_start))/
          chore.rotation_days);
        const normalized = ((index % ids.length)+ids.length)%ids.length;
        assignees = [ids[normalized]];
      }
      const period = chore.recurrence === "once" ? "once" :
        chore.recurrence === "weekly" ? week : today;
      for (const memberId of assignees) {
        const member = (data.members || []).find(m=>m.id===memberId);
        if (!member || (this.filterMember && memberId !== this.filterMember)) continue;
        const completion = (data.completions || []).find(c=>
          c.member_id === memberId && c.chore_id === chore.id &&
          c.period === period && !["rejected","undone"].includes(c.status));
        tasks.push({chore,member,completion,
          away:data.presence?.[memberId] === false});
      }
    }
    return tasks;
  }

  weather() {
    const states = this._hass?.states || {};
    const entity = Object.entries(states)
      .find(([id])=>id.startsWith("weather."));
    if (!entity) return null;
    const [id,weather] = entity;
    const temp = weather.attributes?.temperature;
    const units = weather.attributes?.temperature_unit || "";
    return {
      name:weather.attributes?.friendly_name || id,
      condition:String(weather.state || "Unknown").replaceAll("-"," "),
      temperature:temp == null ? null : String(temp)+units,
    };
  }

  render() {
    if (!this.shadowRoot) return;
    if (!this.data) {
      this.shadowRoot.innerHTML = this.shell("<h2>Family Hub</h2><p>Loading household…</p>");
      return;
    }
    const data = this.data;
    const allEvents = this.familyEvents();
    const days = this.pageDays();
    const today = familyDayKey(new Date());
    const members = data.members || [];
    const now = new Date();
    const readonly = this.readOnly;
    const weather = this.weather();
    const currency = escapeHtml(data.settings?.currency_name || "Points");
    const balance = id => (data.transactions || [])
      .filter(t=>t.member_id===id).reduce((sum,t)=>sum+Number(t.amount||0),0);
    const tasks = this.currentTasks();
    const completedCount = tasks.filter(t=>t.completion?.status==="approved").length;
    const selectedEvents = this.eventsOn(this.selectedDay,allEvents);
    const selectedDate = familyDateFromKey(this.selectedDay);
    const title = this.view==="month"
      ? this.cursor.toLocaleDateString(undefined,{month:"long",year:"numeric"})
      : this.view==="week"
        ? days[0].toLocaleDateString(undefined,{month:"short",day:"numeric"})+" – "+
          days[days.length-1].toLocaleDateString(undefined,{month:"short",day:"numeric"})
        : selectedDate.toLocaleDateString(undefined,{weekday:"long",month:"long",day:"numeric"});
    const eventHTML = event => {
      const time = String(event.starts_at).length===10
        ? "All day"
        : new Date(event.starts_at).toLocaleTimeString(undefined,
          {hour:"numeric",minute:"2-digit"});
      return `<div class="fh-event" style="--event-color:${event.color}">
        <span class="fh-event-body"><strong>${escapeHtml(event.title||"Untitled event")}</strong>
          <small>${escapeHtml(time)} · ${escapeHtml(event.source)}</small>
        </span></div>`;
    };
    const cells = days.map(date=>{
      const key = familyDayKey(date);
      const events = this.eventsOn(key,allEvents);
      const outside = this.view==="month" &&
        date.getMonth()!==this.cursor.getMonth();
      const max = this.view==="month" ? 2 : 4;
      return `<button class="fh-day ${outside?"outside":""}"
        type="button" data-day="${key}"
        aria-label="${escapeHtml(date.toDateString())}, ${events.length} events"
        ${key===today?'aria-current="date"':""}
        aria-pressed="${key===this.selectedDay}">
        <span class="fh-day-number">${date.getDate()}</span>
        ${events.slice(0,max).map(event=>`<span class="fh-day-event"
          style="--event-color:${event.color}"
          title="${escapeHtml(event.title)}">${escapeHtml(event.title)}</span>`).join("")}
        ${events.length>max?`<span class="fh-more">+${events.length-max} more</span>`:""}
      </button>`;
    }).join("");
    const palette = members.map(member=>{
      const memberTasks = this.currentTasksFor(member.id);
      const approved = memberTasks.filter(t=>t.completion?.status==="approved").length;
      const color=familyColor(member.color);
      const progress = memberTasks.length ? Math.round(100*approved/memberTasks.length) : 0;
      return `<button class="fh-person" type="button"
        data-member="${escapeHtml(member.id)}" aria-pressed="${this.filterMember===member.id}"
        style="--fh-color:${color}">
        <span class="fh-avatar">${escapeHtml((member.name||"?").slice(0,1).toUpperCase())}</span>
        <span class="fh-person-content"><b>${escapeHtml(member.name)}</b>
          <small>${approved}/${memberTasks.length} chores · ${balance(member.id)} ${currency}</small>
        </span></button>`;
    }).join("");
    const taskRows = tasks.slice(0,8).map(({chore,member,completion,away})=>{
      const color=familyColor(member.color);
      const status=completion ? (completion.status==="approved"?"Done":"Awaiting approval")
        : away ? "Away" : "Done";
      return `<div class="fh-row fh-task" style="--fh-color:${color}">
        <span class="fh-task-tag"></span><span class="fh-task-info">
          <b>${escapeHtml(chore.title)}</b>
          <small>${escapeHtml(member.name)} · ${Number(chore.points)||0} ${currency}
          ${completion?" · "+escapeHtml(status):""}</small></span>
        ${!readonly ? `<button type="button" data-claim="${escapeHtml(chore.id)}"
          data-assignee="${escapeHtml(member.id)}"
          ${completion||away?"disabled":""}>${completion ? "✓" : away ? "Away" : "Done"}</button>` +
          (completion ? `<button type="button" class="outline"
            data-undo="${escapeHtml(completion.id)}"
            data-undo-member="${escapeHtml(member.id)}">Undo</button>` : "") :
          `<small>${completion?"✓":""}</small>`}
      </div>`;
    }).join("");
    const shopping = (data.shopping||[]).filter(item=>!item.checked);
    const shoppingRows = shopping.slice(0,5).map(item=>`<div class="fh-row">
      <span>${escapeHtml(item.title)}</span>
      ${!readonly && item.id ? `<input class="fh-check" type="checkbox"
        data-shop="${escapeHtml(item.id)}"
        aria-label="Bought ${escapeHtml(item.title)}">`:
        `<small>${escapeHtml(item.quantity||"1")}</small>`}
    </div>`).join("");
    const mealRows=(data.meals||[]).filter(item=>item.day===today)
      .map(item=>`<div class="fh-row"><span>${escapeHtml(item.title)}</span>
        <small>${escapeHtml(item.meal_type)} · ${escapeHtml(item.course||"main")}${item.made_at?" · Made":""}</small></div>`).join("");

    const routines=(data.routines||[]).flatMap(routine=>
      (routine.member_ids||[]).flatMap(memberId=>{
        const member=members.find(m=>m.id===memberId);
        if (!member || (this.filterMember && this.filterMember!==memberId)) return [];
        return (routine.steps||[]).map(step=>{
          const done=(data.routine_completions||[]).some(item=>
            item.routine_id===routine.id && item.step_id===step.id &&
            item.member_id===memberId && item.day===today);
          return {routine,member,step,done};
        });
      }));
    const routineDone=routines.filter(item=>item.done).length;
    const routineRows=routines.slice(0,5).map(({routine,member,step,done})=>`
      <div class="fh-row fh-task" style="--fh-color:${familyColor(member.color)}">
        <span class="fh-task-tag"></span><span class="fh-task-info">
          <b>${escapeHtml(step.title)}</b>
          <small>${escapeHtml(member.name)} · ${escapeHtml(routine.title)}</small></span>
        ${readonly ? `<small>${done?"✓":"To do"}</small>`
          : `<button type="button" data-routine="${escapeHtml(routine.id)}"
            data-step="${escapeHtml(step.id)}"
            data-routine-member="${escapeHtml(member.id)}"
            ${done?"disabled":""}>${done?"✓":"Done"}</button>`}
      </div>`).join("");
    const selectedMember=members.find(m=>m.id===this.filterMember);
    const selectedBalance=selectedMember?balance(selectedMember.id):0;
    const rewardRows=(data.rewards||[]).slice(0,3).map(reward=>{
      const cost=Number(reward.cost)||0;
      const percent=selectedMember && cost>0
        ? Math.min(100,Math.round(100*selectedBalance/cost)) : 0;
      return `<div class="fh-row"><span>
        <strong>${escapeHtml(reward.title)}</strong>
        ${selectedMember?`<small>${percent}% of goal · ${escapeHtml(selectedMember.name)}</small>
          <span class="fh-progress" style="display:block;width:100%">
            <span style="width:${percent}%"></span></span>`:""}
      </span><small>${cost} ${currency}</small></div>`;
    }).join("");
    const announcement=(data.announcements||[]).filter(item=>
      !item.expires_at||Date.parse(item.expires_at)>now.getTime()).slice(0,2);
    const statusText = this.calendarError
      ? `<div class="fh-inline-alert" role="status">${escapeHtml(this.calendarError)}</div>` : "";
    this.shadowRoot.innerHTML = this.shell(`
      <header class="fh-header">
        <div class="fh-brand"><span class="eyebrow">Your family, one place</span>
          <h2>Family Hub</h2>
          <small>${readonly?"Family display":"Household command center"}</small></div>
        <button type="button" class="outline" id="fh-fullscreen"
          aria-label="Toggle full screen">⛶ Fullscreen</button>
        <div class="fh-date"><div class="fh-clock">
          ${escapeHtml(now.toLocaleTimeString(undefined,{hour:"numeric",minute:"2-digit"}))}</div>
          ${escapeHtml(now.toLocaleDateString(undefined,{weekday:"long",month:"short",day:"numeric"}))}
        </div>
        ${weather?`<div class="fh-weather"><div><strong>${escapeHtml(weather.temperature||"Weather")}</strong>
          <small>${escapeHtml(weather.condition)} · ${escapeHtml(weather.name)}</small></div></div>`:""}
      </header>
      <div class="fh-members" aria-label="Family member filter">
        ${palette || '<p class="fh-empty">Add family members under Manage.</p>'}
      </div>
      <div class="fh-main">
        <section class="fh-panel">
          <div class="fh-headrow"><h3>${escapeHtml(title)}</h3>
            <div class="fh-controls">
              <button id="fh-prev" aria-label="Previous period">‹</button>
              <button id="fh-today">Today</button>
              <button id="fh-next" aria-label="Next period">›</button>
              ${["day","week","month"].map(mode=>`<button type="button"
                data-view="${mode}" aria-pressed="${mode===this.view}">${mode}</button>`).join("")}
            </div>
          </div>
          ${statusText}
          ${this.view==="day"? `<div class="fh-day-list">
            ${selectedEvents.map(eventHTML).join("")||
              '<p class="fh-empty">Nothing scheduled for this day.</p>'}
          </div>` :
          `<div class="fh-calendar-days ${this.view}">
            ${["Sun","Mon","Tue","Wed","Thu","Fri","Sat"].map(label=>
              `<span class="fh-weekday">${label}</span>`).join("")}
            ${cells}
          </div>`}
          ${this.view!=="day"?`<div class="section-head">
            <h3>${escapeHtml(selectedDate.toLocaleDateString(undefined,
              {weekday:"long",month:"short",day:"numeric"}))}</h3>
            <span class="count">${selectedEvents.length} events</span></div>
            <div class="fh-day-list">${selectedEvents.slice(0,6).map(eventHTML).join("")||
              '<p class="fh-empty">No events on this day.</p>'}</div>`:""}
        </section>
        <aside class="fh-rail">
          <section class="fh-panel"><div class="fh-headrow">
            <h3>Today's chores</h3><span class="count">${completedCount}/${tasks.length}</span></div>
            <div class="fh-progress" role="progressbar"
              aria-valuenow="${tasks.length?Math.round(100*completedCount/tasks.length):0}"
              aria-valuemin="0" aria-valuemax="100">
              <span style="width:${tasks.length?Math.round(100*completedCount/tasks.length):0}%"></span>
            </div>
            ${taskRows||'<p class="fh-empty">No chores scheduled today.</p>'}
            ${tasks.length>8?`<p class="fh-note">+${tasks.length-8} more chores</p>`:""}
          </section>
          <section class="fh-panel">
            <div class="fh-headrow"><h3>Today's routines</h3>
              <span class="count">${routineDone}/${routines.length}</span></div>
            ${routineRows||'<p class="fh-empty">No routine steps today.</p>'}
            ${routines.length>5?`<p class="fh-note">+${routines.length-5} more steps</p>`:""}
          </section>
          <section class="fh-panel">
            <div class="fh-headrow"><h3>Rewards</h3>
              <span class="count">${(data.rewards||[]).length} available</span></div>
            ${rewardRows||'<p class="fh-empty">No rewards configured yet.</p>'}
          </section>
          <section class="fh-panel"><div class="fh-headrow"><h3>Meals today</h3></div>
            ${mealRows||'<p class="fh-empty">Nothing planned today.</p>'}</section>
          <section class="fh-panel"><div class="fh-headrow"><h3>Shopping</h3>
            <span class="count">${shopping.length} to buy</span></div>
            ${shoppingRows||'<p class="fh-empty">Shopping list is clear.</p>'}</section>
          ${announcement.length?`<section class="fh-panel"><h3>Announcements</h3>
            ${announcement.map(item=>`<p class="fh-note">
              <strong>${escapeHtml(item.title)}</strong>
              ${escapeHtml(item.message)}</p>`).join("")}</section>`:""}
        </aside>
      </div>
      <div class="fh-bottom">
        ${!readonly?'<a class="fh-link" href="/family-hub/manage">Manage household</a>':""}
        <button type="button" id="fh-refresh" class="outline">Refresh</button>
      </div>`);

    const root = this.shadowRoot;
    root.querySelector("#fh-fullscreen").onclick = async ()=>{
      if (typeof document === "undefined") return;
      try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else if (document.documentElement?.requestFullscreen)
          await document.documentElement.requestFullscreen();
      } catch (error) {
        this.error = "Fullscreen is unavailable in this browser: " +
          String(error.message || error);
        this.render();
      }
    };
    root.querySelector("#fh-prev").onclick = ()=>this.shift(-1);
    root.querySelector("#fh-next").onclick = ()=>this.shift(1);
    root.querySelector("#fh-today").onclick = ()=>{
      this.cursor=new Date();this.selectedDay=familyDayKey(this.cursor);this.render();
    };
    root.querySelector("#fh-refresh").onclick = ()=>this.refresh();
    root.querySelectorAll("[data-view]").forEach(button=>{
      button.onclick=()=>{this.view=button.dataset.view;this.render();};
    });
    root.querySelectorAll("[data-day]").forEach(button=>{
      button.onclick=()=>{this.selectedDay=button.dataset.day;this.render();};
    });
    root.querySelectorAll("[data-member]").forEach(button=>{
      button.onclick=()=>{
        this.filterMember=this.filterMember===button.dataset.member
          ? null:button.dataset.member;
        this.render();
      };
    });
    // No controls are ever generated on a wall display or for non-admins.
    if (!readonly) {
      root.querySelectorAll("[data-undo]").forEach(button=>{
        button.onclick=()=>this.mutate("unclaim_chore",{
          completion_id:button.dataset.undo,
          member_id:button.dataset.undoMember,
        });
      });
      root.querySelectorAll("[data-claim]").forEach(button=>{
        button.onclick=()=>this.mutate("claim_chore",{
          chore_id:button.dataset.claim,member_id:button.dataset.assignee
        });
      });
      root.querySelectorAll("[data-routine]").forEach(button=>{
        button.onclick=()=>this.mutate("complete_routine_step",{
          routine_id:button.dataset.routine,
          step_id:button.dataset.step,
          member_id:button.dataset.routineMember,
          day:today
        });
      });
      root.querySelectorAll("[data-shop]").forEach(input=>{
        input.onchange=()=>this.mutate("set_shopping_checked",{
          item_id:input.dataset.shop,checked:input.checked
        });
      });
    }
  }

  currentTasksFor(memberId) {
    const filter=this.filterMember;
    this.filterMember=memberId;
    try {return this.currentTasks();}
    finally {this.filterMember=filter;}
  }
}

/** Member card: chores and rewards for a configured member. */
class FamilyHubMemberCard extends FamilyHubBase {
  connectedCallback() {
    if (!this.scheduleTick) this.scheduleTick = setInterval(() => this.refresh(), 60000);
  }

  disconnectedCallback() {
    clearInterval(this.scheduleTick);
    this.scheduleTick = null;
  }

  render() {
    if (!this.shadowRoot) return;
    if (!this.data) {
      this.shadowRoot.innerHTML = this.shell("<h2>Family member</h2><p>Loading…</p>");
      return;
    }
    const data = this.data;
    const member = this.config.member_id
      ? (data.members || []).find(item => item.id === this.config.member_id)
      : (data.members || [])[0];
    if (!member) {
      this.shadowRoot.innerHTML = this.shell(
        '<h2>Family member</h2><p class="notice">This member is not available to your account or is not configured.</p>');
      return;
    }
    const chores = (data.chores || []).filter(chore => data.due_chores
      ? (data.due_chores[chore.id] || []).includes(member.id)
      : chore.assignee_ids.includes(member.id));
    const today = data.chore_schedule_summary?.today
      ? familyDateFromKey(data.chore_schedule_summary.today) : new Date();
    const dateKey = d => [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"),
      String(d.getDate()).padStart(2,"0")].join("-");
    const monday = new Date(today.getFullYear(), today.getMonth(), today.getDate());
    monday.setDate(monday.getDate() - (monday.getDay()+6)%7);
    // Calculate rotation by UTC day numbers to avoid DST changing whose
    // turn it is. Display and claim requests use the local calendar day.
    const utcDay = key => Math.floor(Date.parse(key + "T00:00:00Z") / 86400000);
    const away = data.presence?.[member.id] === false;
    const scheduleStatus = data.chore_schedule_summary?.status;
    let doneCount = 0;
    const rows = chores.map(chore => {
      const rotating = Boolean(chore.rotation_days && chore.rotation_start);
      const dayIndex = rotating
        ? Math.floor((utcDay(dateKey(today)) - utcDay(chore.rotation_start))
          / chore.rotation_days)
        : 0;
      const owner = rotating
        ? chore.assignee_ids[((dayIndex % chore.assignee_ids.length)
          + chore.assignee_ids.length) % chore.assignee_ids.length]
        : null;
      const inactive = !data.due_chores && rotating && owner !== member.id;
      const period = chore.recurrence === "once" ? "once" :
        chore.recurrence === "weekly" ? dateKey(monday) : dateKey(today);
      const claimed = (data.completions || []).find(c => c.chore_id === chore.id &&
        c.member_id === member.id && c.period === period && !["rejected","undone"].includes(c.status));
      if (claimed) doneCount++;
      return `<div class="item">
      <div><strong>${escapeHtml(chore.title)}</strong>
      <div class="muted">${escapeHtml(chore.recurrence)} · ${chore.points} points</div></div>
      ${claimed
        ? `<span class="muted">${escapeHtml(claimed.status)}</span>
          ${claimed.id ? `<button class="outline" type="button" data-undo="${escapeHtml(claimed.id)}">Undo</button>` : ""}`
        : `<button data-chore="${escapeHtml(chore.id)}"
          ${inactive || away ? "disabled" : ""}>${away ? "Paused while away"
            : inactive ? "Not your turn" : "Claim"}</button>`}
    </div>`; }).join("");
    const total = (data.transactions || []).filter(t => t.member_id === member.id)
      .reduce((sum,t) => sum + t.amount,0);
    const rewards = (data.rewards || []).map(reward => `<div class="item">
      <span>${escapeHtml(reward.title)} · ${reward.cost} points</span>
      <button data-reward="${escapeHtml(reward.id)}" ${total < reward.cost ? "disabled" : ""}>
      Redeem</button></div>`).join("");
    const percent = chores.length ? Math.round(100*doneCount/chores.length) : 0;
    const dateLabel = today.toLocaleDateString(undefined,{
      weekday:"long",month:"short",day:"numeric"
    });
    this.shadowRoot.innerHTML = this.shell(`
      <div class="hero"><div><span class="eyebrow">${escapeHtml(dateLabel)}</span>
        <h2>${escapeHtml(member.name)}'s day</h2>
        <small>${away ? "Away · chores paused" : scheduleStatus && scheduleStatus !== "active" && !chores.length ? "No scheduled chores today" : "Ready for today's tasks"}</small>
      </div><span class="date">${away ? "Away" : "Home"}</span></div>
      <div class="metrics">
        <div class="metric"><b>${total}</b><small>${escapeHtml(data.settings?.currency_name || "Points")}</small></div>
        <div class="metric"><b>${doneCount}/${chores.length}</b><small>Chores claimed</small></div>
        <div class="metric"><b>${(data.rewards || []).length}</b><small>Available rewards</small></div>
      </div>
      <div class="section-head"><h3>Today's chores</h3><span class="count">${percent}% complete</span></div>
      <div class="progress" role="progressbar" aria-valuenow="${percent}"
        aria-valuemin="0" aria-valuemax="100"><span style="width:${percent}%"></span></div>
      <div class="summary">${rows || '<p class="empty">No chores assigned.</p>'}</div>
      <div class="section-head"><h3>Rewards</h3><span class="count">Spend points</span></div>
      <div class="summary">${rewards || '<p class="empty">No rewards available.</p>'}</div>
      <div class="toolbar"><button class="outline" id="refresh">Refresh</button></div>`);
    this.shadowRoot.querySelectorAll("[data-chore]").forEach(button =>
      button.addEventListener("click", () => this.mutate("claim_chore", {
        chore_id:button.dataset.chore, member_id:member.id
      })));
    this.shadowRoot.querySelectorAll("[data-undo]").forEach(button =>
      button.addEventListener("click", () => this.mutate("unclaim_chore", {
        completion_id:button.dataset.undo, member_id:member.id,
      })));
    this.shadowRoot.querySelectorAll("[data-reward]").forEach(button =>
      button.addEventListener("click", () => this.mutate("redeem_reward", {
        reward_id:button.dataset.reward, member_id:member.id
      })));
    this.shadowRoot.getElementById("refresh").addEventListener("click", () => this.refresh());
  }
}

if (!customElements.get("family-hub-overview-card")) {
  customElements.define("family-hub-overview-card", FamilyHubOverviewCard);
}
if (!customElements.get("family-hub-member-card")) {
  customElements.define("family-hub-member-card", FamilyHubMemberCard);
}
window.customCards = window.customCards || [];
for (const card of [
  {type:"family-hub-overview-card",name:"Family Hub Overview",description:"Shared household summary"},
  {type:"family-hub-member-card",name:"Family Hub Member",description:"Individual chores and rewards"}
]) {
  if (!window.customCards.some(existing => existing.type === card.type)) {
    window.customCards.push(card);
  }
}

// Stored Lovelace configuration contains only this card type. Profiles and
// device controls are resolved after the server checks the current account.
class FamilyHubSharedCard extends FamilyHubBase {
  set hass(hass) {
    super.hass = hass;
    this.shadowRoot.querySelectorAll("[data-child-card]").forEach(card => card.hass = hass);
  }

  render() {
    const data = this.data;
    if (!data?.shared_tablet) {
      this.shadowRoot.innerHTML = this.shell(this.error ? "" :
        (data ? "This account does not have tablet access." : "Opening Family Hub…"));
      return;
    }
    const today = data.chore_schedule_summary.today;
    const children = data.members.filter(m => m.role === "child");
    const pages = [["today","Today"], ...children.map(m => ["child-"+m.id,m.name]),
      ["calendar","Calendar"],["shopping","Shopping"],["pantry","Pantry"],
      ["meals","Meals"],["security","Security"]];
    const page = this.page || "today";
    const member = children.find(m => page === "child-"+m.id);
    const e = escapeHtml;
    const cards = [];
    let body = "";
    if (member) {
      cards.push({type:"custom:family-hub-member-card", member_id:member.id});
      if (data.routines.length) cards.push({type:"custom:family-hub-routines-card",member_id:member.id});
    } else if (page === "calendar") {
      cards.push({type:"custom:family-hub-calendar-card",read_only:true});
    } else if (page === "security") {
      for (const entity of Object.keys(this._hass.states).sort()) {
        const attr = this._hass.states[entity].attributes;
        if (entity.startsWith("alarm_control_panel.") && attr.code_format === "number"
            && attr.code_arm_required === true)
          cards.push({type:"alarm-panel",entity,states:["arm_home","arm_away"]});
        if (entity.startsWith("camera.")) cards.push({type:"picture-entity",entity,show_state:false});
      }
      if (!cards.some(c=>c.type==="alarm-panel")) body = "<p>No PIN-enabled alarm available.</p>";
    } else if (page === "shopping") {
      body = '<form><input required name="title" placeholder="Shopping item"><input name="quantity" value="1" aria-label="Quantity"><button>Add item</button></form>' +
        data.shopping.map((s,i)=>`<button data-item="${i}" aria-pressed="${!!s.checked}">${s.checked?"✓":"○"} ${e(s.title)} · ${e(s.quantity)}</button>`).join("");
    } else if (page === "pantry") {
      body = '<form><input required name="name" placeholder="Ingredient"><input required type="number" step="any" min="0" name="quantity" placeholder="Total amount"><input required name="unit" value="item" aria-label="Unit"><button>Set total</button></form>' +
        data.pantry.map(p=>`<p>${e(p.name)} · ${e(p.quantity)} ${e(p.unit)}</p>`).join("");
    } else if (page === "meals") {
      body = `<form><input required name="day" type="date" value="${e(today)}"><select name="meal_type"><option>dinner</option><option>breakfast</option><option>lunch</option><option>snack</option></select><input required name="title" placeholder="Meal"><button>Plan meal</button></form>` +
        data.meals.filter(m=>m.day>=today).sort((a,b)=>a.day.localeCompare(b.day))
          .map(m=>`<p>${e(m.day)} · ${e(m.meal_type)} · ${e(m.title)}</p>`).join("");
    } else {
      cards.push({type:"custom:family-hub-overview-card",default_view:"day",read_only:true});
    }
    this.shadowRoot.innerHTML = this.shell(`<style>
      nav,form{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 16px}
      nav button,form button,button[data-item],input,select{min-height:48px;padding:10px 15px;border-radius:14px;font-size:16px}
      nav button{flex:1 auto;background:#e4edf6;color:#193856}
      nav button[aria-current=true]{background:#125b59;color:white}
      form input{min-width:100px;flex:1}button[data-item]{display:block;margin:6px 0;width:100%;text-align:left}
      button[data-item][aria-pressed=true]{text-decoration:line-through;opacity:.65}
      main{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr))}
    </style><div class="section-head"><h2>Family Hub</h2><button id="reload">Refresh</button></div>
    <nav>${pages.map(([id,label])=>`<button data-page="${e(id)}" aria-current="${page===id}">${e(label)}</button>`).join("")}</nav>${body}<main></main>`);
    const root = this.shadowRoot;
    root.querySelector("#reload").onclick = () => this.refresh();
    root.querySelectorAll("[data-page]").forEach(b=>b.onclick=()=>{
      this.page=b.dataset.page; this.render(); this.refresh();
    });
    root.querySelectorAll("[data-item]").forEach(b=>b.onclick=()=>{
      const item=data.shopping[b.dataset.item];
      this.mutate("set_shopping_checked",{item_id:item.id,checked:!item.checked});
    });
    const form=root.querySelector("form");
    if (form) form.onsubmit=event=>{
      event.preventDefault();
      form.querySelector("button").disabled=true;
      this.mutate({shopping:"add_shopping_item",meals:"add_meal",pantry:"set_pantry_item"}[page],
        Object.fromEntries(new FormData(form)));
    };
    const main=root.querySelector("main");
    if (cards.length) window.loadCardHelpers().then(helpers=>{
      if (!main.isConnected) return;
      for (const config of cards) {
        const card=helpers.createCardElement(config);
        card.dataset.childCard="1"; card.hass=this._hass; main.appendChild(card);
      }
    }).catch(err=>{main.textContent=err.message;});
  }
}
if (!customElements.get("family-hub-shared-card"))
  customElements.define("family-hub-shared-card",FamilyHubSharedCard);
