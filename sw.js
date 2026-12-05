/* Service Worker: App offline nutzbar, aber Updates und Kaufland-Preise nie einfrieren. */
var VERSION='v2';
var CACHE='einkaufsliste-'+VERSION;
var STATIC=['zxing-library.min.js','icon-192.png','icon-512.png','icon-maskable-192.png','icon-maskable-512.png','apple-touch-icon.png'];
var SHELL=['./','index.html','manifest.webmanifest'];

self.addEventListener('install',function(e){
  e.waitUntil(caches.open(CACHE).then(function(c){return c.addAll(SHELL.concat(STATIC));}).then(function(){return self.skipWaiting();}));
});
self.addEventListener('activate',function(e){
  e.waitUntil(caches.keys().then(function(ks){return Promise.all(ks.filter(function(k){return k.indexOf('einkaufsliste-')===0&&k!==CACHE;}).map(function(k){return caches.delete(k);}));}).then(function(){return self.clients.claim();}));
});

// Netzwerk zuerst (mit Zeitlimit), bei Fehler/offline der letzte gespeicherte Stand
function networkFirst(req,ms){
  return new Promise(function(resolve){
    var done=false;
    function fromCache(){return caches.match(req,{ignoreSearch:true}).then(function(r){return r||(req.mode==='navigate'?caches.match('index.html'):undefined);});}
    var timer=setTimeout(function(){fromCache().then(function(r){if(r&&!done){done=true;resolve(r);}});},ms);
    fetch(new Request(req,{cache:'no-cache'})).then(function(res){
      clearTimeout(timer);
      if(res&&res.ok){var copy=res.clone();caches.open(CACHE).then(function(c){c.put(req.mode==='navigate'?'index.html':req.url.split('?')[0],copy);});}
      if(!done){done=true;resolve(res);}
    }).catch(function(){
      clearTimeout(timer);
      fromCache().then(function(r){if(!done){done=true;resolve(r||Response.error());}});
    });
  });
}

self.addEventListener('fetch',function(e){
  var req=e.request;
  if(req.method!=='GET')return;
  var url=new URL(req.url);
  if(url.origin!==self.location.origin)return; // Open Food Facts, CDN usw. gehen direkt durchs Netz
  var path=url.pathname.split('/').pop();
  if(path==='kaufland-preise.json'){e.respondWith(networkFirst(req,6000));return;}  // immer frisch, nie eingefroren
  if(req.mode==='navigate'||path===''||path==='index.html'||path==='manifest.webmanifest'||path==='sw.js'){
    e.respondWith(networkFirst(req,4000));return;
  }
  e.respondWith(caches.match(req).then(function(r){return r||fetch(req).then(function(res){
    if(res&&res.ok){var copy=res.clone();caches.open(CACHE).then(function(c){c.put(req,copy);});}return res;});}));
});
