#!/usr/bin/env python3
"""Repack a v2 Android boot image with a new kernel (existing ramdisk/dtb kept).

Usage: repack_boot.py <src_boot.img> <new_Image.gz-dtb> <out_boot.img> [--old-kernel-check]
The source image can be a raw boot partition dump padded to partition size.
"""
import struct, sys, hashlib, os

PAGE = 2048
PART_SIZE = 64 * 1024 * 1024

def ru(x, p=PAGE):
    return (x + p - 1) // p * p

def parse(d):
    assert d[:8] == b'ANDROID!', 'not an Android boot image'
    page = struct.unpack('<I', d[36:40])[0]
    ver = struct.unpack('<I', d[40:44])[0]
    assert ver == 2, f'unsupported boot header version {ver}'
    k_size = struct.unpack('<I', d[8:12])[0]
    r_size = struct.unpack('<I', d[16:20])[0]
    s_size = struct.unpack('<I', d[24:28])[0]
    rec_size = struct.unpack('<I', d[1632:1636])[0]
    hdr_size = struct.unpack('<I', d[1644:1648])[0]
    dtb_size = struct.unpack('<I', d[1648:1652])[0]
    off = page
    off_k = off; off += ru(k_size, page)
    off_r = off; off += ru(r_size, page)
    off_s = off; off += ru(s_size, page)
    off_rec = off; off += ru(rec_size, page)
    off_dtb = off; off += ru(dtb_size, page)
    return dict(page=page, ver=ver, k_size=k_size, r_size=r_size, s_size=s_size,
                rec_size=rec_size, hdr_size=hdr_size, dtb_size=dtb_size,
                off_k=off_k, off_r=off_r, off_s=off_s, off_rec=off_rec, off_dtb=off_dtb,
                end=off)

def build(src, new_kernel, out_path, keep_id=False):
    raw = open(src, 'rb').read()[:PART_SIZE]
    m = parse(raw)
    page = m['page']
    header = bytearray(raw[:page])
    ramdisk = raw[m['off_r']:m['off_r'] + m['r_size']]
    second = raw[m['off_s']:m['off_s'] + m['s_size']]
    rec = raw[m['off_rec']:m['off_rec'] + m['rec_size']]
    dtb = raw[m['off_dtb']:m['off_dtb'] + m['dtb_size']]

    # preserve/restore original id if keeping (for validation)
    old_id = bytes(raw[576:608])
    if keep_id:
        new_id = old_id
    else:
        sha = hashlib.sha1()
        sha.update(new_kernel); sha.update(ramdisk); sha.update(second)
        sha.update(rec); sha.update(dtb)
        new_id = sha.digest() + b'\0' * (32 - 20)

    # update header
    struct.pack_into('<I', header, 8, len(new_kernel))
    header[576:608] = new_id
    # ensure header trailing area (after header_size) is zero
    for i in range(m['hdr_size'], page):
        header[i] = 0

    img = bytearray(page)
    img[0:page] = header
    img += new_kernel + b'\0' * (ru(len(new_kernel), page) - len(new_kernel))
    img += ramdisk + b'\0' * (ru(len(ramdisk), page) - len(ramdisk))
    if len(second):
        img += second + b'\0' * (ru(len(second), page) - len(second))
    if len(rec):
        img += rec + b'\0' * (ru(len(rec), page) - len(rec))
    img += dtb + b'\0' * (ru(len(dtb), page) - len(dtb))
    image_end = len(img)
    # Preserve the original embedded AVB vbmeta/footer structure (same offset gap),
    # updating the footer's image size/offset to match the new boot image.
    old_footer_off = PART_SIZE - 64
    footer = bytes(raw[old_footer_off:old_footer_off + 64])
    if footer[:4] == b'AVBf':
        old_vbmeta_off = struct.unpack('>Q', footer[20:28])[0]
        old_vbmeta_size = struct.unpack('>Q', footer[28:36])[0]
        vbmeta = bytes(raw[old_vbmeta_off:old_vbmeta_off + old_vbmeta_size])
        gap = old_vbmeta_off - m['end']
        new_vbmeta_off = image_end + gap
        if new_vbmeta_off + old_vbmeta_size + 64 <= PART_SIZE:
            img += b'\0' * gap + vbmeta
            f = bytearray(footer)
            struct.pack_into('>Q', f, 12, image_end)
            struct.pack_into('>Q', f, 20, new_vbmeta_off)
            struct.pack_into('>Q', f, 28, old_vbmeta_size)
            img += b'\0' * (old_footer_off - len(img)) + bytes(f)
    assert len(img) <= PART_SIZE, f'image {len(img)} larger than partition {PART_SIZE}'
    img += b'\0' * (PART_SIZE - len(img))
    if out_path:
        open(out_path, 'wb').write(img)
    return bytes(img), m

if __name__ == '__main__':
    src, newk, out = sys.argv[1], sys.argv[2], sys.argv[3]
    keep = '--keep-id' in sys.argv
    img, m = build(src, open(newk, 'rb').read(), out, keep_id=keep)
    print(f'repacked {newk} ({os.path.getsize(newk)} bytes) -> {out} ({len(img)} bytes); m={m}')
