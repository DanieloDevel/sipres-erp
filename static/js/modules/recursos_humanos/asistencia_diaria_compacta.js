(() => {
  "use strict";
  const norm = v => String(v ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("es-MX").trim();
  const matches = (state, filter) => !filter || state === filter || (filter === "OTROS" && !["COMPLETA","RETARDO","SIN_TRABAJADOR","REGISTRO_INCOMPLETO","FALTA","SALIDA_ANTICIPADA","NO_LABORABLE"].includes(state)) || (filter === "OTROS_DIA" && !["COMPLETA","RETARDO","SIN_TRABAJADOR","REGISTRO_INCOMPLETO","FALTA"].includes(state));
  const labels = {"":"Total",COMPLETA:"Completas",RETARDO:"Retardos",SIN_TRABAJADOR:"Sin trabajador",REGISTRO_INCOMPLETO:"Incompletas",FALTA:"Faltas",OTROS_DIA:"Otros"};
  const fmt = n => n.toLocaleString("es-MX");
  function init(root) {
    const search = root.querySelector("[data-ad-search]"), date = root.querySelector("[data-ad-date]");
    const buttons = [...root.querySelectorAll("[data-ad-filter]")], days = [...root.querySelectorAll("[data-ad-day]")];
    const groups = days.map(day => ({day, rows:[...day.querySelectorAll("[data-ad-row]")].map(row => ({row, state:row.dataset.estado, text:norm(row.dataset.search)}))}));
    const total = Number(root.dataset.adTotal) || 0;
    root.querySelectorAll("[data-ad-ratio]").forEach(el => {const n=Number(el.dataset.adRatio)||0; el.textContent=total?`${(n/total*100).toFixed(1)}%`:"—";});
    let filter = "";
    function apply() {
      const terms = norm(search.value).split(/\s+/).filter(Boolean), selected = date.value;
      let visible=0, eligible=0;
      const counts = Object.create(null); buttons.forEach(b=>counts[b.dataset.adFilter]=0);
      for (const {day,rows} of groups) {
        const validDate = !selected || day.dataset.adDay===selected;
        let n=0;
        const daily=Object.create(null);
        for (const item of rows) {
          const base=validDate && terms.every(t=>item.text.includes(t));
          if(base){eligible++; for(const key of Object.keys(counts)) if(matches(item.state,key)) counts[key]++;}
          const show=base && matches(item.state,filter);
          item.row.hidden=!show;
          if(show){n++;visible++; for(const key of Object.keys(labels)) if(matches(item.state,key)) daily[key]=(daily[key]||0)+1;}
        }
        day.hidden=n===0;
        day.querySelectorAll("[data-ad-daily]").forEach(el=>{const key=el.dataset.adDaily;const count=daily[key]||0;el.textContent=`${labels[key]}: ${fmt(count)}`;el.hidden=!!key&&!count;});
      }
      buttons.forEach(b=>{b.setAttribute("aria-pressed",String(b.dataset.adFilter===filter));b.querySelector("[data-ad-count]").textContent=`(${fmt(counts[b.dataset.adFilter])})`;});
      root.querySelector("[data-ad-live]").textContent=`${fmt(visible)} de ${fmt(total)} registros visibles`;
      root.querySelector("[data-ad-empty]").hidden=visible!==0||total===0;
    }
    buttons.forEach(b=>b.addEventListener("click",()=>{filter=b.dataset.adFilter;apply();}));
    search.addEventListener("input",apply);search.addEventListener("search",apply);date.addEventListener("change",apply);
    root.querySelectorAll("[data-ad-sort]").forEach(button=>button.addEventListener("click",()=>{
      const th=button.closest("th"), table=th.closest("table"), idx=th.cellIndex;
      const asc=th.getAttribute("aria-sort")!=="ascending";
      table.querySelectorAll("th[aria-sort]").forEach(h=>{h.setAttribute("aria-sort","none");h.querySelector("i").className="bi bi-arrow-down-up";});th.setAttribute("aria-sort",asc?"ascending":"descending");button.querySelector("i").className=asc?"bi bi-arrow-up":"bi bi-arrow-down";
      const tbody=table.tBodies[0], rows=[...tbody.rows];
      const val=r=>norm(r.cells[idx].textContent);
      rows.sort((a,b)=>(asc?1:-1)*val(a).localeCompare(val(b),"es-MX",{numeric:true}));
      const fragment=document.createDocumentFragment();rows.forEach(r=>fragment.append(r));tbody.append(fragment);
    }));
    apply();
  }
  document.querySelectorAll("[data-ad-root]").forEach(init);
})();
