import os, sys, json, base64, time, traceback, random
import requests
from playwright.sync_api import sync_playwright

OWNER = "yuliqi0820"
REPO = "muse-runner-pub"
BRANCH = "main"
TOKEN = os.environ.get("GITHUB_TOKEN", "")
API = f"https://api.github.com/repos/{OWNER}/{REPO}"
HDR = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

HOOK = """(function(){ try{ var push=function(o){ try{ var arr=JSON.parse(window.name||'[]'); arr.push(o); if(arr.length>80) arr=arr.slice(-80); window.name=JSON.stringify(arr);}catch(e){} }; var of=window.fetch; window.fetch=async function(...a){ try{ var r=await of.apply(this,a); push(['F',String(a[0]).slice(0,140),r.status]); try{ r.clone().text().then(function(t){ push(['B',String(a[0]).slice(0,140),t.slice(0,800)]); }); }catch(e){} return r; } catch(e){ push(['FE',String(a[0]).slice(0,140),String(e)]); throw e; } }; var oo=XMLHttpRequest.prototype.open, os=XMLHttpRequest.prototype.send; XMLHttpRequest.prototype.open=function(m,u){ this.__u=u; return oo.apply(this,arguments); }; XMLHttpRequest.prototype.send=function(...a){ this.addEventListener('load',function(){ var b=''; try{b=String(this.responseText).slice(0,800)}catch(e){} push(['X',String(this.__u||this.responseURL||'').slice(0,140),this.status,b]); }); return os.apply(this,a); }; }catch(e){} })();"""

REQS = []

def api_get(path):
    try:
        r = requests.get(f"{API}/contents/{path}?ref={BRANCH}&t={time.time()}", headers=HDR, timeout=20)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            print("get fail", path, r.status_code, r.text[:200])
            return None
        return r.json()
    except Exception as e:
        print("get err", e)
        return None

def api_put(path, data, msg):
    for _ in range(3):
        try:
            ex = api_get(path)
            body = {"message": msg, "content": base64.b64encode(data).decode(), "branch": BRANCH}
            if isinstance(ex, dict) and "sha" in ex:
                body["sha"] = ex["sha"]
            r = requests.put(f"{API}/contents/{path}", headers=HDR, json=body, timeout=30)
            if r.status_code in (200, 201):
                return True
            print("put fail", path, r.status_code, r.text[:200])
        except Exception as e:
            print("put err", e)
        time.sleep(2)
    return False

def put_json(path, obj):
    return api_put(path, json.dumps(obj, ensure_ascii=False).encode(), "upd " + path)

def snap(page, log):
    d = {"ts": time.time(), "url": "", "title": "", "text": "", "inputs": [], "clicks": [], "frames": []}
    try:
        d["url"] = page.url
    except Exception as e:
        d["url"] = "ERR " + str(e)
    try:
        d["title"] = page.title()
    except Exception:
        pass
    try:
        d["text"] = page.inner_text("body")[:3000]
    except Exception as e:
        d["text"] = "ERR " + str(e)
    try:
        d["inputs"] = page.evaluate("""() => [...document.querySelectorAll('input,textarea,select')].filter(e=>{const r=e.getBoundingClientRect(); const s=getComputedStyle(e); return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';}).slice(0,60).map(e=>({tag:e.tagName,type:e.type||'',name:e.name||'',id:e.id||'',ph:e.placeholder||'',aria:e.getAttribute('aria-label')||'',checked:e.checked||false,val:(e.value||'').slice(0,40)}))""")
    except Exception as e:
        d["inputs"] = [str(e)]
    try:
        d["clicks"] = page.evaluate("""() => [...document.querySelectorAll('button,[role=button],a,[role=link],input[type=submit]')].filter(e=>{const r=e.getBoundingClientRect(); const s=getComputedStyle(e); return r.width>0&&r.height>0&&s.visibility!=='hidden';}).slice(0,120).map(e=>({tag:e.tagName,txt:(e.innerText||e.value||e.getAttribute('aria-label')||'').replace(/\\s+/g,' ').trim().slice(0,70),href:(e.getAttribute('href')||'').slice(0,120)}))""")
    except Exception as e:
        d["clicks"] = [str(e)]
    try:
        d["frames"] = [f.url[:220] for f in page.frames][:6]
    except Exception:
        pass
    try:
        d["reqs"] = REQS[-40:]
    except Exception:
        pass
    d["log"] = log[-70:]
    return d

def shot(page):
    try:
        b = page.screenshot(type="jpeg", quality=45)
        api_put("results/shot.jpg", b, "shot")
    except Exception as e:
        print("shot err", e)

def save_state(ctx, log):
    try:
        sj = ctx.storage_state()
        put_json("results/storage.json", sj)
    except Exception as e:
        log.append("storage err " + str(e)[:120])

def get_frame(page, key):
    for f in page.frames:
        try:
            if key in (f.url or ""):
                return f
        except Exception:
            pass
    return None

def do_op(page, op, log, ctx=None):
    t = op.get("op")
    try:
        if t == "goto":
            page.goto(op["url"], wait_until=op.get("wait_until", "domcontentloaded"), timeout=op.get("timeout", 60000))
        elif t == "wait":
            page.wait_for_timeout(op.get("ms", 1000))
        elif t == "click":
            if op.get("sel"):
                loc = page.locator(op["sel"]).first
            else:
                loc = page.get_by_text(op["text"], exact=op.get("exact", False)).first
            loc.click(timeout=op.get("timeout", 15000))
        elif t == "check":
            page.locator(op["sel"]).first.check(timeout=op.get("timeout", 8000))
        elif t == "clickxy":
            page.mouse.click(op["x"], op["y"])
        elif t == "fill":
            loc = page.locator(op["sel"]).first
            loc.click(timeout=8000)
            loc.fill(op["value"], timeout=10000)
        elif t == "type":
            loc = page.locator(op["sel"]).first
            loc.click(timeout=8000)
            loc.type(op["value"], delay=op.get("delay", 60))
        elif t == "mtype":
            loc = page.locator(op["sel"]).first
            loc.click(timeout=8000)
            page.wait_for_timeout(random.randint(200, 500))
            loc.press_sequentially(op["value"], delay=op.get("delay", 90))
        elif t == "human":
            try:
                vw = page.viewport_size or {"width": 1200, "height": 800}
                for _ in range(int(op.get("n", 3))):
                    page.mouse.move(random.randint(160, vw["width"] - 160), random.randint(140, vw["height"] - 160), steps=random.randint(8, 18))
                    page.wait_for_timeout(random.randint(250, 700))
                if op.get("scroll"):
                    page.mouse.wheel(0, int(op.get("scroll")))
                    page.wait_for_timeout(random.randint(500, 1200))
            except Exception as e:
                log.append("human err " + str(e)[:100])
        elif t == "press":
            if op.get("sel"):
                page.locator(op["sel"]).first.press(op["key"])
            else:
                page.keyboard.press(op["key"])
        elif t == "upload":
            fn = op.get("path", "/tmp/selfie.jpg")
            if op.get("sel"):
                page.locator(op["sel"]).first.set_input_files(fn, timeout=15000)
            else:
                with page.expect_file_chooser(timeout=op.get("timeout", 15000)) as fc:
                    page.get_by_text(op.get("text", "Upload image")).first.click(timeout=15000)
                fc.value.set_files(fn)
        elif t == "eval":
            r = page.evaluate(op["js"])
            log.append("eval=>" + str(r)[:1400])
        elif t == "waitfor":
            page.wait_for_selector(op["sel"], timeout=op.get("timeout", 20000))
        elif t == "frameclick":
            f = get_frame(page, op["frame"])
            if f is None:
                raise Exception("frame not found: " + op["frame"])
            f.locator(op["sel"]).first.click(timeout=op.get("timeout", 15000))
        elif t == "cookies":
            cs = ctx.cookies() if ctx is not None else []
            log.append("cookies=>" + json.dumps([{"n": c.get("name"), "d": c.get("domain"), "http": c.get("httpOnly"), "s": c.get("sameSite"), "exp": c.get("expires")} for c in cs]))
        elif t == "net":
            r = page.evaluate("() => window.name || '[]'")
            log.append("net=>" + str(r)[:1400])
        elif t == "scroll":
            page.mouse.wheel(0, op.get("dy", 500))
        elif t == "reload":
            page.reload(wait_until="domcontentloaded")
        else:
            raise Exception("unknown op " + str(t))
        log.append("OK " + str(t) + " " + str(op.get("sel") or op.get("text") or op.get("url") or "")[:60])
    except Exception as e:
        log.append("ERR " + str(t) + ": " + str(e)[:220])

def main():
    started = time.time()
    put_json("results/status.json", {"state": "starting", "ts": started})
    ss_path = "/tmp/ss.json"
    try:
        sj = api_get("results/storage.json")
        if sj and "content" in sj:
            open(ss_path, "w").write(base64.b64decode(sj["content"]).decode())
    except Exception as e:
        print("ss load err", e)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False, ignore_default_args=["--enable-automation"], args=["--no-sandbox", "--disable-blink-features=AutomationControlled", "--disable-dev-shm-usage"])
        kw = dict(viewport={"width": 1280, "height": 800}, locale="en-US", timezone_id="America/Chicago")
        if os.path.exists(ss_path):
            kw["storage_state"] = ss_path
        ctx = browser.new_context(**kw)
        try:
            ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
            ctx.add_init_script(HOOK)
        except Exception:
            pass
        page = ctx.new_page()
        try:
            def on_req(r):
                try:
                    if "/api/" in r.url or "graphql" in r.url:
                        REQS.append(r.method + " " + r.url[:160] + " " + (r.post_data or "")[:400])
                except Exception:
                    pass
            page.on("request", on_req)
        except Exception:
            pass
        log = []
        try:
            page.on("dialog", lambda d: d.accept())
        except Exception:
            pass
        last_seq = None
        put_json("results/status.json", {"state": "waiting", "ts": time.time()})
        while time.time() - started < 2050:
            c = api_get("cmd.json")
            if c is None:
                time.sleep(2)
                continue
            try:
                txt = base64.b64decode(c["content"]).decode()
                cmd = json.loads(txt)
            except Exception as e:
                time.sleep(2)
                continue
            seq = cmd.get("seq")
            if seq != last_seq:
                last_seq = seq
                log.append("--- seq " + str(seq))
                try:
                    for op in cmd.get("cmd", []):
                        do_op(page, op, log, ctx)
                except Exception as e:
                    log.append("FATAL " + str(e)[:300])
                st = snap(page, log)
                st["seq"] = seq
                st["elapsed"] = time.time() - started
                put_json("results/state.json", st)
                shot(page)
                save_state(ctx, log)
                put_json("results/status.json", {"state": "done_seq", "seq": seq, "elapsed": time.time() - started})
                if cmd.get("stop"):
                    break
            time.sleep(2)
        put_json("results/status.json", {"state": "exited", "elapsed": time.time() - started})
        try:
            browser.close()
        except Exception:
            pass

if __name__ == "__main__":
    main()
