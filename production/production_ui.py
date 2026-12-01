#!/usr/bin/env python3
"""Embed the production recovery dashboard and streaming diagnostic controls."""
from pathlib import Path
import sys


def apply(root):
    source = Path(__file__).resolve().parent / 'web'
    path = root / 'upstream/main/web/index.html'
    text = path.read_text()
    old = '<div class="btns"><button type="button" class="btn" id="hunterDownloadLog">Скачать полный журнал</button></div><p class="note" id="hunterLogStatus" role="status">Журнал текущего запуска (RAM).</p>'
    new = '''<div class="btns"><a class="btn" id="hunterDownloadLog" href="/api/diagnostics" download="bitaxe-diagnostics.json">Скачать полный журнал</a><button type="button" class="btn alt" id="hunterShareLog">Отправить диагностику</button></div><p class="note" id="hunterLogStatus" role="status">События и доступные измерения, причина последнего сбоя и сохранённые критические события. Файл JSON для ChatGPT или Codex.</p>'''
    assert text.count(old) == 1
    text = text.replace(old, new, 1)
    start = text.index("<script>\ndocument.getElementById('hunterDownloadLog').addEventListener")
    end = text.index('</script>', start) + len('</script>')
    text = text[:start] + '<script>\n' + (source/'diagnostics.js').read_text() + '\n</script>' + text[end:]
    old = '<div>Лучший режим</div><div id="tbest">--</div><div>Шагов проверено</div><div id="tsteps">0</div>'
    new = '''<div>Лучший результат поиска</div><div id="tbest">--</div><div>Проверен в текущей сессии</div><div id="sessionPoint">—</div><div>Историческая точка из карты</div><div id="archivePoint">—</div><div>Последний сбой</div><div id="lastFault">—</div><div>Действие контроллера</div><div id="recoveryAction">—</div><div>Следующая попытка</div><div id="recoveryNext">—</div><div>Попыток восстановления</div><div id="recoveryAttempts">—</div><div>Сохранение NVS</div><div id="nvsStatus">—</div><div>Основной пул</div><div id="primaryPool">—</div><div>Резервный пул</div><div id="backupPool">—</div><div>Шагов проверено</div><div id="tsteps">0</div>'''
    assert text.count(old) == 1
    text = text.replace(old, new, 1)
    start = text.index('function fastsearchDashboard(x){')
    end = text.index('function turboRender(){', start)
    text = text[:start] + (source/'fastsearch-status.js').read_text() + '\n' + text[end:]
    old = 'const d=turboData,armed=!!d?.armed;'
    assert text.count(old) == 1
    text = text.replace(old, 'const d=turboData,armed=recoveryActive(d);', 1)
    old = "(states[d.state]||'Статус')+' · поиск до '"
    assert text.count(old) == 1
    text = text.replace(old, "(recoveryNames[d.recoveryState]||states[d.state]||'Статус')+' · поиск до '", 1)
    text = text.replace('<div class="kv" style="margin-top:12px"><div>Подтверждённый', '<div class="kv productionStatus" style="margin-top:12px"><div>Подтверждённый', 1)
    css = '<style>.productionStatus>div{min-width:0;overflow-wrap:anywhere}#tph{white-space:normal}#tpt{min-width:0;overflow-wrap:anywhere}</style>'
    text = text.replace('</head>', css+'</head>', 1)
    text = text.replace('if(turboData?.available)fastsearchDashboard(turboData);', 'if(turboData?.available)fastsearchDashboard(turboData);else fastsearchUnavailable();')
    path.write_text(text)
    (root/'overlay/main/web/index.html').write_text(text)

    checks = Path(__file__).resolve().parent/'browser_checks.py'
    (root/'tests/production_ui_browser.py').write_text(checks.read_text())
    test = root/'tests/browser.py'
    body = test.read_text()
    anchor = '  await b.close()'
    assert body.count(anchor) == 1
    body = body.replace(anchor, '  from production_ui_browser import check_production_ui\n  await check_production_ui(page,turbo,http_fail)\n  assert not errors,errors\n'+anchor, 1)
    body = body.replace("  await page.route('http://axeforge.test/'", "  from production_ui_browser import diagnostic_origin\n  origin=diagnostic_origin()\n  await page.route(origin", 1)
    body = body.replace("await page.goto('http://axeforge.test/')", 'await page.goto(origin)', 1)
    test.write_text(body)


if __name__ == '__main__':
    apply(Path(sys.argv[1]))
    print('Production UI: explicit recovery/session/archive state and streamed Safari diagnostic download')
