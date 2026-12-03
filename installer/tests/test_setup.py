import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import urllib.request
import urllib.error

ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'installer'))
import main as engine
import provision
import setup_web
from setup_schema import validate_preferences, cli_arguments


class Preferences(unittest.TestCase):
    def good(self):return {'storage':'/srv/archive','admin_user':'tester','gpu':'auto','media_drives':['/dev/sr0'],'enable_immich':True,'lan_ip':'192.168.1.10','skip_nvidia_driver':False}
    def validate(self,data):return validate_preferences(data,users=['tester'],drives=['/dev/sr0'])
    def test_supported_preferences_generate_argument_vector(self):
        value,errors=self.validate(self.good());self.assertEqual(errors,{})
        args=cli_arguments(value);self.assertIn('/srv/archive',args);self.assertIn('--apply',args);self.assertNotIn('shell',args)
    def test_unknown_command_fields_rejected(self):
        with self.assertRaises(ValueError):self.validate(self.good()|{'command':'rm -rf /'})
    def test_paths_reject_injection_traversal_root_and_relative(self):
        for value in ['/','relative','/srv/../etc','/srv/x;touch-x','/srv/$(id)','/srv/a b','/srv/a\nb']:
            with self.subTest(value=value):self.assertIn('storage',self.validate(self.good()|{'storage':value})[1])
    def test_accounts_drives_bools_gpu_and_address_are_constrained(self):
        for field,value in [('admin_user','root'),('admin_user','missing'),('media_drives',['/dev/sda']),('media_drives',['/dev/sr0','/dev/sr0']),('gpu','custom'),('enable_immich','false'),('lan_ip','8.8.8.8'),('lan_ip','127.0.0.1'),('lan_ip','$(id)')]:
            with self.subTest(field=field,value=value):self.assertIn(field,self.validate(self.good()|{field:value})[1])


class PlanTests(unittest.TestCase):
    def test_fresh_and_existing_paths_are_contiguous(self):
        stages=engine.steps_for(None,True);self.assertEqual(stages[0]['to'],'0.19.76');self.assertEqual(stages[-1]['to'],'0.22.4')
        for previous,current in zip(stages,stages[1:]):self.assertEqual(previous['to'],current['from'])
        self.assertEqual(engine.steps_for('0.22.3')[0]['to'],'0.22.4');self.assertEqual(engine.steps_for('0.22.4'),[])
        with self.assertRaises(engine.SetupError):engine.steps_for('0.19.43')
    def test_sources_are_locked(self):
        manifest=engine.verify_sources();self.assertGreater(len(manifest['files']),500)
        for name in ['installer/setup_worker.py','installer/setup_web.py','installer/setup_schema.py','installer/web/setup.js']:
            self.assertIn(name,manifest['files'])
    def test_missing_or_changed_payload_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'installer').mkdir();(root/'installer/manifest.json').write_text(json.dumps({'files':{'install.sh':'wrong'}}))
            with self.assertRaises(engine.SetupError):engine.verify_sources(root)
            (root/'install.sh').write_text('changed')
            with self.assertRaises(engine.SetupError):engine.verify_sources(root)
    def test_bootstrap_overlay_precedes_activation_and_keeps_original_immutable(self):
        args=engine.parser().parse_args(['--admin-user','tester']);path=ROOT/'pc_game_archive_v0.19.13/pc_game_archive_setup_v0.17.53-base.sh';before=path.read_bytes()
        with tempfile.TemporaryDirectory() as temp:
            command=engine.bootstrap_command(args,Path(temp));text=Path(command[1]).read_text()
            self.assertLess(text.index('installer/provision.py'),text.index(engine.BOOT_MARKER));self.assertIn('bootstrap-0.19.76',text);self.assertIn('--no-media-ripper',command)
            self.assertIn('chmod 0755 "$STACK_DIR/status/server.py"\n\nif [[ -f "$STACK_DIR/status/server.py" ]]; then',text)
            subprocess.run(['bash','-n',command[1]],check=True)
            subprocess.run(['bash','-n',str(ROOT/'install.sh')],check=True)
        self.assertEqual(path.read_bytes(),before)
    def test_unsupported_host_is_a_read_only_preflight_failure(self):
        args=engine.parser().parse_args(['--experimental-fresh'])
        self.assertEqual(engine.host_issues(args,None,system='Linux',machine='x86_64',os_release={'ID':'ubuntu','VERSION_ID':'24.04'},systemd=True),[])
        self.assertTrue(engine.host_issues(args,None,system='Windows',machine='AMD64',os_release={},systemd=False))


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.base=Path(self.tmp.name);self.stack=self.base/'stack';(self.stack/'status').mkdir(parents=True);self.portal=self.stack/'status/server.py';self.portal.write_text("VERSION='0.22.3'\n")
        self.state=self.base/'state';self.root=self.base/'source';(self.root/'installer').mkdir(parents=True);(self.root/'installer/manifest.json').write_text('{}')
        self.args=engine.parser().parse_args(['--admin-user','tester','--apply','--yes'])
        self.patches=[patch.object(engine,'STACK',self.stack),patch.object(engine,'pause_archive'),patch.object(engine,'resume_archive')]
        for item in self.patches:item.start()
    def tearDown(self):
        for item in reversed(self.patches):item.stop()
        self.tmp.cleanup()
    def test_success_verifies_then_records_completion_with_private_state(self):
        def run(command,log):self.portal.write_text("VERSION='0.22.4'\n");return 0
        verify=Mock();engine.execute(self.args,'0.22.3',runner=run,verify=verify,state=self.state,root=self.root)
        result=engine.load_journal(self.state);self.assertEqual(result['status'],'complete');self.assertEqual(result['completed'],['0.22.4']);self.assertEqual((self.state/'state.json').stat().st_mode&0o777,0o600);verify.assert_called_with('0.22.4')
    def test_failure_keeps_stage_unfinished_and_resume_finishes_same_plan(self):
        with self.assertRaises(engine.SetupError):engine.execute(self.args,'0.22.3',runner=lambda *_:1,verify=Mock(),state=self.state,root=self.root)
        saved=engine.load_journal(self.state);self.assertEqual(saved['completed'],[]);self.assertEqual(saved['status'],'incomplete')
        with self.assertRaises(engine.SetupError):engine.execute(self.args,'0.22.3',runner=Mock(),verify=Mock(),state=self.state,root=self.root)
        self.args.resume=True
        def success(*_):self.portal.write_text("VERSION='0.22.4'\n");return 0
        engine.execute(self.args,'0.22.3',runner=success,verify=Mock(),state=self.state,root=self.root)
        self.assertEqual(engine.load_journal(self.state)['status'],'complete')
    def test_resume_rejects_changed_preferences_and_source_manifest(self):
        with self.assertRaises(engine.SetupError):engine.execute(self.args,'0.22.3',runner=lambda *_:1,verify=Mock(),state=self.state,root=self.root)
        self.args.resume=True;self.args.gpu='none'
        with self.assertRaises(engine.SetupError):engine.execute(self.args,'0.22.3',runner=Mock(),state=self.state,root=self.root)
        self.args.gpu='auto';(self.root/'installer/manifest.json').write_text('{"changed":true}')
        with self.assertRaises(engine.SetupError):engine.execute(self.args,'0.22.3',runner=Mock(),state=self.state,root=self.root)
    def test_symlinked_journal_is_refused(self):
        self.state.mkdir();outside=self.base/'outside';outside.write_text('{}');(self.state/'state.json').symlink_to(outside)
        with self.assertRaises(engine.SetupError):engine.load_journal(self.state)


class ArchiveCheckpointTests(unittest.TestCase):
    def test_only_installer_paused_jobs_resume_and_review_waits_for_new_worker(self):
        data={};persist=Mock();calls=[]
        def api(operation,**kwargs):
            calls.append((operation,kwargs))
            if operation=='state' and kwargs.get('id'):return {'job':{'state':'paused'}}
            if operation=='state':return {'worker':{'version':'0.22.1'},'jobs':[{'id':'active','state':'running' if len(calls)==1 else 'paused'},{'id':'already-paused','state':'paused'},{'id':'review','state':'review'}]}
            return {'ok':True}
        engine.pause_archive(data,persist,api=api,sleeper=Mock());self.assertEqual(data['paused_archive_ids'],['active']);engine.resume_archive(data,persist,api=api)
        self.assertIn(('retry',{'id':'active'}),calls);self.assertNotIn(('retry',{'id':'already-paused'}),calls);self.assertNotIn(('retry',{'id':'review'}),calls)
    def test_failed_checkpoint_does_not_proceed(self):
        with self.assertRaises(engine.SetupError):engine.pause_archive({},Mock(),api=lambda *_,**__: {'jobs':[{'id':'busy','state':'running'}]},sleeper=Mock())


class ProvisionTests(unittest.TestCase):
    def test_control_unit_renders_actual_bridge_and_custom_storage(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);source=root/'installer/payload/bootstrap-0.19.76/components';source.mkdir(parents=True)
            (source/'pcga-control.service').write_text('ExecStart=/usr/local/sbin/pcga-control --bind __PCGA_CONTROL_BIND__ --port 8100\nReadWritePaths=__PCGA_ARCHIVE_ROOT__\n')
            (source/'pcga-public-media.service').write_text('ExecStart=/usr/local/sbin/pcga-public-media serve --root __ARCHIVE_ROOT__ --bind __PUBLIC_MEDIA_BIND__ --port 8099\n')
            (source/'pcga-media-sort.path').write_text('PathChanged=__ARCHIVE_ROOT__/media/arm/music\n')
            journal=root/'state.json';journal.write_text(json.dumps({'fresh':True,'active_stage':'bootstrap','settings':{'storage':'/mnt/library'}}));journal.chmod(0o600)
            filesystem=root/'fs';unit=filesystem/'etc/systemd/system/pcga-control.service';unit.parent.mkdir(parents=True);unit.write_text('ExecStart=/usr/local/sbin/pcga-control --bind 172.18.0.1 --port 8100\n')
            public=unit.with_name('pcga-public-media.service');public.write_text('ExecStart=/usr/local/sbin/pcga-public-media serve --root /mnt/library --bind 172.18.0.1 --port 8099\n')
            provision.seed(root,journal,filesystem=filesystem)
            self.assertIn('172.18.0.1',unit.read_text());self.assertIn('/mnt/library',unit.read_text());self.assertNotIn('__PCGA_',unit.read_text())
            self.assertIn('/mnt/library',public.read_text());self.assertNotIn('__PUBLIC_',public.read_text());self.assertIn('/mnt/library/media/arm/music',unit.with_name('pcga-media-sort.path').read_text())
    def test_ungoverned_overlay_refused_before_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);journal=root/'state.json';journal.write_text(json.dumps({'fresh':False,'active_stage':'bootstrap'}));journal.chmod(0o600)
            with self.assertRaises(ValueError):provision.seed(ROOT,journal,filesystem=root/'fs')
            self.assertFalse((root/'fs').exists())
    def test_overlay_only_touches_component_paths_and_preserves_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);source=root/'installer/payload/bootstrap-0.19.76/components';source.mkdir(parents=True)
            (source/'pcga-status-server.py').write_text("VERSION='0.19.76'\n");(source/'pcga-control').write_text("VERSION='0.19.49'\n")
            journal=root/'state.json';journal.write_text(json.dumps({'fresh':True,'active_stage':'bootstrap'}));journal.chmod(0o600)
            filesystem=root/'fs';target=filesystem/'opt/pc-game-archive/status/server.py';target.parent.mkdir(parents=True);target.write_text('old')
            records=provision.seed(root,journal,filesystem=filesystem);self.assertEqual(len(records),2);self.assertIn('0.19.76',target.read_text());self.assertTrue(all('/media/' not in x['target'] for x in records));self.assertTrue(any(Path(x['backup']).read_text()=='old' for x in records if x['backup']))


class WebBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.backend=Mock(return_value={'ok':True,'state':{'phase':'preferences'},'users':['tester'],'drives':[],'defaults':{},'target':'0.22.4'})
        self.server=setup_web.create_server(0,'fixture-token',self.backend);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_port)
    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join()
    def request(self,path,*,data=None,headers=None):
        req=urllib.request.Request(self.url+path,data=json.dumps(data).encode() if data is not None else None,headers=headers or {})
        opener=urllib.request.build_opener(urllib.request.HTTPHandler())
        try:return opener.open(req)
        except urllib.error.HTTPError as error:return error
    def auth(self):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args):return None
        opener=urllib.request.build_opener(NoRedirect())
        try:r=opener.open(self.url+'/?token=fixture-token')
        except urllib.error.HTTPError as error:r=error
        self.assertEqual(r.code,303);return r.headers['Set-Cookie'].split(';')[0]
    def test_unauthenticated_and_rebound_host_cannot_use_setup(self):
        self.assertEqual(self.request('/api/state').code,401);self.assertEqual(self.request('/',headers={'Host':'evil.test'}).code,403);self.backend.assert_not_called()
    def test_bootstrap_is_single_use_and_assets_have_strict_headers(self):
        cookie=self.auth();self.assertEqual(self.request('/?token=fixture-token').code,403)
        r=self.request('/',headers={'Cookie':cookie});self.assertEqual(r.code,200);self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertIn("frame-ancestors 'none'",r.headers['Content-Security-Policy']);self.assertIn(b'Library storage',r.read())
    def test_cross_origin_and_missing_csrf_never_reach_worker(self):
        cookie=self.auth();headers={'Cookie':cookie,'Content-Type':'application/json','Origin':'http://evil.test','X-PCGA-CSRF':self.server.csrf}
        self.assertEqual(self.request('/api/install',data={'plan_id':'x'},headers=headers).code,403);headers['Origin']=self.url;headers.pop('X-PCGA-CSRF');self.assertEqual(self.request('/api/install',data={'plan_id':'x'},headers=headers).code,403);self.backend.assert_not_called()
    def test_authenticated_rpc_is_allowlisted(self):
        cookie=self.auth();headers={'Cookie':cookie,'Content-Type':'application/json','Origin':self.url,'X-PCGA-CSRF':self.server.csrf}
        self.assertEqual(self.request('/api/install',data={'plan_id':'approved'},headers=headers).code,200);self.backend.assert_called_with({'operation':'install','plan_id':'approved'})
        self.assertEqual(self.request('/api/install',data={'command':'bad'},headers=headers).code,400)


if __name__=='__main__':unittest.main()
