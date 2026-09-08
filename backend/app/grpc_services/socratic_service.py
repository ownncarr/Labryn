import grpc

from app.engines.socratic_engine import SocraticInquiryEngine
from app.grpc_gen.labrynn.socratic.v1 import socratic_pb2, socratic_pb2_grpc


class SocraticGrpcService(socratic_pb2_grpc.SocraticServiceServicer):
    """gRPC Service implementation of the Labrynn Socratic Thinking Partner Engine."""

    async def GenerateFraming(
        self,
        request: socratic_pb2.FramingRequest,
        context,
    ) -> socratic_pb2.FramingResponse:
        dataset_profile = (
            {"columns": [{"name": f} for f in request.available_features]}
            if request.available_features
            else None
        )

        framing = SocraticInquiryEngine.generate_socratic_framing(
            objective=request.objective,
            dataset_profile=dataset_profile,
            scientist_intuition=request.scientist_intuition or None,
        )

        questions_proto = [
            socratic_pb2.SocraticQuestionProto(
                id=q.id,
                category=q.category,
                question=q.question,
                rationale=q.rationale,
                suggested_options=q.suggested_options,
            )
            for q in framing.questions
        ]

        return socratic_pb2.FramingResponse(
            session_id=framing.session_id,
            objective=framing.objective,
            questions=questions_proto,
            recommended_focus=framing.recommended_focus,
        )

    async def ChallengeHypothesis(
        self,
        request: socratic_pb2.HypothesisChallengeRequest,
        context,
    ) -> socratic_pb2.HypothesisChallengeResponse:
        dataset_profile = (
            {"columns": [{"name": f} for f in request.dataset_features]}
            if request.dataset_features
            else None
        )

        challenge = SocraticInquiryEngine.challenge_hypothesis(
            statement=request.primary_hypothesis,
            dataset_profile=dataset_profile,
        )

        competing_proto = [
            socratic_pb2.CompetingHypothesisProto(
                id=c.id,
                name=c.name,
                statement=c.statement,
                underlying_mechanism=c.underlying_mechanism,
                risk_of_false_attribution=c.risk_of_false_attribution,
                falsification_test=c.falsification_test,
            )
            for c in challenge.competing_hypotheses
        ]

        return socratic_pb2.HypothesisChallengeResponse(
            primary_hypothesis=challenge.primary_hypothesis,
            credibility_verdict=challenge.credibility_verdict,
            critical_vulnerabilities=challenge.critical_vulnerabilities,
            competing_hypotheses=competing_proto,
            recommended_discrimination_experiment=challenge.discrimination_experiment,
        )
