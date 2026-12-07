#!/usr/bin/env python3
"""Offline signing only. Never copy a private signing key to Veyra or firmware."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from app.firmware_package import HARDWARE, SLOT_SIZE, validate_image

parser = argparse.ArgumentParser(description=__doc__)
sub = parser.add_subparsers(dest='command', required=True)
header = sub.add_parser('header', help='Embed an existing PUBLIC key')
header.add_argument('--public-key', type=Path, required=True)
header.add_argument('--output', type=Path, required=True)
pack = sub.add_parser('pack', help='Sign a built application (never a merged image)')
pack.add_argument('--private-key', type=Path, required=True)
pack.add_argument('--image', type=Path, required=True)
pack.add_argument('--output', type=Path, required=True)
pack.add_argument('--valid-days', type=int, default=30)
args = parser.parse_args()
if args.command == 'header':
    pem = args.public_key.read_bytes()
    key = serialization.load_pem_public_key(pem)
    if not isinstance(key, rsa.RSAPublicKey) or key.key_size != 3072:
        parser.error('RSA-3072 public key required')
    args.output.write_text('#pragma once\n#define VEYRA_OTA_PUBLIC_KEY R"OTAKEY(' + pem.decode('ascii') + ')OTAKEY"\n')
else:
    if not 1 <= args.valid_days <= 365:
        parser.error('valid-days must be 1..365')
    image = args.image.read_bytes()
    validate_image(image)
    if len(image) > SLOT_SIZE:
        parser.error('Image exceeds OTA slot')
    versions = re.findall(rb'VEYRA_OTA_ID:' + HARDWARE.encode() + rb':([1-9][0-9]{0,9}):\x00', image)
    if len(versions) != 1 or int(versions[0]) > 2147483647:
        parser.error('Exactly one enabled OTA build identity required')
    key = serialization.load_pem_private_key(args.private_key.read_bytes(), password=None)
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size != 3072:
        parser.error('RSA-3072 private key required')
    public_pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    if public_pem not in image:
        parser.error('Image must embed the matching signing public key')
    manifest = f'veyra-ota-v1\n{HARDWARE}\n{int(versions[0])}\n{len(image)}\n{hashlib.sha256(image).hexdigest()}\n{int(time.time()) + args.valid_days * 86400}\n'
    signature = key.sign(manifest.encode('ascii'), padding.PKCS1v15(), hashes.SHA256()).hex()
    metadata = json.dumps(dict(manifest=manifest, signature=signature), separators=(',', ':')).encode()
    with args.output.open('xb') as output:
        output.write(len(metadata).to_bytes(4, 'big') + metadata + image)
    print(f'Signed version {int(versions[0])}: {len(image)} bytes → {args.output}')
