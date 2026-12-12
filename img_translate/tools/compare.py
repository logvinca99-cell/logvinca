import sys,os
from PIL import Image
src,out,dst=sys.argv[1:4]; names=sys.argv[4:]
for n in names:
    a=Image.open(os.path.join(src,n)).convert('RGB'); b=Image.open(os.path.join(out,os.path.splitext(n)[0]+'.jpg'))
    W=a.width+b.width+10; c=Image.new('RGB',(W,max(a.height,b.height)),'white'); c.paste(a,(0,0)); c.paste(b,(a.width+10,0))
    if c.width>1400: c=c.resize((1400,int(c.height*1400/c.width)))
    c.save(os.path.join(dst,'cmp_'+os.path.splitext(n)[0]+'.jpg'),quality=85)
