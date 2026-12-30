FROM python:3.12-slim@sha256:09f7da3bc104798d0afb40bc08d23ab2da20a76130cec1f2ef170848f5d85217
LABEL org.opencontainers.image.title="Rulf K0 Workbench" \
      org.opencontainers.image.version="K0-DP1-contracts.1" \
      org.opencontainers.image.description="A local read-only view of two synthetic tasks and recorded building contracts"
COPY --chown=0:0 kit/package/ /opt/rulf/
COPY --chown=0:0 workbench/desk/ /opt/desk/
WORKDIR /opt/rulf
RUN chmod -R a+rX,go-w /opt/rulf /opt/desk
USER 65534:65534
RUN python3 -IBS /opt/rulf/rulf check
EXPOSE 8080
HEALTHCHECK --start-period=120s --interval=10s --timeout=5s --retries=3 CMD ["python3","-IBS","-c","import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=3).read()"]
ENTRYPOINT ["/usr/local/bin/python3","-IBS"]
CMD ["/opt/desk/serve.py"]
