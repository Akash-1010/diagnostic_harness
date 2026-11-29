"""Read an exact subject using the native gateway already bound by Studio."""
from typing import Any, Protocol
from pydantic import BaseModel, ConfigDict


class RegionScope(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    sim: int
    cg: int
    cc: int
    start_frc: int
    end_frc: int


class Gateway(Protocol):
    def invoke(self, tool: str, arguments: dict[str, str], request_id: str) -> dict[str, Any]: ...


def inspect_subject(gateway: Gateway, catalog: dict, family_id: str, subject_id: str,
                    request_id: str) -> dict:
    """Caller supplies the published selector and the same session-bound gateway."""
    scope = RegionScope.model_validate(catalog["scope"])
    response = gateway.invoke("inspect_region_subject", {"family_id": family_id,
                              "subject_id": subject_id}, request_id)
    if RegionScope.model_validate(response["scope"]) != scope or response["subject_id"] != subject_id:
        raise ValueError("subject response differs from requested region or selector")
    if not any(s["section"] == "primary" and s["family"] == family_id
               for s in response["statements"]):
        raise ValueError("missing primary statement for selected family")
    # Preserve backend citation, directness and verification state verbatim.
    return response


def inspect_catalog_row(gateway: Gateway, catalog: dict, family_id: str, row: dict,
                        request_id: str) -> dict | None:
    """Use a raw row from the selected family in the same bound session.
    
    A projected statement without the authoritative selector remains usable
    for discovery. None indicates exact inspection is unavailable.
    """
    subject = row.get("subject_id")
    if not isinstance(subject, str) or not subject.strip():
        return None
    return inspect_subject(gateway, catalog, family_id, subject, request_id)
