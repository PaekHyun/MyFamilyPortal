"""자체 서명(Self-signed) HTTPS 인증서 — 모바일 마이크·HTTPS-First 대응.

- 인증서 파일이 없으면 **자동 생성**한다(외부 도구/openssl 불필요, cryptography 사용).
- SAN에 localhost / 127.0.0.1 / 이 PC의 LAN IP 들을 넣어 여러 주소로 접속 가능.
- 저장 위치: data/certs/ (git 제외). 재생성하려면 파일을 지우고 다시 실행.

실행(main.py)에서 PORTAL_SSL=1 이면 이 모듈로 인증서를 준비해 uvicorn에 넘긴다.
"""
from __future__ import annotations

import datetime as _dt
import ipaddress
import socket

from . import config


def local_ips() -> list[str]:
    """이 PC의 LAN IPv4 주소 목록(대표 + 모든 인터페이스)."""
    ips: set[str] = set()
    # 대표 IP(외부로 나가는 경로의 로컬 IP) — 실제 연결은 하지 않는다.
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:  # noqa: BLE001
        pass
    # 호스트명으로 해석되는 IP 들
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:  # noqa: BLE001
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def ensure_cert() -> tuple[str, str]:
    """인증서/키 경로를 보장하고 (cert, key) 경로를 반환. 없으면 자동 생성."""
    config.ensure_dirs()
    cert_path = config.CERTS_DIR / "server.crt"
    key_path = config.CERTS_DIR / "server.key"
    if cert_path.exists() and key_path.exists():
        return str(cert_path), str(key_path)

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    dns = ["localhost"]
    ips = ["127.0.0.1"] + local_ips()
    san: list[x509.GeneralName] = [x509.DNSName(d) for d in dns]
    for ip in ips:
        try:
            san.append(x509.IPAddress(ipaddress.ip_address(ip)))
        except ValueError:
            pass

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "MyFamilyPortal"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "MyFamilyPortal (self-signed)"),
    ])
    now = _dt.datetime.now(_dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - _dt.timedelta(days=1))
        .not_valid_after(now + _dt.timedelta(days=3650))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )

    config.CERTS_DIR.mkdir(parents=True, exist_ok=True)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    ))
    return str(cert_path), str(key_path)
