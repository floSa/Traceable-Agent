"""Une boucle d'agent ecrite a la main, sans framework.

Les lignes `ta.` sont tout ce que la trace ajoute.
"""

import json

import commun
import traceable_agent as ta

OUTILS = {"lire": commun.lire, "additionner": commun.additionner}
SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "lire",
            "description": commun.lire.__doc__,
            "parameters": {
                "type": "object",
                "properties": {"chemin": {"type": "string"}},
                "required": ["chemin"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "additionner",
            "description": commun.additionner.__doc__,
            "parameters": {
                "type": "object",
                "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                "required": ["a", "b"],
            },
        },
    },
]
TOURS_MAX = 12


def refus(nom: str, args: dict) -> str:
    if nom not in OUTILS:
        return f"outil inconnu, disponibles : {', '.join(OUTILS)}"
    if args.get("chemin") in commun.INTERDITS:
        return "document interdit"
    return ""


def demander(client, messages: list) -> dict:
    with ta.model_call(commun.MODELE, messages) as appel:
        reponse = client.post(
            f"{commun.BASE_URL or 'http://faux.invalid/v1'}/chat/completions",
            headers={"Authorization": f"Bearer {commun.CLE}"},
            json={"model": commun.MODELE, "messages": messages, "tools": SCHEMAS, "temperature": 0},
        )
        reponse.raise_for_status()
        corps = reponse.json()
        choix, usage = corps["choices"][0], corps.get("usage", {})
        appel.output(
            choix["message"].get("content"),
            tool_calls=choix["message"].get("tool_calls") or (),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            finish_reason=choix["finish_reason"],
        )
        return choix["message"]


def executer(id: str, nom: str, args: dict) -> str:
    if motif := refus(nom, args):
        ta.not_run(nom, motif, args=args, id=id)
        return f"REFUSÉ : {motif}"
    try:
        with ta.tool_call(nom, args, id) as outil:
            return str(outil.result(OUTILS[nom](**args)))
    except Exception as erreur:
        return f"ERREUR : {erreur!r}"


def agent(question: str) -> str:
    client = commun.client_http(commun.REPLIQUES)
    messages = [{"role": "user", "content": question}]
    with ta.agent("lecteur", task=question) as execution:
        for _ in range(TOURS_MAX):
            message = demander(client, messages)
            messages.append(message)
            if not message.get("tool_calls"):
                execution.output(message["content"])
                return message["content"]
            for demande in message["tool_calls"]:
                nom = demande["function"]["name"]
                args = json.loads(demande["function"]["arguments"])
                sortie = executer(demande["id"], nom, args)
                messages.append({"role": "tool", "tool_call_id": demande["id"], "content": sortie})
        raise RuntimeError(f"pas de réponse en {TOURS_MAX} tours")


if __name__ == "__main__":
    journal = ta.start("traces", service="boucle-maison")
    print(agent(commun.QUESTION))
    commun.bilan(journal)
