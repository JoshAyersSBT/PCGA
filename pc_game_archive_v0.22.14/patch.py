"""Upgrade PCGA 0.22.13 to 0.22.14 for Jellyfin 12 disc repair."""
import ast
import hashlib

FROM_VERSION = "0.22.13"
VERSION = "0.22.14"
CLASSIFIER_HASH = "96636f4ac246000d0ac7e48d2abf17801be91cf23fdea64dfbacc1e73b6a0397"
CLASSIFIER_MARKER = "# PCGA 0.22.14 Jellyfin 12 disc repair"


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
    updated = once(source, 'VERSION = "0.22.13"', f'VERSION = "{VERSION}"')
    updated += "\n" + CLASSIFIER_MARKER + "\n"
    compile(updated, "pcga-classify", "exec")
    return updated
