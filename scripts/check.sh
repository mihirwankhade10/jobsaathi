#!/usr/bin/env bash
set -euo pipefail

echo "=== 1. Ruff Lint ==="
backend/.venv/bin/ruff check backend/app || backend/.venv/Scripts/ruff.exe check backend/app

echo "=== 2. Backend Pytest Suite ==="
backend/.venv/bin/pytest backend/tests -v || backend/.venv/Scripts/pytest.exe backend/tests -v

echo "=== 3. Frontend TypeCheck, Vitest & Build ==="
cd frontend
npm test
npm run build
echo "=== ALL CHECKS PASSED ==="

