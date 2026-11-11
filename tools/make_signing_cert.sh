#!/bin/bash
# 生成固定的自签代码签名证书（只做一次）。
#
# 目的：ad-hoc 签名每次重打包 CDHash 都变，TCC 的「设备控制和数据访问」授权会失效；
# 换成固定证书后，designated requirement 只认证书，重打包不再需要重新授权。
#
# 证书和私钥放在独立 keychain，密码随机生成存到 ~/.config/touchkeys/signing.pass。
set -euo pipefail

ID="${TOUCHKEYS_IDENTITY:-TouchKeys Local Signing}"
KC="${TOUCHKEYS_KEYCHAIN:-$HOME/Library/Keychains/touchkeys-signing.keychain-db}"
CONF_DIR="$HOME/.config/touchkeys"
PASS_FILE="$CONF_DIR/signing.pass"

mkdir -p "$CONF_DIR"
chmod 700 "$CONF_DIR"
if [ ! -f "$PASS_FILE" ]; then
  openssl rand -hex 24 > "$PASS_FILE"
  chmod 600 "$PASS_FILE"
fi
PASS="$(cat "$PASS_FILE")"

if security find-identity -v -p codesigning "$KC" 2>/dev/null | grep -q "$ID"; then
  echo "证书已存在: $ID"
  security find-identity -v -p codesigning "$KC"
  exit 0
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

cat > "$TMP/openssl.cnf" <<EOF
[req]
distinguished_name = dn
x509_extensions = v3
prompt = no
[dn]
CN = $ID
O = TouchKeys
[v3]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,codeSigning
subjectKeyIdentifier = hash
EOF

echo "==> 生成自签证书"
openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
  -keyout "$TMP/key.pem" -out "$TMP/cert.pem" -config "$TMP/openssl.cnf" 2>/dev/null
openssl pkcs12 -export -inkey "$TMP/key.pem" -in "$TMP/cert.pem" -out "$TMP/id.p12" \
  -name "$ID" -passout pass:"$PASS"

echo "==> 导入 keychain: $KC"
if [ ! -f "$KC" ]; then
  security create-keychain -p "$PASS" "$KC"
fi
security set-keychain-settings -lut 21600 "$KC"
security unlock-keychain -p "$PASS" "$KC"
security import "$TMP/id.p12" -k "$KC" -P "$PASS" \
  -T /usr/bin/codesign -T /usr/bin/security
# codesign 不需要每次弹窗拿私钥
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$PASS" "$KC" >/dev/null 2>&1 || true

# 加入用户搜索列表（保留已有 keychain）
EXISTING="$(security list-keychains -d user | tr -d '"' | xargs)"
# shellcheck disable=SC2086
security list-keychains -d user -s $EXISTING "$KC"

echo "==> 完成"
security find-identity -v -p codesigning "$KC"

# 自签证书要标记为受信任，codesign 才会把它算成 valid identity
if ! security find-identity -v -p codesigning "$KC" | grep -q "$ID"; then
  echo "==> 添加用户信任（trustRoot / codeSign）"
  security find-certificate -c "$ID" -p "$KC" > "$TMP/trust.pem"
  security add-trusted-cert -r trustRoot -p codeSign "$TMP/trust.pem" || true
  security find-identity -v -p codesigning "$KC"
fi
