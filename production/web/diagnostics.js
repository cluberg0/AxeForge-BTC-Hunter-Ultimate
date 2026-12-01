// This file is embedded verbatim into the production UI by production_ui.py.
// Downloads stream directly to the browser; only optional Web Share buffers a bounded file.
(() => {
 const download = document.getElementById('hunterDownloadLog');
 const share = document.getElementById('hunterShareLog');
 const status = document.getElementById('hunterLogStatus');
 let pendingFile = null;
 let busy = false;
 let expiry = 0;
 const shareAvailable = () => window.isSecureContext && typeof navigator.share === 'function' && typeof navigator.canShare === 'function' && typeof File === 'function';
 download.addEventListener('click', () => {
  status.textContent = 'Начато скачивание bitaxe-diagnostics.json. В Safari файл доступен в «Загрузках».';
 });
 share.addEventListener('click', async () => {
  if (busy) return;
  if (!shareAvailable()) {
   download.click();
   status.textContent = 'Меню отправки недоступно в этом браузере. Скачайте файл и приложите его к сообщению.';
   return;
  }
  if (pendingFile) {
   // A separate click retains the user activation required by iPhone Safari.
   const file = pendingFile;
   pendingFile = null;
   clearTimeout(expiry);
   share.textContent = 'Отправить диагностику';
   try {
    if (!navigator.canShare({files:[file]})) throw Error('Файлы не поддерживаются');
    await navigator.share({files:[file],title:'Bitaxe Gamma — диагностика'});
    status.textContent = 'Файл передан в меню отправки.';
   } catch (e) {
    if (e.name === 'AbortError') status.textContent = 'Отправка отменена. Файл можно скачать обычной кнопкой.';
    else { download.click(); status.textContent = 'Отправка недоступна. Начато обычное скачивание файла.'; }
   }
   return;
  }
  busy = true;
  share.disabled = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 20000);
  let reader;
  try {
   status.textContent = 'Подготовка файла для отправки…';
   const response = await fetch('/api/diagnostics', {cache:'no-store',signal:controller.signal});
   if (!response.ok) throw Error('HTTP ' + response.status);
   if (!response.body || typeof response.body.getReader !== 'function') throw Error('Потоковое чтение недоступно');
   reader = response.body.getReader();
   const chunks = [];
   let total = 0;
   while (true) {
    const part = await reader.read();
    if (part.done) break;
    total += part.value.byteLength;
    if (total > 256 * 1024) throw Error('Файл превышает лимит отправки');
    chunks.push(part.value);
   }
   const file = new File(chunks, 'bitaxe-diagnostics.json', {type:'application/json'});
   if (!navigator.canShare({files:[file]})) throw Error('Отправка файлов недоступна');
   pendingFile = file;
   share.textContent = 'Открыть меню отправки';
   status.textContent = 'Файл готов. Нажмите «Открыть меню отправки» и выберите приложение.';
   expiry = setTimeout(() => { pendingFile = null; share.textContent = 'Отправить диагностику'; }, 60000);
  } catch (e) {
   if (reader) { try { await reader.cancel(); } catch (_) {} }
   status.textContent = 'Не удалось подготовить отправку: ' + e.message + '. Используйте «Скачать полный журнал».';
  } finally {
   clearTimeout(timeout);
   if (reader) reader.releaseLock();
   busy = false;
   share.disabled = false;
  }
 });
})();
