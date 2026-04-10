import asyncio
from playwright.async_api import async_playwright

async def run():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()

        all_req_urls = []
        capture_all = [False]   # start capturing after Click to View

        def on_req(request):
            if capture_all[0]:
                print(f'[REQ] {request.method} {request.url[:150]}')

        async def on_resp(response):
            if capture_all[0]:
                print(f'[RESP {response.status}] {response.url[:150]}')
                try:
                    ct = response.headers.get('content-type', '')
                    if 'json' in ct:
                        body = await response.json()
                        print(f'  JSON: {str(body)[:200]}')
                except Exception as e:
                    pass

        page.on('request', on_req)
        page.on('response', on_resp)

        print('Navigating to login...')
        await page.goto('https://elearning.paruluniversity.ac.in/auth/login', wait_until='domcontentloaded')
        await asyncio.sleep(3)

        print('Logging in...')
        await page.type('input[type=email]', '2303031300051@paruluniversity.ac.in', delay=50)
        await page.type('input[type=password]', 'Sai@2005', delay=50)
        await page.evaluate("document.querySelector('ion-button:not(.plain)').click()")
        await asyncio.sleep(8)

        print(f'URL after login: {page.url}')
        await page.goto(
            'https://elearning.paruluniversity.ac.in/classrooms/691dda5b7a768f436da5c995/subjects/691f68dfd758dcbaa2b7af34',
            wait_until='domcontentloaded'
        )
        await asyncio.sleep(5)

        print('Clicking 3. Lesson Plan row...')
        lesson_plan = page.locator('text=3. Lesson Plan').first
        try:
            await lesson_plan.click(timeout=5000)
        except Exception:
            print('  Could not click Lesson Plan by text, trying JS...')
        await asyncio.sleep(2)

        # Enable capture BEFORE clicking
        capture_all[0] = True
        print('Clicking Click to View via the same JS the main script uses...')
        clicked = await page.evaluate("""() => {
            const postedEls = Array.from(document.querySelectorAll('*')).filter(el =>
                el.children.length === 0 &&
                el.textContent &&
                el.textContent.match(/Posted .+, \\d{4},/)
            );
            // Index 2 = 3rd document = 3. Lesson Plan
            const docIndex = 2;
            if (docIndex < postedEls.length) {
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
                if (btn) {
                    btn.scrollIntoView();
                    btn.click();
                    return 'clicked: ' + btn.tagName;
                }
            }
            return 'not found';
        }""")
        print(f'Click result: {clicked}')

        print('Waiting 20 seconds for viewer to load...')
        await asyncio.sleep(20)


        print(f'\n=== TOTAL INTERCEPTED: {len(all_req_urls)} ===')
        for u in all_req_urls:
            print(f'  {u}')

        # Also check performance API
        perf = await page.evaluate("""() => {
            return JSON.stringify(
                performance.getEntriesByType('resource')
                    .map(e => e.name)
                    .filter(u => u.includes('storage') || u.includes('firebase') || u.includes('signed') || u.includes('api.parul'))
            );
        }""")
        print(f'\n=== PERFORMANCE API RESULTS ===')
        print(perf)

        input('\nPress Enter to close browser...')
        await browser.close()

asyncio.run(run())
