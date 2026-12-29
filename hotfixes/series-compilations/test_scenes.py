import scene_boundaries as s
import dialogue_boundaries as d

scan=dict(after_episode=1,lo=590,hi=610,scenes=[dict(time=597.5,score=22),dict(time=605,score=9)],
          black=[(597,598)],quiet=[(597.1,598.2)],keyframes=[597.5,600,603])
points=s.candidate_points(scan)
assert points[0]['black_silent_interval']==[597.1,598]
anchors=dict(lo=594,hi=601,terminal_anchor=True,initial_anchor=True)
assert s.verify_candidate(points,anchors)['keyframe']==597.5
assert s.verify_candidate(points,dict(anchors,terminal_anchor=False)) is None
ambiguous=points+[dict(time=599,scene_score=25,silent=True,audio_edge=True,keyframe=None)]
assert s.verify_candidate(ambiguous,anchors) is None
assert len(s.path_rank([points,[dict(time=1200,weight=9)]],1800))==2
words=[d.word_hash(f'word{i}') for i in range(100)]
other=[d.word_hash(f'token{i}') for i in range(100)]
windows=[dict(start=590,length=20,words=[[w,595+i*.3,595+i*.3+.2,.95] for i,w in enumerate(words[-6:])]+
         [[w,603+i*.3,603+i*.3+.2,.95] for i,w in enumerate(other[:6])])]
ref=dict(episodes=[dict(words=words),dict(words=other)])
narrow=s.tighten_range(dict(after_episode=1,lo=590,hi=610),windows,ref)
assert narrow['lo']>595 and narrow['hi']==603 and narrow['terminal_anchor'] and narrow['initial_anchor'],narrow
print('Scene ranking, unique transition verification, ambiguous cut rejection and dialogue refinement passed.')
