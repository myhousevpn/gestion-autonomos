/* Asientos: líneas dinámicas, sumas del Debe y del Haber, nombre de la cuenta y plantillas. */
(function () {
  const names = {};
  document.querySelectorAll('#accList option').forEach(o => { names[o.value] = o.textContent.replace(/^\d+ · /, ''); });
  function nameOf(code) {
    if (names[code]) return names[code];
    for (let n = code.length - 1; n >= 3; n--) { if (names[code.slice(0, n)]) return names[code.slice(0, n)] + ' (subcuenta)'; }
    return code.length >= 3 ? 'Cuenta no encontrada' : '';
  }
  const parse = v => { v = (v || '').trim(); if (!v) return 0; if (/,/.test(v)) v = v.replace(/\./g, '').replace(',', '.'); const n = parseFloat(v); return isNaN(n) ? 0 : n; };
  const fmt = n => n.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const table = document.getElementById('linesTable');
  function renumber() { table.querySelectorAll('tbody tr').forEach((tr, i) => { tr.querySelector('.nd').value = i; }); }
  function refresh() {
    if (!table) return;
    let d = 0, c = 0;
    table.querySelectorAll('tbody tr').forEach(tr => {
      d += parse(tr.querySelector('.debit').value); c += parse(tr.querySelector('.credit').value);
      const code = tr.querySelector('.acc-input').value.replace(/\D/g, '');
      tr.querySelector('.acc-name').textContent = nameOf(code);
    });
    document.getElementById('sumD').textContent = fmt(d);
    document.getElementById('sumC').textContent = fmt(c);
    const st = document.getElementById('balanceState');
    const diff = Math.round((d - c) * 100) / 100;
    st.innerHTML = diff === 0 && d > 0 ? '<span class="text-success"><i class="bi bi-check-circle"></i> Cuadra</span>'
      : (d || c ? '<span class="text-danger"><i class="bi bi-exclamation-circle"></i> Faltan ' + fmt(Math.abs(diff)) + ' € en el ' + (diff > 0 ? 'Haber' : 'Debe') + '</span>' : '');
  }
  if (table) {
    table.addEventListener('input', refresh);
    table.addEventListener('click', e => {
      const b = e.target.closest('.del-line');
      if (b && table.querySelectorAll('tbody tr').length > 2) { b.closest('tr').remove(); renumber(); refresh(); }
    });
    document.getElementById('addLine').addEventListener('click', () => {
      const rows = table.querySelectorAll('tbody tr');
      const tr = rows[rows.length - 1].cloneNode(true);
      tr.querySelectorAll('input').forEach(i => { if (i.type === 'checkbox') i.checked = false; else i.value = ''; });
      tr.querySelector('.acc-name').textContent = '';
      table.querySelector('tbody').appendChild(tr);
      // Propone el importe que falta para cuadrar
      let d = 0, c = 0;
      table.querySelectorAll('tbody tr').forEach(r => { d += parse(r.querySelector('.debit').value); c += parse(r.querySelector('.credit').value); });
      const diff = Math.round((d - c) * 100) / 100;
      if (diff > 0) tr.querySelector('.credit').value = fmt(diff); else if (diff < 0) tr.querySelector('.debit').value = fmt(-diff);
      renumber(); refresh(); tr.querySelector('.acc-input').focus();
    });
    refresh();
  }
  document.querySelectorAll('.tpl-open').forEach(btn => btn.addEventListener('click', () => {
    document.getElementById(btn.dataset.target).hidden = false; btn.remove();
    document.getElementById(btn.dataset.target).querySelector('input[inputmode=decimal]').focus();
  }));
})();
