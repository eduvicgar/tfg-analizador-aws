"""
El objetivo de este script es convertir las distintas salidas que puede dar boto3 a la hora
de listar recursos de un servicio en un formato común que siga la siguiente plantilla:
{
    "service": ...,
    "resource_type": ...,
    "resource_id": ...,
    "region": ...,
    "az": ...,
    "arn": ...,
    "relations": ...
}
"""

import json
import re
from datetime import datetime
import boto3
from botocore.exceptions import ClientError


def _clean(obj):
    """Deja el objeto serializable a JSON (datetime -> iso, sin ResponseMetadata)."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items() if k != "ResponseMetadata"}
    if isinstance(obj, list):
        return [_clean(v) for v in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    return obj


def rel(rel_type, target_id):
    return {"type": rel_type, "resource_id": target_id}


def record(service, resource_type, resource_id, arn=None, region=None, az=None, relations=None):
    return {
        "service": service,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "region": region,
        "availability_zone": az,
        "arn": arn,
        "relations": relations or []
    }


def parse_arn(arn):
    """arn:partition:service:region:account:resource -> dict con type/id deducidos."""
    _, partition, service, region, account, resource = arn.split(":", 5)
    m = re.match(r"^([^/:]+)[/:](.+)$", resource)
    rtype, rid = m.groups() if m else (service, resource)
    return {
        "partition": partition,
        "service": service,
        "region": region or None,
        "account": account or None,
        "resource_type": rtype,
        "resource_id": rid,
    }


def make_arn(ctx, service, resource, region=True):
    reg = ctx["region"] if region else ""
    if service in {"apigateway", "apigatewayv2"}:
        return f"arn:{ctx['partition']}:{service}:{reg}::/{resource}"
    return f"arn:{ctx['partition']}:{service}:{reg}:{ctx['account']}:{resource}"


_LAMBDA_ARN_RE = re.compile(r"arn:[\w-]+:lambda:[\w-]*:\d*:function:([\w-]+)")


def lambda_rels(*texts):
    """Busca ARNs de funciones Lambda en textos (ARNs, URIs de API Gateway...) y devuelve
    relaciones sin duplicados. Ignora None y textos sin ARN."""
    names = dict.fromkeys(n for t in texts if t for n in _LAMBDA_ARN_RE.findall(t))
    return [rel("function", n) for n in names]


def lambda_consumers(ctx, source_arn):
    """Funciones Lambda suscritas (event source mapping) a un SQS, stream de DynamoDB, etc."""
    if not source_arn:
        return []
    lam = _client(ctx, "lambda")
    arns = [
        m["FunctionArn"]
        for page in _pages(lam, "list_event_source_mappings", EventSourceArn=source_arn)
        for m in page["EventSourceMappings"]
    ]
    return lambda_rels(*arns)


# ----------------------- MAPPERS -----------------------
# Convención: _map_<boto3_client>_<operacion>
# Cada mapper recibe una página de respuesta y el contexto, y produce records.

def _map_ec2_describe_instances(resp, ctx):
    for res in resp["Reservations"]:
        for i in res["Instances"]:
            relations = []
            if i.get("VpcId"):
                relations.append(rel("vpc", i["VpcId"]))
            if i.get("SubnetId"):
                relations.append(rel("subnet", i["SubnetId"]))
            if i.get("SecurityGroups", []):
                for sg in i["SecurityGroups"]:
                    relations.append(rel("security_group", sg["GroupId"]))
            yield record(
                "ec2", "instance", i["InstanceId"],
                arn=make_arn(ctx, "ec2", f"instance/{i['InstanceId']}"),
                region=ctx["region"],
                az=i.get("Placement", {}).get("AvailabilityZone"),
                relations=relations
            )


def _map_ec2_describe_volumes(resp, ctx):
    for v in resp["Volumes"]:
        relations = [rel("instance", a["InstanceId"]) for a in v.get("Attachments", [])]
        yield record(
            "ec2", "volume", v["VolumeId"],
            arn=make_arn(ctx, "ec2", f"volume/{v['VolumeId']}"),
            region=ctx["region"],
            az=v.get("AvailabilityZone"),
            relations=relations
        )


def _map_ec2_describe_vpcs(resp, ctx):
    for v in resp["Vpcs"]:
        if v["IsDefault"]:
            continue
        yield record(
            "ec2", "vpc", v["VpcId"],
            arn=make_arn(ctx, "ec2", f"vpc/{v['VpcId']}"),
            region=ctx["region"]
        )


def _map_s3_list_buckets(resp, ctx):
    s3 = _client(ctx, "s3")
    for b in resp["Buckets"]:
        notif = s3.get_bucket_notification_configuration(Bucket=b["Name"])
        relations = lambda_rels(
            *(c["LambdaFunctionArn"] for c in notif.get("LambdaFunctionConfigurations", []))
        )
        yield record(
            "s3", "bucket", b["Name"],
            arn=f"arn:{ctx['partition']}:s3:::{b['Name']}",
            region=s3.get_bucket_location(Bucket=b["Name"])["LocationConstraint"] or "us-east-1",
            relations=relations
        )


def _map_rds_describe_db_instances(resp, ctx):
    for d in resp["DBInstances"]:
        subnet_group = d.get("DBSubnetGroup", {})
        relations = [rel("subnet", s["SubnetIdentifier"]) for s in subnet_group.get("Subnets", [])]
        azs = [d.get("AvailabilityZone")]
        if d.get("MultiAZ") is True:
            secondary_az = d.get("SecondaryAvailabilityZone")
            if secondary_az:
                azs.append(secondary_az)
        if subnet_group.get("VpcId"):
            relations.append(rel("vpc", subnet_group["VpcId"]))
        if d.get("VpcSecurityGroups", []):
            for sg in d["VpcSecurityGroups"]:
                relations.append(rel("security_group", sg["VpcSecurityGroupId"]))
        yield record(
            "rds", "db-instance", d["DBInstanceIdentifier"],
            arn=d.get("DBInstanceArn"),
            region=ctx["region"],
            az=azs[0] if len(azs) == 1 else azs,
            relations=relations
        )


def _map_lambda_list_functions(resp, ctx):
    # TODO consultar conexiones con otros servicios
    default_lambdas = (
        "MainMonitoringFunction", "RoleCreationFunction", "RedshiftOverwatch",
        "ModLabRole", "RedshiftEventSubscription"
    )
    for f in resp["Functions"]:
        if f["FunctionName"] in default_lambdas:
            # En el entorno del Learner Lab hay Lambdas creadas por defecto, ajenas a la infraestructura desplegada
            continue
        yield record(
            "lambda", "function", f["FunctionName"],
            arn=f.get("FunctionArn"),
            region=ctx["region"]
        )


def _map_ec2_describe_subnets(resp, ctx):
    ec2 = _client(ctx, "ec2")
    vpcs = ec2.describe_vpcs(
        Filters=[{"Name": "is-default", "Values": ["true"]}]
    )["Vpcs"]

    default_vpc_id = vpcs[0]["VpcId"] if vpcs else None
    for s in resp["Subnets"]:
        if s["VpcId"] == default_vpc_id:
            continue
        relations = [rel("vpc", s["VpcId"])]
        yield record(
            "ec2", "subnet", s["SubnetId"],
            arn=s.get("SubnetArn"),
            region=ctx["region"],
            az=s.get("AvailabilityZone"),
            relations=relations
        )


def _map_ec2_describe_security_groups(resp, ctx):
    for sg in resp["SecurityGroups"]:
        if sg["GroupName"] == "default":
            continue
        yield record(
            "ec2", "security_group", sg["GroupId"],
            arn=sg.get("SecurityGroupArn"),
            region=ctx["region"]
        )


def _map_apigateway_get_rest_apis(resp, ctx):
    apigw = _client(ctx, "apigateway")
    for a in resp["items"]:
        refs = []
        for page in _pages(apigw, "get_resources", restApiId=a["id"], embed=["methods"]):
            for r in page["items"]:
                for m in r.get("resourceMethods", {}).values():
                    refs.append(m.get("methodIntegration", {}).get("uri"))
        for page in _pages(apigw, "get_authorizers", restApiId=a["id"]):
            refs.extend(x.get("authorizerUri") for x in page["items"])
        yield record(
            "apigateway", "restapi", a["id"],
            arn=make_arn(ctx, "apigateway", f"restapis/{a["id"]}"),
            region=ctx["region"],
            relations=lambda_rels(*refs)
        )


def _map_apigatewayv2_get_apis(resp, ctx):
    apigw = _client(ctx, "apigatewayv2")
    for a in resp["Items"]:
        refs = []
        for page in _pages(apigw, "get_integrations", ApiId=a["ApiId"]):
            refs.extend(i.get("IntegrationUri") for i in page["Items"])
        for page in _pages(apigw, "get_authorizers", ApiId=a["ApiId"]):
            refs.extend(x.get("AuthorizerUri") for x in page["Items"])
        yield record(
            "apigatewayv2", "api", a["ApiId"],
            arn=make_arn(ctx, "apigateway", f"apis/{a["ApiId"]}"),
            region=ctx["region"],
            relations=lambda_rels(*refs)
        )


def _map_rds_describe_db_clusters(resp, ctx):
    for d in resp["DBClusters"]:
        availability_zones = d.get("AvailabilityZones") or []
        az = availability_zones if d.get("MultiAZ") else (availability_zones[0] if availability_zones else None)
        relations = [rel("db-instance", i["DBInstanceIdentifier"]) for i in d.get("DBClusterMembers", [])]
        if d.get("VpcSecurityGroups", []):
            for sg in d["VpcSecurityGroups"]:
                relations.append(rel("security_group", sg["VpcSecurityGroupId"]))
        yield record(
            "rds", "aurora", d["DbClusterResourceId"],
            arn=d.get("DBClusterArn"),
            region=ctx["region"],
            az=az,
            relations=relations
        )


def _map_dynamodb_list_tables(resp, ctx):
    ddb = _client(ctx, "dynamodb")
    for t in resp["TableNames"]:
        t_data = ddb.describe_table(TableName=t)["Table"]
        yield record(
            "dynamodb", "ddb_table", t_data["TableId"],
            arn=t_data.get("TableArn"),
            region=ctx["region"],
            relations=lambda_consumers(ctx, t_data.get("LatestStreamArn"))
        )


def _map_autoscaling_describe_auto_scaling_groups(resp, ctx):
    for a in resp["AutoScalingGroups"]:
        relations = [rel("load_balancer", lb) for lb in a.get("LoadBalancerNames", [])]
        relations.extend([rel("instance", i["InstanceId"]) for i in a.get("Instances", [])])
        yield record(
            "autoscaling", "autoscaling_group", a["AutoScalingGroupName"],
            arn=a.get("AutoScalingGroupARN"),
            region=ctx["region"],
            az=a.get("AvailabilityZones") if len(a.get("AvailabilityZones", [])) > 1 else a.get("AvailabilityZones")[0],
            relations=relations
        )


def _map_elasticbeanstalk_describe_environments(resp, ctx):
    eb = _client(ctx, "elasticbeanstalk")
    for e in resp["Environments"]:
        resources = eb.describe_environment_resources(
            EnvironmentId=e["EnvironmentId"]
        )["EnvironmentResources"]
        relations = []
        for relation_type, items, id_key in (
                ("autoscaling_group", resources.get("AutoScalingGroups", []), "Name"),
                ("instances", resources.get("Instances", []), "Id"),
                ("loadbalancers", resources.get("LoadBalancers", []), "Name"),
                ("queues", resources.get("Queues", []), "Name")
        ):
            relations.extend(rel(relation_type, item[id_key]) for item in items)
        yield record(
            "elasticbeanstalk", "environment", e["EnvironmentId"],
            arn=e.get("EnvironmentArn"),
            region=ctx["region"],
            relations=relations
        )


def _map_ecr_describe_repositories(resp, ctx):
    for r in resp["repositories"]:
        yield record(
            "ecr", "repository", r["repositoryArn"],
            arn=r.get("repositoryArn"),
            region=ctx["region"]
        )


def _map_ecs_list_clusters(resp, ctx):
    clusters_arns = resp["clusterArns"]
    if not clusters_arns:
        return  # describe_clusters sin lista devolvería el cluster "default"
    ecs = _client(ctx, "ecs")
    # describe_clusters acepta como máximo 100 ARN por llamada
    for i in range(0, len(clusters_arns), 100):
        chunk = clusters_arns[i:i + 100]
        for c in ecs.describe_clusters(clusters=chunk)["clusters"]:
            yield record(
                "ecs", "cluster", c["clusterArn"],
                arn=c.get("clusterArn"),
                region=ctx["region"]
            )


def _map_elbv2_describe_load_balancers(resp, ctx):
    elbv2 = _client(ctx, "elbv2")
    for lb in resp["LoadBalancers"]:
        relations = [rel("vpc", lb["VpcId"])]
        if lb.get("Type") == "application":   # solo los ALB pueden tener targets Lambda
            for tg in elbv2.describe_target_groups(LoadBalancerArn=lb["LoadBalancerArn"])["TargetGroups"]:
                if tg.get("TargetType") != "lambda":
                    continue
                health = elbv2.describe_target_health(TargetGroupArn=tg["TargetGroupArn"])
                relations.extend(lambda_rels(
                    *(d["Target"]["Id"] for d in health["TargetHealthDescriptions"])
                ))
        availability_zones = [
            az["ZoneName"] for az in lb.get("AvailabilityZones", [])
            if az.get("ZoneName")
        ]
        yield record(
            "elbv2", "load_balancer", lb["LoadBalancerName"],
            arn=lb.get("LoadBalancerArn"),
            region=ctx["region"],
            az=availability_zones[0] if len(availability_zones) == 1 else availability_zones,
            relations=relations
        )


def _map_elasticache_describe_cache_clusters(resp, ctx):
    for c in resp["CacheClusters"]:
        availability_zones = list(dict.fromkeys(
            node["CustomerAvailabilityZone"]
            for node in c.get("CacheNodes", [])
            if node.get("CustomerAvailabilityZone")
        ))
        az = availability_zones[0] if len(availability_zones) == 1 else availability_zones or None
        relations = []
        if c.get("SecurityGroups", []):
            for sg in c["SecurityGroups"]:
                relations.append(rel("security_group", sg["SecurityGroupId"]))
        yield record(
            "elasticache", "cache_cluster", c["CacheClusterId"],
            arn=c.get("ARN"),
            region=ctx["region"],
            az=az
        )


def _map_ecs_list_tasks(resp, ctx):
    # AWS Fargate
    tasks_arns = resp["taskArns"]
    if not tasks_arns:
        return
    ecs = _client(ctx, "ecs")
    # sin cluster, describe_tasks solo mira el cluster "default"; call() lo deja en ctx
    cluster_arg = {"cluster": ctx["cluster"]} if ctx.get("cluster") else {}
    # describe_tasks acepta como máximo 100 ARN por llamada
    for i in range(0, len(tasks_arns), 100):
        chunk = tasks_arns[i:i + 100]
        for t in ecs.describe_tasks(tasks=chunk, **cluster_arg)["tasks"]:
            yield record(
                "ecs", "task", t["taskArn"],
                arn=t.get("taskArn"),
                region=ctx["region"],
                az=t.get("availabilityZone")
            )


def _map_sns_list_topics(resp, ctx):
    sns = _client(ctx, "sns")
    for t in resp.get("Topics", []):
        topic_arn = t["TopicArn"]
        if topic_arn == f"arn:aws:sns:{ctx["region"]}:{ctx["account"]}:RedshiftSNS":
            continue  # Provoca problemas de permisos
        subscriptions = sns.list_subscriptions_by_topic(TopicArn=topic_arn).get("Subscriptions", [])
        relations = [
            rel("subscription", sub["SubscriptionArn"])
            for sub in subscriptions
            if sub.get("SubscriptionArn") and sub.get("SubscriptionArn") != "PendingConfirmation"
        ]
        relations.extend(lambda_rels(
            *(sub["Endpoint"] for sub in subscriptions if sub.get("Protocol") == "lambda")
        ))
        yield record(
            "sns", "topic", topic_arn,
            arn=topic_arn,
            region=ctx["region"],
            relations=relations
        )


def _map_sqs_list_queues(resp, ctx):
    sqs = _client(ctx, "sqs")
    for q in resp.get("QueueUrls", []):
        attrs = sqs.get_queue_attributes(
            QueueUrl=q,
            AttributeNames=["All"],
        ).get("Attributes", {})
        arn = attrs.get("QueueArn")
        relations = []

        redrive_policy = attrs.get("RedrivePolicy")
        if redrive_policy:
            try:
                redrive = json.loads(redrive_policy)
                if redrive.get("deadLetterTargetArn"):
                    relations.append(rel("dead_letter_queue", redrive["deadLetterTargetArn"]))
            except (TypeError, ValueError):
                pass
        relations.extend(lambda_consumers(ctx, arn))
        yield record(
            "sqs", "queue", arn,
            arn=arn,
            region=ctx["region"],
            relations=relations
        )


def _map_stepfunctions_list_state_machines(resp, ctx):
    sfn = _client(ctx, "stepfunctions")
    for m in resp.get("stateMachines", []):
        arn = m["stateMachineArn"]
        details = sfn.describe_state_machine(stateMachineArn=arn)
        relations = []
        if details.get("loggingConfiguration", {}).get("destinations"):
            for dest in details["loggingConfiguration"]["destinations"]:
                target_arn = dest.get("cloudWatchLogsLogGroup", {}).get("logGroupArn")
                if target_arn:
                    relations.append(rel("log_group", target_arn))
        relations.extend(lambda_rels(details.get("definition")))
        yield record(
            "stepfunctions", "state_machine", m["name"],
            arn=arn,
            region=ctx["region"],
            relations=relations
        )


def _map_wafv2_list_web_acls(resp, ctx):
    waf_resource_types = (
        "APPLICATION_LOAD_BALANCER", "API_GATEWAY", "APPSYNC",
        "COGNITO_USER_POOL", "APP_RUNNER_SERVICE", "VERIFIED_ACCESS_INSTANCE",
    )
    wafv2 = _client(ctx, "wafv2")
    for w in resp.get("WebACLs", []):
        arn = w["ARN"]
        resources = []
        for resource_type in waf_resource_types:
            try:
                resources.extend(wafv2.list_resources_for_web_acl(
                    WebACLArn=arn, ResourceType=resource_type).get("ResourceArns", []))
            except ClientError as e:
                # algunos tipos no existen en todas las regiones; el resto de errores sí se propagan
                if e.response["Error"]["Code"] != "WAFInvalidParameterException":
                    raise
        yield record(
            "wafv2", "web_acl", w["Id"],
            arn=arn,
            region=ctx["region"],
            relations=[rel("resource", r) for r in resources]
        )


def get_mapper(client, operation):
    """Devuelve el mapper de (client, operation) o None si no existe."""
    return globals().get(f"_map_{client}_{operation}")


# ----------------------- ENTRADA -----------------------

def _context(session, region):
    sts = session.client("sts")
    ident = sts.get_caller_identity()
    return {
        "account": ident["Account"],
        "partition": ident["Arn"].split(":")[1],
        "region": region or session.region_name,
        "session": session,
    }


def _client(ctx, service):
    """Cliente de boto3 con la misma sesión y región que se está recorriendo."""
    return ctx["session"].client(service, region_name=ctx["region"])


# Operaciones que actuan sobre un recurso padre y, si no se les indica, miran solo el valor por
# defecto (ecs.list_tasks -> cluster "default"). Se ejecutan una vez por cada padre existente.
# (servicio, operacion): (operacion que lista los padres, clave con sus ids, parametro de la operacion)
_PER_PARENT = {
    ("ecs", "list_tasks"): ("list_clusters", "clusterArns", "cluster"),
}


def _pages(client, operation, **kwargs):
    """Páginas de la respuesta de una operación, paginando si boto3 lo soporta."""
    if client.can_paginate(operation):
        yield from client.get_paginator(operation).paginate(**kwargs)
    else:
        yield getattr(client, operation)(**kwargs)


def call(service, operation, region=None, session=None, **kwargs):
    """Ejecuta una operacion de boto3 y devuelve records normalizados."""
    session = session or boto3.Session()
    ctx = _context(session, region)
    client = session.client(service, region_name=region)
    mapper = get_mapper(service, operation)

    parent = _PER_PARENT.get((service, operation))
    param = parent[2] if parent else None
    if parent and param not in kwargs:
        parent_op, parent_key, _ = parent
        scopes = [
            {**kwargs, param: parent_id}
            for page in _pages(client, parent_op)
            for parent_id in page[parent_key]
        ]
    else:
        scopes = [kwargs]

    for params in scopes:
        # El mapper necesita saber en qué padre está (p. ej. describe_tasks necesita el cluster)
        scope_ctx = {**ctx, param: params[param]} if param in params else ctx
        for page in _pages(client, operation, **params):
            if mapper:
                yield from mapper(page, scope_ctx)
            else:
                # Fallback: un unico record con la respuesta raw
                yield record(service, operation, None, region=ctx["region"])


if __name__ == "__main__":
    for r in call("ec2", "describe_instances", region="us-east-1"):
        print(json.dumps(r, indent=2))
