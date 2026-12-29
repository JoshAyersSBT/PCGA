import subprocess
import tempfile
from pathlib import Path
import os
from smart_split import split_episode
if os.name!='nt':
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        source=root/'source.mp4'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=320x240:rate=24',
            '-f','lavfi','-i','sine=frequency=400:sample_rate=48000','-t','15','-c:v','libx265','-preset','fast',
            '-x265-params','keyint=72:min-keyint=72:scenecut=0:open-gop=1:pools=2:frame-threads=2:log-level=error',
            '-c:a','aac',str(source)],check=True)
        result=split_episode(source,1.25,13.125,root/'episode.mkv')
        assert result['frames']==285 and result['edge_frames']>0 and result['copied_frames']>0,result
        def hashes(path):
            data=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(path),'-map','0:v:0','-an','-f','framemd5','pipe:1'],text=True)
            return [line.rsplit(',',1)[-1].strip() for line in data.splitlines() if line and not line.startswith('#')]
        assert hashes(root/'episode.mkv')==hashes(source)[30:315], 'Decoded frame sequence differs from source interval'
        print('Verified exact non-keyframe HEVC split with lossless encoded edges',result)
else:
    print('HEVC edge split requires FFmpeg and MKVToolNix on the appliance.')
