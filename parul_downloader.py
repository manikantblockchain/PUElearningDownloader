#!/usr/bin/env python3
"""
Parul University File Downloader
Uses CDP (Chrome DevTools Protocol) via pychrome to intercept and download
Firebase Storage files from the Parul University e-learning portal.

Usage:
1. Open Chrome with: chrome.exe --remote-debugging-port=9222
2. Log into Parul University and navigate to the subject page
3. Run this script
4. Click on each document in the browser to open it
5. The script will automatically capture URLs and download files
"""

import json
import os
import re
import sys
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime

OUTPUT_DIR = r"D:\CTRL Intelligence\Parul Downloads"
SUBJECT_URL = "https://elearning.paruluniversity.ac.in/classrooms/691dda5b7a768f436da5c995/subjects/691f68dfd758dcbaa2b7af34"
DEBUG_PORT = 9222

# Storage for captured URLs
captured_urls = {}
downloaded_files = []

def ensure_dir(path):
    os.makedirs(path, exist_ok=True)

def sanitize_filename(name):
    """Remove invalid characters from filename."""
    name = re.sub(r'[<>:"/\\|?*]', '_', name)
    return name[:200]

def get_filename_from_url(url):
    """Extract a meaningful filename from Firebase Storage URL."""
    # Firebase URLs look like: .../o/PATH_ENCODED?alt=media&token=...
    match = re.search(r'/o/([^?]+)', url)
    if match:
        path = urllib.parse.unquote(match.group(1))
        # Get just the filename part
        filename = path.split('/')[-1]
        return sanitize_filename(filename)
    return f"download_{int(time.time())}.pdf"

def download_file(url, filename):
    """Download a file from a URL."""
    output_path = os.path.join(OUTPUT_DIR, filename)
    if os.path.exists(output_path):
        print(f"  [SKIP] Already exists: {filename}")
        return True
    
    print(f"  [DOWNLOADING] {filename}")
    print(f"  URL: {url[:80]}...")
    
    try:
        req = urllib.request.Request(
            url,
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                'Accept': '*/*',
                'Referer': SUBJECT_URL,
            }
        )
        with urllib.request.urlopen(req, timeout=60) as response:
            content = response.read()
            with open(output_path, 'wb') as f:
                f.write(content)
        
        size_kb = len(content) / 1024
        print(f"  [SUCCESS] Saved {filename} ({size_kb:.1f} KB)")
        downloaded_files.append(filename)
        return True
    except Exception as e:
        print(f"  [ERROR] Failed to download {filename}: {e}")
        return False

def try_pychrome():
    """Try using pychrome library."""
    try:
        import pychrome
    except ImportError:
        print("pychrome not installed. Installing...")
        os.system("pip install pychrome -q")
        import pychrome
    
    print("\nConnecting to Chrome DevTools Protocol...")
    browser = pychrome.Browser(url=f"http://localhost:{DEBUG_PORT}")
    
    tabs = browser.list_tab()
    print(f"Found {len(tabs)} browser tabs")
    
    # Find Parul University tab
    parul_tab = None
    for tab in tabs:
        if 'paruluniversity' in tab.url:
            parul_tab = tab
            print(f"Found Parul tab: {tab.url[:80]}")
            break
    
    if not parul_tab:
        print("Parul University tab not found!")
        print("Please navigate to the subject page first.")
        return False
    
    # Start tab
    parul_tab.start()
    
    # Set up network event handlers
    captured_in_session = set()
    
    def on_request(requestId, request, **kwargs):
        url = request.get('url', '')
        if 'firebasestorage.googleapis.com' in url or 'storage.googleapis.com' in url:
            if url not in captured_urls and url not in captured_in_session:
                captured_in_session.add(url)
                print(f"\n[CDP] FOUND URL: {url[:100]}...")
                filename = get_filename_from_url(url)
                captured_urls[url] = filename
                download_file(url, filename)
    
    parul_tab.Network.requestWillBeSent = on_request
    parul_tab.Network.enable()
    
    # Also inject JavaScript hooks
    js_hook = """
    (function() {
        if (window._parulHooked) return 'already hooked';
        window._parulHooked = true;
        window._parulUrls = [];
        
        const origFetch = window.fetch;
        window.fetch = async function(...args) {
            const url = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
            if (url && (url.includes('firebasestorage') || url.includes('storage.googleapis'))) {
                window._parulUrls.push(url);
                console.log('[PARUL]', url);
            }
            return origFetch.apply(this, args);
        };
        
        const origXHR = XMLHttpRequest.prototype.open;
        XMLHttpRequest.prototype.open = function(m, url) {
            if (url && (url.includes('firebasestorage') || url.includes('storage.googleapis'))) {
                window._parulUrls.push(url);
                console.log('[PARUL]', url);
            }
            return origXHR.apply(this, arguments);
        };
        
        return 'hooks installed';
    })()
    """
    
    result = parul_tab.Runtime.evaluate(expression=js_hook, returnByValue=True)
    print(f"JS hooks: {result.get('result', {}).get('value', 'unknown')}")
    
    print("\n" + "="*60)
    print("MONITORING ACTIVE - Please do the following in Chrome:")
    print("1. Click on each document in the Classwork section")
    print("2. Click 'Click to View' for each document")
    print("3. Wait for each PDF to fully load (~5 seconds)")
    print("4. Proceed to next document")
    print("\nPress Ctrl+C when all documents are opened")
    print("="*60 + "\n")
    
    last_count = 0
    last_check = time.time()
    
    try:
        while True:
            # Periodically check JS-captured URLs
            if time.time() - last_check > 2:
                try:
                    result = parul_tab.Runtime.evaluate(
                        expression="JSON.stringify(window._parulUrls || [])",
                        returnByValue=True
                    )
                    val = result.get('result', {}).get('value', '[]')
                    urls_list = json.loads(val)
                    
                    for url in urls_list:
                        if url and url not in captured_urls:
                            print(f"\n[JS] FOUND URL: {url[:100]}...")
                            filename = get_filename_from_url(url)
                            captured_urls[url] = filename
                            download_file(url, filename)
                    
                    # Also check performance API
                    result = parul_tab.Runtime.evaluate(
                        expression="""
                        (function() {
                            const e = performance.getEntriesByType('resource');
                            return JSON.stringify([...new Set(
                                e.map(r => r.name).filter(u => 
                                    u.includes('firebasestorage') || 
                                    u.includes('storage.googleapis')
                                )
                            )]);
                        })()
                        """,
                        returnByValue=True
                    )
                    val = result.get('result', {}).get('value', '[]')
                    perf_urls = json.loads(val)
                    
                    for url in perf_urls:
                        if url and url not in captured_urls:
                            print(f"\n[PERF] FOUND URL: {url[:100]}...")
                            filename = get_filename_from_url(url)
                            captured_urls[url] = filename
                            download_file(url, filename)
                
                except Exception as e:
                    pass
                
                last_check = time.time()
            
            # Status update every 5 seconds
            total = len(captured_urls)
            if total != last_count:
                print(f"\nStatus: {total} URLs found, {len(downloaded_files)} files downloaded")
                last_count = total
            
            sys.stdout.write(f"\r[{datetime.now().strftime('%H:%M:%S')}] Captured: {len(captured_urls)} | Downloaded: {len(downloaded_files)} | Waiting... (Ctrl+C to finish)")
            sys.stdout.flush()
            time.sleep(0.5)
    
    except KeyboardInterrupt:
        print("\n\nCapture stopped by user.")
    
    parul_tab.stop()
    return True

def try_raw_cdp():
    """Fallback: Use raw HTTP requests to CDP."""
    import http.client
    import threading
    
    # Get page list
    conn = http.client.HTTPConnection(f"localhost:{DEBUG_PORT}")
    conn.request("GET", "/json")
    response = conn.getresponse()
    pages = json.loads(response.read())
    conn.close()
    
    print(f"Found {len(pages)} pages")
    parul_page = next((p for p in pages if 'paruluniversity' in p.get('url', '')), None)
    
    if not parul_page:
        print("Parul University page not found in browser!")
        print("Open pages:", [p.get('url', '') for p in pages])
        return False
    
    print(f"Found Parul page: {parul_page['url'][:80]}")
    ws_url = parul_page['webSocketDebuggerUrl']
    print(f"WebSocket: {ws_url}")
    
    return True

def main():
    print("="*60)
    print("PARUL UNIVERSITY FILE DOWNLOADER")  
    print("="*60)
    
    ensure_dir(OUTPUT_DIR)
    print(f"Output directory: {OUTPUT_DIR}")
    
    # Check if Chrome is running with remote debugging
    try:
        conn = __import__('http.client', fromlist=['HTTPConnection']).HTTPConnection(f"localhost:{DEBUG_PORT}")
        conn.request("GET", "/json/version")
        response = conn.getresponse()
        version_info = json.loads(response.read())
        conn.close()
        print(f"Chrome version: {version_info.get('Browser', 'Unknown')}")
    except Exception as e:
        print(f"\nERROR: Cannot connect to Chrome on port {DEBUG_PORT}")
        print("Chrome is not running with remote debugging enabled!")
        print("\nPlease:")
        print("1. Close all Chrome windows")
        print('2. Run: chrome.exe --remote-debugging-port=9222')
        print("3. Log into Parul University")
        print("4. Navigate to the subject page")
        print("5. Run this script again")
        input("\nPress Enter to exit...")
        return
    
    # Try pychrome first
    success = try_pychrome()
    
    if not success:
        print("Trying fallback method...")
        try_raw_cdp()
    
    # Print summary
    print("\n" + "="*60)
    print("DOWNLOAD SUMMARY")
    print("="*60)
    print(f"Total URLs captured: {len(captured_urls)}")
    print(f"Files downloaded: {len(downloaded_files)}")
    print(f"Saved to: {OUTPUT_DIR}")
    print()
    
    if downloaded_files:
        print("Downloaded files:")
        for f in downloaded_files:
            full_path = os.path.join(OUTPUT_DIR, f)
            size = os.path.getsize(full_path) / 1024
            print(f"  ✓ {f} ({size:.1f} KB)")
    
    # Save URLs log
    urls_log = os.path.join(OUTPUT_DIR, "download_log.txt")
    with open(urls_log, 'w') as f:
        f.write(f"Download log - {datetime.now()}\n")
        f.write("="*60 + "\n\n")
        for url, fname in captured_urls.items():
            f.write(f"File: {fname}\nURL: {url}\n\n")
    
    print(f"\nLog saved to: {urls_log}")
    input("\nPress Enter to exit...")

if __name__ == "__main__":
    main()
