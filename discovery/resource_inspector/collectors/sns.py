"""
Colector para topics SNS.
"""
from typing import Dict, List
from ...diagram_builder.resource import Resource
from ..base import BaseCollector, register


@register(("sns", "topic"))
class SNSTopicCollector(BaseCollector):
    def collect(self, resource: Resource) -> Dict:
        sns = self._client("sns")
        topic_arn = resource.id

        attrs = sns.get_topic_attributes(TopicArn=topic_arn).get("Attributes", {})
        subscriptions = self._safe_call("list_subscriptions_by_topic",
                                        lambda: self._collect_subscriptions(sns, topic_arn)) or []
        tags = self._safe_call("list_tags_for_resource", lambda: self._tags_to_dict(
            sns.list_tags_for_resource(ResourceArn=topic_arn).get("Tags", [])
        )) or {}

        fifo = attrs.get("FifoTopic") == "true"

        return {
            "topic_type": "FIFO" if fifo else "Standard",
            "subscriptions_confirmed": int(attrs.get("SubscriptionsConfirmed", 0)),
            "subscriptions": subscriptions,
            "kms_key_id": attrs.get("KmsMasterKeyId") or None,
            "has_policy": bool(attrs.get("Policy")),
            "tags": tags,
        }

    def _collect_subscriptions(self, sns, topic_arn: str) -> List[Dict]:
        subs = []
        for page in self._pages(sns, "list_subscriptions_by_topic", TopicArn=topic_arn):
            for s in page.get("Subscriptions", []):
                subs.append({
                    "protocol": s.get("Protocol")
                })
        return subs
