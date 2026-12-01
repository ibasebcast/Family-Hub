/** Regression tests for the unified family calendar and wall experience.
 *
 * The exact browser card source runs in a minimal custom-elements environment,
 * not a duplicate renderer. All fixtures are generic and never contain private
 * household names, accounts or devices.
 */
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const code = fs.readFileSync(path.join(__dirname,
  "../custom_components/family_hub/www/family-hub.js"), "utf8");

function makeCard({admin=true,config={},state,external=[]} = {}) {
  const registry = new Map();
  class FakeElement {
    attachShadow() {
      this.shadowRoot = {
        innerHTML:"",
        getElementById() { return {addEventListener() {}}; },
        querySelector() { return {onclick:null}; },
        querySelectorAll(selector) {
          if(selector !== "[data-claim]") return [];
          const matches = [...this.innerHTML.matchAll(
            /<button[^>]*data-claim="([^"]+)"\s+data-assignee="([^"]+)"[^>]*>/g
          )];
          return matches.map(match=>({
            dataset:{claim:match[1],assignee:match[2]},onclick:null,
            disabled:match[0].includes("disabled")
          }));
        },
      };
      return this.shadowRoot;
    }
  }
  const context = {
    HTMLElement:FakeElement, Date,
    customElements:{
      get:name=>registry.get(name),
      define:(name,ctor)=>registry.set(name,ctor),
    },
    window:{customCards:[]},
  };
  vm.runInNewContext(code,context);
  const Card = registry.get("family-hub-overview-card");
  assert.ok(Card);
  const card = new Card();
  card.config = config;
  const requests=[];
  const household = state || {
    members:[
      {id:"one",name:"Member One",role:"child",color:"#318ce7"},
      {id:"two",name:"Member Two",role:"child",color:"#15a77e"},
    ],
    chores:[],
    completions:[],
    transactions:[],
    meals:[],
    shopping:[],
    events:[],
    settings:{currency_name:"Points"},
  };
  card._hass = {
    user:{is_admin:admin},
    states:{"weather.home":{
      state:"partlycloudy",attributes:{
        friendly_name:"Home weather",temperature:69,temperature_unit:"°F",
      },
    }},
    callWS:async message=>{
      requests.push(message);
      if(message.type==="family_hub/state")return household;
      if(message.type==="family_hub/calendar")return external;
      return {success:true};
    },
  };
  card.data = household;
  card.external = external;
  return {card,requests,registry};
}

test("one command center shows calendar, member colors, chores, meals and shopping",()=>{
  const {card}=makeCard();
  card.data.chores.push({
    id:"chore-1",title:"Feed pets",points:7,assignee_ids:["one"],
    recurrence:"daily",
  });
  card.data.meals.push({
    day:card.selectedDay, title:"Family dinner",meal_type:"dinner"
  });
  card.data.shopping.push({id:"shop-1",title:"Bread",checked:false,quantity:"1"});
  card.render();
  const html=card.shadowRoot.innerHTML;
  for(const expected of [
    "Family Hub","Today's chores","Feed pets","Family dinner","Bread",
    "Member One","Member Two","Home weather","week","month","day",
    "Fullscreen",
  ]) {
    assert.ok(html.includes(expected),expected);
  }
  assert.match(html,/--fh-color:#318ce7/);
  assert.match(html,/data-claim="chore-1"/);
  assert.match(html,/data-shop="shop-1"/);
  assert.match(html,/@media\(max-width:550px\)/);
  assert.match(html,/grid-template-columns:minmax\(0,1\.65fr\)/);
});

test("wall mode never renders chore claims or shopping mutations, even for admin",()=>{
  const {card}=makeCard({admin:true,config:{read_only:true}});
  card.data.chores=[{
    id:"chore-1",title:"Generic chore",points:3,
    assignee_ids:["one"],recurrence:"daily"
  }];
  card.data.shopping=[{id:"shop-1",title:"Bread",checked:false}];
  card.render();
  assert.equal(card.readOnly,true);
  assert.match(card.shadowRoot.innerHTML,/Generic chore/);
  assert.doesNotMatch(card.shadowRoot.innerHTML,/data-claim=/);
  assert.doesNotMatch(card.shadowRoot.innerHTML,/data-shop=/);
  assert.doesNotMatch(card.shadowRoot.innerHTML,/Manage household/);
});

test("non-admin view is read-only even without config read_only",()=>{
  const {card}=makeCard({admin:false});
  card.data.chores=[{
    id:"chore-1",title:"Generic chore",points:3,
    assignee_ids:["one"],recurrence:"daily"
  }];
  card.render();
  assert.equal(card.readOnly,true);
  assert.doesNotMatch(card.shadowRoot.innerHTML,/data-claim=/);
});

test("week/month/day navigation and all-day Google events use local dates",()=>{
  const oldTZ=process.env.TZ;
  try {
    process.env.TZ="America/New_York";
    const {card}=makeCard({external:[
      {calendar_id:"calendar.shared",title:"Shared dinner",
        starts_at:"2026-11-24T23:30:00Z",
        ends_at:"2026-11-25T00:30:00Z"},
      {calendar_id:"calendar.shared",title:"School holiday",
        starts_at:"2026-11-25",ends_at:"2026-11-26"},
    ]});
    card._hass.states["calendar.shared"] = {
      state:"on",attributes:{friendly_name:"Shared calendar"}
    };
    card.cursor=new Date(2026,10,24,12);
    card.selectedDay="2026-11-24";
    const events=card.familyEvents();
    assert.equal(card.eventsOn("2026-11-24",events).length,1);
    assert.equal(card.eventsOn("2026-11-25",events).length,1);
    card.view="week";
    assert.equal(card.pageDays().length,7);
    card.shift(1);
    assert.equal(card.selectedDay,"2026-12-01");
    card.view="month";
    assert.equal(card.pageDays().length,42);
    card.selectedDay="2026-11-25";
    card.view="day";
    assert.equal(card.pageDays()[0].getDate(),25);
    card.render();
    assert.match(card.shadowRoot.innerHTML,/All day/);
    assert.match(card.shadowRoot.innerHTML,/School holiday/);
    assert.match(card.shadowRoot.innerHTML,/Shared calendar/);
  } finally {
    if (oldTZ === undefined) delete process.env.TZ;
    else process.env.TZ=oldTZ;
  }
});

test("member filter scopes assigned local events but keeps external calendars",()=>{
  const {card}=makeCard({external:[
    {calendar_id:"calendar.shared",title:"Shared event",
      starts_at:"2026-11-24T16:00:00Z"}
  ]});
  card.data.events=[
    {id:"a",title:"First member",member_ids:["one"],
      starts_at:"2026-11-24T12:00:00Z"},
    {id:"b",title:"Second member",member_ids:["two"],
      starts_at:"2026-11-24T13:00:00Z"},
  ];
  card.filterMember="one";
  assert.deepEqual(Array.from(card.familyEvents(),e=>e.title),[
    "First member","Shared event"
  ]);
});

test("admin can claim a chore through the existing authenticated command",async()=>{
  const {card,requests}=makeCard();
  card.data.chores=[{
    id:"task-1",title:"Generic chore",assignee_ids:["one"],
    points:4,recurrence:"daily"
  }];
  await card.mutate("claim_chore",{chore_id:"task-1",member_id:"one"});
  assert.ok(requests.some(req=>
    req.type==="family_hub/claim_chore" &&
    req.chore_id==="task-1" && req.member_id==="one"
  ));
  assert.ok(requests.some(req=>req.type==="family_hub/calendar"));
});

test("event titles are escaped even when supplied by an external provider",()=>{
  const {card}=makeCard({external:[{
    calendar_id:"calendar.shared",title:"<script>alert(1)</script>",
    starts_at:cardDate(),
  }]});
  card.view="day";
  card.selectedDay=cardDate().slice(0,10);
  card.render();
  assert.match(card.shadowRoot.innerHTML,/&lt;script&gt;/);
  assert.doesNotMatch(card.shadowRoot.innerHTML,/<script>alert/);
});
function cardDate(){
  const d=new Date();
  return [d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),
    String(d.getDate()).padStart(2,"0")].join("-")+"T12:00:00";
}


test("routine checklist and rewards are integrated into the home command center",()=>{
  const {card}=makeCard();
  const day=card.selectedDay;
  card.data.routines=[{
    id:"routine-1",title:"Morning steps",member_ids:["one"],
    steps:[{id:"step-1",title:"Brush teeth"},{id:"step-2",title:"Make bed"}],
  }];
  card.data.routine_completions=[{
    routine_id:"routine-1",step_id:"step-1",member_id:"one",day,
  }];
  card.data.rewards=[{id:"reward-1",title:"Family activity",cost:50}];
  card.render();
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/Today's routines/);
  assert.match(html,/Brush teeth/);
  assert.match(html,/Make bed/);
  assert.match(html,/data-routine="routine-1"/);
  assert.match(html,/Family activity/);
  assert.match(html,/Rewards/);
});

test("authorized wall dashboard shows routines but no completion buttons",()=>{
  const {card}=makeCard({admin:false,config:{read_only:true}});
  card.data.routines=[{
    id:"routine-1",title:"Night routine",member_ids:["one"],
    steps:[{id:"step-1",title:"Prepare tomorrow"}],
  }];
  card.render();
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/Prepare tomorrow/);
  assert.doesNotMatch(html,/data-routine=/);
  assert.doesNotMatch(html,/data-claim=/);
});


test("completed chores show Undo instead of a second Done action",()=>{
  const {card}=makeCard();
  const today=card.selectedDay;
  card.data.chores=[{
    id:"chore-1",title:"Generic chore",points:10,
    assignee_ids:["one"],recurrence:"daily"
  }];
  card.data.completions=[{
    id:"completion-1",chore_id:"chore-1",member_id:"one",
    period:today,status:"approved"
  }];
  card.render();
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/data-undo="completion-1"/);
  assert.match(html,/data-undo-member="one"/);
  assert.match(html,/>Undo<\/button>/);
  assert.match(html,/data-claim="chore-1"/);
});

test("undo sends the exact completion ID to the authenticated API",async()=>{
  const {card,requests}=makeCard();
  await card.mutate("unclaim_chore",{
    completion_id:"completion-1",member_id:"one"
  });
  assert.ok(requests.some(req=>
    req.type==="family_hub/unclaim_chore" &&
    req.completion_id==="completion-1" &&
    req.member_id==="one"
  ));
});

test("an undone completion returns the chore to the active list",()=>{
  const {card}=makeCard();
  const today=card.selectedDay;
  card.data.chores=[{
    id:"chore-1",title:"Generic chore",points:5,
    assignee_ids:["one"],recurrence:"daily"
  }];
  card.data.completions=[{
    id:"completion-1",chore_id:"chore-1",member_id:"one",
    period:today,status:"undone"
  }];
  card.render();
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/data-claim="chore-1"/);
  assert.doesNotMatch(html,/data-undo="completion-1"/);
});

test("read-only wall does not expose Undo even for a completed chore",()=>{
  const {card}=makeCard({admin:true,config:{read_only:true}});
  card.data.chores=[{
    id:"chore-1",title:"Generic chore",points:5,
    assignee_ids:["one"],recurrence:"daily"
  }];
  card.data.completions=[{
    id:"completion-1",chore_id:"chore-1",member_id:"one",
    period:card.selectedDay,status:"approved"
  }];
  card.render();
  assert.doesNotMatch(card.shadowRoot.innerHTML,/data-undo=/);
});
