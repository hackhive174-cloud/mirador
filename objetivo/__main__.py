# Arranca el servidor objetivo: "python -m objetivo"
#   HTTP:  python -m objetivo            -> http://127.0.0.1:5000
#   HTTPS: python -m objetivo --https    -> https://127.0.0.1:5443
# Se corre con su propio entorno (.venv-objetivo), ver PRUEBAS.md.

import argparse
import datetime
import ipaddress
from pathlib import Path

from objetivo.app import app

PUERTO_HTTP = 5000
PUERTO_HTTPS = 5443
CARPETA_CERTS = Path(__file__).parent / "certs"


def certificado_autofirmado():
    """Crea (una sola vez) un certificado autofirmado para 127.0.0.1 y localhost.
    Se guarda en objetivo/certs/ (ignorado por git) y se reutiliza."""
    cert = CARPETA_CERTS / "cert.pem"
    clave = CARPETA_CERTS / "clave.pem"
    if cert.exists() and clave.exists():
        return str(cert), str(clave)

    # Import acá adentro: solo hace falta para HTTPS
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    llave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "objetivo-mirador")])
    ahora = datetime.datetime.now(datetime.timezone.utc)
    certificado = (
        x509.CertificateBuilder()
        .subject_name(nombre)
        .issuer_name(nombre)
        .public_key(llave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(ahora - datetime.timedelta(days=1))
        .not_valid_after(ahora + datetime.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName([
            x509.DNSName("localhost"),
            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
        ]), critical=False)
        # El motor confía en este certificado (ver mirador/motor/__main__.py).
        # CA=False: no sirve para firmar otros certificados, así esa confianza
        # alcanza SOLO al objetivo y no a cualquier sitio.
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, key_encipherment=True, content_commitment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=False,
            crl_sign=False, encipher_only=False, decipher_only=False,
        ), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(llave, hashes.SHA256())
    )

    CARPETA_CERTS.mkdir(exist_ok=True)
    cert.write_bytes(certificado.public_bytes(serialization.Encoding.PEM))
    clave.write_bytes(llave.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ))
    return str(cert), str(clave)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Servidor objetivo de prueba de mirador")
    parser.add_argument("--https", action="store_true", help="servir por HTTPS (certificado autofirmado)")
    parser.add_argument("--puerto", type=int, help="cambiar el puerto")
    args = parser.parse_args()

    if args.https:
        app.run(host="127.0.0.1", port=args.puerto or PUERTO_HTTPS,
                ssl_context=certificado_autofirmado())
    else:
        app.run(host="127.0.0.1", port=args.puerto or PUERTO_HTTP)
