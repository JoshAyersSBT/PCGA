"""Upgrade PCGA 0.22.10 to 0.22.11 and integrate the optical series classifier."""
import ast
import hashlib

FROM_VERSION = "0.22.10"
VERSION = "0.22.11"
CLASSIFIER_HASH = "e5ace90527a8bd8568ab2617534a0ab929364ff750c66422d354afa8c677e973"
CLASSIFIER_MARKER = "# PCGA 0.22.11 optical series integration"


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected source near {old[:55]}")
    return source.replace(old, new, 1)


def replace_assignment(source, name, transform):
    nodes = [node for node in ast.parse(source).body if isinstance(node, ast.Assign)
             and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
    if len(nodes) != 1:
        raise ValueError(f"Expected one {name} assignment")
    node = nodes[0]
    value = ast.literal_eval(node.value)
    updated = transform(value)
    if updated == value:
        return source
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1:node.end_lineno] = [f"{name} = {updated!r}\n"]
    result = "".join(lines)
    compile(result, name, "exec")
    return result


def bump(value):
    if value not in (FROM_VERSION, VERSION):
        raise ValueError(f"Expected PCGA {FROM_VERSION}, found {value}")
    return VERSION


def control(source):
    return replace_assignment(source, "VERSION", bump)


def portal(source):
    def html(value):
        if f"PORTAL_BUILD_VERSION='{VERSION}'" in value and f'id="cc-system-version">{VERSION}<' in value:
            return value
        value = once(value, f"PORTAL_BUILD_VERSION='{FROM_VERSION}'", f"PORTAL_BUILD_VERSION='{VERSION}'")
        return once(value, f'id="cc-system-version">{FROM_VERSION}<', f'id="cc-system-version">{VERSION}<')
    return replace_assignment(control(source), "INDEX_HTML", html)


def classifier(source):
    if CLASSIFIER_MARKER in source:
        return source
    if hashlib.sha256(source.encode("utf-8")).hexdigest() != CLASSIFIER_HASH:
        raise ValueError("Unexpected deployed optical classifier. Inspect its source before upgrading.")
    source = once(source, 'VERSION = "0.18.9"', f'VERSION = "{VERSION}"')
    source = once(source, "import argparse\n", "import argparse\nimport fcntl\n")
    source = once(source, "    args=ap.parse_args()\n", """    ap.add_argument('--optical-series-only',action='store_true',help='process only complete optical TV sets')
    args=ap.parse_args()
    if args.optical_series_only and args.path:
        ap.error('--optical-series-only scans the staged discs together')
    if args.status or (args.repair_tv_layout and not args.apply):
        return classify(args)
    with open('/run/pcga-classifier.lock','a',encoding='utf-8') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        return classify(args)


def classify(args):
""")
    source = once(source, "    for src in items:\n        if not src.exists(): continue\n",
                  """    optical_handled=set()
    if not args.path:
        from pcga_optical_series import process
        candidates=[src for src in items if src.is_dir() and (src/'.pcga-media.json').is_file()
                    and optical_fingerprint(src) not in downstream_index]
        config={
            "log":log, "settled":lambda path: settled(path,settle), "media_manifest":media_manifest,
            "provider_config":provider_config, "get_json":get_json, "video_exts":VIDEO_EXTS,
            "decision":Decision, "series_folder":tv_series_folder_name, "episode_stem":canonical_episode_stem,
            "auto_threshold":auto_threshold, "write_identity":write_series_identity,
            "write_manifest":write_manifest, "update_dispatch":update_optical_dispatch,
        }
        optical_handled,moved=process(root,candidates,config,timeout,args.no_move)
    for src in ([] if args.optical_series_only else items):
        if src in optical_handled or not src.exists(): continue
""")
    source = once(source, """        if d.classification in ('movie','video','tv'):
            d=enrich_video(d,timeout)
""", """        if d.subtype=='optical-multi-disc' and media_manifest(src).get('metadata_status')!='confirmed':
            d.classification='video'
            d.evidence.append('Numbered optical set: verify the disc and episode mapping before assigning a movie or TV identity')
        elif d.classification in ('movie','video','tv'):
            d=enrich_video(d,timeout)
""")
    updated = source + "\n" + CLASSIFIER_MARKER + "\n"
    compile(updated, "pcga-classify", "exec")
    return updated
