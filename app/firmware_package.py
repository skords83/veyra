"""Versioned offline-signed package. The private key never belongs on the server."""
import hashlib
import json
import re
import struct
import time

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

HARDWARE = 'waveshare-esp32s3-touch-lcd-7-16m-v1'
SLOT_SIZE = 0x7F0000
MAX_PACKAGE = SLOT_SIZE + 4096


def parse_manifest(manifest):
    fields = manifest.split('\n')
    if len(fields) != 7 or fields[0] != 'veyra-ota-v1' or fields[1] != HARDWARE or fields[6] != '':
        raise ValueError('Unbekanntes Paketformat oder Hardwareziel')
    if any(not re.fullmatch(r'[1-9][0-9]{0,9}', fields[n]) for n in (2, 3, 5)):
        raise ValueError('Ungültige Versions-, Größen- oder Zeitangabe')
    version, size, expires = (int(fields[n]) for n in (2, 3, 5))
    if version > 2147483647 or not 288 <= size <= SLOT_SIZE or expires <= time.time():
        raise ValueError('Paket abgelaufen, zu groß oder Version ungültig')
    if not re.fullmatch('[0-9a-f]{64}', fields[4]):
        raise ValueError('Ungültiger SHA-256')
    return dict(hardware=fields[1], version=version, size=size, sha256=fields[4], expires=expires)


def verify_signature(manifest, signature, public_pem):
    key = serialization.load_pem_public_key(public_pem)
    if not isinstance(key, rsa.RSAPublicKey) or key.key_size != 3072:
        raise ValueError('RSA-3072-Prüfschlüssel erforderlich')
    if not re.fullmatch('[0-9a-f]{768}', signature):
        raise ValueError('Ungültiges Signaturformat')
    key.verify(bytes.fromhex(signature), manifest.encode('ascii'), padding.PKCS1v15(), hashes.SHA256())


def validate_image(image):
    # ESP32-S3 application, not a merged flash/bootloader image.
    if len(image) < 288 or image[0] != 0xE9 or not 1 <= image[1] <= 16:
        raise ValueError('Kein ESP-Anwendungsimage')
    if int.from_bytes(image[12:14], 'little') != 9 or image[32:36] != b'\x32\x54\xcd\xab':
        raise ValueError('Kein ESP32-S3-Anwendungsimage')
    offset, checksum = 24, 0xEF
    for _ in range(image[1]):
        if offset + 8 > len(image):
            raise ValueError('Abgeschnittenes Segment')
        size = struct.unpack_from('<I', image, offset + 4)[0]
        offset += 8
        if offset + size > len(image):
            raise ValueError('Abgeschnittenes Image')
        for byte in image[offset:offset + size]:
            checksum ^= byte
        offset += size
    checksum_at = (offset // 16 + 1) * 16 - 1
    end = checksum_at + 1
    if end > len(image) or image[checksum_at] != checksum:
        raise ValueError('Image-Prüfsumme ungültig')
    if image[23] != 1 or len(image) != end + 32 or hashlib.sha256(image[:end]).digest() != image[end:]:
        raise ValueError('Image-Digest oder Länge ungültig')


def unpack_package(package, public_pem):
    if len(package) < 4 or len(package) > MAX_PACKAGE:
        raise ValueError('Paketgröße ungültig')
    length = int.from_bytes(package[:4], 'big')
    if not 1 <= length <= 2048 or len(package) < 4 + length:
        raise ValueError('Paketkopf ungültig')
    header = json.loads(package[4:4 + length])
    if set(header) != {'manifest', 'signature'}:
        raise ValueError('Paketkopf ungültig')
    metadata = parse_manifest(header['manifest'])
    verify_signature(header['manifest'], header['signature'], public_pem)
    image = package[4 + length:]
    if len(image) != metadata['size'] or hashlib.sha256(image).hexdigest() != metadata['sha256']:
        raise ValueError('Firmwaregröße oder SHA-256 stimmt nicht')
    validate_image(image)
    markers = re.findall(rb'VEYRA_OTA_ID:' + HARDWARE.encode() + rb':([1-9][0-9]{0,9}):\x00', image)
    if markers != [str(metadata['version']).encode()]:
        raise ValueError('Build-Identität stimmt nicht mit signierter Version überein')
    return header, metadata, image
