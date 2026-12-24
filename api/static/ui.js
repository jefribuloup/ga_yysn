// Tema, bayangan header, preloader + progress bar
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
  let nilai = 0, frame, tunda, lepas, lalu = 0, selesai = false, mulai = 0;
  const gambar = () => { fill.style.transform = 'scaleX(' + nilai + ')'; };

  // Digerakkan tiap frame: melambat mendekati 90%, lalu meluncur ke 100% saat selesai
  function jalan(kini) {
    const dt = Math.min(64, Math.max(0, kini - lalu));
    lalu = kini;
    nilai += ((selesai ? 1 : .9) - nilai) * (1 - Math.exp(-dt / (selesai ? 90 : 700)));
    if (selesai && nilai > .995) {
      nilai = 1; gambar();
      overlay.classList.add('is-hiding');
      lepas = setTimeout(() => { root.classList.remove('is-loading'); bar.classList.remove('is-active'); }, 350);
      return;
    }
    gambar();
    frame = requestAnimationFrame(jalan);
  }

  function start() {
    cancelAnimationFrame(frame);
    clearTimeout(tunda);
    clearTimeout(lepas);
    nilai = 0; selesai = false; gambar();
    bar.classList.add('is-active');
    overlay.classList.remove('is-hiding');
    root.classList.add('is-loading');
    mulai = lalu = performance.now();
    frame = requestAnimationFrame(jalan);
  }

  function done() {
    clearTimeout(tunda);
    tunda = setTimeout(() => { selesai = true; }, Math.max(0, 500 - (performance.now() - mulai)));
  }

  window.preloader = { start, done };
  clearTimeout(window.pengaman);
  start();
  if (document.readyState === 'complete') done();
  else addEventListener('load', done, { once: true });
  setTimeout(() => { if (!selesai) done(); }, 6000);   // pengaman bila ada aset macet

  addEventListener('pageshow', e => { if (e.persisted) done(); });
})();
