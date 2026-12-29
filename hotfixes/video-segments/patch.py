"""Add Jellyfin episode segment controls to the installed PCGA portal."""
import ast
from pathlib import Path

HERE = Path(__file__).resolve().parent


def component(name):
    return (HERE / name).read_text(encoding="utf-8-sig").strip()


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unsupported PCGA source near {old.splitlines()[0]}")
    return text.replace(old, new, 1)


def player(html):
    modal = '<div id="video-finished" hidden aria-live="polite"></div>'
    html = replace_once(html, modal, modal + """
      <button id="video-skip-segment" class="tv-focus" data-group="videoplayer" type="button" hidden>Skip intro</button>""")
    html = replace_once(html, "function renderVideoControls() {",
                        component("video-segments.js") + "\n\nfunction renderVideoControls() {\n  renderVideoSkipSegment();")
    html = replace_once(html, ".video-overlay[inert]{pointer-events:none}",
                        ".video-overlay[inert]{pointer-events:none}\n" + component("video-segments.css"))
    html = replace_once(html, "      video_stream:data.video_stream || null",
                        "      video_stream:data.video_stream || null,\n"
                        "      segments:Array.isArray(data.segments) ? data.segments : []")
    html = replace_once(html, """    event.preventDefault();
    pcgaSetSelection(videoPlayPause, {focus:true});""",
                        """    if (event.key === 'Enter' && document.activeElement === videoSkipSegment && !videoSkipSegment.hidden) return;
    event.preventDefault();
    pcgaSetSelection(videoSkipSegment.hidden ? videoPlayPause : videoSkipSegment, {focus:true});""")
    html = replace_once(html, "async function finishVideoIntentionally(){",
                        "async function finishVideoIntentionally(skipCredits=false){\n"
                        "  if(!videoPortalPlayer.active || videoPortalPlayer.completed)return;")
    html = replace_once(html, "position_ticks:Math.max(0, Math.round(videoAbsoluteSeconds() * 10000000)),",
                        "position_ticks:Math.max(0, Math.round((videoPortalPlayer.completed ? videoRuntimeSeconds() : videoAbsoluteSeconds()) * 10000000)),")
    html = replace_once(html, """async function reportVideoPortal(event) {
  if (videoPortalPlayer.active && videoPortalPlayer.play_session_id) {""",
                        """async function reportVideoPortal(event) {
  if (videoPortalPlayer.active && videoPortalPlayer.play_session_id &&
      (!videoPortalPlayer.completed || event === 'stopped')) {""")
    html = replace_once(html, """  cancelVideoIdle();await reportVideoPortal('stopped');
  if(videoPortalPlayer===finishedPlayer)finishedPlayer.completed=true;""",
                        """  finishedPlayer.completed=true;
  if(skipCredits)videoPlayer.pause();
  cancelVideoIdle();
  renderVideoSkipSegment();
  await reportVideoPortal('stopped');""")
    return replace_once(html, "!videoPortalPlayer.active||!videoPlayer.ended)return;",
                        "!videoPortalPlayer.active||(!skipCredits&&!videoPlayer.ended))return;")


def portal(source):
    if "def jellyfin_episode_segments(" in source:
        if "currentVideoSkipSegment()" not in source:
            raise ValueError("Incomplete earlier segment patch")
        return source
    assignment, = [
        node for node in ast.parse(source).body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "INDEX_HTML" for target in node.targets)
    ]
    html = player(ast.literal_eval(assignment.value))
    lines = source.splitlines(keepends=True)
    lines[assignment.lineno - 1:assignment.end_lineno] = [f"INDEX_HTML = {html!r}\n"]
    source = "".join(lines)
    source = replace_once(source, "def jellyfin_prepare_video(",
                          component("episode-segments.py") + "\n\n\ndef jellyfin_prepare_video(")
    anchor = '        "video_stream": video_stream,\n'
    source = replace_once(source, anchor, anchor + '''        "segments": (
            jellyfin_episode_segments(item_id, item_data["runtime_ticks"])
            if item_data["type"] == "Episode" and len(sources) == 1
            and abs(int(source.get("RunTimeTicks") or item_data["runtime_ticks"]) - item_data["runtime_ticks"]) <= 5_000_000
            else []
        ),
''')
    compile(source, "status/server.py", "exec")
    return source
