// Family Hub recipe book and pantry. All mutations use HA's authenticated API.
(() => {
  const esc = x => String(x ?? "").replace(/[&<>"']/g, c =>
    ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  // The labels match the server's allowlisted protein filters. No browser
  // URLs, recipe API keys or free-form provider endpoints are constructed.
  const PROTEINS = [
    ["chicken","Chicken"],["beef","Beef"],["pork","Pork"],
    ["turkey","Turkey"],["fish","Fish & seafood"],["shrimp","Shrimp / prawns"],
    ["salmon","Salmon"],["lamb","Lamb"],["tofu","Tofu"],
    ["eggs","Eggs"],["beans","Beans & chickpeas"],
  ];
  const units = ["item","g","kg","oz","lb","ml","l","tsp","tbsp","cup","pint","qt"];
  const unitsHTML = active => units.map(u=>`<option ${u===active?"selected":""}>${u}</option>`).join("");
  const num = n => Number(n).toLocaleString(undefined,{maximumFractionDigits:3});
  // Convert only for display, never rewrite stored measured quantities.
  const measures={
    item:["count",1],g:["mass",1],kg:["mass",1000],
    oz:["mass",28.349523125],lb:["mass",453.59237],
    ml:["volume",1],l:["volume",1000],tsp:["volume",4.92892159375],
    tbsp:["volume",14.78676478125],cup:["volume",236.5882365],
    pint:["volume",473.176473],qt:["volume",946.352946],
  };
  const showMeasure=(amount,unit,settings={})=>{
    const source=measures[unit];
    if (!source) return num(amount)+" "+unit;
    const desired=source[0]==="mass" ? settings.mass_unit||"oz"
      : source[0]==="volume" ? settings.volume_unit||"cup" : "item";
    const target=measures[desired];
    return target&&source[0]===target[0]
      ? num(Number(amount)*source[1]/target[1])+" "+desired
      : num(amount)+" "+unit;
  };


  class FamilyHubRecipesCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({mode:"open"});
      this._hass=null;this.data={recipes:[],pantry:[]};this.tab="recipes";
      this.selected=null;this.servings=4;this.checklist=[];this.overrides={};
      this.editor=null;this.pantryEdit=null;this.results=[];
      this.query="";this.protein="chicken";this.alsoInclude="";this.resultMode="";
      this.error="";this.notice="";this.busy=false;this.seq=0;
    }
    setConfig(config) { this.config=config||{};this.render(); }
    set hass(value) {
      const first=!this._hass;this._hass=value;
      window.familyHubFrontendWatch?.(value);
      if(first)this.refresh();
    }
    getCardSize() {return 12;}
    get recipe() {return (this.data.recipes||[]).find(r=>r.id===this.selected);}
    async refresh() {
      if(!this._hass)return;
      try {
        this.data=await this._hass.callWS({type:"family_hub/state"});
        if(this.selected&&!this.recipe) {this.selected=null;this.checklist=[];}
        this.error="";
      } catch(e) {this.error=String(e.message||e);}
      this.render();
    }
    async send(type, fields, message="Saved") {
      if(this.busy)return false;
      this.busy=true;
      try {
        await this._hass.callWS({type:"family_hub/"+type,...fields});
        this.notice=message;this.error="";
        await this.refresh();return true;
      } catch(e){this.error=String(e.message||e);this.render();return false;}
      finally{this.busy=false;}
    }
    async choose(id) {
      this.selected=id;this.overrides={};this.editor=null;
      this.servings=this.recipe?.servings||4;
      await this.recalculate();
    }
    async recalculate() {
      if(!this.recipe)return;
      const current=++this.seq;
      try {
        const rows=await this._hass.callWS({type:"family_hub/recipe_checklist",
          recipe_id:this.recipe.id,servings:this.servings,overrides:this.overrides});
        if(current!==this.seq)return;
        this.checklist=rows;this.error="";
      }catch(e){if(current!==this.seq)return;this.error=String(e.message||e);}
      this.render();
    }
    startEdit(recipe=null) {
      this.editor={id:recipe?.id||null,title:recipe?.title||"",
        servings:recipe?.servings||4,
        instructions:recipe?.instructions||"",
        ingredients:(recipe?.ingredients||[]).map(x=>({...x}))};
      this.render();
    }
    captureEditor(form) {
      const f=form.elements;
      this.editor.title=f.namedItem("title").value;
      this.editor.servings=Number(f.namedItem("servings").value);
      this.editor.instructions=f.namedItem("instructions").value;
    }
    async saveRecipe(form) {
      this.captureEditor(form);
      const d=this.editor;
      if(!d.title.trim()||!d.ingredients.length||!Number.isInteger(d.servings)||d.servings<1){
        this.error="Provide a recipe name, servings and at least one ingredient";
        this.render();return;
      }
      const payload={title:d.title.trim(),servings:d.servings,
        instructions:d.instructions,ingredients:d.ingredients};
      if(d.id)payload.recipe_id=d.id;
      if(await this.send(d.id?"edit_recipe":"add_recipe",payload,"Recipe saved")){
        this.editor=null;
        if(d.id)await this.choose(d.id);
        else this.render();
      }
    }
    async search(query) {
      this.query=query.trim();if(!this.query)return;
      this.resultMode="name";
      try{
        this.results=await this._hass.callWS({type:"family_hub/recipe_search",
          query:this.query});
        this.error="";this.notice=this.results.length+" recipes found";
      }catch(e){this.results=[];this.error=String(e.message||e);}
      this.render();
    }
    async browseProtein(protein, ingredient=this.alsoInclude) {
      if (!PROTEINS.some(([id])=>id===protein)) {
        this.error="Choose a main protein";this.render();return;
      }
      this.protein=protein;
      this.alsoInclude=String(ingredient||"").trim();
      this.resultMode="protein";
      try {
        this.results=await this._hass.callWS({
          type:"family_hub/recipe_protein_search",
          protein,also_include:this.alsoInclude
        });
        const label=PROTEINS.find(([id])=>id===protein)[1];
        const query=this.alsoInclude ? label+" + "+this.alsoInclude : label;
        this.notice=this.results.length
          ? `${this.results.length} recipes found for ${query}`
          : `No recipes found for ${query} in this provider`;
        this.error="";
      }catch(e){this.results=[];this.error=String(e.message||e);}
      this.render();
    }
    async deleteSavedRecipe(id) {
      const recipe=(this.data.recipes||[]).find(item=>item.id===id);
      if (!recipe) return;
      if (!window.confirm(`Delete saved recipe "${recipe.title}"? Planned meals
keep their dates and titles, but will no longer link to this recipe.`)) return;
      if (await this.send("remove_recipe",{recipe_id:id},"Recipe deleted")) {
        if (this.selected===id) {
          this.selected=null;this.checklist=[];this.editor=null;
        }
        this.render();
      }
    }
    async importMeal(id) {
      if(await this.send("recipe_import",{provider_id:id},"Recipe saved to your book")){
        this.results=[];this.query="";this.render();
      }
    }
    editorHTML() {
      const d=this.editor;if(!d)return "";
      return `<section class="panel"><h3>${d.id?"Edit recipe":"New family recipe"}</h3>
        <form id="recipe-form" class="grid">
          <label>Name<input name="title" required value="${esc(d.title)}"></label>
          <label>Servings<input name="servings" type="number" min="1"
            max="100" value="${d.servings}" required></label>
          <label class="wide">Instructions<textarea name="instructions" rows="4"
            placeholder="Cooking steps…">${esc(d.instructions)}</textarea></label>
          <div class="wide"><strong>Ingredients</strong>
            ${d.ingredients.map((x,i)=>`<div class="line">
              <span>${esc(x.name)} · ${esc(showMeasure(x.amount,x.unit,this.data?.settings))}
                ${x.note?" · "+esc(x.note):""}</span>
              <button class="secondary" type="button" data-drop="${i}">Remove</button>
            </div>`).join("")||'<p class="muted">Add ingredients below.</p>'}
          </div>
          <div class="wide ingredient-add">
            <label>Ingredient<input name="ingredient" placeholder="Name"></label>
            <label>Quantity<input name="amount" type="number" step="any" min=".001" value="1"></label>
            <label>Unit<select name="unit">${unitsHTML(this.data?.settings?.mass_unit||"oz")}</select></label>
            <button type="button" id="add-ingredient" class="secondary">Add ingredient</button>
          </div>
          <div class="actions wide"><button class="primary">Save recipe</button>
            <button class="secondary" type="button" id="cancel-recipe">Cancel</button></div>
        </form></section>`;
    }
    recipesHTML() {
      const recipes=this.data.recipes||[],selected=this.recipe;
      const results=this.results.map(x=>{
        const image=typeof x.image==="string" &&
          /^https:\/\/(?:www\.)?themealdb\.com\/images\/[a-zA-Z0-9_/.%-]+$/.test(x.image)
          ? `<img class="meal-thumb" src="${esc(x.image)}"
              alt="" loading="lazy">` : "";
        const description=[x.category,x.area,x.provider].filter(Boolean).join(" · ");
        return `<div class="line recipe-result">${image}
          <span><strong>${esc(x.title)}</strong>
            <small>${esc(description)}</small></span>
          <button class="secondary" data-import="${esc(x.id)}">Save recipe</button>
        </div>`;
      }).join("");
      return `<section class="panel protein-panel">
        <h3>What's the main protein?</h3>
        <p class="muted">Choose what you're cooking with, then browse dishes
          featuring that protein. Recipes can be saved and used with Pantry.</p>
        <form id="protein-search" class="search protein-search">
          <label class="protein-label">Main protein
            <select name="protein" aria-label="Main protein">
              ${PROTEINS.map(([id,label])=>`<option value="${id}"
                ${id===this.protein?"selected":""}>${esc(label)}</option>`).join("")}
            </select>
          </label>
          <label class="protein-label">Also include (optional)
            <input name="also_include" list="family-hub-pantry-options"
              placeholder="Rice, garlic, tomatoes…"
              value="${esc(this.alsoInclude)}" maxlength="70"
              aria-label="Also include ingredient">
            <datalist id="family-hub-pantry-options">
              ${[...new Set((this.data.pantry||[]).map(x=>x.name))]
                .sort((a,b)=>a.localeCompare(b))
                .map(name=>`<option value="${esc(name)}"></option>`).join("")}
            </datalist>
          </label>
          <button class="primary" type="submit">Find recipes</button>
        </form>
        <div class="protein-chips" aria-label="Quick protein choices">
          ${PROTEINS.slice(0,8).map(([id,label])=>`<button type="button"
            class="secondary" data-main-protein="${id}"
            aria-pressed="${this.protein===id}">${esc(label)}</button>`).join("")}
        </div>
        <h4>Or search by recipe name</h4>
        <form id="search" class="search">
          <input name="query" minlength="2" required
            aria-label="Recipe name" placeholder="e.g. chicken curry"
            value="${esc(this.query)}">
          <button class="secondary" type="submit">Search names</button>
        </form>
        ${this.resultMode ? `<p class="muted" role="status">
          ${this.resultMode==="protein" ?
            "Protein: "+esc(PROTEINS.find(([id])=>id===this.protein)?.[1]||this.protein)
              +(this.alsoInclude?" + "+esc(this.alsoInclude):"")
            : "Name search: "+esc(this.query)} ·
          ${this.results.length} results</p>` : ""}
        ${results ? '<div class="items">'+results+"</div>" :
          this.resultMode && !this.error ? '<p class="muted">No matching recipes in this catalog.</p>' : ""}
        <p class="muted">TheMealDB development catalog. Ingredient filtering
          reflects the provider's listings and may have limited results for
          less common proteins. Imported recipes are fully editable.</p>
      </section>
      <section class="panel"><div class="heading"><h3>Family recipes</h3>
        <button id="new-recipe" class="primary">New recipe</button></div>
        <div class="tiles">${recipes.map(r=>`<div class="recipe-saved">
          <button class="tile" data-select="${esc(r.id)}"
            aria-pressed="${this.selected===r.id}">
            <strong>${esc(r.title)}</strong>
            <small>${r.ingredients.length} ingredients · ${r.servings} servings</small>
          </button>
          <button type="button" class="secondary danger delete-recipe"
            data-delete-recipe="${esc(r.id)}"
            aria-label="Delete saved recipe ${esc(r.title)}">Delete</button>
        </div>`).join("")||'<p class="muted">Find a recipe or add a family favorite.</p>'}
        </div></section>
      <section class="panel"><h3>Shop the meal plan together</h3>
        <p class="muted">Combine recipes across the next 7 days, subtract each
          pantry quantity once, and add just the shortages to Shopping.</p>
        <form id="shop-week" class="search">
          <label>Starting date<input type="date" name="start_date" required></label>
          <button class="secondary" type="submit">Add week's missing ingredients</button>
        </form>
      </section>
      ${this.editorHTML()}
      ${selected&&!this.editor?`<section class="panel">
        <div class="heading"><h3>${esc(selected.title)}</h3>
          <span>${selected.ingredients.length} ingredients</span></div>
        <p class="muted">${selected.source_provider==="themealdb"?"Recipe from TheMealDB":"Family recipe"}
          ${selected.source_url?` · <a href="${esc(selected.source_url)}"
            target="_blank" rel="noopener noreferrer">Original source</a>`:""}</p>
        <div class="actions"><label>Servings<input id="servings" type="number"
          min="1" max="100" value="${this.servings}"></label>
          <button id="reset-checks" class="secondary">Reset quick checks</button>
          <button id="edit-selected" class="secondary">Edit recipe</button>
          <button id="delete-selected" class="secondary danger">Delete</button></div>
        <h4>Ingredients: have it or buy it</h4>
        <div class="items">${this.checklist.map(x=>`
          <label class="line check">
            <input type="checkbox" data-have="${x.index}" ${x.have?"checked":""}>
            <span><strong>${esc(x.name)}</strong>
              <small>${x.note?esc(x.note):esc(showMeasure(x.required,x.unit,this.data?.settings))}
                ${x.in_pantry?" · Pantry: "+esc(showMeasure(x.in_pantry,x.unit,this.data?.settings)):""}</small></span>
            <span class="status">${x.have?"Have it":x.uncertain?"Check measure":
              "Buy "+esc(showMeasure(x.missing,x.unit,this.data?.settings))}</span>
          </label>`).join("")||'<p class="muted">Checking pantry…</p>'}</div>
        <p class="muted">Quick checks affect this recipe only, not stored pantry stock.
          Default weights: ${esc(this.data?.settings?.mass_unit||"oz")};
          liquids: ${esc(this.data?.settings?.volume_unit||"cup")}.
          <a href="/family-hub/manage">Change defaults in Settings</a>.
        </p>
        <button id="add-missing" class="primary">Add missing to shopping</button>
        <form id="plan" class="grid">
          <label>Meal date<input type="date" name="day" required></label>
          <label>Meal type<select name="meal_type">
            <option>dinner</option><option>breakfast</option>
            <option>lunch</option><option>snack</option></select></label>
          <button class="secondary">Add to meal calendar</button>
        </form>
        ${selected.instructions?`<h4>Instructions</h4>
          <p class="instructions">${esc(selected.instructions)}</p>`:""}
      </section>`:""}`;
    }
    pantryHTML() {
      const items=this.data.pantry||[],d=this.pantryEdit;
      return `<section class="panel"><h3>Pantry inventory</h3>
        <p class="muted">Remember measured amounts. Quick checkboxes let you
          correct individual recipes without changing inventory.</p>
        <div class="items">${items.map(x=>`<div class="line">
          <span><strong>${esc(x.name)}</strong><small>
            ${esc(showMeasure(x.quantity,x.unit,this.data?.settings))}</small></span>
          <button class="secondary" data-edit-pantry="${esc(x.id)}">Edit</button>
          <button class="secondary danger" data-remove-pantry="${esc(x.id)}">Remove</button>
        </div>`).join("")||'<p class="muted">Nothing inventoried yet.</p>'}</div>
        <form id="pantry-form" class="grid">
          <label>Ingredient<input name="name" required value="${esc(d?.name||"")}"></label>
          <label>Quantity<input type="number" name="quantity" min="0" step="any"
            value="${d?.quantity??1}" required></label>
          <label>Unit<select name="unit">${unitsHTML(d?.unit||this.data?.settings?.mass_unit||"oz")}</select></label>
          <div class="actions"><button class="primary">Save inventory</button>
          ${d?'<button class="secondary" type="button" id="cancel-pantry">Cancel</button>':""}
          </div></form>
      </section>`;
    }
    render() {
      if(!this.shadowRoot)return;
      const admin=this._hass?.user?.is_admin!==false;
      this.shadowRoot.innerHTML=`<style>
        :host{display:block;color:var(--primary-text-color)}
        *,*::before,*::after{box-sizing:border-box}
        article{background:var(--ha-card-background,var(--card-background-color,#fff));
          padding:clamp(14px,3vw,22px);border-radius:var(--ha-card-border-radius,18px)}
        h2,h3,h4{margin:0 0 12px;letter-spacing:-.025em}
        h2{font-size:1.36rem}h3{font-size:1.12rem}h4{font-size:.98rem}
        .muted,small{color:var(--secondary-text-color);font-size:.82rem;line-height:1.5}
        .heading,.actions,.line{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
        .heading{justify-content:space-between}
        .tabs{display:flex;gap:7px;margin:14px 0}
        button{font:inherit;cursor:pointer;min-height:40px;border:1px solid transparent;
          border-radius:10px;padding:9px 12px}
        .primary{background:var(--primary-color,#03a9f4);color:#fff}
        .secondary,.tabs button,.tile{color:var(--primary-text-color);
          background:var(--secondary-background-color,#8882);
          border:1px solid var(--divider-color,#8884)}
        .tabs button[aria-pressed=true],.tile[aria-pressed=true]{
          outline:2px solid var(--primary-color,#03a9f4)}
        .panel{padding:14px;border:1px solid var(--divider-color,#8884);
          border-radius:14px;margin-top:12px}
        .tiles{display:grid;grid-template-columns:repeat(auto-fit,
          minmax(min(100%,180px),1fr));gap:8px}
        .tile{text-align:left}
        .recipe-saved{display:flex;flex-direction:column;gap:6px;min-width:0}
        .recipe-saved .tile{flex:1}
        .delete-recipe{align-self:flex-start;min-height:32px;font-size:.8rem}
        .protein-search{align-items:end;flex-wrap:wrap}
        .protein-search .protein-label{flex:1 1 190px}
        .tile strong,.tile small{display:block}
        .items{border:1px solid var(--divider-color,#8884);border-radius:12px;
          overflow:hidden;margin:12px 0}
        .line{padding:10px;border-bottom:1px solid var(--divider-color,#8884)}
        .line:last-child{border-bottom:0}
        .line>span{flex:1;min-width:0;overflow-wrap:anywhere}
        .line small{display:block}
        .check input{width:20px;height:20px;flex-shrink:0}
        .status{flex:0 0 auto!important;font-size:.77rem}
        .search{display:flex;gap:8px;margin-top:10px}
        .protein-panel{background:var(--secondary-background-color,#8881)}
        .protein-label{flex:1;min-width:180px;display:flex;flex-direction:column;
          gap:5px;font-size:.86rem;font-weight:650}
        .protein-chips{display:flex;flex-wrap:wrap;gap:7px;margin:12px 0 18px}
        .protein-chips button{min-height:34px;padding:6px 12px;font-size:.8rem}
        .protein-chips button[aria-pressed=true]{border-color:var(--primary-color,#03a9f4)}
        .protein-panel h4{margin-top:15px}
        .meal-thumb{width:60px;height:60px;object-fit:cover;
          border-radius:10px;flex-shrink:0}
        .recipe-result{flex-wrap:nowrap}
        .recipe-result .secondary{flex:0 0 auto}
        .search input{flex:1}
        .grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));
          gap:12px;margin:12px 0;align-items:end}
        .grid label,.actions label{display:flex;flex-direction:column;gap:5px;
          font-size:.85rem}
        .wide{grid-column:1/-1}
        .ingredient-add{display:grid;grid-template-columns:2fr 1fr 1fr auto;
          gap:7px;align-items:end}
        input,select,textarea{font:inherit;box-sizing:border-box;min-width:0;
          width:100%;padding:9px;border-radius:9px;
          border:1px solid var(--divider-color,#8886);
          background:var(--input-fill,var(--card-background-color,#fff));
          color:var(--primary-text-color)}
        textarea{resize:vertical}
        .instructions{white-space:pre-wrap;font-size:.88rem}
        .error,.danger{color:var(--error-color,#f44)}
        .success{color:var(--success-color,#4a4)}
        @media(max-width:550px){.grid,.ingredient-add{grid-template-columns:1fr}
          .line{flex-wrap:wrap}.search{flex-wrap:wrap}.status{margin-left:30px}}
      </style><article>
        <h2>Recipes & Pantry</h2>
        <p class="muted">Cook with what you have, shop for what you need.</p>
        ${this.error?`<p class="error" role="alert">${esc(this.error)}</p>`:""}
        ${this.notice?`<p class="success" role="status">${esc(this.notice)}</p>`:""}
        <nav class="tabs"><button data-tab="recipes"
          aria-pressed="${this.tab==="recipes"}">Recipes</button>
          <button data-tab="pantry" aria-pressed="${this.tab==="pantry"}">Pantry</button>
        </nav>
        ${admin?(this.tab==="recipes"?this.recipesHTML():this.pantryHTML()):
          '<p class="muted">Only administrators can edit recipes and pantry inventory.</p>'}
      </article>`;
      const root=this.shadowRoot;
      root.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>{
        this.tab=b.dataset.tab;this.error="";this.render();
      });
      if(!admin)return;
      const proteinSearch=root.querySelector("#protein-search");
      if(proteinSearch)proteinSearch.onsubmit=e=>{
        e.preventDefault();
        this.browseProtein(
          proteinSearch.elements.namedItem("protein").value,
          proteinSearch.elements.namedItem("also_include").value
        );
      };
      root.querySelectorAll("[data-main-protein]").forEach(button=>{
        button.onclick=()=>this.browseProtein(
          button.dataset.mainProtein,
          proteinSearch?.elements.namedItem("also_include")?.value||this.alsoInclude
        );
      });
      const search=root.querySelector("#search");
      if(search)search.onsubmit=e=>{
        e.preventDefault();this.search(search.elements.namedItem("query").value);
      };
      root.querySelectorAll("[data-import]").forEach(b=>b.onclick=()=>this.importMeal(b.dataset.import));
      root.querySelectorAll("[data-select]").forEach(b=>b.onclick=()=>this.choose(b.dataset.select));
      root.querySelectorAll("[data-delete-recipe]").forEach(button=>{
        button.onclick=()=>this.deleteSavedRecipe(button.dataset.deleteRecipe);
      });
      const newButton=root.querySelector("#new-recipe");
      if(newButton)newButton.onclick=()=>this.startEdit();
      const editor=root.querySelector("#recipe-form");
      if(editor){
        editor.onsubmit=e=>{e.preventDefault();this.saveRecipe(editor);};
        root.querySelector("#cancel-recipe").onclick=()=>{this.editor=null;this.render();};
        root.querySelector("#add-ingredient").onclick=()=>{
          this.captureEditor(editor);
          const f=editor.elements,name=f.namedItem("ingredient").value.trim();
          const amount=Number(f.namedItem("amount").value),unit=f.namedItem("unit").value;
          if(!name||!Number.isFinite(amount)||amount<=0){this.error="Ingredient and quantity required";this.render();return;}
          this.editor.ingredients.push({name,amount,unit});
          this.error="";this.render();
        };
        root.querySelectorAll("[data-drop]").forEach(b=>b.onclick=()=>{
          this.captureEditor(editor);
          this.editor.ingredients.splice(Number(b.dataset.drop),1);this.render();
        });
      }
      const servings=root.querySelector("#servings");
      if(servings)servings.onchange=()=>{
        const n=Number(servings.value);
        if(Number.isInteger(n)&&n>=1&&n<=100){this.servings=n;this.recalculate();}
      };
      root.querySelectorAll("[data-have]").forEach(b=>b.onchange=()=>{
        this.overrides[b.dataset.have]=b.checked;this.recalculate();
      });
      const reset=root.querySelector("#reset-checks");
      if(reset)reset.onclick=()=>{this.overrides={};this.recalculate();};
      const missing=root.querySelector("#add-missing");
      if(missing)missing.onclick=()=>this.send("add_recipe_missing_to_shopping",{
        recipe_id:this.recipe.id,servings:this.servings,overrides:this.overrides
      },"Missing ingredients added to Shopping");
      const edit=root.querySelector("#edit-selected");
      if(edit)edit.onclick=()=>this.startEdit(this.recipe);
      const remove=root.querySelector("#delete-selected");
      if(remove)remove.onclick=()=>this.deleteSavedRecipe(this.selected);
      const week=root.querySelector("#shop-week");
      if(week){
        const d=new Date(),two=n=>String(n).padStart(2,"0");
        week.elements.namedItem("start_date").value=
          `${d.getFullYear()}-${two(d.getMonth()+1)}-${two(d.getDate())}`;
        week.onsubmit=e=>{
          e.preventDefault();
          this.send("add_planned_meals_to_shopping",{
            start_date:week.elements.namedItem("start_date").value, days:7
          },"Missing ingredients for planned meals added to Shopping");
        };
      }
      const plan=root.querySelector("#plan");
      if(plan){
        const d=new Date(),two=n=>String(n).padStart(2,"0");
        plan.elements.namedItem("day").value=`${d.getFullYear()}-${two(d.getMonth()+1)}-${two(d.getDate())}`;
        plan.onsubmit=e=>{
          e.preventDefault();
          this.send("plan_recipe_meal",{recipe_id:this.recipe.id,
            servings:this.servings,day:plan.elements.namedItem("day").value,
            meal_type:plan.elements.namedItem("meal_type").value},
            "Recipe added to the meal calendar");
        };
      }
      const pantryForm=root.querySelector("#pantry-form");
      if(pantryForm)pantryForm.onsubmit=async e=>{
        e.preventDefault();const f=pantryForm.elements;
        const payload={
          name:f.namedItem("name").value.trim(),
          quantity:Number(f.namedItem("quantity").value),
          unit:f.namedItem("unit").value
        };
        if(this.pantryEdit)payload.item_id=this.pantryEdit.id;
        const saved=await this.send(
          this.pantryEdit?"edit_pantry_item":"set_pantry_item",
          payload,"Pantry updated");
        if(saved){this.pantryEdit=null;if(this.selected)await this.recalculate();}
      };
      const cancel=root.querySelector("#cancel-pantry");
      if(cancel)cancel.onclick=()=>{this.pantryEdit=null;this.render();};
      root.querySelectorAll("[data-edit-pantry]").forEach(b=>b.onclick=()=>{
        this.pantryEdit=(this.data.pantry||[]).find(x=>x.id===b.dataset.editPantry);this.render();
      });
      root.querySelectorAll("[data-remove-pantry]").forEach(b=>b.onclick=async()=>{
        const entry=(this.data.pantry||[]).find(x=>x.id===b.dataset.removePantry);
        if(entry&&window.confirm(`Remove "${entry.name}" from pantry?`)){
          if(await this.send("remove_pantry_item",{item_id:entry.id},"Pantry updated")&&this.selected){
            await this.recalculate();
          }
        }
      });
    }
  }
  if(!customElements.get("family-hub-recipes-card"))
    customElements.define("family-hub-recipes-card",FamilyHubRecipesCard);
  window.customCards=window.customCards||[];
  if(!window.customCards.some(c=>c.type==="family-hub-recipes-card"))
    window.customCards.push({type:"family-hub-recipes-card",name:"Family Hub Recipes & Pantry",
      description:"Recipe discovery, inventory and pantry-aware grocery planning"});
})();