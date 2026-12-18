Put the company TLS certificate here (never commit it):

- `fullchain.pem` — the server certificate followed by the intermediate certificate(s)
- `privkey.pem`   — the private key

Then set in `.env`: `TLS=/certs/fullchain.pem /certs/privkey.pem` and run `make prod-up`.
