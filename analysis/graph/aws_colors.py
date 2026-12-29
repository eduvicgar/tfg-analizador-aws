AWS_CATEGORY_COLORS = {
    "compute": "#ED7100",
    "storage": "#7AA116",
    "database": "#C925D1",
    "networking": "#8C4FFF",
    "application_integration": "#E7157B",
}

SERVICE_CATEGORIES = {
    "ec2": "compute",
    "ecs": "compute",
    "lambda": "compute",
    "elasticbeanstalk": "compute",
    "autoscaling": "compute",
    "ecr": "compute",
    "s3": "storage",
    "rds": "database",
    "dynamodb": "database",
    "elasticache": "database",
    "vpc": "networking",
    "elbv2": "networking",
    "apigateway": "networking",
    "sqs": "application_integration",
    "sns": "application_integration",
    "stepfunctions": "application_integration",
}


def get_service_color(service):
    category = SERVICE_CATEGORIES.get(service.lower(), None)
    if category is None:
        return "#7D8998"

    return AWS_CATEGORY_COLORS[category]
