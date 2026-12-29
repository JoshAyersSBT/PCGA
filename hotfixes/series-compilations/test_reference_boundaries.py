import random
import reference_boundaries as r
rng=random.Random(5)
def frame():
 return bytes(rng.randrange(20,235) for i in range(r.WIDTH*r.HEIGHT))
ref=[frame() for i in range(160)]
local=[frame() for i in range(40)]+ref[20:120]+[frame() for i in range(40)]
# Mild brightness/contrast transformation to mimic a different encode.
local=[bytes(min(255,max(0,round(x*.92+10))) for x in f) for f in local]
result=r.align(local,ref,4)
assert result and abs(result['offset']-20)<=1 and result['support']>=10,result
assert r.align([frame() for i in range(100)],ref,4) is None
print('Reference visual alignment and unrelated-image rejection passed.')
