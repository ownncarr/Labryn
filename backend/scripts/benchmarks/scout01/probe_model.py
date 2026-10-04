"""Is the model REAL? describe_active_model() has reported is_mock:false on a
mocked client, so the only admissible proof is a nonce coming back."""
import sys, uuid
sys.path.insert(0, ".")
from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
from app.engines.llm_factory import describe_active_model

nonce = uuid.uuid4().hex[:8]
print("CLAIMED:", describe_active_model())
with turn_scope("scout_probe") as scope:
    res = LabrynnLLM(scope=scope, temperature=0.0).complete(
        PromptPlan(stable=["Reply with exactly the token you are given, nothing else."],
                   volatile=[f"Token: PONG-{nonce}"]),
        schema={"type": "object", "additionalProperties": False,
                "properties": {"token": {"type": "string"}}, "required": ["token"]},
        budget=Budget(max_total_tokens=400, max_calls=1, scope=scope),
    )
print("OK:", res.ok, "REASON:", res.reason)
got = (res.data or {}).get("token") if isinstance(res.data, dict) else None
print("EXPECT:", f"PONG-{nonce}", "GOT:", got)
print("LIVE:" , got == f"PONG-{nonce}")
