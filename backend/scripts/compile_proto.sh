#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PROTO_DIR="${BACKEND_DIR}/app/proto"
OUT_DIR="${BACKEND_DIR}/app/grpc_gen"

echo "Compiling Labrynn Protocol Buffers..."
echo "Source: ${PROTO_DIR}"
echo "Target: ${OUT_DIR}"

mkdir -p "${OUT_DIR}"

python3 -m grpc_tools.protoc \
  -I"${PROTO_DIR}" \
  --python_out="${OUT_DIR}" \
  --grpc_python_out="${OUT_DIR}" \
  "${PROTO_DIR}/labrynn/common/v1/common.proto" \
  "${PROTO_DIR}/labrynn/sandbox/v1/sandbox.proto" \
  "${PROTO_DIR}/labrynn/fact_checker/v1/fact_checker.proto" \
  "${PROTO_DIR}/labrynn/dataset_foundry/v1/dataset_foundry.proto" \
  "${PROTO_DIR}/labrynn/socratic/v1/socratic.proto" \
  "${PROTO_DIR}/labrynn/orchestrator/v1/orchestrator.proto"

# Ensure all subdirectories in grpc_gen have __init__.py for clean Python module imports
touch "${OUT_DIR}/__init__.py"
find "${OUT_DIR}" -type d -exec touch {}/__init__.py \;

# Fix relative imports in generated grpc files if needed for Python module resolution
python3 -c "
import os
import re

out_dir = '${OUT_DIR}'
for root, _, files in os.walk(out_dir):
    for f in files:
        if f.endswith('_pb2_grpc.py'):
            filepath = os.path.join(root, f)
            with open(filepath, 'r') as fp:
                content = fp.read()
            # Replace absolute proto imports like 'import labrynn...' with 'from app.grpc_gen import labrynn...'
            updated = re.sub(r'from labrynn\.', r'from app.grpc_gen.labrynn.', content)
            updated = re.sub(r'import labrynn\.', r'from app.grpc_gen import labrynn.', updated)
            with open(filepath, 'w') as fp:
                fp.write(updated)
        elif f.endswith('_pb2.py'):
            filepath = os.path.join(root, f)
            with open(filepath, 'r') as fp:
                content = fp.read()
            updated = re.sub(r'from labrynn\.', r'from app.grpc_gen.labrynn.', content)
            with open(filepath, 'w') as fp:
                fp.write(updated)
"

echo "Proto compilation completed successfully!"
