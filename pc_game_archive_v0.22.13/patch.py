"""Upgrade PCGA 0.22.12 to 0.22.13 and integrate the published-disc repair."""
import ast
import hashlib

FROM_VERSION = "0.22.12"
VERSION = "0.22.13"
CLASSIFIER_HASH = "cb8850e4827e31510a0e14b4cc674820758573ca42fcb5c078690854ca1671c3"
CLASSIFIER_MARKER = "# PCGA 0.22.13 published disc repair"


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
    if hashlib.sha256(source.encode()).hexdigest() != CLASSIFIER_HASH:
        raise ValueError("Unexpected deployed optical classifier. Inspect its source before upgrading.")
    source = once(source, 'VERSION = "0.22.11"', f'VERSION = "{VERSION}"')
    source = once(source, "    args=ap.parse_args()\n", """    ap.add_argument('--repair-disc-series', metavar='TITLE', help='preview or apply a verified disc layout repair in the TV library')
    args=ap.parse_args()
    if args.repair_disc_series and (args.path or args.status or args.repair_tv_layout or args.optical_series_only):
        ap.error('--repair-disc-series runs on its own')
""")
    source = once(source, "    if args.repair_tv_layout:\n        return repair_tv_layout(root,args.apply)\n",
                  """    if args.repair_disc_series:
        from pcga_disc_repair import run
        return run(root,args.repair_disc_series,args.apply,canonical_episode_stem)
    if args.repair_tv_layout:
        return repair_tv_layout(root,args.apply)
""")
    updated = source + "\n" + CLASSIFIER_MARKER + "\n"
    compile(updated, "pcga-classify", "exec")
    return updated
