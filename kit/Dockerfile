FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
LABEL rulf.kit.assets="e886c0ea78ce2f906d4346d77f2a9708bd3e55792a8d7c1469e3d3b58009d948"
LABEL org.opencontainers.image.title="Rulf K0 Authoring Studio" \
      org.opencontainers.image.version="dp1-studio" \
      rulf.package.manifest.sha256="eb8cd17a7a0278ad0535a7825502c7c01bdeb5ebc8b4d79c209529457b398fb3"
# Populate the base interpreter's normal standard library caches. No K0 files exist yet.
RUN python3 -IS -c 'import ast,builtins,sys,subprocess,re,pathlib,tempfile,resource,platform,hashlib,importlib.util,json,typing,collections.abc'
COPY --chown=0:0 LICENSE NOTICE.md /opt/
COPY --chown=0:0 package/ /opt/rulf/
COPY --chown=0:0 builders/ /opt/builders/
RUN chmod -R a+rX,go-w /opt/rulf /opt/builders /opt/LICENSE /opt/NOTICE.md && \
    cd /opt/rulf && sha256sum --quiet -c SHA256SUMS && \
    cd /opt/builders && sha256sum --quiet -c manifest.sha256
WORKDIR /opt/builders
USER 65534:65534
HEALTHCHECK --start-period=1200s --interval=5s --timeout=3s --retries=3 CMD test -f /tmp/ready && test -S /tmp/client.sock
ENTRYPOINT ["/usr/local/bin/python3","-IBS","/opt/builders/host/server.py"]
