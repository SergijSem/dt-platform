#!/bin/sh
# Навчальний центр сертифікації: корінь, брокер і клієнти.
set -e
export MSYS_NO_PATHCONV=1
export OPENSSL_CONF="$(cygpath -w "$PWD/security/openssl.cnf")"

mkdir -p platform/certs
cd platform/certs

key() {
    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 \
        -out "$1.key" 2>/dev/null
}

issue() {
    key "$1"
    openssl req -new -key "$1.key" \
        -subj "/O=PZKS lab/CN=$2" -out "$1.csr"
    printf '%s\n' "$3" > ext.cnf
    openssl x509 -req -in "$1.csr" -CA ca.crt -CAkey ca.key \
        -CAcreateserial -sha256 -days 365 -extfile ext.cnf \
        -out "$1.crt"
}

key ca
openssl req -x509 -new -key ca.key -sha256 -days 365 \
    -subj "/O=PZKS lab/CN=dt-lab-ca" -out ca.crt \
    -addext "basicConstraints=critical,CA:TRUE" \
    -addext "keyUsage=critical,keyCertSign,cRLSign"

issue server mosquitto "subjectAltName=DNS:mosquitto,DNS:localhost
extendedKeyUsage=serverAuth"

for name in pump-1 pump-2 verifier ditto; do
    issue "$name" "$name" "extendedKeyUsage=clientAuth"
done

rm -f ./*.csr ext.cnf
echo "Сертифікати створено."
