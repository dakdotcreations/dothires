const cacheName='dothires-v2'
const assets=['logo.svg','lucide.svg','jakarta.woff2','site.css','site.js','teacher.webp'].map(name=>'/static/'+name)
self.addEventListener('install',event=>event.waitUntil(caches.open(cacheName).then(cache=>cache.addAll(assets))))
self.addEventListener('activate',event=>event.waitUntil(caches.delete('assets1')))
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url)
 if(event.request.method==='GET'&&url.origin===location.origin&&assets.includes(url.pathname)){
   event.respondWith(fetch(event.request).catch(()=>caches.match(event.request)))
 }
})
