"""
Parul University Automated File Downloader
Uses Playwright to intercept Firebase Storage requests and download all files.

Usage:
    pip install playwright
    playwright install chromium
    python parul_playwright.py
"""

import asyncio
import os
import re
import sys
import io

# Force UTF-8 output on Windows
if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace', write_through=True)
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace', write_through=True)
import json
import urllib.request
import urllib.parse
from pathlib import Path
from datetime import datetime

OUTPUT_DIR = Path(r"D:\CTRL Intelligence\Parul Downloads")
SUBJECT_URL = "https://elearning.paruluniversity.ac.in/classrooms/691dda5b7a768f436da5c995/subjects/691f68dfd758dcbaa2b7af34"

# Storage for intercepted URLs
intercepted_urls = {}

def sanitize_filename(name: str) -> str:
    """Remove invalid filename characters."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name)
    return name[:200].strip()

def get_filename_from_url(url: str, doc_title: str = "") -> str:
    """Extract filename from Firebase Storage URL."""
    # Firebase URL pattern: .../o/PATH_ENCODED?alt=media&token=...
    match = re.search(r'/o/([^?#]+)', url)
    if match:
        path = urllib.parse.unquote(match.group(1))
        filename = path.split('/')[-1]
        # Check if it has an extension
        if '.' in filename:
            return sanitize_filename(filename)
    
    # Fallback: use doc title
    if doc_title:
        # Guess extension from URL
        if 'pdf' in url.lower():
            ext = '.pdf'
        elif 'ppt' in url.lower():
            ext = '.pptx'
        else:
            ext = '.pdf'  # default
        return sanitize_filename(doc_title) + ext
    
    return f"file_{int(datetime.now().timestamp())}.pdf"

async def download_file(url: str, filename: str, headers: dict = None):
    """Download a file from URL."""
    filepath = OUTPUT_DIR / filename
    
    if filepath.exists():
        print(f"  ✓ Already exists: {filename}")
        return True
    
    print(f"  ↓ Downloading: {filename}")
    
    try:
        req = urllib.request.Request(
            url,
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36',
                'Accept': '*/*',
                'Accept-Encoding': 'identity',
                'Referer': SUBJECT_URL,
                **(headers or {})
            }
        )
        
        with urllib.request.urlopen(req, timeout=60) as response:
            content = response.read()
            filepath.write_bytes(content)
        
        size_kb = len(content) / 1024
        print(f"  [OK] Saved: {filename} ({size_kb:.1f} KB)")
        return True
        
    except Exception as e:
        print(f"  [ERR] Failed: {filename} — {e}")
        return False

async def run():
    try:
        from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
    except ImportError:
        print("Installing playwright...")
        os.system(f'"{sys.executable}" -m pip install playwright -q')
        os.system(f'"{sys.executable}" -m playwright install chromium')
        from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
    
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"\n{'='*60}")
    print("PARUL UNIVERSITY FILE DOWNLOADER")
    print(f"{'='*60}")
    print(f"Output: {OUTPUT_DIR}")
    print()
    
    downloaded = []          # list of filenames saved
    captured_urls = set()    # set of ALL URLs ever intercepted (for dedup)
    last_intercepted = []    # mutable 1-element list so closure can write to it per-doc
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=['--start-maximized', '--disable-blink-features=AutomationControlled']
        )
        
        context = await browser.new_context(
            viewport={'width': 1536, 'height': 776},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36'
        )
        
        page = await context.new_page()
        
        import urllib.parse, urllib.request
        
        # *** KEY FIX: The PDF viewer is an INLINE MODAL using ngx-extended-pdf-viewer.
        # We need to catch the signed-url API response from the MAIN PAGE context.
        # Also log ALL responses temporarily to find the exact URL pattern.
        
        all_responses_log = []   # capture all URLs for diagnostics
        
        async def attach_to_page(p):
            async def on_resp(response):
                url = response.url
                # Log all API calls for diagnostics
                if 'api.paruluniversity' in url or 'storage.google' in url or 'firebase' in url:
                    all_responses_log.append((url, response.status))
                    if 'signed-url' in url or ('parul' in url and 'signed' in url) or \
                       'storage.googleapis.com' in url or 'firebasestorage' in url:
                        print(f"\n  [RESP] {response.status} {url[:100]}")
                
                if 'signed-url' in url or ('api.paruluniversity.ac.in' in url and 'signed' in url):
                    try:
                        body = await response.json()
                        signed_url = None
                        if isinstance(body, dict):
                            signed_url = body.get('data') or body.get('url') or body.get('signedUrl')
                        if signed_url and isinstance(signed_url, str) and \
                           ('storage.googleapis.com' in signed_url or 'firebasestorage' in signed_url):
                            if signed_url not in captured_urls:
                                print(f"\n  [INTERCEPT] Signed URL: {signed_url[:80]}...")
                                last_intercepted.clear()
                                last_intercepted.append(signed_url)
                                captured_urls.add(signed_url)
                    except Exception:
                        pass
            p.on('response', on_resp)
        
        # Attach to the main page AND any future new tabs
        await attach_to_page(page)
        context.on('page', lambda new_page: asyncio.ensure_future(attach_to_page(new_page)))



        
        # Navigate to the subject page
        print("Navigating to Parul University subject page...")
        print("If you're not logged in, please log in when prompted.")
        print()
        
        await page.goto(SUBJECT_URL, wait_until='domcontentloaded', timeout=60000)
        
        # Parul uses SPA redirects which take a moment. Wait for the URL to stabilize
        await asyncio.sleep(4)
        
        # Check if login is required — loop until we're past the login page
        current_url = page.url
        print(f"Current URL after goto/wait: {current_url}")
        
        if 'login' in current_url.lower() or 'signin' in current_url.lower() or '/auth' in current_url.lower():
            print("[!] LOGIN REQUIRED. Attempting auto-login...")
            
            try:
                # Wait for elements to be fully visible before typing
                await page.wait_for_selector('input[type="email"]', state='visible', timeout=15000)
                await asyncio.sleep(1)
                
                # Use type instead of fill to mimic human keyboard entries exactly (fixes some Angular bounds)
                email_input = await page.query_selector('input[type="email"]')
                if email_input:
                    await email_input.click()
                    await email_input.fill('')
                    await email_input.type('2303031300051@paruluniversity.ac.in', delay=50)
                
                await asyncio.sleep(0.5)
                
                pass_input = await page.query_selector('input[type="password"]')
                if pass_input:
                    await pass_input.click()
                    await pass_input.fill('')
                    await pass_input.type('Sai@2005', delay=50)
                
                await asyncio.sleep(1)
                
                # Execute a raw JavaScript click to bypass any weird DOM overlays
                await page.evaluate("""() => {
                    const btn = document.querySelector('ion-button:not(.plain)');
                    if (btn) { btn.click(); }
                    else {
                        const allIon = Array.from(document.querySelectorAll('ion-button'));
                        const loginBtn = allIon.find(b => b.textContent && b.textContent.toLowerCase().includes('login'));
                        if (loginBtn) loginBtn.click();
                    }
                }""")
                
                print("[OK] Submitted login credentials!")
                
                # Additionally press Enter while focused on the password box just in case
                if pass_input:
                    await pass_input.press('Enter')
                    
            except Exception as e:
                print(f"[WARN] Auto-login attempt failed or elements missing: {e}")
                print(">>> Please log in manually now. Waiting 180 seconds... <<<")
            
            try:
                # Wait until the URL changes away from login/auth pages
                await page.wait_for_function(
                    """() => {
                        const url = window.location.href;
                        return !url.includes('/auth/') && !url.includes('/login') && !url.includes('/signin');
                    }""",
                    timeout=180000
                )
                print("[OK] Logged in! Navigating to subject page...")
                await page.goto(SUBJECT_URL, wait_until='domcontentloaded', timeout=60000)
                await asyncio.sleep(5)
                print(f"Subject page URL: {page.url}")
            except PlaywrightTimeout:
                print("[ERR] Login timeout. Exiting.")
                await browser.close()
                return
        
        # Wait for the page to settle
        await asyncio.sleep(3)
        print(f"Current URL: {page.url}")
        
        # Wait for Classwork tab (increased timeout to 30s)
        print("Waiting for Classwork tab to appear...")
        try:
            await page.wait_for_selector('text=Classwork', timeout=30000)
            print("Classwork tab found!")
        except PlaywrightTimeout:
            print("[WARN] 'Classwork' tab not found within 30s. Trying to continue anyway...")
        
        # Click Classwork tab
        print("Clicking Classwork tab...")
        try:
            await page.click('text=Classwork', timeout=10000)
        except PlaywrightTimeout:
            print("[WARN] Could not click Classwork tab. It may already be on Classwork view.")
        await page.wait_for_load_state('networkidle', timeout=30000)
        await asyncio.sleep(2)
        
        # Get all document items
        print("\nScanning for documents...")
        
        # Find all document rows
        doc_items = await page.query_selector_all('.topic-content, [class*="topic"], [class*="material"], mat-card, .content-item')
        
        # Try a broader approach - find all clickable items in the classwork section
        doc_items = await page.query_selector_all('text=/Click to View/i')
        
        if not doc_items:
            # Alternative selector
            items = await page.evaluate("""
                () => {
                    const items = [];
                    document.querySelectorAll('*').forEach(el => {
                        if (el.textContent.trim().includes('Click to View') || 
                            el.textContent.trim().includes('Orientation Booklet') ||
                            el.textContent.trim().includes('Course Outcome')) {
                            items.push({
                                tag: el.tagName,
                                text: el.textContent.trim().substring(0, 100),
                                class: el.className
                            });
                        }
                    });
                    return items.slice(0, 20);
                }
            """)
            print(f"Scan results: {json.dumps(items, indent=2)}")
        
        # Scroll down to load all topics
        print("Scrolling to load all content...")
        for i in range(5):
            await page.evaluate("window.scrollBy(0, 600)")
            await asyncio.sleep(0.5)
        await page.evaluate("window.scrollTo(0, 0)")
        await asyncio.sleep(1)
        
        # Get page content for analysis
        content = await page.evaluate("""
            () => {
                const topics = [];
                // Find all topic sections
                document.querySelectorAll('h3, h4, [class*="topic-title"], [class*="heading"]').forEach(el => {
                    if (el.textContent.trim()) {
                        topics.push(el.textContent.trim());
                    }
                });
                return topics;
            }
        """)
        print(f"\nFound sections: {content}")
        
        # Strategy: Find and click each document's "viewing" button
        print("\n" + "="*60)
        print("DOWNLOADING DOCUMENTS")
        print("="*60)
        print("The script will automatically capture files as they load.")
        print("Clicking through each document...")
        print()
        
        # Get all content items by scrolling through the page
        all_view_buttons = await page.evaluate("""
            () => {
                const buttons = [];
                document.querySelectorAll('button, a, [role="button"], [class*="btn"], [class*="button"]').forEach(el => {
                    const text = el.textContent.trim().toLowerCase();
                    if (text.includes('view') || text.includes('open')) {
                        buttons.push({
                            tag: el.tagName,
                            text: el.textContent.trim(),
                            class: el.className,
                            rect: el.getBoundingClientRect()
                        });
                    }
                });
                return buttons;
            }
        """)
        print(f"Found {len(all_view_buttons)} view/open buttons")
        
        # More targeted: find document list items and click them
        # The page has items that expand and show a "Click to View" button
        
        # Get all topic items
        topic_items_info = await page.evaluate("""
            () => {
                const results = [];
                // Look for the list of items in classwork
                const items = document.querySelectorAll('[class*="item"], [class*="content"], li, .row');
                items.forEach((item, i) => {
                    const text = item.textContent.trim();
                    const cls = typeof item.className === 'string' ? item.className : (item.className.baseVal || '');
                    if (text.length > 5 && text.length < 500) {
                        results.push({
                            index: i,
                            text: text.substring(0, 100),
                            hasClickView: text.toLowerCase().includes('click to view'),
                            tag: item.tagName,
                            class: cls.substring(0, 50)
                        });
                    }
                });
                return results.filter(r => r.hasClickView || r.text.includes('Booklet') || r.text.includes('Outcome') || r.text.includes('PPT'));
            }
        """)
        
        print(f"\nFound {len(topic_items_info)} relevant items")
        for item in topic_items_info[:5]:
            print(f"  - {item['text'][:60]}...")
        
        # NOW: Click through documents systematically
        # First, capture the list of topics by looking at the black headers
        topics = await page.evaluate("""
            () => {
                const headers = [];
                document.querySelectorAll('*').forEach(el => {
                    const style = window.getComputedStyle(el);
                    const text = el.textContent.trim();
                    const cls = typeof el.className === 'string' ? el.className : (el.className.baseVal || '');
                    if (style.backgroundColor === 'rgb(0, 0, 0)' || 
                        style.backgroundColor === 'rgb(26, 26, 26)' ||
                        cls.includes('topic') ||
                        cls.includes('header')) {
                        if (text && text.length < 100) {
                            headers.push(text);
                        }
                    }
                });
                return [...new Set(headers)];
            }
        """)
        print(f"\nTopics found: {topics}")
        
        # Use the Playwright API to find and click each document
        # Based on the screenshot we saw, documents are expandable items
        # Let's find all items with the copy/document icon
        
        doc_entries_count = await page.evaluate("""
            () => {
                // Find all items that look like document entries
                let count = 0;
                document.querySelectorAll('*').forEach(el => {
                    const text = el.innerText || '';
                    if (text.includes('Click to View') && !text.includes('orientation Booklet')) {
                        count++;
                    }
                });
                return count;
            }
        """)
        print(f"\nDocuments with 'Click to View': {doc_entries_count}")
        
        # ---- MAIN DOWNLOAD LOOP ----
        # We'll scroll through the page and click every document we find
        
        print("\n[AUTO MODE] Please watch the browser window.")
        print("The script will click through documents. Files will be captured automatically via network interception.")
        print()
        
        # Take a screenshot to understand current state
        screenshot_path = str(OUTPUT_DIR / "page_state.png")
        await page.screenshot(path=screenshot_path)
        print(f"Screenshot saved: {screenshot_path}")
        
        # Try to get all expandable items
        await page.evaluate("window.scrollTo(0, 0)")
        await asyncio.sleep(1)
        
        # Click each document item one by one
        # The page structure seems to be: list of items with a title, each expandable
        
        # Let's try clicking the first item (scroll Y ~310 based on earlier screenshot)
        # Items seem to be at: Orientation Booklet (310), Course Outcome (~490), etc.
        
        clicked = 0
        
        # Use a JavaScript-based loop to open all documents
        result = await page.evaluate("""
            async () => {
                // Find all document icons/items
                const icons = document.querySelectorAll('[class*="icon"], mat-icon, [class*="copy"]');
                const docItems = [];
                
                icons.forEach(icon => {
                    const parent = icon.closest('[class*="item"], [class*="content"], li, .row, div');
                    if (parent) {
                        const text = parent.textContent.trim();
                        if (text.length > 0 && text.length < 200) {
                            docItems.push(text.substring(0, 80));
                        }
                    }
                });
                
                return [...new Set(docItems)].slice(0, 30);
            }
        """)
        print(f"\nDocument items found via icons: {result}")
        
        # Let's take a different approach: use locators to find clickable document items
        # Based on what we know, each entry has the pattern: [icon] [title] Posted [date]
        # And when clicked, shows "Click to View"
        
        # --- NEW STRATEGY: Find all "Click to View" buttons directly ---
        # Each button is associated with a document. We map title -> button by proximity in the DOM.
        # Steps: 1) scroll to load all items, 2) collect all buttons with their doc titles, 3) process in order
        
        print("\nScrolling page to ensure all documents are loaded...")
        for _ in range(5):
            await page.evaluate("window.scrollBy(0, 500)")
            await asyncio.sleep(0.5)
        await page.evaluate("window.scrollTo(0, 0)")
        await asyncio.sleep(1)
        
        # Build an ordered list of (title, click_to_view_present) by parsing all document rows
        doc_info = await page.evaluate("""() => {
            const results = [];
            // Look for any element that contains "Posted" - these are the document info spans
            const allEls = Array.from(document.querySelectorAll('*'));
            const posted = allEls.filter(el => 
                el.children.length === 0 && 
                el.textContent && 
                el.textContent.match(/Posted .+, \\d{4},/)
            );
            
            for (const dateEl of posted) {
                // Walk up to find the document card/container
                let card = dateEl;
                for (let i = 0; i < 8; i++) {
                    if (!card.parentElement) break;
                    card = card.parentElement;
                    const cardText = card.textContent || '';
                    if (cardText.includes('Click to View')) break;
                }
                
                // Find title: look for heading or strong element inside this card
                let title = '';
                const titleEl = card.querySelector('h1,h2,h3,h4,h5,strong,[class*=title],[class*=name]');
                if (titleEl) title = titleEl.textContent.trim();
                if (!title) {
                    // Fallback: first text node-ish child
                    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
                    let node;
                    while ((node = walker.nextNode())) {
                        const t = node.textContent.trim();
                        if (t.length > 3 && !t.match(/Posted|Click to View|PDF/) ) {
                            title = t;
                            break;
                        }
                    }
                }
                
                const hasClickToView = card.textContent.includes('Click to View');
                results.push({ title: title.substring(0, 80), hasClickToView });
            }
            return results;
        }""")
        
        print(f"\nFound {len(doc_info)} documents")
        for i, d in enumerate(doc_info):
            flag = "[PDF]" if d['hasClickToView'] else "[   ]"
            print(f"  {i+1:2d}. {flag} {d['title']}")
        
        # Process each document with a Click to View button
        download_active = False
        
        for idx, info in enumerate(doc_info):
            doc_title = info['title'] or f"document_{idx+1}"
            title_lower = doc_title.lower()
            
            # Enable when we hit lesson plan (topic 3 in the range)
            if not download_active:
                if 'lesson plan' in title_lower:
                    download_active = True
                    print(f"\n--- START: {doc_title} ---")
                else:
                    print(f"[{idx+1}/{len(doc_info)}] Skipping: {doc_title}")
                    continue
            
            # Stop after topic 14 Blogs and weblinks
            if 'blogs' in title_lower or 'weblink' in title_lower:
                print(f"\n[{idx+1}/{len(doc_info)}] Processing FINAL: {doc_title}")
                # Will process below, then break
            
            if not info['hasClickToView']:
                print(f"\n[{idx+1}/{len(doc_info)}] No PDF for: {doc_title} — skipping")
                continue
            
            print(f"\n[{idx+1}/{len(doc_info)}] Processing: {doc_title}")
            
            try:
                # *** RESET per-document URL slot BEFORE clicking ***
                last_intercepted.clear()
                
                # Find and click the SPECIFIC "Click to View" button for this document index
                # We count visible "Click to View" buttons and click the Nth one
                clicked = await page.evaluate(f"""() => {{
                    const allBtns = Array.from(document.querySelectorAll('*')).filter(el =>
                        el.children.length === 0 &&
                        el.textContent && 
                        el.textContent.trim() === 'Click to View'
                    );
                    // Each doc may have 1+ buttons. We need to map to document index.
                    // Strategy: scroll the Nth button into view and click it.
                    const docIndex = {idx};
                    
                    // Build mapping of date -> buttons nearby
                    const postedEls = Array.from(document.querySelectorAll('*')).filter(el =>
                        el.children.length === 0 &&
                        el.textContent &&
                        el.textContent.match(/Posted .+, \\d{{4}},/)
                    );
                    
                    if (docIndex < postedEls.length) {{
                        const dateEl = postedEls[docIndex];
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
                            btn.scrollIntoView();
                            btn.click();
                            return 'clicked: ' + (btn.tagName);
                        }}
                    }}
                    return 'not found';
                }}""")
                
                print(f"  Click result: {clicked}")
                
                # Wait for the PDF viewer to open and trigger the signed-url API call
                print(f"  Waiting for viewer + API interception (10s)...")
                await asyncio.sleep(10)
                
                # FALLBACK: If the response listener didn't capture it (e.g. Service Worker),
                # check the performance API which captures ALL requests including SW fetches
                if not last_intercepted:
                    perf_urls = await page.evaluate("""() => {
                        return performance.getEntriesByType('resource')
                            .map(e => e.name)
                            .filter(u => u.includes('signed-url') || 
                                        u.includes('storage.googleapis.com') || 
                                        u.includes('firebasestorage'))
                            .reverse();  // newest first
                    }""")
                    if perf_urls:
                        found = perf_urls[0]
                        if found not in captured_urls:
                            print(f"  [PERF API] Found URL: {found[:80]}...")
                            last_intercepted.clear()
                            last_intercepted.append(found)
                            captured_urls.add(found)
                    else:
                        print(f"  [DEBUG] No signed/storage URLs in performance API either.")
                        # Dump all performance entries for inspection
                        all_perf = await page.evaluate("""() => 
                            performance.getEntriesByType('resource')
                                .map(e => e.name)
                                .filter(u => u.includes('api.parul') || u.includes('storage'))
                        """)
                        for u in all_perf[-5:]:
                            print(f"    perf: {u[:100]}")

                
                # Read EXACTLY the URL that was intercepted for THIS document
                if last_intercepted:
                    found_url = last_intercepted[0]
                    try:
                        safe_title = sanitize_filename(doc_title)
                        url_lower = found_url.lower()
                        if '.pptx' in url_lower or '%2epptx' in url_lower or '.ppt' in url_lower:
                            ext = '.pptx'
                        else:
                            ext = '.pdf'
                        fname = f"{safe_title}{ext}"
                        
                        out_path = OUTPUT_DIR / fname
                        if out_path.exists():
                            print(f"  [SKIP] Already downloaded: {fname}")
                        else:
                            req = urllib.request.Request(
                                found_url,
                                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
                            )
                            with urllib.request.urlopen(req, timeout=60) as resp:
                                content = resp.read()
                            out_path.write_bytes(content)
                            size_kb = len(content) / 1024
                            print(f"  [OK] SAVED: {fname} ({size_kb:.1f} KB)")
                            downloaded.append(fname)
                    except Exception as e:
                        print(f"  [ERR] Download failed: {e}")
                else:
                    print("  [WARN] No signed URL intercepted. May be a non-file item.")
                
                # Close the viewer
                await page.keyboard.press('Escape')
                await asyncio.sleep(1)
                try:
                    await page.locator('button[aria-label="close"], [class*="close-btn"]').first.click(timeout=2000)
                except:
                    pass
                await asyncio.sleep(1)
                
                if 'blogs' in title_lower or 'weblink' in title_lower:
                    print(f"\n--- REACHED END TOPIC: {doc_title}. Stopping. ---")
                    break

            except Exception as e:
                print(f"  Error processing document {idx+1}: {e}")
                await page.keyboard.press('Escape')
                await asyncio.sleep(1)
        
        # Print summary
        print(f"\n{'='*60}")
        print("DOWNLOAD COMPLETE")
        print(f"{'='*60}")
        print(f"Files downloaded: {len(downloaded)}")
        print(f"URLs captured: {len(captured_urls)}")
        print(f"Output directory: {OUTPUT_DIR}")
        print()
        
        if downloaded:
            print("Downloaded files:")
            for f in downloaded:
                fpath = OUTPUT_DIR / f
                size = fpath.stat().st_size / 1024 if fpath.exists() else 0
                print(f"  [OK] {f} ({size:.1f} KB)")
        
        if captured_urls and not downloaded:
            print("\nCaptured URLs (download manually if auto-download failed):")
            for url in list(captured_urls)[:10]:
                print(f"  [URL] {url[:100]}...")
        
        # Save log
        log_path = OUTPUT_DIR / "download_log.txt"
        with open(log_path, 'w') as f:
            f.write(f"Parul University Download Log\n")
            f.write(f"Date: {datetime.now()}\n")
            f.write(f"{'='*60}\n\n")
            f.write(f"Downloaded Files ({len(downloaded)}):\n")
            for d in downloaded:
                f.write(f"  - {d}\n")
            f.write(f"\nCaptured URLs ({len(captured_urls)}):\n")
            for url in captured_urls:
                f.write(f"\nURL: {url}\n")
        
        print(f"\nLog saved: {log_path}")
        
        # Keep browser open for manual inspection
        print("\nBrowser will remain open for 30 seconds for manual inspection...")
        print("Press Ctrl+C to exit immediately.")
        try:
            await asyncio.sleep(30)
        except KeyboardInterrupt:
            pass
        
        await browser.close()

if __name__ == "__main__":
    asyncio.run(run())
