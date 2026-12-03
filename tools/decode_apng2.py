
import base64, struct, zlib, sys

# Read V991 page to extract b64 constants
src = open('/home/ps5/PS5-14.10-Jailbreak-Research/probes/canvas-uaf/v991-apng-official.html').read()
import re

# Extract all var assignments
vars_found = re.findall(r"var (\w+)\s*=\s*'([^']+)'", src)
print("Found vars:", [v[0] for v in vars_found])

# Decode wide2048 to understand structure
m = re.search(r"var WIDE2048\s*=\s*'([^']+)'", src)
b64 = m.group(1)
data = base64.b64decode(b64)
print('WIDE2048 total len:', len(data))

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
    print('%s  len=%d' % (ctype.decode(), length))
    if ctype == b'IHDR':
        w,h,bd,ct,comp,filt,inter = struct.unpack('>IIBBBBB', cdata)
        print('   IHDR: %dx%d bd=%d ct=%d comp=%d filt=%d inter=%d' % (w,h,bd,ct,comp,filt,inter))
    elif ctype == b'acTL':
        nf, np = struct.unpack('>II', cdata)
        print('   acTL: frames=%d plays=%d' % (nf,np))
    elif ctype == b'fcTL':
        # fcTL: sequence_number(4) width(4) height(4) x_offset(4) y_offset(4) delay_num(2) delay_den(2) dispose_op(1) blend_op(1) = 26
        sn,w,h,xo,yo,dn,dd,do_,bo = struct.unpack('>IIIIHHBB', cdata[:26])
        print('   fcTL: sn=%d %dx%d @(%d,%d) delay=%d/%d dispose=%d blend=%d' % (sn,w,h,xo,yo,dn,dd,do_,bo))
    elif ctype in (b'IDAT', b'fdAT'):
        print('   %s: %d bytes compressed' % (ctype.decode(), len(cdata)))
