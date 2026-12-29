import ast
import os
import subprocess
import tempfile
import install
import counts
from pathlib import Path

repo = install.HERE.parents[1]
base = repo / 'installer/payload/pc_game_archive_v0.20.0/components/pcga-manual-review'
ns = {"__name__":"install"}
src = counts.service(base.read_text("utf8"))
assert counts.service(src) == src
exec(compile(src, "review", "exec"), ns)
fixture = Path(os.environ.get('PCGA_PORTAL_FIXTURE', repo.parent / 'pcga-tv-filters-server-0.22.16.py'))
portal = install.portal(fixture.read_text('utf-8-sig'))
exec(portal[portal.index("def review_queue_counts"):portal.index("def build_status()")], ns)
doc = ast.literal_eval(next(n.value for n in ast.parse(portal).body if isinstance(n,ast.Assign) and getattr(n.targets[0],'id','')=='INDEX_HTML'))
strip = next(line for line in doc.splitlines() if line.startswith("function renderSystemStrip("))
assert "latestStatus.queues?.review_items" in doc
with tempfile.TemporaryDirectory(dir=install.HERE) as d:
    root = Path(d)
    queues = dict(ns['queue_roots'](root))
    for i in range(5):
        (queues['quarantine']/str(i)).mkdir(parents=True)
    def api(path):
        assert path == '/api/items?summary=1'
        items = ns['scan_items'](root)
        return 200, dict(ok=True,count=len(items),sources={k:sum(x.source==k for x in items) for k in queues})
    ns['review_api']=api
    assert ns['review_queue_counts']()['review_items']==0
    for i,folder in enumerate(queues.values(),1):
        (folder/'sample.mkv').write_bytes(b'video')
        assert ns['review_queue_counts']()['review_items']==i
    ns['review_api']=lambda path:(503,{'ok':False})
    assert ns['review_queue_counts']()['review_items'] is None
js = strip + """
const els={},document={getElementById:id=>els[id]??={classList:{toggle(){}}}};
for(const [review_items,label] of [[0,'Review clear'],[1,'1 review item'],[3,'3 review items'],[null,'Review unavailable']]){
 renderSystemStrip({queues:{review_items,manual_unidentified_items:5}});
 if(!els['system-strip-meta'].textContent.includes(label))throw Error(label);
}
"""
subprocess.run(['node'],input=js.encode(),check=True)
print("Queue and status strip tests passed")
