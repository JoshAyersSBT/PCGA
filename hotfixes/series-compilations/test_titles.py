from unittest.mock import patch
import title_cards as t
entries=[{'Episode':str(i),'Title':name} for i,name in enumerate(['The Beginning','A New Day','The End'],1)]
aliases=t.episode_aliases(entries,'none')
assert t.recognized_titles('The Beginning',aliases)=={1}
assert t.recognized_titles('I remember the beginning of that story',aliases)==set()
assert t.recognized_titles('Episode 2 A New Day',aliases)=={2}
hits=[dict(episode=i,time=stamp+delta,text=entries[i-1]['Title']) for i,stamp in enumerate([5,605,1205],1) for delta in (0,2)]
assert t.ordered_cards(hits,1800,3)
assert t.ordered_cards(hits[:-2],1800,3) is None
assert t.ordered_cards(hits+[dict(episode=2,time=680,text='A New Day'),dict(episode=2,time=682,text='A New Day')],1800,3) is None
report={}
with patch.object(t,'scan',return_value=hits),patch.object(t.sequences,'verified_join',side_effect=[600.,1200.]):
    assert t.combine(None,1800,entries,'none',report,[])==[0.,600.,1200.]
assert report['title_detection']['verified_joins']==2
try:
    with patch.object(t,'scan',return_value=hits[:-2]):
        t.combine(None,1800,entries,'none',{},[])
except ValueError:pass
else:raise AssertionError('Incomplete title-card set accepted')
print('Verified OCR title matching, complete ordered season, ambiguous cards and transition fallback')
