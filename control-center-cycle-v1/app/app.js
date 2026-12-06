'use strict';
// Visual prototype with authenticated-loopback GET-only metadata endpoint. No agent invocation or privileged execution. V9 draft writes use isolated endpoint only.
const DEMO_JOBS = [
 {id:'software-factory-acceptance',status:'blocked_review',stages:[{id:'01-plan',status:'completed',attempt_count:1},{id:'02-build',status:'completed',attempt_count:1},{id:'03-review',status:'blocked_review',attempt_count:0}]},
 {id:'repository-quality-check',status:'running',stages:[{id:'01-plan',status:'completed',attempt_count:1},{id:'02-build',status:'running',attempt_count:1},{id:'03-test',status:'pending',attempt_count:0},{id:'04-review',status:'pending',attempt_count:0}]},
 {id:'isolation-validation',status:'completed',stages:[{id:'01-plan',status:'completed',attempt_count:1},{id:'02-build',status:'completed',attempt_count:1},{id:'03-review',status:'completed',attempt_count:1}]},
 {id:'egress-policy-check',status:'completed',stages:[{id:'01-plan',status:'completed',attempt_count:1},{id:'02-build',status:'completed',attempt_count:1},{id:'03-review',status:'completed',attempt_count:1}]},
 {id:'dependency-review',status:'failed',stages:[{id:'01-plan',status:'completed',attempt_count:1},{id:'02-build',status:'failed',attempt_count:2}]},
 {id:'documentation-update',status:'completed',stages:[{id:'01-plan',status:'completed',attempt_count:1},{id:'02-build',status:'completed',attempt_count:1},{id:'03-review',status:'completed',attempt_count:1}]}
];
const NODES = [
 {id:'plan',name:'Planificación',subtitle:'Objetivos y alcance',icon:'◇',description:'Descompone el objetivo en entregables y establece criterios de aceptación. No ejecuta operaciones sobre proyectos reales.',inputs:'Objetivo + restricciones',outputs:'Plan de trabajo',status:'completed'},
 {id:'build',name:'Construcción',subtitle:'Agente de desarrollo',icon:'⌘',description:'Implementación controlada en un entorno desechable. En una versión operativa necesitará permisos explícitos y límites de recursos.',inputs:'Plan aprobado',outputs:'Archivos y cambios',status:'running'},
 {id:'test',name:'Validación',subtitle:'Calidad y pruebas',icon:'✓',description:'Ejecuta validaciones independientes sobre los resultados, conserva evidencias y bloquea entregas inválidas.',inputs:'Cambios propuestos',outputs:'Informe de calidad',status:'pending'},
 {id:'review',name:'Revisión',subtitle:'Inspección humana',icon:'⬡',description:'Presenta diffs, pruebas y decisiones pendientes. Un bloqueo no equivale automáticamente a una solicitud de aprobación.',inputs:'Informe y diff',outputs:'Entrega revisada',status:'pending'}
];
const labels = {paused:"Pausado",in_progress:"En curso",queued:"En cola",completed:'Completado',running:'En progreso',blocked_review:'Bloqueado',failed:'Fallido',pending:'Pendiente',unknown:'Desconocido',started:'Inicio registrado',paused_quota:'Pausado (cuota)',paused_error:'Pausado (error)',retry_pending:'Reintento pendiente',interrupted:'Interrumpido'};
const $=s=>document.querySelector(s);
const $$=s=>[...document.querySelectorAll(s)];
const create=(tag,cls='',text='')=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined&&text!==null)el.textContent=String(text);return el;};
let snapshotTime='';
let jobs=structuredClone(DEMO_JOBS),source='demo',selected=1,focusedJob=null,explicitFocus=false,fixtureFlow=null,zoom=1,playing=false,animAllowed=!matchMedia('(prefers-reduced-motion: reduce)').matches,toastTimer;
function toast(msg){const el=$('#toast');el.textContent=msg;el.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove('show'),3500)}
let queueFresh=true,queueTimer=null;
function liveLabel(stage){
 const t=stage.telemetry;
 if(!t)return labels[stage.status]||labels.unknown;
 if(!queueFresh||t.status==='stale')return 'Telemetría obsoleta';
 if(t.status==='finished')return 'Llamada finalizada · validación pendiente';
 if(t.seconds_since_progress>=t.warning_limit)return 'Silencio observado';
 return t.distinct_progress_events>0?'Actividad observada':'Esperando eventos';
}
function telemetryDetails(inner,m){
 const t=m.telemetry;
 if(!t)return;
 inner.append(create('div','inspect-label','WATCHDOG · OBSERVACIÓN'));
 const values=[['Estado de telemetría',liveLabel(m)],['Tiempo de llamada',t.elapsed_seconds+' s'],['Sin progreso observado',t.seconds_since_progress+' / '+t.idle_limit+' s'],['Eventos distintos',t.distinct_progress_events],['Eventos repetidos',t.repeated_events],['Avisos de silencio',t.silence_warnings],['Límite de emergencia',t.hard_limit+' s'],['Última muestra',new Date(t.updated_utc).toLocaleTimeString()],['Motivo de parada',({'OBSERVABLE_IDLE_LIMIT':'Inactividad observable','EMERGENCY_WALL_LIMIT':'Límite de emergencia','OUTPUT_LIMIT':'Límite de salida'})[t.stop_reason]||'No registrado']];
 for(const [k,v] of values){const row=create('div','inspect-row');row.append(create('span','',k),create('strong','',v));inner.append(row)}
}
function activeNodes(){if(fixtureFlow)return fixtureFlow; if(!focusedJob)return source==='queue'?[]:NODES;const stageNames={'01-plan':'Planificación','02-build':'Construcción','03-test':'Validación','03-review':'Revisión','04-review':'Revisión'};return focusedJob.stages.map((s,i)=>({id:s.id,name:({developer:'Developer',reviewer:'Reviewer'})[s.role]||stageNames[s.id]||s.id,subtitle:source==='queue'?liveLabel(s):labels[s.status]||labels.unknown,icon:icon(s.status),description:source==='queue'?'Metadatos observados del runtime. Un inicio registrado no acredita un proceso activo.':'Estado observado en una captura de Night Factory.',inputs:'No disponibles en la proyección',outputs:'No disponibles en la proyección',status:s.status,attempt_count:s.attempt_count,observed:true,real:source==='queue',metadata:s}))}
function openJobFlow(id){const job=jobs.find(j=>j.id===id);if(!job||!job.stages.length)return;playing=false;fixtureFlow=null;focusedJob=job;explicitFocus=true;selected=0;zoom=1;syncFlowContext();navigate('workflows');layoutNodes()}
function syncFlowContext(){
 const tag=$('#flowContext'), warning=$('#flowWarning'),btn=$('#simulateFlow');
 const pill=$('[data-view="workflows"] .nav-pill');pill.textContent=source==='queue'?'REAL':source==='demo'?'DEMO':'DATOS';
 $('#demoFlow').textContent=source==='queue'?'◇ Trabajo prioritario':'◇ Ver demo';
 if(fixtureFlow){tag.textContent='ENGINE LAB / SIMULACIÓN AISLADA';warning.textContent='Resultados de un ejecutor original con adaptador sintético. No son trabajo de agentes reales ni actividad de la cola.';}
 else if(focusedJob){tag.textContent=`${source==='queue'?'COLA REAL':source==='installed'?'ESTADO INSTALADO':'CAPTURA IMPORTADA'} / ${focusedJob.id}`;warning.textContent=source==='queue'?`Cola: ${focusedJob.queue_state==='accepted'?'Aceptado':labels[focusedJob.status]||labels.unknown} · ${focusedJob.verified?'Verificación independiente registrada: PASS':'Verificación independiente no confirmada'} · Solo lectura`:'Etapas observadas en una captura, no es seguimiento en directo. No se pueden aprobar ni ejecutar trabajos.';}
 else if(source==='queue'){tag.textContent='COLA REAL / SIN TRABAJOS';warning.textContent='No hay trabajos registrados.';}
 else{tag.textContent='SOFTWARE FACTORY / DEMOSTRACIÓN';warning.textContent='Simulación visual únicamente. La reproducción no ejecuta agentes, comandos ni tareas.';}
 if(source==='queue'&&!queueFresh&&!fixtureFlow)warning.textContent='Cola no disponible; última observación, no actualizada.';
 btn.disabled=Boolean(focusedJob||fixtureFlow||source==='queue');btn.title=btn.disabled?'Animación deshabilitada en resultados de solo lectura':'';
}
function showFixtureFlow(report){
 if(report?.status!=='COMPLETED_FIXTURE'||report.agent_executed!==false||report.production_queue_accessed!==false||!Array.isArray(report.adapter_calls)||!Array.isArray(report.commits)||report.adapter_calls.length!==2||report.stages_completed!==2||report.commits.length!==2)throw Error('INVALID_FIXTURE_PROJECTION');
 const expected=['prepare','review'];
 const projected=report.adapter_calls.map((item,i)=>{
  if(item.stage!==expected[i]||report.commits[i]!==expected[i]||!Number.isSafeInteger(item.attempt)||item.attempt<0)throw Error('INVALID_FIXTURE_STAGE');
  return {id:item.stage,name:item.stage,subtitle:'Commit verificado · Simulación',icon:'✓',description:'Etapa procesada por execute_queue() archivado con adaptador simulado en directorios temporales. No se utilizó ningún modelo.',inputs:'Trabajo sintético de prueba',outputs:'Commit verificado (sintético)',status:'completed',attempt_count:item.attempt,observed:true,fixture:true};
 });
 fixtureFlow=projected;focusedJob=null;explicitFocus=false;selected=0;zoom=1;syncFlowContext();navigate('workflows');
 layoutNodes();requestAnimationFrame(layoutNodes);
}
function navigate(view){$$('.view').forEach(e=>e.classList.toggle('active',e.id==='view-'+view));$$('.nav').forEach(e=>e.classList.toggle('active',e.dataset.view===view));$('#crumbTitle').textContent=({overview:'Overview',workflows:'Workflow Studio',jobs:'Trabajos',reviews:'Revisiones',activity:'Actividad',settings:'Configuración',drafts:'Preparar trabajo'})[view];if(view==='workflows')requestAnimationFrame(layoutNodes);}
$$('.nav').forEach(btn=>btn.addEventListener('click',()=>navigate(btn.dataset.view)));
function statusPill(status){return create('span','status '+(labels[status]?status:''),labels[status]||labels.unknown)}
function icon(status){return status==='completed'?'✓':['running','started'].includes(status)?'◌':status==='blocked_review'?'!':status==='failed'?'×':'·'}
function itemInfo(job){return source==='queue'?`${job.attempts||0} intento(s) · ${job.queue_state==='queued'?'En espera':job.queue_state==='running'?'En ejecución':job.queue_state==='accepted'?'Aceptado':'Requiere revisión'}`:`${job.stages.filter(s=>s.status==='completed').length} / ${job.stages.length} etapas`}
function showStats(){const counts=Object.groupBy?Object.groupBy(jobs,x=>x.status):null;const n=s=>counts?(counts[s]||[]).length:jobs.filter(j=>j.status===s).length;$('#statTotal').textContent=String(jobs.length).padStart(2,'0');$('#statComplete').textContent=String(n('completed')).padStart(2,'0');$('#statActive').textContent=String(n('running')+n('in_progress')).padStart(2,'0');$('#statQueued').textContent=String(n('queued')).padStart(2,'0');$('#statBlocked').textContent=String(n('blocked_review')+n('failed')+n('paused')).padStart(2,'0');$('#attentionCount').textContent=n('blocked_review')+n('failed')+n('paused')}
function renderAttention(){
 const list=$('#attentionList');list.replaceChildren();
 const alerts=[];
 if(source==='queue'&&!queueFresh)alerts.push(['Cola local','Conexión perdida · datos anteriores','No se confirma actividad actual']);
 for(const job of jobs){
  if(['blocked_review','failed','paused'].includes(job.status))alerts.push([job.id,'Requiere revisión · sin autorización para reintentar',itemInfo(job)]);
  if(source==='queue'&&job.queue_state==='running'&&queueFresh){
   for(const stage of job.stages){
    const t=stage.telemetry;
    if(t&&t.status!=='finished'&&(t.status==='stale'||t.seconds_since_progress>=t.warning_limit))alerts.push([job.id,liveLabel(stage),stage.id+' · '+t.seconds_since_progress+' s sin progreso en la última muestra']);
   }
  }
 }
 $('#attentionCount').textContent=String(alerts.length);
 if(!alerts.length)list.append(create('p','inspect-description','Sin bloqueos ni avisos registrados en los metadatos cargados.'));
 for(const [id,message,detail] of alerts){const row=create('div','attention-item'),info=create('div');info.append(create('strong','',id),create('p','',message),create('small','',detail));row.append(create('div','attention-symbol','!'),info);list.append(row)}
}
function renderTimer(){
 const el=$('#queueTimer');if(source!=='queue'){el.textContent='Temporizador: no consultado en este modo';return}
 if(!queueFresh||!queueTimer){el.textContent='Temporizador: estado desconocido';return}
 const names={active:'Activo',inactive:'Inactivo',failed:'Fallido',activating:'Activándose',deactivating:'Desactivándose',unknown:'Desconocido'};
 const next=queueTimer.next_utc;
 el.textContent='Temporizador: '+(names[queueTimer.state]||'Desconocido')+' · Próximo ciclo: '+(next&&Number.isFinite(Date.parse(next))?new Date(next).toLocaleString():'No disponible')+' · No garantiza inicio del encargo';
}
function renderRecent(){const root=$('#recentJobs');root.replaceChildren();jobs.slice(0,4).forEach(job=>{const row=create('div','job-row');row.setAttribute('role','button');row.tabIndex=0;const name=create('div');name.append(create('div','job-name',job.id),create('div','job-sub',source==='demo'?'Trabajo ilustrativo · Demo':source==='installed'?'Estado instalado · Solo lectura':source==='queue'?'Cola autónoma · Estado real':'Captura importada · Solo lectura'));row.append(name,statusPill(job.status),create('div','stage-count',itemInfo(job)));row.addEventListener('click',()=>{navigate('jobs');expandJob(job.id)});row.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();navigate('jobs');expandJob(job.id)}});root.append(row)})}
function renderJobs(){const root=$('#jobsList');root.replaceChildren();let q=$('#jobSearch').value.toLowerCase(),s=$('#statusFilter').value;const filtered=jobs.filter(j=>j.id.toLowerCase().includes(q)&&(s==='all'||j.status===s));if(!filtered.length){root.append(create('div','job-detail','No se han encontrado trabajos.'));return}filtered.forEach(job=>{const row=create('div','list-job');row.tabIndex=0;row.setAttribute('role','button');row.setAttribute('aria-expanded','false');const n=create('div');n.append(create('div','job-name',job.id),create('div','job-sub',source==='demo'?'Datos ilustrativos':source==='installed'?'Estado instalado · No en directo':source==='queue'?'Cola autónoma · Estado real':'Snapshot importado · Sin ejecución'));row.append(n,statusPill(job.status),create('span','stage-count',itemInfo(job)),create('span','','⌄'));const detail=create('div','job-detail');detail.hidden=true;detail.append(create('div','panel-kicker','ETAPAS REGISTRADAS'));const stages=create('div','detail-stages');job.stages.forEach(st=>{const cell=create('div','detail-stage');cell.append(create('strong','',st.id),create('small','',(source==='queue'?liveLabel(st):labels[st.status]||labels.unknown)+' · '+(st.attempt_count??'Desconocido')+' intento(s)'));stages.append(cell)});detail.append(stages);if(source==='queue'){
  detail.firstChild.textContent=job.stages.length?'ETAPAS REALES REGISTRADAS':'ETAPAS NO DISPONIBLES';
  if(job.queue_state==='queued')detail.append(create('p','footnote','Disponible desde: '+(job.not_before?new Date(job.not_before).toLocaleString():'Desconocido')+' · Espera de turno y temporizador.'));
  const reportBtn=create('button','btn ghost','Ver RESULTADO.md');reportBtn.type='button';reportBtn.style.marginTop='13px';
  reportBtn.disabled=!job.has_report;reportBtn.addEventListener('click',()=>openQueueReport(job.id));detail.append(reportBtn);
 }if(job.stages.length){const openFlow=create('button','btn ghost','Visualizar etapas →');openFlow.type='button';openFlow.style.marginTop='13px';openFlow.addEventListener('click',()=>openJobFlow(job.id));detail.append(openFlow);}const toggle=()=>{detail.hidden=!detail.hidden;row.setAttribute('aria-expanded',String(!detail.hidden))};row.addEventListener('click',toggle);row.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();toggle()}});root.append(row,detail)})}
function expandedJobs(){return $('.list-job[aria-expanded="true"] .job-name').map(el=>el.textContent)}
function restoreExpanded(ids){for(const row of $('.list-job'))if(ids.includes(row.querySelector('.job-name')?.textContent)&&row.getAttribute('aria-expanded')!=='true')row.click()}
function expandJob(id){$('#jobSearch').value=id;$('#statusFilter').value='all';renderJobs();const row=$('.list-job');if(row)row.click()}
function renderReviews(){const root=$('#reviewsList');root.replaceChildren();const arr=jobs.filter(j=>['blocked_review','failed','paused'].includes(j.status)||(source==='queue'&&j.stages.some(st=>st.review)));if(!arr.length){const card=create('div','panel review-card');card.append(create('h2','','Sin incidencias registradas'),create('p','','No hay bloqueos ni fallos en los metadatos actuales.'));root.append(card);return}arr.forEach(job=>{const card=create('div','panel review-card');card.append(statusPill(job.status),create('h2','',job.id),create('p','',`Etapas: ${job.stages.length}. ${job.status==='completed'?'Resultado registrado.':job.status==='blocked_review'?'Hay un bloqueo en revisión.':'Existe un fallo que requiere diagnóstico.'}`));const note=create('div','review-note',job.status==='blocked_review'?'Bloqueo observado ≠ permiso para reanudar':'No se permiten reintentos desde la GUI');card.append(note);if(source==='queue'){for(const st of job.stages){if(st.review)card.append(create('p','',st.id+' · '+st.review.verdict.toUpperCase()+' · '+st.review.finding_count+' hallazgos'))}const btn=create('button','btn ghost','Ver RESULTADO.md');btn.disabled=!job.has_report;btn.addEventListener('click',()=>openQueueReport(job.id));card.append(btn)}root.append(card)})}
function renderActivity(){
 const root=$('#activityList');root.replaceChildren();
 if(source==='queue'){
  $('#activityTitle').textContent='Cronología de metadatos registrados';
  const events=[];
  for(const job of jobs){
   for(const [field,label] of [['not_before','Disponible desde (programación)'],['started','Inicio registrado'],['finished','Fin registrado (puede corresponder a un intento anterior)'],['reconciled','Reconciliación registrada']]){
    const value=job[field];if(typeof value!=='string'||!Number.isFinite(Date.parse(value)))continue;
    events.push({id:job.id,time:Date.parse(value),label});
   }
  }
  events.sort((a,b)=>b.time-a.time);
  for(const event of events){const item=create('div','event-item'),body=create('div','event-content');body.append(create('strong','',event.id),create('p','',event.label),create('small','',new Date(event.time).toLocaleString()));item.append(create('div','event-marker','·'),body);root.append(item)}
  if(!events.length)root.append(create('p','inspect-description','Sin fechas registradas disponibles.'));
  return;
 }
 $('#activityTitle').textContent=source==='demo'?'Eventos ilustrativos':'Resumen de estados, no un registro de eventos';
 jobs.forEach(job=>{const item=create('div','event-item'),mark=create('div','event-marker',icon(job.status)),body=create('div','event-content');body.append(create('strong','',job.id),create('p','',`Estado observado: ${labels[job.status]||labels.unknown}. ${itemInfo(job)}.`),create('small','',source==='demo'?'SIMULACIÓN · NO ES UN LOG REAL':'PROYECCIÓN · NO ES UN LOG REAL'));item.append(mark,body);root.append(item)})
}
function preferredJob(){return jobs.find(j=>['running','in_progress'].includes(j.status))||jobs.find(j=>j.status==='queued')||jobs.find(j=>['blocked_review','failed'].includes(j.status))||jobs[0]||null;}
function renderMini(){
 const root=$('#overviewWorkflow');root.replaceChildren();
 const prioritized=preferredJob();
 const observed=source!=='demo'&&prioritized;
 const nodes=observed?prioritized.stages.map((st,i)=>({name:({developer:'Developer',reviewer:'Reviewer'})[st.role]||({'01-plan':'Planificación','02-build':'Construcción','03-test':'Validación','03-review':'Revisión','04-review':'Revisión'})[st.id]||st.id,subtitle:source==='queue'?liveLabel(st):labels[st.status]||st.status,icon:icon(st.status),status:st.status})):source==='queue'?[]:NODES;
 const title=document.querySelector('.main-panel .panel-heading h2');
 const subtitle=document.querySelector('.main-panel .panel-heading p');
 const footer=document.querySelector('.main-panel .panel-bottom span');
 if(title)title.textContent=observed?prioritized.id:source==='queue'?'Sin trabajos registrados':'Pipeline de desarrollo';
 if(subtitle)subtitle.textContent=source==='queue'?'Etapas observadas · actualización periódica':observed?'Etapas observadas · captura':'Vista interactiva de un flujo de ejemplo';
 if(footer)footer.textContent=source==='queue'||observed?'Estado real observado · no implica ejecución ni aprobación':'Vista ilustrativa · no representa una ejecución';
 if((observed||source==='queue')&&!nodes.length)root.append(create('p','inspect-description','Etapas no disponibles'));
 nodes.forEach((node,i)=>{
  const box=create('button','mini-node');box.type='button';const square=create('div','mini-icon',node.icon),state=create('span','mini-status '+node.status);
  box.append(state,square,create('strong','',node.name),create('small','',node.subtitle));
  box.addEventListener('click',()=>{if(observed){openJobFlow(prioritized.id);selected=i;layoutNodes()}else{selected=i;navigate('workflows');renderInspector();layoutNodes()}});
  root.append(box);if(i<nodes.length-1)root.append(create('span','flow-arrow','⟶'));
 });
}
function renderInspector(){const root=$('#inspectorBody');root.replaceChildren();const nodes=activeNodes();const n=nodes[Math.min(selected,nodes.length-1)];if(!n){root.append(create('p','','Etapas no disponibles'));return}const inner=create('div','inspector-inner');inner.append(create('div','inspector-hero',n.icon),create('h2','',n.name),create('p','',n.description),create('div','inspect-label','CONTRATO DE LA ETAPA'));
 [['Estado',labels[n.status]||labels.unknown],['Intentos',n.observed?String(n.attempt_count??'Desconocido'):'No aplicable'],['Entrada',n.inputs],['Salida',n.outputs],['Tipo',n.fixture?'Etapa sintética · solo lectura':n.observed?'Etapa observada · solo lectura':'Etapa ilustrativa']].forEach(([k,v])=>{const row=create('div','inspect-row');row.append(create('span','',k),create('strong','',v));inner.append(row)});if(n.real){const m=n.metadata,v=m.validation,r=m.review;for(const [k,value] of [['ID',m.id],['Modelo',m.model??'Desconocido'],['Duración',m.seconds==null?'Desconocida':m.seconds+' s'],['Pruebas',v?`${v.status} · generadas ${v.generated_status} (${v.generated_count??'?'}) · aceptación ${v.acceptance_status} (${v.acceptance_count??'?'})`:'No disponibles'],['Revisión',r?`${r.verdict.toUpperCase()} · ${r.finding_count} hallazgos`:'No disponible']]){const row=create('div','inspect-row');row.append(create('span','',k),create('strong','',value));inner.append(row)}telemetryDetails(inner,m)}inner.append(create('div','inspect-label','SEGURIDAD'),create('div','inspect-description',n.fixture?'Simulación de prueba, sin acceso a las colas reales ni autorizaciones. No se ejecutó ningún agente.':n.real?'Metadatos de solo lectura; no se ejecutan agentes desde esta vista.':n.observed?'Captura estática: no acredita actividad en directo ni aprobación. No hay acciones de ejecución.':'Este nodo es únicamente una representación visual. No puede iniciar herramientas, alterar proyectos ni aprobar trabajos.'));root.append(inner);$$('.flow-node').forEach((el,i)=>el.classList.toggle('selected',i===selected))}
const svgNS='http://www.w3.org/2000/svg';
function layoutNodes(){
 const canvas=$('#studioCanvas');if(!$('#view-workflows').classList.contains('active'))return;
 // A just-opened view may have zero geometry for one animation frame. Render with
 // safe provisional dimensions instead of silently abandoning the node update.
 const w=Math.max(320,canvas.clientWidth||canvas.getBoundingClientRect().width||800),
       h=Math.max(400,canvas.clientHeight||canvas.getBoundingClientRect().height||520),
       root=$('#flowNodes'),svg=$('#flowSvg'),nodes=activeNodes(),count=nodes.length;
 const mode=w<440?'vertical':w<1040?'grid':'horizontal';
 const nodeW=mode==='vertical'?Math.min(150,w-60):mode==='grid'?Math.min(180,(w-120)/2):180;
 const positions=nodes.map((n,i)=>{
  if(mode==='vertical')return {x:(w-nodeW)/2,y:72+i*111};
  if(mode==='grid')return {x:i%2===0?45:w-45-nodeW,y:130+Math.floor(i/2)*177};
  return {x:Math.round(28+i*(w-56-nodeW)/Math.max(count-1,1)),y:Math.round(h*.42)+(i%2===0?0:45)};
 });
 root.replaceChildren();nodes.forEach((n,i)=>{
  const node=create('button','flow-node');node.type='button';node.style.width=nodeW+'px';node.style.left=positions[i].x+'px';node.style.top=positions[i].y+'px';
  const top=create('div','flow-node-top');top.append(create('div','flow-node-icon',n.icon),create('span','flow-node-number',`0${i+1}`));
  node.append(top,create('div','flow-node-title',n.name),create('div','flow-node-sub',n.subtitle),create('span','port in'),create('span','port out'));node.classList.add('node-'+(n.status==='started'?'running':n.status));
  node.setAttribute('aria-label',`Ver etapa ${n.name}`);node.addEventListener('click',()=>{selected=i;renderInspector()});root.append(node);
 });
 svg.replaceChildren();svg.setAttribute('viewBox',`0 0 ${w} ${h}`);
 positions.slice(0,-1).forEach((p,i)=>{
  const next=positions[i+1];let d;
  if(mode==='vertical'){
   const x=p.x+nodeW/2;d=`M ${x} ${p.y+99} C ${x+20} ${p.y+110}, ${x-20} ${next.y-10}, ${x} ${next.y}`;
  }else if(mode==='grid'&&i===1){
   const x=p.x+nodeW/2,tx=next.x+nodeW/2;
   d=`M ${x} ${p.y+120} C ${x} ${p.y+168}, ${tx} ${next.y-50}, ${tx} ${next.y}`;
  }else{
   const x=p.x+nodeW,y=p.y+60,tx=next.x,ty=next.y+60;
   d=`M ${x} ${y} C ${x+44} ${y}, ${tx-44} ${ty}, ${tx} ${ty}`;
  }
  const path=document.createElementNS(svgNS,'path');path.setAttribute('d',d);path.setAttribute('class','link-path '+(nodes[i+1].status==='completed'?'is-complete':'is-pending'));svg.append(path);
  if(!focusedJob&&!fixtureFlow){const pulse=document.createElementNS(svgNS,'path');pulse.setAttribute('d',d);pulse.setAttribute('class','link-pulse');pulse.style.animationDelay=`-${i*.6}s`;svg.append(pulse);}
 });applyZoom();renderInspector();
}
function applyZoom(){for(const id of ['#flowNodes','#flowSvg'])$(id).style.transform=`scale(${zoom})`;$('#zoomText').textContent=Math.round(zoom*100)+'%'}
function resetFlow(){zoom=1;selected=focusedJob||fixtureFlow?0:1;layoutNodes()}
function simulate(){if(playing||focusedJob||fixtureFlow||source==='queue')return;playing=true;$('#simulateFlow').disabled=true;toast('Reproduciendo únicamente una animación visual');let i=0;function step(){if(!playing)return;$$('.flow-node').forEach((node,k)=>node.classList.toggle('sim-current',k===i));selected=i;renderInspector();i++;if(i<NODES.length)setTimeout(step,650);else setTimeout(()=>{if(!playing)return;$$('.flow-node').forEach(e=>e.classList.remove('sim-current'));playing=false;$('#simulateFlow').disabled=false;toast('Simulación visual terminada. Ningún agente ejecutado.')},650)}step()}
function update(preserve=false){if(!preserve){focusedJob=source==='queue'?preferredJob():null;explicitFocus=false;fixtureFlow=null;playing=false;selected=0;}syncFlowContext();renderMini();showStats();renderAttention();renderTimer();renderRecent();renderJobs();renderReviews();renderActivity();$('#modeTitle').textContent=source==='demo'?'Entorno de demostración':source==='installed'?'Estado local de Night Factory':source==='queue'?'Night Factory · Cola Autónoma EN DIRECTO':'Captura importada (solo lectura)';$('#modeDescription').textContent=source==='demo'?'Datos ilustrativos. Ningún agente está conectado ni se puede ejecutar desde esta interfaz.':source==='installed'?'Lectura de metadatos del archivo de estado V8.6. No implica actividad en directo. Última modificación del archivo: '+(snapshotTime||'desconocida'):source==='queue'?'Trabajos reales de la cola local, actualizados automáticamente. Solo lectura; los agentes se ejecutan mediante systemd.':'Proyección Observer cargada manualmente. Metadatos de estado, no actividad en directo.';$('#modeBadge').textContent=source==='demo'?'DEMO DATA':source==='installed'?'LOCAL SNAPSHOT':source==='queue'?'COLA REAL · AUTO':'IMPORTED JSON';}
function validId(id){return typeof id==='string'&&id.length>0&&id.length<=180&&!/[\x00-\x1f\x7f]/.test(id)}
function importProjection(raw){if(!raw||raw.schema!=='night-factory-v9-projection/1'||!Array.isArray(raw.tasks)||raw.tasks.length>1000)throw Error('Esquema no compatible: se requiere PROJECTION.json de Observer');const statuses=new Set(['completed','running','blocked_review','failed','pending','queued','unknown','in_progress','paused','paused_quota','paused_error','retry_pending','interrupted']);const seen=new Set();const result=raw.tasks.map(task=>{if(!task||!validId(task.id)||seen.has(task.id)||!Array.isArray(task.stages)||task.stages.length>60)throw Error('Trabajo inválido o duplicado');seen.add(task.id);if(!statuses.has(task.status))throw Error('Estado de trabajo desconocido');const stageSeen=new Set();return {id:task.id,status:task.status,stages:task.stages.map(st=>{if(!st||!validId(st.id)||stageSeen.has(st.id)||!statuses.has(st.status)||!Number.isSafeInteger(st.attempt_count)||st.attempt_count<0||st.attempt_count>1e6)throw Error('Etapa inválida o duplicada');stageSeen.add(st.id);return {id:st.id,status:st.status,attempt_count:st.attempt_count}})}});return result}
$('#jsonPicker').addEventListener('change',async e=>{const file=e.target.files[0];e.target.value='';if(!file)return;if(file.size>2*1024*1024){toast('Archivo demasiado grande (máximo 2 MiB)');return}try{const data=JSON.parse(await file.text());jobs=importProjection(data);source='import';snapshotTime='';update();navigate('overview');toast(`${jobs.length} trabajos importados. Sin conexión al coordinador.`)}catch(err){toast('No se pudo importar: '+String(err.message).slice(0,130))}});
for(const id of ['importMain','importJobs','importSettings'])$('#'+id).addEventListener('click',()=>$('#jsonPicker').click());
for(const id of ['openStudio','expandFlow','detailsFlow'])$('#'+id).addEventListener('click',()=>navigate('workflows'));
$('#seeAllJobs').addEventListener('click',()=>navigate('jobs'));$('#jobSearch').addEventListener('input',renderJobs);$('#statusFilter').addEventListener('change',renderJobs);$('#resetFlow').addEventListener('click',resetFlow);$('#zoomIn').addEventListener('click',()=>{zoom=Math.min(1.3,Math.round((zoom+.1)*10)/10);applyZoom()});$('#zoomOut').addEventListener('click',()=>{zoom=Math.max(.7,Math.round((zoom-.1)*10)/10);applyZoom()});$('#zoomReset').addEventListener('click',()=>{zoom=1;applyZoom()});$('#simulateFlow').addEventListener('click',simulate);$('#motionToggle').checked=animAllowed;function setMotion(value){animAllowed=value;document.body.classList.toggle('reduce-motion',!value||matchMedia('(prefers-reduced-motion: reduce)').matches)}$('#motionToggle').addEventListener('change',e=>setMotion(e.target.checked));setMotion(animAllowed);$('#restoreDemo').addEventListener('click',()=>{jobs=structuredClone(DEMO_JOBS);source='demo';snapshotTime='';update();toast('Demostración restaurada')});$('#demoFlow').addEventListener('click',()=>{fixtureFlow=null;explicitFocus=false;focusedJob=source==='queue'?preferredJob():null;selected=source==='queue'?0:1;syncFlowContext();navigate('workflows');layoutNodes()});$('#shortcutBtn').addEventListener('click',()=>$('#helpDialog').showModal());$('#closeHelp').addEventListener('click',()=>$('#helpDialog').close());document.addEventListener('keydown',e=>{if(['INPUT','SELECT','TEXTAREA'].includes(document.activeElement.tagName)||$('#helpDialog').open)return;if(e.key==='1')navigate('overview');if(e.key==='2')navigate('workflows');if(e.key==='3')navigate('jobs')});let resizePending=false;window.addEventListener('resize',()=>{if(resizePending)return;resizePending=true;requestAnimationFrame(()=>{resizePending=false;layoutNodes()})});update();renderMini();requestAnimationFrame(layoutNodes);

// Local refresh is initiated explicitly by a user, except first load; no polling.
async function refreshInstalled(quiet=false){
  try {
    const response=await fetch('api/state',{cache:'no-store',credentials:'same-origin'});
    if(!response.ok)throw Error('HTTP '+response.status);
    const result=await response.json();
    if(!result.ok)throw Error(result.error||'STATE_UNAVAILABLE');
    const parsed=importProjection(result.data);
    if(source==='queue')return;
    jobs=parsed;source='installed';focusedJob=null;selected=0;
    snapshotTime=result.data.snapshot?.file_modified_utc||'';
    update();syncFlowContext();
    if(!quiet)toast('Estado local actualizado · '+jobs.length+' trabajos · sin ejecutar agentes');
  }catch(err){
    if(!quiet)toast('No se pudo actualizar: '+String(err.message).slice(0,90));
    if(quiet)toast('Estado instalado no disponible; se muestra la demostración');
  }
}
for(const id of ['refreshMain','refreshJobs','refreshSettings']){
  document.getElementById(id)?.addEventListener('click',()=>refreshInstalled(false));
}
refreshInstalled(true);

// V9 Job Designer: separate storage; V8.6 metadata endpoints remain strictly read-only.
const DRAFT_STAGES=[
 {name:'Planificación',desc:'Delimitar alcance, dependencias y permisos. Requiere revisión humana.'},
 {name:'Construcción',desc:'Implementación futura por agente aislado. No disponible en esta versión.'},
 {name:'Validación',desc:'Tests independientes contra criterios de aceptación.'},
 {name:'Revisión',desc:'Informe de cambios y decisión humana; jamás aprobación implícita.'}
];
let draftProjects=[{id:'none',name:'Sin proyecto (por asignar)'}];
function drawDraftGraph(){
 const root=$('#draftGraph');root.replaceChildren();editableStages.forEach((stage,i)=>{
  const node=create('button','draft-node');node.type='button';node.append(create('span','draft-number',String(i+1).padStart(2,'0')),create('strong','',stage.name),create('span','',stage.depends_on.length?'Depende de: '+stage.depends_on.join(', '):'Sin dependencias'));
  node.addEventListener('click',()=>{$$('.draft-node').forEach(n=>n.classList.remove('selected'));node.classList.add('selected');$('#draftDetails').textContent=stage.name+' · Entrada: '+stage.inputs+' · Salida: '+stage.outputs+' · Aceptación: '+stage.acceptance+' · Dependencias: '+(stage.depends_on.join(', ')||'Ninguna')});root.append(node);
  if(i<editableStages.length-1)root.append(create('span','draft-connector','→'));
 });
 root.querySelector('button')?.click();
}

function draftValues(){return {title:$('#draftTitle').value.trim(),project_id:$('#draftProject').value,objective:$('#draftObjective').value.trim(),constraints:$('#draftConstraints').value.trim(),acceptance:$('#draftAcceptance').value.trim()}}
function showDraftMessage(s){$('#draftMessage').textContent=s}
function previewDraft(){const v=draftValues();$('#draftPreviewTitle').textContent=v.title||'Pipeline de trabajo';drawDraftGraph();showDraftMessage('Vista previa orientativa; no se ha guardado ni ejecutado nada.')}
async function loadProjects(){try{
 const r=await fetch('api/projects',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const j=await r.json();draftProjects=j.projects;
 const s=$('#draftProject');s.replaceChildren();for(const p of draftProjects){const opt=create('option','',p.name+(p.path?' · '+p.path:''));opt.value=p.id;s.append(opt)}
 }catch(_){showDraftMessage('No se pudieron consultar proyectos; puedes preparar el borrador sin proyecto.')}}
async function loadDrafts(){const root=$('#draftList');root.replaceChildren();try{
 const r=await fetch('api/drafts',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const j=await r.json();
 if(!j.drafts.length){root.append(create('p','footnote','Todavía no hay borradores.'));return}
 for(const draft of j.drafts){const row=create('div','draft-row');const info=create('div');info.append(create('strong','',draft.title),create('p','footnote',draft.created_utc+' · Solo borrador'));const btn=create('button','btn ghost','Ver plan');btn.type='button';btn.addEventListener('click',()=>openSavedDraft(draft.id));row.append(info,btn);root.append(row)}
 }catch(_){root.append(create('p','footnote','No se pudieron consultar los borradores locales.'))}}
async function openSavedDraft(id){try{
 const r=await fetch('api/drafts/'+encodeURIComponent(id),{cache:'no-store'});if(!r.ok)throw Error();const d=(await r.json()).draft;
 $('#draftTitle').value=d.title;$('#draftObjective').value=d.objective;$('#draftConstraints').value=d.constraints;$('#draftAcceptance').value=d.acceptance;
 $('#draftProject').value=d.project_id;if($('#draftProject').selectedIndex<0)$('#draftProject').value='none';
 previewDraft();showDraftMessage('Borrador cargado para consulta. Guardar crea una nueva copia, no modifica la anterior.');window.scrollTo({top:0,behavior:'smooth'});
 }catch(_){toast('No se pudo abrir el borrador')}}
$('#draftForm').addEventListener('submit',async e=>{e.preventDefault();const submit=$('#draftForm button[type=submit]');submit.disabled=true;
 try{const response=await fetch('api/drafts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(draftValues()),credentials:'same-origin'});
 const result=await response.json();if(!response.ok||!result.ok)throw Error(result.error||'NO_SAVED');showDraftMessage('Borrador guardado: '+result.draft.id+' · Sin ejecución ni permisos otorgados.');toast('Borrador V9 guardado de forma independiente');await loadDrafts();
 }catch(err){showDraftMessage('No se pudo guardar: '+String(err.message).slice(0,100))}finally{submit.disabled=false}
});
$('#previewDraft').addEventListener('click',previewDraft);$('#reloadDrafts').addEventListener('click',loadDrafts);
for(const id of ['newDraftMain','newDraftJobs'])$('#'+id).addEventListener('click',()=>navigate('drafts'));
loadProjects();loadDrafts();

// V9 technical plan editor — browser only until explicit save (isolated V9).
const planDefaults=[
 {id:'plan',name:'Planificación',inputs:'Objetivo y restricciones',outputs:'Plan de trabajo',acceptance:'Objetivo descompuesto y riesgos identificados',depends_on:[]},
 {id:'build',name:'Construcción',inputs:'Plan aprobado',outputs:'Cambios propuestos',acceptance:'Cambios acotados y reproducibles',depends_on:['plan']},
 {id:'test',name:'Validación',inputs:'Cambios propuestos',outputs:'Informe de pruebas',acceptance:'Tests y criterios verificados',depends_on:['build']},
 {id:'review',name:'Revisión',inputs:'Cambios e informe',outputs:'Revisión final',acceptance:'Resultados revisables y sin publicación automática',depends_on:['test']}
];
let editableStages=structuredClone(planDefaults),planSerial=1,controlledInputs=[];
function normalizeEditorStage(s){return {...s,role:s.role||'',instructions:s.instructions||'',typed_outputs:Array.isArray(s.typed_outputs)?s.typed_outputs:[],validation:s.validation||null}}
function planPayload(){return {...draftValues(),stages:editableStages.map(s=>normalizeEditorStage({...s})),input_files:controlledInputs.map(x=>({...x}))}}
function renderControlledInputs(){
 const root=$('#controlledInputList');root.replaceChildren();
 controlledInputs.forEach((file,i)=>{
  const card=create('article','plan-stage');const hdr=create('header');hdr.append(create('strong','',`Entrada ${i+1}: ${file.name||'sin nombre'}`));
  const del=create('button','btn ghost','Eliminar');del.type='button';del.addEventListener('click',()=>{controlledInputs.splice(i,1);renderControlledInputs()});hdr.append(del);card.append(hdr);
  const grid=create('div','stage-fields');
  const label=create('label','','Nombre de archivo');const name=create('input');name.maxLength=79;name.value=file.name;name.placeholder='test_accept_module.py';name.addEventListener('input',()=>{file.name=name.value});label.append(name);grid.append(label);
  const typelabel=create('label','','Propósito');const sel=create('select');for(const [v,t] of [['context','Contexto'],['acceptance','Test de aceptación aportado']]){const opt=create('option','',t);opt.value=v;sel.append(opt)}sel.value=file.purpose;sel.addEventListener('change',()=>file.purpose=sel.value);typelabel.append(sel);grid.append(typelabel);
  const ctlabel=create('label','','Contenido UTF-8');const area=create('textarea');area.value=file.content;area.maxLength=24000;area.rows=6;area.placeholder='Contenido del archivo de entrada; no introduzcas secretos';area.addEventListener('input',()=>file.content=area.value);ctlabel.append(area);grid.append(ctlabel);card.append(grid);root.append(card)
 });
}
$('#addControlledInput').addEventListener('click',()=>{if(controlledInputs.length>=8){$('#controlledInputMessage').textContent='Máximo 8 entradas';return}controlledInputs.push({name:'',purpose:'context',content:''});renderControlledInputs()});
function planMessage(text){$('#planMessage').textContent=text}
function planValid(){let ids=new Set(),available=new Set();for(const s of editableStages){if(!/^[a-z][a-z0-9_-]{1,39}$/.test(s.id)||ids.has(s.id))return 'Identificador de etapa inválido o duplicado';ids.add(s.id)}for(const s of editableStages){if(!s.name.trim()||!s.inputs.trim()||!s.outputs.trim()||!s.acceptance.trim())return 'Completa nombre, entrada, salida y validación de todas las etapas';if(s.role&&!['planner','developer','reviewer','writer','auditor'].includes(s.role))return 'Rol de agente inválido';if((s.instructions||'').length>10000)return 'Instrucciones demasiado largas';if((s.typed_outputs||[]).length>8)return 'Máximo 8 salidas tipadas por etapa';for(const out of (s.typed_outputs||[])){if(!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/.test(out.name)||!['json','markdown','text','python'].includes(out.kind))return 'Salida tipada inválida';if(({json:'.json',markdown:'.md',python:'.py'})[out.kind]&&!out.name.endsWith(({json:'.json',markdown:'.md',python:'.py'})[out.kind]))return 'La extensión no coincide con el tipo'}if(s.depends_on.some(d=>!available.has(d)))return 'Dependencia circular, inexistente o posterior en '+s.name;available.add(s.id)}return ''}
function planFields(stage,i){const el=create('article','plan-stage');const hdr=create('header');hdr.append(create('strong','',String(i+1).padStart(2,'0')+' · '+stage.name));const tools=create('div','stage-tools');for(const [lbl,dir] of [['↑',-1],['↓',1]]){const b=create('button','',lbl);b.type='button';b.disabled=i+dir<0||i+dir>=editableStages.length;b.setAttribute('aria-label',dir<0?'Subir etapa':'Bajar etapa');b.addEventListener('click',()=>{[editableStages[i],editableStages[i+dir]]=[editableStages[i+dir],editableStages[i]];renderPlanEditor();planMessage(planValid()||'Orden actualizado. Revisa dependencias antes de guardar.')});tools.append(b)}const del=create('button','','Eliminar');del.type='button';del.disabled=editableStages.length===1;del.addEventListener('click',()=>{editableStages.splice(i,1);for(const s of editableStages)s.depends_on=s.depends_on.filter(x=>x!==stage.id);renderPlanEditor()});tools.append(del);hdr.append(tools);el.append(hdr);
 const grid=create('div','stage-fields');for(const [label,key,kind] of [['Nombre','name','input'],['Entrada','inputs','textarea'],['Salida','outputs','textarea'],['Criterio de aceptación','acceptance','textarea']]){const field=create('label','',label),input=create(kind);input.value=stage[key];input.maxLength=key==='name'?80:key==='acceptance'?750:500;input.addEventListener('input',()=>{stage[key]=input.value;planMessage('Cambios sin guardar. '+(planValid()||''))});field.append(input);grid.append(field)}const depLabel=create('label','','Depende de');const depSelect=create('select');depSelect.multiple=true;depSelect.size=Math.min(4,Math.max(2,i+1));for(const prev of editableStages.slice(0,i)){const o=create('option','',prev.name+' ('+prev.id+')');o.value=prev.id;o.selected=stage.depends_on.includes(prev.id);depSelect.append(o)}depSelect.addEventListener('change',()=>{stage.depends_on=[...depSelect.selectedOptions].map(x=>x.value);planMessage('Dependencias actualizadas. '+(planValid()||''))});depLabel.append(depSelect);grid.append(depLabel);
 // Contract metadata is opt-in. Existing /1 plans load with empty fields.
 const roleLabel=create('label','','Rol del agente (borrador, no autoriza ejecución)');const roleSelect=create('select');for(const [v,t] of [['','Sin asignar'],['planner','Planner'],['developer','Developer'],['reviewer','Reviewer'],['writer','Writer'],['auditor','Auditor']]){const opt=create('option','',t);opt.value=v;roleSelect.append(opt)}roleSelect.value=stage.role||'';roleSelect.addEventListener('change',()=>{stage.role=roleSelect.value;testLabel.hidden=stage.role!=='developer';acceptanceLabel.hidden=stage.role!=='developer';if(stage.role!=='developer')stage.validation=null;planMessage('Rol actualizado; aún sin autorización.');});roleLabel.append(roleSelect);grid.append(roleLabel);
 const instrLabel=create('label','','Instrucciones de la etapa');const instr=create('textarea');instr.value=stage.instructions||'';instr.maxLength=10000;instr.placeholder='Describe detalladamente el resultado, alcance y restricciones de esta etapa';instr.addEventListener('input',()=>{stage.instructions=instr.value;planMessage('Instrucciones actualizadas; guarda un nuevo plan para conservar los cambios.')});instrLabel.append(instr);grid.append(instrLabel);
 const testLabel=create('label','','Developer: test generado (archivo de salida Python)');const testName=create('input');testName.placeholder='test_module.py';testName.value=stage.validation?.test_file||'';testName.addEventListener('input',()=>{stage.validation=stage.validation||{test_file:'',acceptance_file:''};stage.validation.test_file=testName.value});testLabel.append(testName);testLabel.hidden=stage.role!=='developer';grid.append(testLabel);
 const acceptanceLabel=create('label','','Developer: test de aceptación (archivo de entrada ya aportado)');const acceptanceName=create('input');acceptanceName.placeholder='test_accept_module.py';acceptanceName.value=stage.validation?.acceptance_file||'';acceptanceName.addEventListener('input',()=>{stage.validation=stage.validation||{test_file:'',acceptance_file:''};stage.validation.acceptance_file=acceptanceName.value});acceptanceLabel.append(acceptanceName);acceptanceLabel.hidden=stage.role!=='developer';grid.append(acceptanceLabel);
 const outLabel=create('label','','Archivos de salida tipados (uno por línea: nombre.ext | tipo)');const outText=create('textarea');outText.placeholder='plan.md | markdown\nresult.json | json';outText.value=(stage.typed_outputs||[]).map(o=>o.name+' | '+o.kind).join('\n');outText.maxLength=1200;outText.addEventListener('input',()=>{const lines=outText.value.split('\n').filter(x=>x.trim());stage.typed_outputs=lines.map(line=>{const parts=line.split('|');return {name:(parts[0]||'').trim(),kind:(parts[1]||'').trim()}});planMessage('Salidas actualizadas. Formato: archivo.ext | json, markdown, text o python. '+(planValid()||''))});outLabel.append(outText);grid.append(outLabel);
 el.append(grid);return el}
function renderPlanEditor(){drawDraftGraph();const root=$('#planStageList');root.replaceChildren();for(let i=0;i<editableStages.length;i++)root.append(planFields(editableStages[i],i));}
$('#addPlanStage').addEventListener('click',()=>{if(editableStages.length>=12){planMessage('Máximo de 12 etapas');return}let id;do{id='step-'+(planSerial++).toString().padStart(2,'0')}while(editableStages.some(s=>s.id===id));editableStages.push({id,name:'Nueva etapa',inputs:'Entrada definida',outputs:'Salida esperada',acceptance:'Criterio verificable',depends_on:[]});renderPlanEditor();planMessage('Etapa añadida; revisa su contrato antes de guardar.')});
async function loadPlans(){const root=$('#planSavedList');root.replaceChildren();try{const r=await fetch('api/plans',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const j=await r.json();if(!j.plans.length){root.append(create('p','footnote','Todavía no hay planes V9.'));return}for(const plan of j.plans){const row=create('div','draft-row'),details=create('div');details.append(create('strong','',plan.title),create('p','footnote',plan.stage_count+' etapas · '+plan.created_utc+' · Sin ejecución'));const b=create('button','btn ghost','Abrir plan');b.addEventListener('click',()=>openPlan(plan.id));const check=create('button','btn ghost','Comprobar compatibilidad');check.type='button';check.addEventListener('click',()=>checkCompatibility(plan.id));const stageButton=create('button','btn ghost','Prevalidar staging');stageButton.type='button';stageButton.addEventListener('click',()=>previewStaging(plan.id));const actions=create('div','heading-actions');actions.append(b,check,stageButton);row.append(details,actions);root.append(row)}}catch(_){root.append(create('p','footnote','No se pudieron consultar los planes.'))}}
async function checkCompatibility(id){
 const body=$('#compatibilityBody');body.replaceChildren(create('p','footnote','Analizando contrato guardado...'));
 try{
  const r=await fetch('api/plans/'+encodeURIComponent(id)+'/compatibility',{cache:'no-store'});
  if(!r.ok)throw Error('HTTP '+r.status);
  const report=(await r.json()).report;
  if(report.schema!=='night-factory-compatibility-report/1'||report.status!=='NOT_EXECUTABLE')throw Error('Informe inesperado');
  body.replaceChildren();
  const head=create('div','compat-header');head.append(create('strong','',report.plan_id),create('span','compat-status','NO EJECUTABLE · Solo diagnóstico'));body.append(head);
  const intro=create('p','footnote',report.summary.stage_count+' etapas · '+report.summary.issues+' incompatibilidades o requisitos pendientes. No se ha generado workflow.json ni ningún trabajo ejecutable.');body.append(intro);
  const list=create('div','compat-issues');
  for(const item of report.issues){const box=create('article','compat-issue');box.append(create('strong','',item.scope+' · '+item.code),create('p','',item.message),create('p','footnote','Siguiente paso: '+item.next_step));list.append(box)}
  body.append(list);body.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'nearest'});
 }catch(_){body.replaceChildren(create('p','footnote','No se pudo analizar el plan. El motor y la cola permanecen intactos.'))}
}
async function previewStaging(id){
 const body=$('#compatibilityBody');body.replaceChildren(create('p','footnote','Verificando preparación aislada...'));
 try {
  const r=await fetch('api/plans/'+encodeURIComponent(id)+'/staging-preview',{cache:'no-store'});
  if(!r.ok)throw Error('HTTP '+r.status);
  const report=(await r.json()).report;
  if(report.schema!=='night-factory-staging-preview/1')throw Error('INCOMPATIBLE');
  body.replaceChildren();body.append(create('h3','','Prevalidación de staging · '+report.status),create('p','footnote','Nunca autoriza ejecución, publicaciones o modelos.'));
  for(const issue of report.issues){const box=create('article','compat-issue');box.append(create('strong','',issue.code),create('p','',issue.scope));body.append(box)}
  if(report.status==='READY_FOR_ISOLATED_STAGING'){
   const action=create('button','btn primary','Crear paquete aislado (sin ejecutar)');
   action.type='button';action.addEventListener('click',async()=>{
    action.disabled=true;
    try {const response=await fetch('api/plans/'+encodeURIComponent(id)+'/stage',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirm:'PREPARAR_SOLO_LECTURA'}),credentials:'same-origin'});
     if(!response.ok)throw Error('STAGING_FAILED');const payload=(await response.json()).staging;
     body.append(create('p','footnote','Paquete creado: '+payload.id+' · '+payload.status+' · No se ha ejecutado ningún agente.'));toast('Staging creado fuera de la cola');
    }catch(_){body.append(create('p','footnote','No se pudo crear el paquete. Nada se ha enviado a V8.6.'))}
   });body.append(action)
  } else {body.append(create('p','footnote','Corrige los requisitos del plan y guárdalo de nuevo antes de preparar el paquete.'))}
  body.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'nearest'});
 } catch(_){body.replaceChildren(create('p','footnote','La prevalidación no está disponible.'))}
}
async function openPlan(id){try{const r=await fetch('api/plans/'+encodeURIComponent(id),{cache:'no-store'});if(!r.ok)throw Error();const p=(await r.json()).plan;$('#draftTitle').value=p.title;$('#draftObjective').value=p.objective;$('#draftConstraints').value=p.constraints;$('#draftAcceptance').value=p.acceptance;$('#draftProject').value=p.project_id;if($('#draftProject').selectedIndex<0)$('#draftProject').value='none';editableStages=p.stages.map(s=>normalizeEditorStage({id:s.id,name:s.name,inputs:s.inputs,outputs:s.outputs,acceptance:s.acceptance,depends_on:[...s.depends_on],role:s.role,instructions:s.instructions,typed_outputs:s.typed_outputs,validation:s.validation}));controlledInputs=(p.input_files||[]).map(x=>({name:x.name,purpose:x.purpose,content:x.content}));renderControlledInputs();renderPlanEditor();planMessage('Plan cargado para revisión. Guardar generará una nueva copia, sin ejecución.');window.scrollTo({top:0,behavior:'smooth'})}catch(_){planMessage('No se pudo abrir el plan.')}}
$('#savePlan').addEventListener('click',async()=>{const error=planValid();if(error){planMessage(error);return}const button=$('#savePlan');button.disabled=true;try{const r=await fetch('api/plans',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(planPayload()),credentials:'same-origin'});const j=await r.json();if(!r.ok||!j.ok)throw Error(j.error||'No se guardó');planMessage('Plan V9 guardado: '+j.plan.id+' · No autoriza ejecución.');await loadPlans();toast('Plan V9 guardado sin ejecución')}catch(err){planMessage('No se pudo guardar: '+String(err.message).slice(0,100))}finally{button.disabled=false}});
renderControlledInputs();renderPlanEditor();loadPlans();

// Engine 0.9.4: explicit fixture-only test, never a user job or autonomous execution.
$('#runEngineFixture').addEventListener('click',async()=>{
 const button=$('#runEngineFixture'), root=$('#engineFixtureResult');button.disabled=true;
 root.replaceChildren(create('p','footnote','Ejecutando pruebas sintéticas en entorno temporal…'));
 try {
  const response=await fetch('api/engine-fixture',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({confirm:'SIMULAR_MOTOR_SIN_AGENTES'}),credentials:'same-origin'});
  if(!response.ok)throw Error('HTTP '+response.status);
  const data=await response.json();if(!data.ok||!data.report)throw Error('INVALID_REPORT');
  const r=data.report;root.replaceChildren();
  root.append(create('h3','',r.status==='COMPLETED_FIXTURE'?'✓ Simulación completada':'⚠ Simulación incompleta'));
  root.append(create('p','footnote',`${r.stages_completed}/${r.stages} etapas · Motor original ${r.engine_called?'invocado':'no invocado'} · Agentes reales: NO`));
  const stages=create('div','engine-fixture-stages');
  (Array.isArray(r.adapter_calls)?r.adapter_calls:[]).forEach((item,i)=>{
   const node=create('div','engine-fixture-node');node.append(create('span','',String(i+1).padStart(2,'0')),
    create('strong','',String(item.stage||'Etapa')),create('small','',`Intento ${item.attempt||1} · ${r.commits.includes(item.stage)?'Commit verificado':'Sin commit'}`));
   stages.append(node);
  });root.append(stages);
  if(r.status==='COMPLETED_FIXTURE'&&r.agent_executed===false&&r.production_queue_accessed===false){
   const openFlow=create('button','btn ghost','Visualizar nodos en Workflow Studio →');openFlow.id='openEngineFlow';openFlow.type='button';
   openFlow.addEventListener('click',()=>{try{showFixtureFlow(r)}catch(_){toast('Datos sintéticos no válidos para visualización')}});root.append(openFlow);
  }
  root.append(create('p','footnote','Resultados sintéticos. No son trabajo de un modelo ni evidencian ejecución real de la GUI.'));
 }catch(_){root.replaceChildren(create('p','footnote','Error en integración de prueba. No se han ejecutado agentes. Consulta el informe de validación.'))}
 finally{button.disabled=false}
});

// v1.3: read-only queue projection. No queue control, no shell execution, no model calls.
let queueSeen=new Map(), queueInitialized=false, queueBusy=false;
async function openQueueReport(id){
 try{
  const r=await fetch('api/queue/report/'+encodeURIComponent(id),{cache:'no-store'});
  if(!r.ok)throw Error('Informe no disponible');
  const data=await r.json();
  let dialog=document.getElementById('queueReportDialog');
  if(!dialog){dialog=document.createElement('dialog');dialog.id='queueReportDialog';dialog.style.cssText='max-width:min(780px,90vw);max-height:85vh;padding:24px;border-radius:12px';document.body.append(dialog)}
  dialog.replaceChildren();
  const header=create('h2','',`Night Factory · ${id}`),content=create('pre','',data.report),close=create('button','btn ghost','Cerrar');
  content.style.cssText='white-space:pre-wrap;overflow:auto;max-height:60vh';
  close.addEventListener('click',()=>dialog.close());dialog.append(header,content,close);dialog.showModal();
 }catch(_){toast('No se pudo leer el informe de esta tarea')}
}
async function refreshQueue(){
 if(queueBusy||document.hidden)return;
 queueBusy=true;
 try{
  const r=await fetch('api/queue',{cache:'no-store'});
  if(!r.ok)throw Error('Cola no disponible');
  const data=await r.json();if(!data.ok||!Array.isArray(data.jobs))throw Error('Respuesta inválida');
  let changed=!queueFresh||JSON.stringify(queueTimer)!==JSON.stringify(data.timer??null),notice=null;queueFresh=true;queueTimer=data.timer??null;
  const next=data.jobs.map(x=>{
   if(!x||!validId(x.id)||!['queued','running','accepted','needs_review'].includes(x.state))throw Error('Estado inválido');
   const mapped={queued:'queued',running:'running',accepted:'completed',needs_review:'blocked_review'}[x.state];
   const old=queueSeen.get(x.id);
   if(old!==mapped){changed=true;if(queueInitialized&&['completed','blocked_review'].includes(mapped)&&old)notice=`Night Factory: ${x.id} · ${mapped==='completed'?'terminado y aceptado':'requiere revisión'}`}
   queueSeen.set(x.id,mapped);
   return {id:x.id,status:mapped,queue_state:x.state,not_before:x.not_before,reconciled:x.reconciled,stages:Array.isArray(x.stages)?x.stages:[],verified:x.verified===true,attempts:x.attempts,finished:x.finished,started:x.started,has_report:x.has_report};
  });
  if(source!=='queue'||changed||JSON.stringify(jobs)!==JSON.stringify(next)){
   const activeView=document.querySelector('.view.active')?.id;
   const expandedIds=expandedJobs();
   const previous=source==='queue'?focusedJob:null;const sid=previous?.stages[selected]?.id;
   if(source!=='queue')explicitFocus=false;
   jobs=next;source='queue';snapshotTime='';playing=false;
   focusedJob=explicitFocus&&previous?(next.find(j=>j.id===previous.id)||{id:previous.id,status:'unknown',stages:[],verified:false}):preferredJob();
   selected=focusedJob&&previous?.id===focusedJob.id?Math.max(0,focusedJob.stages.findIndex(s=>s.id===sid)):0;
   update(true);layoutNodes();
   restoreExpanded(expandedIds);
  }
  if(source==='queue'){renderTimer();if(focusedJob)syncFlowContext();$('#modeDescription').textContent='Trabajos reales de la cola local, actualizados automáticamente. Solo lectura; los agentes se ejecutan mediante systemd.';}
  if(notice)toast(notice);
  queueInitialized=true;
 }catch(err){queueFresh=false;if(source==='queue'){const expandedIds=expandedJobs();renderJobs();restoreExpanded(expandedIds);renderMini();renderAttention();renderTimer();layoutNodes(); $('#modeDescription').textContent='Cola no disponible; últimos datos conservados, no actualizados.';if(focusedJob)$('#flowWarning').textContent='Cola no disponible; última observación, no actualizada.';}else if(!queueInitialized){toast('Cola local no disponible; no se muestran datos reales');}}
 finally{queueBusy=false}
}
refreshQueue();setInterval(refreshQueue,10000);

// v1.5: publish ONLY prepared V8.6-compatible candidate bundles to the existing queue.
// This UI never calls agents. Explicit authorization is checked again by the local server.
const qsPanel=document.getElementById('queueSubmitPanel');
const qsMessage=document.getElementById('queueSubmitMessage');
async function openQueueSubmit(){
 qsPanel.hidden=false;qsMessage.textContent='Comprobando encargos preparados…';
 const select=document.getElementById('queueCandidate');select.replaceChildren();
 const when=new Date(Date.now()+2*60000);const local=new Date(when.getTime()-when.getTimezoneOffset()*60000).toISOString().slice(0,16);
 document.getElementById('queueWhen').value=local;
 try{
  const r=await fetch('api/queue/candidates',{cache:'no-store',credentials:'same-origin'});
  if(!r.ok)throw Error('HTTP '+r.status);
  const j=await r.json();if(!Array.isArray(j.candidates))throw Error('RESPUESTA_INVALIDA');
  for(const item of j.candidates){const opt=document.createElement('option');opt.value=item.id;opt.textContent=item.label;select.append(opt)}
  qsMessage.textContent=j.candidates.length?`${j.candidates.length} encargo(s) preparado(s) disponible(s).`:'No hay encargos V8.6 compatibles en Descargas. Guarda primero allí un paquete de trabajo preparado.';
 }catch(_){qsMessage.textContent='No se pueden consultar los encargos preparados.'}
}
document.getElementById('openQueueSubmit').addEventListener('click',openQueueSubmit);
document.getElementById('queueCancel').addEventListener('click',()=>{qsPanel.hidden=true});
document.getElementById('queueSubmitForm').addEventListener('submit',async e=>{
 e.preventDefault();const button=document.getElementById('queueSubmitButton');
 if(!document.getElementById('queueApprove').checked || document.getElementById('queueConfirm').value!=='AUTORIZO EJECUCION REAL'){
  qsMessage.textContent='Debes autorizar expresamente la ejecución.';return;
 }
 const time=document.getElementById('queueWhen').value;
 if(!time){qsMessage.textContent='Indica la hora de inicio.';return}
 const parsed=new Date(time);if(!Number.isFinite(parsed.getTime())){qsMessage.textContent='Hora inválida.';return}
 const payload={candidate:document.getElementById('queueCandidate').value,task:document.getElementById('queueTask').value,not_before:parsed.toISOString(),confirmation:'AUTORIZO EJECUCION REAL'};
 button.disabled=true;qsMessage.textContent='Registrando encargo autorizado (sin iniciar agentes)…';
 try{
  const res=await fetch('api/queue/submit',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),credentials:'same-origin',mode:'same-origin'});
  const result=await res.json();
  if(!res.ok||!result.ok)throw Error(result.error||'NO_PUBLICADO');
  qsMessage.textContent=`EN COLA: ${result.task}. Inicio no anterior a ${new Date(result.not_before).toLocaleString()}. El temporizador ejecutará el trabajo.`;
  document.getElementById('queueApprove').checked=false;document.getElementById('queueConfirm').value='';
  await refreshQueue();
 }catch(err){qsMessage.textContent='No publicado: '+String(err.message).slice(0,100)+'; revisa el estado antes de reintentar.'}
 finally{button.disabled=false}
});
