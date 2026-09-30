"""Score a BLADE submission through OpenRouter.

Usage:
    score_openrouter.py <submission.json> <out_dir> [model]
"""
import os
import pathlib
import sys

sys.path.insert(0, os.getcwd())

HERE = pathlib.Path(__file__).resolve().parent
os.environ.setdefault("LLM_CONFIG_PATH", str(HERE / "llm_config.yml"))

from openai import AzureOpenAI, OpenAI
import blade_bench.llms.textgen_openai as textgen_openai


def _patched_init(self, config, cache_dir=None):
    super(textgen_openai.OpenAITextGenerator, self).__init__(config, cache_dir=cache_dir)
    self.config = config
    if self.config.api_key_env_name is None:
        raise ValueError("OpenAI API key environment is not set")
    self.api_key = os.environ.get(self.config.api_key_env_name)
    if self.api_key is None:
        raise ValueError(
            f"OpenAI API key from {self.config.api_key_env_name} is not set"
        )
    if config.provider == "openai":
        self.client = OpenAI(
            api_key=self.api_key,
            organization=self.config.organization,
            base_url=self.config.api_base,
        )
    else:
        self.client = AzureOpenAI(
            api_key=self.api_key,
            api_version=self.config.api_version,
            azure_endpoint=self.config.api_base,
            organization=self.config.organization,
            azure_deployment=self.config.deployment,
        )


textgen_openai.OpenAITextGenerator.__init__ = _patched_init

from blade_bench.data.datamodel import TransformDataReturn  # noqa: F401,E402
from blade_bench.baselines.config import EvalConfig, LLMConfig  # noqa: E402
from blade_bench.eval.evaluator import run_eval_on_analyses  # noqa: E402


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    model = sys.argv[3] if len(sys.argv) > 3 else "gpt-oss-20b"
    run_eval_on_analyses(
        EvalConfig(
            dataset_submission_path=sys.argv[1],
            llm_eval=LLMConfig(provider="openai", model=model),
            output_dir=sys.argv[2],
        )
    )
    print("wrote", pathlib.Path(sys.argv[2]) / "eval_metrics.json")


if __name__ == "__main__":
    main()
