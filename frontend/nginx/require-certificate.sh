#!/bin/sh
# Stops the web server with a plain reason when there is no certificate to serve. There is no plain HTTP to fall back to.
# A wrong path in .env.prod can reach here as an empty folder, which Docker Desktop makes in place of the missing file.
for file in /run/certs/tls.crt /run/certs/tls.key; do
    if [ ! -f "$file" ] || [ ! -s "$file" ]; then
        echo "No certificate: $file is not a file. Check TLS_CERT_FILE and TLS_KEY_FILE in .env.prod." >&2
        exit 1
    fi
done
