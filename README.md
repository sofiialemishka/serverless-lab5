# Serverless Lab 5 — AWS Lambda + RDS + API Gateway + Bedrock

Безсерверний REST API для журналу оцінок студентів із аналізом тональності, розгорнутий на AWS за допомогою Terraform.

## Архітектура

- **AWS Lambda** (Python 3.12) — обробка API-запитів
- **Amazon RDS** (PostgreSQL) — зберігання оцінок
- **API Gateway HTTP API v2** — маршрутизація запитів
- **Amazon Bedrock** (`amazon.nova-micro-v1:0`) — аналіз тональності коментарів
- **Amazon S3** — логування операцій

## API Endpoints

| Метод | Endpoint | Опис |
|-------|----------|------|
| POST | `/grades` | Додати оцінку студента (з автоматичним аналізом тональності коментаря) |
| GET | `/grades/student/{student_id}` | Отримати всі оцінки студента із середнім балом https://mr960vvm63.execute-api.eu-central-1.amazonaws.com/grades/student/1|
| GET | `/grades/{id}/sentiment` | Отримати тональність коментаря до конкретної оцінки https://mr960vvm63.execute-api.eu-central-1.amazonaws.com/grades/1/sentiment|

## Структура проєкту

```
serverless-lab5/
├── modules/
│   ├── rds/          # PostgreSQL RDS instance
│   ├── lambda/       # Lambda function + IAM + Layer
│   └── api_gateway/  # HTTP API Gateway v2
├── envs/dev/         # Terraform середовище
├── layers/psycopg2/  # Lambda Layer для psycopg2
└── src/app.py        # Код Lambda-функції
```

## Розгортання

```bash
cd envs/dev
terraform init
terraform apply -auto-approve
```
