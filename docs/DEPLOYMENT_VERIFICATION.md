# Docker deployment verification

Date: 2026-12-28. Image built from the repo root for the first time; Docker
Desktop daemon on Windows (Docker 29.10.2) was started for the check.

## Bugs found and fixed

1. The Dockerfile mounted artifacts at /app/artifacts, but ntad.config resolved
   ROOT from the installed package path inside site-packages, so the API looked
   for /usr/local/lib/python3.12/artifacts/model.joblib and returned 503
   model_not_loaded. Added NTAD_ROOT env override in src/ntad/config.py and
   ENV NTAD_ROOT=/app in the Dockerfile.
2. The container installed the latest scikit-learn (1.10.0), which could not
   unpickle the model trained with scikit-learn 1.9.1 (TypeError in __cinit__).
   Added constraints.txt pinning scikit-learn==1.9.1 (plus numpy 2.5.3,
   scipy 1.16.2, pandas 3.0.6, joblib 1.6.0) and Dockerfile uses
   pip install -c constraints.txt .

## Smoke test (docker run -p 18000:8000 -v ./artifacts:/app/artifacts:ro)

- GET /health -> {status: ok, version: 0.2.0, model_loaded: true, error: null}
- GET /api/v1/model -> 200; name isolation_forest_ema5, 54 features, threshold 0.9995
- POST /api/v1/score with 9 real Chengdu Phase 2 device rows -> HTTP 200;
  model isolation_forest_ema5, threshold 0.9995, missing cells 0, results returned
  (site scores ~0.91-0.97, alerts false).

Reproduce:

    docker build -t network-telemetry-sentinel:test .
    docker run -d --rm --name ntad-smoke -p 18000:8000 -v <repo>/artifacts:/app/artifacts:ro network-telemetry-sentinel:test
    # GET /health, /api/v1/model, POST /api/v1/score

The API serves the frozen primary 54-feature bundle only; the NetFlow candidate
is experimental and not wired into the score API. Container build does not
change model results. Unit tests remain 22/22 passing.
