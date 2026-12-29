import ast
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import parse_qs, quote, urlencode, urlsplit
import json

import patch


def backend(portal):
    fn, = [n for n in ast.parse(portal).body if isinstance(n, ast.FunctionDef) and n.name == "jellyfin_episode_segments"]
    item_id = "c" * 32
    runtime = 9_000_000_000
    rows = [
        {"ItemId": item_id, "Type": "Intro", "StartTicks": 10_000_000, "EndTicks": 100_000_000},
        {"ItemId": item_id, "Type": "Outro", "StartTicks": 8_000_000_000, "EndTicks": runtime},
    ]

    def request(url, timeout):
        parsed = urlsplit(url)
        assert parsed.path == f"/MediaSegments/{item_id}"
        assert parse_qs(parsed.query)["includeSegmentTypes"] == ["Intro", "Outro"]
        assert timeout <= 2
        return 200, {}, json.dumps({"Items": rows}).encode()

    env = dict(json=json, quote=quote, urlencode=urlencode, valid_jellyfin_id=lambda ident: ident == item_id,
               jellyfin_request=request)
    exec(compile(ast.Module([fn], []), "episode-segments.py", "exec"), env)
    segments = env["jellyfin_episode_segments"]
    assert [s["type"] for s in segments(item_id, runtime)] == ["intro", "outro"]
    rows.append(dict(rows[0], StartTicks=20_000_000, EndTicks=35_000_000))
    assert [s["type"] for s in segments(item_id, runtime)] == ["outro"]
    rows[:] = [dict(rows[0], StartTicks=True), dict(rows[1], EndTicks=runtime+1), dict(rows[0], ItemId="d"*32)]
    assert segments(item_id, runtime) == []

    def offline(*args, **kwargs):
        raise TimeoutError

    env["jellyfin_request"] = offline
    assert segments(item_id, runtime) == []


def client(html):
    scripts = [s for s in re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
               if "currentVideoSkipSegment" in s or "function finishVideoIntentionally" in s]
    for script in scripts:
        subprocess.run(["node", "--check"], input=script.encode(), check=True)
    stub = """
const assert = require('node:assert/strict');
const button={hidden:true, textContent:'', addEventListener(_, callback){this.click=callback;}};
const document={getElementById(){return button;}, activeElement:null};
const videoPlayerPanel={focus(){document.activeElement=this;}};
const videoPlayer={readyState:1,ended:false,seeking:false};
let videoPortalPlayer={active:true, segments:[
  {type:'intro',start_ticks:1e7,end_ticks:9e7},
  {type:'outro',start_ticks:60e7,end_ticks:65e7},
  {type:'outro',start_ticks:68e7,end_ticks:70e7}
]};
let videoReconfigureBusy=false, position=0, result;
const videoRuntimeSeconds=()=>70, videoAbsoluteSeconds=()=>position;
const seekVideoTo=t=>{result=t;};
const finishVideoIntentionally=skip=>{result=skip ? 'complete' : 'ended';};
"""
    checks = """
renderVideoSkipSegment();
assert.equal(button.hidden,true);
position=1;
renderVideoSkipSegment();
assert.equal(button.hidden,false);
assert.equal(button.textContent,'Skip intro');
button.click();
assert.equal(result,9);
position=9;
document.activeElement=button;
renderVideoSkipSegment();
assert.equal(button.hidden,true);
assert.equal(document.activeElement,videoPlayerPanel);
position=61;
renderVideoSkipSegment();
assert.equal(button.textContent,'Skip credits');
button.click();
assert.equal(result,65);
position=69;
button.click();
assert.equal(result,'complete');
videoPortalPlayer.completed=true;
renderVideoSkipSegment();
assert.equal(button.hidden,true);
"""
    subprocess.run(["node", "-"], input=(stub + patch.component("video-segments.js") + checks).encode(), check=True)


if __name__ == "__main__":
    source = Path(sys.argv[1]).read_text(encoding="utf-8-sig")
    portal = patch.portal(source)
    assert patch.portal(portal) == portal
    node, = [n for n in ast.parse(portal).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "INDEX_HTML"]
    backend(portal)
    client(ast.literal_eval(node.value))
    print("Validated episode segments, no-marker playback, skip seeking, post-credit scenes and final-credit completion.")
