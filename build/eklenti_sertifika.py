"""Eklenti köprüsü için yerel HTTPS sertifikası üretir (127.0.0.1 / localhost, 2 yıl).

Word eklentileri yalnızca HTTPS ile bağlanır. Bu araç sertifikayı ve anahtarı
%LOCALAPPDATA%/ARCA/DocumentStudio-NoLLM/eklenti/ altına yazar; ARCA bir sonraki
açılışta köprüyü (127.0.0.1:47321) HTTPS olarak başlatır.

Sertifikanın Windows'ta güvenilir sayılması kullanıcı onayı gerektirir; araç bunu
kendisi yapmaz, çalıştırılacak komutu yazdırır.

Kullanım:  python build/eklenti_sertifika.py      (gerekli paket: cryptography)
"""
from datetime import datetime, timedelta, timezone
import ipaddress
import os
from pathlib import Path


def main():
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
    except ImportError:
        raise SystemExit("Bu araç için 'cryptography' paketi gerekli: pip install cryptography")
    target = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ARCA" / "DocumentStudio-NoLLM" / "eklenti"
    target.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ARCA Doküman Stüdyosu yerel köprü")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=730))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                        x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    (target / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))
    (target / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    print(f"Sertifika yazıldı: {target}")
    print("Güvenilir kök olarak eklemek için (yalnızca bu kullanıcı, onay ister):")
    print(f'  certutil -user -addstore Root "{target / "cert.pem"}"')
    print("Ardından ARCA Doküman Stüdyosu'nu yeniden başlatın; köprü https://127.0.0.1:47321/api/v1 adresinde açılır.")


if __name__ == "__main__":
    main()
