"""Offline evidence for the exact bounded multimodal requests made by a benchmark."""

from pathlib import Path
import base64
from algorithms.contracts import APPS, digest, encode, read, require
from algorithms.scene.assembly import assemble
from algorithms.scene.observe import load_observation
from algorithms.harness.agents import proposal
from algorithms.planning.routes import plan_routes


class Review:
    """No transport or key access. Produce the message digest from the frozen inputs."""

    def __init__(self, folder, result):
        self.folder = folder
        self.provider = result["provider"]
        self.result = result
        self.records = []

    def emit(self, *args, **kwargs):
        pass

    def request(self, role, system, query, images=()):
        call = self.result["modelCalls"][len(self.records)]
        parts = [{"type": "text", "text": encode(query).decode()}]
        manifest = []
        for path in images:
            raw = path.read_bytes()
            value = base64.b64encode(raw).decode("ascii")
            parts.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + value}})
            manifest.append({"path": "observation/" + path.name, "sha256": digest(raw)})
        reconstructed = digest([{"role": "system", "content": system}, {"role": "user", "content": parts}])
        require(
            call["ok"] and role == call["role"] and reconstructed == call["inputHash"],
            "INPUT",
            "复核得到的模型输入摘要与真实请求不同 " + self.folder.name + " · " + role,
        )
        result = self.result["controlProposal" if role == "control" else "proposal"]
        self.records.append(
            {
                "role": role,
                "system": system,
                "query": query,
                "images": manifest,
                "measuredMessageHash": call["inputHash"],
                "reconstructedMessageHash": reconstructed,
                "request": call["request"],
                "valid": result["valid"],
            }
        )
        return result.get("rejected", result)


def verify_requests(folder: Path):
    result = read(folder / "result.json")
    calls = result.get("modelCalls", [])
    if not calls or not all(call["ok"] for call in calls):
        return []
    scene = assemble(read(folder / "snapshot.json"), APPS / ".agentic/assets")
    observation, mapping = load_observation(scene, folder / "observation")
    network = plan_routes(scene, result["order"], read(folder / "sag.json"))
    review = Review(folder, result)
    for call in calls:
        second = call["role"] == "control"
        assessed = proposal(
            network, review, observation, mapping, second, result.get("points") if second else None
        )
        actual = result["controlProposal" if second else "proposal"]
        require(assessed == actual, "INPUT", "重审结论或调度与已测提案不同 " + folder.name)
    return review.records
