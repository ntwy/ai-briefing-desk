'use strict';
for (const field of document.querySelectorAll('[data-count]')) {
  const counter = document.getElementById(field.dataset.count);
  const refresh = () => {counter.textContent = [...field.value.trim()].length + ' 字';};
  field.addEventListener('input', refresh);
  refresh();
}
for (const form of document.querySelectorAll('form.filterform')) {
  form.addEventListener('change', () => form.requestSubmit());
}
const draft = document.querySelector('form[data-draft]');
if (draft) {
  const lock = () => {
    for (const b of document.querySelectorAll('[data-requires-save]')) b.disabled = true;
    document.querySelector('#save-note').textContent = '有未保存的修改，请先保存并核对新版。';
  };
  draft.addEventListener('input',lock);
  draft.addEventListener('change',lock);
  for (const button of document.querySelectorAll('[data-insert-note]')) {
    button.addEventListener('click', () => {
      const body = draft.elements.namedItem('script');
      const next = [body.value.trimEnd(),button.dataset.insertNote].filter(Boolean).join('\n\n');
      if (next.length > body.maxLength) {
        window.alert('追加后将超过正文长度限制，请先精简正文。');
        return;
      }
      body.value = next;
      body.dispatchEvent(new Event('input',{bubbles:true}));
      body.focus();
      body.setSelectionRange(next.length,next.length);
      body.scrollTop=body.scrollHeight;
    });
  }
}
for (const form of document.querySelectorAll('form[data-confirm]')) {
  form.addEventListener('submit', e => {if (!window.confirm(form.dataset.confirm)) e.preventDefault();});
}
for (const form of document.querySelectorAll('.save')) {
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const b = form.querySelector('button');
    b.disabled = true;
    try {
      const reply=await fetch(form.action, {method:'POST', body:new FormData(form), headers:{'X-Brief-Interaction':'bookmark'}});
      if (!reply.ok) throw new Error('收藏状态未保存');
      const on=(await reply.json()).star;
      b.classList.toggle('marked',on);
      b.setAttribute('aria-pressed',String(on));
      b.title=on?'取消收藏':'收藏';b.setAttribute('aria-label',b.title);
      form.querySelector('[name=value]').value=on?'0':'1';
    } catch(e) { window.alert('保存失败，请刷新重试。'); } finally {b.disabled = false;}
  });
}
