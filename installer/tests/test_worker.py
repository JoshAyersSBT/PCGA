import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main as engine
import setup_worker as worker
import setup_web


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        user=Mock(pw_name='tester',pw_uid=1000,pw_shell='/bin/bash')
        self.defaults={'storage':'/srv/archive','admin_user':'tester','gpu':'auto','media_drives':[],'enable_immich':True,'lan_ip':'','skip_nvidia_driver':False}
        self.patches=[patch.object(worker.pwd,'getpwall',return_value=[user]),patch.object(engine,'host_issues',return_value=[]),patch.object(engine,'resource_issues',return_value=[]),patch.object(engine,'verify_sources',return_value={}),patch.object(engine,'read_version',return_value=None),patch.object(engine,'load_journal',return_value=None)]
        for item in self.patches:item.start()
    def tearDown(self):
        for item in reversed(self.patches):item.stop()
    def test_check_plan_does_not_run_installer(self):
        execute=Mock();c=worker.Coordinator(self.defaults,execute=execute);result=c.dispatch({'operation':'plan','preferences':self.defaults});self.assertTrue(result['ok']);execute.assert_not_called();self.assertIn('0.19.76',result['stages'])
    def test_only_approved_unexpired_plan_can_start_and_duplicates_do_not_repeat(self):
        gate=threading.Event();entered=threading.Event()
        def execute(*_):entered.set();gate.wait(3)
        c=worker.Coordinator(self.defaults,execute=execute)
        self.assertFalse(c.dispatch({'operation':'install','plan_id':'invented'})['ok'])
        plan=c.dispatch({'operation':'plan','preferences':self.defaults});result=c.dispatch({'operation':'install','plan_id':plan['plan_id']});self.assertTrue(result['ok']);self.assertTrue(entered.wait(1));self.assertTrue(c.dispatch({'operation':'install','plan_id':plan['plan_id']})['already_running']);gate.set()
        deadline=time.monotonic()+2
        while c.active and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(c.result['phase'],'complete')
    def test_expired_changed_version_unknown_fields_and_unreviewed_plan_fail(self):
        c=worker.Coordinator(self.defaults,execute=Mock());plan=c.dispatch({'operation':'plan','preferences':self.defaults});c.plan['created']-=1000
        self.assertFalse(c.dispatch({'operation':'install','plan_id':plan['plan_id']})['ok'])
        self.assertFalse(c.dispatch({'operation':'state','command':'bad'})['ok'])
        c.dispatch({'operation':'plan','preferences':self.defaults})
        with patch.object(engine,'read_version',return_value='0.20.0'):self.assertFalse(c.dispatch({'operation':'install','plan_id':c.plan['id']})['ok'])
    def test_invalid_preferences_are_returned_inline(self):
        c=worker.Coordinator(self.defaults,execute=Mock());result=c.dispatch({'operation':'plan','preferences':self.defaults|{'storage':'/'}});self.assertFalse(result['ok']);self.assertIn('storage',result['errors'])
    def test_interrupted_running_journal_offers_resume(self):
        c=worker.Coordinator(self.defaults,execute=Mock())
        saved={'status':'running','start_version':'0.22.3','fresh':False,'completed':[],'settings':engine.settings(engine.parser().parse_args(['--admin-user','tester']))}
        with patch.object(engine,'load_journal',return_value=saved):self.assertTrue(c.state()['can_resume'])
    def test_fresh_host_requires_launch_opt_in(self):
        c=worker.Coordinator(self.defaults,execute=Mock())
        with patch.object(engine,'host_issues',side_effect=lambda args,version:[] if args.experimental_fresh else ['Fresh provisioning requires explicit opt-in']):
            self.assertFalse(c.dispatch({'operation':'plan','preferences':self.defaults})['ok'])
            c.allow_fresh=True;self.assertTrue(c.dispatch({'operation':'plan','preferences':self.defaults})['ok'])


class UnixBoundaryTests(unittest.TestCase):
    def test_peer_uid_gates_access_to_narrow_rpc(self):
        with tempfile.TemporaryDirectory() as temp:
            path=str(Path(temp)/'worker.sock');server=worker.WorkerServer(path,worker.RpcHandler);server.operator_uid=os.geteuid();server.coordinator=Mock();server.coordinator.dispatch.return_value={'ok':True,'state':{'phase':'preferences'}}
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                self.assertTrue(setup_web.rpc(path,{'operation':'state'})['ok']);server.coordinator.dispatch.assert_called_once_with({'operation':'state'})
                server.operator_uid=os.geteuid()+10000
                with self.assertRaises((ValueError,OSError)):setup_web.rpc(path,{'operation':'install','plan_id':'x'})
                self.assertEqual(server.coordinator.dispatch.call_count,1)
            finally:server.shutdown();server.server_close();thread.join()


if __name__=='__main__':unittest.main()
