import ast
import importlib.util
from pathlib import Path
import sys
import types
import unittest
import copy
import tempfile
import io
import json
import ssl
import urllib.request
import urllib.error
from urllib.parse import urlparse
from http import HTTPStatus
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import install

class PatchTests(unittest.TestCase):
    def proxy_fixture(self,origin='installer',tls=True):
        source=(ROOT/'references/portal-0.22.4.py').read_text()
        node=next(n for n in ast.walk(ast.parse(source)) if isinstance(n,ast.FunctionDef) and n.name=='proxy_control')
        namespace={'urlparse':urlparse,'CONTROL_UPSTREAM':'http://fixture-control','CONTROL_TOKEN_FILE':Mock(),'json':json,'ssl':ssl,'HTTPStatus':HTTPStatus,'urllib':__import__('urllib')}
        namespace['CONTROL_TOKEN_FILE'].read_text.return_value='fixture-token'
        exec(compile(ast.Module(body=[node],type_ignores=[]),'actual-portal-proxy','exec'),namespace)
        request=install.control_request('compression-retention-state');payload=request.data
        headers=dict(request.header_items());headers['Content-Length']=str(len(payload));headers['Host']=urlparse(request.full_url).netloc
        if origin!='installer':
            headers.pop('Origin',None)
            if origin is not None:headers['Origin']=origin
        handler=Mock();handler.path='/api/control/action';handler.command='POST';handler.headers=headers;handler.connection=Mock(spec=ssl.SSLSocket) if tls else object();handler.rfile=io.BytesIO(payload);handler.wfile=io.BytesIO()
        return namespace,handler
    def test_installer_health_request_passes_actual_https_same_origin_guard(self):
        namespace,handler=self.proxy_fixture()
        response=Mock(status=200,headers={'Content-Type':'application/json'});response.read.return_value=b'{"ok":true}'
        with patch.object(urllib.request,'urlopen',return_value=response) as upstream:namespace['proxy_control'](handler)
        upstream.assert_called_once();handler.send_response.assert_called_once_with(200);handler.send_bytes.assert_not_called()
    def test_proxy_keeps_missing_cross_origin_and_http_requests_blocked(self):
        for origin,tls,status in [(None,True,403),('https://other.example',True,403),('installer',False,426)]:
            with self.subTest(origin=origin,tls=tls):
                namespace,handler=self.proxy_fixture(origin,tls)
                with patch.object(urllib.request,'urlopen') as upstream:namespace['proxy_control'](handler)
                upstream.assert_not_called();self.assertEqual(handler.send_bytes.call_args.args[0],status)
    def test_portal_preserves_backend_and_adds_both_settings_components(self):
        source=(ROOT/'references/portal-0.22.4.py').read_text();updated=install.patch_portal(source)
        self.assertEqual(install.patch_portal(updated),updated)
        for marker in ['retention-form','cc-nas-refresh-connection','Recheck routing rules','console-saved-states']:self.assertIn(marker,updated)
        trees=[ast.parse(s) for s in [source,updated]]
        for tree in trees:tree.body=[n for n in tree.body if not isinstance(n,ast.Assign) or not any(isinstance(t,ast.Name) and t.id in ('VERSION','INDEX_HTML') for t in n.targets)]
        self.assertEqual(ast.dump(trees[0]),ast.dump(trees[1]))
        with self.assertRaises(ValueError):install.patch_portal(source.replace("VERSION = '0.22.4'","VERSION = '0.22.3'"))
    def test_control_dispatch_precedes_generic_compression_route(self):
        source=(ROOT/'references/pcga-control-0.22.4').read_text();updated=install.patch_control(source)
        self.assertEqual(install.patch_control(updated),updated)
        self.assertLess(updated.index("name.startswith('compression-retention-')"),updated.index("name.startswith('compression-')"))
        self.assertIn("operation not in {'state','save'}",updated)
    def test_nas_configuration_rejects_stale_snapshot_before_credentials_or_mount(self):
        updated=install.patch_control((ROOT/'references/pcga-control-0.22.4').read_text())
        tree=ast.parse(updated);functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='configure_nas_locked']
        writes=Mock();mount=Mock();credentials=Mock()
        namespace={'deepcopy':copy.deepcopy,'load_config':lambda:{'nas':{'host':'new-target'}},'atomic_json':writes,'nas_storage':mount,'_write_nas_credentials':credentials}
        exec(compile(ast.Module(body=functions,type_ignores=[]),'nas-guard','exec'),namespace)
        with self.assertRaisesRegex(ValueError,'changed elsewhere'):namespace['configure_nas_locked']({'nas':{'enabled':True},'expected_nas':{'host':'old-target'}})
        writes.assert_not_called();mount.assert_not_called();credentials.assert_not_called()
    def test_concurrent_nas_saves_serialize_snapshot_check_and_commit(self):
        updated=install.patch_control((ROOT/'references/pcga-control-0.22.4').read_text())
        nas={'enabled':False,'host':'initial','share':'NAS','protocol':'smb','username':'backup','domain':''};stored={'nas':copy.deepcopy(nas)};writes=[]
        def save(path,value):stored.clear();stored.update(copy.deepcopy(value));writes.append(value)
        with tempfile.TemporaryDirectory() as temp:
            updated=updated.replace('/run/pcga-nas-configuration.lock',str(Path(temp)/'nas.lock'))
            functions=[n for n in ast.parse(updated).body if isinstance(n,ast.FunctionDef) and n.name in {'configure_nas','configure_nas_locked'}]
            namespace={'deepcopy':copy.deepcopy,'load_config':lambda:copy.deepcopy(stored),'atomic_json':save,'CONFIG_PATH':'fixture','nas_storage':lambda op:{'ok':True},'_write_nas_credentials':Mock(),'merge':lambda old,new:{**old,**new},'validate_config':lambda cfg:cfg,'_safe_nas_text':lambda v,*_:v,'re':__import__('re')}
            exec(compile(ast.Module(body=functions,type_ignores=[]),'nas-concurrency','exec'),namespace)
            def update(host):
                try:namespace['configure_nas']({'nas':{'host':host},'expected_nas':nas});return 'saved'
                except ValueError:return 'conflict'
            with ThreadPoolExecutor(2) as pool:results=list(pool.map(update,['first','second']))
        self.assertEqual(sorted(results),['conflict','saved']);self.assertEqual(len(writes),1)
    def test_tier_patch_is_scoped_and_idempotent(self):
        source=(ROOT/'references/pcga-low-loss-tier').read_text();updated=install.patch_tier.patch(source)
        self.assertEqual(install.patch_tier.patch(updated),updated)
        before,after=ast.parse(source),ast.parse(updated)
        for tree in [before,after]:tree.body=[n for n in tree.body if not isinstance(n,ast.FunctionDef) or n.name!='offload']
        self.assertEqual(ast.dump(before),ast.dump(after))
    def test_discovery_uses_actual_private_lan_up_to_22_and_ignores_other_interfaces(self):
        source=install.patch_discovery((ROOT/'references/pcga-nas-discover').read_text());self.assertEqual(install.patch_discovery(source),source)
        module=types.ModuleType('discovery');exec(source,module.__dict__)
        routes=[{'dst':'default','dev':'eth0'}]
        def iface(ip,prefix=22,name='eth0'):return {'ifname':name,'operstate':'UP','addr_info':[{'family':'inet','local':ip,'prefixlen':prefix}]}
        result=module.lan_networks(routes,[iface('192.168.4.45')]);self.assertEqual(result[0]['cidr'],'192.168.4.0/22');self.assertLessEqual(len(result[0]['addresses']),1022)
        self.assertEqual(module.lan_networks(routes,[iface('8.8.8.8')]),[])
        self.assertEqual(module.lan_networks(routes,[iface('172.17.0.1',16,'docker0')]),[])
        self.assertEqual(module.lan_networks(routes,[iface('192.168.4.45',24)])[0]['cidr'],'192.168.4.0/24')

if __name__=='__main__':unittest.main()
