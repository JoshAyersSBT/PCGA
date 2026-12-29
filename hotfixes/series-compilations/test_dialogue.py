from pathlib import Path
from unittest.mock import patch
import random
import dialogue_boundaries as d

rng=random.Random(42)
episodes=[]
for n in range(1,4):
    words=[d.word_hash(str(rng.randrange(10**8))) for _ in range(120)]
    episodes.append(dict(episode=n,words=words))
ref=dict(series_id='tt123',season=1,kind='untimed_transcript',episodes=episodes)
index=d.build_index(ref)
def sample(n,offset,start):
    return [[w,start+i*.25,start+i*.25+.2,.9] for i,w in enumerate(episodes[n-1]['words'][offset:offset+25])]
m=d.match_window(sample(2,20,610),index,ref)
assert m['episode']==2 and m['score']>10
assert d.match_window([[d.word_hash('irrelevant'),0,1,1]],index,ref) is None
matches=[d.match_window(sample(n,offset,(n-1)*600+100+offset),index,ref) for n in range(1,4) for offset in [10,60]]
assert list(d.ordered_groups(matches,1800,3))==[1,2,3]
assert list(d.ordered_groups(matches[:4],1800,3))==[1,2]
sub='\n\n'.join(f'{i+1}\n00:00:{i:02d},000 --> 00:00:{i:02d},900\nThis is a timed sample of dialogue.' for i in range(5))
words,times=d.read_subtitle(sub)
assert len(words)==len(times)==35 and times==sorted(times)
report={}
with patch.object(d,'load_reference',return_value=ref),patch.object(d,'recognize_matches',side_effect=[matches,[]]):
    try:d.detect(Path('unused'),1800,[{}, {}, {}],'tt123',1,report)
    except ValueError:pass
    else:raise AssertionError('Unverified cuts accepted')
assert report['dialogue_detection']['identified_episodes']==[1,2,3]
assert report['dialogue_detection']['verified_joins']==0
print('Verified subtitle timing, ordered dialogue anchors and unverified-boundary hold')
