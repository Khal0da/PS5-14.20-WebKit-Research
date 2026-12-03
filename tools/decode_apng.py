
import base64, struct, zlib, sys

# Decode wide2048 from V991 page
src = open('/home/ps5/PS5-14.10-Jailbreak-Research/probes/canvas-uaf/v991-apng-official.html').read()
import re
m = re.search(r"var WIDE2048\s*=\s*'([^']+)'", src)
b64 = m.group(1)
data = base64.b64decode(b64)
print('total len:', len(data))
print('sig:', data[:8].hex())

# Parse chunks
pos = 8
chunks = []
while pos < len(data):
    length = struct.unpack('>I', data[pos:pos+4])[0]
    ctype = data[pos+4:pos+8]
    cdata = data[pos+8:pos+8+length]
    crc = struct.unpack('>I', data[pos+8+length:pos+12+length])[0]
    chunks.append((ctype, length, cdata, crc))
    pos += 12 + length

for ctype, length, cdata, crc in chunks:
    print('%s  len=%d' % (ctype, length))
    if ctype == b'IHDR':
        w,h,bd,ct,comp,filt,inter = struct.unpack('>IIBBBBB', cdata)
        print('   IHDR: %dx%d bd=%d ct=%d' % (w,h,bd,ct))
    elif ctype == b'acTL':
        nf, np = struct.unpack('>II', cdata)
        print('   acTL: frames=%d plays=%d' % (nf,np))
    elif ctype == b'fcTL':
        sn,w,h,xo,yo,dn,dd,do_,bo = struct.unpack('>IIIIHHBB', cdata)
        print('   fcTL: sn=%d %dx%d @(%d,%d) delay=%d/%d dispose=%d blend=%d' % (sn,w,h,xo,yo,dn,dd,do_,bo))
    elif ctype in (b'IDAT', b'fdAT'):
        print('   %s: %d bytes compressed' % (ctype, len(cdata)))
