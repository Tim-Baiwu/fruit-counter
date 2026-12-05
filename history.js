'use strict';
const picked=new Set(),saving=new WeakSet(),dateFormat=new Intl.DateTimeFormat('ru-RU',{dateStyle:'medium',timeStyle:'short'});
const date=v=>dateFormat.format(new Date(v)), grams=()=>[...el('foods').querySelectorAll('input')];
let pageNo=1,historySeq=0,opening=0,ids=[],exporting=false;
const post=obj=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)});
async function api(path,opts){
 let res;try{res=await fetch(path,opts)}catch{throw Error('Сервер недоступен. Проверь, запущено ли приложение.')}
 if(!res.ok){const data=await res.json().catch(()=>({}));throw Error(data.error||'Ошибка запроса. Попробуй ещё раз.')}
 return res;
}
function syncSave(){
 const saved=result?.id,busy=saving.has(result);
 el('save').disabled=!result?.draft_id||!!saved||busy;
 el('save').textContent=saved?'✓ Сцена №'+saved+' в истории':busy?'Сохраняем…':'Сохранить сцену';
 el('save-hint').textContent=result?.saveError||(saved?'Сохранено '+date(result.saved_at)+'. Изменения при просмотре действуют только на экране.':'В историю попадут фото, все рамки и текущие массы порций.');
}
el('save').onclick=async()=>{
 const current=result;if(!current?.draft_id||current.id||saving.has(current))return;
 const portion_g={};
 for(const [i,input] of grams().entries()){
  if(!input.reportValidity())return;
  if(input.value!=='')portion_g[kinds[i]]=Number(input.value);
 }
 current.saveError='';saving.add(current);syncSave();
 try{
  const data=await (await api('/scenes',post({draft_id:current.draft_id,name:el('name').textContent,include_pieces:el('pieces').checked,portion_g}))).json();
  Object.assign(current,data);loadPage(1);
 }catch(e){current.saveError=e.message}finally{saving.delete(current);syncSave()}
};
function panel(history){
 ++opening;
 el('analysis-panel').hidden=history;el('history-panel').hidden=!history;
 el('analysis-tab').setAttribute('aria-pressed',!history);el('history-tab').setAttribute('aria-pressed',history);
 if(history)loadPage(pageNo);
 else if(request===0){el('sample').value='pears';analyze(null,'pears')}else render();
}
el('analysis-tab').onclick=el('back').onclick=()=>panel(false);
el('history-tab').onclick=()=>panel(true);
el('refresh').onclick=()=>loadPage(pageNo);
el('next').onclick=()=>loadPage(pageNo+1);
el('prev').onclick=()=>loadPage(pageNo-1);
const message=t=>el('history-msg').textContent=t;
function syncPick(){
 for(const cb of el('cards').querySelectorAll('input'))cb.checked=picked.has(Number(cb.value));
 const n=ids.filter(id=>picked.has(id)).length;
 el('pick-page').checked=ids.length>0&&n===ids.length;el('pick-page').indeterminate=n>0&&n<ids.length;
 el('export-selected').disabled=exporting||!picked.size;el('export-all').disabled=exporting;
 el('export-selected').textContent='Скачать выбранные'+(picked.size?' ('+picked.size+')':'');
 el('clear').disabled=!picked.size;
}
const mark=(id,yes)=>yes?picked.add(id):picked.delete(id);
el('pick-page').onchange=e=>{ids.forEach(id=>mark(id,e.target.checked));syncPick()};
el('clear').onclick=()=>{picked.clear();syncPick()};
function card(r){
 const node=document.createElement('article');node.className='card entry';
 node.innerHTML='<input type="checkbox"><img alt=""><div><time class="small"></time><h3></h3><p></p><div class="small"></div><button>Открыть →</button></div>';
 const q=sel=>node.querySelector(sel),check=q('input');check.value=r.id;check.setAttribute('aria-label','Выбрать сцену №'+r.id);
 check.onchange=e=>{mark(r.id,e.target.checked);syncPick()};
 q('img').src='/scenes/'+r.id+'/thumbnail';q('time').dateTime=r.saved_at;q('time').textContent='№'+r.id+' · '+date(r.saved_at);
 q('h3').textContent=r.name;
 const count=(suffix)=>kinds.reduce((sum,k)=>sum+r.counts[k+suffix],0);
 q('p').textContent='Целые · '+count('')+'   /   Дольки · '+count('_piece');
 q('div.small').textContent=kinds.map((k,i)=>r.counts[k]?names[i]+' ×'+r.counts[k]:'').filter(Boolean).join(' · ');
 q('button').setAttribute('aria-label','Открыть сцену №'+r.id);q('button').onclick=()=>restore(r.id);
 return node;
}
async function loadPage(page){
 const seq=++historySeq;
 message('Загружаем историю…');
 try{
  const d=await (await api('/scenes?page='+page)).json();if(seq!==historySeq)return;
  pageNo=d.page;ids=d.records.map(r=>r.id);el('badge').textContent=d.total;
  const pages=Math.ceil(d.total/d.page_size);
  el('pages').hidden=pages<2;el('page').textContent=pageNo+' / '+pages;
  el('prev').disabled=pageNo<=1;el('next').disabled=pageNo>=pages;
  el('exportbar').hidden=el('selection').hidden=!d.total;el('empty').hidden=!!d.total;
  el('cards').replaceChildren(...d.records.map(card));syncPick();message('');
 }catch(e){if(seq===historySeq)message(e.message)}
}
async function restore(id){
 const seq=++opening;message('Открываем сцену…');
 try{
  const r=await (await api('/scenes/'+id)).json(),im=new Image();im.src=r.image_url;
  await im.decode().catch(()=>{throw Error('Не удалось открыть сохранённое фото.')});if(opening!==seq)return;
  ++request;photo=im;result=r;el('pieces').checked=r.include_pieces;el('sample').value='';
  el('name').textContent=r.name;el('model').textContent=r.model+' · архив';
  grams().forEach((g,i)=>g.value=r.portion_g[kinds[i]]??'');portion();
  el('status').textContent='Из истории · сцена №'+id+' · '+date(r.saved_at)+' · исходные предсказания';
  panel(false);el('analysis-tab').focus();
 }catch(e){if(opening===seq)message(e.message)}
}
async function download(all){
 if(exporting||(!all&&!picked.size))return;
 exporting=true;syncPick();message('Готовим файл…');
 try{
  const format=el('format').value,options=all?{all:true}:{ids:[...picked]};
  const file=await (await api('/export',post({format,...options}))).blob();
  const url=URL.createObjectURL(file),a=document.createElement('a');a.href=url;a.download='fruit-scenes.'+format;
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
  message('Файл '+format.toUpperCase()+' подготовлен для скачивания.');
 }catch(e){message(e.message)}finally{exporting=false;syncPick()}
}
el('export-selected').onclick=()=>download(false);el('export-all').onclick=()=>download(true);
loadPage(1);panel(false);

