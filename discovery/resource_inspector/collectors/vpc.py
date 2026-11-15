"""
Colector para recursos de red: VPC, subredes y grupos de seguridad.

Para VPCs se listan los recursos de red asociados:
subredes, tablas de rutas, internet gateways, NAT gateways y VPC endpoints.

Las tablas de rutas incluyen sus rutas (sin la ruta "local") y dos indicadores
derivados, has_internet_route y has_nat_route. Las subredes resuelven su tabla
de rutas efectiva (la asociada explícitamente o, si no hay, la principal de la
VPC) para poder clasificarlas como públicas o privadas.
"""
from typing import Dict, List, Optional
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register

# Claves posibles del destino de una ruta
_ROUTE_DESTINATION_KEYS = (
    "DestinationCidrBlock",
    "DestinationIpv6CidrBlock",
    "DestinationPrefixListId"
)

# Claves posibles del siguiente salto de una ruta
_ROUTE_TARGET_KEYS = (
    "GatewayId",
    "NatGatewayId",
    "TransitGatewayId",
    "VpcPeeringConnectionId",
    "VpcEndpointId",
    "EgressOnlyInternetGatewayId",
    "NetworkInterfaceId",
    "InstanceId",
    "CarrierGatewayId",
    "LocalGatewayId",
    "CoreNetworkArn"
)

_DEFAULT_DESTINATIONS = ("0.0.0.0/0", "::/0")


def _first_present(d: Dict, keys) -> Optional[str]:
    for k in keys:
        if d.get(k):
            return d[k]
    return None


def _summarise_routes(route_table: Dict) -> List[Dict]:
    """
    Reduce las rutas de una tabla a destino, siguiente salto y estado.
    La ruta "local" se omite: existe siempre y no aporta información.
    """
    routes = []
    for r in route_table.get("Routes", []):
        if r.get("GatewayId") == "local":
            continue
        routes.append({
            "destination": _first_present(r, _ROUTE_DESTINATION_KEYS),
            "target": _first_present(r, _ROUTE_TARGET_KEYS),
            "state": r.get("State"),
        })
    return routes


def _has_default_route_via(routes: List[Dict], prefix: str) -> bool:
    """True si hay una ruta por defecto activa cuyo siguiente salto empieza por prefix."""
    return any(
        r["destination"] in _DEFAULT_DESTINATIONS
        and r["state"] == "active"
        and (r["target"] or "").startswith(prefix)
        for r in routes
    )


@register(("ec2", "vpc"))
class VPCCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        ec2 = self._client("ec2")

        resp = ec2.describe_vpcs(VpcIds=[resource.id])
        if not resp["Vpcs"]:
            raise ValueError(f"VPC {resource.id} no encontrada")
        vpc = resp["Vpcs"][0]

        cidr_blocks = [{"cidr": c["CidrBlock"]}for c in vpc.get("CidrBlockAssociationSet", [])]
        route_tables = self._safe_call("describe_route_tables", lambda: self._list_route_tables(ec2, resource.id))
        igws = self._safe_call("describe_internet_gateways", lambda: self._list_igws(ec2, resource.id))
        nat_gws = self._safe_call("describe_nat_gateways", lambda: self._list_nat_gws(ec2, resource.id))
        endpoints = self._safe_call("describe_vpc_endpoints", lambda: self._list_endpoints(ec2, resource.id))

        return {
            "state": vpc.get("State"),
            "cidr_blocks": cidr_blocks,
            "route_tables": route_tables,
            "internet_gateways": igws,
            "nat_gateways": nat_gws,
            "vpc_endpoints": endpoints,
            "tags": self._tags_to_dict(vpc.get("Tags")),
        }

    # Métodos auxiliares

    def _list_route_tables(self, ec2, vpc_id: str) -> List[Dict]:
        result = []
        for page in self._pages(ec2, "describe_route_tables",
                                Filters=[{"Name": "vpc-id", "Values": [vpc_id]}]):
            for rt in page["RouteTables"]:
                routes = _summarise_routes(rt)
                result.append({
                    "route_table_id": rt["RouteTableId"],
                    "main": any(
                        a.get("Main") for a in rt.get("Associations", [])
                    ),
                    "associations": [
                        {
                            "subnet_id": a.get("SubnetId"),
                            "main": a.get("Main", False),
                        }
                        for a in rt.get("Associations", [])
                    ],
                    "routes": routes,
                    "has_internet_route": _has_default_route_via(routes, "igw-"),
                    "has_nat_route": _has_default_route_via(routes, "nat-"),
                })
        return result

    def _list_igws(self, ec2, vpc_id: str) -> List[Dict]:
        result = []
        for page in self._pages(ec2, "describe_internet_gateways",
                                Filters=[{"Name": "attachment.vpc-id", "Values": [vpc_id]}]):
            for igw in page["InternetGateways"]:
                result.append({
                    "internet_gateway_id": igw["InternetGatewayId"]
                })
        return result

    def _list_nat_gws(self, ec2, vpc_id: str) -> List[Dict]:
        result = []
        for page in self._pages(ec2, "describe_nat_gateways",
                                Filters=[{"Name": "vpc-id", "Values": [vpc_id]}]):
            for ngw in page["NatGateways"]:
                if ngw.get("State") == "deleted":
                    continue
                result.append({
                    "nat_gateway_id": ngw["NatGatewayId"],
                    "subnet_id": ngw.get("SubnetId"),
                    "state": ngw.get("State"),
                    "connectivity_type": ngw.get("ConnectivityType")
                })
        return result

    def _list_endpoints(self, ec2, vpc_id: str) -> List[Dict]:
        result = []
        for page in self._pages(ec2, "describe_vpc_endpoints",
                                Filters=[{"Name": "vpc-id", "Values": [vpc_id]}]):
            for ep in page["VpcEndpoints"]:
                if ep.get("State") in ("deleted", "deleting"):
                    continue
                result.append({
                    "vpc_endpoint_id": ep["VpcEndpointId"],
                    "service_name": ep.get("ServiceName"),
                    "endpoint_type": ep.get("VpcEndpointType")
                })
        return result


@register(("ec2", "subnet"))
class SubnetCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        ec2 = self._client("ec2")
        resp = ec2.describe_subnets(SubnetIds=[resource.id])
        if not resp["Subnets"]:
            raise ValueError(f"Subred {resource.id} no encontrada")
        s = resp["Subnets"][0]

        routing = self._safe_call("describe_route_tables",
                                  lambda: self._effective_routing(ec2, resource.id, s.get("VpcId")))

        return {
            "vpc_id": s.get("VpcId"),
            "cidr": s.get("CidrBlock"),
            "availability_zone": s.get("AvailabilityZone"),
            "map_public_ip_on_launch": s.get("MapPublicIpOnLaunch"),
            "routing": routing,
            "tags": self._tags_to_dict(s.get("Tags")),
        }

    @staticmethod
    def _effective_routing(ec2, subnet_id: str, vpc_id: Optional[str]) -> Optional[Dict]:
        """
        Resuelve la tabla de rutas que aplica a la subred: la asociada
        explícitamente o, si no hay ninguna, la principal de la VPC.
        """
        explicit = True
        tables = ec2.describe_route_tables(
            Filters=[{"Name": "association.subnet-id", "Values": [subnet_id]}]
        )["RouteTables"]

        if not tables and vpc_id:
            explicit = False
            tables = ec2.describe_route_tables(
                Filters=[
                    {"Name": "vpc-id", "Values": [vpc_id]},
                    {"Name": "association.main", "Values": ["true"]},
                ]
            )["RouteTables"]

        if not tables:
            return None

        rt = tables[0]
        routes = _summarise_routes(rt)
        has_igw = _has_default_route_via(routes, "igw-")
        return {
            "route_table_id": rt["RouteTableId"],
            "explicit_association": explicit,
            "routes": routes,
            # Pública = ruta por defecto hacia un Internet Gateway
            "is_public": has_igw,
            "has_nat_route": _has_default_route_via(routes, "nat-"),
        }


@register(("ec2", "security_group"))
class SecurityGroupCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        ec2 = self._client("ec2")
        resp = ec2.describe_security_groups(GroupIds=[resource.id])
        if not resp["SecurityGroups"]:
            raise ValueError(f"SG {resource.id} no encontrado")
        sg = resp["SecurityGroups"][0]

        return {
            "name": sg.get("GroupName"),
            "vpc_id": sg.get("VpcId"),
            "ingress_rules": self._format_rules(sg.get("IpPermissions", [])),
            "egress_rules": self._format_rules(sg.get("IpPermissionsEgress", [])),
            "tags": self._tags_to_dict(sg.get("Tags")),
        }

    @staticmethod
    def _format_rules(perms: List[Dict]) -> List[Dict]:
        rules = []
        for p in perms:
            rule = {
                "protocol": p.get("IpProtocol"),
                "from_port": p.get("FromPort"),
                "to_port": p.get("ToPort"),
                "cidr_ipv4": [c["CidrIp"] for c in p.get("IpRanges", [])],
                "cidr_ipv6": [c["CidrIpv6"] for c in p.get("Ipv6Ranges", [])],
                "source_groups": [
                    g.get("GroupId") for g in p.get("UserIdGroupPairs", [])
                ],
            }
            rules.append(rule)
        return rules
