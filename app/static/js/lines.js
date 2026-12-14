/* Editor de líneas con totales en vivo (presupuestos). */
(function () {
  const me = document.currentScript;
  const form = document.getElementById('invoiceForm');
  const tbody = document.querySelector('#linesTable tbody');
  if (!form || !tbody) return;
  const eur = n => (window.fmtEur ? window.fmtEur(n) : n.toFixed(2).replace('.', ',') + ' €');
  const parse = v => { v = (v || '').toString().trim().replace('€', '').replace(/\s/g, '');
    if (v.includes(',') && v.includes('.')) v = v.replace(/\./g, '').replace(',', '.'); else v = v.replace(',', '.');
    const n = parseFloat(v); return isNaN(n) ? 0 : n; };
  const r2 = n => Math.round((n + Number.EPSILON) * 100) / 100;
  const noVat = ['intracomunitaria', 'exportacion', 'exenta', 'no_sujeta'];
  function recalc() {
    const kind = document.getElementById('operationKind').value;
    let base = 0, re = 0; const vat = {};
    tbody.querySelectorAll('tr').forEach(tr => {
      const q = parse(tr.querySelector('[name=line_qty]').value), p = parse(tr.querySelector('[name=line_price]').value);
      const d = parse(tr.querySelector('[name=line_discount]').value);
      const rate = noVat.includes(kind) ? 0 : parse(tr.querySelector('[name=line_vat]').value);
      const sr = noVat.includes(kind) ? 0 : parse(tr.querySelector('[name=line_surcharge]').value);
      const lb = r2(q * p * (100 - d) / 100);
      tr.querySelector('.line-total').textContent = eur(lb);
      base += lb; vat[rate] = (vat[rate] || 0) + r2(lb * rate / 100); re += r2(lb * sr / 100);
    });
    const irpf = r2(base * parse(document.getElementById('irpfRate').value) / 100);
    let vatTotal = 0; const rows = document.getElementById('tVatRows'); rows.innerHTML = '';
    Object.keys(vat).sort((a, b) => b - a).forEach(k => { vatTotal += vat[k];
      rows.insertAdjacentHTML('beforeend', `<div class="row-t"><span>IVA ${k} %</span><span class="num">${eur(vat[k])}</span></div>`); });
    document.getElementById('tBase').textContent = eur(base);
    document.getElementById('tRe').textContent = eur(re);
    document.getElementById('tReRow').style.display = re ? '' : 'none';
    document.getElementById('tIrpf').textContent = '-' + eur(irpf);
    document.getElementById('tTotal').textContent = eur(base + vatTotal + re - irpf);
  }
  document.getElementById('addLine').addEventListener('click', () => {
    const tpl = tbody.querySelector('tr').cloneNode(true);
    tpl.querySelectorAll('input').forEach(i => i.value = i.name === 'line_qty' ? '1' : (i.name === 'line_desc' ? '' : '0'));
    tpl.querySelector('select').value = '21';
    tbody.appendChild(tpl); recalc();
    tpl.querySelector('[name=line_desc]').focus();
  });
  tbody.addEventListener('click', e => {
    const btn = e.target.closest('.remove-line'); if (!btn) return;
    if (tbody.querySelectorAll('tr').length > 1) { btn.closest('tr').remove(); recalc(); }
  });
  form.addEventListener('input', recalc);
  form.addEventListener('change', recalc);
  const reToggle = document.getElementById('toggleRE');
  const showRE = () => document.querySelectorAll('.re-col').forEach(el => el.style.display = reToggle.checked ? '' : 'none');
  reToggle.checked = me.dataset.hasRe === '1'; reToggle.addEventListener('change', showRE); showRE();
  document.getElementById('contactSelect').addEventListener('change', e => {
    const c = e.target.selectedOptions[0]?.dataset.country;
    if (c && c !== 'ES') document.getElementById('operationKind').value = 'intracomunitaria';
    recalc();
  });
  recalc();
  const qc = document.getElementById('quickContactForm');
  if (qc) qc.addEventListener('submit', async e => {
    e.preventDefault();
    const fd = new FormData(qc);
    const res = await fetch(me.dataset.quickUrl, { method: 'POST', body: fd, headers: { 'X-CSRFToken': me.dataset.csrf } });
    const data = await res.json();
    if (!data.ok) { document.getElementById('qcErrors').textContent = data.errors.join(' '); return; }
    const sel = document.getElementById('contactSelect');
    const opt = new Option(data.name + (data.nif ? ' · ' + data.nif : ''), data.id, true, true);
    opt.dataset.country = fd.get('country');
    sel.add(opt); sel.dispatchEvent(new Event('change'));
    bootstrap.Modal.getInstance(document.getElementById('quickContact')).hide();
    qc.reset();
  });
})();
