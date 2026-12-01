# A deliberately broken release, for the rollback demonstration of Lab 9 only; it is built
# locally and never published. It starts the application on another port, so the health
# check on port 8000 never succeeds, like a release that cannot become ready.
#   docker build -f deploy/broken.Dockerfile --build-arg BASE=0.4.0-dev.174 \
#     -t ghcr.io/ceciliagalvaoo/hospital-devops:0.4.0-broken deploy
ARG BASE=0.4.0-dev.174
FROM ghcr.io/ceciliagalvaoo/hospital-devops:${BASE}
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "9000"]
