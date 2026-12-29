"""Verified frame-accurate HEVC split using encoded edges and copied interiors."""
from fractions import Fraction
from pathlib import Path
import json
import math
import re
import shutil
import subprocess
import tempfile


def media_info(path,count=False):
    cmd=['ffprobe','-v','error','-protocol_whitelist','file']
    if count:cmd+=['-count_packets']
    cmd+=['-show_entries','format=duration:stream=index,codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,r_frame_rate,channels,sample_rate,nb_read_packets:stream_tags=language','-of','json',str(path)]
    return json.loads(subprocess.check_output(cmd,timeout=180))


def keyframes_near(video,stamp):
    raw=subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-select_streams','v:0',
        '-read_intervals',f'{max(0,stamp-15):.6f}%{stamp+15:.6f}','-show_packets',
        '-show_entries','packet=pts_time,flags','-of','json',str(video)],timeout=60)
    return sorted({float(p['pts_time']) for p in json.loads(raw)['packets'] if 'K' in p.get('flags','') and 'pts_time' in p})


def safe_tail_start(video,keyframe,rate):
    """Stop before the next IRAP decode packet, including open-GOP stragglers in the encoded tail."""
    fps=float(rate)
    stamp=keyframe/fps
    raw=subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-select_streams','v:0',
        '-read_intervals',f'{max(0,stamp-15):.6f}%{stamp+3:.6f}','-show_packets',
        '-show_entries','packet=pts_time,flags','-of','json',str(video)],timeout=60)
    packets=json.loads(raw)['packets']
    stop=next((i for i,p in enumerate(packets) if 'K' in p.get('flags','') and
               abs(float(p.get('pts_time','-100'))-stamp)<.5/fps),None)
    if stop is None:raise ValueError('Cannot establish the interior GOP end.')
    indices={round(float(p['pts_time'])*fps) for p in packets[:stop] if 'pts_time' in p}
    tail=keyframe
    while tail-1 not in indices and keyframe-tail<round(fps*2):
        tail-=1
    if tail-1 not in indices or any(i>=tail and i<keyframe for i in indices):
        raise ValueError('Interior GOP has an ambiguous display order.')
    return tail


def frame_hashes(video,stamp,frames,rate):
    seek=max(0,stamp-.10/float(rate))
    result=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-threads','2','-protocol_whitelist','file',
        '-ss',f'{seek:.9f}','-i',str(video),'-map','0:v:0','-an','-frames:v',str(frames),
        '-f','framemd5','pipe:1'],timeout=90,text=True)
    return [line.rsplit(',',1)[-1].strip() for line in result.splitlines() if line and not line.startswith('#')]


def edge(video,start,count,rate,pix,dest):
    subprocess.run(['ffmpeg','-nostdin','-v','error','-threads','2','-protocol_whitelist','file',
        '-ss',f'{max(0,start-.10/float(rate)):.9f}','-i',str(video),'-map','0:v:0','-an',
        '-frames:v',str(count),'-pix_fmt',pix,'-c:v','libx265','-preset','ultrafast',
        '-x265-params','lossless=1:repeat-headers=1:open-gop=0:keyint=72:min-keyint=1:scenecut=0:pools=2:frame-threads=2:log-level=error',
        '-f','hevc',str(dest)],check=True,timeout=300)


def initial_leading_count(video,start,rate):
    raw=subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-select_streams','v:0',
        '-read_intervals',f'{max(0,start-3):.9f}%{start+12:.9f}','-show_packets',
        '-show_entries','packet=pts_time,flags','-of','json',str(video)],timeout=60)
    packets=json.loads(raw)['packets']
    tolerance=.5/float(rate)
    first=next((i for i,p in enumerate(packets) if 'K' in p.get('flags','') and
                abs(float(p.get('pts_time','-100'))-start)<tolerance),None)
    if first is None:raise ValueError('Cannot establish the interior GOP start.')
    leading=0
    for packet in packets[first+1:]:
        if 'K' in packet.get('flags',''):break
        if float(packet['pts_time'])<start-tolerance:leading+=1
    return leading


def discard_initial_rasl(source,destination,expected):
    """Remove leading RASL access units from the initial CRA only."""
    pattern=re.compile(b'\\x00\\x00(?:\\x00)?\\x01')
    with source.open('rb') as handle:
        buffer=handle.read(64*1024*1024)
        starts=list(pattern.finditer(buffer))
        units=[]
        irap=0
        discarded=0
        for i,match in enumerate(starts):
            header=match.end()
            if header+2>=len(buffer):break
            kind=(buffer[header]>>1)&0x3f
            if 16<=kind<=23 and buffer[header+2]&0x80:
                irap+=1
                if irap==2:
                    # All the remaining bytes belong to intact original GOPs.
                    units.append(buffer[match.start():])
                    break
            end=starts[i+1].start() if i+1<len(starts) else len(buffer)
            if irap==1 and kind in (8,9):
                if buffer[header+2]&0x80:discarded+=1
            else:
                units.append(buffer[match.start():end])
        else:
            if handle.read(1):raise ValueError('Initial GOP exceeds the bounded HEVC inspection window.')
        if discarded!=expected or irap<1:
            raise ValueError('Initial HEVC leading pictures could not be verified.')
        with destination.open('wb') as output:
            for unit in units:output.write(unit)
            shutil.copyfileobj(handle,output,1024*1024)


def copy_interior(video,start,count,dest,rate):
    leading=initial_leading_count(video,start,rate)
    raw=dest.with_suffix('.original.hevc') if leading else dest
    subprocess.run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file',
        '-ss',f'{start:.9f}','-i',str(video),'-map','0:v:0','-an','-frames:v',str(count+leading),'-c:v','copy',
        '-bsf:v','hevc_mp4toannexb','-f','hevc',str(raw)],check=True,timeout=300)
    if leading:
        discard_initial_rasl(raw,dest,leading)
        raw.unlink()


def video_signature(stream):
    return (stream['codec_name'],stream['width'],stream['height'],stream['pix_fmt'])


def audio_signature(stream):
    return (stream.get('channels'),stream.get('sample_rate'),stream.get('tags',{}).get('language','und'))


def split_episode(video,start,end,destination,source_info=None):
    info=source_info or media_info(video)
    streams=info['streams']
    videos=[s for s in streams if s['codec_type']=='video']
    audios=[s for s in streams if s['codec_type']=='audio']
    if len(videos)!=1 or videos[0]['codec_name']!='hevc' or any(s['codec_type'] not in ('video','audio') for s in streams):
        raise ValueError('Exact edge splitting currently supports one HEVC video and audio tracks.')
    source=videos[0]
    rate=Fraction(source['avg_frame_rate'])
    if rate!=Fraction(source['r_frame_rate']) or not 10<=float(rate)<=60:
        raise ValueError('Exact edge splitting requires a stable frame rate.')
    fps=float(rate)
    first=round(start*fps)
    last=round(end*fps)
    if abs(first/fps-start)>.02 or abs(last/fps-end)>.025 or last<=first:
        raise ValueError('Episode boundaries do not align with the source frame grid.')
    start=first/fps;end=last/fps
    duration=float(info['format']['duration'])
    near_start=keyframes_near(video,start)
    near_end=keyframes_near(video,end)
    key_first=min((round(k*fps) for k in near_start if k>=start-1e-5),default=None)
    key_last=max((round(k*fps) for k in near_end if k<=end+1e-5),default=None)
    if abs(end-duration)<.04:key_last=last
    if key_first is None or key_last is None or not first<=key_first<key_last<=last:
        raise ValueError('No bounded interior of original keyframes is available.')
    if key_last!=last or abs(end-duration)>=.04:
        key_last=safe_tail_start(video,key_last,rate)
    if not key_first<key_last:
        raise ValueError('No contiguous original interior remains after GOP validation.')
    with tempfile.TemporaryDirectory(prefix='pcga-edge-',dir=destination.parent) as tmp:
        tmp=Path(tmp)
        parts=[]
        if key_first>first:
            head=tmp/'head.hevc'
            edge(video,start,key_first-first,rate,source['pix_fmt'],head)
            parts.append(head)
        middle=tmp/'middle.hevc'
        copy_interior(video,key_first/fps,key_last-key_first,middle,rate)
        parts.append(middle)
        if key_last<last:
            tail=tmp/'tail.hevc'
            edge(video,key_last/fps,last-key_last,rate,source['pix_fmt'],tail)
            parts.append(tail)
        raw=tmp/'video.hevc'
        with raw.open('wb') as output:
            for part in parts:
                with part.open('rb') as handle:shutil.copyfileobj(handle,output,1024*1024)
        command=['mkvmerge','--quiet','--output',str(destination),'--default-duration',f'0:{rate.numerator}/{rate.denominator}fps',str(raw)]
        if audios:
            audio=tmp/'audio.mka'
            subprocess.run(['ffmpeg','-nostdin','-v','error','-threads','2','-protocol_whitelist','file',
                '-ss',f'{start:.9f}','-i',str(video),'-t',f'{end-start:.9f}','-map','0:a','-vn',
                '-c:a','flac',str(audio)],check=True,timeout=600)
            command.append(str(audio))
        result=subprocess.run(command,capture_output=True,text=True,timeout=600)
        if result.returncode not in (0,1):raise ValueError('MKV edge assembly failed: '+result.stderr[-250:])
        output=media_info(destination,count=True)
        produced=[s for s in output['streams'] if s['codec_type']=='video']
        output_audio=[s for s in output['streams'] if s['codec_type']=='audio']
        if len(produced)!=1 or video_signature(produced[0])!=video_signature(source) or int(produced[0].get('nb_read_packets',0))!=last-first:
            raise ValueError('Exact split changed the decoded video format or frame count.')
        if [audio_signature(s) for s in output_audio]!=[audio_signature(s) for s in audios] or any(s['codec_name']!='flac' for s in output_audio):
            raise ValueError('Exact split did not preserve the audio track layout.')
        if abs(float(output['format']['duration'])-(end-start))>.12:
            raise ValueError('Exact split duration differs from the verified interval.')
        # Check the first and last frames and both copied/encoded joins.
        offsets={0,max(0,last-first-6)}
        for edge_frame in (key_first-first,key_last-first):
            if 0<edge_frame<last-first:offsets.add(max(0,edge_frame-3))
        offsets.add((last-first)//2)
        for offset in sorted(offsets):
            count=min(6,last-first-offset)
            expected=frame_hashes(video,(first+offset)/fps,count,rate)
            actual=frame_hashes(destination,offset/fps,count,rate)
            matched=len(expected)==count and expected==actual
            if not matched and 1<=offset and offset+count+1<last-first:
                # Container timecodes can round one seek frame differently.
                # The full expected sequence must still occur consecutively
                # across the inspected splice, without a dropped frame.
                wider=frame_hashes(destination,(offset-1)/fps,count+2,rate)
                matched=len(expected)==count and any(wider[i:i+count]==expected for i in range(len(wider)-count+1))
            if not matched:
                raise ValueError(f'Decoded frame verification failed at episode frame {offset}.')
    return {'frames':last-first,'edge_frames':key_first-first+last-key_last,'copied_frames':key_last-key_first,
            'audio':'FLAC from decoded source' if audios else 'none'}
