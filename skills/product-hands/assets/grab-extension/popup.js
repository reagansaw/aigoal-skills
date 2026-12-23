const $ = i => document.getElementById(i); let tab, data;
const slug = s => (s.replace(/[\\/:*?"<>|~%#\x00-\x1f]/g, ' ').replace(/_+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 40).replace(/[. ]+$/, '') || '产品');
const show = j => { $('msg').textContent = j.msg; $('go').disabled = j.state === 'running' || !data; if (data || j.state === 'running') $('go').textContent = j.state === 'running' ? '正在存…' : '再存一次'; };
chrome.runtime.onMessage.addListener(m => { if (m.type === 'progress') show(m.job); });
(async () => {
  const old = await chrome.runtime.sendMessage({ type: 'status' }).catch(() => null);
  try {
    [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['page.js'] });
    data = (await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: () => globalThis.__aigoalGrab.collect() }))[0].result;
  } catch (e) { $('go').textContent = '这一页不能用'; $('msg').textContent = '请先打开产品页，再按一次。'; if (old) show(old); return; }
  $('t').textContent = data.title;
  data.videos.forEach((v, i) => {
    const l = document.createElement('label'), c = document.createElement('input'); c.type = 'checkbox'; c.className = 'v'; c.value = i; c.checked = i === 0;
    const p = document.createElement('video'); p.muted = p.loop = true; p.preload = 'metadata'; p.onmouseenter = () => p.play().catch(() => {}); p.onmouseleave = () => p.pause();
    p.onerror = () => { const d = document.createElement('div'); d.className = 'ph'; d.textContent = '不能预览'; p.replaceWith(d); }; p.src = v.url;
    const s = document.createElement('span'); s.textContent = `影片 ${i + 1}` + (v.from === 'player' ? '（页面正在用）' : v.from === 'loaded' ? '（刚刚播过）' : '');
    l.append(c, p, s); $('list').append(l);
  });
  if (data.images.length) { $('pl').hidden = false; $('pt').textContent = `也要产品照片（${data.images.length} 张）`; }
  $('go').textContent = '存下来';
  const ready = () => { $('go').disabled = !document.querySelector('.v:checked') && !$('ph').checked; };
  document.addEventListener('change', ready); ready();
  if (!data.videos.length) $('msg').textContent = '还没看到影片。先在页面按播放，等它动了，再按一次插件。\n还是没有，就用录屏。';
  if (old) show(old);
})();
$('go').onclick = () => {
  const base = `aigoal__${slug(data.title)}__`;
  const images = $('ph').checked ? data.images.map((url, i) => ({ url, name: `${base}照片-${String(i + 1).padStart(2, '0')}.${url.split('?')[0].match(/\.(png|webp|jpe?g|avif)$/i)?.[1] || 'jpg'}` })) : [];
  show({ state: 'running', msg: '开始存…' });
  chrome.runtime.sendMessage({ type: 'start', tabId: tab.id, data, base, videos: [...document.querySelectorAll('.v:checked')].map(c => data.videos[c.value]), images });
};
