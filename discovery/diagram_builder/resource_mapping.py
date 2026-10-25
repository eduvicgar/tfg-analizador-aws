from diagrams.aws.compute import (
    EC2,  # Amazon EC2
    EC2AutoScaling,  # Amazon EC2 Auto Scaling
    ElasticBeanstalk,  # AWS Elastic Beanstalk
    ECR,  # Amazon ECR
    ECS,  # Amazon ECS
    Fargate,  # AWS Fargate
    Lambda  # AWS Lambda
)
from diagrams.aws.database import (
    Aurora,  # Amazon Aurora
    Dynamodb,  # Amazon DynamoDB
    ElastiCache,  # Amazon ElastiCache
    RDS  # Amazon RDS
)
from diagrams.aws.integration import (
    SNS,  # Amazon SNS
    SQS,  # Amazon SQS
    StepFunctions  # AWS Step Functions
)
from diagrams.aws.network import (
    APIGateway,  # API Gateway (REST)
    APIGatewayEndpoint,  # API Gateway (HTTP/WebSocket)
    ELB  # Elastic Load Balancing
)
from diagrams.aws.security import WAF  # AWS WAF
from diagrams.aws.storage import S3  # Amazon S3

# VPC, subnets y security groups no tienen nodo: se representan como Cluster de diagrams.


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
    "apigatewayv2": {
        "api": APIGatewayEndpoint,
    },
    "elasticbeanstalk": {
        "environment": ElasticBeanstalk,
    },
    "ecr": {
        "repository": ECR,
    },
    "ecs": {
        "cluster": ECS,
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
    "wafv2": {
        "web_acl": WAF,
    },
    "autoscaling": {
        "autoscaling_group": EC2AutoScaling,
    },
}


def node_class(resource):
    """Clase de diagrams para un Resource o None si no hay icono asignado"""
    return type_mapping.get(resource.service, {}).get(resource.type)
