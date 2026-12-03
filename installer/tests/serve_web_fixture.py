"""Local browser fixture: never invokes the installation worker or host setup."""
import json
from pathlib import Path
import sys
import threading
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import setup_web
from setup_schema import validate_preferences

counts={'plan':0,'install':0};state={'phase':'preferences','active':False,'detail':'Choose preferences.'}
defaults={'storage':'/srv/pc-game-archive','admin_user':'tester','gpu':'auto','media_drives':[],'enable_immich':True,'lan_ip':'','skip_nvidia_driver':False}
existing='--existing' in sys.argv
def backend(request):
    operation=request['operation']
    if operation=='state':return {'ok':True,'state':dict(state),'users':['tester'],'drives':['/dev/sr0'],'defaults':defaults,'target':'0.22.4','current_version':'0.22.3' if existing else None,'counts':dict(counts)}
    if operation=='plan':
        counts['plan']+=1;preferences,errors=validate_preferences(request.get('preferences'),users=['tester'],drives=['/dev/sr0'])
        if errors:return {'ok':False,'detail':'Check the highlighted preferences.','errors':errors}
        return {'ok':True,'plan_id':'fixture-plan','preferences':preferences,'target':'0.22.4','stages':['0.22.4'] if existing else ['0.19.76','0.20.0','0.22.4']}
    if operation=='install':
        if state['active']:return {'ok':True,'state':dict(state),'already_running':True}
        counts['install']+=1;state.update(phase='installing',active=True,total=3,completed=0,stage='bootstrap',detail='Installing reviewed preferences…')
        def finish():
            for index in [1,2,3]:
                time.sleep(.25);state.update(completed=index)
            state.update(phase='complete',active=False,stage=None,detail='Fixture installation verified. No host installation was run.')
        threading.Thread(target=finish,daemon=True).start();return {'ok':True,'state':dict(state)}
    return {'ok':False,'detail':'Unsupported fixture action'}
server=setup_web.create_server(0,'browser-fixture-token',backend)
print(json.dumps({'url':'http://127.0.0.1:'+str(server.server_port)+'/?token=browser-fixture-token'}),flush=True)
server.serve_forever()
