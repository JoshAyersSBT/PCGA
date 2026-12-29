function reviewRoutingPlan(x) {
  const plan = x.episode_plan || {};
  const mapped = plan.mode === 'discdb';
  const tracks = new Map((x.optical_titles || []).map(t => [t.key,t]));
  const hints = x.file_hints || (x.files || []).map(file => ({file}));
  const rows = plan.rows || [];
  const entries = new Map(hints.map(h => [h.file,h]));
  for (const key of tracks.keys()) if (!entries.has(key)) entries.set(key,{file:key});
  const lookup = new Map(rows.map((r,i) => [r.file,{...r,i}]));
  const counts = new Map();
  const output = [...entries.values()].map((h,i) => {
    const key = h.file, t = tracks.get(key);
    const ep = lookup.get(key) || (!mapped && lookup.get(key.split('/').pop()));
    const role = ep && mapped ? 'Episode' : h.label || 'Check manually';
    counts.set(role,(counts.get(role)||0)+1);
    const target = ep && plan.mode === 'sequential'
      ? `<span class="review-episode-target" data-review-offset="${Number(ep.offset)}">Sequential</span> (proposed)`
      : ep?.target ? esc(ep.target) : role === 'Play-all' ? 'Original rip only' :
        mapped && role === 'Extra' ? 'Series extras' : '';
    const facts = [t?.duration_seconds ? fmt(t.duration_seconds) : '',t?.size_bytes ? fmtBytes(t.size_bytes) : '',
      t?.source_file, t?.chapters ? t.chapters+' chapters' : '',h.reason].filter(Boolean).map(esc).join(' · ');
    const id = esc(key);
    const tools = t ? `<details><summary class="tv-focus">Preview</summary><video controls preload="none" src="/api/review/preview?item=${encodeURIComponent(x.id)}&track=${encodeURIComponent(key)}&mode=clip"></video></details>
      <div data-review-for="movie" class="disc-tools"><label>Movie role <select class="tv-focus" data-review-optical-role="${id}">${reviewRoleOptions(t.role,x.optical_role_labels)}</select></label>
      <label><input class="tv-focus" type="checkbox" data-review-segment="${id}"> Assemble</label>
      <label>Order <input class="tv-focus" type="number" min="1" max="64" value="${i+1}" data-review-segment-order="${id}"></label></div>` : '';
    return {order:ep ? ep.i : rows.length + (role==='Play-all'?1:0),html:
      `<li><div><strong>${esc(role)}</strong> ${target}</div><div>${id}<small>${facts}</small></div><div>${tools}</div></li>`};
  });
  const summary = [...counts].map(([role,n]) => esc(role)+' · '+n).join(' &nbsp; / &nbsp; ');
  const note = mapped ? 'Disc map determines episode numbers. Originals are retained.' :
    plan.mode === 'sequential' ? 'Proposed numbering includes every video. Check extras before routing.' :
    plan.mode === 'mixed' ? 'Some videos need episode numbers.' : 'File types are suggestions.';
  return `<div class="settings-note">${summary}<br>${note}</div>
    <ul class="disc-routing">${output.sort((a,b)=>a.order-b.order).map(v=>v.html).join('')}</ul>
    ${tracks.size ? '<div data-review-for="movie" class="review-actions"><button class="review-action tv-focus" data-review-assemble type="button">Assemble selected segments for review</button><span id="review-segment-job-status" role="status"></span></div>' : ''}`;
}
