/* All changes still work with ordinary same-origin form POSTs. Never cache draft content. */
'use strict';
(() => {
  const one = (s,root=document) => root.querySelector(s);
  const all = (s,root=document) => Array.from(root.querySelectorAll(s));
  const to = (node,text) => { if (node) node.textContent = text; };
  const alert = one('[data-pick-alert]');
  let timer=0;
  const notify=(text,problem=false) => {
    if (!alert) return;
    clearTimeout(timer);
    alert.hidden=false;
    alert.classList.toggle('error',problem);
    alert.textContent=text;
    timer=setTimeout(()=>{alert.hidden=true;},problem?8000:2800);
  };
  const urlOf=(target) => {
    const u=new URL(target,location.href);
    if (u.origin!==location.origin) throw new Error('操作地址异常，请刷新本页。');
    return u;
  };
  const send=async (form,button,kind) => {
    const data = new FormData(form);
    if (button?.name) data.append(button.name,button.value);
    const path = button?.getAttribute('formaction') || form.action;
    const body = form.enctype==='multipart/form-data' ? data : new URLSearchParams(data);
    const r=await fetch(urlOf(path),{method:'POST',body,headers:{'X-Brief-Interaction':kind},redirect:'error'});
    if (!r.headers.get('content-type')?.includes('application/json')) {
      throw new Error(r.status===403 ? '身份或来源验证未通过。请从快报专用窗口重新打开。' :
                      r.status===413 ? '文件过大，请选择 10 MB 内的 PNG。' : '暂时无法保存，请检查私网连接。');
    }
    const result=await r.json();
    if (!r.ok) throw new Error(result.error||'没有保存成功，请重试。');
    return result;
  };
  const errorText=e=>e instanceof TypeError ? '网络暂时不可用。请检查连接后重试，当前页面的输入仍在。' : e.message;
  const dirty = new Set();
  let pending=0, leaving=false;
  const lock = form => {
    if (form.getAttribute('aria-busy')==='true') return false;
    form.setAttribute('aria-busy','true');pending++;return true;
  };
  const unlock = form => { form.removeAttribute('aria-busy');pending--; };
  const refresh = () => {leaving=true;location.reload();};
  window.addEventListener('beforeunload',e=>{
    if (!leaving && (dirty.size || pending>0)) {e.preventDefault();e.returnValue='';}
  });
  window.addEventListener('pageshow',e=>{if (e.persisted && !dirty.size) refresh();});
  all('[data-read-link]').forEach(link=>link.addEventListener('click',()=>{
    const story=link.closest('[data-story]');
    try {
      sessionStorage.setItem('brief-back',JSON.stringify({
        route:location.pathname+location.search,eid:link.pathname.split('/').pop(),anchor:story?.id||''
      }));
    } catch {}
  }));
  all('[data-return]').forEach(link=>{
    try {
      const last=JSON.parse(sessionStorage.getItem('brief-back'));
      if (link.dataset.return===last?.eid && urlOf(last.route).pathname==='/')
        link.href=urlOf(last.route).href+'#'+(last.anchor||'story-'+last.eid);
    } catch {}
  });
  const noteForm=one('[data-opinion]');
  for (const form of all('[data-edit], [data-opinion]')) {
    form.addEventListener('input',()=>{
      dirty.add(form);
      if (form===noteForm) to(one('[data-note-state]'),'尚未保存');
    });
  }
  function reflectChoice(form,picked,wrong) {
    const button=one('.pick',form);
    form.elements.namedItem('select').value=picked?'no':'yes';
    const blocked=!picked && (wrong ?? form.dataset.wrong==='true');
    button.disabled=blocked;
    button.setAttribute('aria-pressed',String(picked));
    to(one('.pick-symbol',button),picked?'✓':blocked?'×':'＋');
    to(one('.pick-caption',button),picked?'已加入今日稿':blocked?'已标错':'加入今日稿');
    form.closest('.story')?.classList.toggle('chosen',picked);
  }
  function reflectPicks(info) {
    for (const node of all('[data-count-picks]')) {
      to(node,info.count);
      if (node.tagName==='EM') node.hidden=!info.count;
    }
    const tray=one('[data-tray]');
    if (tray) tray.hidden=!info.count;
    const empty=one('[data-empty-picks]');
    if (empty) empty.hidden=!!info.count;
    const list=one('[data-pick-list]');
    if (list) {
      list.replaceChildren();
      for (const item of info.selected) {
        const li=document.createElement('li'),a=document.createElement('a');
        a.href='/event/'+Number(item.id);to(a,item.title);
        li.append(a);list.append(li);
      }
    }
    all('[data-pick]').forEach(f=>reflectChoice(f,info.ids.includes(Number(f.dataset.pick))));
  }
  const saveReading=async(form,button)=>{
    if (!lock(form)) throw new Error('正在保存，请稍等。');
    try {
      const beforeText=form.elements.personal?.value, beforeShare=form.elements.share?.checked;
      const data=await send(form,button,'reading');
      if (form===noteForm) {
        form.elements.note_hash.value=data.note_hash;
        if (form.elements.personal.value!==beforeText || form.elements.share.checked!==beforeShare) {
          dirty.add(form);
          to(one('[data-note-state]'),'还有新的修改');
          throw new Error('输入有新变化，请再保存一次。');
        }
        form.elements.share.checked=!!data.share;
        to(one('[data-note-state]'),data.message);
        to(one('[data-note-label]'),form.elements.personal.value.trim()?'已保存':'可选');
        dirty.delete(form);
      }
      if (form.hasAttribute('data-verdict')) {
        form.elements.previous.value=data.verdict;
        let chosen='可跳过';
        for (const b of all('button[name=verdict]',form)) {
          b.setAttribute('aria-pressed',String(b.value===data.verdict));
          if (b.value===data.verdict) chosen=b.textContent;
        }
        to(one('[data-check-label]'),chosen);
        to(one('[data-meaning]'),({
          confirmed:'你已对过原文。再点一次可撤销。',
          unclear:'写稿时保留出处，提示仍有疑问。',
          wrong:'暂停使用这条素材。再点一次「错误」可撤销。'
        })[data.verdict]||'不需要核对时，直接往下看。');
        for (const f of all('.join-line [data-pick]')) {
          f.dataset.wrong=String(data.verdict==='wrong');
          reflectChoice(f,one('.pick',f).getAttribute('aria-pressed')==='true');
        }
      }
      return data;
    } finally {unlock(form);}
  };
  if (noteForm) noteForm.elements.personal.addEventListener('input',()=>{
    if (!noteForm.elements.personal.value.trim()) noteForm.elements.share.checked=false;
  });
  const saveNoteIfNeeded=async()=>{
    if (noteForm && dirty.has(noteForm)) await saveReading(noteForm);
  };
  let picks=Promise.resolve();
  for (const form of all('[data-pick]')) {
    form.dataset.wrong=String(one('.pick',form).disabled);
    form.addEventListener('submit',e=>{
      e.preventDefault();
      if (!lock(form)) return;
      const want=form.elements.namedItem('select').value;
      picks=picks.then(async()=>{
        try {
          await saveNoteIfNeeded();
          form.elements.namedItem('select').value=want;
          const data=await send(form,null,'selection');
          reflectPicks(data);
          notify((want==='yes'?'已加入今日稿':'已移出今日稿')+' · 本期 '+data.count+' 条');
        } catch(err) {notify(errorText(err),true);} finally {unlock(form);}
      });
    });
  }
  for (const form of all('form[data-reading]')) {
    form.addEventListener('submit',async e=>{
      e.preventDefault();
      try {
        if (form!==noteForm && !form.hasAttribute('data-verdict')) await saveNoteIfNeeded();
        const data=await saveReading(form,e.submitter);
        if (form.dataset.readAndOpen && data.reload && !dirty.size) {
          const target=urlOf(form.dataset.readAndOpen);
          try {sessionStorage.setItem('brief-back',JSON.stringify({route:location.pathname+location.search,
                eid:target.pathname.split('/').pop(),anchor:form.closest('[data-story]')?.id||''}));} catch {}
          leaving=true;location.assign(target);
        } else if (data.reload && !dirty.size) refresh(); else notify(data.message);
      } catch(err) {notify(errorText(err),true);}
    });
  }
  for (const form of all('[data-version-action]')) {
    form.addEventListener('submit',async e=>{
      if (e.defaultPrevented) return;
      e.preventDefault();
      if (dirty.size && !dirty.has(form)) {
        notify('请先点「保存这版」，再进行其他操作。',true);return;
      }
      if (!lock(form)) return;
      try {
        const task=send(form,e.submitter,'edition');
        form.inert=true;
        const data=await task;
        dirty.delete(form);
        const dest=urlOf(data.url);
        if (form.action.endsWith('/scenes')&&!e.submitter?.hasAttribute('formaction')) {
          try {sessionStorage.setItem('brief-y',JSON.stringify([dest.pathname,window.scrollY]));} catch {}
        }
        leaving=true;
        location.assign(dest);
      } catch(err) {notify(errorText(err),true);} finally {form.inert=false;unlock(form);}
    });
  }
  try {
    const item=JSON.parse(sessionStorage.getItem('brief-y'));
    if (item) {
      sessionStorage.removeItem('brief-y');
      if (location.pathname===item[0]) requestAnimationFrame(()=>window.scrollTo(0,item[1]));
    }
  } catch {}
  const pulse=async()=>{
    try {
      const reply=await fetch(urlOf(document.body.dataset.desk),{method:'POST',body:'{}',
        headers:{'Content-Type':'application/json','X-Brief-CSRF':one('#desk-token input').value}});
      if (!reply.ok) return;
      const data=await reply.json(),node=one('[data-online]');
      to(node,data.paused?'AI 已暂停':data.online?'Codex 已连接':'Codex 待连接');
      node?.classList.toggle('on',!!data.online&&!data.paused);
    } catch {to(one('[data-online]'),'正在重连');}
  };
  if (document.body.dataset.desk) {
    pulse();setInterval(pulse,25000);
    document.addEventListener('visibilitychange',pulse);
  }
  for (const el of all('[data-watch]')) {
    const update=async()=>{
      if (!document.hidden && !pending) {
        try {
          const r=await fetch(urlOf(el.dataset.watch));
          if (r.ok) {
            const data=await r.json();
            if (!data.active || el.dataset.job && Number(el.dataset.job)!==data.job) {
              if (!dirty.size) refresh(); else {
                to(one('[data-activity]',el),'处理已结束。先保存你的修改，再刷新查看。');
                notify('已处理完。你有未保存的输入，请保存后刷新。');
              }
              return;
            }
            if (data.state==='running') to(one('[data-activity]',el),'Codex 正在处理，请稍候…');
          }
        } catch {}
      }
      setTimeout(update,4000);
    };
    setTimeout(update,3000);
  }
  for (const btn of all('[data-copy]')) btn.addEventListener('click',async()=>{
    const field=document.getElementById(btn.dataset.copy);
    try {await navigator.clipboard.writeText(field.value);notify('已复制');}
    catch {field.hidden=false;field.focus();field.select();notify('请按 Ctrl+C 复制选中的文字');}
  });
  const board=one('[data-screenplay]');
  if (!board) return;
  const cards=all('[data-scene]',board);
  const initialLines=()=>JSON.stringify(cards.filter(c=>one('input[name^=decision_]:checked',c).value!=='drop').map(c=>one('[data-voice]',c).value));
  const before=initialLines();
  function stats() {
    let pending=0, kept=0, revise=0, removed=0;
    const lines=[];
    for (const c of cards) {
      const decision=one('input[name^=decision_]:checked',c).value;
      if (decision==='keep') kept++;
      if (decision==='revise') revise++;
      if (decision==='pending') pending++;
      if (decision==='drop') removed++; else lines.push(one('[data-voice]',c).value);
      c.dataset.choice=decision;
      const toc=one('[data-to="'+c.dataset.scene+'"]');
      if (toc) {
        toc.dataset.choice=decision;
        to(one('b',toc),one('[name^=heading_]',c).value);
      }
      to(one('[data-scene-state]',c),{keep:'已保留',revise:'待改写',drop:'已移出',pending:'待审'}[decision]);
    }
    const content=lines.join('\n\n'),size=[...content.replace(/\s/g,'')].length;
    to(one('[data-review-count]'),kept+' 保留 · '+revise+' 待改 · '+removed+' 移出 · '+pending+' 待审');
    to(one('[data-total-text]'),size+' 字 · 约 '+Math.ceil(size/4)+' 秒');
    one('#readthrough').value=content;
    const message=one('[data-consistency]');
    const changed=message.dataset.stale==='yes'||initialLines()!==before;
    message.classList.toggle('attention',changed);
    to(message,changed?'口播有变动，请检查配文里有没有遗漏或多余的内容。':'定稿前，再看一遍开头、过渡和配文。');
    one('[data-keep-rest]').hidden=!pending;
  }
  function showView(mode) {
    const reading=mode==='narration';
    one('[data-narration]').hidden=!reading;
    one('[data-shots]').hidden=reading;
    all('[data-view]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.view===mode)));
    if (!reading) return;
    const area=one('[data-reading-lines]');area.replaceChildren();
    cards.filter(c=>c.dataset.choice!=='drop').forEach(c=>{
      const b=document.createElement('button');b.type='button';b.className='spoken';
      to(b,one('[data-voice]',c).value);
      b.addEventListener('click',()=>{
        showView('storyboard');c.scrollIntoView({block:'start'});one('[data-voice]',c).focus({preventScroll:true});
      });
      area.append(b);
    });
    if (!area.children.length) to(area,'所有段落都已移出。你可以在逐镜审稿里恢复。');
  }
  one('[data-preview-switch]').hidden=false;
  all('[data-view]').forEach(b=>b.addEventListener('click',()=>showView(b.dataset.view)));
  all('[data-to]').forEach(a=>a.addEventListener('click',()=>showView('storyboard')));
  board.addEventListener('input',stats);
  one('[data-keep-rest]').addEventListener('click',()=>{
    for (const c of cards) if (c.dataset.choice==='pending') one('.keep input',c).checked=true;
    dirty.add(board);stats();
  });
  all('[data-open-source]').forEach(link=>link.addEventListener('click',()=>{
    const panel=one('#attachments');if (!panel) return;
    panel.open=true;
    const select=one('select[name=ref]',panel);
    if (link.dataset.openSource.startsWith('R')) select.value=link.dataset.openSource;
  }));
  stats();
})();
