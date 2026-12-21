/* Editor de líneas con totales en vivo (presupuestos): IVA, IGIC o IPSI, y ventanilla única (IVA del país). */
(function () {
  const me = document.currentScript;
  const form = document.getElementById('invoiceForm');
  const tbody = document.querySelector('#linesTable tbody');
  if (!form || !tbody) return;
  const TAX = JSON.parse(document.getElementById('taxInfo')?.textContent || '{}');
  const EU_RATES_ALL = ['0','3','4','5','5.5','6','7','8','9','9.5','10','11','12','13','13.5','14','15','17','18','19','20','21','22','23','24','25','25.5','27'];
  const eur = n => (window.fmtEur ? window.fmtEur(n) : n.toFixed(2).replace('.', ',') + ' €');
  const parse = v => { v = (v || '').toString().trim().replace('€', '').replace(/\s/g, '');
    if (v.includes(',') && v.includes('.')) v = v.replace(/\./g, '').replace(',', '.'); else v = v.replace(',', '.');
    const n = parseFloat(v); return isNaN(n) ? 0 : n; };
  const r2 = n => Math.round((n + Number.EPSILON) * 100) / 100;
  const noVat = ['intracomunitaria', 'exportacion', 'exenta', 'no_sujeta', 'isp'];
  const $ = id => document.getElementById(id);
  const kindSel = $('operationKind'), taxSel = $('taxKind'), ossSel = $('ossCountry'), contactSel = $('contactSelect');
  const curTax = () => (taxSel && taxSel.value) || TAX.home || 'IVA';
  const gr = c => (c === 'EL' ? 'GR' : c);
  const contactCountry = () => contactSel?.selectedOptions[0]?.dataset.country || 'ES';
  const ossCountry = () => gr((ossSel && ossSel.value) || contactCountry());
  const isOss = () => kindSel.value === 'oss';

  function rateList() {
    if (isOss()) { const std = TAX.eu?.[ossCountry()];
      return { list: std ? [std].concat(EU_RATES_ALL.filter(r => r !== std)) : EU_RATES_ALL, def: std || '21' }; }
    return { list: TAX.rates?.[curTax()] || ['21', '10', '4', '0'], def: TAX.defaults?.[curTax()] || '21' };
  }
  function fillRates(sel, keep) {
    const { list, def } = rateList(); const prev = keep ? sel.value : def;
    sel.innerHTML = list.map(r => `<option value="${r}">${r.replace('.', ',')} %</option>`).join('');
    sel.value = list.includes(prev) ? prev : def;
  }
  function refreshTax(keep) {
    const head = $('vatHead'); if (head) head.textContent = isOss() ? 'IVA' : curTax();
    document.querySelectorAll('.vat-select').forEach(sel => fillRates(sel, keep));
    const labels = TAX.kind_labels?.[curTax()];
    if (labels) { const current = kindSel.value;
      kindSel.innerHTML = Object.entries(labels).map(([k, l]) => `<option value="${k}">${l}</option>`).join('');
      kindSel.value = labels[current] ? current : 'nacional'; }
    document.querySelectorAll('.oss-only').forEach(el => el.style.display = isOss() ? '' : 'none');
    document.querySelectorAll('.re-only-iva').forEach(el => el.style.display = curTax() === 'IVA' && !isOss() ? '' : 'none');
  }
  function recalc() {
    const kind = kindSel.value; let base = 0, re = 0; const vat = {};
    const std = isOss() ? TAX.eu?.[ossCountry()] : null;
    const odd = isOss() && [...document.querySelectorAll('.vat-select')].some(s => std && s.value !== std);
    if ($('ossReduced')) $('ossReduced').style.display = odd ? '' : 'none';
    tbody.querySelectorAll('tr').forEach(tr => {
      const q = parse(tr.querySelector('[name=line_qty]').value), p = parse(tr.querySelector('[name=line_price]').value);
      const d = parse(tr.querySelector('[name=line_discount]').value);
      const rate = noVat.includes(kind) ? 0 : parse(tr.querySelector('[name=line_vat]').value);
      const sr = noVat.includes(kind) ? 0 : parse(tr.querySelector('[name=line_surcharge]').value);
      const lb = r2(q * p * (100 - d) / 100);
      tr.querySelector('.line-total').textContent = eur(lb);
      base += lb; vat[rate] = (vat[rate] || 0) + r2(lb * rate / 100); re += r2(lb * sr / 100);
    });
    const irpf = r2(base * parse($('irpfRate').value) / 100);
    const label = isOss() ? 'IVA ' + (TAX.eu_names?.[ossCountry()] || '') : curTax();
    let vatTotal = 0; const rows = $('tVatRows'); rows.innerHTML = '';
    Object.keys(vat).sort((a, b) => b - a).forEach(k => { vatTotal += vat[k];
      rows.insertAdjacentHTML('beforeend', `<div class="row-t"><span>${label} ${String(k).replace('.', ',')} %</span><span class="num">${eur(vat[k])}</span></div>`); });
    $('tBase').textContent = eur(base);
    $('tRe').textContent = eur(re);
    $('tReRow').style.display = re ? '' : 'none';
    $('tIrpf').textContent = '-' + eur(irpf);
    $('tTotal').textContent = eur(base + vatTotal + re - irpf);
  }
  $('addLine').addEventListener('click', () => {
    const tpl = tbody.querySelector('tr').cloneNode(true);
    tpl.querySelectorAll('input').forEach(i => i.value = i.name === 'line_qty' ? '1' : (i.name === 'line_desc' ? '' : '0'));
    fillRates(tpl.querySelector('select'), false);
    tbody.appendChild(tpl); recalc();
    tpl.querySelector('[name=line_desc]').focus();
  });
  tbody.addEventListener('click', e => {
    const btn = e.target.closest('.remove-line'); if (!btn) return;
    if (tbody.querySelectorAll('tr').length > 1) { btn.closest('tr').remove(); recalc(); }
  });
  form.addEventListener('input', recalc);
  form.addEventListener('change', recalc);
  const reToggle = $('toggleRE');
  const showRE = () => document.querySelectorAll('.re-col').forEach(el => el.style.display = reToggle.checked ? '' : 'none');
  reToggle.checked = me.dataset.hasRe === '1'; reToggle.addEventListener('change', showRE); showRE();
  // Tipo de operación sugerido según el cliente: empresa de la UE → intracomunitaria; particular de la UE →
  // ventanilla única si estás dado de alta; fuera de la UE (o con IGIC/IPSI) → exportación.
  contactSel.addEventListener('change', e => {
    const before = kindSel.value;
    const o = e.target.selectedOptions[0], c = gr(o?.dataset.country || '');
    if (c && c !== 'ES') {
      if (curTax() !== 'IVA' || !TAX.eu?.[c]) kindSel.value = 'exportacion';
      else if (o.dataset.euOperator === '1') kindSel.value = 'intracomunitaria';
      else if (TAX.oss_registered && (TAX.oss_categories || []).includes(form.querySelector('[name=category]')?.value)) kindSel.value = 'oss';
    }
    const changed = kindSel.value !== before;
    refreshTax(!changed);
    if (changed && kindSel.value === 'oss') document.getElementById('irpfRate').value = '0';
    recalc();
  });
  if (taxSel && taxSel.tagName === 'SELECT') taxSel.addEventListener('change', () => { refreshTax(false); recalc(); });
  kindSel.addEventListener('change', () => { refreshTax(false); if (isOss()) $('irpfRate').value = '0'; recalc(); });
  if (ossSel) ossSel.addEventListener('change', () => { refreshTax(false); recalc(); });
  refreshTax(true);
  recalc();
  const qc = $('quickContactForm');
  if (qc) qc.addEventListener('submit', async e => {
    e.preventDefault();
    const fd = new FormData(qc);
    if (window.holderId) fd.set('_titular', window.holderId);
    const res = await fetch(me.dataset.quickUrl, { method: 'POST', body: fd, headers: { 'X-CSRFToken': me.dataset.csrf } });
    const data = await res.json();
    if (!data.ok) { $('qcErrors').textContent = data.errors.join(' '); return; }
    const opt = new Option(data.name + (data.nif ? ' · ' + data.nif : ''), data.id, true, true);
    opt.dataset.country = data.country || fd.get('country');
    opt.dataset.euOperator = data.is_eu_operator ? '1' : '0';
    contactSel.add(opt); contactSel.dispatchEvent(new Event('change'));
    bootstrap.Modal.getInstance($('quickContact')).hide();
    qc.reset();
  });
})();
