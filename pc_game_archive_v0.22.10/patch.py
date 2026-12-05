#!/usr/bin/env python3
"""Upgrade the PCGA portal and control source from 0.22.9 to 0.22.10."""

import argparse
import ast
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROM_VERSION = "0.22.9"
VERSION = "0.22.10"


def assignment(tree, name):
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    ]
    if len(nodes) != 1:
        raise ValueError("Unsupported portal assignment: " + name)
    return nodes[0]


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Unsupported player source near " + old[:65])
    return source.replace(old, new, 1)


def replace_section(source, start, end, replacement):
    if source.count(start) != 1:
        raise ValueError("Unsupported player source near " + start)
    left = source.index(start)
    right = source.index(end, left + len(start))
    return source[:left] + replacement + source[right:]


def component(name):
    return (HERE / name).read_text(encoding="utf-8")


def replace_assignment(source, node, name, value):
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1:node.end_lineno] = [f"{name} = {value!r}\n"]
    return "".join(lines)


def require_version(node):
    version = ast.literal_eval(node.value)
    if version not in (FROM_VERSION, VERSION):
        raise ValueError(f"This upgrade requires PCGA {FROM_VERSION}, found {version}")
    return version


def control(source):
    node = assignment(ast.parse(source), "VERSION")
    if require_version(node) == VERSION:
        return source
    result = replace_assignment(source, node, "VERSION", VERSION)
    compile(result, "pcga-control", "exec")
    return result


def playback_html(html):
    html = replace_section(
        html, ".video-player-modal{position:fixed;", "#video-seek{",
        component("video-player.css"),
    )
    html = replace_section(
        html, ".video-player-panel:fullscreen .video-controls,.video-player-panel:-webkit-full-screen .video-controls{transition:",
        "\n.status-modal{", "",
    )
    lines = html.splitlines(keepends=True)
    html = "".join(line for line in lines if not line.startswith(
        'body[data-device-layout="tv"] .video-player-panel:fullscreen .video-'
    ))
    # Remove the old player-specific tail of the compact device rule.
    html = replace_section(html, 'body[data-device-layout="mobile"] .video-player-options{',
                           "\n", "")
    html = replace_section(html, '<section id="video-player-modal"', "\n",
                           component("video-player.html").rstrip("\n"))
    html = replace_once(html, "const videoStreamBadge=document.getElementById('video-stream-badge');", "")
    html = replace_section(html, "function videoRuntimeSeconds(){", "function playLibraryItem(",
                           component("video-player.js") + "\n")
    html = replace_section(
        html, "videoPlayer.addEventListener('play',()=>{renderVideoControls();",
        "audio.addEventListener('play',", "",
    )
    html = replace_once(html, "videoPlayer.paused?videoPlayer.play():videoPlayer.pause();return}",
                        "toggleVideoPlayback();return}")
    html = replace_once(
        html, "if(document.fullscreenElement){document.exitFullscreen?.();renderVideoControls();return}stopVideoPortal(false,true)",
        "if(videoFullscreenActive()){toggleVideoFullscreen();return}stopVideoPortal(false,true)",
    )
    html = replace_once(
        html, "if(!el||el.disabled||el.getAttribute?.('aria-hidden')==='true')return false;",
        "if(!el||el.disabled||el.closest('[inert]')||el.getAttribute('aria-hidden')==='true')return false;",
    )
    return html


def portal(source):
    tree = ast.parse(source)
    version_node = assignment(tree, "VERSION")
    version = require_version(version_node)
    node = assignment(tree, "INDEX_HTML")
    html = ast.literal_eval(node.value)
    playback_present = component("video-player.js").strip() in html
    if version == VERSION:
        if not playback_present or f"PORTAL_BUILD_VERSION='{VERSION}'" not in html:
            raise ValueError("Unexpected source for PCGA " + VERSION)
        return source
    if not playback_present:
        html = playback_html(html)
    html = replace_once(html, f"PORTAL_BUILD_VERSION='{FROM_VERSION}'", f"PORTAL_BUILD_VERSION='{VERSION}'")
    html = replace_once(html, f'id="cc-system-version">{FROM_VERSION}<', f'id="cc-system-version">{VERSION}<')
    result = replace_assignment(source, node, "INDEX_HTML", html)
    result = replace_assignment(result, version_node, "VERSION", VERSION)
    if not playback_present:
        result = update_stream_labels(result)
    compile(result, "status/server.py", "exec")
    return result


def update_stream_labels(source):
    return replace_section(
        source, '    if kind == "audio":\n        channels = _stream_index(stream.get("Channels"),',
        '\n    return " • ".join(parts)', r'''    def in_label(detail):
        return re.search(r"(?<!\w)" + re.escape(detail) + r"(?!\w)", parts[0], re.IGNORECASE)

    details = [codec] if codec and not in_label(codec) else []
    if kind == "audio":
        channels = _stream_index(stream.get("Channels"), 0) or 0
        layout = re.search(r"(?<!\d)([1-9])\.([01])(?!\d)", parts[0])
        layout_channels = sum(map(int, layout.groups())) if layout else 0
        if channels and channels != layout_channels and not in_label(f"{channels}ch"):
            details.append(f"{channels}ch")
    if details:
        parts.append(" / ".join(details))
    flags = [label for key, label in (("IsDefault", "default"), ("IsForced", "forced"))
             if stream.get(key) and not in_label(label)]
    if flags:
        parts.append(", ".join(flags))''',
    )
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = portal(args.source.read_text(encoding="utf-8"))
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        output.write(result)


if __name__ == "__main__":
    main()
