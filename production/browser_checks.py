"""Browser assertions against the actual final firmware HTML, using network fixtures."""
import json
from pathlib import Path

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

DIAGNOSTICS = {'manifest': {'format': 1}, 'events': [{'sequence': 1, 'reason': 'telemetry'}],
               'telemetry': [], 'fastsearch': {}, 'system': {}, 'nvs': {}, 'network': {}}


def diagnostic_origin():
    # Download navigations bypass Playwright route fixtures in Chromium. Use a real HTTP server.
    class Attachment(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != '/api/diagnostics':
                self.send_error(404)
                return
            body = json.dumps(DIAGNOSTICS).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Disposition', 'attachment; filename="bitaxe-diagnostics.json"')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Attachment)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return 'http://127.0.0.1:' + str(server.server_port) + '/'


async def check_production_ui(page, turbo, http_fail):
    saved = dict(turbo)
    turbo.update({'armed': False, 'state': 4, 'reason': 'telemetry',
                  'recoveryState': 'wait_telemetry', 'recoveryAttempt': 3,
                  'retryInMs': 120001, 'lastFault': 'telemetry',
                  'telemetryFault': 'power_sample_stale', 'sessionVerified': False,
                  'bestFreq': 800, 'bestMv': 1210, 'bestGHs': 1634,
                  'persisted': False, 'storageError': 4357,
                  'points': [{'frequency': 838, 'millivolts': 1230,
                              'asicGHs': 1680, 'acceptedGHs': 1600, 'watts': 24.5}]})
    await page.wait_for_function('!turboBusy')
    await page.evaluate('turboLoad(true)')
    await page.evaluate('tab("dash")')
    await page.wait_for_function('!turboBusy')
    await page.wait_for_function('document.getElementById("tph").textContent.includes("Ожидание достоверных датчиков")')
    assert 'Ожидание достоверных датчиков' in await page.locator('#tph').text_content()
    assert '800 МГц @ 1210 мВ' in await page.locator('#tbest').text_content()
    assert 'кандидат, требует VERIFY' in await page.locator('#tbest').text_content()
    assert '838 МГц @ 1230 мВ' in await page.locator('#archivePoint').text_content()
    assert 'не завершена' in await page.locator('#sessionPoint').text_content()
    assert 'Данные мощности устарели' in await page.locator('#lastFault').text_content()
    assert await page.locator('#recoveryAttempts').text_content() == '3'
    assert await page.locator('#recoveryNext').text_content() == '121 с'
    assert '4357' in await page.locator('#nvsStatus').text_content()
    assert 'stratum.bitaxe.de' in await page.locator('#primaryPool').text_content()
    assert 'stratum.ckpool.org' in await page.locator('#backupPool').text_content()
    for width in [320, 375, 390, 430]:
        await page.set_viewport_size({'width': width, 'height': 844})
        assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
    assert not await page.locator('#turboStop').is_disabled()
    assert await page.locator('#turboStart').is_disabled()
    turbo.update({'armed': True, 'state': 3, 'recoveryState': 'hold',
                  'sessionVerified': True, 'sessionFreq': 800,
                  'sessionMv': 1210, 'sessionGHs': 1634, 'retryInMs': 0})
    await page.wait_for_function('!turboBusy')
    await page.evaluate('turboLoad(true)')
    assert 'Удержание' in await page.locator('#tph').text_content()
    assert '800 МГц @ 1210 мВ' in await page.locator('#sessionPoint').text_content()
    turbo.update({'armed': False, 'recoveryState': 'user_stop', 'reason': 'user'})
    await page.wait_for_function('!turboBusy')
    await page.evaluate('turboLoad(true)')
    assert 'Остановлено пользователем' in await page.locator('#tph').text_content()
    assert await page.locator('#turboStop').is_disabled()
    http_fail['/api/turbo'] = 503
    await page.wait_for_function('!turboBusy')
    await page.evaluate('turboLoad(true)')
    assert 'статус недоступен' in await page.locator('#tph').text_content()
    assert 'Нет актуального' in await page.locator('#sessionPoint').text_content()
    http_fail.clear()
    turbo.clear()
    turbo.update(saved)
    await page.evaluate('turboLoad(true);tab("system")')
    await page.wait_for_function('!turboBusy')
    assert await page.locator('#hunterDownloadLog').is_visible()
    assert await page.locator('#hunterShareLog').is_visible()
    assert await page.locator('#hunterDownloadLog').get_attribute('href') == '/api/diagnostics'
    fixture = DIAGNOSTICS
    async with page.expect_download() as downloaded:
        await page.locator('#hunterDownloadLog').click()
    download = await downloaded.value
    assert download.suggested_filename == 'bitaxe-diagnostics.json'
    assert json.loads(Path(await download.path()).read_text()) == fixture
    # Real insecure local HTTP download fallback: no Web Share requirement.
    await page.evaluate('''()=>{
     window.__savedSecure=Object.getOwnPropertyDescriptor(window,'isSecureContext');
     Object.defineProperty(window,'isSecureContext',{value:false,configurable:true});
    }''')
    async with page.expect_download() as downloaded:
        await page.locator('#hunterShareLog').click()
    assert (await downloaded.value).suggested_filename == 'bitaxe-diagnostics.json'
    assert 'Меню отправки недоступно' in await page.locator('#hunterLogStatus').text_content()
    # Exercise feature detection, bounded preparation and separate user gesture for files.
    await page.evaluate('''fixture => {
     window.__downloadFixture=fixture;
     window.__savedFetch=window.fetch;
     Object.defineProperty(window,'isSecureContext',{value:true,configurable:true});
     Object.defineProperty(navigator,'canShare',{value:({files})=>files.length===1,configurable:true});
     Object.defineProperty(navigator,'share',{value:async ({files})=>{
      window.__shareActivation=navigator.userActivation.isActive;
      window.__sharedContent=await files[0].text();
     },configurable:true});
     window.fetch=async (url,opts)=>String(url)==='/api/diagnostics'
      ? new Response(JSON.stringify(window.__downloadFixture),{status:200}) : window.__savedFetch(url,opts);
    }''', fixture)
    await page.locator('#hunterShareLog').click()
    await page.wait_for_function('document.getElementById("hunterShareLog").textContent.includes("Открыть")')
    assert not await page.evaluate('Boolean(window.__sharedContent)')
    await page.locator('#hunterShareLog').click()
    await page.wait_for_function('Boolean(window.__sharedContent)')
    assert await page.evaluate('window.__shareActivation')
    assert json.loads(await page.evaluate('window.__sharedContent')) == fixture
    await page.evaluate('''()=>{
     window.__sharedContent=null;window.__readerCancelled=false;
     window.fetch=async()=>new Response(new ReadableStream({
      start(c){c.enqueue(new Uint8Array(256*1024+1));},
      cancel(){window.__readerCancelled=true;}
     }));
    }''')
    await page.locator('#hunterShareLog').click()
    await page.wait_for_function('!document.getElementById("hunterShareLog").disabled')
    assert 'лимит' in await page.locator('#hunterLogStatus').text_content()
    assert await page.evaluate('window.__readerCancelled')
    assert not await page.evaluate('Boolean(window.__sharedContent)')
    await page.evaluate('''()=>{
     window.fetch=window.__savedFetch;
     Object.defineProperty(window,'isSecureContext',window.__savedSecure);
     delete navigator.share;delete navigator.canShare;
    }''')
    print('PASS production UI: distinct session/archive/recovery, NVS failure, direct HTTP download, '
          'Web Share feature fallback, second trusted click, bounded cancellation', flush=True)
