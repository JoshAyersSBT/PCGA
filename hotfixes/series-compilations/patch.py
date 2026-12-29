import ast


def change(source, old, new):
    if source.count(old)!=1:
        raise ValueError('Incompatible PCGA source near '+old[:65])
    return source.replace(old,new,1)


def classifier(source):
    # This appliance's normal classifier owns the publication lock for
    # the entire queue pass. Share it with the series publisher.
    owns_lock="with open('/run/pcga-classifier.lock','a',encoding='utf-8') as lock:" in source and 'fcntl.flock(lock,fcntl.LOCK_EX)' in source
    if 'pcga_compilation import consider' in source:
        patched=source
    else:
        patched=change(source,'        fp=optical_fingerprint(src)\n','''        from pcga_compilation import consider
        try:
            compilation = consider(globals(),root,src,args.no_move)
        except Exception as exc:
            log(f"Compilation review deferred for {src.name}: {type(exc).__name__}")
            compilation = False
        if compilation is not None:
            inspected += 1
            if compilation:
                moved += 1
            else:
                review += 1
            continue
        fp=optical_fingerprint(src)
''')
    if owns_lock and 'classifier_lock_held=True' not in patched:
        patched=change(patched,'consider(globals(),root,src,args.no_move)',
                       'consider(globals(),root,src,args.no_move,classifier_lock_held=True)')
    return patched


def publisher(source):
    if 'classifier_lock_held=False' in source:
        return source
    source=change(source,'def finish(root, item, plan, source_state, archive, ready, classifier):',
                  'def finish(root, item, plan, source_state, archive, ready, classifier, *, classifier_lock_held=False):\n    from contextlib import nullcontext')
    return change(source,'    with open("/run/pcga-classifier.lock", "a", encoding="utf-8") as lock:\n        fcntl.flock(lock, fcntl.LOCK_EX)',
                  '    with (nullcontext() if classifier_lock_held else open("/run/pcga-classifier.lock", "a", encoding="utf-8")) as lock:\n        if lock is not None:\n            fcntl.flock(lock, fcntl.LOCK_EX)')


def service(text):
    if 'def compilation_status(' in text:
        return text
    text=change(text, "    assignment_note=''\n", """    assignment_note=''
    data['review_choice']=kind
    data.pop('compilation',None)
    if kind=='movie':
        for key in ('series','review_tv_selection','season','episode','episode_title','episode_assignment','episode_assignment_count'):
            data.pop(key,None)
""")
    text=change(text,"    evidence=[str(x) for x in (data.get('evidence') or [])]","""    if kind=='tv' and mapped is None and len(videos)==1 and source.is_dir() and not optical_media_manifest(source) and not parse_episode_identity(videos[0].name):
        from pcga_compilation import probe
        try:
            seconds,chapters,_=probe(videos[0])
        except Exception:
            seconds,chapters=0,[]
        if seconds>=3600 or len(chapters)>1 or not seconds:
            data['compilation']={'duration':seconds,'chapters':len(chapters),'reason':'Checking the series and episode markers on the next classifier pass.'}
            data['episode_assignment']='boundaries-required'
            data['episode']=None
            data.pop('episode_assignment_count',None)
            assignment_note=' Queued for episode boundary verification. The original will be preserved.'
    evidence=[str(x) for x in (data.get('evidence') or [])]""")
    text=change(text,'def review_item_payload(item: ReviewItem)',"""def compilation_status(source):
    return classification_manifest(source).get('compilation') or {}


def review_item_payload(item: ReviewItem)""")
    text=change(text,'    optical = optical_review_title_rows(item)\n    return {',"""    optical = optical_review_title_rows(item)
    report = compilation_status(item.path)
    hints = review_file_hints(item, optical, episode_plan)
    if report and len(videos)==1:
        episode_plan = {'mode':'compilation','rows':[]}
        for hint in hints:
            if Path(hint['file']).name==videos[0].name:
                hint.update(label='Combined video',reason=report['reason'])
    return {
        'compilation':report,""")
    text=change(text,'"file_hints": review_file_hints(item, optical, episode_plan)', '"file_hints": hints')
    text=change(text,'    files = ensure_source_valid(root, source)\n    original = str(source)',"""    files = ensure_source_valid(root, source)
    if kind.strip().lower()=='tv' and compilation_status(source):
        raise ValueError('Episode boundaries are unverified. Routing the entire recording as one episode is blocked.')
    original = str(source)""")
    return text


def ui(html):
    if 'function compilationSummary(' in html:
        return html
    html=change(html,"x.media_kind === 'movie' ? 'movie' : 'all'", "x.media_kind === 'movie' && x.provider_id && !x.year ? 'movie' : 'all'")
    html=change(html,"String(x.year) === String(row.year) ? 5 : -4","String(x.year) === String(row.year) ? 16 : -14")
    html=change(html,"function reviewRoutingPlan(x) {","""function compilationSummary(x) {
  const r=x.compilation;
  if(!r?.reason)return '';
  return '<div class="settings-note" role="status"><strong>Episode verification</strong> · '+
    [r.duration?fmt(Number(r.duration)):'',r.episodes?Number(r.episodes)+' episodes listed':'',Number(r.chapters||0)+' chapters'].filter(Boolean).join(' · ')+
    '<p>'+esc(r.reason)+'</p>Original retained. Reapplying series metadata requests a new check.</div>';
}
function reviewRoutingPlan(x) {""")
    html=change(html,"const fixed=x.episode_plan?.mode==='discdb',kind=", "const fixed=['discdb','compilation'].includes(x.episode_plan?.mode),kind=")
    html=change(html,'<h3>Routing plan</h3>${reviewRoutingPlan(x)}','<h3>Routing plan</h3>${compilationSummary(x)}${reviewRoutingPlan(x)}')
    html=change(html,"function syncReviewFields(){const kind=document.getElementById('review-kind')?.value||'home';",
        """function syncReviewFields(){const kind=document.getElementById('review-kind')?.value||'home';
const route=document.querySelector('#review-route-form button[type=submit]');
if(route){const blocked=kind==='tv'&&reviewItems.find(x=>x.id===reviewSelectedId)?.compilation?.reason;
route.disabled=!!blocked;route.textContent=blocked?'Awaiting episode verification':'Route item';}""")
    return html


def portal(source):
    node,=[n for n in ast.parse(source).body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id','')=='INDEX_HTML']
    original=ast.literal_eval(node.value)
    result=ui(original)
    if result==original:return source
    lines=source.splitlines(keepends=True)
    lines[node.lineno-1:node.end_lineno]=[f'INDEX_HTML = {result!r}\n']
    return ''.join(lines)
