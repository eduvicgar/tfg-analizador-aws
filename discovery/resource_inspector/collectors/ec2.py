"""
Colector para instancias EC2 y volúmenes EBS.
"""
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("ec2", "instance"))
class EC2InstanceCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        ec2 = self._client("ec2")
        resp = ec2.describe_instances(InstanceIds=[resource.id])

        instances = [i for r in resp["Reservations"] for i in r["Instances"]]
        
        if not instances:
            raise ValueError(f"Instancia {resource.id} no encontrada")
        inst = instances[0]

        # Volúmenes adjuntos, una llamada por instancia
        volumes = self._safe_call("describe_volumes", lambda: self._collect_volumes(ec2, inst)) or []

        return {
            "state": inst["State"]["Name"],
            "instance_type": inst.get("InstanceType"),
            "vpc_id": inst.get("VpcId"),
            "subnet_id": inst.get("SubnetId"),
            "private_ip": inst.get("PrivateIpAddress"),
            "public_ip": inst.get("PublicIpAddress"),
            "security_groups": [
                sg.get("GroupId") for sg in inst.get("SecurityGroups", [])
            ],
            "iam_profile": (inst.get("IamInstanceProfile") or {}).get("Arn"),
            "volumes": volumes,
            "tags": self._tags_to_dict(inst.get("Tags")),
        }

    @staticmethod
    def _collect_volumes(ec2_client, inst: Dict) -> List[Dict]:
        """Obtiene la configuración de los volúmenes EBS adjuntos."""
        volume_ids = [b["Ebs"]["VolumeId"] for b in inst.get("BlockDeviceMappings", []) if b.get("Ebs", {}).get("VolumeId")]
        
        if not volume_ids:
            return []

        volumes_resp = ec2_client.describe_volumes(VolumeIds=volume_ids)
        result = []
        for v in volumes_resp["Volumes"]:
            result.append({
                "volume_id": v["VolumeId"],
                "volume_type": v.get("VolumeType"),
                "size_gib": v.get("Size"),
                "encrypted": v.get("Encrypted")
            })
        return result

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        return [
            {
                "Id": "cpu",
                "Label": "CPUUtilization",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/EC2",
                        "MetricName": "CPUUtilization",
                        "Dimensions": [{"Name": "InstanceId", "Value": resource.id}],
                    },
                    "Period": 300,
                    "Stat": "Average",
                },
            },
            {
                "Id": "net_in",
                "Label": "NetworkIn",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/EC2",
                        "MetricName": "NetworkIn",
                        "Dimensions": [{"Name": "InstanceId", "Value": resource.id}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "net_out",
                "Label": "NetworkOut",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/EC2",
                        "MetricName": "NetworkOut",
                        "Dimensions": [{"Name": "InstanceId", "Value": resource.id}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
        ]


@register(("ec2", "volume"))
class EC2VolumeCollector(BaseCollector):
    """Recupera configuración y estado de volúmenes EBS independientes."""
    def collect(self, resource: Resource) -> Dict:
        ec2 = self._client("ec2")
        resp = ec2.describe_volumes(VolumeIds=[resource.id])
        if not resp["Volumes"]:
            raise ValueError(f"Volumen {resource.id} no encontrado")
        v = resp["Volumes"][0]

        return {
            "state": v.get("State"),
            "volume_type": v.get("VolumeType"),
            "size_gib": v.get("Size"),
            "encrypted": v.get("Encrypted"),
            "attachments": [
                {
                    "instance_id": a.get("InstanceId"),
                    "device": a.get("Device")
                }
                for a in v.get("Attachments", [])
            ],
            "tags": self._tags_to_dict(v.get("Tags")),
        }