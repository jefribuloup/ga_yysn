// Tema, bayangan header, preloader + progress bar (pola dari Lontaras)
(function () {
  const root = document.documentElement;
  const overlay = document.getElementById('preloader');
  const bar = document.getElementById('progress');
  const header = document.querySelector('.bar');
  const KEY = 'aset-theme';

  document.getElementById('tema').addEventListener('click', () => {
    const t = root.dataset.theme === 'dark' ? 'light' : 'dark';
    root.dataset.theme = t;
    try { localStorage.setItem(KEY, t); } catch (e) {}
  });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', e => {
    let simpan = null;
    try { simpan = localStorage.getItem(KEY); } catch (_) {}
    if (!simpan) root.dataset.theme = e.matches ? 'dark' : 'light';
  });

  const bayang = () => header.classList.toggle('is-scrolled', scrollY > 8);
  addEventListener('scroll', bayang, { passive: true });
  bayang();

  const fill = bar.firstElementChild;
  let nilai = 0, rayap, tunda, mulai = performance.now();
  const gambar = () => { fill.style.transform = 'scaleX(' + nilai + ')'; };

  function start() {
    clearTimeout(tunda);
    clearInterval(rayap);
    nilai = .08; gambar();
    bar.classList.add('is-active');
    rayap = setInterval(() => { nilai += (.9 - nilai) * .12; gambar(); }, 200);
    overlay.classList.remove('is-hiding');
    root.classList.add('is-loading');
    mulai = performance.now();
  }

  function done() {
    clearTimeout(tunda);
    tunda = setTimeout(() => {
      clearInterval(rayap);
      nilai = 1; gambar();
      overlay.classList.add('is-hiding');
      tunda = setTimeout(() => { root.classList.remove('is-loading'); bar.classList.remove('is-active'); }, 350);
    }, Math.max(0, 500 - (performance.now() - mulai)));
  }

  window.preloader = { start, done };
  clearTimeout(window.pengaman);
  start();
  if (document.readyState === 'complete') done();
  else addEventListener('load', done, { once: true });
  setTimeout(done, 6000);   // pengaman bila ada aset macet

  // Kirim form biasa (Masuk/Keluar) juga menampilkan preloader
  document.addEventListener('submit', e => { if (!e.defaultPrevented) start(); });
  addEventListener('pageshow', e => { if (e.persisted) done(); });
})();
