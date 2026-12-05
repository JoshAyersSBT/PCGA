"""Add a cooperative, verified pre-delete hook without changing legacy defaults."""
import ast

MARKER='# PCGA verified automatic master tiering 0.22.5'

def patch(source):
    if MARKER in source:return source
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='offload']
    if len(nodes)!=1:raise ValueError('Unsupported offload API')
    node=nodes[0];lines=source.splitlines(keepends=True);body=''.join(lines[node.lineno-1:node.end_lineno])
    changes=[('def offload(root, source):','def offload(root, source, *, source_lock=None, storage_lock=None, before_delete=None):'),
             ('    with lock(root), nas_lock():\n        remote_base, endpoint = mount_details()',
              '    from contextlib import nullcontext\n    with (source_lock(root, rel) if source_lock else nullcontext()), (storage_lock(root) if storage_lock else lock(root)), nas_lock():\n        remote_base, endpoint = mount_details()'),
             ('            local.unlink()','            if before_delete: before_delete(meta, local, remote, endpoint)\n            local.unlink()')]
    for old,new in changes:
        if body.count(old)!=1:raise ValueError('Unsupported tier helper near '+old[:65])
        body=body.replace(old,new,1)
    lines[node.lineno-1:node.end_lineno]=[body.rstrip()+'\n'];source=''.join(lines)
    source+='\n'+MARKER+'\n';ast.parse(source);return source
