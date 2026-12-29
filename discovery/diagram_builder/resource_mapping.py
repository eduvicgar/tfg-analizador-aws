from typing import Any
from diagrams.aws.compute import EC2, EC2AutoScaling, ECR, ECS, ElasticBeanstalk, Fargate, Lambda, ElasticContainerServiceService
from diagrams.aws.database import Aurora, Dynamodb, ElastiCache, RDS
from diagrams.aws.integration import SNS, SQS, StepFunctions
from diagrams.aws.network import APIGateway, ELB
from diagrams.aws.storage import S3


type_mapping = {
    "ec2": {
        "instance": EC2,
    },
    "s3": {
        "bucket": S3,
    },
    "lambda": {
        "function": Lambda,
    },
    "rds": {
        "db-instance": RDS,
        "aurora": Aurora,
    },
    "dynamodb": {
        "ddb_table": Dynamodb,
    },
    "apigateway": {
        "restapi": APIGateway,
    },
    "elasticbeanstalk": {
        "environment": ElasticBeanstalk,
    },
    "ecr": {
        "repository": ECR,
    },
    "ecs": {
        "cluster": ECS,
        "service": ElasticContainerServiceService,
        "task": Fargate,
    },
    "elbv2": {
        "load_balancer": ELB,
    },
    "elasticache": {
        "cache_cluster": ElastiCache,
    },
    "sns": {
        "topic": SNS,
    },
    "sqs": {
        "queue": SQS,
    },
    "stepfunctions": {
        "state_machine": StepFunctions,
    },
    "autoscaling": {
        "autoscaling_group": EC2AutoScaling,
    },
}


def node_class(resource) -> Any:
    return type_mapping.get(resource.service, {}).get(resource.type)
