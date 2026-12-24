"""Les noms d'attributs, a un seul endroit.

`gen_ai.*` suit les conventions OpenTelemetry pour l'IA generative 0.1.0, encore
en developpement. `traceable.*` couvre ce qu'elles n'ont pas : les decisions de
ne pas executer un outil, et les etapes libres.
"""

OPERATION = "gen_ai.operation.name"
AGENT = "gen_ai.agent.name"
CONVERSATION = "gen_ai.conversation.id"
MODEL = "gen_ai.request.model"
INPUT = "gen_ai.input.messages"
OUTPUT = "gen_ai.output.messages"
FINISH = "gen_ai.response.finish_reasons"
TOKENS_IN = "gen_ai.usage.input_tokens"
TOKENS_OUT = "gen_ai.usage.output_tokens"
TOOL = "gen_ai.tool.name"
CALL_ID = "gen_ai.tool.call.id"
ARGS = "gen_ai.tool.call.arguments"
RESULT = "gen_ai.tool.call.result"
ERROR = "error.type"
MCP_METHOD = "mcp.method.name"
CHECK = "gen_ai.evaluation.name"
CHECK_LABEL = "gen_ai.evaluation.score.label"
CHECK_DETAIL = "gen_ai.evaluation.explanation"
DECISION = "traceable.decision"
REASON = "traceable.reason"
STEP = "traceable.step"

# Ce qui reste quand le contenu n'est pas garde. Liste de ce qui est PERMIS :
# un attribut inconnu, venu d'une instrumentation tierce, est retire. Les
# nombres et les booleens passent toujours.
WITHOUT_CONTENT = {
    OPERATION, AGENT, CONVERSATION, MODEL, FINISH, TOOL, CALL_ID, ERROR,
    MCP_METHOD, CHECK, CHECK_LABEL, DECISION, STEP,
    "gen_ai.provider.name", "gen_ai.response.id", "gen_ai.response.model", "gen_ai.tool.type",
}  # fmt: skip
