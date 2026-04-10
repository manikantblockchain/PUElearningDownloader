"""
NEW APPROACH: Use Parul's own REST API directly.
1. POST to /api/sessions/token to get an auth token
2. GET /api/classroom-streams/{subjectId} to get document list (encrypted body)
3. The encryption is AES - we need the key, OR we intercept the decrypted data from the browser's memory.

Actually simpler: We let the browser do the decryption (it's the Angular app that decrypts).
We inject JS to hook into the Angular service that calls the API and grab the decrypted result.
"""
import asyncio
from playwright.async_api import async_playwright

SUBJECT_ID = "691f68dfd758dcbaa2b7af34"
CLASSROOM_ID = "691dda5b7a768f436da5c995"
SUBJECT_URL = f"https://elearning.paruluniversity.ac.in/classrooms/{CLASSROOM_ID}/subjects/{SUBJECT_ID}"

async def run():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()
        
        # Capture the auth token from any API request
        auth_token = [None]
        
        def on_req(req):
            auth_header = req.headers.get('authorization') or req.headers.get('Authorization')
            if auth_header and auth_token[0] is None:
                auth_token[0] = auth_header
                print(f'[AUTH TOKEN]: {auth_header[:50]}...')
        
        page.on('request', on_req)
        
        print('Logging in...')
        await page.goto('https://elearning.paruluniversity.ac.in/auth/login', wait_until='domcontentloaded')
        await asyncio.sleep(3)
        await page.type('input[type=email]', '2303031300051@paruluniversity.ac.in', delay=50)
        await page.type('input[type=password]', 'Sai@2005', delay=50)
        await page.evaluate("document.querySelector('ion-button:not(.plain)').click()")
        await asyncio.sleep(8)

        print(f'URL: {page.url}')
        
        # Navigate to subject page to trigger more API calls
        await page.goto(SUBJECT_URL, wait_until='domcontentloaded')
        await asyncio.sleep(5)

        # Check localStorage for token
        token_from_storage = await page.evaluate("""() => {
            return localStorage.getItem('token') || sessionStorage.getItem('token') || 
                   Object.keys(localStorage).map(k => ({ k, v: localStorage.getItem(k) }))
                       .filter(x => x.v && x.v.startsWith('eyJ'))
                       .map(x => x.v)[0] || 'not found';
        }""")
        print(f'\n[TOKEN FROM STORAGE]: {str(token_from_storage)[:100]}')
        
        if auth_token[0]:
            print(f'\n[TOKEN FROM REQUESTS]: {auth_token[0][:100]}')
        
        input('\nPress Enter to close...')
        await browser.close()

asyncio.run(run())
