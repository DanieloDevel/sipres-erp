document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("form[data-sipres-confirm='true']").forEach(function (formulario) {
        formulario.addEventListener("submit", function (evento) {
            if (formulario.dataset.sipresConfirmado === "true") {
                return;
            }

            evento.preventDefault();
            const botonEnvio = evento.submitter;

            window.SiPREsModal.confirmar({
                titulo: formulario.dataset.confirmTitle || "Confirmar acción",
                mensaje: formulario.dataset.confirmMessage || "¿Deseas continuar?",
                variante: "warning",
                textoConfirmar: "Confirmar",
                onConfirmar: function () {
                    formulario.dataset.sipresConfirmado = "true";
                    formulario.requestSubmit(botonEnvio || undefined);
                },
            });
        });
    });
});

/* Tabla de materiales / revisión modal AJAX (mismos formularios Django). */
(function () {
 "use strict";
 const page=document.querySelector("[data-almacen-validacion]");
 if(!page)return;
 const modal=document.getElementById("modalRevisionSituacion");
 const content=modal?.querySelector("[data-revision-content]");
 const loading=modal?.querySelector("[data-revision-loading]");
 const tbody=page.querySelector("[data-revision-rows]");
 const input=page.querySelector("[data-revision-search]");
 let currentUrl="", controller=null, busy=false;
 function filter(){
   const query=(input?.value||"").trim().toLocaleLowerCase("es");
   let visible=0;
   tbody.querySelectorAll("[data-revision-row]").forEach(row=>{
     const ok=(row.dataset.revisionSearchText||"").toLocaleLowerCase("es").includes(query);
     row.hidden=!ok;
     if(ok)visible++;
   });
   const label=page.querySelector("[data-revision-counter]");
   if(label)label.textContent=`${visible} de ${tbody.querySelectorAll("[data-revision-row]").length} materiales`;
   const empty=page.querySelector("[data-revision-no-results]");
   if(empty)empty.hidden=visible!==0;
 }
 input?.addEventListener("input",filter);
 function message(msg){
   let box=content.querySelector("[data-revision-error]");
   if(!box){box=document.createElement("div");box.className="alert alert-warning m-3";box.dataset.revisionError="1";content.prepend(box);}
   box.textContent=msg;
 }
 function parseHTML(html){ return new DOMParser().parseFromString(html,"text/html"); }
 function renderReview(html,url){
   const dom=parseHTML(html);
   const wrap=dom.querySelector(".validar-detalle-simple");
   if(!wrap || !wrap.querySelector("form.validar-detalle-form"))throw Error("No fue posible mostrar el formulario de revisión.");
   const node=document.importNode(wrap,true);
   node.classList.add("almacen-revision-enmarcada");
   const result=node.querySelector(".resultado-card");
   const decision=node.querySelector("[data-revision-pregunta]");
   if(result && decision){
     const compare=document.createElement("div");compare.className="almacen-revision-comparacion";
     result.before(compare);compare.append(result,decision);
   }
   content.replaceChildren(node);
   const form=node.querySelector("form.validar-detalle-form");
   form.action=url;
   loading.hidden=true;
   const open=node.querySelector("[data-abrir-ajuste]");
   const details=node.querySelector("[data-revision-ajuste]");
   open?.addEventListener("click",()=>{
       details.classList.add("is-editing");details.open=true;
       node.querySelector("[data-revision-pregunta]")?.classList.add("d-none");
       details.scrollIntoView({behavior:"smooth",block:"start"});
       details.querySelector("select,textarea,input")?.focus({preventScroll:true});
   });
   form.addEventListener("submit",onSubmit);
 }
 async function loadReview(url){
   currentUrl=url;
   controller?.abort();controller=new AbortController();
   loading.hidden=false;content.replaceChildren();
   const response=await fetch(url,{credentials:"same-origin",signal:controller.signal});
   if(!response.ok)throw Error("No se pudo consultar el material. Comprueba tus permisos.");
   renderReview(await response.text(),url);
 }
 async function refreshMain(){
   const response=await fetch(modal.dataset.resumenUrl,{credentials:"same-origin"});
   if(!response.ok)throw Error("No se pudo actualizar el resumen");
   const dom=parseHTML(await response.text());
   const newRows=dom.querySelector("[data-revision-rows]");
   if(!newRows)throw Error("Respuesta de requisición incompleta");
   const newMap=new Map([...newRows.querySelectorAll("[data-revision-row]")].map(el=>[el.id,el]));
   [...tbody.querySelectorAll("[data-revision-row]")].forEach(old=>{
     const incoming=newMap.get(old.id);
     if(!incoming)return;
     old.replaceWith(document.importNode(incoming,true));
     newMap.delete(old.id);
   });
   newMap.forEach(el=>tbody.append(document.importNode(el,true)));
   const current=page.querySelectorAll(".validar-simple-resumen .validar-resumen-item strong");
   const incoming=dom.querySelectorAll(".validar-simple-resumen .validar-resumen-item strong");
   current.forEach((el,i)=>{if(incoming[i])el.textContent=incoming[i].textContent;});
   filter();
 }
 async function onSubmit(event){
   event.preventDefault();
   if(busy)return;
   const form=event.currentTarget,submitter=event.submitter;
   if(!form.reportValidity())return;
   const data=new FormData(form);
   if(submitter?.name)data.set(submitter.name,submitter.value);
   busy=true;
   content.querySelectorAll("button[type='submit']").forEach(b=>b.disabled=true);
   try{
      const resp=await fetch(form.action,{method:"POST",credentials:"same-origin",body:data,redirect:"follow",headers:{"X-Requested-With":"XMLHttpRequest"}});
      if(!resp.ok)throw Error("No se pudo guardar. Revisa los campos y vuelve a intentar.");
      const finalUrl=new URL(resp.url), summary=new URL(modal.dataset.resumenUrl,location.href);
      if(resp.redirected && finalUrl.pathname.replace(/\/$/,"")===summary.pathname.replace(/\/$/,"")) {
         bootstrap.Modal.getOrCreateInstance(modal).hide();
         try { await refreshMain(); }
         catch(e) { console.warn(e); alert("El ajuste fue registrado. Actualiza la pestaña para ver el resultado actualizado."); }
      } else if(finalUrl.pathname===new URL(currentUrl,location.href).pathname) {
         // La validación de diferencias físicas puede volver al formulario.
         const fallback=new URL(currentUrl,location.href);
         const mode=finalUrl.searchParams.get("modo");
         if(mode)fallback.searchParams.set("modo",mode);
         await loadReview(fallback.toString());
         message("El sistema requiere información adicional antes de guardar. Revisa los campos y la observación.");
      } else throw Error("La operación no confirmó su guardado. Revisa la respuesta antes de reintentar.");
   }catch(e){message(e.message||"No se pudo guardar el cambio.");}
   finally {busy=false;content.querySelectorAll("button[type='submit']").forEach(b=>b.disabled=false);}
 }
 document.addEventListener("click",event=>{
   const button=event.target.closest("[data-abrir-revision]");
   if(!button || !page.contains(button))return;
   event.preventDefault();
   const url=button.dataset.revisionUrl;
   modal.querySelector("[data-revision-material]").textContent=button.dataset.material||"Material";
   bootstrap.Modal.getOrCreateInstance(modal).show();
   loadReview(url).catch(e=>{if(e.name==="AbortError")return;loading.hidden=true;content.replaceChildren();message(e.message);});
 });
 modal?.addEventListener("hidden.bs.modal",()=>{controller?.abort();content.replaceChildren();loading.hidden=true;});
})();

/* Consulta longitudinal sin alterar la validación ni reservar material. */
(() => {
 const modal = document.getElementById('modalPresentacionesRequisicion');
 if (!modal) return;
 const body = modal.querySelector('[data-presentaciones-modal-body]');
 let controller;
 document.addEventListener('click', async event => {
   const link = event.target.closest('a[data-presentaciones-requisicion]');
   if (!link || link.closest('.modal') || !window.bootstrap?.Modal || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
   event.preventDefault();
   event.stopPropagation();
   controller?.abort(); controller = new AbortController();
   const signal = controller.signal;
   body.textContent = 'Consultando presentaciones disponibles…';
   bootstrap.Modal.getOrCreateInstance(modal).show();
   try {
     const response = await fetch(link.href, {credentials:'same-origin', signal});
     if (!response.ok) throw Error('No se pudo consultar el inventario.');
     const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
     const content = doc.querySelector('[data-presentaciones-contenido]');
     if (!content) throw Error('No se encontró el inventario solicitado.');
     if (!signal.aborted) body.replaceChildren(document.importNode(content, true));
   } catch (err) {
     if (!signal.aborted) body.textContent = err.message || 'No fue posible consultar el material.';
   }
 }, true);
 modal.addEventListener('hidden.bs.modal', () => { controller?.abort(); body.replaceChildren(); });
})();
