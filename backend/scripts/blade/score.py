"""Score a BLADE submission JSON. Usage: score.py <submission.json> <out_dir>"""
import os, sys, pathlib
os.environ["LLM_CONFIG_PATH"] = r"C:/bladework/cfg/llm_config.yml"

# The OpenRouter key lives with Labrynn; blade-bench reads it from the env.
env = pathlib.Path(r"C:/Users/Admin/Desktop/Onkar/Labryn/backend/.env")
for line in env.read_text(encoding="utf-8").splitlines():
    if line.startswith("OPENROUTER_API_KEY="):
        os.environ["OPENROUTER_API_KEY"] = line.split("=", 1)[1].strip()

# The notebook kernel pickles this class from its own __main__; unpickling here
# needs the name present in THIS __main__ too.
from blade_bench.data.datamodel import TransformDataReturn  # noqa: F401
from blade_bench.baselines.config import EvalConfig, LLMConfig
from blade_bench.eval.evaluator import run_eval_on_analyses

sub, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
run_eval_on_analyses(EvalConfig(
    dataset_submission_path=sub,
    llm_eval=LLMConfig(provider="openai", model="gpt-oss-120b"),
    output_dir=out,
))
print("wrote", os.path.join(out, "eval_metrics.json"))
