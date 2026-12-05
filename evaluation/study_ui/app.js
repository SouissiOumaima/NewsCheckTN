(function () {
  'use strict';
  const LABELS = ['VRAI', 'FAUX', 'TROMPEUR', 'PREUVES_INSUFFISANTES'];
  const FIELDS = ['participant_id','case_id','order','condition','seconds','prediction','status','comment'];
  function validatePayload(p) {
    if (!p || Object.keys(p).sort().join(',') !== 'cases,participant_id,schema_version' || p.schema_version !== 1 || !/^[A-Za-z][A-Za-z0-9_-]{0,39}$/.test(p.participant_id) || !Array.isArray(p.cases) || !p.cases.length) throw Error('Fiche personnelle invalide.');
    const seen = new Set();
    p.cases.forEach((r, i) => {
      if (Object.keys(r).sort().join(',') !== 'case_id,condition,order,participant_id,text' || r.participant_id !== p.participant_id || r.order !== i+1 || !['manual','assisted'].includes(r.condition) || typeof r.case_id !== 'string' || !r.case_id || typeof r.text !== 'string' || !r.text.trim() || seen.has(r.case_id)) throw Error('Cas, ordre ou colonnes de fiche invalides.');
      seen.add(r.case_id);
    });
    return p;
  }
  function observation(row, seconds, prediction, status, comment) {
    if (!Number.isFinite(seconds) || seconds <= 0 || !['completed','not_completed'].includes(status) || (status === 'completed' ? !LABELS.includes(prediction) : prediction !== '')) throw Error('Réponse ou durée invalide.');
    return {participant_id:row.participant_id,case_id:row.case_id,order:row.order,condition:row.condition,seconds:Math.max(seconds,0.001).toFixed(3),prediction,status,comment};
  }
  function csv(rows) {
    const quote = x => {const text=String(x ?? ''); return '"' + (/^[=+\-@\t\r]/.test(text) ? "'"+text : text).replace(/"/g, '""') + '"';};
    return '\ufeff' + [FIELDS.map(quote).join(','), ...rows.map(r => FIELDS.map(k => quote(r[k])).join(','))].join('\r\n');
  }
  const api = {validatePayload,observation,csv};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof document === 'undefined') return;
  const $ = id => document.getElementById(id);
  let payload = null, answers = [], start = null;
  function error(e) { $('error').textContent = e.message || String(e); }
  function download(name, data, type) {
    const url = URL.createObjectURL(new Blob([data], {type}));
    const a = document.createElement('a'); a.href=url; a.download=name; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function render() {
    const ready = payload && $('consent').checked;
    const row = payload && payload.cases[answers.length];
    $('task').hidden = !ready || !row; $('done').hidden = !ready || !!row;
    $('export').disabled = !answers.length; $('backup').disabled = !payload || start !== null;
    $('load').disabled = start !== null;
    $('consent').disabled = start !== null;
    if (!row) return;
    $('progress').textContent = `${payload.participant_id} · cas ${answers.length+1}/${payload.cases.length}`;
    $('condition').textContent = row.condition === 'manual' ? 'Sans NewsCheck' : 'Avec NewsCheck';
    $('claim').textContent = start === null ? 'Le texte apparaîtra au démarrage.' : row.text;
    $('start').hidden = start !== null; $('answer').hidden = start === null;
    $('open').hidden = row.condition !== 'assisted';
  }
  $('load').addEventListener('change', async event => {
    if (payload && answers.length && !confirm('Remplacer la session chargée ? Exportez d’abord vos réponses.')) return;
    try {
      const raw = JSON.parse(await event.target.files[0].text());
      const next = validatePayload(raw.payload || raw);
      const restored = raw.payload ? raw.answers : [];
      if (!Array.isArray(restored) || restored.length > next.cases.length) throw Error('Sauvegarde invalide.');
      restored.forEach((r, i) => {
        const expected = observation(next.cases[i], Number(r.seconds), r.prediction, r.status, r.comment || '');
        if (FIELDS.some(k => String(expected[k]) !== String(r[k]))) throw Error('Sauvegarde désalignée.');
      });
      payload=next; answers=restored; start=null;
      $('notice').textContent=`Fiche chargée : ${next.participant_id}. ${restored.length} cas déjà enregistrés.`;
      $('error').textContent=''; render();
    } catch(e) { error(e); }
  });
  $('consent').addEventListener('change', render);
  $('start').addEventListener('click', () => {
    if (!payload || !$('consent').checked || start !== null) return;
    start=performance.now(); $('prediction').value=''; $('comment').value=''; $('clock').textContent='00:00'; $('over').hidden=true; render();
  });
  function finish(status) {
    if (start === null) return;
    try {
      if (status === 'not_completed' && !confirm('Enregistrer ce cas comme non terminé, sans verdict ?')) return;
      const seconds=(performance.now()-start)/1000;
      answers.push(observation(payload.cases[answers.length],seconds,status === 'completed' ? $('prediction').value : '',status,$('comment').value));
      start=null; $('error').textContent=''; $('clock').textContent='00:00'; $('over').hidden=true; render();
    } catch(e) {error(e);}
  }
  $('finish').addEventListener('click', () => finish('completed'));
  $('unfinished').addEventListener('click', () => finish('not_completed'));
  $('copy').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(payload.cases[answers.length].text); }
    catch (_) { $('notice').textContent='Copie automatique indisponible : sélectionnez et copiez le texte manuellement.'; }
  });
  $('export').addEventListener('click', () => download(`${payload.participant_id}_${answers.length===payload.cases.length?'complet':'partiel'}.csv`,csv(answers),'text/csv;charset=utf-8'));
  $('backup').addEventListener('click', () => download(`${payload.participant_id}_sauvegarde.json`,JSON.stringify({payload,answers},null,2),'application/json'));
  setInterval(() => {
    if (start === null) return;
    const seconds=Math.floor((performance.now()-start)/1000);
    $('clock').textContent=`${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`;
    $('over').hidden=seconds<240;
  }, 250);
  window.addEventListener('beforeunload', e => { if(start!==null || answers.length) {e.preventDefault();e.returnValue='';} });
})();
