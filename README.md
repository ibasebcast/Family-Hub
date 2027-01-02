# Family Hub for Home Assistant

Family Hub is an open-source HACS-ready custom integration for managing family
calendars, chores, rewards, routines, rotating schedules, shopping, meals and
per-member Home Assistant room controls and scheduled reminders.

**Stable 0.1.2** is intended for a self-hosted household. Install the numbered release and restart Home Assistant. Existing household data is preserved.

## Family Tablet

Open **Family Tablet** at `/family-hub-tablet/today` from an administrator session.
The tablet has full administrator privileges. Keep it supervised and lock the
device when unattended. Use Family Hub Display for a read-only shared screen.
The new dashboard uses local child profiles and available alarm, lock and
camera entities at first setup. Edit the dashboard in Home Assistant to adjust
the generated pages after changing profiles or devices.

Use **Chores** to assign work, change points or adjust the schedule, and
**Approvals** to review claims. Select a child to see their own tasks and routines.
Shopping, Pantry, Meals, Calendar and Rewards have dedicated shortcuts.

Administrators can call `family_hub.list_chores` for current assignments, member
IDs, routines, reward prices and a four-week preview. Use `family_hub.add_chore`,
`family_hub.edit_chore` (record_id and changes), or `family_hub.change_chore_schedule`
to make updates. Deleting an unused chore requires `family_hub.delete_chore`
with record_id and confirm set to true. Completion history is protected.

## Built-in experiences

Family Hub creates these editable storage-mode Home Assistant dashboards when
its integration is configured. **You do not have to create or paste any YAML.**

- **Family Hub** (`/family-hub/`): An administrator dashboard with household
  overview, calendar, meals, shopping, scheduled reminders, routines,
  custody schedules, rewards,
  approvals, settings, room device assignments and household backup/restore.
- **Family Hub Display** (`/family-hub-wall/`): A read-only shared home
  overview and calendar for a wall tablet. Administrators explicitly authorize
  which Home Assistant accounts may see shared household information.
- **Individual member dashboards** (`/family-hub-member-…/`): My Day with
  chores, point balance, rewards, assigned reminders, daily routine checklist and the member's
  rotation schedule, plus My Room for devices selected in Home Assistant.

New member dashboards are created when members are added or restored from
backup. Existing dashboards, including user-customized layouts, are never
overwritten by Family Hub during later integration loads.

## Unified family command center

The Family Hub **Home** and **Family Hub Display** default views now use one
full-width, responsive calendar-first command center inspired by family calendar
products and chore dashboards, with an original implementation:

- Day/week/month calendar with color-coded local family assignments and selected
  Home Assistant calendars (including Google shared calendars).
- Current date and time, Home Assistant weather, member balances and a
  member filter.
- Today's chore checklist, daily routine steps and progress, reward goals,
  upcoming meals, shopping items and household announcements.
- Fullscreen control for landscape touchscreen/tablet displays.
- The administrator can complete chores, routine steps and shopping items
  directly from Home. The wall display is strictly read-only, even if opened
  by an administrator account.

Existing stock Home/Display layouts installed by
earlier development builds are upgraded in place if they still match the old
bundled layout. A customized view, any other dashboard and all household
storage are left unchanged. For a new installation the unified view is the
default from the start. Other Family Hub views remain available for detailed
editing, planning and approvals.

## Undo an accidental chore completion

On **Family Hub → Home**, find the completed chore under **Today's chores**
and select **Undo**. The individual member's **My Day** card also shows
**Undo** next to claimed chores. This works for chores awaiting approval
and chores that have already been awarded points.

The undone chore becomes claimable again during the same day/week/once
period. If points were awarded, Family Hub creates a balancing negative
transaction using the original awarded amount, keeping the ledger audit
intact even if the chore was edited in the meantime. The previous claim
is marked undone, never erased. The read-only wall display cannot undo
chores; only the administrator or the member authorized for that claim
can use the action.

## Recipes, Pantry and shopping

**Family Hub → Planning → Recipes & Pantry** combines a recipe library with
a remembered pantry inventory and quick ingredient checkboxes:

1. Choose a **Main Protein** (chicken, beef, pork, turkey, fish and seafood,
   shrimp, salmon, lamb, tofu, eggs, or beans) and select **Find recipes**.
   Fast-select buttons are available for common proteins. The provider's
   category/ingredient filters find dishes without relying on matching words
   in their titles. You can still search by recipe name, or create your own
   family recipe with ingredients, quantities, units, servings and instructions.
   Some ingredient filters may produce limited or no matches in TheMealDB.
   Import a result to make it editable and available offline in Family Hub.
2. Under **Pantry**, keep the amount you own for each ingredient. You can edit
   quantities and remove items independently of shopping.
3. Open a saved recipe and choose how many servings to cook. Family Hub scales
   measured ingredients, compares them against pantry stock using compatible
   volume/weight units, and shows which amounts are missing.
4. Tick **Have it** beside any ingredient as a quick one-time correction. The
   quick checkbox does not change remembered pantry quantities. Select
   **Reset quick checks** to recalculate entirely from inventory.
5. Select **Add missing to shopping** to put shortages on the existing shared
   shopping list. Repeating the action cannot duplicate active recipe lines,
   and compatible measurements for the same ingredient are combined.
6. Add a recipe to the Family Hub meal calendar. **Shop the meal plan together**
   calculates the next seven days of planned meals as one batch, using each
   pantry quantity only once, then adds remaining requirements to Shopping.
7. In **Shopping**, ordinary checkboxes mark items as purchased without
   changing pantry inventory. For a measured recipe ingredient, select
   **Bought + Pantry** to mark purchased *and* add that amount to inventory.
   A previously stocked shopping item cannot be stocked twice by accident.

Ingredient names are matched conservatively, without guessing that two
different food names refer to the same thing. Units are converted only within
the same dimension (for example cups/tablespoons or grams/ounces), never
between mass and volume without ingredient density information. Unrecognized
provider measurements such as "to taste" are flagged for manual review.

**Recipe provider and licensing:** TheMealDB's documented key `1` is used
for personal testing of recipe discovery. For a public production deployment,
configure a licensed provider key in the recipe source first. Attribution and original recipe links are retained.
There is no Spoonacular API key storage, Mealie sync, or direct retailer cart
checkout in this build yet. Local recipe, pantry, and shopping operations
work without a network connection; provider search/import does not.

Recipes and pantry are stored in Home Assistant's private Family Hub storage.
The v3→v4 storage migration adds empty recipe/pantry sections without deleting
existing household data, and backups include these records and planned-meal
links. Existing manually customized dashboards are not overwritten.

## Course-based meal planning and measurement preferences

Choose a main protein and optionally select a pantry ingredient or type one.
The development provider intersects its separate protein and ingredient result
sets, so a match requires both filters. Provider ingredient names must match
its catalog; broad names may not include every variety.

Choose preferred weight and volume units in Manage → Settings. The recipe
checklist and pantry display convert compatible measurements without changing
saved quantities. Original units remain available in editors.

Plan recipes by date, meal type and course (main, appetizer, side, dessert,
beverage or other). The Meal planner groups dishes into menus. Each recipe has
its own servings; the existing combined shopping calculation handles every
course and reserves pantry stock only once. Older planned meals are treated as
main courses. Remove linked meal entries before deleting a saved recipe.

### Mark a dish made

Tick **Made it** in the Meal planner after cooking. The planned serving
quantity is used to deduct ingredients from compatible measured pantry
stock. A teaspoon of oregano reduces the measured contents, not an entire
bottle; incompatible container counts and unknown amounts are left alone
and flagged for manual review. Fully depleted pantry entries are removed.
Repeated completion requests do not deduct twice. Unchecking explicitly
restores the recorded deductions. Completed dishes are excluded from
future meal-plan grocery generation.

### Automatic frontend refresh

Once this build is loaded in a browser, the Family Hub frontend watches
the active server revision (integration version and JavaScript hashes).
An open Family Hub dashboard reloads after the updated integration has
registered its resources. Other Home Assistant dashboards are not reloaded.
The first upgrade from a version without the watcher may require one
manual reload; the usual Home Assistant restart still applies to Python
integration updates.

### Integration icon

Home Assistant 2026.3 and later use the bundled Family Hub brand icon in
`custom_components/family_hub/brand/icon.png`. The design is original and
does not use official Home Assistant branding.

## Setup and day-to-day use

After installing the custom repository through HACS, add **Family Hub** under
**Settings → Devices & Services → Add Integration**. Choose a household name.
The integration registers its cards and creates the missing dashboards
automatically. Open Family Hub in the sidebar to configure members and their
features.

On the dashboard's **Manage** tab, configure household members, optional Home
Assistant user links, chore recurrence, optional rotating assignees, reward
costs, calendar entity sources and customizable member room devices. Use the
**Dashboards** management tab only to repair any *missing* dashboards. A repair
never replaces existing layouts.

For a read-only tablet, create or choose a separate Home Assistant user for the
display, then add that user's ID in Family Hub's Settings tab. The wall dashboard
shows only intentionally shared records and calendar data. The wall account
cannot use the administrative mutation API. Its dashboard is hidden from the
sidebar by default but can be accessed at `/family-hub-wall/`.

Chore assignments support once, daily and weekly resets, optional adult approval,
Family Hub point balances and rewards. Rotating assignments switch between
selected members at the configured interval. Routines have independently
tracked daily checklist steps. Home/away status can be updated through a card;
while a member is away, their chore claims and point awards are paused.

Administrators can schedule reminders for the household or individual members.
A native Home Assistant background timer checks due dates and creates
persistent notifications. Stable notification IDs avoid duplicate alerts,
and missed reminders are recovered after Home Assistant restarts.
Linked members can complete reminders assigned to them.

The calendar offers day, week, month and agenda views. Home Assistant calendar
entities, including supported Google Calendar entities, can appear beside
locally created Family Hub events. Calendar access uses Home
Assistant's existing configured calendar integrations and does not require
separate Google credentials in Family Hub.

## Editing existing household items

The redesigned **Manage** dashboard provides item lists with **Edit** and
**Delete** controls. Choose **Save changes** to update a record in place or
**Cancel** to leave it unchanged. Member profiles, chores, rewards, shopping,
meals, local calendar events, announcements, reminders, routines and household
rotations can be modified without deleting and recreating them.

The backend preserves original record IDs, existing point transactions and
chore-completion history. Deletion is blocked if it would orphan financial
or completion records. Routine steps with completed history cannot be removed.
The shopping card also supports quick inline editing.

Updated member profiles and task summaries are optimized for small phones,
while Family Hub uses native Home Assistant colors for light and dark themes.

## Connect a Google shared calendar

1. In **Home Assistant → Settings → Devices & services**, configure
   [Google Calendar](https://www.home-assistant.io/integrations/google/)
   for the account that has access to the shared calendar.
2. Make sure the calendar is visible in Google Calendar and has a
   `calendar.*` entity in Home Assistant. A shared calendar may need to be
   added to **My Calendars** and the Google integration reloaded. Home Assistant
   manages the Google login, permissions and synchronization.
3. Open **Family Hub → Manage → Settings → Connected calendars**. Tick the
   shared calendar and save the settings. You may select several calendars.
4. Open the Family Hub Planning view to see Google/shared events alongside
   locally created Family Hub events, with their source calendar names.

A public/shared Google iCal feed may alternatively be connected through
Home Assistant's [Remote Calendar](https://www.home-assistant.io/integrations/remote_calendar)
integration, which exposes another selectable calendar entity.

**Important:** Family Hub reads connected Google and remote calendar events,
but does not modify them or store Google account credentials. You can edit
Family Hub-created calendar events under **Manage → Organizer**. External
calendar edits happen in Google Calendar or the connected provider.
Calendar sharing must grant the Home Assistant account permission to see the
event details; free/busy-only sharing cannot reveal event titles.

## Safety and compatibility

- Household data is stored in Home Assistant's private storage directory.
  Family Hub never includes household members or personal demo data in its
  distributed code, tests or documentation.
- A family display can be opened only by administrators or accounts explicitly
  approved for wall-display access. Member dashboards are scoped to the linked
  member through the authenticated WebSocket API.
- Dashboard creation uses Home Assistant's live Lovelace collection with
  listener notifications, not direct edits to `.storage`.
- Family Hub serves every bundled JavaScript card and reconciles the Lovelace
  resource list both during integration setup and when its config entry loads.
  Each module URL includes a source-content version to avoid stale browser files.
  On YAML-managed resource installations, Family Hub registers its modules with
  Home Assistant's frontend instead of modifying the read-only YAML resource list.
- HACS updates preserve saved Family Hub household data, settings and existing
  dashboard edits.
- Browser device actions remain subject to Home Assistant permissions.

## If a card says "Custom element doesn't exist"

This means the dashboard was created, but the browser did not load its
JavaScript resource. Update Family Hub from HACS to the latest stable
release, restart Home Assistant so its Python integration is reloaded, then
hard-refresh the browser (Ctrl+Shift+R). No dashboard deletion is needed.

For storage-managed resources, open **Settings → Dashboards → Resources**
and confirm that the `/family_hub_static/` JavaScript modules are listed.
For example, `/family_hub_static/family-hub-manage.js?v=…` and
`/family_hub_static/family-hub-backup.js?v=…` should be registered as
**JavaScript modules**. On YAML-managed resources, integration-owned modules
are loaded through the frontend; there is no automatic YAML file edit.

If the problem persists, check Home Assistant's logs for
`Family Hub Lovelace resources` and confirm that
`/family_hub_static/family-hub-manage.js` returns JavaScript rather than a
404. A missing module is a frontend registration problem, not a reason to
recreate or erase the household.

## Quality gates

GitHub Actions audits every tracked file, runs Python tests, validates all
JavaScript syntax and exercises critical UI flows with Node tests. The
automatic-dashboard tests cover fresh setup, idempotent reloads, new members,
previously customized dashboards, rollback on failures and privacy boundaries.

Automated tests do **not** replace an end-to-end smoke test in a running Home
Assistant instance.

### Chore scheduling and balanced rotations

Open **Family Hub Management > Chores** to choose the household's active
week, interval in weeks, and active weekdays. An interval of 2 is useful
for alternating-week households. Existing chores inherit the schedule unless
you select an independent calendar in their editor.

- **Pause chores** stops all chore claims immediately. A resume date is optional.
- **Resume chores** ends the manual pause. Existing off weeks and skip exceptions remain.
- **Skip this/selected week** suppresses that week without moving future active weeks.
- **Shift forward/back 1 week** moves the recurring household schedule's next active week.
- The four-week preview shows which members are assigned each day. The navigation
  controls change only the preview, not the schedule.

Individual chores can inherit the household calendar, remain available during
off weeks, use a custom weekly interval or weekdays, occur monthly on a selected
date (months without that day are skipped), use specific dates, or follow an
existing custody rotation and household label. Global pause and skip apply
to all calendars. A manual away status still prevents that member claiming
chores; it does not automatically reassign them.

Rotating chores with the same start date, rotation length, and schedule are
balanced by eligibility and point value, with a stable tie-break. Distinct
rotation clocks remain independent. Off days do not advance a chore's rotation.
Previously claimed rotating occurrences remain credited to their original owner.
Existing stored chores, point balances, and completion records are preserved.

The Home Assistant backend is authoritative for daily assignments and rejects
claims outside an active schedule; family, wall and member cards use the same
assignments, and refresh periodically.

## Shared household tablet

For a dedicated non-admin account, use the administrator action
`family_hub.tablet_access` with the Home Assistant user ID and `enabled: true`.
Open **Family Hub · Tablet** at `/family-hub-home/today`. The sidebar entry is
shared, but only administrators and enrolled accounts receive the shared data.
Set enabled to false to revoke access. Enrollment is stored locally outside
household exports.

Anyone using the enrolled account can claim chores and request rewards for
any child, see shared calendars, update shopping and pantry amounts, and plan
meals. Keep approvals and management on the admin dashboard. The Security
tab uses Home Assistant camera permissions and native numeric-code alarm
panels. Configure alarm codes and device permissions at the device or
integration level. Dashboard visibility alone does not secure devices.
