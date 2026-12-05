
const $=id=>document.getElementById(id);
const node=(tag,cls,text)=>{const n=document.createElement(tag);n.className=cls;n.textContent=text;return n};
const clean=s=>(s||'').replace(/[\s().-]/g,'');
const key=s=>{const n=clean(s);return /^\d{9}$/.test(n)?'+48'+n:n};
const initials=s=>s.split(' ').length>1?s.split(' ').slice(0,2).map(x=>x[0]).join(''):'#';
let contacts=[], messages=[], selected=null, defaultNumber=null, version=0, busy=false, loading=false;
const drafts=new Map();
let book=false, editing=null, confirmedPayload=null;
const matches=value=>value.toLocaleLowerCase('pl').includes($('search').value.trim().toLocaleLowerCase('pl'));

const name=n=>contacts.find(c=>c.number && key(c.number)===n)?.name || n;
async function request(path,method='GET',data){
  const res=await fetch(path,{method,cache:'no-store',headers:data?{'Content-Type':'application/json'}:{},body:data?JSON.stringify(data):undefined});
  const body=await res.json();
  if(!res.ok){const err=new Error(typeof body.detail==='string'?body.detail:'Błąd żądania HTTP '+res.status);err.detail=body.detail;throw err;}
  return body;
}
function select(number,open=true){
  if(selected!==null)drafts.set(selected,$('message').value);
  confirmedPayload=null;selected=number;$('message').value=drafts.get(number)||'';
  if(open)document.body.classList.add('open');
  render(true);
}
function render(bottom=false){
  const groups=new Map();
  for(const item of messages){const n=key(item.number);if(!groups.has(n))groups.set(n,[]);groups.get(n).push(item);}
  if(selected && !groups.has(selected))groups.set(selected,[]);
  const buttons=[];
  for(const [number,items] of groups){
    const label=name(number)||'Bez numeru',btn=node('button','thread',''),summary=node('span','summary','');
    if(!matches(label+' '+number+' '+(items[0]?.text||'')))continue;
    btn.setAttribute('aria-current',String(number===selected));btn.onclick=()=>select(number);
    summary.append(node('strong','',label),node('small','',items[0]?.text||number));
    btn.append(node('span','avatar',initials(label)),summary);buttons.push(btn);
  }
  if(book)renderContacts();
  else $('threads').replaceChildren(...buttons);
  if(!book&&!buttons.length)$('threads').append(node('p','','Brak rozmów w tej pamięci.'));
  const label=name(selected)||'Wybierz rozmowę';
  $('title').textContent=label;$('subtitle').textContent=selected && label!==selected?selected:'';$('avatar').textContent=initials(label);
  $('send').disabled=!selected||busy;$('message').disabled=!selected||busy;
  $('count').textContent=$('message').value.length+' / 160';
  const feed=$('feed'), nearEnd=feed.scrollHeight-feed.scrollTop-feed.clientHeight<45;
  const existing=new Map([...feed.children].map(el=>[el.dataset.signature,el]));
  const rows=(groups.get(selected)||[]).slice().reverse().map(item=>{
    const signature=JSON.stringify([selected,label,item.id,item.date,item.text,item.tag]);
    if(existing.has(signature))return existing.get(signature);
    const outgoing=String(item.tag)==='2', draft=String(item.tag)==='3';
    const row=node('article',outgoing?'msg sent':'msg','');
    const who=(outgoing?'Do: ':draft?'Szkic: ':'Od: ')+label+(selected!==label?' · '+selected:'');
    const stamp=String(item.date||'').replace(/^(\d\d),(\d\d),(\d\d),(\d\d),(\d\d).*$/,'$3.$2.20$1 · $4:$5');
    const meta=node('div','meta',stamp),del=node('button','','Usuń');
    row.dataset.signature=signature;
    del.onclick=async()=>{
      if(del.disabled)return;
      del.disabled=true;
      const store=$('store').value;
      try{
        await request('/sms/'+encodeURIComponent(item.id),'DELETE');
        if(store===$('store').value){
          version++;loading=false;
          messages=messages.filter(m=>String(m.id)!==String(item.id));
          render();
        }
        notice('Usunięto wiadomość.');
      }catch(e){notice(e.message);del.disabled=false;}
    };
    meta.append(del);row.append(node('small','',who),node('p','bubble',item.text??'Treść niedostępna'),meta);return row;
  });
  if(!rows.length)rows.push(feed.querySelector('.blank')||node('p','blank','Napisz pierwszą wiadomość.'));
  const keep=new Set(rows);
  for(const child of [...feed.children])if(!keep.has(child))child.remove();
  rows.forEach((row,i)=>{if(feed.children[i]!==row)feed.insertBefore(row,feed.children[i]||null);});
  if(bottom||nearEnd)feed.scrollTop=feed.scrollHeight;
}
function notice(s){$('status').textContent=s;}
async function refresh(){
  const rev=++version;loading=true;
  try{
    const data=await request('/sms?limit=500&store='+$('store').value);
    if(rev!==version)return;
    const changed=JSON.stringify(messages)!==JSON.stringify(data.messages);
    messages=data.messages;
    if(selected===null && messages.length)select(key(messages[0].number),false);
    else if(changed || !messages.length)render();
  }catch(e){if(rev===version){notice(e.message);if(!messages.length&&!book&&!selected)$('threads').replaceChildren(node('p','',e.message));}}
  finally{if(rev===version)loading=false;}
}
$('new').onclick=()=>{if(book)editContact();else $('newDialog').showModal();};
$('contact').onchange=()=>{$('manualLabel').hidden=!!$('contact').value;$('manual').required=!$('contact').value;};
$('choose').onsubmit=async e=>{
  e.preventDefault();
  const button=e.submitter;button.disabled=true;
  try{
    const number=$('contact').value || (await request('/contacts/resolve?value='+encodeURIComponent($('manual').value))).number;
    select(number);$('newDialog').close();$('message').focus();
  }catch(err){$('chooseError').textContent=err.message;}finally{button.disabled=false;}
};
$('back').onclick=()=>document.body.classList.remove('open');
document.querySelectorAll('.cancel').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('store').onchange=()=>{messages=[];select(defaultNumber,false);refresh();};
$('message').oninput=()=>{$('count').textContent=$('message').value.length+' / 160';};
$('compose').onsubmit=async e=>{
  e.preventDefault();if(busy||!selected)return;
  const number=selected,text=$('message').value,payload={number,message:text};
  busy=true;render();notice('Wysyłanie…');
  try{
    try{await request('/sms','POST',payload);}
    catch(err){if(!err.detail?.confirm_number)throw err;
      if(confirmedPayload!==JSON.stringify(payload)){
        confirmedPayload=JSON.stringify(payload);
        notice('Nietypowy numer '+err.detail.confirm_number+'. Kliknij Wyślij SMS ponownie, aby potwierdzić.');
        return;
      }
      await request('/sms','POST',{...payload,confirmed:true});
    }
    confirmedPayload=null;drafts.delete(number);if(selected===number)$('message').value='';
    notice('Modem potwierdził wysyłkę.');await refresh();
  }catch(err){notice(err.message);}finally{busy=false;render();}
};
$('settings').onclick=async()=>{
  $('settingsDialog').showModal();$('save').disabled=true;
  try{const state=await request('/forwarding');$('recipient').value=state.recipient||'';$('enabled').checked=state.enabled;$('forwardStatus').textContent=state.last_error||'';$('save').disabled=false;}
  catch(e){$('forwardStatus').textContent=e.message;}
};
$('forward').onsubmit=async e=>{
  e.preventDefault();$('save').disabled=true;
  try{await request('/forwarding','PUT',{enabled:$('enabled').checked,recipient:$('recipient').value||null});$('settingsDialog').close();}
  catch(err){$('forwardStatus').textContent=err.message;}finally{$('save').disabled=false;}
};
function setTab(showBook){
  book=showBook;document.body.classList.toggle("directory",book);
  document.body.classList.remove('open');
  $('bookTab').setAttribute('aria-pressed',String(book));
  $('inboxTab').setAttribute('aria-pressed',String(!book));
  $('listTitle').textContent=book?'Kontakty':'Rozmowy';
  $('new').textContent=book?'＋ Dodaj':'＋ Nowa';
  $('new').title=book?'Dodaj kontakt':'Nowa rozmowa';
  $('search').value='';$('search').placeholder=book?'Szukaj kontaktu…':'Szukaj rozmowy…';
  render();
}
function editContact(c){
  editing=c?.id??null;
  $('entryTitle').textContent=c?'Edytuj kontakt':'Dodaj kontakt';
  $('entryName').value=c?.name||'';$('entryNumber').value=c?.number||'';
  $('entryNick').value=c?.nickname||'';$('entryEmail').value=c?.email||'';
  $('entryError').textContent='';$('entry').showModal();
}
function renderContacts(){
  const table=node('table','directoryTable',''),head=table.createTHead().insertRow(),body=table.createTBody();
  for(const label of ['ID','Imię i nazwisko','Pseudonim','Telefon','E-mail','Akcje'])head.append(node('th','',label));
  for(const c of contacts.filter(c=>matches([c.id,c.name,c.nickname,c.number,c.email].join(' ')))){
    const row=body.insertRow(), action=node('button','openContact',c.name);
    row.insertCell().textContent=c.id;row.insertCell().append(action);
    for(const value of [c.nickname,c.number,c.email])row.insertCell().textContent=value||'—';
    action.onclick=()=>{if(!c.number)return editContact(c);setTab(false);select(key(c.number));};
    const actions=row.insertCell(),edit=node('button','','Edytuj'),del=node('button','','Usuń');
    edit.onclick=()=>editContact(c);
    del.onclick=async()=>{
      if(del.textContent==='Usuń'){del.textContent='Potwierdź usunięcie';return;}
      del.disabled=true;
      try{await request('/contacts/'+c.id,'DELETE');await loadContacts();render();}
      catch(e){notice(e.message);del.disabled=false;}
    };
    actions.append(edit,del);
  }
  $('threads').replaceChildren(table);
}
async function loadContacts(){
  contacts=await request('/contacts');
  const select=$('contact');select.replaceChildren();
  if(defaultNumber)select.add(new Option(name(defaultNumber)+' · domyślny · '+defaultNumber,defaultNumber));
  for(const c of contacts){if(c.number && key(c.number)===defaultNumber)continue;const opt=new Option(c.name+' · '+(c.number||'brak numeru'),c.number);opt.disabled=!c.number;select.add(opt);}
  select.add(new Option('Wpisz numer ręcznie',''));select.selectedIndex=0;select.onchange();
}
$('entryForm').onsubmit=async e=>{
  e.preventDefault();const button=e.submitter;button.disabled=true;
  try{
    await request(editing===null?'/contacts':'/contacts/'+editing,editing===null?'POST':'PUT',{name:$('entryName').value,number:$('entryNumber').value,nickname:$('entryNick').value,email:$('entryEmail').value});
    await loadContacts();$('entry').close();render();
  }catch(err){$('entryError').textContent=err.message;}finally{button.disabled=false;}
};
$('bookTab').onclick=()=>setTab(true);$('inboxTab').onclick=()=>setTab(false);
$('search').oninput=()=>render();
for(const id of ['manual','entryNumber'])$(id).onblur=()=>{if(/^[+0-9\s().-]+$/.test($(id).value))$(id).value=key($(id).value);};
async function init(){
  try{defaultNumber=(await request('/preferences')).default_number||null;selected=defaultNumber;await loadContacts();}catch(e){notice(e.message);}
  render();await refresh();
  setInterval(()=>{if(!document.hidden&&!busy&&!loading)refresh();},15000);
}
init();
