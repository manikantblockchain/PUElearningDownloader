"""
Parul University - Definitive API Downloader
=============================================
Confirmed approach (via network inspection):
1. Login → get JWT token from localStorage
2. GET classroom-streams/{subjectId} → encrypted body (AES), BUT we hook fetch to capture it
3. The classroom-streams response when decrypted by Angular has { attachments: [{fileUrl, fileName}] }
4. For each fileUrl, call: GET /api/assets/signed-url?url={fileUrl}  (NO auth needed based on pattern)
   → returns signed GCS URL
5. Download the signed URL with urllib

Alternative (simpler): After login, inject a fetch hook, reload the page,
and capture the ALREADY-DECRYPTED data that Angular processes in memory.
"""

import asyncio
import os
import re
import sys
import json
import urllib.request
import urllib.parse
from pathlib import Path
from datetime import datetime

OUTPUT_DIR = Path(r"D:\CTRL Intelligence\Parul Downloads")
SUBJECT_ID = "691f68dfd758dcbaa2b7af34"
CLASSROOM_ID = "691dda5b7a768f436da5c995"
SUBJECT_URL = f"https://elearning.paruluniversity.ac.in/classrooms/{CLASSROOM_ID}/subjects/{SUBJECT_ID}"
API_BASE = "https://api.paruluniversity.ac.in/api"

# Download topics from Lesson Plan (3) to Blogs-Web links (14)
# Topics before this are skipped
START_TOPIC = 'lesson plan'
END_TOPIC_KEYWORDS = ['blogs', 'weblink', 'blog', 'web link']

def sanitize_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name)
    name = name.strip('. ')
    return name[:120] or "document"


def download_file(signed_url: str, save_path: Path) -> bool:
    """Download a file from a signed GCS URL."""
    try:
        req = urllib.request.Request(
            signed_url,
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                'Accept': '*/*',
            }
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            content = resp.read()
        save_path.write_bytes(content)
        return True, len(content)
    except Exception as e:
        return False, str(e)


async def run():
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("Installing playwright...")
        os.system(f'"{sys.executable}" -m pip install playwright -q')
        os.system(f'"{sys.executable}" -m playwright install chromium')
        from playwright.async_api import async_playwright

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print("=" * 60)
    print("PARUL UNIVERSITY - DEFINITIVE API DOWNLOADER")
    print("=" * 60)
    print(f"Output: {OUTPUT_DIR}")
    print()

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=['--disable-blink-features=AutomationControlled']
        )
        context = await browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36',
            viewport={'width': 1536, 'height': 856}
        )

        await context.add_init_script("""
            window.__parul_hook = {
                streamItems: [],
                signedUrls: {},
                rawBodies: [],
                decryptedPayloads: []
            };
            
            // Hook JSON.parse to capture decrypted API responses
            // Angular decrypts the AES payload and passes the JSON string to JSON.parse
            const _origJsonParse = JSON.parse;
            JSON.parse = function(text, ...args) {
                const result = _origJsonParse(text, ...args);
                try {
                    if (typeof text === 'string' && text.length > 100) {
                        // If this looks like it has document/stream data
                        if (text.includes('attachments') || text.includes('fileUrl') || 
                            text.includes('filePath') || text.includes('classworkList') ||
                            text.includes('classroom-stream') || text.includes('streams')) {
                            window.__parul_hook.decryptedPayloads.push(text.substring(0, 5000));
                        }
                    }
                } catch(e) {}
                return result;
            };
            
            const _origFetch = window.fetch;
            window.fetch = async function(...args) {
                const url = typeof args[0] === 'string' ? args[0] : 
                            (args[0] && args[0].url) || String(args[0]);
                const response = await _origFetch(...args);
                const clone = response.clone();
                
                try {
                    if (url.includes('classroom-streams') || url.includes('classwork')) {
                        const text = await clone.text();
                        window.__parul_hook.rawBodies.push({ url, status: response.status, text: text.substring(0, 1000) });
                    }
                    else if (url.includes('assets/signed-url') || url.includes('signed-url')) {
                        const body = await clone.json();
                        const signedUrl = body.data || body.url || body.signedUrl || 
                                          (typeof body === 'string' ? body : null);
                        if (signedUrl) {
                            const urlParams = new URLSearchParams(url.split('?')[1] || '');
                            const origPath = urlParams.get('url') || url;
                            window.__parul_hook.signedUrls[origPath] = signedUrl;
                        }
                        window.__parul_hook.rawBodies.push({ 
                            url, status: response.status,
                            text: JSON.stringify(body).substring(0, 500) 
                        });
                    }
                } catch(e) {}
                
                return response;
            };
        """)

        # ── STEP 1: LOGIN ─────────────────────────────────────────────
        print("Logging in...")
        page = await context.new_page()
        await page.goto("https://elearning.paruluniversity.ac.in/auth/login",
                        wait_until='networkidle', timeout=60000)
        await asyncio.sleep(2)

        # Click email field and type  
        email_input = page.locator('input[type=email]').first
        await email_input.click()
        await email_input.fill('')
        await page.keyboard.type('2303031300051@paruluniversity.ac.in', delay=40)
        await asyncio.sleep(0.5)

        pass_input = page.locator('input[type=password]').first
        await pass_input.click()
        await pass_input.fill('')
        await page.keyboard.type('Sai@2005', delay=40)
        await asyncio.sleep(0.5)

        # Click login button via JS (Angular ion-button)
        await page.evaluate("document.querySelector('ion-button:not(.plain)').click()")
        
        # Wait for navigation away from login
        print("Waiting for login to complete...")
        try:
            await page.wait_for_url(lambda url: 'login' not in url, timeout=20000)
        except Exception:
            pass
        
        await asyncio.sleep(5)

        if 'login' in page.url.lower():
            print("[ERR] Login failed — still on login page.")
            await browser.close()
            return

        print(f"[OK] Logged in: {page.url}")

        # ── STEP 2: EXTRACT AUTH TOKEN ────────────────────────────────
        token = await page.evaluate("""() => {
            let t = localStorage.getItem('token');
            if (t) return t;
            for (const key of Object.keys(localStorage)) {
                const val = localStorage.getItem(key);
                if (val && val.startsWith('eyJ')) return val;
            }
            return null;
        }""")

        if not token:
            print("[ERR] No auth token found in localStorage")
            await browser.close()
            return

        print(f"[OK] Token: {token[:50]}...")

        # ── STEP 3: NAVIGATE TO SUBJECT PAGE ─────────────────────────
        print(f"\nNavigating to subject page...")
        await page.goto(SUBJECT_URL, wait_until='domcontentloaded', timeout=60000)
        
        # Wait for the Angular SPA to render document list
        print("Waiting for document list to appear...")
        try:
            # Wait until we see at least one 'Click to View' button 
            await page.wait_for_selector('text=Click to View', timeout=30000)
            print("[OK] Documents loaded!")
        except Exception:
            print("[WARN] Timeout waiting for documents, proceeding anyway...")
        
        await asyncio.sleep(3)
        
        # Scroll to trigger lazy loading
        print("Scrolling to ensure all documents are visible...")
        for _ in range(6):
            await page.evaluate("window.scrollBy(0, 500)")
            await asyncio.sleep(0.5)
        await page.evaluate("window.scrollTo(0, 0)")
        await asyncio.sleep(1)
        
        # ── STEP 4: SHOW HOOK STATUS ───────────────────────────────────
        hook_data = await page.evaluate("() => window.__parul_hook")
        print(f"\nFetch hook after navigation:")
        print(f"  Raw bodies: {len(hook_data.get('rawBodies', []))}")
        print(f"  Decrypted payloads: {len(hook_data.get('decryptedPayloads', []))}")
        for rb in hook_data.get('rawBodies', []):
            print(f"  [{rb.get('status','')}] {rb.get('url','')[:70]}: {rb.get('text','')[:100]}")
        for dp in hook_data.get('decryptedPayloads', [])[:2]:
            print(f"  [DECRYPTED]: {dp[:150]}")
        
        downloaded = []
        
        # Get document info
        doc_info = await page.evaluate("""() => {
            const results = [];
            const postedEls = Array.from(document.querySelectorAll('*')).filter(el =>
                el.children.length === 0 &&
                el.textContent &&
                el.textContent.match(/Posted .+, \\d{4},/)
            );
            
            for (const dateEl of postedEls) {
                let card = dateEl;
                for (let i = 0; i < 8; i++) {
                    if (!card.parentElement) break;
                    card = card.parentElement;
                    if (card.textContent.includes('Click to View')) break;
                }
                
                let title = '';
                const titleEl = card.querySelector('h1,h2,h3,h4,h5,strong,[class*=title],[class*=name],[class*=heading]');
                if (titleEl) title = titleEl.textContent.trim();
                
                if (!title) {
                    // Use TreeWalker to find first meaningful text
                    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
                    let node;
                    while ((node = walker.nextNode())) {
                        const t = node.textContent.trim();
                        if (t.length > 2 && !t.match(/^(Posted|Click to View|PDF|AM$|PM$|\\d)/)) {
                            title = t;
                            break;
                        }
                    }
                }
                
                const hasButton = card.textContent.includes('Click to View');
                results.push({ title: title.substring(0, 100), hasButton });
            }
            return results;
        }""")
        
        print(f"Found {len(doc_info)} documents:")
        for i, d in enumerate(doc_info):
            tag = "[FILE]" if d['hasButton'] else "[    ]"
            print(f"  {i+1:2d}. {tag} {d['title']}")
        
        download_active = False
        
        for idx, info in enumerate(doc_info):
            title = info['title'] or f"doc_{idx+1}"
            title_lower = title.lower()
            
            # Enable at "Lesson Plan"
            if not download_active:
                if START_TOPIC in title_lower:
                    download_active = True
                    print(f"\n--- START: {title} (doc {idx+1}) ---")
                else:
                    print(f"[SKIP] {title}")
                    continue
            
            if not info['hasButton']:
                print(f"\n[{idx+1}] No file attached: {title}")
                continue
            
            print(f"\n[{idx+1}] Downloading: {title}")
            
            try:
                # Clear previous signed URLs, then click this doc's button
                await page.evaluate("() => { window.__parul_hook.signedUrls = {}; }")
                
                clicked = await page.evaluate(f"""() => {{
                    const postedEls = Array.from(document.querySelectorAll('*')).filter(el =>
                        el.children.length === 0 &&
                        el.textContent &&
                        el.textContent.match(/Posted .+, \\d{{4}},/)
                    );
                    if ({idx} >= postedEls.length) return 'index out of range';
                    
                    const dateEl = postedEls[{idx}];
                    let card = dateEl;
                    for (let i = 0; i < 8; i++) {{
                        if (!card.parentElement) break;
                        card = card.parentElement;
                        if (card.textContent.includes('Click to View')) break;
                    }}
                    
                    const btn = Array.from(card.querySelectorAll('*')).find(el =>
                        el.textContent && el.textContent.trim() === 'Click to View'
                    );
                    
                    if (btn) {{
                        btn.scrollIntoView({{behavior: 'smooth', block: 'center'}});
                        btn.click();
                        return 'clicked:' + btn.tagName + ':' + btn.className.substring(0, 30);
                    }}
                    return 'button not found';
                }}""")
                
                print(f"  Click: {clicked}")
                
                # Wait for the signed-url API call to be intercepted
                await asyncio.sleep(8)
                
                # Get the intercepted signed URL
                signed_urls = await page.evaluate("() => window.__parul_hook.signedUrls")
                
                if signed_urls:
                    # Take the first (and should be only) one
                    orig_path, signed_url = next(iter(signed_urls.items()))
                    print(f"  Signed URL: {signed_url[:80]}...")
                    
                    # Determine file extension
                    orig_lower = orig_path.lower()
                    if '.pptx' in orig_lower or '.ppt' in orig_lower:
                        ext = '.pptx'
                    elif '.docx' in orig_lower or '.doc' in orig_lower:
                        ext = '.docx'
                    else:
                        ext = '.pdf'
                    
                    safe_title = sanitize_filename(title)
                    fname = f"{idx+1:02d}. {safe_title}{ext}"
                    out_path = OUTPUT_DIR / fname
                    
                    if out_path.exists():
                        print(f"  [SKIP] Already exists: {fname}")
                        downloaded.append(fname)
                    else:
                        ok, info_result = download_file(signed_url, out_path)
                        if ok:
                            size_kb = info_result / 1024
                            print(f"  [OK] SAVED: {fname} ({size_kb:.1f} KB)")
                            downloaded.append(fname)
                        else:
                            print(f"  [ERR] Download failed: {info_result}")
                else:
                    # Check raw bodies for any signed-url response
                    raw_bodies = await page.evaluate("() => window.__parul_hook.rawBodies")
                    signed_in_raw = [rb for rb in raw_bodies if 'signed-url' in rb.get('url','')]
                    if signed_in_raw:
                        print(f"  Found signed-url in raw bodies: {signed_in_raw[0].get('text','')[:200]}")
                    else:
                        print(f"  [WARN] No signed URL captured. Raw bodies: {len(raw_bodies)}")
                
                # Close the PDF viewer
                await page.keyboard.press('Escape')
                await asyncio.sleep(1)
                try:
                    await page.locator('[aria-label="close"], [class*="close-btn"], mat-icon:text("close")').first.click(timeout=2000)
                except:
                    pass
                await asyncio.sleep(1)
                
                # Stop after Blogs/Weblinks
                if any(kw in title_lower for kw in END_TOPIC_KEYWORDS):
                    print(f"\n--- END: {title} ---")
                    break

            except Exception as e:
                print(f"  [ERR] {e}")
                await page.keyboard.press('Escape')
                await asyncio.sleep(1)
        
        # ── SUMMARY ──────────────────────────────────────────────────
        print(f"\n{'='*60}")
        print("DOWNLOAD COMPLETE")
        print(f"{'='*60}")
        print(f"Files downloaded: {len(downloaded)}")
        print(f"Output: {OUTPUT_DIR}")
        
        if downloaded:
            print("\nFiles:")
            for f in downloaded:
                p = OUTPUT_DIR / f
                size = p.stat().st_size / 1024 if p.exists() else 0
                print(f"  [OK] {f} ({size:.1f} KB)")
        
        # Write log
        log = OUTPUT_DIR / "download_log.txt"
        with open(log, 'w', encoding='utf-8') as f:
            f.write(f"Parul University Download Log\n")
            f.write(f"Date: {datetime.now()}\n")
            f.write(f"{'='*60}\n\n")
            for fname in downloaded:
                f.write(f"  {fname}\n")
        print(f"\nLog: {log}")
        
        print("\nBrowser will close in 10 seconds...")
        await asyncio.sleep(10)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(run())
