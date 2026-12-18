lucide.createIcons();
document.querySelector('#menu')?.addEventListener('click',()=>document.body.classList.toggle('open'));
document.querySelector('.print')?.addEventListener('click',()=>window.print());
document.addEventListener('change',e=>{if(e.target.matches('[name=range]')) e.target.form.submit()});
document.addEventListener('keydown',e=>{
 if((e.metaKey||e.ctrlKey)&&e.key==='k'){e.preventDefault();document.querySelector('.search input')?.focus()}
 if(e.key==='Escape')document.body.classList.remove('open')
});

// The server polls the portals. A visible tab only rereads its own filtered results.
if (document.querySelector('.portals')) {
  let refreshing = false;
  async function refreshNotices() {
    if (refreshing || document.hidden || !document.querySelector(".portals")) return;
    refreshing = true;
    try {
      const response = await fetch(location.href, {
        cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) throw Error();
      const fresh = new DOMParser().parseFromString(await response.text(), 'text/html');
      if (!fresh.querySelector('.portals')) throw Error();
      for (const selector of ['.portals', '.coverage a', '.cards', '.split', '.table']) {
        const current = document.querySelector(selector);
        const next = fresh.querySelector(selector);
        if (!next || !current || current.contains(document.activeElement)) continue;
        const scroll = current.querySelector('.overflow')?.scrollLeft;
        current.replaceWith(next);
        if (scroll) next.querySelector('.overflow').scrollLeft = scroll;
      }
      lucide.createIcons();
      document.querySelector('#update-status').textContent = '';
    } catch {
      document.querySelector('#update-status').textContent =
        'Could not refresh this view. Showing earlier results.';
    } finally {
      refreshing = false;
    }
  }
  window.setInterval(refreshNotices, 60000);
  document.addEventListener('visibilitychange', refreshNotices);
}
