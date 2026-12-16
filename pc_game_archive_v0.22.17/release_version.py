"""Upgrade the appliance and portal build versions for the Blu-ray release."""
import ast


FROM_VERSION = "0.22.16"
VERSION = "0.22.17"


def replace_assignment(source, name, transform):
    assignments = [node for node in ast.parse(source).body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
    if len(assignments) != 1:
        raise ValueError(f"Expected one {name} assignment")
    node = assignments[0]
    original = ast.literal_eval(node.value)
    updated = transform(original)
    if updated == original:
        return source
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1:node.end_lineno] = [f"{name} = {updated!r}\n"]
    result = "".join(lines)
    compile(result, name, "exec")
    return result


def bump(value):
    if value not in (FROM_VERSION, VERSION):
        raise ValueError(f"Expected PCGA {FROM_VERSION} or {VERSION}, found {value}")
    return VERSION


def control(source):
    return replace_assignment(source, "VERSION", bump)


def update_html(html):
    for template in ("PORTAL_BUILD_VERSION='{}'", 'id="cc-system-version">{}<'):
        old, new = template.format(FROM_VERSION), template.format(VERSION)
        if html.count(new) == 1 and old not in html:
            continue
        if html.count(old) != 1 or new in html:
            raise ValueError(f"Unexpected PCGA build indicator near {old}")
        html = html.replace(old, new, 1)
    return html


def portal(source):
    return replace_assignment(control(source), "INDEX_HTML", update_html)
