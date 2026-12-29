import random
from pathlib import Path
from unittest.mock import patch
import sequence_boundaries as detector

rng=random.Random(93)
period=4800
count=5
values=[rng.getrandbits(32) for _ in range(period*count)]
opening=[rng.getrandbits(32) for _ in range(160)]
closing=[rng.getrandbits(32) for _ in range(160)]
for i in range(count):
    for offset,motif in ((200,opening),(4270,closing)):
        start=i*period+offset
        values[start:start+len(motif)]=motif
duration=len(values)*detector.HOP
families=detector.describe(values,duration,count)
pairs=detector.plausible_pairs(families,duration,count)
assert pairs, families
starts=[i*period*detector.HOP for i in range(count)]
report={}
with patch.object(detector,'extract_audio',return_value=values), patch.object(detector,'corroborate_visual',return_value=True), patch.object(detector,'verified_join',side_effect=starts[1:]):
    assert detector.detect(Path('unused'),duration,count,report)==starts
assert report['sequence_detection']['verified_joins']==count-1
with patch.object(detector,'extract_audio',return_value=values), patch.object(detector,'corroborate_visual',return_value=True), patch.object(detector,'verified_join',return_value=None):
    try:detector.detect(Path('unused'),duration,count,{})
    except ValueError:pass
    else:raise AssertionError('Ambiguous joins accepted')
assert detector.transition_intervals('black_start:1 black_end:2 black_duration:1\nsilence_end: 2 | silence_duration: 1',10,10)==[(11.0,12.0)]
print('Repeated opening/closing detection, full-season pairing, and ambiguous-transition rejection passed.')
