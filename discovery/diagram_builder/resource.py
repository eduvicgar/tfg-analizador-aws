from collections import defaultdict
from dataclasses import dataclass, replace
from typing import NamedTuple
import json


class Relation(NamedTuple):
    type: str
    target_id: str
    source: str = "config"  # "config" | "code" (Lambdas) | "inferred" (SGs)


@dataclass(frozen=True)
class Resource:
    service: str
    type: str
    id: str
    region: str | None
    azs: tuple[str, ...]
    arn: str | None
    relations: tuple[Relation, ...]

    @classmethod
    def from_dict(cls, d):
        az = d.get("availability_zone")
        azs = tuple(az) if isinstance(az, list) else ((az,) if az else ())
        return cls(d["service"], d["resource_type"], d["resource_id"],
                   d.get("region"), azs, d.get("arn"),
                   tuple(Relation(r["type"], r["resource_id"], r.get("source", "config")) for r in d["relations"]))


def infer_sg_links(resources):
    """A -> B si algún SG de B admite entrada desde algún SG de A (misma región)."""
    sg_types = {"instance", "db-instance", "aurora", "load_balancer", "cache_cluster"}

    ingress = {}  # (región, sg) -> SGs origen permitidos
    members_by_sg = defaultdict(list)  # (región, sg) -> recursos miembros del SG

    for r in resources:
        if r.type == "security_group":
            ingress[(r.region, r.id)] = {
                x.target_id for x in r.relations if x.type == "ingress_from_security_group"}
        if r.type in sg_types:
            for x in r.relations:
                if x.type == "security_group":
                    members_by_sg[(r.region, x.target_id)].append(r)

    nuevas = defaultdict(set)  # (tipo, id) origen -> {(tipo, id) destino}
    for dst in resources:
        if dst.type not in sg_types:
            continue
        for x in dst.relations:
            if x.type != "security_group":
                continue
            for origen_sg in ingress.get((dst.region, x.target_id), ()):
                # SG que se admite a sí mismo -> no genera aristas entre sus miembros
                if origen_sg == x.target_id:
                    continue
                for src in members_by_sg.get((dst.region, origen_sg), ()):
                    if (src.type, src.id) != (dst.type, dst.id):
                        nuevas[(src.type, src.id)].add((dst.type, dst.id))

    out = []
    for r in resources:
        # No se añaden relaciones que el recurso ya tiene (config/code)
        existen = {(x.type, x.target_id) for x in r.relations}
        extra = tuple(Relation(t, i, "inferred")
                      for t, i in sorted(nuevas.get((r.type, r.id), ()))
                      if (t, i) not in existen)
        out.append(replace(r, relations=r.relations + extra) if extra else r)
    return out


def expand_wildcards(resources):
    """Relación (tipo, "*") -> una relación por cada recurso de ese tipo (en la misma región)"""
    by_type = defaultdict(list)
    for r in resources:
        if r.id:
            by_type[r.type].append(r)

    out = []
    for r in resources:
        if not any(x.target_id == "*" for x in r.relations):
            out.append(r)
            continue
        rels = []
        for x in r.relations:
            if x.target_id == "*":
                rels += [Relation(x.type, t.id, x.source) for t in by_type[x.type]
                         if x.type == "bucket" or t.region == r.region]
            else:
                rels.append(x)
        out.append(replace(r, relations=tuple(rels)))
    return out


def load_resources(path):
    with open(path, encoding="utf-8") as f:
        return infer_sg_links(expand_wildcards([Resource.from_dict(d) for d in json.load(f)]))
