// 在产品页里跑：只读这一页已经载入的东西，不登入、不换网址、不解密。
(() => {
  const clean = s => s.replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&').replace(/\\\//g, '/').replace(/&quot;/g, '"').replace(/&amp;/g, '&');
  const abs = u => { try { return new URL(u, location.href).href; } catch { return ''; } };
  const isVideo = u => /^https?:/.test(u) && /\.(mp4|m3u8|webm|mov)(\?|#|$)/i.test(u);

  function collect() {
    const found = new Map();
    const add = (u, from, score) => {
      if (!u) return;
      u = abs(clean(u));
      if (u.split(/[?#]/)[0] === location.href.split(/[?#]/)[0]) return;
      if (!isVideo(u) && !(from === 'player' && /^https?:/.test(u))) return;
      const path = u.split(/[?#]/)[0], hls = /\.m3u8$/i.test(path), key = path.replace(/(\.hls)?\.(m3u8|mp4)$/i, '');
      // 同一支影片有 mp4 又有分段的：用 mp4，分段的留做后备
      const old = found.get(key) || { score: 0 }, top = score > old.score ? { from, score } : { from: old.from, score: old.score };
      const mp4 = hls ? (old.hls === false ? old.url : null) : (old.hls === false && old.score >= score ? old.url : u), seg = hls ? u : (old.hls ? old.url : old.alt);
      found.set(key, { url: mp4 || seg, hls: !mp4, alt: mp4 ? seg : undefined, ...top });
    };
    document.querySelectorAll('video').forEach(v => {
      const big = v.clientWidth * v.clientHeight > 40000 ? 20 : 0;
      [v.currentSrc, v.src, ...[...v.querySelectorAll('source')].map(s => s.src)].forEach(u => add(u, 'player', 100 + big));
    });
    performance.getEntriesByType('resource').forEach(r => add(r.name, 'loaded', 60));
    document.querySelectorAll('meta[property^="og:video"]').forEach(m => add(m.content, 'meta', 50));
    const html = clean(document.documentElement.innerHTML);
    for (const m of html.matchAll(/https?:\/\/[^\s"'<>\\]+?\.(?:mp4|m3u8|webm)(?:\?[^\s"'<>\\]*)?/gi)) add(m[0], 'page', 30);

    const full = u => u
      .replace(/(\/images\/I\/[^.\/]+)\._[^\/]*_\.(\w+)$/, '$1.$2')          // Amazon
      .replace(/(@resize[^\/]*|_tn)$/, '')                                    // Shopee
      .replace(/(\.(?:jpg|jpeg|png))_\d+x\d+[^\/]*$/i, '$1');                 // Lazada
    const imgs = new Map();
    document.querySelectorAll('img').forEach(i => {
      const y = i.getBoundingClientRect().top + scrollY, u = abs(i.currentSrc || i.src);
      if (!/^https?:/.test(u) || /\.(svg|gif)(\?|$)/i.test(u) || y > 1600) return;
      const area = i.naturalWidth * i.naturalHeight, f = full(u);
      if (area < 90000 && f === u) return;
      if (Math.min(i.naturalWidth, i.naturalHeight) < 30) return;
      const k = f.split('?')[0]; if (!imgs.has(k) || imgs.get(k).area < area) imgs.set(k, { url: f, area });
    });

    const title = ((document.querySelector('#productTitle') || [...document.querySelectorAll('h1')].find(h => h.offsetHeight > 5 && h.innerText.trim()))?.innerText || document.title).trim().replace(/\s+/g, ' ').slice(0, 200);
    const lines = document.body.innerText.split('\n').map(s => s.trim()).filter(Boolean);
    const sizes = [...new Set(lines.filter(s => s.length < 220 &&
      (/\d\s*(cm|mm|inch(es)?|in\b|["”″]|厘米|公分)/i.test(s) || /(dimensions?|ukuran|尺寸|容量|capacity)\s*[:：]/i.test(s))))].slice(0, 25);
    return {
      title, url: location.origin + location.pathname, sizes,
      videos: [...found.values()].sort((a, b) => b.score - a.score).slice(0, 12),
      images: [...imgs.values()].sort((a, b) => b.area - a.area).slice(0, 12).map(x => x.url)
    };
  }

  const text = async u => { const r = await fetch(u); if (!r.ok) throw new Error('HTTP ' + r.status); return r.text(); };
  // 分段影片（HLS）：挑最清楚的一条，接回一个档。有加密就停，不处理。
  async function saveHls(url, base) {
    let body = await text(url), L = body.split(/\r?\n/);
    if (/#EXT-X-STREAM-INF/.test(body)) {
      const opts = [];
      L.forEach((l, i) => { if (l.startsWith('#EXT-X-STREAM-INF')) {
        const next = L.slice(i + 1).find(x => x && !x.startsWith('#'));
        if (next) opts.push({ bw: +(l.match(/[:,]BANDWIDTH=(\d+)/)?.[1] || 0), u: new URL(next, url).href }); } });
      const best = opts.sort((a, b) => b.bw - a.bw)[0];
      if (!best) throw new Error('读不到影片清单');
      url = best.u;
    }
    const one = async (u) => {
      const b = await text(u), ls = b.split(/\r?\n/);
      if (/#EXT-X-KEY:(?!METHOD=NONE)/.test(b)) throw new Error('影片有加密，不能存');
      if (!/#EXT-X-ENDLIST/.test(b)) throw new Error('这是直播，不能存');
      const parts = []; let off = {};
      const range = (s, uri) => { const [n, o] = s.split('@').map(Number); const st = o ?? off[uri] ?? 0; off[uri] = st + n; return `bytes=${st}-${st + n - 1}`; };
      let br = null, map = false;
      for (const l of ls) {
        if (l.startsWith('#EXT-X-MAP')) { map = true; const v = new URL(l.match(/URI="([^"]+)"/)[1], u).href, r = l.match(/BYTERANGE="([^"]+)"/)?.[1]; const p = { u: v, r: r && range(r, v) }; if (!parts.some(q => q.u === p.u && q.r === p.r)) parts.push(p); }
        else if (l.startsWith('#EXT-X-BYTERANGE:')) br = l.slice(17);
        else if (l && !l.startsWith('#')) { const v = new URL(l, u).href; parts.push({ u: v, r: br && range(br, v) }); br = null; }
      }
      if (parts.length > 600) throw new Error('影片太长');
      const buf = [];
      for (const p of parts) { const r = await fetch(p.u, p.r ? { headers: { Range: p.r } } : {}); if (!r.ok || (p.r && r.status !== 206)) throw new Error('HTTP ' + r.status); buf.push(await r.arrayBuffer()); }
      return { blob: new Blob(buf, { type: map ? 'video/mp4' : 'video/mp2t' }), ext: map ? 'mp4' : 'ts' };
    };
    const put = (x, name) => { const a = document.createElement('a'); a.href = URL.createObjectURL(x.blob); a.download = name + '.' + x.ext; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); return { name: a.download, ok: x.blob.size > 0, size: x.blob.size }; };
    return put(await one(url), base); // 只要画面，声音分开放的就不另外存
  }
  globalThis.__aigoalGrab = { collect, saveHls };
})();
