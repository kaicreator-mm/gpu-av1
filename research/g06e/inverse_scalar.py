"""Scalar normative reference for development, NOT independent held-out oracle."""
COS=[4096,4095,4091,4085,4076,4065,4052,4036,4017,3996,3973,3948,3920,3889,3857,3822,3784,3745,3703,3659,3612,3564,3513,3461,3406,3349,3290,3229,3166,3102,3035,2967,2896,2824,2751,2675,2598,2520,2440,2359,2276,2191,2106,2019,1931,1842,1751,1660,1567,1474,1380,1285,1189,1092,995,897,799,700,601,501,401,301,201,101,0]
DC=[4,8,8,9,10,11,12,12,13,14,15,16,17,18,19,19,20,21,22,23,24,25,26,26,27,28,29,30,31,32,32,33,34,35,36,37,38,38,39,40,41,42,43,43,44,45,46,47,48,48,49,50,51,52,53,53,54,55,56,57,57,58,59,60,61,62,62,63,64,65,66,66,67,68,69,70,70,71,72,73,74,74,75,76,77,78,78,79,80,81,81,82,83,84,85,85,87,88,90,92,93,95,96,98,99,101,102,104,105,107,108,110,111,113,114,116,117,118,120,121,123,125,127,129,131,134,136,138,140,142,144,146,148,150,152,154,156,158,161,164,166,169,172,174,177,180,182,185,187,190,192,195,199,202,205,208,211,214,217,220,223,226,230,233,237,240,243,247,250,253,257,261,265,269,272,276,280,284,288,292,296,300,304,309,313,317,322,326,330,335,340,344,349,354,359,364,369,374,379,384,389,395,400,406,411,417,423,429,435,441,447,454,461,467,475,482,489,497,505,513,522,530,539,549,559,569,579,590,602,614,626,640,654,668,684,700,717,736,755,775,796,819,843,869,896,925,955,988,1022,1058,1098,1139,1184,1232,1282,1336]
AC=[4,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80,81,82,83,84,85,86,87,88,89,90,91,92,93,94,95,96,97,98,99,100,101,102,104,106,108,110,112,114,116,118,120,122,124,126,128,130,132,134,136,138,140,142,144,146,148,150,152,155,158,161,164,167,170,173,176,179,182,185,188,191,194,197,200,203,207,211,215,219,223,227,231,235,239,243,247,251,255,260,265,270,275,280,285,290,295,300,305,311,317,323,329,335,341,347,353,359,366,373,380,387,394,401,408,416,424,432,440,448,456,465,474,483,492,501,510,520,530,540,550,560,571,582,593,604,615,627,639,651,663,676,689,702,715,729,743,757,771,786,801,816,832,848,864,881,898,915,933,951,969,988,1007,1026,1046,1066,1087,1108,1129,1151,1173,1196,1219,1243,1267,1292,1317,1343,1369,1396,1423,1451,1479,1508,1537,1567,1597,1628,1660,1692,1725,1759,1793,1828]
def rnd(x,n):return (x+2**(n-1))//2**n if n else x
def clip(x):return min(32767,max(-32768,x))
def rev(n,i):return int(f'{i:0{n}b}'[::-1],2)
def cos(a):
    a%=256
    if a>128:a=256-a
    return COS[a] if a<=64 else -COS[128-a]
class InvalidArithmetic(Exception):
    pass
def operations(n):
    # Each stage is its own ordered list; tuple B angle or H with None.
    def b(a,c,angle,flip):return (a,c,angle,flip)
    def h(a,c,flip):return (a,c,None,flip)
    return [
        (2,[b(32+i,63-i,63-4*rev(4,i),0) for i in range(16)] if n==6 else []),
        (3,[b(16+i,31-i,6+8*rev(3,7-i),0) for i in range(8)] if n>=5 else []),
        (4,[h(32+2*i,33+2*i,i%2) for i in range(16)] if n==6 else []),
        (5,[b(8+i,15-i,12+16*rev(2,3-i),0) for i in range(4)] if n>=4 else []),
        (6,[h(16+2*i,17+2*i,i%2) for i in range(8)] if n>=5 else []),
        (7,[b(62-4*i-j,33+4*i+j,60-16*rev(2,i)+64*j,1) for i in range(4) for j in range(2)] if n==6 else []),
        (8,[b(4+i,7-i,56-32*i,0) for i in range(2)] if n>=3 else []),
        (9,[h(8+2*i,9+2*i,i%2) for i in range(4)] if n>=4 else []),
        (10,[b(30-4*i-j,17+4*i+j,24+64*j+32*(1-i),1) for i in range(2) for j in range(2)] if n>=5 else []),
        (11,[h(32+4*i+j,35+4*i-j,i%2) for i in range(8) for j in range(2)] if n==6 else []),
        (12,[b(2*i,2*i+1,32+16*i,1-i) for i in range(2)]),
        (13,[h(4+2*i,5+2*i,i) for i in range(2)] if n>=3 else []),
        (14,[b(14-i,9+i,48+64*i,1) for i in range(2)] if n>=4 else []),
        (15,[h(16+4*i+j,19+4*i-j,i%2) for i in range(4) for j in range(2)] if n>=5 else []),
        (16,[b(61-8*i-j,34+8*i+j,56-32*i+64*(j//2),1) for i in range(2) for j in range(4)] if n==6 else []),
        (17,[h(i,3-i,0) for i in range(2)]),
        (18,[b(6,5,32,1)] if n>=3 else []),
        (19,[h(8+4*i+j,11+4*i-j,i) for i in range(2) for j in range(2)] if n>=4 else []),
        (20,[b(29-i,18+i,48+64*(i//2),1) for i in range(4)] if n>=5 else []),
        (21,[h(32+8*i+j,39+8*i-j,i%2) for i in range(4) for j in range(4)] if n==6 else []),
        (22,[h(i,7-i,0) for i in range(4)] if n>=3 else []),
        (23,[b(13-i,10+i,32,1) for i in range(2)] if n>=4 else []),
        (24,[h(16+8*i+j,23+8*i-j,i) for i in range(2) for j in range(4)] if n>=5 else []),
        (25,[b(59-i,36+i,48 if i<4 else 112,1) for i in range(8)] if n==6 else []),
        (26,[h(i,15-i,0) for i in range(8)] if n>=4 else []),
        (27,[b(27-i,20+i,32,1) for i in range(4)] if n>=5 else []),
        (28,[z for i in range(8) for z in (h(32+i,47-i,0),h(48+i,63-i,1))] if n==6 else []),
        (29,[h(i,31-i,0) for i in range(16)] if n>=5 else []),
        (30,[b(55-i,40+i,32,1) for i in range(8)] if n==6 else []),
        (31,[h(i,63-i,0) for i in range(32)] if n==6 else [])]
OPS={n:operations(n) for n in range(2,7)}
def transform(v,trace=None):
    n=len(v).bit_length()-1;t=[v[rev(n,i)] for i in range(len(v))]
    if trace is not None:trace.append(dict(stage=1,operation=0,values=t[:]))
    for stage,ops in OPS[n]:
        for i,(a,b,angle,flip) in enumerate(ops):
            if angle is None:
                if flip:a,b=b,a
                x,y=t[a],t[b];t[a],t[b]=clip(x+y),clip(x-y)
            else:
                x,y=t[a],t[b];c,s=cos(angle),cos(angle-64)
                z=[rnd(x*c-y*s,12),rnd(x*s+y*c,12)]
                for k,val in enumerate(z):
                    if not -32768<=val<=32767:raise InvalidArithmetic(stage,i,k)
                t[a],t[b]=z[flip],z[1-flip]
            if trace is not None:trace.append(dict(stage=stage,operation=i,values=t[:]))
    return t
def inverse(block):
    n,q,coeff,pred=block['size'],block['qindex'],block['coeff'],block['prediction'];tw=min(n,32)
    deq=[clip((-1 if v<0 else 1)*((abs(v*(DC[q] if i==0 else AC[q]))&0xffffff)//(4 if n==64 else 2 if n==32 else 1))) for i,v in enumerate(coeff)]
    m=[]
    for i in range(n):
        try:m.append([clip(rnd(x,0 if n==4 else 1 if n==8 else 2)) for x in transform([deq[i*tw+j] if i<tw and j<tw else 0 for j in range(n)])])
        except InvalidArithmetic as e:return dict(ordinal=block['ordinal'],status='NONCONFORMING_ARITHMETIC',axis='row',vector=i,stage=e.args[0],operation=e.args[1],component=e.args[2])
    cols=[]
    for i in range(n):
        try:cols.append([rnd(x,4) for x in transform([row[i] for row in m])])
        except InvalidArithmetic as e:return dict(ordinal=block['ordinal'],status='NONCONFORMING_ARITHMETIC',axis='column',vector=i,stage=e.args[0],operation=e.args[1],component=e.args[2])
    res=[cols[j][i] for i in range(n) for j in range(n)]
    assert all(-16384<=x<=16383 for x in res)
    return dict(ordinal=block['ordinal'],status='OK',dequant=deq,residual=res,recon=[min(255,max(0,p+x)) for p,x in zip(pred,res)])
