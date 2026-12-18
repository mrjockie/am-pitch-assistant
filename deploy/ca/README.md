# Corporate root certificates (optional)

If the server reaches the internet through a TLS-inspecting corporate proxy, the image builds
(pip, npm) and the Claude API calls fail with "certificate verify failed". Fix: copy your
company's root CA certificate(s) here, PEM format, file name ending in `.crt`
(e.g. `telkomsel-root-ca.crt`), then rebuild with `make prod-up`.

Both images trust every `*.crt` in this folder, in addition to the public roots.
The `.crt` files are git-ignored. Leave the folder empty if you have no such proxy.
