"""
Parul - classroom-works API decoder
Uses the JWT from localStorage, calls classroom-works with high limit,
and hooks JSON.parse + XHR to capture the decrypted file data.
"""
import asyncio
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from datetime import datetime

OUTPUT_DIR = Path(r"D:\CTRL Intelligence\Parul Downloads")
SUBJECT_ID = "691f68dfd758dcbaa2b7af34"
CLASSROOM_ID = "691dda5b7a768f436da5c995"
SUBJECT_URL = f"https://elearning.paruluniversity.ac.in/classrooms/{CLASSROOM_ID}/subjects/{SUBJECT_ID}"
API_BASE = "https://api.paruluniversity.ac.in/api"

START_TOPIC = 'lesson plan'
END_TOPIC_KEYWORDS = ['blogs', 'weblink', 'blog', 'web link']


def sanitize_filename(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name)
    name = name.strip('. ')
    return name[:120] or "document"


async def run():
    from playwright.async_api import async_playwright

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    # These hooks MUST be injected before any page loads
    INIT_SCRIPT = """
        window.__parul = {
            decrypted: [],
            signedUrls: [],
            xhrBodies: [],
            allDecrypted: []
        };
        
        // Hook JSON.parse - Angular decrypts AES then calls JSON.parse on the result
        const _json = JSON.parse;
        JSON.parse = function(text, ...args) {
            const r = _json(text, ...args);
            try {
                if (typeof text === 'string' && text.length > 200) {
                    // Store large JSON payloads - these are likely decrypted API responses
                    if (text.startsWith('[') || (text.startsWith('{') && !text.startsWith('{"events'))) {
                        window.__parul.allDecrypted.push(text.substring(0, 10000));
                    }
                }
            } catch(e) {}
            return r;
        };
        
        // Hook XMLHttpRequest to capture signed-url responses
        const _open = XMLHttpRequest.prototype.open;
        const _send = XMLHttpRequest.prototype.send;
        XMLHttpRequest.prototype.open = function(method, url, ...args) {
            this._parul_url = url;
            return _open.call(this, method, url, ...args);
        };
        XMLHttpRequest.prototype.send = function(...args) {
            this.addEventListener('load', function() {
                try {
                    const url = this._parul_url || '';
                    if (url.includes('signed-url') || url.includes('assets/signed') ||
                        url.includes('storage.google') || url.includes('firebase')) {
                        window.__parul.xhrBodies.push({
                            url: url.substring(0, 200),
                            status: this.status,
                            body: this.responseText.substring(0, 1000)
                        });
                    }
                } catch(e) {}
            });
            return _send.call(this, ...args);
        };
        
        // Hook fetch
        const _fetch = window.fetch;
        window.fetch = async function(...args) {
            const url = typeof args[0] === 'string' ? args[0] : (args[0]?.url || '');
            const response = await _fetch(...args);
            try {
                if (url.includes('signed-url') || url.includes('assets/signed') ||
                    url.includes('classroom-works') || url.includes('classroom-streams')) {
                    const clone = response.clone();
                    const text = await clone.text();
                    window.__parul.xhrBodies.push({
                        url: url.substring(0, 200),
                        status: response.status,
                        body: text.substring(0, 2000)
                    });
                }
            } catch(e) {}
            return response;
        };
    """
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122'
        )
        await context.add_init_script(INIT_SCRIPT)
        page = await context.new_page()
        
        # Login
        print("Logging in...")
        await page.goto("https://elearning.paruluniversity.ac.in/auth/login",
                        wait_until='domcontentloaded')
        await asyncio.sleep(3)
        
        await page.locator('input[type=email]').first.fill('2303031300051@paruluniversity.ac.in')
        await page.locator('input[type=password]').first.fill('Sai@2005')
        await page.evaluate("document.querySelector('ion-button:not(.plain)').click()")
        
        try:
            await page.wait_for_url(lambda u: 'login' not in u, timeout=20000)
        except Exception:
            pass
        await asyncio.sleep(5)
        
        if 'login' in page.url:
            print("[ERR] Login failed")
            await browser.close()
            return
        
        print(f"[OK] Logged in")
        
        # Get token
        token = await page.evaluate("""() => {
            let t = localStorage.getItem('token');
            if (t) return t;
            for (const k of Object.keys(localStorage)) {
                const v = localStorage.getItem(k);
                if (v && v.startsWith('eyJ')) return v;
            }
            return null;
        }""")
        print(f"[OK] Token: {token[:40] if token else 'NONE'}...")
        
        # Navigate to subject page
        print(f"\nGoing to subject page...")
        await page.goto(SUBJECT_URL, wait_until='domcontentloaded')
        try:
            await page.wait_for_selector('text=Click to View', timeout=25000)
            print("[OK] Documents visible!")
        except Exception:
            print("[WARN] Documents not visible yet, continuing...")
        await asyncio.sleep(3)
        
        # Check what the app fetched
        xhr_bodies = await page.evaluate("() => window.__parul.xhrBodies")
        print(f"\nAll captured XHR/fetch bodies: {len(xhr_bodies)}")
        for xb in xhr_bodies:
            print(f"  [{xb.get('status')}] {xb.get('url','')[:80]}")
            print(f"     {xb.get('body','')[:200]}")
        
        all_decrypted = await page.evaluate("() => window.__parul.allDecrypted")
        print(f"\nAll captured JSON.parse calls: {len(all_decrypted)}")
        for d in all_decrypted[:5]:
            print(f"  {d[:200]}")
        
        # Try calling classroom-works API via page.evaluate (already authed)
        print("\nCalling classroom-works API directly...")
        works_result = await page.evaluate(f"""async () => {{
            const token = localStorage.getItem('token') || 
                           Object.keys(localStorage).map(k => localStorage.getItem(k))
                               .find(v => v && v.startsWith('eyJ'));
            try {{
                const r = await fetch('{API_BASE}/classroom-works/{SUBJECT_ID}?skip=0&limit=250', {{
                    headers: {{
                        'Authorization': 'Bearer ' + token,
                        'Accept': 'application/json'
                    }}
                }});
                const text = await r.text();
                return {{ status: r.status, body: text.substring(0, 3000) }};
            }} catch(e) {{ return {{ error: String(e) }}; }}
        }}""")
        
        print(f"classroom-works: status={works_result.get('status')}")
        body = works_result.get('body', '')
        print(f"Body: {body[:500]}")
        
        # Check if response is encrypted or plain JSON
        if body.startswith('{"response":"U2FsdGVk'):
            print("[NOTE] Body is AES-encrypted - checking allDecrypted for matching data...")
            # Wait for Angular to process and decrypt it
            await asyncio.sleep(3)
            all_decrypted2 = await page.evaluate("() => window.__parul.allDecrypted")
            print(f"allDecrypted after wait: {len(all_decrypted2)}")
            for d in all_decrypted2:
                if 'fileUrl' in d or 'filePath' in d or 'attachment' in d:
                    print(f"  [FILE DATA FOUND]: {d[:500]}")
                    break
        
        # Now get fresh XHR bodies captured since click
        print("\n\nClearing hook state and clicking first document to capture new requests...")
        await page.evaluate("() => { window.__parul.xhrBodies = []; window.__parul.allDecrypted = []; }")
        
        # Click Lesson Plan
        clicked = await page.evaluate("""() => {
            const postedEls = Array.from(document.querySelectorAll('*')).filter(el =>
                el.children.length === 0 &&
                el.textContent &&
                el.textContent.match(/Posted .+, \\d{4},/)
            );
            // Index 2 = 3. Lesson Plan
            const docIndex = 2;
            if (docIndex >= postedEls.length) return 'index out of range: ' + postedEls.length;
            const dateEl = postedEls[docIndex];
            let card = dateEl;
            for (let i = 0; i < 8; i++) {
                if (!card.parentElement) break;
                card = card.parentElement;
                if (card.textContent.includes('Click to View')) break;
            }
            const btn = Array.from(card.querySelectorAll('*')).find(el =>
                el.textContent && el.textContent.trim() === 'Click to View'
            );
            if (btn) { btn.scrollIntoView(); btn.click(); return 'clicked: ' + btn.tagName; }
            return 'not found';
        }""")
        print(f"Click result: {clicked}")
        
        print("Waiting 12s...")
        await asyncio.sleep(12)
        
        # Get all new XHR bodies
        new_xhr = await page.evaluate("() => window.__parul.xhrBodies")
        print(f"\nNew XHR/fetch after click: {len(new_xhr)}")
        for xb in new_xhr:
            print(f"  [{xb.get('status')}] {xb.get('url','')[:100]}")
            print(f"     Body: {xb.get('body','')[:300]}")
        
        # Get all decrypted JSON
        new_dec = await page.evaluate("() => window.__parul.allDecrypted")
        print(f"\nNew decrypted JSON.parse calls: {len(new_dec)}")
        for d in new_dec[:3]:
            if 'fileUrl' in d or 'filePath' in d or 'url' in d.lower():
                print(f"  [FILE DATA]: {d[:400]}")
        
        # Check performance API for any new requests
        perf = await page.evaluate("""() => {
            return performance.getEntriesByType('resource')
                .map(e => ({ url: e.name, size: e.encodedBodySize, type: e.initiatorType }))
                .filter(e => e.url.includes('api.parul') || e.url.includes('storage'))
                .slice(-10);
        }""")
        print(f"\nNew performance entries: {len(perf)}")
        for pe in perf:
            print(f"  [{pe.get('type')}] {pe.get('url','')[:100]} ({pe.get('size')} bytes)")
        
        print("\nBrowser stays open 30s for inspection...")
        await asyncio.sleep(30)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(run())
