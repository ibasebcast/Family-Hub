/** Exercise real Family Hub Recipes and Shopping cards without a browser. */
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function loadCard(filename, tag) {
  const source = fs.readFileSync(path.join(__dirname,
    "../custom_components/family_hub/www",filename),"utf8");
  const registry = new Map();
  class Element {
    attachShadow() {
      return this.shadowRoot={
        innerHTML:"",
        querySelector(){return null;},
        querySelectorAll(){return [];},
      };
    }
  }
  const context={
    HTMLElement:Element,
    customElements:{
      get:name=>registry.get(name),
      define:(name,klass)=>registry.set(name,klass),
    },
    window:{customCards:[],confirm:()=>true}, Date,
  };
  vm.runInNewContext(source,context);
  const Card=registry.get(tag);
  assert.ok(Card,tag);
  return new Card();
}

function recipe() {
  return {id:"recipe-1",title:"Generic dinner",servings:4,
    ingredients:[
      {name:"Milk",amount:2,unit:"cup"},
      {name:"Flour",amount:200,unit:"g"},
    ],
    instructions:"Cook carefully.",source_provider:"family"};
}

function setup() {
  const card=loadCard("family-hub-recipes.js","family-hub-recipes-card");
  const requests=[];
  const state={
    recipes:[recipe()],pantry:[{
      id:"pantry-1",name:"Milk",quantity:1,unit:"cup"
    }],meals:[],shopping:[],
  };
  card._hass={
    user:{is_admin:true},
    callWS:async message=>{
      requests.push(message);
      if(message.type==="family_hub/state")return state;
      if(message.type==="family_hub/recipe_checklist")return [
        {index:0,name:"Milk",required:2,unit:"cup",
          in_pantry:1,missing:1,have:false,note:"",uncertain:false},
        {index:1,name:"Flour",required:200,unit:"g",
          in_pantry:0,missing:200,have:false,note:"",uncertain:false},
      ];
      if(message.type==="family_hub/recipe_protein_search")return [];
      if(message.type==="family_hub/recipe_search")return [{
        id:"12345",title:"Generic dish",category:"Pasta",
        area:"International",provider:"TheMealDB"
      }];
      return {success:true};
    },
  };
  card.data=state;
  return {card,requests,state};
}

test("recipe screen includes discovery, saved book, local pantry and mobile layout",()=>{
  const {card}=setup();
  card.render();
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/Find recipes/);
  assert.match(html,/Family recipes/);
  assert.match(html,/Generic dinner/);
  assert.match(html,/data-tab="pantry"/);
  assert.match(html,/@media\(max-width:550px\)/);
});

test("quantity-based pantry and one-off Have it checklist are independent",async()=>{
  const {card,requests,state}=setup();
  await card.choose("recipe-1");
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/Pantry: 1 cup/);
  assert.match(html,/Buy 1 cup/);
  assert.match(html,/data-have="0"/);
  card.overrides["0"]=true;
  await card.recalculate();
  const action=requests.findLast(x=>x.type==="family_hub/recipe_checklist");
  assert.equal(action.overrides["0"],true);
  assert.equal(state.pantry[0].quantity,1);
});

test("missing ingredients go to shopping via backend, not a browser guess",async()=>{
  const {card,requests}=setup();
  await card.choose("recipe-1");
  card.servings=6;
  card.overrides["1"]=true;
  const ok=await card.send("add_recipe_missing_to_shopping",{
    recipe_id:card.recipe.id,servings:card.servings,overrides:card.overrides
  });
  assert.equal(ok,true);
  assert.ok(requests.some(x=>x.type==="family_hub/add_recipe_missing_to_shopping"
    && x.recipe_id==="recipe-1" && x.servings===6 && x.overrides["1"]===true));
});

test("catalog search and import use Home Assistant authenticated WebSocket APIs",async()=>{
  const {card,requests}=setup();
  await card.search("pasta");
  assert.equal(card.results[0].provider,"TheMealDB");
  const ok=await card.send("recipe_import",{provider_id:"12345"});
  assert.equal(ok,true);
  assert.ok(requests.some(x=>x.type==="family_hub/recipe_search" && x.query==="pasta"));
  assert.ok(requests.some(x=>x.type==="family_hub/recipe_import" && x.provider_id==="12345"));
});

test("read-only linked account cannot see recipe/pantry editing controls",()=>{
  const {card}=setup();
  card._hass.user.is_admin=false;
  card.render();
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/Only administrators/);
  assert.doesNotMatch(html,/data-select="recipe-1"/);
  assert.doesNotMatch(html,/id="pantry-form"/);
});

test("external recipe titles and ingredients are safely escaped",async()=>{
  const {card}=setup();
  card.data.recipes[0].title='<img src=x onerror=alert(1)>';
  card.data.recipes[0].ingredients[0].name='<script>unsafe</script>';
  await card.choose("recipe-1");
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/&lt;img/);
  assert.doesNotMatch(html,/<img src=x/);
  assert.doesNotMatch(html,/<script>unsafe/);
});

test("shopping card surfaces optional Bought + Pantry only for measured items",()=>{
  const card=loadCard("family-hub-shopping.js","family-hub-shopping-card");
  // Shopping's normal render binds the Add form. Provide that DOM stub.
  card.shadowRoot.querySelector = selector =>
    selector === "#add" ? {onsubmit:null} : null;
  card.items=[
    {id:"recipe-item",title:"Milk",quantity:"2 cup",
      checked:false,numeric_quantity:2,unit:"cup"},
    {id:"manual-item",title:"Bananas",quantity:"some",checked:false},
    {id:"bought",title:"Butter",quantity:"1 lb",
      checked:true,numeric_quantity:1,unit:"lb"},
  ];
  card.render();
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/data-stock="recipe-item"/);
  assert.doesNotMatch(html,/data-stock="manual-item"/);
  assert.doesNotMatch(html,/data-stock="bought"/);
  assert.match(html,/Bought \+ Pantry/);
});


test("main protein is the primary recipe discovery control",()=>{
  const {card}=setup();
  card.render();
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/What's the main protein\?/);
  assert.match(html,/id="protein-search"/);
  assert.match(html,/name="protein"/);
  for (const protein of ["chicken","beef","pork","turkey","fish",
      "shrimp","salmon","lamb","tofu","eggs","beans"]) {
    assert.match(html,new RegExp('value="'+protein+'"'));
  }
  assert.match(html,/data-main-protein="chicken"/);
  assert.match(html,/data-main-protein="fish"/);
  assert.match(html,/id="search"/); // Existing name search still works.
});


test("selecting main protein sends the expected authenticated API command",async()=>{
  const {card,requests}=setup();
  card._hass.callWS=async message=>{
    requests.push(message);
    if(message.type==="family_hub/recipe_protein_search") return [
      {id:"900",title:"Generic turkey dish",category:"Turkey",
        area:"",provider:"TheMealDB"},
    ];
    if(message.type==="family_hub/state") return card.data;
    return {success:true};
  };
  await card.browseProtein("turkey");
  const sent=requests.find(x=>x.type==="family_hub/recipe_protein_search");
  assert.ok(sent);
  assert.equal(sent.protein,"turkey");
  assert.equal(card.protein,"turkey");
  assert.equal(card.resultMode,"protein");
  assert.equal(card.results[0].id,"900");
  assert.match(card.shadowRoot.innerHTML,/Generic turkey dish/);
  assert.match(card.shadowRoot.innerHTML,/Protein: Turkey/);
  assert.match(card.shadowRoot.innerHTML,/Save recipe/);
});


test("a protein browse and ordinary recipe-name search remain independent",async()=>{
  const {card,requests}=setup();
  card._hass.callWS=async message=>{
    requests.push(message);
    if(message.type==="family_hub/recipe_protein_search") return [];
    if(message.type==="family_hub/recipe_search") return [
      {id:"12345",title:"Named recipe",category:"Pasta",
        area:"",provider:"TheMealDB"},
    ];
    if(message.type==="family_hub/state") return card.data;
    return {};
  };
  await card.browseProtein("tofu");
  assert.match(card.shadowRoot.innerHTML,/No recipes found/);
  await card.search("pasta");
  assert.equal(card.resultMode,"name");
  assert.match(card.shadowRoot.innerHTML,/Named recipe/);
  assert.ok(requests.some(x=>x.type==="family_hub/recipe_search" && x.query==="pasta"));
  assert.ok(requests.some(x=>x.type==="family_hub/recipe_protein_search" && x.protein==="tofu"));
});


test("browser rejects unknown protein identifiers before contacting provider",async()=>{
  const {card,requests}=setup();
  await card.browseProtein("javascript:alert(1)");
  assert.match(card.shadowRoot.innerHTML,/Choose a main protein/);
  assert.doesNotMatch(requests.map(x=>x.type).join(","),/recipe_protein_search/);
});


test("provider recipe result fields are escaped in protein browse results",async()=>{
  const {card}=setup();
  card._hass.callWS=async message=>{
    if(message.type==="family_hub/recipe_protein_search") return [
      {id:"900",title:'<svg onload="alert(1)">',category:"Chicken",
        area:'<script>x</script>',provider:"TheMealDB",
        image:"javascript:alert(1)"},
    ];
    return card.data;
  };
  await card.browseProtein("chicken");
  const html=card.shadowRoot.innerHTML;
  assert.match(html,/&lt;svg/);
  assert.doesNotMatch(html,/<svg onload/);
  assert.doesNotMatch(html,/<script>x/);
  assert.doesNotMatch(html,/src="javascript:/);
});

test("optional pantry ingredient is sent alongside protein and displayed",async()=>{
  const {card,requests}=setup();
  await card.browseProtein("chicken","rice");
  assert.ok(requests.some(x=>x.type==="family_hub/recipe_protein_search" && x.protein==="chicken" && x.ingredient==="rice"));
  assert.match(card.shadowRoot.innerHTML,/Protein: Chicken \+ rice/);
});

test("preferred measurements convert only matching dimensions",()=>{
  const {card}=setup();
  card.data.settings={recipe_weight_unit:"lb",recipe_volume_unit:"ml"};
  assert.equal(card.measure(16,"oz"),"1 lb");
  assert.equal(card.measure(1,"cup"),"236.588 ml");
  assert.equal(card.measure(2,"item"),"2 item");
  assert.equal(card.measure(16,"oz",true),"16 oz");
});

