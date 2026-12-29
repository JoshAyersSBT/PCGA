import ast
from pathlib import Path

HERE = Path(__file__).resolve().parent


def change(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError('Unexpected PCGA source near ' + old[:80])
    return text.replace(old, new)


def worker(text):
    if 'def queue_video(' in text:
        return text
    text = change(text,'def resolve(identifier):', (HERE/'video.py').read_text('utf8')+'\n\ndef resolve(identifier):')
    text = change(text, "('id','url','state','phase','created_at','updated_at','detail')",
                  "('id','url','mode','state','phase','created_at','updated_at','detail')",2)
    text = change(text, "    operation=payload.get('operation')", """    operation=payload.get('operation')
    mode=payload.get('mode','mixed')
    if mode not in ('mixed','video'):raise ValueError('Unsupported archive import mode')""")
    text = change(text, "if j['url']==link)", "if j['url']==link and (j.get('mode') or 'mixed')==mode)")
    text = change(text, "'url':link,'state':'queued'", "'url':link,'mode':mode,'state':'queued'")
    text = change(text, "        identifier=payload.get('id');job=load(identifier)", """        jobs=[j for j in jobs if (j.get('mode') or 'mixed')==mode]
        identifier=payload.get('id');job=load(identifier)""")
    text = change(text, "        for entry in data.get('files') or []:", """        video=job.get('mode')=='video'
        entries=data.get('files') or []
        for entry in (video_entries(entries,link) if video else entries):""")
    text = change(text,"if not link['filename'] and (entry.get('source')", "if not video and not link['filename'] and (entry.get('source')")
    text = change(text,"if not sources:raise ValueError('No accessible payload files matched the link')",
                  """if not sources:raise ValueError('No accessible video files found. Choose an Archive.org video item or direct video download.' if job.get('mode')=='video' else 'No accessible payload files matched the link')""")
    text = change(text,"                folder=stage(identifier)/'extracted'/row['id']", """                if job.get('mode')=='video':
                    queue_video(identifier,row,path,digest)
                    continue
                folder=stage(identifier)/'extracted'/row['id']""")
    text = change(text, "        update(identifier,phase='validating',detail='Requesting library indexing for verified console imports')",
                  """        if job.get('mode')=='video':
            discard_tree(stage(identifier),root()/'ingest/archive-imports')
            update(identifier,state='complete',phase='complete',cleaned=True,
                   detail='Video intake complete. The classifier runs automatically. Check Movies & TV or the Review Queue after processing.')
            return
        update(identifier,phase='validating',detail='Requesting library indexing for verified console imports')""")
    return text


def ui(html):
    if 'data-archive-video' in html:
        return html
    button = '<button type="button" class="library-upload tv-focus" data-archive-import-open data-archive-video>Import from Archive.org</button>'
    manager = '<button class="library-manager tv-focus" data-library-manage'
    html = change(html,manager,button+manager)
    picker = '<div class="upload-picker-row"><label class="upload-picker primary'
    html = change(html,picker,'''${['auto','movie','tv'].includes(hint)?'<div class="upload-picker-row">'''+button.replace('library-upload','upload-picker')+'''</div>':''}'''+picker)
    html = change(html," let userSection=false;", " let videoMode=false,userSection=false;")
    html = change(html,"action:'archive-'+operation,...payload", "action:'archive-'+operation,mode:videoMode?'video':'mixed',...payload")
    html = change(html,"if(!button)return;event.preventDefault();opener=button;blocked=", """if(!button)return;event.preventDefault();
 const next=button.hasAttribute('data-archive-video');
 if(videoMode!==next){
   generation++;current='';snapshot=null;renderKey='';section='sources';offset=0;userSection=false;exclusions.clear();drafts.clear();
   $('archive-import-url').value='';$('archive-import-job').innerHTML='';
   $('archive-job-status').hidden=true;$('archive-import-inventory').hidden=true;$('archive-job-actions').innerHTML='';
 }
 videoMode=next;
 $('archive-import-title').textContent=next?'Import video from Archive.org':'Archive.org collections';
 box.querySelector('.library-sub').textContent=next?'Movies & TV · Automatic classification':'Download, sort and verify mixed software collections';
 const help=$('archive-import-form').querySelector('.settings-note');
 if(!help.dataset.original)help.dataset.original=help.textContent;
 help.textContent=next?'Paste an Archive.org item, collection or direct video link. Preview the files, then choose Start import. Uncertain matches go to the Review Queue.':help.dataset.original;
 box.querySelector('.archive-import-notes').hidden=next;
 opener=button;blocked=""")
    html = change(html,"if(!job){$('archive-job-status').hidden=true;", "if(!job){$('archive-job-actions').innerHTML='';$('archive-job-status').hidden=true;")
    html = change(html,"<p>SHA-256 inventory verified. Installation: ${escape(unit.receipt.installation)}. Runtime: ${escape(unit.receipt.runtime_test)}.</p>",
                  """<p>${videoMode?'SHA-256 recorded at classifier handoff. The file may have moved to the library.':'SHA-256 inventory verified. Installation: '+escape(unit.receipt.installation)+'. Runtime: '+escape(unit.receipt.runtime_test)+'.'}</p>""")
    return html


def portal(source):
    node, = [n for n in ast.parse(source).body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id','')=='INDEX_HTML']
    html = ast.literal_eval(node.value)
    updated = ui(html)
    if html == updated:
        return source
    lines = source.splitlines(keepends=True)
    lines[node.lineno-1:node.end_lineno]=[f'INDEX_HTML = {updated!r}\n']
    return ''.join(lines)
