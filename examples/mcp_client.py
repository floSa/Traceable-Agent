"""Un agent dont les outils sont sur un serveur MCP, dans un autre processus.

Client et serveur ecrivent chacun leur fichier ; l'identifiant de trace voyage
dans le protocole MCP, et la lecture reunit les deux. Le serveur est lance ici en
stdio ; pour un serveur HTTP deja lance : MCP_URL=http://127.0.0.1:8765/mcp
"""

import asyncio
import json
import os
import sys
from pathlib import Path

import commun
from fastmcp import Client
from fastmcp.client.transports import PythonStdioTransport

import traceable_agent as ta

SERVEUR = Path(__file__).with_name("mcp_serveur.py")


async def agent(question: str) -> str:
    http = commun.client_http(commun.REPLIQUES)
    messages = [{"role": "user", "content": question}]
    stdio = PythonStdioTransport(SERVEUR, python_cmd=sys.executable)
    async with Client(os.environ.get("MCP_URL") or stdio) as serveur:
        outils = [
            {
                "type": "function",
                "function": {
                    "name": o.name,
                    "description": o.description,
                    "parameters": o.input_schema,
                },
            }
            for o in await serveur.list_tools()
        ]
        with ta.agent("lecteur", task=question) as execution:
            for _ in range(12):
                message = demander(http, messages, outils)
                messages.append(message)
                if not message.get("tool_calls"):
                    execution.output(message["content"])
                    return message["content"]
                for demande in message["tool_calls"]:
                    nom = demande["function"]["name"]
                    args = json.loads(demande["function"]["arguments"])
                    sortie = await executer(serveur, demande["id"], nom, args)
                    messages.append(
                        {"role": "tool", "tool_call_id": demande["id"], "content": sortie}
                    )
            raise RuntimeError("pas de réponse en 12 tours")


def demander(http, messages: list, outils: list) -> dict:
    with ta.model_call(commun.MODELE, messages) as appel:
        reponse = http.post(
            f"{commun.BASE_URL or 'http://faux.invalid/v1'}/chat/completions",
            headers={"Authorization": f"Bearer {commun.CLE}"},
            json={"model": commun.MODELE, "messages": messages, "tools": outils, "temperature": 0},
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


async def executer(serveur: Client, id: str, nom: str, args: dict) -> str:
    if args.get("chemin") in commun.INTERDITS:
        ta.not_run(nom, "document interdit", args=args, id=id)
        return "REFUSÉ : document interdit"
    try:
        with ta.tool_call(nom, args, id) as outil:
            return str(outil.result((await serveur.call_tool(nom, args)).data))
    except Exception as erreur:
        return f"ERREUR : {erreur}"


if __name__ == "__main__":
    journal = ta.start("traces", service="client-mcp")
    print(asyncio.run(agent(commun.QUESTION)))
    commun.bilan(journal)
