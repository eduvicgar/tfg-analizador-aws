# Importar todos los colectores para que sus decoradores @register se ejecuten
# y poblen el REGISTRY de base.py.
from . import (
    ec2,
    vpc,
    autoscaling,
    elb,
    lambda_,
    ecs,
    rds,
    dynamodb,
    s3,
    apigateway,
    sqs,
    sns,
    stepfunctions,
    cloudwatch,
    elasticache,
    elasticbeanstalk,
    ecr,
)

__all__ = [
    "ec2", "vpc", "autoscaling", "elb", "lambda_", "ecs", "rds",
    "dynamodb", "s3", "apigateway", "sqs", "sns", "stepfunctions",
    "cloudwatch", "elasticache", "elasticbeanstalk", "ecr",
]
