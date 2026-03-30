import json
import os
import boto3
import psycopg2
import traceback
from datetime import datetime

DB_HOST = os.environ['DB_HOST']
DB_NAME = os.environ['DB_NAME']
DB_USER = os.environ['DB_USER']
DB_PASS = os.environ['DB_PASS']
S3_BUCKET = os.environ['S3_BUCKET']

s3 = boto3.client('s3')


def get_db_connection():
    return psycopg2.connect(
        host=DB_HOST, database=DB_NAME,
        user=DB_USER, password=DB_PASS
    )

def log_to_s3(event_data):
    key = f'logs/{datetime.now().strftime("%Y/%m/%d")}/{datetime.now().isoformat()}.json'
    s3.put_object(Bucket=S3_BUCKET, Key=key, Body=json.dumps(event_data))

def analyze_sentiment(text):
    try:
        bedrock = boto3.client('bedrock-runtime', region_name='us-east-1')
        response = bedrock.invoke_model(
            modelId='amazon.nova-micro-v1:0',
            body=json.dumps({
                "messages": [{
                    "role": "user",
                    "content": [{"text": f'Reply with JSON only, no explanation. Format: {{"sentiment":"POSITIVE","scores":{{"Positive":0.95,"Negative":0.02,"Neutral":0.02,"Mixed":0.01}}}}. Analyze sentiment: {text}'}]
                }]
            })
        )
        result = json.loads(response['body'].read())
        answer = json.loads(result['output']['message']['content'][0]['text'])
        return answer['sentiment'], answer['scores']
    except Exception as e:
        print(f"Bedrock error (graceful degradation): {e}")
        return None, None   

def handler(event, context):
    print("EVENT:", json.dumps(event))
    try:
        req_ctx = event.get('requestContext', {})
        if 'http' in req_ctx:
            method = req_ctx['http']['method']
            path   = req_ctx['http']['path']
        else:
            method = req_ctx.get('httpMethod', event.get('httpMethod', 'GET'))
            path   = event.get('path', '/')

        print(f"METHOD: {method}, PATH: {path}")

        # ── POST /grades ──────────────────────────────────────────────────────
        if method == 'POST' and path.rstrip('/') == '/grades':
            body = json.loads(event.get('body') or '{}')
            comment = body.get('comment', '')

            # Аналіз тональності
            sentiment, scores = None, None
            if comment:
                sentiment, scores = analyze_sentiment(comment)

            conn = get_db_connection()
            cur  = conn.cursor()
    
            cur.execute(
                '''CREATE TABLE IF NOT EXISTS grades (
                    id              SERIAL PRIMARY KEY,
                    student_id      VARCHAR(50),
                    subject         VARCHAR(100),
                    score           NUMERIC,
                    comment         TEXT,
                    sentiment       VARCHAR(20),
                    sentiment_score JSONB,
                    created_at      TIMESTAMP
                )'''
            )

            
            cur.execute(
                '''INSERT INTO grades
                       (student_id, subject, score, comment,
                        sentiment, sentiment_score, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   RETURNING id''',
                (
                    body['student_id'],
                    body['subject'],
                    body['score'],
                    comment,
                    sentiment,
                    json.dumps(scores) if scores else None,
                    datetime.now()
                )
            )
            grade_id = cur.fetchone()[0]
            conn.commit()
            cur.close()
            conn.close()

            log_to_s3({'action': 'POST /grades', 'id': grade_id, 'sentiment': sentiment})
            return {
                'statusCode': 201,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps({
                    'id': grade_id,
                    'status': 'created',
                    'sentiment': sentiment,
                    'sentiment_score': scores
                })
            }

        # ── GET /grades/student/{student_id} ──────────────────────────────────
        elif method == 'GET' and '/grades/student/' in path:
            student_id = path.split('/')[-1]
            conn = get_db_connection()
            cur  = conn.cursor()
            cur.execute(
                '''SELECT id, subject, score, comment, sentiment, sentiment_score, created_at
                   FROM grades
                   WHERE student_id = %s
                   ORDER BY created_at DESC''',
                (student_id,)
            )
            rows = cur.fetchall()
            cur.close()
            conn.close()

            grades = [{
                'id': r[0],
                'subject': r[1],
                'score': float(r[2]),
                'created_at': str(r[6])
            } for r in rows]

            avg = round(sum(g['score'] for g in grades) / len(grades), 2) if grades else 0
            log_to_s3({'action': 'GET /grades/student', 'student_id': student_id})
            return {
                'statusCode': 200,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps({'avg_score': avg, 'grades': grades})
            }

        # ── GET /grades/{id}/sentiment ────────────────────────────────────────
        elif method == 'GET' and '/sentiment' in path:
            parts = path.strip('/').split('/')
            grade_id = parts[-2]   

            conn = get_db_connection()
            cur  = conn.cursor()
            cur.execute(
                '''SELECT id, student_id, subject, score,
                          comment, sentiment, sentiment_score, created_at
                   FROM grades
                   WHERE id = %s''',
                (grade_id,)
            )
            row = cur.fetchone()
            cur.close()
            conn.close()

            if not row:
                return {
                    'statusCode': 404,
                    'body': json.dumps({'message': f'Grade {grade_id} not found'})
                }
            
            sentiment       = row[5]
            sentiment_score = row[6]
            comment         = row[4]

            if not sentiment and comment:
                sentiment, sentiment_score = analyze_sentiment(comment)
                # Оновлюємо запис у БД
                conn2 = get_db_connection()
                cur2  = conn2.cursor()
                cur2.execute(
                    'UPDATE grades SET sentiment = %s, sentiment_score = %s WHERE id = %s',
                    (sentiment, json.dumps(sentiment_score) if sentiment_score else None, grade_id)
                )
                conn2.commit()
                cur2.close()
                conn2.close()

            log_to_s3({'action': 'GET /grades/sentiment', 'grade_id': grade_id, 'sentiment': sentiment})
            return {
                'statusCode': 200,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps({
                    'id': row[0],
                    'student_id': row[1],
                    'subject': row[2],
                    'score': float(row[3]),
                    'comment': comment,
                    'sentiment': sentiment,
                    'sentiment_score': sentiment_score,
                    'created_at': str(row[7])
                })
            }

        return {'statusCode': 405, 'body': json.dumps({'message': 'Method Not Allowed'})}

    except Exception as e:
        print("ERROR:", traceback.format_exc())
        return {'statusCode': 500, 'body': json.dumps({'message': str(e)})}