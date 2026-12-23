// 全部工作在后台做：popup 关掉也不会断。影片先存，照片后存。
const names = new Map(); // 网址 → 我们要的档名（Chrome 在这里只给原本的档名）
chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
  const mine = item.byExtensionId === chrome.runtime.id;
  const p = ((mine && (names.get(item.url) || (item.url.startsWith('data:') && names.get('data')))) || item.filename).split('__');
  if (p[0] === 'aigoal' && p.length === 3) suggest({ filename: `aigoal产品/${p[1]}/${p[2]}`, conflictAction: 'uniquify' });
  else suggest();
});
const badge = (t, c) => { chrome.action.setBadgeText({ text: t }); if (c) chrome.action.setBadgeBackgroundColor({ color: c }); };
let job = null;
const say = (state, msg) => { job = { state, msg }; chrome.runtime.sendMessage({ type: 'progress', job }).catch(() => {}); };

async function save({ url, name }) {
  try {
    names.set(url.startsWith('data:') ? 'data' : url, name);
    const id = await chrome.downloads.download({ url, filename: name });
    for (;;) {
      const [d] = await chrome.downloads.search({ id });
      if (d?.state === 'complete') return /text\/html|xml/.test(d.mime || '') ? { name, ok: false, why: '网站给的不是影片' } : { name, ok: d.fileSize > 0 };
      if (!d || d.state === 'interrupted') return { name, ok: false, why: d?.error || '下载断了' };
      await new Promise(r => setTimeout(r, 300));
    }
  } catch (e) { return { name, ok: false, why: String(e.message || e) }; }
}
async function hls(tabId, url, name) {
  try {
    const r = await chrome.scripting.executeScript({ target: { tabId }, args: [url, name],
      func: async (u, n) => { try { return await globalThis.__aigoalGrab.saveHls(u, n); } catch (e) { return { name: n, ok: false, why: e.message }; } } });
    return r[0].result || { name, ok: false, why: '页面没有回应' };
  } catch (e) { return { name, ok: false, why: String(e.message || e) }; }
}
async function start({ tabId, data, base, videos, images }) {
  const alive = setInterval(() => chrome.runtime.getPlatformInfo(), 20000), res = [];
  badge('…', '#0b6b4f');
  try {
    for (const [i, v] of videos.entries()) {
      say('running', `正在存影片 ${i + 1} / ${videos.length}…\n小画面可以关，图标出现 ✓ 就是好了。`);
      const name = `${base}影片-${i + 1}`;
      const ext = v.url.match(/\.(webm|mov)(\?|#|$)/i)?.[1] || 'mp4';
      let r = v.hls ? await hls(tabId, v.url, name) : await save({ url: v.url, name: `${name}.${ext}` });
      if (!r.ok && v.alt) r = await hls(tabId, v.alt, name); // 直接下载不行，改用分段的那一份
      res.push({ kind: 'v', url: v.url, ...r });
    }
    if (images.length) say('running', '影片存了，正在存照片…');
    res.push(...(await Promise.all(images.map(save))).map(r => ({ kind: 'p', ...r })));
    const info = { 产品: data.title, 网址: data.url, 页面上写的尺寸: data.sizes, 档案: res.map(r => ({ 名: r.name.split('__')[2], 成功: r.ok, 原因: r.why, 来源: r.url })),
      页面上看到的影片: data.videos.map(v => ({ 从哪里看到: v.from, 分段: v.hls, 网址: v.url })), 用途: '只用来核对产品' };
    await save({ url: 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(info, null, 2)), name: base + '产品.json' });
  } finally { clearInterval(alive); }
  const v = res.filter(r => r.kind === 'v'), bad = v.filter(r => !r.ok), p = res.filter(r => r.kind === 'p' && r.ok).length;
  badge(bad.length ? '!' : '✓', bad.length ? '#b3261e' : '#0b6b4f');
  say('done', (v.length - bad.length ? `存了 ${v.length - bad.length} 支影片` : '没有存到影片') + (p ? `、${p} 张照片` : '') + '\nDownloads → aigoal产品' +
    (bad.length ? `\n${bad.length} 支存不到（${bad[0].why || '网站不给'}）。` + (bad.some(r => /加密/.test(r.why)) ? '请直接跟卖家要。' : '请用录屏。') : ''));
}
chrome.runtime.onMessage.addListener((m, _s, reply) => {
  if (m.type === 'start' && job?.state !== 'running') start(m).catch(e => { badge('!', '#b3261e'); say('done', '出错了：' + e.message); });
  if (m.type === 'status') { reply(job); if (job?.state === 'done') { job = null; badge(''); } }
});
