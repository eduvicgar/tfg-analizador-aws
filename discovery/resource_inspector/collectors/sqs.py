"""
Colector para colas SQS.
"""
import json
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("sqs", "queue"))
class SQSQueueCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        sqs = self._client("sqs")

        # Conversión del ARN a URL (necesario para get_queue_attributes)
        queue_url = self._arn_to_url(resource.id)

        attrs = sqs.get_queue_attributes(
            QueueUrl=queue_url,
            AttributeNames=["All"],
        ).get("Attributes", {})

        # DLQ (redrive policy)
        dlq_info = None
        redrive_raw = attrs.get("RedrivePolicy")
        if redrive_raw:
            try:
                redrive = json.loads(redrive_raw)
                dlq_info = {
                    "dead_letter_target_arn": redrive.get("deadLetterTargetArn"),
                    "max_receive_count": redrive.get("maxReceiveCount"),
                }
            except (TypeError, ValueError):
                self._warnings.append("redrive_policy: JSON inválido")

        tags = self._safe_call("list_queue_tags", lambda: sqs.list_queue_tags(QueueUrl=queue_url).get("Tags", {}))

        fifo = attrs.get("FifoQueue") == "true"

        return {
            "queue_type": "FIFO" if fifo else "Standard",
            "visibility_timeout_s": int(attrs.get("VisibilityTimeout", 30)),
            "dead_letter_queue": dlq_info,
            "encryption": {
                "kms_key_id": attrs.get("KmsMasterKeyId") or None,
                "sqs_managed_sse": attrs.get("SqsManagedSseEnabled") == "true",
            },
            "tags": tags,
        }

    @staticmethod
    def _arn_to_url(arn: str) -> str:
        """
        Convierte un ARN de SQS en su URL.
        arn:aws:sqs:<region>:<account>:<nombre>
        -> https://sqs.<region>.amazonaws.com/<account>/<nombre>
        """
        parts = arn.split(":")
        if len(parts) >= 6:
            region, account, name = parts[3], parts[4], parts[5]
            return f"https://sqs.{region}.amazonaws.com/{account}/{name}"
        return arn  # provoca error en caso de que falle la función

    def metrics_queries(self, resource: Resource) -> List[Dict]:
        queue_name = resource.id.split(":")[-1]
        return [
            {
                "Id": "messages_sent",
                "Label": "NumberOfMessagesSent",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/SQS",
                        "MetricName": "NumberOfMessagesSent",
                        "Dimensions": [{"Name": "QueueName", "Value": queue_name}],
                    },
                    "Period": 300,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "messages_visible",
                "Label": "ApproximateNumberOfMessagesVisible",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/SQS",
                        "MetricName": "ApproximateNumberOfMessagesVisible",
                        "Dimensions": [{"Name": "QueueName", "Value": queue_name}],
                    },
                    "Period": 300,
                    "Stat": "Maximum",
                },
            },
            {
                "Id": "age_of_oldest_message",
                "Label": "ApproximateAgeOfOldestMessage",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/SQS",
                        "MetricName": "ApproximateAgeOfOldestMessage",
                        "Dimensions": [{"Name": "QueueName", "Value": queue_name}],
                    },
                    "Period": 300,
                    "Stat": "Maximum",
                },
            },
        ]
