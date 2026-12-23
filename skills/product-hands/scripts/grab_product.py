#!/usr/bin/env python3
"""从聊天打开产品页，等用户存好，自动接到产品影片和尺寸。

用法：python3 grab_product.py "<产品页网址>"            在用户平时的 Chrome 打开，等他按「抓产品」插件（预设）
      python3 grab_product.py --setup                 把插件放到固定的夹并打开，带用户装一次
      python3 grab_product.py --latest                只告诉我最近抓到的是哪一个
      python3 grab_product.py --window "<网址>"       免装插件的专用窗口，只给品牌自己的网站用，要 Mac 或 Linux

存好后最后一行印出「存好了：<产品夹>」。只用标准库。
Shopee、Lazada、Amazon 这类商城不要用 --window：2026-12-23 实测 Shopee 会把专用窗口当成机器人，跳验证码。
登入和验证由用户自己做。不隐藏身份、不绕过验证、不解密影片。
"""
import glob, json, os, select, shutil, subprocess, sys, time, webbrowser
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
EXT = os.path.join(HERE, '..', 'assets', 'grab-extension')
OUT = os.path.expanduser('~/Downloads/aigoal产品')
PROFILE = os.path.expanduser('~/.aigoal/chrome-product')
MALLS = {'shopee', 'lazada', 'amazon', 'tiktok', 'taobao', 'tmall'}
MANUAL = os.path.expanduser('~/Documents/aigoal抓产品插件')
BUTTON = r'''(() => {
  if (window.top !== window || !/^http/.test(location.protocol)) return;
  const put = () => {
    if (!document.body || document.getElementById('aigoal-grab')) return;
    const b = document.createElement('button');
    b.id = 'aigoal-grab'; b.textContent = '先播放影片，再按这里抓这个产品';
    Object.assign(b.style, {position:'fixed', right:'24px', bottom:'24px', zIndex:2147483647, padding:'18px 24px', border:'0', borderRadius:'14px',
      background:'#0b6b4f', color:'#fff', font:'600 18px -apple-system,"PingFang SC","Microsoft YaHei",sans-serif', cursor:'pointer', boxShadow:'0 6px 24px rgba(0,0,0,.35)'});
    b.onclick = () => window.aigoalGrab(location.href);
    document.body.append(b);
  };
  put(); setInterval(put, 1000);
})()'''


def find_chrome():
    for p in ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', os.path.expanduser('~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')):
        if os.path.exists(p):
            return p
    return shutil.which('google-chrome') or shutil.which('google-chrome-stable')


def infos():
    return {p: os.path.getmtime(p) for p in glob.glob(os.path.join(glob.escape(OUT), '*', '产品*.json'))}


class Chrome:
    def __init__(self, profile, headless=False):
        r_in, self.w = os.pipe()
        self.r, w_out = os.pipe()
        flags = ['--remote-debugging-pipe', '--enable-unsafe-extension-debugging', '--no-first-run', '--no-default-browser-check',
                 '--window-size=1280,900', '--user-data-dir=' + profile] + (['--headless=new'] if headless else [])

        def fds():   # Chrome 规定用 3 号读、4 号写
            a, b = os.dup(r_in), os.dup(w_out)
            while a in (3, 4): a = os.dup(a)
            while b in (3, 4): b = os.dup(b)
            os.dup2(a, 3); os.dup2(b, 4)
        self.p = subprocess.Popen([find_chrome(), *flags, 'about:blank'], preexec_fn=fds, close_fds=False,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(r_in); os.close(w_out)
        self.n, self.buf, self.events = 0, b'', []

    def read(self, wait):
        """读一则讯息；没有就回 None；窗口关了就抛 EOFError"""
        end = time.time() + wait
        while b'\0' not in self.buf:
            left = end - time.time()
            if left <= 0 or not select.select([self.r], [], [], left)[0]:
                return None
            d = os.read(self.r, 1 << 16)
            if not d:
                raise EOFError
            self.buf += d
        m, self.buf = self.buf.split(b'\0', 1)
        return json.loads(m)

    def send(self, method, params=None, session=None, wait=20):
        self.n += 1
        me = self.n
        m = {'id': me, 'method': method, 'params': params or {}}
        if session: m['sessionId'] = session
        try:
            data = json.dumps(m).encode() + b'\0'
            while data: data = data[os.write(self.w, data):]
        except BrokenPipeError:
            raise EOFError
        end = time.time() + wait
        while time.time() < end:
            r = self.read(end - time.time())
            if r is None: break
            if r.get('id') == me:
                if 'error' in r: raise RuntimeError(method + ': ' + r['error']['message'])
                return r['result']
            if 'method' in r: self.events.append(r)
        raise TimeoutError(method)

    def close(self):
        try: self.send('Browser.close', wait=5)
        except (EOFError, TimeoutError, RuntimeError, OSError): pass
        try: self.p.wait(8)
        except subprocess.TimeoutExpired: self.p.terminate()


def run(url, profile=PROFILE, headless=False, timeout=540, hook=None):
    os.makedirs(profile, exist_ok=True)
    before, c, pages = infos(), Chrome(profile, headless), {}
    try:
        ext = c.send('Extensions.loadUnpacked', {'path': os.path.realpath(EXT)})['id']
        first = [t['targetId'] for t in c.send('Target.getTargets')['targetInfos'] if t['type'] == 'page' and t['url'] == 'about:blank']
        c.send('Target.createTarget', {'url': url})
        for t in first: c.send('Target.closeTarget', {'targetId': t})
        c.send('Target.setAutoAttach', {'autoAttach': True, 'waitForDebuggerOnStart': False, 'flatten': True, 'filter': [{'type': 'page'}]})
        print('窗口开好了。请在窗口里播放产品影片，再按右下角的绿色按钮。', flush=True)
        end = time.time() + timeout
        while time.time() < end:
            m = c.events.pop(0) if c.events else c.read(0.5)
            try:
                if m and m['method'] == 'Target.attachedToTarget':
                    s, info = m['params']['sessionId'], m['params']['targetInfo']
                    if not info['url'].startswith(('chrome-extension:', 'devtools:', 'chrome:')):
                        c.send('Page.enable', session=s); c.send('Runtime.enable', session=s)
                        c.send('Runtime.addBinding', {'name': 'aigoalGrab'}, s)
                        c.send('Page.addScriptToEvaluateOnNewDocument', {'source': BUTTON}, s)
                        c.send('Runtime.evaluate', {'expression': BUTTON}, s)
                        pages[s] = info['targetId']
                elif m and m['method'] == 'Runtime.bindingCalled' and m['params']['name'] == 'aigoalGrab':
                    tabs = c.send('Target.getTargets', {'filter': [{'type': 'tab'}]})['targetInfos']
                    now = [t for t in c.send('Target.getTargets')['targetInfos'] if t['targetId'] == pages.get(m.get('sessionId'))]
                    hit = [t for t in tabs if now and t['url'] == now[0]['url']]
                    if hit: c.send('Extensions.triggerAction', {'id': ext, 'targetId': hit[0]['targetId']})
            except (RuntimeError, TimeoutError) as e:
                if 'Session with given id' in str(e): continue   # 那一页刚好关了，不用管
                print('小问题，继续等：', e, file=sys.stderr, flush=True)
            if hook: hook(c, pages)
            new = [p for p, t in infos().items() if before.get(p) != t]
            if new:
                time.sleep(1)
                return max(new, key=os.path.getmtime)
        return None
    except EOFError:
        return None   # 用户自己把窗口关了
    finally:
        c.close()


def open_normal(target):
    """在用户平时的 Chrome 打开；找不到就用预设浏览器"""
    if sys.platform == 'darwin' and subprocess.run(['open', '-a', 'Google Chrome', target], capture_output=True).returncode == 0:
        return
    webbrowser.open(target)


def wait_new(before, timeout=540):
    end = time.time() + timeout
    while time.time() < end:
        new = [p for p, t in infos().items() if before.get(p) != t]
        if new:
            time.sleep(1)
            return max(new, key=os.path.getmtime)
        time.sleep(1)


def setup():
    shutil.copytree(EXT, MANUAL, dirs_exist_ok=True)
    if sys.platform == 'darwin': subprocess.run(['open', MANUAL])
    elif os.name == 'nt': os.startfile(MANUAL)
    print('插件放好了：' + MANUAL)
    print('请照 references/grab.md 的「装一次」带用户做。')


def report(path):
    d = json.load(open(path, encoding='utf-8'))
    print('产品：', d.get('产品')); print('网址：', d.get('网址'))
    for x in d.get('页面上写的尺寸', [])[:8]: print('尺寸线索：', x)
    for x in d.get('档案', []): print('档案：', x.get('名'), '成功' if x.get('成功') else '失败 ' + str(x.get('原因')))
    print('存好了：' + os.path.dirname(path))


def main(a):
    if a == ['--latest']:
        f = infos()
        if not f: sys.exit('还没有抓过产品。')
        return report(max(f, key=f.get))
    if a == ['--setup']: return setup()
    window = a[:1] == ['--window']
    if window: a = a[1:]
    if len(a) != 1 or urlparse(a[0]).scheme not in ('http', 'https'): sys.exit(__doc__)
    if window:
        names = (urlparse(a[0]).hostname or '').split('.')
        if any(n in MALLS for n in names): sys.exit('商城会把专用窗口当成机器人。请不要加 --window，用平时的 Chrome 加插件。')
        if os.name == 'nt': sys.exit('Windows 不支援 --window。请先跑 --setup 装插件，再直接给网址。')
        if not find_chrome(): sys.exit('这台电脑没有 Google Chrome，请先安装。')
        p = run(a[0])
    else:
        before = infos(); open_normal(a[0])
        print('产品页打开了。请播放产品影片，按「抓产品」插件，再按「存下来」。', flush=True)
        p = wait_new(before)
    if not p: sys.exit('没有收到：窗口关了，或等太久。可以再跑一次，或改用录屏。')
    report(p)


if __name__ == '__main__': main(sys.argv[1:])
