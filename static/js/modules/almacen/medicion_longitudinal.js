(() => {
    const button = document.getElementById('medicion-agregar');
    const total = document.getElementById('id_medicion-TOTAL_FORMS');
    const rows = document.getElementById('medicion-filas');
    const template = document.getElementById('medicion-fila-vacia');
    if (!button || !total || !rows || !template) return;
    function actualizar() {
        let count=0, nueva=0, usada=0, ped=0, mm=0n;
        for (const row of rows.querySelectorAll('.medicion-fila')) {
            const deleted=row.querySelector('[name$="-DELETE"]');
            row.hidden=Boolean(deleted?.checked);
            if(row.hidden) continue;
            const estado=row.querySelector('[name$="-estado"]')?.value;
            const valor=row.querySelector('[name$="-metraje"]')?.value.trim() || '';
            if(!['NUEVO','USADO','PEDACERIA'].includes(estado)||!/^\d{1,10}(\.\d{1,3})?$/.test(valor)) continue;
            const [entero,dec='']=valor.split('.');
            const n=BigInt(entero)*1000n+BigInt(dec.padEnd(3,'0'));
            if(n<=0n) continue;
            count++; mm+=n;
            if(estado==='NUEVO') nueva++; else if(estado==='USADO') usada++; else ped++;
        }
        const decimal=(mm%1000n).toString().padStart(3,'0').replace(/0+$/,'');
        for(const [id,value] of Object.entries({'long-count':count,'long-new':nueva,'long-used':usada,'long-scrap':ped,'long-total':`${mm/1000n}${decimal?'.'+decimal:''} m`})) {
            const target=document.getElementById(id); if(target) target.textContent=String(value);
        }
    }
    rows.addEventListener('input', actualizar);
    rows.addEventListener('change', actualizar);
    rows.addEventListener('click', e=>{
        const remove=e.target.closest('.long-remove'); if(!remove) return;
        const row=remove.closest('.medicion-fila');
        const del=row.querySelector('[name$="-DELETE"]'); if(del){del.checked=true; actualizar();}
    });
    actualizar();
    button.addEventListener('click', () => {
        const index = Number(total.value);
        if (!Number.isInteger(index) || index < 0 || index >= 100) return;
        const fragment = template.content.cloneNode(true);
        for (const el of fragment.querySelectorAll('[name], [id], [for]')) {
            for (const attribute of ['name', 'id', 'for']) {
                if (el.hasAttribute(attribute)) el.setAttribute(attribute, el.getAttribute(attribute).replaceAll('__prefix__', String(index)));
            }
        }
        rows.appendChild(fragment);
        total.value = String(index + 1);
        button.disabled = index + 1 >= 100;
        actualizar();
    });
})();
