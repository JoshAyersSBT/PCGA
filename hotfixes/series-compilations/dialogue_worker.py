"""Vosk recognizer worker run in PCGA's isolated speech environment."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import sys

from vosk import Model, KaldiRecognizer, SetLogLevel


def tokens(text):
    return re.findall(r'[a-z0-9]+',text.casefold().replace("'",'').replace('’',''))


def digest(word):
    return hashlib.blake2b(word.encode(),digest_size=8).hexdigest()


def recognize(video, model, start, length):
    audio=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-threads','1','-protocol_whitelist','file',
        '-ss',str(start),'-i',str(video),'-t',str(length),'-map','0:a:0','-vn','-ac','1','-ar','16000','-f','s16le','pipe:1'],timeout=120)
    rec=KaldiRecognizer(model,16000)
    rec.SetWords(True)
    words=[]
    for offset in range(0,len(audio),8000):
        if rec.AcceptWaveform(audio[offset:offset+8000]):words.extend(json.loads(rec.Result()).get('result',[]))
    words.extend(json.loads(rec.FinalResult()).get('result',[]))
    result=[]
    for word in words:
        for token in tokens(word['word']):
            result.append([digest(token),round(word['start']+start,3),round(word['end']+start,3),round(word['conf'],3)])
    return {'start':start,'length':length,'words':result}


def main():
    video=Path(sys.argv[1])
    ranges=json.loads(Path(sys.argv[2]).read_text())
    output=Path(sys.argv[3])
    SetLogLevel(-1)
    model=Model('/opt/pcga-dialogue/vosk-model-small-en-us-0.15')
    # Limit CPU use so ripping, Jellyfin and encoding remain responsive.
    with ThreadPoolExecutor(max_workers=3) as pool, output.open('w') as stream:
        def run(pair):
            return recognize(video,model,*pair)
        for i,result in enumerate(pool.map(run,ranges),1):
            stream.write(json.dumps(result,separators=(',',':'))+'\n')
            stream.flush()
            if i%10==0 or i==len(ranges):
                print(f'Dialogue recognition {i}/{len(ranges)} windows',flush=True)
    print('Dialogue recognition complete',flush=True)


if __name__=='__main__':
    main()
