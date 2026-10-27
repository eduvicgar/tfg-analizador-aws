"""
El objetivo de este script es convertir las distintas salidas que puede dar boto3 a la hora
de listar recursos de un servicio en un formato común que siga la siguiente plantilla:
{
    "service": ...,
    "resource_type": ...,
    "resource_id": ...,
    "region": ...,
    "availability_zone": ...,
    "arn": ...,
    "relations": ...
}
"""
import io
import zipfile
from urllib import request
import json
import re
import boto3
from botocore.exceptions import ClientError


def rel(rel_type, target_id, source="config"):
    return {"type": rel_type, "resource_id": target_id, "source": source}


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


def make_arn(ctx, service, resource, region=True):
    reg = ctx["region"] if region else ""
    if service in {"apigateway", "apigatewayv2"}:
        return f"arn:{ctx['partition']}:{service}:{reg}::/{resource}"
    return f"arn:{ctx['partition']}:{service}:{reg}:{ctx['account']}:{resource}"


_LAMBDA_ARN_RE = re.compile(r"arn:[\w-]+:lambda:[\w-]*:\d*:function:([\w-]+)")
_PY_SDK = re.compile(r"""boto3\.(?:client|resource)\(\s*['"]([\w-]+)['"]""")

_BOTO_TO_TYPES = {
    "dynamodb": ["ddb_table"], "s3": ["bucket"], "sqs": ["queue"], "sns": ["topic"],
    "stepfunctions": ["state_machine"], "sfn": ["state_machine"],
    "rds": ["db-instance", "aurora"], "elasticache": ["cache_cluster"], "lambda": ["function"]
}


def _download(url):
    with request.urlopen(url, timeout=30) as r:
        return r.read()


def code_services(ctx, f):
    if f.get("PackageType") != "Zip":
        return set()
    try:
        url = _client(ctx, "lambda").get_function(FunctionName=f["FunctionName"])["Code"]["Location"]
        found = set()
        with zipfile.ZipFile(io.BytesIO(_download(url))) as z:
            for n in z.namelist():
                if n.endswith(".py"):
                    src = z.read(n).decode("utf-8", "ignore")
                    found.update(_PY_SDK.findall(src))
    except (ClientError, OSError, zipfile.BadZipFile):
        return set()
    return found


def code_rels(services):
    return [rel(t, "*", source="code") for s in sorted(services) for t in _BOTO_TO_TYPES.get(s, [])]


def _destination_rels(arn):
    service = arn.split(":")[2]
    if service == "lambda":
        return lambda_rels(arn)
    if service == "sqs":
        return [rel("queue", arn)]
    if service == "sns":
        return [rel("topic", arn)]
    return []


def lambda_destinations(ctx, f):
    arns = []
    dlq = (f.get("DeadLetterConfig") or {}).get("TargetArn")
    if dlq:
        arns.append(dlq)
    try:
        for page in _pages(_client(ctx, "lambda"), "list_function_event_invoke_configs",
                           FunctionName=f["FunctionName"]):
            for c in page["FunctionEventInvokeConfigs"]:
                for k in ("OnSuccess", "OnFailure"):
                    d = (c.get("DestinationConfig") or {}).get(k, {}).get("Destination")
                    if d:
                        arns.append(d)
    except ClientError:
        pass
    rels = [r for a in dict.fromkeys(arns) for r in _destination_rels(a)]
    return list({(r["type"], r["resource_id"]): r for r in rels}.values())  # Se eliminan duplicados


def lambda_rels(*texts):
    """Busca ARNs de funciones Lambda en textos (ARNs, URIs de API Gateway...) y devuelve
    relaciones sin duplicados."""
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


def sqs_url_to_arn(ctx, url):
    """Convierte la URL de una cola de SQS en su ARN"""
    _, _, host, account, name = url.split("/")
    return f"arn:{ctx['partition']}:sqs:{host.split('.')[1]}:{account}:{name}"


# ----------------------- MAPPERS -----------------------
# Convención: _map_<boto3_client>_<operacion>
# Cada mapper recibe una página de respuesta y el contexto, y produce records.

def _map_ec2_describe_instances(resp, ctx):
    for res in resp["Reservations"]:
        for i in res["Instances"]:
            if i["State"]["Name"] != "running":
                continue  # solo se incluyen instancias en ejecución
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
            region=ctx["region"],
            relations=lambda_destinations(ctx, f) + code_rels(code_services(ctx, f))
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
        relations = [
            rel("ingress_from_security_group", pair["GroupId"])
            for perm in sg.get("IpPermissions", [])
            for pair in perm.get("UserIdGroupPairs", [])
        ]
        yield record(
            "ec2", "security_group", sg["GroupId"],
            arn=sg.get("SecurityGroupArn"),
            region=ctx["region"],
            relations=relations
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
        if not d["Engine"].startswith("aurora"):
            continue  # se ignoran clusters que no sean Aurora (DocumentDB, Neptune...)
        availability_zones = d.get("AvailabilityZones") or []
        az = availability_zones if d.get("MultiAZ") else (availability_zones[0] if availability_zones else None)
        relations = [rel("db-instance", i["DBInstanceIdentifier"]) for i in d.get("DBClusterMembers", [])]
        if d.get("VpcSecurityGroups", []):
            for sg in d["VpcSecurityGroups"]:
                relations.append(rel("security_group", sg["VpcSecurityGroupId"]))
        if d.get("DBSubnetGroup"):
            groups = _client(ctx, "rds").describe_db_subnet_groups(
                DBSubnetGroupName=d["DBSubnetGroup"])["DBSubnetGroups"][0]
            relations.extend(rel("subnet", s["SubnetIdentifier"]) for s in groups["Subnets"])
            if groups.get("VpcId"):
                relations.append(rel("vpc", groups["VpcId"]))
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
    ec2 = _client(ctx, "ec2")
    for a in resp["AutoScalingGroups"]:
        subnets = [s for s in a.get("VPCZoneIdentifier", "").split(",") if s]
        relations = [rel("load_balancer", lb) for lb in a.get("LoadBalancerNames", [])]
        relations.extend([rel("instance", i["InstanceId"]) for i in a.get("Instances", [])])
        relations.extend([rel("subnet", s) for s in subnets])
        if subnets:
            subnet_info = ec2.describe_subnets(SubnetIds=subnets)["Subnets"]
            for vpc_id in dict.fromkeys(s["VpcId"] for s in subnet_info):
                relations.append(rel("vpc", vpc_id))
        tgs = a.get("TargetGroupARNs", [])
        if tgs:
            for tg in _client(ctx, "elbv2").describe_target_groups(TargetGroupArns=tgs)["TargetGroups"]:
                relations += [rel("load_balancer", arn.split("/")[2]) for arn in tg.get("LoadBalancerArns", [])]
        az = a.get("AvailabilityZones", [])
        yield record(
            "autoscaling", "autoscaling_group", a["AutoScalingGroupName"],
            arn=a.get("AutoScalingGroupARN"),
            region=ctx["region"],
            az=az if len(az) > 1 else az[0] if len(az) == 1 else None,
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
            ("instance", resources.get("Instances", []), "Id"),
            ("load_balancer", resources.get("LoadBalancers", []), "Name"),
            ("queue", resources.get("Queues", []), "URL")
        ):
            if relation_type == "queue":
                relations.extend(rel(relation_type, sqs_url_to_arn(ctx, item["URL"])) for item in items)
            else:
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
        relations += [rel("subnet", az["SubnetId"]) for az in lb.get("AvailabilityZones", []) if az.get("SubnetId")]
        relations += [rel("security_group", sg) for sg in lb.get("SecurityGroups", [])]
        if lb.get("Type") == "application":  # solo los ALB pueden tener targets Lambda
            for tg in elbv2.describe_target_groups(LoadBalancerArn=lb["LoadBalancerArn"])["TargetGroups"]:
                health = elbv2.describe_target_health(TargetGroupArn=tg["TargetGroupArn"])
                if tg.get("TargetType") == "lambda":
                    relations.extend(lambda_rels(
                        *(d["Target"]["Id"] for d in health["TargetHealthDescriptions"])
                    ))
                if tg.get("TargetType") == "instance":
                    relations += [rel("instance", d["Target"]["Id"]) for d in health["TargetHealthDescriptions"]]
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
        if c.get("CacheSubnetGroupName"):
            grp = _client(ctx, "elasticache").describe_cache_subnet_groups(
                CacheSubnetGroupName=c["CacheSubnetGroupName"])["CacheSubnetGroups"][0]
            relations.extend(rel("subnet", s["SubnetIdentifier"]) for s in grp["Subnets"])
            if grp.get("VpcId"):
                relations.append(rel("vpc", grp["VpcId"]))
        yield record(
            "elasticache", "cache_cluster", c["CacheClusterId"],
            arn=c.get("ARN"),
            region=ctx["region"],
            az=az,
            relations=relations
        )


def _map_ecs_list_tasks(resp, ctx):
    # AWS Fargate
    tasks_arns = resp["taskArns"]
    if not tasks_arns:
        return
    ecs = _client(ctx, "ecs")
    # sin cluster especificado, describe_tasks solo mira el cluster "default"
    cluster_arg = {"cluster": ctx["cluster"]} if ctx.get("cluster") else {}
    # describe_tasks acepta como máximo 100 ARN por llamada
    for i in range(0, len(tasks_arns), 100):
        chunk = tasks_arns[i:i + 100]
        for t in ecs.describe_tasks(tasks=chunk, **cluster_arg)["tasks"]:
            relations = [rel("cluster", ctx["cluster"])]
            for attachment in t.get("attachments", []):
                if attachment["type"] == "ElasticNetworkInterface":
                    details = {item["name"]: item["value"] for item in attachment.get("details", [])}
                    if details.get("subnetId"):
                        relations.append(rel("subnet", details["subnetId"]))
            yield record(
                "ecs", "task", t["taskArn"],
                arn=t.get("taskArn"),
                region=ctx["region"],
                az=t.get("availabilityZone"),
                relations=relations
            )


def _map_sns_list_topics(resp, ctx):
    sns = _client(ctx, "sns")
    for t in resp.get("Topics", []):
        topic_arn = t["TopicArn"]
        if topic_arn == f"arn:{ctx["partition"]}:sns:{ctx["region"]}:{ctx["account"]}:RedshiftSNS":
            continue  # Provoca problemas de permisos
        subscriptions = sns.list_subscriptions_by_topic(TopicArn=topic_arn).get("Subscriptions", [])
        relations = lambda_rels(*(sub["Endpoint"] for sub in subscriptions if sub.get("Protocol") == "lambda"))
        relations += [rel("queue", s["Endpoint"]) for s in subscriptions if s.get("Protocol") == "sqs"]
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
                    relations.append(rel("queue", redrive["deadLetterTargetArn"]))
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
        relations = lambda_rels(details.get("definition"))
        yield record(
            "stepfunctions", "state_machine", m["name"],
            arn=arn,
            region=ctx["region"],
            relations=relations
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
        scope_ctx = {**ctx, param: params[param]} if param in params else ctx
        for page in _pages(client, operation, **params):
            if mapper:
                yield from mapper(page, scope_ctx)
            else:
                # Fallback: un unico record con la respuesta original
                yield record(service, operation, None, region=ctx["region"])


if __name__ == "__main__":
    for r in call("ec2", "describe_instances", region="us-east-1"):
        print(json.dumps(r, indent=2))
