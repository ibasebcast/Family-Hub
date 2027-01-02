/**
 * Family Hub management.
 *
 * All household changes go through authenticated WebSocket commands. Dashboard
 * creation uses Home Assistant's normal storage-mode Lovelace APIs, so users
 * can edit the result in the UI and existing dashboards are never overwritten.
 */
(() => {
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
    ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const ROOM_DOMAINS = new Set([
    "light", "switch", "fan", "cover", "climate", "sensor", "binary_sensor"
  ]);

  class FamilyHubManageCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({mode:"open"});
      this._hass = null;
      this.data = null;
      this.error = "";
      this.notice = "";
      this.tab = "members";
      this.editing = null;
      this.roomMemberId = null;
      this.roomSelected = new Set();
      this.installing = false;
      this.dashboardLinks = [];
    }

    setConfig(config) { this.config = config; if (["chores","rewards"].includes(config?.default_tab)) this.tab = config.default_tab; this.render(); }
    set hass(value) {
      const initial = !this._hass;
      this._hass = value;
      if (initial) this.refresh();
    }
    getCardSize() { return 8; }

    async refresh() {
      try {
        this.data = await this._hass.callWS({type:"family_hub/state"});
        this.error = "";
        const members = this.data.members || [];
        if (!members.some(member => member.id === this.roomMemberId)) {
          this.roomMemberId = members[0]?.id || null;
        }
        // Reflect the persisted device selection after a successful save.
        this.roomSelected = new Set(
          this.data.room_entities?.[this.roomMemberId] || []
        );
      } catch (error) {
        this.error = String(error.message || error);
      }
      this.render();
    }

    async command(type, fields) {
      try {
        await this._hass.callWS({type:"family_hub/" + type, ...fields});
        await this.refresh();
      } catch (error) {
        this.error = String(error.message || error);
        this.render();
      }
    }

    /** Build the room picker from real entities, not hard-coded sample devices. */
    roomEditor(members) {
      if (!members.length) return "<p>Add a household member before assigning room devices.</p>";
      const memberId = this.roomMemberId || members[0].id;
      const selected = this.roomSelected;
      const states = this._hass?.states || {};
      const entityIds = new Set([
        ...Object.keys(states).filter(id => ROOM_DOMAINS.has(id.split(".")[0])),
        ...selected
      ]);
      const rows = [...entityIds].sort((a, b) =>
        (states[a]?.attributes?.friendly_name || a).localeCompare(
          states[b]?.attributes?.friendly_name || b
        )
      ).map(id => {
        const state = states[id];
        const name = state?.attributes?.friendly_name || id;
        return `<label class="device" data-room-label="${esc((name+" "+id).toLowerCase())}">
          <input type="checkbox" data-room-entity="${esc(id)}"
            ${selected.has(id) ? "checked" : ""}>
          <span>${esc(name)}<small>${esc(id)}${state ? "" : " (unavailable)"}</small></span>
        </label>`;
      }).join("");
      return `<form id="room-form">
        <h3>Room devices</h3>
        <p>Choose a member, then select the Home Assistant entities available
          on their room dashboard. Device permissions remain controlled by Home Assistant.</p>
        <label>Member<select id="room-member">
          ${members.map(member => `<option value="${esc(member.id)}"
            ${member.id === memberId ? "selected" : ""}>${esc(member.name)}</option>`).join("")}
        </select></label>
        <label>Find devices<input id="room-search" type="search"
          placeholder="Search by name or entity ID" autocomplete="off"></label>
        <div class="device-list">${rows || "<p>No supported entities available.</p>"}</div>
        <button type="submit">Save room devices</button>
      </form>`;
    }

    /**
     * Make new editable dashboards, never replacing dashboards already owned
     * by Home Assistant. The family dashboard is private to administrators;
     * individual dashboards use backend-permission-scoped member cards.
     */
    async installDashboards() {
      if (this.installing) return;
      this.installing = true;
      this.error = "";
      this.notice = "";
      this.render();
      try {
        const templates = await this._hass.callWS({type:"family_hub/dashboard_templates"});
        const existing = await this._hass.callWS({type:"lovelace/dashboards/list"});
        const paths = new Set(existing.map(item => item.url_path));
        const requested = [templates.family, templates.wall, ...templates.members];
        let created = 0;
        let skipped = 0;
        for (const item of requested) {
          if (paths.has(item.url_path)) {
            skipped++;
            continue;
          }
          const isFamily = item.url_path === "family-hub";
          await this._hass.callWS({
            type:"lovelace/dashboards/create",
            url_path:item.url_path,
            title:item.title,
            icon:item.icon,
            require_admin:isFamily,
            show_in_sidebar:isFamily
          });
          // Only populate a dashboard we just created; never replace edits.
          await this._hass.callWS({
            type:"lovelace/config/save",
            url_path:item.url_path,
            config:item.config
          });
          paths.add(item.url_path);
          created++;
        }
        this.dashboardLinks = requested.map(item => ({
          title:item.title, path:item.url_path
        }));
        this.notice = `Created ${created} dashboard(s); skipped ${skipped} existing dashboard(s).`;
      } catch (error) {
        this.error = String(error.message || error);
      } finally {
        this.installing = false;
        this.render();
      }
    }

    dashboardsEditor() {
      return `<section>
        <h3>Editable Home Assistant dashboards</h3>
        <p>Family Hub creates an administrator dashboard, an optional read-only
          wall-tablet display, and a personal dashboard for every member.
          Authorize display accounts under Settings. Existing dashboards
          retain all user edits.</p>
        <button id="create-dashboards" type="button" ${this.installing ? "disabled" : ""}>
          ${this.installing ? "Creating dashboards…" : "Repair missing dashboards"}
        </button>
        ${this.dashboardLinks.length ? `<ul class="dashboard-links">${this.dashboardLinks.map(
          item => `<li><a href="/${esc(item.path)}/">${esc(item.title)}</a></li>`
        ).join("")}</ul>` : ""}
      </section>`;
    }


    /** Select calendars already connected to Home Assistant, including Google.
     * Google credentials remain managed by Home Assistant, never Family Hub.
     * Preserve unavailable selections so administrators can remove them.
     */
    calendarPicker() {
      const selected = new Set(this.data?.calendar_entities || []);
      const states = this._hass?.states || {};
      const ids = [...new Set([
        ...Object.keys(states).filter(id => id.startsWith("calendar.")),
        ...selected,
      ])].sort((a,b) => (
        states[a]?.attributes?.friendly_name || a
      ).localeCompare(states[b]?.attributes?.friendly_name || b));
      const rows = ids.map(id => {
        const entity = states[id];
        const name = entity?.attributes?.friendly_name || id;
        const provider = this._hass?.entities?.[id]?.platform;
        const source = provider === "google" ? "Google Calendar" :
          provider === "remote_calendar" ? "Remote calendar" :
          provider ? provider.replaceAll("_", " ") : "Home Assistant";
        return `<label class="calendar-option">
          <input type="checkbox" data-calendar-id="${esc(id)}"
            ${selected.has(id) ? "checked" : ""}>
          <span><strong>${esc(name)}</strong>
            <small>${esc(id)} · ${entity ? esc(source) : "Not currently available"}</small>
          </span>
        </label>`;
      }).join("");
      return `<div class="calendar-settings wide">
        <h3>Connected calendars</h3>
        <p class="hint">Select which Home Assistant calendars appear alongside
          Family Hub events. Google calendars shared with your account are
          supported once Home Assistant exposes them as calendar entities.</p>
        <div class="calendar-options">${rows ||
          '<p class="empty">No Home Assistant calendars found. Connect Google Calendar or Remote Calendar first.</p>'}</div>
        <p class="hint">Google access is managed under
          <a href="/config/integrations">Home Assistant Integrations</a>.
          External calendar events are displayed read-only, while Family Hub
          events can be edited under Manage → Organizer.
          <a href="https://www.home-assistant.io/integrations/google/"
             target="_blank" rel="noopener noreferrer">Google Calendar setup</a></p>
      </div>`;
    }

    /** A selected record becomes an inline form, never a separate popup. */
    editRecord(collection, recordId) {
      this.editing = {collection, recordId};
      this.error = "";
      this.notice = "";
      this.render();
    }

    async deleteRecord(collection, recordId) {
      const record = (this.data?.[collection] || [])
        .find(item => item.id === recordId);
      if (!record) return;
      const name = record.title || record.name || collection;
      if (!window.confirm(`Delete "${name}"? This cannot be undone.`)) return;
      if (this.editing?.recordId === recordId) this.editing = null;
      await this.command("delete_record", {collection, record_id: recordId});
    }

    /** Render the editable fields for each persisted record collection. */
    editorFields(collection, record = {}) {
      const members = this.data?.members || [];
      const field = (name, label, value = "", type = "text", required = false) =>
        `<label>${esc(label)}<input name="${esc(name)}" type="${esc(type)}"
          value="${esc(value ?? "")}" ${required ? "required" : ""}></label>`;
      const pick = (name, label, choices, selected = []) =>
        `<label>${esc(label)}<select name="${esc(name)}" multiple size="4">
          ${choices.map(option => `<option value="${esc(option.id)}"
            ${selected.includes(option.id) ? "selected" : ""}>
            ${esc(option.name)}</option>`).join("")}</select></label>`;
      const textarea = (name, label, value = "") =>
        `<label class="wide">${esc(label)}
          <textarea name="${esc(name)}" rows="3">${esc(value)}</textarea></label>`;
      const options = (name, label, choices, current) =>
        `<label>${esc(label)}<select name="${esc(name)}">
          ${choices.map(value => `<option value="${esc(value)}"
            ${value === current ? "selected" : ""}>${esc(value)}</option>`).join("")}
          </select></label>`;
      const memberOptions = (name, label, values) =>
        pick(name, label, members, values || []);
      const dateTime = value => {
        if (!value) return "";
        const d = new Date(value);
        if (Number.isNaN(d.getTime())) return "";
        const two = n => String(n).padStart(2, "0");
        return `${d.getFullYear()}-${two(d.getMonth()+1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
      };

      if (collection === "members") return [
        field("name", "Name", record.name, "text", true),
        options("role", "Role", ["child", "adult"], record.role || "child"),
        field("color", "Color", record.color || "#64748b", "color"),
        field("ha_user_id", "Home Assistant user ID (optional)", record.ha_user_id || ""),
      ].join("");
      if (collection === "chores") return [
        field("title", "Chore", record.title, "text", true),
        field("points", "Points", record.points ?? 0, "number", true),
        options("recurrence", "Repeat", ["daily", "weekly", "once"], record.recurrence || "daily"),
        memberOptions("assignee_ids", "Assign to", record.assignee_ids),
        textarea("description", "Instructions (optional)", record.description || ""),
        `<label class="check"><input type="checkbox" name="approval_required"
          ${record.approval_required ? "checked" : ""}>Requires approval</label>`,
        `<label class="check"><input type="checkbox" name="rotating"
          ${record.rotation_days ? "checked" : ""}>Rotate between selected members</label>`,
        field("rotation_days", "Days per rotation", record.rotation_days || 7, "number"),
        field("rotation_start", "Rotation start", record.rotation_start || this.todayKey(), "date"),
        options("schedule_mode", "Schedule", ["household","always","custom","monthly","dates","custody"],
          record.schedule?.mode || "household"),
        field("schedule_anchor", "Custom schedule: active week", record.schedule?.anchor || this.todayKey(), "date"),
        field("schedule_weeks", "Custom schedule: repeat every X weeks", record.schedule?.weeks || 1, "number"),
        pick("schedule_weekdays", "Custom schedule: active days",
          ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"].map((name,i)=>({id:String(i),name})),
          (record.schedule?.weekdays || [0,1,2,3,4,5,6]).map(String)),
        field("schedule_month_day", "Monthly schedule: day of month", record.schedule?.day_of_month || 1, "number"),
        textarea("schedule_dates", "Specific dates (YYYY-MM-DD, one per line)", (record.schedule?.dates || []).join("\n")),
        `<label>Custody schedule<select name="schedule_custody">
          <option value="">Select a household</option>
          ${(this.data?.rotations || []).flatMap(rotation => rotation.households.map(household => {
            const value = JSON.stringify([rotation.id, household]);
            const selected = rotation.id === record.schedule?.rotation_id && household === record.schedule?.household;
            return `<option value="${esc(value)}" ${selected ? "selected" : ""}>${esc(household)} · ${esc(rotation.starts_on)}</option>`;
          })).join("")}</select></label>`,
      ].join("");
      if (collection === "rewards") return [
        field("title", "Reward", record.title, "text", true),
        field("cost", "Point cost", record.cost ?? 0, "number", true),
        textarea("description", "Description", record.description || ""),
      ].join("");
      if (collection === "shopping") return [
        field("title", "Item", record.title, "text", true),
        field("quantity", "Quantity", record.quantity || "1"),
        field("category", "Category", record.category || "General"),
        `<label class="check"><input type="checkbox" name="checked"
          ${record.checked ? "checked" : ""}>Purchased</label>`,
      ].join("");
      if (collection === "meals") return [
        field("title", "Meal", record.title, "text", true),
        field("day", "Date", record.day || this.todayKey(), "date", true),
        options("meal_type", "Meal type", ["breakfast", "lunch", "dinner", "snack"],
          record.meal_type || "dinner"),
        options("course", "Course", ["main","appetizer","side","dessert","beverage","other"], record.course || "main"),
        textarea("notes", "Notes", record.notes || ""),
      ].join("");
      if (collection === "events") return [
        field("title", "Event", record.title, "text", true),
        field("starts_at", "Starts", dateTime(record.starts_at), "datetime-local", true),
        field("ends_at", "Ends", dateTime(record.ends_at), "datetime-local", true),
        memberOptions("member_ids", "Members (optional)", record.member_ids),
        textarea("notes", "Notes", record.notes || ""),
      ].join("");
      if (collection === "announcements") return [
        field("title", "Title", record.title, "text", true),
        textarea("message", "Message", record.message || ""),
      ].join("");
      if (collection === "reminders") return [
        field("title", "Reminder", record.title, "text", true),
        field("due_at", "When", dateTime(record.due_at), "datetime-local", true),
        memberOptions("member_ids", "Members (none means everyone)", record.member_ids),
        textarea("message", "Details", record.message || ""),
      ].join("");
      if (collection === "routines") return [
        field("title", "Routine", record.title, "text", true),
        memberOptions("member_ids", "Assigned members", record.member_ids),
        textarea("steps", "Checklist steps, one per line",
          (record.steps || []).map(step => step.title).join("\n")),
      ].join("");
      if (collection === "rotations") return [
        field("starts_on", "Start date", record.starts_on, "date", true),
        field("days_per_block", "Days per household", record.days_per_block || 7, "number", true),
        memberOptions("member_ids", "Assigned members", record.member_ids),
        textarea("households", "Households, one per line",
          (record.households || []).join("\n")),
      ].join("");
      return "";
    }

    todayKey() {
      const today = new Date();
      const two = n => String(n).padStart(2, "0");
      return `${today.getFullYear()}-${two(today.getMonth()+1)}-${two(today.getDate())}`;
    }

    /** Convert current form fields to the backend's validated edit schema. */
    collectFields(collection, form, original = {}) {
      const f = form.elements;
      const value = name => f.namedItem(name)?.value || "";
      const selected = name => [...(f.namedItem(name)?.selectedOptions || [])]
        .map(option => option.value);
      const checked = name => Boolean(f.namedItem(name)?.checked);
      const iso = name => {
        const time = new Date(value(name));
        if (Number.isNaN(time.getTime())) throw new Error("Choose a valid date and time");
        return time.toISOString();
      };
      if (collection === "members") return {
        name:value("name").trim(), role:value("role"),
        color:value("color"), ha_user_id:value("ha_user_id").trim() || null,
      };
      if (collection === "chores") {
        const mode = value("schedule_mode") || "household";
        const schedule = {mode};
        if (mode === "custom") Object.assign(schedule, {anchor:value("schedule_anchor"),
          weeks:Number(value("schedule_weeks")), weekdays:selected("schedule_weekdays").map(Number)});
        if (mode === "monthly") schedule.day_of_month = Number(value("schedule_month_day"));
        if (mode === "dates") schedule.dates = value("schedule_dates").split(/\s+/).filter(Boolean);
        if (mode === "custody") {
          if (!value("schedule_custody")) throw new Error("Select a custody household");
          [schedule.rotation_id,schedule.household] = JSON.parse(value("schedule_custody"));
        }
        return {
        title:value("title").trim(), points:Number(value("points")),
        recurrence:value("recurrence"), description:value("description"),
        assignee_ids:selected("assignee_ids"),
        approval_required:checked("approval_required"),
        rotation_days:checked("rotating") ? Number(value("rotation_days")) : null,
        rotation_start:checked("rotating") ? value("rotation_start") : null,
        schedule,
      }; }
      if (collection === "rewards") return {
        title:value("title").trim(), cost:Number(value("cost")),
        description:value("description"),
      };
      if (collection === "shopping") return {
        title:value("title").trim(), quantity:value("quantity"),
        category:value("category"), checked:checked("checked"),
      };
      if (collection === "meals") return {
        title:value("title").trim(), day:value("day"),
        meal_type:value("meal_type"), course:value("course"), notes:value("notes"),
      };
      if (collection === "events") return {
        title:value("title").trim(), starts_at:iso("starts_at"),
        ends_at:iso("ends_at"), member_ids:selected("member_ids"),
        notes:value("notes"),
      };
      if (collection === "announcements") return {
        title:value("title").trim(), message:value("message"),
      };
      if (collection === "reminders") return {
        title:value("title").trim(), due_at:iso("due_at"),
        member_ids:selected("member_ids"), message:value("message"),
      };
      if (collection === "routines") {
        const titles = value("steps").split("\n").map(x => x.trim()).filter(Boolean);
        const previous = original.steps || [];
        const assigned = new Set();
        // Preserve stable step IDs by exact title first, so removing the first
        // line cannot silently rename the second step to the first step's ID.
        // The backend refuses to remove steps with completed history.
        const mapped = titles.map(title => {
          const previousStep = previous.find(step =>
            step.title === title && !assigned.has(step.id));
          if (previousStep) {
            assigned.add(previousStep.id);
            return {id:previousStep.id,title};
          }
          return {title};
        });
        // Remaining unmatched edits may be renames. Bind to their original
        // position only when that identity was not already matched elsewhere.
        mapped.forEach((step,index) => {
          if (step.id) return;
          const candidate = previous[index];
          if (candidate && !assigned.has(candidate.id)) {
            step.id = candidate.id;
            assigned.add(candidate.id);
          }
        });
        return {
          title:value("title").trim(),
          member_ids:selected("member_ids"),
          steps:mapped,
        };
      }
      if (collection === "rotations") return {
        starts_on:value("starts_on"), days_per_block:Number(value("days_per_block")),
        member_ids:selected("member_ids"),
        households:value("households").split("\n").map(x => x.trim()).filter(Boolean),
      };
      throw new Error("Unsupported editing collection");
    }

    async saveEditor(collection, recordId, form) {
      try {
        const original = (this.data?.[collection] || []).find(item => item.id === recordId);
        if (!original) throw new Error("Record not found");
        const changes = this.collectFields(collection, form, original);
        await this._hass.callWS({
          type:"family_hub/edit_record", collection, record_id:recordId, changes
        });
        this.editing = null;
        this.notice = "Changes saved";
        await this.refresh();
      } catch (error) {
        this.error = String(error.message || error);
        this.render();
      }
    }


    adjustments(data) {
      const today = data.chore_schedule_summary?.today || this.todayKey();
      const name = id => data.members?.find(m => m.id === id)?.name || "Unknown";
      const title = id => data.chores?.find(c => c.id === id)?.title || "Archived";
      const choices = (data.chores || []).flatMap(c => c.assignee_ids.map(id =>
        [c.id, id, c.points, c.title + " · " + name(id) + " · " + c.points + " points"]));
      this.creditChoices = choices;
      const claims = (data.completions || []).filter(c =>
        ["pending","approved"].includes(c.status)).reverse();
      const dates = (data.chore_schedule_preview || []).filter(d => d.day >= today &&
        Object.keys(d.assignments).length);
      const when = dates.find(d => d.day === this.tradeDay) || dates[0];
      this.swapChoices = (data.chores || []).filter(c => c.rotation_days &&
        when?.assignments[c.id]?.length === 1 && !claims.some(x => x.chore_id === c.id &&
          x.period === (c.recurrence === "weekly" ? this.weekStart(when.day) : when.day)))
        .map(c => [c.id, when.assignments[c.id][0], c.recurrence,
          c.title + " · " + name(when.assignments[c.id][0]) + " · " + c.recurrence]);
      const options = rows => rows.map((r,i) => `<option value="${i}">${esc(r[3])}</option>`).join("");
      return `<section class="editor"><h3>Corrections & trades</h3>
        <details><summary>Credit missed work</summary>
        <p>Parent override. Uses current points and recurrence, even on a day off.</p>
        <form class="fields" id="credit"><label>Work date<input name="work" type="date" max="${today}" value="${today}" required></label>
        <label>Chore and recipient<select name="choice" required>${options(choices)}</select></label>
        <button>Give credit</button></form></details>
        <details><summary>Strike a claim</summary><p>Weekly periods show the Monday date. Approved points will be reversed.</p>
        <form class="fields" id="strike"><label>Period, chore and member<select name="claim" required>
        <option value="">Select claim</option>${claims.map(c => `<option value="${esc(c.id)}">${esc([c.period,title(c.chore_id),name(c.member_id),c.status].join(" · "))}</option>`).join("")}</select></label>
        <button>Strike claim</button></form></details>
        <details ${this.tradeDay ? "open" : ""}><summary>Trade rotating chores</summary>
        <p>Confirm both children agree. Swap two daily chores for one day or two weekly chores for one week. Points stay with the task.</p>
        <form class="fields" id="swap"><label>Day<select required name="work">${dates.map(d =>
          `<option ${when === d ? "selected" : ""}>${esc(d.day)}</option>`).join("")}</select></label>
        <label>First chore<select name="first" required>${options(this.swapChoices)}</select></label>
        <label>Second chore<select name="second" required><option value="">Select a different owner</option>${options(this.swapChoices)}</select></label>
        <button>Confirm trade</button></form></details></section>`;
    }

    weekStart(key) {
      const date = new Date(key + "T00:00:00Z");
      date.setUTCDate(date.getUTCDate() - (date.getUTCDay()+6)%7);
      return date.toISOString().slice(0,10);
    }

    bindAdjustments(root) {
      const swap = root.querySelector("#swap");
      if (!swap?.elements) return;
      swap.elements.work.onchange = e => { this.tradeDay = e.target.value; this.render(); };
      for (const id of ["credit","strike","swap"]) {
        const form = root.querySelector("#"+id);
        form.onsubmit = async event => {
          event.preventDefault();
          const f = Object.fromEntries(new FormData(form));
          let action, fields, message;
          if (id === "credit") {
            const [chore_id,member_id,expected_points,label] = this.creditChoices[f.choice];
            action = "credit_chore";
            fields = {chore_id,member_id,expected_points,work_date:f.work};
            message = "Approve " + label + " for " + f.work + "?";
          } else if (id === "strike") {
            action = "strike_chore";
            fields = {completion_id:f.claim};
            message = "Reverse this claim? " + form.elements.claim.selectedOptions[0].text;
          } else {
            const [first,first_owner,,a] = this.swapChoices[f.first];
            const [second,second_owner,,b] = this.swapChoices[f.second];
            action = "trade_chores";
            fields = {first,second,first_owner,second_owner,work_date:f.work};
            message = "Swap " + a + " with " + b + " for " + f.work + "?";
          }
          if (!window.confirm(message)) return;
          const button = form.querySelector("button");
          button.disabled = true;
          try { await this.command(action, fields); } finally { button.disabled = false; }
        };
      }
    }

    render() {
      if (!this.shadowRoot) return;
      const data = this.data || {};
      const members = data.members || [];
      const chores = data.chores || [];
      const nav = [
        ["members","Members"], ["chores","Chores"], ["rewards","Rewards"],
        ["organizer","Organizer"], ["schedules","Schedules"],
        ["rooms","Rooms"], ["dashboards","Dashboards"], ["settings","Settings"],
      ];
      const groups = this.tab === "organizer"
        ? [["shopping","Shopping"], ["meals","Meals"], ["events","Events"],
           ["announcements","Announcements"], ["reminders","Reminders"]]
        : this.tab === "schedules"
          ? [["routines","Routines"], ["rotations","Household rotations"]]
          : [["members","Members"],["chores","Chores"],["rewards","Rewards"]]
            .filter(([key]) => this.tab === key);
      const names = new Map(members.map(item => [item.id, item.name]));
      const subtitle = (collection, item) => {
        if (collection === "members") return item.role + (item.ha_user_id ? " · HA linked" : "");
        if (collection === "chores") {
          const people = (item.assignee_ids || []).map(id => names.get(id) || "Member").join(", ");
          return `${item.points || 0} points · ${item.recurrence} · ${people}${item.rotation_days ? " · rotating" : ""}`;
        }
        if (collection === "rewards") return `${item.cost} points`;
        if (collection === "meals") return `${item.day} · ${item.meal_type}`;
        if (collection === "events") return new Date(item.starts_at).toLocaleString();
        if (collection === "reminders") return new Date(item.due_at).toLocaleString();
        if (collection === "shopping") return `${item.quantity || "1"} · ${item.category || "General"}`;
        if (collection === "routines") return `${(item.steps || []).length} steps`;
        if (collection === "rotations") return `${item.days_per_block} days per household`;
        if (collection === "announcements") return item.message || "";
        return "";
      };
      const headline = (collection, item) => item.name || item.title
        || (collection === "rotations" ? (item.households || []).join(" / ") : collection);
      const records = groups.map(([collection, label]) => {
        const list = data[collection] || [];
        return `<section class="record-section">
          <div class="section-heading"><h3>${esc(label)}</h3>
            <span class="count">${list.length}</span></div>
          <div class="records">${list.map(item => `<div class="record">
            ${collection === "members" ? `<span class="avatar"
              style="--member-color:${/^#[0-9a-f]{6}$/i.test(item.color || "") ? item.color : "#64748b"}">
              ${esc((item.name || "?").slice(0,1).toUpperCase())}</span>` : ""}
            <div class="record-main">
              <strong>${esc(headline(collection,item))}</strong>
              <small>${esc(subtitle(collection,item))}</small>
            </div>
            <div class="record-actions">
              <button type="button" class="subtle" data-edit-section="${esc(collection)}"
                data-edit-id="${esc(item.id)}" aria-label="Edit ${esc(headline(collection,item))}">Edit</button>
              <button type="button" class="subtle danger" data-delete-section="${esc(collection)}"
                data-delete-id="${esc(item.id)}" aria-label="Delete ${esc(headline(collection,item))}">Delete</button>
            </div>
          </div>`).join("") || '<p class="empty">Nothing here yet. Use the form below or the Planning dashboard to add items.</p>'}</div>
        </section>`;
      }).join("");
      const selected = this.editing
        ? (data[this.editing.collection] || [])
          .find(item => item.id === this.editing.recordId) : null;
      const editor = selected ? `<section class="editor" id="edit-area">
        <div class="section-heading"><h3>Edit ${esc(headline(this.editing.collection,selected))}</h3>
          <span class="hint">Changes save without recreating the item</span></div>
        <form id="record-editor" class="fields">
          ${this.editorFields(this.editing.collection,selected)}
          <div class="form-actions wide">
            <button type="submit" class="primary">Save changes</button>
            <button type="button" class="subtle" id="cancel-edit">Cancel</button>
          </div>
        </form></section>` : "";
      const canCreate = ["members","chores","rewards"].includes(this.tab);
      const create = canCreate && !selected ? `<section class="editor">
        <div class="section-heading"><h3>Add ${this.tab === "members" ? "member" :
          this.tab === "chores" ? "chore" : "reward"}</h3></div>
        <form id="entry" class="fields">${this.editorFields(this.tab,{})}
          <div class="form-actions wide"><button class="primary" type="submit">
            Add ${this.tab === "members" ? "member" : this.tab === "chores" ? "chore" : "reward"}
          </button></div>
        </form></section>` : "";
      const choreSchedule = data.chore_schedule_summary || {};
      const preview = data.chore_schedule_preview || [];
      const weekIndex = Math.min(this.choreWeekIndex || 0, Math.max(0, Math.ceil(preview.length / 7) - 1));
      const schedulePanel = `${this.tab === "chores" ? this.adjustments(data) : ""}<section class="editor">
        <h3>Chore schedule</h3>
        <p class="hint">Current status: <strong>${esc(choreSchedule.status || "active")}</strong>.
          Pause, skip or shift without changing existing points or completion history.</p>
        <p class="hint">Next household chore day: <strong>${esc(choreSchedule.next_active || "Not scheduled")}</strong></p>
        <form id="chore-schedule-form" class="fields">
          <label>First active week<input type="date" name="anchor" required
            value="${esc(choreSchedule.anchor === "1970-01-05" ? this.todayKey() : choreSchedule.anchor || this.todayKey())}"></label>
          <label>Repeat every (weeks)<input type="number" name="weeks" min="1" max="52" required
            value="${choreSchedule.weeks || 1}"></label>
          <div class="wide"><strong>Active weekdays</strong>
            ${["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].map((label, i) =>
              `<label class="check"><input type="checkbox" name="weekday" value="${i}"
                ${(choreSchedule.weekdays || [0,1,2,3,4,5,6]).includes(i) ? "checked" : ""}>
                ${label}</label>`).join("")}
          </div>
          <div class="form-actions wide"><button type="submit" class="primary">Save schedule</button></div>
        </form>
        <label>Resume date (optional)<input type="date" id="chore-resume-date" value="${esc(choreSchedule.resume_on || "")}"></label>
        <div class="form-actions">
          <button type="button" data-schedule-action="pause" ${choreSchedule.paused ? "disabled" : ""}>Pause chores</button>
          <button type="button" data-schedule-action="resume" ${!choreSchedule.paused ? "disabled" : ""}>Resume chores</button>
          <button type="button" data-schedule-action="skip">Skip ${weekIndex === 0 ? "this" : "selected"} week</button>
          <button type="button" data-schedule-action="backward">Shift back 1 week</button>
          <button type="button" data-schedule-action="forward">Shift forward 1 week</button>
        </div>
        <p class="hint">Skip affects only this week. Shift changes the future recurring schedule.</p>
        <div class="section-heading"><h3>Weekly preview</h3>
          <button type="button" id="chore-week-prev" ${weekIndex === 0 ? "disabled" : ""}>Previous</button>
          <button type="button" id="chore-week-next" ${(weekIndex + 1) * 7 >= preview.length ? "disabled" : ""}>Next</button>
        </div>
        ${preview.slice(weekIndex * 7, weekIndex * 7 + 7).map(day => `<div class="record">
          <strong>${esc(day.day)} · ${esc(day.status)}</strong>
          ${Object.entries(day.assignments).map(([id, ids]) =>
            `<div>${esc(chores.find(chore => chore.id === id)?.title || "Chore")}:
              ${esc(ids.map(memberId => names.get(memberId) || "Member").join(", "))}</div>`).join("")}
        </div>`).join("")}
      </section>`;
      const content = this.tab === "rooms" ? this.roomEditor(members)
        : this.tab === "dashboards" ? this.dashboardsEditor()
        : this.tab === "settings" ? `<section class="editor">
          <h3>Household preferences</h3>
          <form id="settings-form" class="fields">
            <label>Points currency<input name="currency_name" required
              value="${esc(data.settings?.currency_name || "Points")}"></label>
            <label>Recipe weight<select name="recipe_weight_unit">
              ${["original","g","kg","oz","lb"].map(u=>`<option value="${u}" ${u===(data.settings?.recipe_weight_unit||"original")?"selected":""}>${u}</option>`).join("")}</select></label>
            <label>Recipe volume<select name="recipe_volume_unit">
              ${["original","ml","l","cup","tbsp","tsp"].map(u=>`<option value="${u}" ${u===(data.settings?.recipe_volume_unit||"original")?"selected":""}>${u}</option>`).join("")}</select></label>
            ${this.calendarPicker()}
            <label class="wide">Authorized display account IDs
              <input name="display_user_ids"
                value="${esc((data.settings?.display_user_ids || []).join(", "))}"></label>
            <div class="form-actions wide"><button type="submit" class="primary">Save settings</button></div>
          </form>
        </section>`
        : `${this.tab === "chores" ? schedulePanel : ""}${records}${editor}${create}`;

      this.shadowRoot.innerHTML = `<style>
        :host{display:block;color:var(--primary-text-color)}
        *,*::before,*::after{box-sizing:border-box}
        article{background:var(--ha-card-background,var(--card-background-color,#fff));
          border-radius:var(--ha-card-border-radius,18px);padding:clamp(14px,3vw,24px)}
        h2,h3,p{margin-top:0}h2{font-size:1.35rem;letter-spacing:-.025em}
        h3{font-size:1.04rem}small,.hint,.empty{color:var(--secondary-text-color)}
        .intro{display:flex;justify-content:space-between;align-items:start;gap:12px;
          margin-bottom:14px}.intro p{color:var(--secondary-text-color);font-size:.88rem;margin:0}
        .intro strong{display:block;font-size:1.45rem;letter-spacing:-.03em}
        .overview{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));
          gap:8px;margin-bottom:16px}
        .metric{border:1px solid var(--divider-color,#4444);border-radius:12px;
          padding:10px 12px;background:var(--secondary-background-color,#8881)}
        .metric b{font-size:1.35rem;display:block}.metric small{font-size:.75rem}
        nav{display:flex;gap:7px;flex-wrap:wrap;margin:4px 0 18px;padding-bottom:12px;
          border-bottom:1px solid var(--divider-color,#8884)}
        button{font:inherit;border-radius:10px;min-height:38px;padding:8px 12px;
          cursor:pointer;border:1px solid transparent}
        nav button,.subtle{background:var(--secondary-background-color,#8882);
          color:var(--primary-text-color);border-color:var(--divider-color,#8884)}
        nav button[aria-current="true"]{background:var(--primary-color,#03a9f4);
          color:#fff;border-color:var(--primary-color,#03a9f4)}
        .primary,#room-form button[type=submit],#create-dashboards,#refresh{background:var(--primary-color,#03a9f4);
          color:#fff;border-color:var(--primary-color,#03a9f4)}
        .danger{color:var(--error-color,#f66)}
        button:disabled{opacity:.5;cursor:not-allowed}
        .section-heading{display:flex;align-items:baseline;justify-content:space-between;
          gap:8px;margin:8px 0 10px}.section-heading h3{margin:0}
        .count{padding:3px 9px;border-radius:30px;background:var(--secondary-background-color,#8882);
          font-size:.8rem;color:var(--secondary-text-color)}
        .record-section{margin-bottom:18px}
        .records{border:1px solid var(--divider-color,#8884);border-radius:14px;
          overflow:hidden}.record{display:flex;align-items:center;gap:10px;padding:12px 14px;
          border-bottom:1px solid var(--divider-color,#8883)}
        .record:last-child{border-bottom:0}
        .record-main{flex:1;min-width:0}
        .record-main strong{display:block;overflow-wrap:anywhere}
        .record-main small{display:block;font-size:.81rem;margin-top:3px;overflow-wrap:anywhere}
        .record-actions{display:flex;gap:6px;flex-wrap:wrap}
        .record-actions button{min-height:33px;font-size:.83rem;padding:6px 10px}
        .avatar{--member-color:#64748b;background:color-mix(in srgb,var(--member-color) 18%,transparent);
          color:var(--member-color);width:38px;height:38px;flex-shrink:0;border-radius:13px;
          display:grid;place-items:center;font-weight:800}
        .empty{padding:15px;font-size:.86rem;margin:0}
        .editor{padding:16px;border:1px solid var(--divider-color,#8884);
          border-radius:14px;background:var(--secondary-background-color,#8881);margin:14px 0}
        .fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
        label{display:flex;flex-direction:column;gap:6px;font-size:.89rem}
        input,select,textarea{font:inherit;width:100%;min-width:0;max-width:100%;
          background:var(--input-fill,var(--card-background-color,#fff));
          color:var(--primary-text-color);
          border:1px solid var(--divider-color,#8886);border-radius:10px;padding:10px}
        input[type=checkbox]{width:18px;height:18px;flex-shrink:0}
        input[type=color]{height:43px;padding:3px}
        select[multiple]{min-height:88px}textarea{resize:vertical}
        label.wide,.wide{grid-column:1/-1}
        label.check{flex-direction:row;align-items:center}
        .form-actions{display:flex;gap:8px;flex-wrap:wrap}
        .error{color:var(--error-color,#f55)}.success{color:var(--success-color,#4caf50)}
        #room-form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));
          align-items:end;gap:14px}
        #room-form h3,#room-form p,#room-form .device-list,#room-form button{grid-column:1/-1}
        .device-list{max-height:330px;overflow:auto;border:1px solid var(--divider-color,#8884);
          border-radius:12px;padding:4px}
        .device{display:flex;align-items:center;flex-direction:row;gap:10px;
          padding:9px;border-bottom:1px solid var(--divider-color,#8883)}
        .device span{flex:1;min-width:0;overflow-wrap:anywhere}
        .device small{display:block;opacity:.7}.device[hidden]{display:none}
        .calendar-options{border:1px solid var(--divider-color,#8884);
          border-radius:12px;max-height:300px;overflow:auto;padding:6px}
        .calendar-option{display:flex;flex-direction:row;align-items:center;gap:10px;
          padding:9px;border-bottom:1px solid var(--divider-color,#8883)}
        .calendar-option:last-child{border-bottom:0}
        .calendar-option span{flex:1;min-width:0;overflow-wrap:anywhere}
        .calendar-option strong,.calendar-option small{display:block}
        .calendar-option small{color:var(--secondary-text-color)}
        .calendar-settings a{color:var(--primary-color)}
        .dashboard-links li{margin:8px 0}
        .footer{display:flex;justify-content:flex-end;margin-top:16px}
        @media(max-width:520px){
          .fields,#room-form{grid-template-columns:minmax(0,1fr)}
          .record{flex-wrap:wrap}.record-main{min-width:60%}
          .record-actions{width:100%;padding-left:48px}
          .overview{gap:5px}.metric{padding:9px}.metric b{font-size:1.16rem}
          nav button{flex:1 0 auto}
        }
      </style><article>
        <div class="intro"><div><strong>Manage Family Hub</strong>
          <p>People, schedules and household settings</p></div></div>
        <div class="overview">
          <div class="metric"><b>${members.length}</b><small>Members</small></div>
          <div class="metric"><b>${chores.length}</b><small>Chores</small></div>
          <div class="metric"><b>${(data.completions || []).filter(item => item.status === "pending").length}</b>
            <small>Awaiting approval</small></div>
        </div>
        <nav aria-label="Family Hub sections">
          ${nav.map(([key,label]) => `<button type="button" data-tab="${key}"
            aria-current="${this.tab === key}">${label}</button>`).join("")}
        </nav>
        ${this.error ? `<p class="error" role="alert">${esc(this.error)}</p>` : ""}
        ${this.notice ? `<p class="success" role="status">${esc(this.notice)}</p>` : ""}
        ${content}
        <div class="footer"><button id="refresh" type="button">Refresh data</button></div>
      </article>`;

      const root = this.shadowRoot;
      root.querySelectorAll("[data-tab]").forEach(button => {
        button.onclick = () => {
          this.tab = button.dataset.tab;
          this.editing = null;
          this.error = "";
          this.notice = "";
          this.render();
        };
      });
      root.querySelector("#refresh").onclick = () => this.refresh();
      root.querySelectorAll("[data-edit-section]").forEach(button => {
        button.onclick = () => this.editRecord(
          button.dataset.editSection, button.dataset.editId
        );
      });
      root.querySelectorAll("[data-delete-section]").forEach(button => {
        button.onclick = () => this.deleteRecord(
          button.dataset.deleteSection, button.dataset.deleteId
        );
      });
      const editorForm = root.querySelector("#record-editor");
      if (editorForm) editorForm.onsubmit = event => {
        event.preventDefault();
        this.saveEditor(this.editing.collection, this.editing.recordId, editorForm);
      };
      this.bindAdjustments(root);
      const scheduleForm = root.querySelector("#chore-schedule-form");
      if (scheduleForm) {
        scheduleForm.onsubmit = event => {
          event.preventDefault();
          const fields = new FormData(scheduleForm);
          this.command("change_chore_schedule", {
            action:"configure", anchor:fields.get("anchor"), weeks:Number(fields.get("weeks")),
            weekdays:fields.getAll("weekday").map(Number)
          });
        };
        root.querySelectorAll("[data-schedule-action]").forEach(button => {
          button.onclick = () => {
            const action = button.dataset.scheduleAction;
            if (["skip","forward","backward"].includes(action) &&
                !window.confirm("Change the future chore schedule?")) return;
            const until = root.querySelector("#chore-resume-date").value;
            const week_of = preview[weekIndex * 7]?.day;
            this.command("change_chore_schedule", {action,
              ...(action === "pause" && until ? {until} : {}),
              ...(action === "skip" && week_of ? {week_of} : {})});
          };
        });
        root.querySelector("#chore-week-prev").onclick = () => {
          this.choreWeekIndex = Math.max(0, weekIndex - 1); this.render();
        };
        root.querySelector("#chore-week-next").onclick = () => {
          this.choreWeekIndex = weekIndex + 1; this.render();
        };
      }
      const cancel = root.querySelector("#cancel-edit");
      if (cancel) cancel.onclick = () => {
        this.editing = null; this.error = ""; this.render();
      };
      if (this.tab === "dashboards") {
        root.querySelector("#create-dashboards").onclick = () => this.installDashboards();
      }
      if (this.tab === "rooms") {
        const memberControl = root.querySelector("#room-member");
        if (memberControl) {
          memberControl.onchange = () => {
            this.roomMemberId = memberControl.value;
            this.roomSelected = new Set(
              this.data?.room_entities?.[this.roomMemberId] || []
            );
            this.render();
          };
          root.querySelector("#room-search").oninput = event => {
            const query = event.target.value.toLowerCase().trim();
            root.querySelectorAll("[data-room-label]").forEach(row => {
              row.hidden = !row.dataset.roomLabel.includes(query);
            });
          };
          root.querySelectorAll("[data-room-entity]").forEach(box => {
            box.onchange = () => {
              if (box.checked) this.roomSelected.add(box.dataset.roomEntity);
              else this.roomSelected.delete(box.dataset.roomEntity);
            };
          });
          root.querySelector("#room-form").onsubmit = event => {
            event.preventDefault();
            this.command("set_room_entities", {
              member_id:this.roomMemberId,
              entity_ids:[...this.roomSelected]
            });
          };
        }
      }
      const settings = root.querySelector("#settings-form");
      if (settings) settings.onsubmit = event => {
        event.preventDefault();
        const fields = settings.elements;
        const list = name => fields.namedItem(name).value.split(",")
          .map(item => item.trim()).filter(Boolean);
        this.command("update_settings", {
          currency_name:fields.namedItem("currency_name").value.trim(),
          recipe_weight_unit:fields.namedItem("recipe_weight_unit").value,
          recipe_volume_unit:fields.namedItem("recipe_volume_unit").value,
          calendar_entities:[...settings.querySelectorAll("[data-calendar-id]:checked")]
            .map(input => input.dataset.calendarId),
          display_user_ids:list("display_user_ids"),
        });
      };
      const entry = root.querySelector("#entry");
      if (entry) entry.onsubmit = event => {
        event.preventDefault();
        try {
          const payload = this.collectFields(this.tab, entry);
          if (this.tab === "members" && !payload.ha_user_id) delete payload.ha_user_id;
          if (this.tab === "chores" && !payload.rotation_days) {
            delete payload.rotation_days;
            delete payload.rotation_start;
          }
          const commands = {members:"add_member", chores:"add_chore", rewards:"add_reward"};
          this.command(commands[this.tab], payload);
        } catch (error) {
          this.error = String(error.message || error);
          this.render();
        }
      };
    }

  }

  if (!customElements.get("family-hub-manage-card"))
    customElements.define("family-hub-manage-card", FamilyHubManageCard);
  window.customCards = window.customCards || [];
  if (!window.customCards.some(c => c.type === "family-hub-manage-card"))
    window.customCards.push({type:"family-hub-manage-card",
      name:"Family Hub Management",
      description:"Configure the household, room controls and editable dashboards"});
})();
