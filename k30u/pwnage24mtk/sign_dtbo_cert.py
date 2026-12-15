#!/usr/bin/env python3
"""Update the MTK SBC cert2 hashes of a cezanne dtbo partition.

The dtbo partition layout (stock cezanne) is:
  0x00000        dt_table_header (32 bytes) + dt_table_entry + dtb
  0x169a0        cert1 part_hdr_t + cert1 DER
  0x17250        cert2 part_hdr_t + cert2 DER
  0x18000        AVB vbmeta (unsigned, hash descriptor)
  0x1ffffc0      AVB footer

The SBC certificate hashes cover:
  image header hash = sha256(file[0:32])          (dt_table_header)
  image hash        = sha256(file[32:0x169a0])    (entry + dtb + 16-byte pad)

This is the same idea as the pwnage24mtk sign_mtk_cert.py fake-cert trick,
but the targets above differ from a part_hdr image (part header is 512 bytes
and the data starts after the header; here the "header" is 32 bytes and the
data begins at offset 32 with 92544 bytes).
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sign_mtk_cert as smc

CERT1_OFF = 0x169a0
CERT2_OFF = 0x17250
DTBO_HDR_SIZE = 32
DTBO_IMG_END = 0x169a0  # cert1 offset: end of the SBC-hashed image data


def update(stock_full_path, dtb_path, legacy, out_path):
    img = bytearray(Path(stock_full_path).read_bytes())
    dtb = Path(dtb_path).read_bytes()
    # stock dtbo: dt_table_header(32) + dt_table_entry(32) + dtb at 64
    dt_size, dt_off = struct.unpack_from('>II', img, 32)
    if dt_off != 64:
        raise SystemExit(f'unexpected dt offset {dt_off:#x}')
    if len(dtb) != dt_size:
        raise SystemExit(f'dtb size changed ({len(dtb)} != {dt_size}); '
                         'this simple patcher keeps the entry/header unchanged')
    img[dt_off:dt_off + dt_size] = dtb

    c_hdr = smc.PartHdr.parse_from_bytes(bytes(img), CERT2_OFF)
    if c_hdr.name != 'cert2':
        raise SystemExit(f'cert2 not found at {CERT2_OFF:#x}, got {c_hdr.name!r}')
    c_blob_off = CERT2_OFF + 512
    der = bytes(img[c_blob_off:c_blob_off + c_hdr.dsize])

    header_hash = hashlib.sha256(bytes(img[0:DTBO_HDR_SIZE])).digest()
    image_hash = hashlib.sha256(bytes(img[DTBO_HDR_SIZE:DTBO_IMG_END])).digest()
    print('new header hash:', header_hash.hex())
    print('new image  hash:', image_hash.hex())

    override = smc.build_hash_override_block(header_hash, image_hash)
    prefix = b''
    if legacy:
        orig_der, rel = smc.find_original_cert2_der(der)
        print(f'legacy: original cert2 SEQUENCE at {rel:#x}, {len(orig_der)} bytes')
        prefix = smc.build_bitstring_tlv(orig_der)
    new_blob = prefix + override + der

    # In-place replacement: the cert2 region grows into the zero gap before
    # the AVB vbmeta at 0x18000.  Do NOT shift the rest of the partition.
    new_padded = smc.roundup(len(new_blob), c_hdr.align_sz)
    end = c_blob_off + new_padded
    if end > len(img) or end > 0x18000:
        raise SystemExit(f'cert2 growth would overrun AVB vbmeta ({end:#x})')
    out = bytearray(img)
    out[c_blob_off:end] = new_blob + b'\x00' * (new_padded - len(new_blob))
    struct.pack_into('<I', out, CERT2_OFF + 4, len(new_blob))

    Path(out_path).write_bytes(bytes(out))
    print(f'wrote {out_path} ({len(out)} bytes), cert2 dsize {len(new_blob)}, '
          f'legacy={legacy}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stock', required=True, help='full 32MB stock dtbo partition image')
    ap.add_argument('--dtb', required=True, help='modified dtb (same size as stock dtb)')
    ap.add_argument('--legacy', action='store_true', help='old V5/V6 bypass_mode=1 layout')
    ap.add_argument('-o', '--out', required=True)
    a = ap.parse_args()
    update(a.stock, a.dtb, a.legacy, a.out)


if __name__ == '__main__':
    main()
